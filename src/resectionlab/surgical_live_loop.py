"""A live simulation loop for practice episodes (``resectionlab.live-loop.v1``).

A held practice control today is one request per 0.1 s tick: the next tick is sent only after the desktop has
shown the previous state, so the simulation advances only as fast as the slowest link. Here, while a live control
is engaged, the sidecar advances the engine itself in fixed quanta of simulated time, back to back, and streams
the states to the desktop, which shows the newest one it can.

* **Quanta are ordinary actions.** Each quantum is one checked ``move`` or ``apply`` of ``quantumSeconds`` toward
  the current input, sent through the bridge's ordinary live step (``surgical_bridge``): the same action contract,
  guards, refusals, injury, recording, state ids and deferred archive commit as a held control's step. A recorded
  loop session is a sequence of ordinary actions and replays through ``SurgicalEngine.step`` to the same ids.
* **Input is asynchronous.** The desktop posts its newest intent (hold direction or pose target, activation
  parameters, release) at any time; the loop samples the newest intent at the start of each quantum and records
  which input it sampled. A release or a stop ends the loop at the end of the current quantum. A refusal, a
  partial action, a contact stop or an engine limit ends it exactly as a held control's step would
  (``hold_stop``, the rule of ``desktop/src/practice-input.ts`` ``practiceHoldStop``).
* **Real-time pacing.** A quantum starts no earlier than its simulated start time on the wall clock. A quantum that
  overruns is never shortened, lengthened or dropped: the loop falls behind and reports the simulated-time lag
  (wall time elapsed minus simulated time advanced) of every quantum.
* **Coalesced display.** A quantum's reply is not built (``surgical_bridge.QuietStep``). When the desktop has
  acknowledged the last state it was sent, the newest state is built as a view delta against that acknowledged
  state (``surgical_view_delta.build_view`` with the acknowledged base: its engine is an earlier engine of this
  loop's lineage) and sent; states in between are recorded but never shown. At most one state is ever unacknowledged;
  newer states replace the pending one instead of queueing. The delta is computed directly against the state the
  desktop holds, so the view it reconstructs equals the full view of the newest state field for field, and its
  ``changedFields`` are every field that differs from what the desktop holds, whatever was skipped.
  Ending a gesture stops physical steps before draining this same display lane. A disconnected or stalled viewer
  gets a terminal receipt identifying any outstanding packet, without a second unacknowledged state.
* **One writer.** The loop runs as one job on the bridge's single numerical worker (``BridgeRuntime``); every
  engine read and write of the loop happens on that thread. Input, acknowledgements and stop requests only touch
  this object's mailbox under its lock. Any other numerical request first stops the loop and runs after the loop's
  job returns, after the current quantum.

With wall-clock input the quantum that samples an input change depends on timing, so two runs of the same gesture
may record different actions; the recording, not the input timing, is what replays. A scripted run binds each
input to a quantum index (``script``) and is deterministic.

**Free manipulation** (intent kind ``steer``; the Rehearse view's live manipulation mode). The desktop sends the
pose it REQUESTS for the tip (a target the user steers with mouse and keys), whether the instrument acts (``apply``),
and optionally a pivot (the entry point the shaft must pass through: a remote centre of motion). Each quantum moves
the accepted pose toward the target by at most the declared speed caps (``speedMmPerSecond`` for the tip,
``angularDegPerSecond`` for the shaft), as ONE ordinary ``move`` (or ``apply`` while acting) of ``quantumSeconds``:
the engine decides what is accepted, and the engine's pose, not the target, is what the desktop draws.

* A pose target rather than a velocity: the newest target is sampled at each quantum's start, so a direction change
  takes effect in the next quantum exactly as a velocity would, and a late or dropped message can never make the
  tool drift on (the tool stops at the last target it was given).
* A stationary intent pins the next quantum to the engine's current pose. Releasing motion while holding apply
  or grip discards the requested target and avoids steering back toward an earlier displayed pose.
* Completing an inactive positional gesture can deliver its last target if it has not been sampled. This requests
  at most one ordinary move. An explicit cancellation still discards anything the engine has not sampled.
* A contact stop, a partial action or an engine limit pauses a steer loop until a new operator gesture. Updates to
  the moving target of a held key keep the same gesture number. An engine-declared cutting dwell continues while
  apply is held. A refusal still ends the loop.
* With nothing to do (the target reached and the instrument not acting) no action is recorded and simulated time
  does not advance; the loop waits for input, and after ``STEER_IDLE_LIMIT_S`` of wall time it ends with 'Idle.'.
  Real-time pacing restarts when it resumes, so an idle pause is not reported as lag.

**Sustained Frazier grip** uses the same pose target, with a checked ``activate`` and ordinary latched ``move``s.
Only the worker that activated this hand can neutralize it, with a recorded ``deactivate`` at the end. A new grip
state is published only after a detached ordinary deactivation from that exact state clears vacuum and contact.
Loss of the held grip input, a stop, or an expired input lease all end the run and perform that deactivation.
"""
import base64
import copy
import hashlib
import math
import os
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from types import MappingProxyType, SimpleNamespace

import numpy as np

from . import reference_paths

SCHEMA = 'resectionlab.live-loop.v1'
KINDS = ('advance', 'retract', 'apply', 'pose', 'steer', 'grip')
STEERING_KINDS = ('steer', 'grip')
GRIP_LEASE_S = 1.5
# The held control advances or retracts 0.5 mm per 0.1 s step (desktop/src/practice-input.ts).
DEFAULT_SPEED_MM_PER_S = 5.0
# Free manipulation caps (declared research limits, not measured surgical kinematics): microsurgical tip motion is
# millimetres per second, so a requested tip moves at most 15 mm/s (default 5, the held control's speed) and the
# shaft turns at most 60 deg/s (default 30); one 0.1 s quantum is then at most 1.5 mm and 6 degrees.
STEER_MAX_SPEED_MM_PER_S = 15.0
STEER_MAX_ANGULAR_DEG_PER_S = 60.0
STEER_DEFAULT_ANGULAR_DEG_PER_S = 30.0
# A pivot closer to the tip than this cannot define a shaft direction.
STEER_MIN_PIVOT_DISTANCE_MM = 2.0
# Below these the requested pose is reached: no motion is requested.
STEER_POSITION_EPS_MM, STEER_ANGLE_EPS_RAD = 1e-3, 1e-4
STEER_IDLE_LIMIT_S = 5.0
MIN_QUANTUM, MAX_QUANTUM = 0.025, 0.2
MAX_SECONDS = 60.0
FINAL_ACK_WAIT_S = 12.0  # Terminal drain budget for each of the at most two outstanding frames.
HOLD_RELEASED = 'Hold released.'
# Building a shown state's view runs on the simulation's own thread (the engine holds the GIL). While the loop is
# behind real time, an acknowledged desktop is sent a new state at most this often, so showing states cannot starve
# the simulation; the first state that sampled a new input is always sent as soon as the desktop is ready.
DEFAULT_DISPLAY_INTERVAL_S = 0.2
_PARAMETER_LIMIT = 32


def _advance_lineage(session, engine):
    """Keep the last displayed ancestor and the committed head for live view deltas."""
    lineage = session.surgical_live_lineage
    if reference_paths.use_reference('live-view-lineage'):
        lineage.append(engine)
        return
    base = session.__dict__.get('surgical_live_view')
    # A base from another run must never become an ancestor merely by being in
    # the session. Only keep it if this loop already admitted that exact engine.
    if base is not None and base.engine is not engine and any(prior is base.engine for prior in lineage):
        lineage[:] = [base.engine, engine]
    else:
        lineage[:] = [engine]


def _number(value, label, low=-math.inf, high=math.inf):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'LIVE_LOOP_INVALID: {label}')
    return float(value)


def _pose(value, label):
    if not isinstance(value, dict) or set(value) - {'position', 'quaternion'}:
        raise ValueError(f'LIVE_LOOP_INVALID: {label}')
    position, quaternion = value.get('position'), value.get('quaternion')
    if not isinstance(position, list) or len(position) != 3 or not isinstance(quaternion, list) or len(quaternion) != 4:
        raise ValueError(f'LIVE_LOOP_INVALID: {label}')
    return {'position': [_number(v, label) for v in position], 'quaternion': [_number(v, label) for v in quaternion]}


def validate_intent(value):
    """A checked copy of a control intent, or None for a release.

    ``{kind, slot, parameters?, speedMmPerSecond?, target?}``: ``advance``/``retract`` move the tip along the
    instrument axis at ``speedMmPerSecond`` (the held control's 5 mm/s by default), ``apply`` applies at the tip,
    ``pose`` moves toward ``target`` at no more than that speed. ``parameters`` are the action's parameters as the
    desktop's control resolves them (the same dict a held step sends).
    """
    if value is None:
        return None
    steer_keys = {'angularDegPerSecond', 'pivot', 'apply', 'gesture', 'holdPosition', 'finishGesture'}
    if not isinstance(value, dict) or set(value) - {'kind', 'slot', 'parameters', 'speedMmPerSecond', 'target'} - steer_keys:
        raise ValueError('LIVE_LOOP_INVALID: intent')
    kind, slot = value.get('kind'), value.get('slot')
    if kind not in KINDS or not isinstance(slot, str) or not slot or len(slot) > 64:
        raise ValueError('LIVE_LOOP_INVALID: intent kind or slot')
    if kind not in STEERING_KINDS and set(value) & steer_keys:
        raise ValueError('LIVE_LOOP_INVALID: steer-specific intent fields')
    intent = {'kind': kind, 'slot': slot}
    parameters = value.get('parameters', {})
    if not isinstance(parameters, dict) or len(parameters) > _PARAMETER_LIMIT:
        raise ValueError('LIVE_LOOP_INVALID: parameters')
    # The action contract distinguishes an integer model declaration from a continuous parameter.
    intent['parameters'] = {}
    for key, amount in parameters.items():
        key = str(key)
        _number(amount, 'parameter ' + key)
        intent['parameters'][key] = amount
    intent['speedMmPerSecond'] = _number(value.get('speedMmPerSecond', DEFAULT_SPEED_MM_PER_S), 'speed', 0.,
                                         STEER_MAX_SPEED_MM_PER_S if kind in STEERING_KINDS else 50.)
    stationary = 'holdPosition' in value
    if stationary and (value['holdPosition'] is not True or 'target' in value or 'pivot' in value):
        raise ValueError('LIVE_LOOP_INVALID: stationary steering must omit target and pivot')
    if stationary:
        intent['holdPosition'] = True
    elif kind in ('pose', *STEERING_KINDS):
        intent['target'] = _pose(value.get('target'), 'target')
    elif 'target' in value:
        raise ValueError('LIVE_LOOP_INVALID: only a pose or steer intent has a target')
    if kind in STEERING_KINDS:
        if not stationary and not any(intent['target']['quaternion']):
            raise ValueError('LIVE_LOOP_INVALID: target orientation')
        intent['angularDegPerSecond'] = _number(value.get('angularDegPerSecond', STEER_DEFAULT_ANGULAR_DEG_PER_S),
                                                'angular speed', 0., STEER_MAX_ANGULAR_DEG_PER_S)
        if type(value.get('apply', False)) is not bool:
            raise ValueError('LIVE_LOOP_INVALID: apply')
        intent['apply'] = value.get('apply', False)
        if kind == 'grip' and intent['apply']:
            raise ValueError('LIVE_LOOP_INVALID: grip uses the vacuum latch')
        if 'finishGesture' in value:
            if value['finishGesture'] is not True or kind != 'steer' or stationary or intent['apply']:
                raise ValueError('LIVE_LOOP_INVALID: only inactive positional steering can finish a gesture')
            intent['finishGesture'] = True
        if not stationary:
            pivot = value.get('pivot')
            if pivot is not None and (not isinstance(pivot, list) or len(pivot) != 3):
                raise ValueError('LIVE_LOOP_INVALID: pivot')
            intent['pivot'] = None if pivot is None else [_number(v, 'pivot') for v in pivot]
        if 'gesture' in value:
            if type(value['gesture']) is not int or not 0 <= value['gesture'] <= 2**53 - 1:
                raise ValueError('LIVE_LOOP_INVALID: gesture')
            intent['gesture'] = value['gesture']
    return intent


def _rotate(quaternion, vector):
    x, y, z, w = quaternion
    u = np.array([x, y, z], float)
    v = np.asarray(vector, float)
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


def _unit(q):
    q = np.asarray(q, float)
    q = q / np.max(np.abs(q))
    return q / np.linalg.norm(q)


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])


def _arc(u, v):
    """The shortest rotation (xyzw) taking unit vector ``u`` to unit vector ``v``."""
    c = float(np.dot(u, v))
    if c < -1 + 1e-9:
        axis = np.cross(u, [1., 0., 0.])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(u, [0., 1., 0.])
        return np.array([*_unit(axis), 0.])
    w = np.cross(u, v)
    return _unit([w[0], w[1], w[2], 1. + c])


def _turn(q0, q1, max_angle):
    """``q0`` turned toward ``q1`` by at most ``max_angle`` radians (shortest arc), and the angle actually turned."""
    q0, q1 = _unit(q0), _unit(q1)
    dot = float(np.dot(q0, q1))
    if dot < 0:
        q1, dot = -q1, -dot
    angle = 2 * math.acos(min(1., dot))
    if angle <= max_angle:
        return q1, angle
    half, t = angle / 2, max_angle / angle
    return _unit((math.sin((1 - t) * half) * q0 + math.sin(t * half) * q1) / math.sin(half)), max_angle


def steer_pose(slot_state, intent, quantum):
    """The pose one steer quantum asks the engine for: the accepted pose moved toward the requested target by at
    most the declared caps. Returns ``(pose, moved, blocked)``; ``blocked`` names why no pose can be asked for.

    Without a pivot the tip moves straight toward the target position and the shaft turns toward the target
    orientation (shortest arc). With a pivot the target orientation is ignored: the shaft turns (shortest arc, so
    its roll is kept) to the line from the pivot through the new tip. Tip motion is shortened to respect both caps
    and keep the shaft through the pivot at the requested endpoint. An unaligned pose turns in place first.
    """
    if intent.get('holdPosition'):
        return {'position': list(slot_state['position']), 'quaternion': list(slot_state['quaternion'])}, False, None
    p0 = np.asarray(slot_state['position'], float)
    q0 = _unit(slot_state['quaternion'])
    delta = np.subtract(intent['target']['position'], p0)
    length = float(np.linalg.norm(delta))
    reach = intent['speedMmPerSecond'] * quantum
    if length > reach:
        delta = delta * (reach / length) if reach > 0 else delta * 0.
    p1 = p0 + delta
    turn = math.radians(intent['angularDegPerSecond']) * quantum
    if intent.get('pivot') is None:
        q1, turned = _turn(q0, intent['target']['quaternion'], turn)
    else:
        pivot = np.asarray(intent['pivot'], float)
        current_lever = p0 - pivot
        lever = p1 - pivot
        distance = math.hypot(*lever)
        axis0 = _rotate(q0, [0., 0., 1.])
        if min(distance, math.hypot(*current_lever)) < STEER_MIN_PIVOT_DISTANCE_MM or float(np.dot(lever, axis0)) <= 0:
            return None, False, 'The tip must stay beyond the pivot point.'
        axis0 = _unit(axis0)
        current_axis = _unit(current_lever)
        if math.atan2(np.linalg.norm(np.cross(axis0, current_axis)), np.dot(axis0, current_axis)) > STEER_ANGLE_EPS_RAD:
            p1 = p0
            q1, turned = _turn(q0, _qmul(_arc(axis0, current_axis), q0), turn)
        else:
            axial = float(np.dot(lever, axis0))
            transverse = np.linalg.norm(lever - axis0 * axial)
            if math.atan2(transverse, axial) > turn:
                start_axial = float(np.dot(p0 - pivot, axis0))
                # The current line is aligned to numerical tolerance. Shorten the lateral excursion until
                # transverse / axial is tan(turn), preserving the requested direction of tip motion.
                limit = math.tan(turn)
                fraction = limit * start_axial / (transverse - limit * (axial - start_axial))
                p1 = p0 + fraction * delta
                lever = p1 - pivot
            q1, turned = _turn(q0, _qmul(_arc(axis0, _unit(lever)), q0), turn)
    moved = float(np.linalg.norm(p1 - p0)) > STEER_POSITION_EPS_MM or turned > STEER_ANGLE_EPS_RAD
    pose = {'position': [float(v) for v in p1], 'quaternion': [float(v) for v in q1]} if moved else \
        {'position': [float(v) for v in slot_state['position']], 'quaternion': [float(v) for v in slot_state['quaternion']]}
    return pose, moved, None


def quantum_action(slot_state, intent, quantum, *, steering=None):
    """The ordinary engine action of one quantum: what a held control sends, for ``quantum`` seconds.

    A steer quantum is a ``move`` toward the target (an ``apply`` along it while the instrument acts), or None when
    there is nothing to do: the target is reached and the instrument does not act, or the target cannot be asked for.
    """
    if intent['kind'] in STEERING_KINDS:
        pose, moved, blocked = steering if steering is not None else steer_pose(slot_state, intent, quantum)
        if blocked is not None or not (moved or intent['apply'] or intent['kind'] == 'grip'):
            return None
        return {'slot': intent['slot'], 'operation': 'apply' if intent['apply'] else 'move', 'duration': quantum,
                'path': [pose], 'parameters': {} if intent['kind'] == 'grip' else dict(intent['parameters'])}
    position = [float(v) for v in slot_state['position']]
    quaternion = [float(v) for v in slot_state['quaternion']]
    norm = math.sqrt(sum(v * v for v in quaternion)) or 1.
    unit = [v / norm for v in quaternion]
    reach = intent['speedMmPerSecond'] * quantum
    kind = intent['kind']
    if kind in ('advance', 'retract'):
        offset = _rotate(unit, [0., 0., reach if kind == 'advance' else -reach])
        end = {'position': [float(p + d) for p, d in zip(position, offset)], 'quaternion': quaternion}
    elif kind == 'apply':
        end = {'position': position, 'quaternion': quaternion}
    else:
        target = intent['target']['position']
        delta = np.subtract(target, position)
        length = float(np.linalg.norm(delta))
        if length > reach > 0:
            delta = delta * (reach / length)
        end = {'position': [float(p + d) for p, d in zip(position, delta)],
               'quaternion': list(intent['target']['quaternion'])}
    return {'slot': intent['slot'], 'operation': 'apply' if kind == 'apply' else 'move', 'duration': quantum,
            'path': [end], 'parameters': dict(intent['parameters'])}


def hold_stop(outcome):
    """Why a held control stops after this outcome (``practiceHoldStop``), or None to continue."""
    status = (outcome or {}).get('status')
    if status != 'accepted':
        return ('Contact limit · partial action retained.' if status == 'partial'
                else 'Action refused.' if status == 'rejected' else 'No accepted action.')
    if (outcome.get('reason') or outcome.get('completedFraction', 1.) < 1
            or any(event.get('kind') == 'contact_stop' for event in outcome.get('events', ()))):
        return 'Engine limit reached.'
    return None


def _cutting_dwell(action, outcome):
    """Engine-certified progress through a checked interval of contact, with slower than requested tool motion."""
    if action['operation'] != 'apply' or outcome.get('status') != 'partial':
        return False
    expected = {'TISSUE_ASPIRATION_IN_PROGRESS': 'cusa_contact_dwell',
                'BONE_CUTTING_IN_PROGRESS': 'drill_contact_dwell'}.get(outcome.get('reasonCode'))
    return expected is not None and any(event.get('kind') == expected for event in outcome.get('events', ()))


def _gesture(intent, seq):
    return ('gesture', intent['gesture']) if intent is not None and 'gesture' in intent else ('sequence', seq)


def _clock_state(engine):
    from . import surgical_world_clock as world_clock
    state = engine.state
    declared = state.get(world_clock.FIELD) or {}
    return float(state.get('elapsedSeconds') or 0.), int(declared.get('ticks') or 0)


def _operator_outcome(outcome):
    from .surgical_state_stream import CLASS_NAMES, outcome_class
    if outcome is None:
        return None
    return {'status': outcome.get('status'), 'refusalClass': CLASS_NAMES[outcome_class(outcome)]}


def _outcome_class_name(outcome):
    from .surgical_state_stream import CLASS_NAMES, outcome_class
    return CLASS_NAMES[outcome_class(outcome)]


# Loop-owned end reasons that name no engine finding; any other reason (an engine refusal or stop text, which can name
# the material or structure met) is replaced in the operator projection.
_OPERATOR_REASONS = frozenset({HOLD_RELEASED, 'Grip input expired.', 'Time limit reached. Hold again to continue.',
                               'Practice state changed.', 'Deactivate the selected instrument before steering.',
                               'The action limit reserves one action to release the grip.',
                               'Set a positive suction vacuum to grip tissue.', 'Idle.', 'Time budget reached'})
PRIVILEGED_SUMMARY_FIELDS = ('outcome',)
PRIVILEGED_ROW_FIELDS = ('stop',)


def operator_summary(summary):
    """The operator projection of a live-loop summary (``projection: 'operator'``; docs/rl-observation-gap.md).

    The engine's outcome (reason text, reason code, events) and the per-quantum stop text are omitted; the operator
    keeps ``operatorOutcome`` {status, refusalClass} and each quantum's ``outcomeClass``. A reason that is not one of
    the loop's own becomes ``Stopped (<class>).``. The privileged summary is returned only by an explicit debrief.
    """
    projected = {key: value for key, value in summary.items() if key not in PRIVILEGED_SUMMARY_FIELDS}
    reason = summary.get('reason')
    if reason is not None and reason not in _OPERATOR_REASONS and not str(reason).startswith('Superseded by '):
        projected['reason'] = 'Stopped ({}).'.format((summary.get('operatorOutcome') or {}).get('refusalClass', 'refused-other'))
    projected['quanta'] = [{key: value for key, value in row.items() if key not in PRIVILEGED_ROW_FIELDS}
                           for row in summary.get('quanta', ())]
    projected['projection'] = 'operator'
    return projected


def _neutral_grip(engine, hand):
    from . import surgical_suction_traction as suction
    slot = engine.state['slots'][hand]
    return (not slot['active'] and not slot['grip'] and hand not in engine.state['holds']
            and hand not in engine.state.get(suction.PROPERTY, {}).get('holds', {}))


class _ReleasedGripMove(Exception):
    """G-up won the commit fence for this uncommitted motion."""


class GripAdmissionRefused(ValueError):
    """The attempted grip state was never committed."""


@dataclass
class _CheckedGripRelease:
    parent: object
    before_id: str
    requested_action: dict
    engine: object
    recorded_action: dict
    receipt: dict
    outcome: dict

    def restore_ancestry(self):
        # Retain just the checked endpoint and its new entries between quanta.
        # The session owns the earlier append-only entries.
        self.engine.actions = [*self.parent.actions, self.recorded_action]
        self.engine.history = [*self.parent.history, self.receipt]
        return self.engine, self.outcome


class LiveLoop:
    """One live loop: its mailbox (any thread) and its run (the numerical worker only)."""

    def __init__(self, loop_id, *, quantum, max_seconds, intent, seq=0, real_time=True, script=None,
                 display_interval=DEFAULT_DISPLAY_INTERVAL_S, clock=time.monotonic):
        self.loop_id = loop_id
        self.quantum = _number(quantum, 'quantumSeconds', MIN_QUANTUM, MAX_QUANTUM)
        self.max_seconds = _number(max_seconds, 'maxSeconds', self.quantum, MAX_SECONDS)
        self.real_time = bool(real_time)
        self.display_interval = _number(display_interval, 'displayIntervalSeconds', 0., 1.)
        self.clock = clock
        self._cond = threading.Condition()
        self._intent = validate_intent(intent)
        if self._intent is None:
            raise ValueError('LIVE_LOOP_INVALID: a loop starts with an intent')
        self._steer_kind = self._intent['kind'] if self._intent['kind'] in STEERING_KINDS else None
        self._steer_slot = self._intent['slot'] if self._steer_kind is not None else None
        self._grip_slot = self._steer_slot if self._steer_kind == 'grip' else None
        self._grip_deadline = self.clock() + GRIP_LEASE_S if self._grip_slot is not None and self.real_time else math.inf
        self._grip_neutral_check_ms = 0.
        self._checked_grip_release = None
        if type(seq) is not int or not 0 <= seq <= 2**53 - 1:
            raise ValueError('LIVE_LOOP_INVALID: seq')
        self._seq = seq
        self._display_token = None
        self._display_stop = None
        self._stop = None
        self._script = sorted(self._checked_script(script or []), key=lambda row: row[0])
        self.current_request = None
        self._grip_release_pending = False
        self._grip_move_request = None
        self._grip_cancelled_move = None
        # Optional live-tick stage split (rehearsal_timing.LIVE_STAGES): a callable returning the active request
        # timing's cumulative ``{stage: ns}``. Each quantum row and shown state then carries ``stagesMs``, the
        # stages it spent. It reads clocks only; nothing reaches the engine.
        self.stage_sampler = None

    @staticmethod
    def _checked_script(script):
        if not isinstance(script, list) or len(script) > 10000:
            raise ValueError('LIVE_LOOP_INVALID: script')
        rows = []
        for row in script:
            if not isinstance(row, dict) or set(row) - {'quantum', 'intent', 'seq'} or type(row.get('quantum')) is not int:
                raise ValueError('LIVE_LOOP_INVALID: script row')
            seq = row.get('seq')
            if row['quantum'] < 0 or row['quantum'] > 10000 or (seq is not None and (type(seq) is not int or not 0 <= seq <= 2**53 - 1)):
                raise ValueError('LIVE_LOOP_INVALID: script sequence')
            rows.append((row['quantum'], seq, validate_intent(row.get('intent'))))
        return rows

    # --- mailbox: any thread ---------------------------------------------------------------------------------
    def post(self, *, seq=None, intent=..., ack=None, stop=None):
        """Record the newest input (``intent`` None is a release), an acknowledgement, or a stop request."""
        checked = validate_intent(intent) if intent is not ... else ...
        with self._cond:
            matching_ack = ack is not None and ack == self._display_token
            if checked is not ... and checked is not None and checked['kind'] == 'grip' and self._grip_slot is None:
                return False
            if self._steer_slot is not None and checked is not ...:
                # A release is terminal. A late input must never re-arm a stopped gesture or change its hand.
                if (self._intent is None or self._stop is not None or type(seq) is not int or seq <= self._seq
                        or (self._grip_slot is not None and self.clock() >= self._grip_deadline)):
                    return False
                if checked is not None and (checked['kind'] != self._steer_kind or checked['slot'] != self._steer_slot):
                    return False
                if checked is not None and self._intent.get('finishGesture'):
                    return False
                if checked is not None and 'gesture' in self._intent and checked.get('gesture', -1) < self._intent['gesture']:
                    return False
            if seq is not None:
                if type(seq) is not int or not self._seq <= seq <= 2**53 - 1:
                    return False  # An older input than the one held: ignored.
                self._seq = seq
            if checked is not ...:
                self._intent = checked
                if checked is None and self._grip_slot is not None and stop is None:
                    self._grip_release_pending = True
                    movement = self._grip_move_request
                    if movement is not None:
                        from .desktop_bridge import _stock_grip_move_request
                        if _stock_grip_move_request(movement) and movement.cancel_first():
                            self._grip_cancelled_move = movement
                if checked is not None and self._grip_slot is not None and self.real_time:
                    self._grip_deadline = self.clock() + GRIP_LEASE_S
            if matching_ack:
                self._display_token = None
            if stop is not None:
                stop = str(stop)[:200]
                if self._stop is None:
                    self._stop = stop
                # The desktop uses this soft stop only if its sequenced release could not be delivered.
                if stop != HOLD_RELEASED and self._display_stop is None:
                    self._display_stop = stop
            # A stale display token has no effect on delivery or on valid physical input in the same message.
            accepted = ack is None or matching_ack or seq is not None or checked is not ... or stop is not None
            if accepted:
                self._cond.notify_all()
        return accepted

    def stop(self, reason):
        self.post(stop=reason)

    def _deactivate_grip(self):
        return {'slot': self._grip_slot, 'operation': 'deactivate', 'duration': self.quantum}

    def _check_grip_candidate(self, engine, action, check, *, reusable=False):
        """A grip can publish only if its exact resulting state has a checked neutral action."""
        from . import surgical_suction_traction as suction
        hand = self._grip_slot
        if action['slot'] != hand or engine.state['slots'][hand]['instrument'] != suction.INSTRUMENT:
            raise GripAdmissionRefused('The grip instrument changed before commit.')
        if action['operation'] == 'deactivate':
            if not _neutral_grip(engine, hand):
                raise GripAdmissionRefused('The checked deactivation left vacuum or tissue contact active.')
            return
        if action['operation'] not in ('activate', 'move'):
            raise GripAdmissionRefused('The action does not belong to this grip.')
        start = self.clock()
        probe = engine.fork()
        release = self._deactivate_grip()
        result = probe.step(release, check=check)
        self._grip_neutral_check_ms = (self.clock() - start) * 1000.
        if result['status'] != 'accepted' or not _neutral_grip(probe, hand):
            detail = result.get('reason') or 'vacuum or tissue contact remains active'
            raise GripAdmissionRefused('This grip motion has no checked stationary release: ' + detail)
        if reusable:
            recorded, receipt = probe.actions[-1], probe.history[-1]
            if len(probe.actions) != len(engine.actions) + 1 or receipt['stateAfter'] != result['stateId']:
                return None
            probe.actions, probe.history = [], []
            return _CheckedGripRelease(engine, receipt['stateBefore'], release, probe, recorded, receipt, result)
        return None

    def _take_checked_grip_release(self, engine, state_id, action):
        checked = self._checked_grip_release
        if (checked is None or checked.parent is not engine or checked.before_id != state_id
                or checked.requested_action != action):
            return None
        self._checked_grip_release = None
        return checked.restore_ancestry()

    # --- the run: the numerical worker only --------------------------------------------------------------------
    def run(self, session, args, make_request, emit, emit_binary=None):
        """Run quanta until a release, stop or limit; ``emit(payload)`` sends a shown state. Returns the summary.

        With ``emit_binary(kind, job)`` and ``args['stateStream']`` (surgical_state_stream), every committed quantum is
        published at once as a POSE frame and shown states are FIELD frames instead of JSON ``emit`` payloads; ``job``
        is finished bytes or a callable the transport's writer thread encodes (it never reads the engine).
        """
        identity, episode = args['caseHash'], args['expectedEpisodeId']
        cached = session.surgical_sessions.get(identity)
        if cached is None:
            raise ValueError('LIVE_LOOP_STALE: the episode is not open')
        engine = cached[1]
        # The id the bridge's last step returned for this very engine (its sole-writer identity), else the digest.
        known = session.__dict__.get('surgical_step_identity')
        current = known[2] if known is not None and known[0] == identity and known[1] is engine else engine.state_id
        if args.get('expectedStateId') != current:
            raise ValueError('SURGICAL_STATE_STALE: The scene changed. Refresh before applying this action.')
        from . import surgical_world_clock as world_clock
        if not engine.state.get(world_clock.FIELD):
            raise ValueError('LIVE_LOOP_REQUIRES_STEPPING_REVISION_2')
        grip_hand = self._grip_slot
        grip_intent = self._intent if grip_hand is not None else None
        if grip_hand is not None:
            from . import surgical_suction_traction as suction
            from .surgical_engine import MAX_STEPS
            record = cached[2]
            slot = engine.state['slots'].get(grip_hand)
            if (record['branchId'] != episode or episode not in record.get('practiceEpisodes', {})
                    or record['position'] != len(engine.actions)):
                raise ValueError('LIVE_GRIP_STALE: grip requires the exact editable practice endpoint.')
            if (slot is None or slot['instrument'] != suction.INSTRUMENT or not _neutral_grip(engine, grip_hand)
                    or not suction.enabled(engine) or suction.profile(engine)['schema'] != suction.SCHEMA):
                raise ValueError('LIVE_GRIP_UNAVAILABLE: select a neutral Frazier with a declared traction model.')
        state_id = args['expectedStateId']
        token = args.get('viewBase') or ''
        stream = emit_binary is not None and args.get('stateStream') is True
        operator = args.get('projection') == 'operator'
        if stream:
            from . import surgical_state_stream as state_stream
            field_encoder = state_stream.FieldEncoder()
        pose_seq, field_seq = 0, 0
        session.surgical_live_lineage = [engine]
        session.surgical_live_quiet = True
        quantum, quanta, shown = self.quantum, [], []
        newest = None          # the newest state not yet shown: a QuietStep, or a reply already built
        newest_meta = None
        skipped = 0
        shown_seq, shown_at, due = self._seq, -math.inf, -math.inf
        reason, final_outcome, failure = None, None, None
        sim0, ticks0 = _clock_state(engine)
        t0 = self.clock()
        # Real-time pacing base: a quantum starts no earlier than pace + its simulated start. A steer loop's idle wait
        # moves it forward, so the time spent waiting for input is not reported as lag.
        pace = t0
        script = list(self._script)
        stepped = 0            # quanta stepped (actions recorded)
        blocked_gesture, blocked_reason, idle_waits = None, None, []
        sampled_steering = None
        grip_attempted, grip_neutralized = False, grip_hand is not None
        preempted_motion = None
        if grip_hand is not None:
            from .desktop_bridge import BridgeError, _stock_grip_move_request
        index = 0
        sampler = self.stage_sampler
        from . import surgical_bridge
        transaction, last_step = None, None

        def stages_since(before):
            now = sampler()
            return {name: round((value - before.get(name, 0)) / 1e6, 4) for name, value in now.items()
                    if value != before.get(name, 0)}

        def show(final=False):
            nonlocal newest, token, skipped, shown_seq, shown_at, field_seq
            with self._cond:
                if self._display_stop is not None:
                    return False
            stage0 = dict(sampler()) if sampler is not None else None
            started = self.clock()
            if hasattr(newest, 'reply'):
                reply = newest.reply(token, stream=True) if stream else newest.reply(token)
                if chain is not None:
                    metadata_checkpoint()
            else:
                reply = newest
            if operator and isinstance(reply, dict) and 'outcome' in reply:
                # The operator projection: the shown state's outcome is its status and observable class only.
                reply = {**reply, 'outcome': _operator_outcome(reply['outcome'])}
            built = self.clock()
            with self._cond:
                if self._display_stop is not None:
                    return False
                if not acknowledged():
                    raise RuntimeError('LIVE_DISPLAY_SEQUENCE: an earlier live packet still awaits acknowledgement')
                token = reply.get('viewToken') or ''
                self._display_token = token
            shown_at, shown_seq = started, newest_meta['inputSeq']
            meta = {**newest_meta, 'skippedBefore': skipped, 'buildMs': (built - started) * 1000,
                    'sentAtS': built - t0, 'delta': 'viewDelta' in reply}
            if stage0 is not None:
                meta['stagesMs'] = stages_since(stage0)
            shown.append(meta)
            if stream:
                field_seq += 1
                meta['fieldSeq'] = field_seq

                def encode(reply=reply, meta=meta, seq=field_seq):
                    payload = field_encoder.payload(reply, seq=seq, skipped=meta['skippedBefore'],
                                                    build_ms=meta['buildMs'], final=final)
                    return state_stream.frame(state_stream.FIELD, self.loop_id, seq, meta['quantum'],
                                              meta['inputSeq'], payload)
                emit_binary(state_stream.FIELD, encode)
            else:
                emit({'schema': SCHEMA, 'loopId': self.loop_id, **meta, 'reply': reply})
            newest, skipped = None, 0
            return True

        def acknowledged():
            return self._display_token is None

        def wait_for_display():
            deadline = self.clock() + FINAL_ACK_WAIT_S
            with self._cond:
                while not acknowledged():
                    if self._display_stop is not None:
                        return 'interrupted'
                    remaining = deadline - self.clock()
                    if remaining <= 0:
                        return 'timeout'
                    self._cond.wait(remaining)
            return 'acknowledged'

        def wanted():
            # Under the mailbox lock: the newest state may be sent now (DEFAULT_DISPLAY_INTERVAL_S). A state stream
            # shows its accepted poses at once; FIELD frames flow whenever the desktop acknowledged the last one.
            if newest is None or self._display_stop is not None or not acknowledged():
                return False
            now = self.clock()
            return (stream or newest_meta['inputSeq'] != shown_seq or not self.real_time or now < due
                    or now - shown_at >= self.display_interval)

        def step(index, intent, seq, action):
            nonlocal engine, state_id, final_outcome, newest, newest_meta, skipped, stepped, preempted_motion, pose_seq
            nonlocal transaction, last_step
            step_args = {'caseHash': identity, 'command': 'step', 'expectedStateId': state_id,
                         'expectedEpisodeId': episode, 'practiceHistory': 'selected', 'viewBase': token,
                         'action': action}
            if args.get('pialPositionRanges') is True and not stream:
                step_args['pialPositionRanges'] = True
            before, _ = _clock_state(engine)
            stage0 = dict(sampler()) if sampler is not None else None
            started, started_epoch_ms = self.clock(), time.time() * 1000
            request = make_request(index)
            interruptible = (grip_hand is not None and action['operation'] == 'move' and action['slot'] == grip_hand
                             and engine.state['slots'][grip_hand]['active']
                             and engine.state['slots'][grip_hand]['instrument'] == suction.INSTRUMENT
                             and not any(key in engine.__dict__ for key in ('_resident', '_verified_writer', '_provisional'))
                             and _stock_grip_move_request(request)
                             and not reference_paths.use_reference('live-grip-move-preemption'))
            with self._cond:
                if interruptible and self._grip_release_pending:
                    preempted_motion = {'quantum': index, 'inputSeq': seq, 'stateId': state_id, 'phase': 'before-step'}
                    raise _ReleasedGripMove()
                if interruptible:
                    self._grip_move_request = request
                self.current_request = request
            self._grip_neutral_check_ms = 0.
            try:
                result = None
                if transaction is not None:
                    # Admitted once (surgical_bridge.LiveTransaction); None: this quantum takes the ordinary request.
                    result = surgical_bridge.live_transaction_step(session, transaction, step_args, request)
                    if result is None:
                        transaction = None
                if result is None:
                    result = session.execute('surgicalRehearsal', step_args, request, lambda *unused, **kw: None)
                    if hasattr(result, 'reply') and grip_hand is None:
                        transaction = surgical_bridge.LiveTransaction.admit(session, identity, episode)
                last_step = result
            except Exception as error:
                with self._cond:
                    cancelled = self._grip_cancelled_move is request
                if (cancelled and type(error) is BridgeError and error.code == 'CANCELLED'
                        and request.cancelled.is_set() and not request.committing):
                    owned = session.surgical_sessions.get(identity)
                    if (owned is not None and owned[1] is engine and owned[2]['branchId'] == episode
                            and owned[2]['position'] == len(engine.actions)
                            and owned[2]['branches'][episode]['stateId'] == state_id):
                        preempted_motion = {'quantum': index, 'inputSeq': seq, 'stateId': state_id,
                                            'phase': 'before-commit', 'startEpochMs': started_epoch_ms,
                                            'cancelledEpochMs': time.time() * 1000}
                        raise _ReleasedGripMove() from None
                raise
            finally:
                with self._cond:
                    self._grip_move_request = None
                    self._grip_cancelled_move = None
                    self.current_request = None
            if chain is not None:
                # The quantum's end-of-action scene proof, kept for the next quantum (metadata_checkpoint).
                metadata_checkpoint()
            ended = self.clock()
            quiet = hasattr(result, 'reply')
            outcome = result.outcome if quiet else result['outcome']
            final_outcome = outcome
            if outcome.get('status') != 'rejected':
                engine = session.surgical_sessions[identity][1]
                _advance_lineage(session, engine)
                state_id = outcome['stateId'] if quiet else result['view']['stateId']
            sim, ticks = _clock_state(engine)
            # A neutralization may start immediately after a release, without waiting for the next motion tick.
            lag = (started - pace) - (before - sim0)
            stepped += 1
            stop = hold_stop(outcome)
            if self._steer_kind == 'steer' and _cutting_dwell(action, outcome):
                stop = None
            if grip_hand is not None and action['operation'] == 'move':
                lost = next((event for event in outcome.get('events', ())
                             if event.get('kind') == 'suction_hold_released' and event.get('slot') == grip_hand), None)
                if lost is not None:
                    stop = 'Tissue grip released by the engine: ' + str(lost['reason'])
            row = {'quantum': index, 'inputSeq': seq, 'kind': intent['kind'], 'status': outcome.get('status'),
                   'stateId': state_id, 'startS': started - t0, 'endS': ended - t0, 'stepMs': (ended - started) * 1000,
                   'simulatedS': sim - sim0, 'worldTicks': ticks - ticks0, 'lagS': lag,
                   'startEpochMs': started_epoch_ms, 'outcomeClass': _outcome_class_name(outcome)}
            if intent['kind'] in STEERING_KINDS:
                accepted = engine.state['slots'][intent['slot']]['position']
                target = intent.get('target')
                row.update(operation=action['operation'], stop=stop, acceptedTipRasMm=list(accepted),
                           targetGapMm=0. if target is None else float(
                               np.linalg.norm(np.subtract(target['position'], accepted))))
            if intent['kind'] == 'grip':
                row['neutralCheckMs'] = self._grip_neutral_check_ms
            quanta.append(row)
            if newest is not None:
                skipped += 1
            newest = result
            newest_meta = {'quantum': index, 'inputSeq': seq, 'stateId': state_id, 'simulatedS': sim - sim0,
                           'lagS': lag, 'status': outcome.get('status'), 'startEpochMs': started_epoch_ms,
                           'committedEpochMs': started_epoch_ms + (ended - started) * 1000}
            if intent['kind'] in STEERING_KINDS:
                newest_meta.update(stop=stop, operation=action['operation'])
            if stream:
                # The accepted pose of this quantum's committed state (a refusal's is the unchanged prior state), at
                # once: never interpolated, never throttled.
                pose_seq += 1
                pose_meta = {**newest_meta, 'operation': action['operation'], 'outcome': outcome}
                payload = state_stream.pose_payload(engine, pose_meta, flags=state_stream.BEHIND if lag > 0 else 0)
                emit_binary(state_stream.POSE, state_stream.frame(state_stream.POSE, self.loop_id, pose_seq, index, seq,
                                                                  payload))
                row['poseSeq'] = pose_seq
                row['poseMs'] = (self.clock() - ended) * 1000
            if stage0 is not None:
                row['stagesMs'] = stages_since(stage0)
            return quiet, outcome, sim, stop

        if grip_hand is not None:
            session.surgical_live_grip = self
        # One scene-metadata scope for the whole loop: each quantum and each shown state ends with the proof an
        # action's scope ends with, and the next quantum's checks are answered from it (surgical_scene.
        # metadata_checkpoint). RESECTIONLAB_REFERENCE_PATHS=live-metadata-chain proves per action as before.
        chain = None
        if not reference_paths.use_reference('live-metadata-chain'):
            from .surgical_scene import metadata_checkpoint, metadata_scope, metadata_scope_open
            if not metadata_scope_open():
                chain = metadata_scope()
                chain.__enter__()
        try:
            while True:
                with self._cond:
                    while script and script[0][0] <= index and (self._steer_slot is None or self._intent is not None):
                        _, seq, intent = script.pop(0)
                        self._intent = intent
                        if seq is not None:
                            self._seq = seq
                    if self._stop is not None:
                        reason = self._stop
                        break
                    if grip_hand is not None and self.clock() >= self._grip_deadline:
                        reason = 'Grip input expired.'
                        break
                    intent, seq = self._intent, self._seq
                if intent is None:
                    reason = HOLD_RELEASED
                    break
                finishing = intent.get('finishGesture', False)
                gesture = _gesture(intent, seq)
                aim = (gesture, intent.get('target'), intent.get('pivot'))
                if finishing and aim == sampled_steering:
                    reason = HOLD_RELEASED
                    break
                neutral_seconds = quantum if grip_hand is not None else 0.
                if stepped * quantum + quantum + neutral_seconds > self.max_seconds + 1e-9:
                    reason = 'Time limit reached. Hold again to continue.'
                    break
                slot = engine.state['slots'].get(intent['slot'])
                if slot is None or (intent['kind'] == 'grip' and grip_hand is None) or (self._steer_slot is not None
                                    and (intent['kind'] != self._steer_kind or intent['slot'] != self._steer_slot)):
                    reason = 'Practice state changed.'
                    break
                if intent['kind'] == 'steer' and slot['active']:
                    # Ordinary moves of a latched instrument also apply. Steer requires an explicit Space press
                    # for each apply quantum, so the controller cannot inherit a latch from a separate action.
                    reason = 'Deactivate the selected instrument before steering.'
                    break
                steering = steer_pose(slot, intent, quantum) if intent['kind'] in STEERING_KINDS else None
                if grip_hand is not None:
                    if len(engine.actions) >= MAX_STEPS - 1:
                        reason = 'The action limit reserves one action to release the grip.'
                        break
                    if steering[2] is not None:
                        reason = steering[2]
                        break
                    if not grip_attempted:
                        control = {**slot, 'parameters': {**slot['parameters'], **intent['parameters']}}
                        if suction.aspiration(engine, engine.parameters(control)) <= 0.:
                            reason = 'Set a positive suction vacuum to grip tissue.'
                            break
                        action = {'slot': grip_hand, 'operation': 'activate', 'duration': quantum,
                                  'parameters': dict(intent['parameters'])}
                        grip_attempted = True
                    else:
                        action = quantum_action(slot, intent, quantum, steering=steering)
                    grip_intent = intent
                else:
                    action = quantum_action(slot, intent, quantum, steering=steering)
                contact = steering is not None and gesture == blocked_gesture
                if steering is not None and (action is None or contact):
                    # Nothing to ask the engine for: the target is reached and the tool does not act, the target cannot
                    # be asked for, or the engine stopped the tool and the request has not changed since. No action
                    # is recorded and simulated time does not advance; wait for new input.
                    why = blocked_reason if contact else steering[2] or 'Target reached.'
                    if finishing:
                        reason = HOLD_RELEASED if why == 'Target reached.' else why
                        break
                    after = quanta[-1]['quantum'] if quanta else -1
                    waited_from = self.clock()
                    if not self.real_time:
                        if not idle_waits or (idle_waits[-1]['inputSeq'], idle_waits[-1]['reason']) != (seq, why):
                            idle_waits.append({'afterQuantum': after, 'inputSeq': seq, 'wallS': 0., 'reason': why})
                        if not script:
                            reason = 'Idle.'
                            break
                        index += 1
                        continue
                    deadline = waited_from + STEER_IDLE_LIMIT_S
                    while True:
                        with self._cond:
                            def input_changed():
                                return (self._stop is not None or self._intent is None or self._intent.get('finishGesture') or
                                        (_gesture(self._intent, self._seq) != gesture if contact else self._seq != seq))

                            while (not input_changed() and not (newest is not None and acknowledged())
                                   and (remaining := deadline - self.clock()) > 0):
                                self._cond.wait(remaining)
                            changed = input_changed()
                            ready = newest is not None and acknowledged()
                        if ready and not changed:
                            show()
                            continue
                        break
                    resumed = self.clock()
                    idle_waits.append({'afterQuantum': after, 'inputSeq': seq, 'wallS': resumed - waited_from, 'reason': why})
                    if not changed:
                        reason = 'Idle.'
                        break
                    sim_now, _ = _clock_state(engine)
                    pace = max(pace, resumed - (sim_now - sim0))
                    index += 1
                    continue
                quiet, outcome, sim, stop = step(index, intent, seq, action)
                if grip_hand is not None and stop is not None:
                    reason = outcome.get('reason') or stop
                    break
                if not quiet or outcome.get('status') == 'rejected':
                    # A refusal (or any step the bridge answered in full) already holds its reply and is final.
                    reason = stop or 'Practice state changed.'
                    break
                if finishing:
                    reason = outcome.get('reason') or stop or HOLD_RELEASED
                    break
                if steering is not None:
                    sampled_steering = aim
                if stop is not None and intent['kind'] == 'steer':
                    # The engine stopped the tool short of the request: recorded and shown; wait for a new request.
                    blocked_gesture, blocked_reason = gesture, stop
                elif stop is not None:
                    reason = stop
                    break
                due = pace + (sim - sim0)
                with self._cond:
                    ready = wanted()
                if ready:
                    show()
                index += 1
                # Real time: the next quantum starts no earlier than its simulated start on the wall clock. While
                # waiting, an acknowledgement shows the newest state at once; input is sampled when the quantum starts.
                while self.real_time:
                    waited_at = self.clock()
                    with self._cond:
                        while (self._stop is None and not (newest is not None and acknowledged())
                               and (self._steer_slot is None or self._intent is not None)
                               and (remaining := min(due, self._grip_deadline) - self.clock()) > 0):
                            self._cond.wait(remaining)
                        ready = wanted()
                    if quanta:
                        quanta[-1]['waitMs'] = quanta[-1].get('waitMs', 0.) + (self.clock() - waited_at) * 1000
                    if not ready:
                        break
                    show()
        except _ReleasedGripMove:
            with self._cond:
                reason = self._stop or HOLD_RELEASED
        except GripAdmissionRefused as error:
            reason = str(error)
        except Exception as error:  # noqa: BLE001 - still neutralize a grip before propagating a failure
            failure = error
        try:
            if grip_hand is not None:
                with self._cond:
                    self._intent = None
                    release_seq = self._seq
            if grip_attempted:
                owned = session.surgical_sessions.get(identity)
                if (owned is None or owned[2]['branchId'] != episode or owned[2]['position'] != len(owned[1].actions)
                        or owned[1].state['slots'][grip_hand]['instrument'] != suction.INSTRUMENT):
                    raise ValueError('LIVE_GRIP_CLEANUP_STALE: the grip no longer owns the selected hand.')
                if owned[1] is not engine:
                    # If step committed and then raised, recover only its direct successor from this same run.
                    receipt = owned[1].history[-1]
                    if (len(owned[1].actions) != len(engine.actions) + 1 or receipt['stateBefore'] != state_id
                            or receipt['action']['slot'] != grip_hand or receipt['action']['operation'] not in ('activate', 'move')
                            or owned[2]['branches'][episode]['stateId'] != receipt['stateAfter']):
                        raise ValueError('LIVE_GRIP_CLEANUP_STALE: the committed state is outside the grip lineage.')
                    engine, state_id = owned[1], receipt['stateAfter']
                    _advance_lineage(session, engine)
                    newest = None
                if owned[2]['branches'][episode]['stateId'] != state_id:
                    raise ValueError('LIVE_GRIP_CLEANUP_STALE: the committed state changed.')
                grip_neutralized = _neutral_grip(engine, grip_hand)
                if not grip_neutralized:
                    terminal = max(index, quanta[-1]['quantum'] + 1 if quanta else 0)
                    step(terminal, grip_intent, release_seq, self._deactivate_grip())
                    grip_neutralized = _neutral_grip(engine, grip_hand)
                    if not grip_neutralized:
                        reason = 'Grip deactivation was refused: ' + str(final_outcome.get('reason'))
            if failure is None:
                # The engine is already stopped, including an owned grip's recorded deactivation. The display
                # holds its prior submission until that exact fence is acknowledged or the stream is abandoned.
                display_status = wait_for_display()
                if display_status == 'acknowledged' and newest is not None:
                    display_status = wait_for_display() if show(final=True) else 'interrupted'
                with self._cond:
                    pending = None if acknowledged() else {key: shown[-1][key] for key in ('quantum', 'stateId')}
                    display_reason = self._display_stop if display_status == 'interrupted' else None
                if display_status == 'timeout':
                    display_reason = 'LIVE_DISPLAY_ACK_TIMEOUT'
                display = {'status': display_status, 'reason': display_reason, 'pending': pending,
                           'ackTimeoutSeconds': FINAL_ACK_WAIT_S}
            if chain is not None and failure is None:
                closing, chain = chain, None
                closing.__exit__(None, None, None)
        except Exception as error:  # noqa: BLE001 - reported in the summary, then re-raised by the caller
            failure = error
        finally:
            if chain is not None:
                # Ending on a failure: the scope is left without its final proof, as an action's scope is.
                chain.__exit__(RuntimeError, RuntimeError('live loop ended'), None)
            if stream:
                emit_binary(state_stream.END, state_stream.frame(state_stream.END, self.loop_id, pose_seq, index, self._seq,
                                                                 b''))
            session.__dict__.pop('surgical_live_quiet', None)
            session.__dict__.pop('surgical_live_lineage', None)
            session.__dict__.pop('surgical_live_grip', None)
            self._checked_grip_release = None
            self.current_request = None
        if failure is not None:
            raise failure
        if getattr(last_step, 'complete', None) is not None:
            # The final outcome as step returns it (a transaction quantum adds its metrics when shown or here).
            last_step.complete()
        wall = self.clock() - t0
        sim, ticks = _clock_state(engine)
        return {'schema': SCHEMA, 'loopId': self.loop_id, 'reason': reason, 'outcome': final_outcome,
                'stateId': state_id, 'quantumSeconds': quantum, 'realTime': self.real_time,
                'quanta': quanta, 'shown': shown, 'wallSeconds': wall, 'simulatedSeconds': sim - sim0,
                'worldTicks': ticks - ticks0, 'viewToken': token, 'idle': idle_waits, 'display': display,
                **({'stateStream': {'schema': state_stream.SCHEMA, 'poses': pose_seq, 'fields': field_seq}}
                   if stream else {}),
                # What an operator may be shown about the final outcome: its status and an observable class, never
                # the refusal text (which can name hidden material; docs/rl-observation-gap.md).
                'operatorOutcome': _operator_outcome(final_outcome),
                **({'gripNeutralized': grip_neutralized} if grip_hand is not None else {}),
                **({'preemptedMotion': preempted_motion} if preempted_motion is not None else {})}


# --- persistent episode of stepping revision 3 (resectionlab.episode-stream.v1) ---------------------------------------
# A revision-3 practice episode runs ONE persistent loop (surgical_episode_loop.EpisodeLoop) for as long as it is open,
# on the sidecar's numerical worker (the single writer), paced at the world rate. Its input is a mailbox of commands
# that any thread may post while it runs:
#
#   setGoal {goal}         a goal per slot (surgical_episode_loop.validate_goal); replaces that slot's goal
#   cancelGoal {slot}      ends that slot's goal
#   episodeAck {revision, reason?}  the newest FIELD revision the consumer has applied (its base for later records), and
#                          why it could not use the cavity wall sent with it (the native episode starts that wall anew)
#   saveEpisode {path}     commit at a boundary and write the case package the existing way (saveCase); the loop
#                          then continues, with real-time pacing re-anchored (the pause is not owed)
#   stopEpisode {reason}   commit what ran and end the loop (leave)
#
# Revision-2 episodes keep the gesture loops (LiveLoop) untouched; an episode refuses any other revision.
#
# Publication per tick, built from engine.state on the loop thread, never from the JSON view:
#
# * POSE (state_stream.POSE) every tick: frame seq and quantum = the tick's revision integer; the accepted poses, the
#   world tick count and simulated time; the state id bytes only on the first tick after a commit boundary (zero
#   otherwise); the BEHIND flag while the loop owes ticks.
# * FIELD (state_stream.FIELD with field records, resectionlab.field-records.v1) on a tick where a typed field
#   changed, and again every FIELD_RESEND_TICKS ticks while the acknowledged base predates the newest change. Every
#   record is CUMULATIVE against the consumer's acknowledged base (the FIELD header's base token is that tick
#   revision; each record's base is the field's revision in that base), never against the previous message. A
#   consumer that falls behind therefore applies only the newest FIELD message to the base it acknowledged and
#   skips everything older; it keeps the buffers of each base it acknowledged until a message names a newer base.
# * commit events (JSON) carry the canonical state id, only at commit boundaries.
#
# The typed fields published per tick: ``removed`` (monotone, so its length is its change key), ``fluid``,
# ``deformation`` (as displayed: exposure_geometry.local_deformation), and two displayed geometries derived from the
# deformation, sampled together every PIAL_PUBLISH_INTERVAL_S of simulated time (0: every tick; declared in the
# started event): ``moved`` (moved_pairs, the view's three sources) and the registered pial positions as the stable
# rows of a PialBand.
EPISODE_STREAM = 'resectionlab.episode-stream.v1'
EPISODE_COMMANDS = ('setGoal', 'cancelGoal', 'episodeAck', 'saveEpisode', 'stopEpisode', 'requestView', 'pauseEpisode',
                    'resumeEpisode')
# The ticks a pause may spend on the ordinary ``deactivate`` of the active hands (a deactivate goal takes two: its control
# and the tick that ends it).
PAUSE_DEACTIVATE_TICKS = 6
EPISODE_CONTROL_TRACE = 'resectionlab.episode-controls.v1'
EPISODE_RATE_WINDOW_S = 1.0
EPISODE_MAX_WALL_S = 3600.
# While the consumer's acknowledged base is older than the newest field change and nothing newer was sent for this
# many ticks, the cumulative records are sent again: a consumer that lost the message with the newest change converges.
# Half a second at 40 Hz: at 4 ticks a 3.9 MB FULL pial record (a brain-shift settling step moves most of the band)
# was sent twice before its acknowledgement could arrive (CTRL_1277, December 11).
FIELD_RESEND_TICKS = 20
# The registered pial positions (and moved) are sampled for publication at most once per this much simulated time:
# on a real head the pial projection costs about 50 ms (p95) on a quantum tick whose motion invalidates its memo
# (the cut-boundary single transport), the band rows 58 ms with it, and moved 11 ms (CTRL_1277, December 11), against
# a 25 ms tick. Between samples the consumer holds the last sampled rows; the cadence is declared in the stream
# (``fieldIntervalsSeconds``) and the content of every sample is exact.
PIAL_PUBLISH_INTERVAL_S = 0.25
VIEW_FIELD_INTERVAL_S = 0.25
_SLOW_VIEW_FIELDS = {'vesselLumenV1': 1.5}
EXPOSURE_FIELD = 'operativeExposureV1'
_FIELD_RING = 64


class PialBand:
    """The registered pial positions of one episode as STABLE ROWS: one row (u32 vertex id, f32 voxel xyz bits) per
    vertex of the band, in a fixed order for the episode, so that a change in which vertices moved is a row diff.

    The band starts as every vertex the projection can move (``PialSurface.motion_vertices``, ascending); a vertex
    moved outside it (the cut-boundary single transport of removal field revision 2 moves rest vertices of its
    patch) is appended at the end and keeps its row for the rest of the episode. A row holds the vertex's exact
    current voxel position: the view's float32 position when it moved, its rest float32 position otherwise, so the
    rows say exactly what the sparse packet says (positions by vertex over the rest surface). Same dense U32 width-4
    layout as ``state_stream.PIAL_POSITIONS``. ``RESECTIONLAB_REFERENCE_PATHS=episode-pial-sparse`` publishes the
    view's sparse packet rows instead (a change in the moved set is then a FULL record).
    """

    def __init__(self, engine):
        from . import surgical_pial_boundary as pial
        self.surface = pial._surface(engine.scene)
        vertices = np.asarray(self.surface.motion_vertices, np.int64)
        self.rest = self._rest_rows(vertices)
        self._overlay = not any(reference_paths.use_reference(name) for name in
                                ('episode-pial-display-rows', 'episode-pial-band-overlay'))
        if self._overlay:
            self._index = np.full(len(self.surface.ijk), -1, np.int64)
            self._index[vertices] = np.arange(len(vertices))
        else:
            self._lookup(vertices)
        self.projection, self.key, self.buffer = None, 0, None

    def _rest_rows(self, vertices):
        rows = np.empty((len(vertices), 4), '<u4')
        rows[:, 0] = vertices
        rows[:, 1:] = np.ascontiguousarray(self.surface.ijk[vertices], '<f4').view('<u4')
        return rows

    def _lookup(self, vertices):
        self.vertices = vertices
        self._order = np.argsort(vertices, kind='stable')
        self._sorted = vertices[self._order]

    def _rows_of(self, changed):
        at = np.searchsorted(self._sorted, changed).clip(0, max(len(self._sorted) - 1, 0))
        found = self._sorted[at] == changed if len(self._sorted) else np.zeros(len(changed), bool)
        if not found.all():
            extra = np.unique(changed[~found])
            self.rest = np.concatenate((self.rest, self._rest_rows(extra)))
            self._lookup(np.concatenate((self.vertices, extra)))
            return self._rows_of(changed)
        return self._order[at]

    def rows(self, engine, timings=None):
        """``(change key, rows)`` for the exact current voxel projection."""
        from . import surgical_pial_boundary as pial
        if self._overlay:
            base_vertices, base_voxels, patch = pial.episode_position_layers(engine, self.surface, timings)
            buffer = self._overlay_rows(base_vertices, base_voxels, patch)
            self.key, self.buffer = self.key + 1, buffer
            return self.key, self.buffer
        if reference_paths.use_reference('episode-pial-display-rows'):
            projection = pial._motion_result(engine, self.surface)
            if projection is self.projection:
                return self.key, self.buffer
            if isinstance(projection, pial._PackedMotion):
                voxels, changed = projection.ijk, projection.vertices
            else:
                _, ijk, changed, _ = projection
                voxels = ijk[changed]
        else:
            changed, voxels = pial.episode_positions(engine, self.surface)
            projection = None
        changed = np.asarray(changed, np.int64)
        rows = self._rows_of(changed)
        buffer = self.rest.copy()
        buffer[rows, 1:] = np.ascontiguousarray(voxels, '<f4').view('<u4')
        self.projection, self.key, self.buffer = projection, self.key + 1, buffer
        return self.key, buffer

    def _overlay_rows(self, base_vertices, base_voxels, patch):
        # The base projection moves only motion_vertices. The transport can move extras and can also
        # return a moved base vertex to rest. Both cases keep the band's existing row order.
        if patch is not None:
            vertices, voxels = patch
            rest = self.surface.ijk[vertices]
            moving = np.any(voxels != rest, axis=1)
            extra = vertices[moving & (self._index[vertices] < 0)]
            self._index[extra] = len(self.rest) + np.arange(len(extra))
            if len(extra):
                self.rest = np.concatenate((self.rest, self._rest_rows(extra)))
            inside = self._index[vertices] >= 0
            patched = np.where(moving[:, None], voxels, rest)[inside]
        buffer = self.rest.copy()
        buffer[self._index[base_vertices], 1:] = np.ascontiguousarray(base_voxels, '<f4').view('<u4')
        if patch is not None:
            buffer[self._index[vertices[inside]], 1:] = np.ascontiguousarray(patched, '<f4').view('<u4')
        return buffer


def moved_pairs(engine):
    """The view's ``moved`` (SurgicalEngine.view, the same three sources in the same order) as (n, 2) int32 rows,
    or None when it is empty. Built from engine.state on the loop thread; equal to ``engine.view()['moved']``."""
    from . import surgical_state_stream as stream
    state, scene = engine.state, engine.scene
    moved = []
    removed = None
    for hold in [*state['holds'].values(), *state.get('detachedFragments', [])]:
        if not any(hold['offset']):
            continue
        removed = set(state['removed']) if removed is None else removed
        for i in hold['cells']:
            if i in removed:
                continue
            target = np.asarray(np.unravel_index(i, scene.shape)) + hold['offset']
            moved.append([i, int(np.ravel_multi_index(target, scene.shape))])
    if 'deformation' in state:
        from .surgical_physics_v2 import raster
        moved.extend(raster(engine, brain_shift=False))
    if engine._operative:
        from . import surgical_operative_exposure as exposure
        moved.extend([int(a), int(b)] for a, b in exposure.moved(engine))
    return stream.typed_value(stream.MOVED_PAIRS, moved) if moved else None


def _field_sources(engine, *, pial=True, band=None, moved=True, timings=None, cortex=None):
    """``{field id: (change key, thunk -> typed buffer or None)}`` of the typed fields present in ``engine.state``.

    ``pial`` False leaves the pial positions out of this sample (``pial_interval_s``); ``band`` (a PialBand) gives
    them as stable rows, else they are the view's sparse packet rows. ``moved`` False leaves ``moved`` out."""
    from . import surgical_state_stream as stream
    state = engine.state
    out = {}
    removed = state.get('removed')
    if cortex is not False and type(removed) is list:
        out[stream.REMOVED_CELLS] = (len(removed), lambda: stream.typed_value(stream.REMOVED_CELLS, removed))
    fluid = state.get('fluid')
    if cortex is not True and type(fluid) is dict and fluid:
        out[stream.FLUID_CELLS] = (fluid, lambda: stream.typed_value(stream.FLUID_CELLS, fluid))
    if cortex is not False and state.get('deformation'):
        from .surgical_exposure_geometry import local_deformation
        started = time.perf_counter() if timings is not None else None
        field = local_deformation(engine)
        if timings is not None:
            timings['deformationProject'] = (time.perf_counter() - started) * 1e3
        if field:
            out[stream.DEFORMATION_ROWS] = (field, lambda: stream.typed_value(stream.DEFORMATION_ROWS, field))
    if moved:
        # The view's sources of moved (surgical_view_delta.DEPENDS['moved']): equal sources give equal rows, so an
        # unchanged sample costs one comparison, not a raster. Transitions copy state containers and never edit a
        # committed one, so the held key's objects stay as they were.
        key = (len(state['removed']), state['holds'], state.get('detachedFragments'), state.get('deformation'),
               state.get('operativeExposureV1'))
        out[stream.MOVED_PAIRS] = (key, lambda: moved_pairs(engine))
    if pial and stream.PIAL in state:
        started = time.perf_counter() if timings is not None else None
        if band is not None:
            key, rows = band.rows(engine, timings)
            out[stream.PIAL_POSITIONS] = (('band', key), lambda: rows)
        else:
            from .surgical_pial_boundary import view as pial_view
            packet = pial_view(engine)
            out[stream.PIAL_POSITIONS] = (packet.get(stream.PIAL_FIELD),
                                          lambda: stream.typed_value(stream.PIAL_POSITIONS, packet))
        if timings is not None:
            timings['pialProject'] = (time.perf_counter() - started) * 1e3
    return out


def _same_key(a, b):
    try:
        return a == b
    except ValueError:  # an array-valued key: compare exactly by recomputation instead
        return False


class MaterialWall:
    """One episode's packed material wall, preserving the source cell order of the boundary view."""

    def __init__(self, engine):
        from . import surgical_material_boundary as boundary
        from . import surgical_removal_field as rf

        field = rf.state(engine)
        declaration = field['declaration']
        self.frame = rf._frame(engine, declaration['subSamplesPerAxis'])
        self.tab = boundary.table(engine)
        law = rf.material_boundary(engine)
        front = boundary._front_field(field)
        self.label = boundary.label_boundary.declaration(engine) is not None
        self.width = 1 + (3 * self.frame.count // 4 if self.label
                          else self.frame.words + 2 * (self.frame.count // 4))
        self.metadata = {
            'schema': boundary.VIEW_SCHEMA_3 if self.label else boundary.VIEW_SCHEMA_2 if front else boundary.VIEW_SCHEMA,
            'materialBoundary': law, 'sceneId': engine.scene.identity, 'shape': list(self.frame.shape),
            'affine': self.frame.affine.tolist(), 'subSamplesPerAxis': self.frame.n, 'wordBits': rf.WORD_BITS,
            'bitOrder': rf.BIT_ORDER, 'pialDistanceQuantumMm': self.tab.quantum, 'bandMm': declaration['bandMm'],
            'pialDistanceEncoding': 'int8, value*q mm, positive inside material; clamp +-127',
            'pialDigests': field['materialBoundaryV1']['pialDigests'], 'declaration': copy.deepcopy(declaration),
            'wallLayout': 'label-wall-v1' if self.label else 'material-mask-v1', 'wallRowWords': self.width}
        if front:
            self.metadata.update(
                uncutDistanceQuantumMm=self.tab.quantum,
                uncutDistanceEncoding='int8, value*q mm signed distance to the carved solids, positive in '
                                      'uncut material; clamp +-127; row element 4, null = +127',
                interpolation='linear on the six-tetrahedron split of each sub-sample lattice cube '
                              '(corner c = 4*di + 2*dj + dk; tetrahedra 0137 0157 0237 0267 0457 0467)')
        if law == boundary.LAW_3:
            self.metadata['contactPrimitive'] = boundary.POLYTOPE_PRIMITIVE
        self.buffer = (np.empty(0, '<i4'), np.empty((0, self.width), '<u4'))
        self.build_ms = []
        self.changes = self.fallbacks = self.none = self.fallback_rows = self.fallback_bytes = 0
        self.fallback_revisions = []
        self.membership_checks = 0
        self.none_causes = Counter()
        if self.label:
            self.metadata.update(labelBoundary=dict(field['materialBoundaryV1']['labelBoundary']),
                                 pialDistanceEncoding='row element 4: int8 g (folded pia and label boundary), null = +127',
                                 uncutDistanceEncoding='row element 3: int8 f (uncut material), null = +127')
            self.buffer = self.full_label_wall(engine)
            self.cursor = boundary.wall_cursor(engine)
            self.inputs = self.label_inputs(engine)
        else:
            self.coverage = Counter()
            self.pia = {}
            self.inputs = ({}, (), (), {})
            self.owned_mask = boundary.owned_mask_wall(field)
            self.cursor = None
            if self.owned_mask:
                self._rebuild_mask(engine)
            else:
                self._sample_mask_reference(engine)

    def full_label_wall(self, engine):
        from . import surgical_material_boundary as boundary
        keys = boundary.wall_cells(engine)
        return keys.astype('<i4'), self._label_rows(engine, keys)

    def _label_rows(self, engine, keys):
        from . import surgical_material_boundary as boundary
        labels, vacant, f, g, carrier = boundary.wall_rows(engine, keys)
        rows = np.empty((len(keys), self.width), '<u4')
        rows[:, 0] = labels | (vacant.astype(np.uint32) << 16)
        for flag, start, channels, default in zip((17, 18, 19), (1, 1 + self.frame.count // 4,
                                                               1 + self.frame.count // 2),
                                                  (f, g, carrier), (127, 127, -1), strict=True):
            rows[:, 0] |= np.all(channels == default, axis=1).astype(np.uint32) << flag
            rows[:, start:start + self.frame.count // 4] = np.ascontiguousarray(channels).view('<u4')
        return rows

    def label_inputs(self, engine):
        from . import surgical_material_boundary as boundary
        from . import surgical_removal_field as rf
        field, state = rf.state(engine), engine.state
        fracture = state.get('tissueMechanicsV3', {}).get('fracture', {}).get('fragments')
        owned = ((type(field.store), field.store.stamp) if boundary.owned_mask_wall(field)
                 else (field['cells'], field['emptied'], field.get(boundary.UNCUT)))
        return (owned, state['removed'], state['holds'],
                state.get('detachedFragments'), state.get('deformation'), state.get('brainShiftV1'),
                state.get('operativeExposureV1'), fracture)

    def sample_label(self, engine, inputs, *, defer_membership=False):
        """Update dirty rows, or return False on a lost cursor. Membership checks can be deferred to a snapshot."""
        from . import surgical_material_boundary as boundary
        self.changes += 1
        delta = boundary.wall_changes(engine, self.cursor)
        if delta is None:
            self.none += 1
            cause = ('reference' if reference_paths.use_reference(boundary.WALL_JOURNAL_REFERENCE)
                     else 'no-cursor' if self.cursor is None
                     else 'cursor-invalidated')
            self.none_causes[cause] += 1
            return False
        keys, kinds, _, self.cursor = delta
        self.inputs = inputs
        dropped = keys[(kinds & boundary.DROPPED) != 0]
        if len(dropped) and defer_membership:
            return keys, dropped
        if len(keys) or len(dropped):
            self._merge(*self.label_edits(engine, keys, dropped))
        return True

    def label_edits(self, engine, keys, dropped):
        from . import surgical_material_boundary as boundary
        if len(dropped):
            dropped = dropped[~np.isin(dropped, boundary.wall_cells(engine), assume_unique=True)]
            keys = keys[~np.isin(keys, dropped, assume_unique=True)]
        return keys, self._label_rows(engine, keys), dropped

    def _mask_rows(self, engine, keys, removed, stored):
        from . import surgical_material_boundary as boundary
        from . import surgical_removal_field as rf
        count, words = self.frame.count, self.frame.words
        rows = np.empty((len(keys), self.width), '<u4')
        if not len(keys):
            return rows
        masks, _ = boundary.current_masks_and_radii(engine, rf.state(engine), self.frame, keys)
        masks[np.isin(keys, list(removed))] = False
        labels = engine.scene.labels.ravel()[keys]
        rows[:, 0] = labels.astype(np.uint32) | (masks.all(axis=1).astype(np.uint32) << 16)
        bits = np.zeros((len(keys), words * 4), np.uint8)
        bits[:, :count // 8] = np.packbits(masks, axis=1, bitorder='little')
        rows[:, 1:1 + words] = bits.view('<u4')
        rows[masks.all(axis=1), 1:1 + words] = 0

        missing = [key for key in keys.tolist() if key not in self.pia]
        if missing:
            status, _, values = self.tab.info(missing)
            for key, state, value in zip(missing, status, values, strict=True):
                self.pia[key] = (value.astype(np.int8).view('<u4')
                                 if state in (boundary.CLIPPED, boundary.EXTERIOR, boundary.UNKNOWN)
                                 and np.any(value != 127) else None)
        distance_words = count // 4
        null_word = 0x7f7f7f7f
        for i, key in enumerate(keys.tolist()):
            pia, uncut = self.pia[key], stored.get(str(key))
            rows[i, 0] |= (0 if pia is not None else 1 << 17) | (0 if uncut is not None else 1 << 18)
            rows[i, 1 + words:1 + words + distance_words] = pia if pia is not None else null_word
            rows[i, 1 + words + distance_words:] = uncut if uncut is not None else null_word
        return rows

    def _rebuild_mask(self, engine):
        from . import surgical_material_boundary as boundary
        from . import surgical_removal_field as rf

        self.cursor = boundary.wall_cursor(engine)
        if self.cursor is None:
            self.buffer = self.buffer[0][:0], self.buffer[1][:0]
            self.coverage.clear()
            self.inputs = ({}, (), (), {})
            self._sample_mask_reference(engine)
            return
        keys = self.cursor.band.astype('<i4')
        removed = set(engine.state['removed'])
        uncut = rf.state(engine).get(boundary.UNCUT, {})
        self.buffer = keys, self._mask_rows(engine, keys, removed, uncut)

    def sample_mask(self, engine, revision=None):
        """Read the owned rows changed since this wall, or rebuild after a lost cursor."""
        from . import surgical_material_boundary as boundary
        from . import surgical_removal_field as rf

        if not self.owned_mask:
            self._sample_mask_reference(engine)
            return
        self.changes += 1
        delta = boundary.wall_changes(engine, self.cursor)
        if delta is None:
            self.none += 1
            self.fallbacks += 1
            self.none_causes['cursor-invalidated'] += 1
            if revision is not None:
                self.fallback_revisions.append(revision)
            self._rebuild_mask(engine)
            self.fallback_rows += len(self.buffer[0])
            self.fallback_bytes += sum(array.nbytes for array in self.buffer)
            return
        changed, _, _, self.cursor = delta
        if not len(changed):
            return
        keep = np.isin(changed, self.cursor.band)
        keys, dropped = changed[keep], changed[~keep]
        field = rf.state(engine)
        removed = set(engine.state['removed'])
        uncut = field.get(boundary.UNCUT, {})
        self._merge(keys, self._mask_rows(engine, keys, removed, uncut), dropped)

    def _sample_mask_reference(self, engine):
        """Incremental mask wall. Update membership only around added or dropped edit seeds."""
        from . import surgical_material_boundary as boundary
        from . import surgical_removal_field as rf
        field = rf.state(engine)
        previous_masks, previous_emptied, previous_removed, previous_uncut = self.inputs
        masks, emptied, removed = field['cells'], tuple(field['emptied']), tuple(engine.state['removed'])
        uncut = field.get(boundary.UNCUT, {})
        current = (masks, emptied, removed, uncut)
        if _same_key(current, self.inputs):
            return
        self.inputs = (masks.copy(), emptied, removed, uncut.copy())
        old_sites = set(map(int, previous_masks)) | set(previous_emptied) | set(previous_removed)
        new_sites = set(map(int, masks)) | set(emptied) | set(removed)
        dirty, dropped = set(), set()
        for site in old_sites - new_sites:
            for cell in boundary._band_of(engine, {site}).tolist():
                self.coverage[cell] -= 1
                if not self.coverage[cell]:
                    del self.coverage[cell]
                    dropped.add(cell)
        for site in new_sites - old_sites:
            for cell in boundary._band_of(engine, {site}).tolist():
                if cell not in self.coverage:
                    dirty.add(cell)
                self.coverage[cell] += 1
        dirty.update(set(removed).symmetric_difference(previous_removed))
        for old, new in ((previous_masks, masks), (previous_uncut, uncut)):
            dirty.update(int(key) for key in old.keys() | new.keys() if old.get(key) != new.get(key))
        keys = np.asarray(sorted(dirty.intersection(self.coverage)), dtype='<i4')
        evicted = np.asarray(sorted(dropped.difference(self.coverage)), dtype='<i4')
        if len(keys) or len(evicted):
            self._merge(keys, self._mask_rows(engine, keys, set(removed), uncut), evicted)

    def _merge(self, keys, rows, dropped):
        old_keys, old_rows = self.buffer
        keep = ~np.isin(old_keys, np.concatenate((keys, dropped)), assume_unique=True)
        keys = np.concatenate((old_keys[keep], keys)).astype('<i4', copy=False)
        rows = np.concatenate((old_rows[keep], rows))
        order = np.argsort(keys)
        self.buffer = keys[order], rows[order]

    def json_rows(self):
        """Canonical JSON wall rows for endpoint digest and comparison with the ordinary engine view."""
        keys, packed = self.buffer
        words = self.frame.words
        stride = self.frame.count // 4

        def channel(row, at, marker):
            return None if row[0] & marker else base64.b64encode(row[at:at + stride].tobytes()).decode('ascii')

        rows = []
        for cell, row in zip(keys.tolist(), packed, strict=True):
            label = int(row[0]) & 0xffff
            if self.label:
                rows.append([cell, label, bool(row[0] & (1 << 16)), channel(row, 1, 1 << 17),
                             channel(row, 1 + stride, 1 << 18), channel(row, 1 + 2 * stride, 1 << 19)])
            else:
                mask = None if row[0] & (1 << 16) else row[1:1 + words].tolist()
                item = [cell, label, mask, channel(row, 1 + words, 1 << 17)]
                if 'uncutDistanceQuantumMm' in self.metadata:
                    item.append(channel(row, 1 + words + stride, 1 << 18))
                rows.append(item)
        return rows

    def digest(self):
        return 'sha256:' + hashlib.sha256(repr(self.json_rows()).encode()).hexdigest()


class FieldPublisher:
    """Per-tick field records against the consumer's acknowledged base (see the episode section above)."""

    def __init__(self, *, pial_interval_s=None, moved=True, coalesce=False):
        self.current = {}        # field -> (revision, buffer, change key)
        self.sent = {}           # tick revision -> {field: (revision, buffer)} as of that FIELD message
        self.base = (0, {})      # (acknowledged tick revision, {field: (revision, buffer)})
        self.last_change = 0
        self.last_tissue_change = 0
        self.last_sent = 0
        self.pial_interval_s = PIAL_PUBLISH_INTERVAL_S if pial_interval_s is None else float(pial_interval_s)
        self.moved = bool(moved)
        self.band = None
        self.pial_rows = 'sparse-packet' if reference_paths.use_reference('episode-pial-sparse') else 'band'
        self._pial_bucket = None
        self.coalesce = coalesce and not reference_paths.use_reference('episode-field-coalescing')
        self.coalesced_frames = 0
        self.coalesced_samples = 0
        self.cortex = (0, {})
        self.cortex_base = (0, {})
        self.cortex_sent = {}

    def prepare(self, engine):
        """Prepare scene-bound publication data before the pacing clock starts."""
        from . import surgical_pial_boundary as pial

        if pial.PROPERTY not in engine.state or reference_paths.use_reference('episode-publication-cold'):
            return
        engine.scene.require_cache_source()
        pial.prepare_episode_projection(engine)
        if self.pial_rows == 'band':
            self.band = PialBand(engine)

    def sample(self, engine, revision, *, force=False, timings=None, cortex=None):
        """Update the current buffers from ``engine``; returns the fields that changed at ``revision``. ``force``
        samples the interval fields (pial positions, moved) whatever the interval (the flush at stop)."""
        from . import surgical_state_stream as stream
        changed = []
        bucket = (math.floor(float(engine.state.get('elapsedSeconds') or 0.) / self.pial_interval_s + 1e-9)
                  if self.pial_interval_s > 0 else revision)
        pial = cortex is True or cortex is None and (force or bucket != self._pial_bucket)
        if pial and cortex is None and not force and self.waiting_for_reader(revision):
            self.coalesced_samples += 1
            pial = False
        if pial:
            self._pial_bucket = bucket
        if pial and self.band is None and self.pial_rows == 'band' and stream.PIAL in engine.state:
            self.band = PialBand(engine)
        # moved is sampled with the pial positions: both are displayed geometry derived from the deformation, and
        # its raster costs about 11 ms on a real head (CTRL_1277, December 11), half a tick.
        sources = _field_sources(engine, pial=pial, band=self.band, moved=self.moved and pial,
                                 timings=timings, cortex=cortex)
        for field, present in ((stream.PIAL_POSITIONS, stream.PIAL in engine.state),
                               (stream.MOVED_PAIRS, self.moved)):
            if cortex is None and not pial and present and field in self.current:
                sources[field] = (self.current[field][2], None)   # held until the next sample
        for field, (key, thunk) in sources.items():
            held = self.current.get(field)
            if held is not None and _same_key(held[2], key):
                continue
            started = time.perf_counter() if timings is not None else None
            buffer = thunk()
            if timings is not None:
                timings[stream.TYPED[field][0] + 'Typed'] = (time.perf_counter() - started) * 1e3
            if buffer is None:
                if field in self.current:
                    del self.current[field]
                    changed.append(field)
                continue
            if held is not None and _buffers_equal(held[1], buffer):
                self.current[field] = (held[0], held[1], _key_copy(key))
                continue
            self.current[field] = (revision, buffer, _key_copy(key))
            changed.append(field)
        def sampled(field):
            return field != stream.WALL and (cortex is None or (field != stream.FLUID_CELLS) == cortex)

        for field in [f for f in self.current if f not in sources and sampled(f)]:
            del self.current[field]
            changed.append(field)
        if changed:
            self.last_change = max(self.last_change, revision)
            if stream.REMOVED_CELLS in changed or stream.DEFORMATION_ROWS in changed:
                self.last_tissue_change = self.last_change
        return changed

    def install_wall(self, buffer, source_revision, publication_revision):
        from .surgical_state_stream import WALL
        current = self.current.get(WALL)
        if current is not None and (current[1] is buffer or all(
                np.array_equal(old, new) for old, new in zip(current[1], buffer, strict=True))):
            return
        self.current[WALL] = (source_revision, buffer, None)
        self.last_change = max(self.last_change, publication_revision)
        self.last_tissue_change = self.last_change

    def install_cortex(self, engine, source, revision, fields, wall, *, timings=None, force=False):
        """Advance the display sample together, even when its expensive wall was prepared on a fork."""
        from .surgical_state_stream import WALL
        before_wall = self.current.get(WALL)
        if wall is not None:
            self.install_wall(wall.buffer, source, revision)
        changed = self.sample(engine, source, timings=timings, cortex=True)
        prior, previous = self.cortex
        if not (force or not prior or changed or self.current.get(WALL) is not before_wall or
                any(value is not previous.get(name) for name, value in fields.items())):
            return
        self.cortex = (source, fields)
        self.last_change = max(self.last_change, revision)
        if changed:
            self.last_tissue_change = max(self.last_tissue_change, revision)

    def cortex_payload(self):
        revision, fields = self.cortex
        base, held = self.cortex_base
        if revision == base:
            return None
        return {'revision': revision, 'fields': {name: value for name, value in fields.items()
                                                 if name not in held or value is not held[name]}}

    def owed(self):
        """The acknowledged base lacks a change (sent or not): what a flush at stop must send."""
        return self.last_change > self.last_sent or self.base[0] < self.last_change

    def waiting_for_reader(self, revision):
        return (self.coalesce and self.base[0] < self.last_sent
                and self.last_tissue_change <= self.last_sent
                and revision - self.last_sent < FIELD_RESEND_TICKS)

    def due(self, revision):
        """A FIELD message is due at ``revision``: a field changed since the last message, or the acknowledged base
        still predates the newest change ``FIELD_RESEND_TICKS`` ticks after the last message (it may have been lost)."""
        if self.waiting_for_reader(revision):
            self.coalesced_frames += self.last_change > self.last_sent
            return False
        return self.last_change > self.last_sent or (self.base[0] < self.last_change
                                                     and revision - self.last_sent >= FIELD_RESEND_TICKS)

    def records(self, revision, *, encode_ms=None):
        """The records turning the acknowledged base into the current buffers (cumulative), for message ``revision``."""
        from . import surgical_state_stream as stream
        base_revision, held = self.base
        out = []
        for field, (rev, buffer, _) in self.current.items():
            prior = held.get(field)
            if prior is not None and prior[0] == rev:
                continue
            # The record carries the field's own revision; its base is the field's revision in the acknowledged base.
            if encode_ms is not None:
                started = time.perf_counter()
            out.append(stream.record(field, rev, buffer, prior))
            if encode_ms is not None:
                encode_ms[field] = (time.perf_counter() - started) * 1000.
        for field, prior in held.items():
            if field not in self.current:
                out.append({'field': field, 'op': stream.ABSENT, 'revision': revision, 'base': prior[0]})
        self.sent[revision] = {field: (rev, buffer) for field, (rev, buffer, _) in self.current.items()}
        self.cortex_sent[revision] = self.cortex
        while len(self.sent) > _FIELD_RING:
            key = next(iter(self.sent))
            del self.sent[key], self.cortex_sent[key]
        self.last_sent = revision
        return base_revision, out

    def ack(self, revision):
        """The consumer applied FIELD message ``revision``: its buffers become the base of later records."""
        if type(revision) is not int or revision <= self.base[0] or revision not in self.sent:
            return False
        self.base = (revision, self.sent[revision])
        self.cortex_base = self.cortex_sent[revision]
        for key in [k for k in self.sent if k < revision]:
            del self.sent[key], self.cortex_sent[key]
        return True


def _key_copy(key):
    return dict(key) if type(key) is dict else key


def _buffers_equal(a, b):
    if isinstance(a, tuple):
        return (len(a[0]) == len(b[0]) and np.array_equal(a[0], b[0])
                and a[1].shape == b[1].shape and a[1].tobytes() == b[1].tobytes())
    return a.shape == b.shape and a.tobytes() == b.tobytes()


def episode_field_payload(revision, base, records, *, state_id=None, field_revisions=None, final=False,
                          record_bytes=None, cortex=None, encode_ms=None, direct=False, cavity=None):
    """A FIELD payload of field records only: header seq = ``revision``, base token = the acknowledged revision;
    ``final`` sets the FINAL flag (the flush at stop: every field as of the committed endpoint)."""
    import json as _json
    from . import surgical_state_stream as stream
    text = _json.dumps({'schema': EPISODE_STREAM, 'revision': revision, 'base': base,
                        'fieldRevisions': field_revisions or {},
                        **({'cortex': cortex} if cortex is not None else {})}, separators=(',', ':')).encode()
    sections = [stream._section(stream.REPLY_JSON, stream.U8, text)]
    for rec in records:
        if encode_ms is not None:
            started = time.perf_counter()
        sections.append(stream._record_section(rec, direct=direct))
        if encode_ms is not None:
            field = rec['field']
            encode_ms[field] = encode_ms.get(field, 0.) + (time.perf_counter() - started) * 1000.
    if record_bytes is not None:
        record_bytes.update({stream.TYPED[rec['field']][0]: len(section)
                             for rec, section in zip(records, sections[1:], strict=True)})
    if cavity is not None:
        sections.append(stream._raw_section(stream.CAVITY_WALL, stream.U8, len(cavity), cavity))
    token, base_token = str(revision).encode(), str(base).encode()
    tokens = token + base_token
    head = stream._FIELD.pack(revision & 0xffffffff, len(sections), 2 if final else 0, 0, stream._state_bytes(state_id),
                              len(token),
                              len(base_token), 0, 0.)
    return b''.join((head, tokens, b'\0' * stream._pad(len(tokens)), *sections))


class EpisodeConsumer:
    """The reference consumer of a FIELD stream: applies the newest message to the base it acknowledged.

    ``take(payload)`` applies one FIELD payload and returns the revision to acknowledge; messages may be skipped.
    """

    def __init__(self):
        self.bases = {0: {}}     # acknowledged tick revision -> {field: (revision, buffer)}
        self.buffers = {}        # the newest applied buffers
        self.revision = 0
        self.view_fields = {}
        self.view_revisions = {}
        self.cortex_bases = {0: (0, {})}
        self.cortex_revision = 0

    def take_view_field(self, event):
        """Apply one ordered JSON viewField event, independent of FIELD acknowledgements."""
        from .surgical_view_delta import apply_patch
        name, revision = event['name'], event['revision']
        if revision <= self.view_revisions.get(name, -1):
            return
        if 'patch' in event:
            self.view_fields[name] = apply_patch(self.view_fields[name], event['patch'])
        elif event.get('absent'):
            self.view_fields.pop(name, None)
        else:
            self.view_fields[name] = event['value']
        self.view_revisions[name] = revision

    def take(self, payload):
        from . import surgical_state_stream as stream
        header, sections = stream.decode_field(payload)
        revision, base = header['seq'], int(header['base'])
        if revision <= self.revision:
            return None          # older than what is held: skipped
        held = self.bases.get(base)
        if held is None:
            raise ValueError('EPISODE_STREAM_BASE: a record names a base this consumer never acknowledged')
        buffers = dict(held)
        for rec in sections[stream.RECORD]:
            value = stream.apply_record(buffers.get(rec['field']), rec)
            if value is None:
                buffers.pop(rec['field'], None)
            else:
                buffers[rec['field']] = value
        cortical_revision, cortical_fields = self.cortex_bases[base]
        cortex = sections[stream.REPLY_JSON].get('cortex')
        if cortex is not None:
            cortical_revision = cortex['revision']
            cortical_fields = {**cortical_fields, **cortex['fields']}
        if cortical_revision:
            self.cortex_revision = cortical_revision
            for name, value in cortical_fields.items():
                if value is None:
                    self.view_fields.pop(name, None)
                else:
                    self.view_fields[name] = value
                self.view_revisions[name] = cortical_revision
        self.buffers, self.revision = buffers, revision
        self.bases = {key: value for key, value in self.bases.items() if key >= base}
        self.bases[revision] = buffers
        self.cortex_bases = {key: value for key, value in self.cortex_bases.items() if key >= base}
        self.cortex_bases[revision] = cortical_revision, cortical_fields
        return revision


_VIEW_CUT_AND_THERMAL = ('thermal', 'bipolarThermalV1', 'cuts', 'cutEdges', 'transectedEdges',
                         'flapComponents', 'separatedAttachments')
_OCCUPANCY_DEPENDS = ('removed', 'holds', 'detachedFragments', 'deformation', 'brainShiftV1', 'operativeExposureV1',
                      'tissueMechanicsV3')
_VIEW_ABSENT = object()


class EpisodeViewFields:
    """One base per JSON field. Only the display worker reads a fork and advances these bases."""

    def __init__(self, episode_id):
        self.episode_id = episode_id
        self._inputs = {}
        self._values = {}
        self._buckets = {}
        self._fragment_ids = {}

    def fragments(self, engine):
        """Display rows for detached and held rigid pieces in physical RAS millimetres."""
        state = engine.state
        legacy = [(slot, hold) for slot, hold in state['holds'].items() if 'target' not in hold]
        legacy.extend((None, piece) for piece in state.get('detachedFragments', ()))
        rows = []
        for holder, piece in legacy:
            key = ('cells', tuple(sorted(piece['cells'])))
            index = self._fragment_ids.setdefault(key, len(self._fragment_ids))
            offset = engine.scene.affine[:3, :3] @ np.asarray(piece['offset'])
            rows.append({'id': index, 'cells': len(piece['cells']), 'holder': holder, 'offsetMm': offset.tolist()})
        fracture = state.get('tissueMechanicsV3', {}).get('fracture', {})
        for key, piece in fracture.get('fragments', {}).items():
            index = self._fragment_ids.setdefault(('fracture', key), len(self._fragment_ids))
            rows.append({'id': index, 'cells': len(piece['subSamples']), 'holder': None,
                         'offsetMm': list(piece['displacementMm'])})
        return sorted(rows, key=lambda row: row['id'])

    def _sample_field(self, name, inputs, build, revision, emit, timings=None):
        from . import surgical_view_delta as delta
        started = time.perf_counter() if timings is not None else None
        current = SimpleNamespace(state=inputs)
        prior = self._inputs.get(name)
        if prior is not None and not delta.changed_state_keys(prior, current):
            return
        value = build()
        before = self._values.get(name, _VIEW_ABSENT)
        self._inputs[name] = current
        if delta._same(before, value):
            if timings is not None:
                timings[name] = (time.perf_counter() - started) * 1e3
            return
        event = {'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'viewField',
                 'revision': revision, 'name': name}
        if value is _VIEW_ABSENT:
            event['absent'] = True
            self._values.pop(name, None)
        else:
            patch = delta._patch_for(name, before, value)
            event.update({'patch': patch} if patch is not None else {'value': value})
            self._values[name] = value
        if timings is not None:
            timings[name] = (time.perf_counter() - started) * 1e3
        emit(event)

    def sample(self, engine, revision, emit, *, force=False, timings=None, cut_transport=True):
        from . import surgical_field_pools as pools
        from . import surgical_fluid_hydrostatic as hydrostatic
        from . import surgical_vessel_bleeding as bleeding
        from . import surgical_vessel_lumen as lumen
        from . import surgical_view_delta as delta
        from .surgical_tissue_mechanics_v3 import CUT_BOUNDARY_FIELD, cut_boundary_transport_view
        state = engine.state

        def sample(name, keys, build, *, present=True):
            interval = _SLOW_VIEW_FIELDS.get(name)
            if interval is not None and not force:
                bucket = math.floor(state['elapsedSeconds'] / interval + 1e-9)
                if self._buckets.get(name) == bucket:
                    return
                self._buckets[name] = bucket
            self._sample_field(name, {key: state[key] for key in keys if key in state},
                               build if present else lambda: _VIEW_ABSENT, revision, emit, timings)

        positioned = engine._operative and 'patientPosition' in state
        sample(pools.KEY, delta.DEPENDS[pools.KEY], lambda: pools._pools(engine), present=positioned)
        sample('fluidBodiesV2', (*delta.DEPENDS[pools.KEY], hydrostatic.FIELD, *_OCCUPANCY_DEPENDS, 'cusaV4'),
               lambda: hydrostatic.view(engine)['fluidBodiesV2'], present=positioned and hydrostatic.enabled(engine))
        sample(bleeding.PROPERTY, (bleeding.PROPERTY, *_OCCUPANCY_DEPENDS, 'embeddedVesselsV1', 'vascularGraphV1'),
               lambda: bleeding.view(engine), present=bleeding.PROPERTY in state)
        sample(lumen.PROPERTY, (*delta.LUMEN_DEPENDS, 'vascularGraphV1'),
               lambda: lumen.view(engine), present=lumen.PROPERTY in state)
        for name in ('sources', 'vesselWounds'):
            sample(name, delta.DEPENDS[name], lambda: copy.deepcopy(state.get(name)))
        fragment_inputs = {'holds': state['holds'], 'detachedFragments': state.get('detachedFragments'),
                           'fractureFragments': state.get('tissueMechanicsV3', {}).get('fracture', {}).get('fragments')}
        self._sample_field('fragments', fragment_inputs, lambda: self.fragments(engine), revision, emit, timings)
        for name in _VIEW_CUT_AND_THERMAL:
            sample(name, delta.DEPENDS[name], lambda: copy.deepcopy(state.get(name)),
                   present=name != 'bipolarThermalV1' or name in state)
        if engine._operative:
            # The exposure bodies (scalp, bone, dura; status, pose, cut seam edges, removed cells, holder, stay): exactly
            # the full view's operativeExposureV1, so the displayed view draws them as it draws a committed step. It
            # depends on every state key the builder may read except the ones named independent (surgical_view_delta).
            free = delta.independent_of(EXPOSURE_FIELD, engine)
            sample(EXPOSURE_FIELD, [key for key in state if key not in free], engine._operative_exposure_view)
        if cut_transport and 'tissueMechanicsV3' in state:
            def transport():
                value = cut_boundary_transport_view(engine)
                return _VIEW_ABSENT if value is None else value

            sample(CUT_BOUNDARY_FIELD, delta.DEPENDS[CUT_BOUNDARY_FIELD], transport)


class CorticalViewFields:
    """The JSON members of the cortical sample, using the full view's display builders."""

    def __init__(self):
        self.state = SimpleNamespace(state={})
        self.values = {}

    def sample(self, engine):
        from . import surgical_brain_shift as shift
        from . import surgical_bridge as bridge
        from . import surgical_view_delta as delta
        from .surgical_tissue_mechanics_v3 import CUT_BOUNDARY_FIELD, cut_boundary_transport_view

        state = engine.state
        dependencies = {'brainShiftV1': delta.DEPENDS['brainShiftV1'],
                        'sourceVacancyV1': delta.DISPLAY_DEPENDS['sourceVacancyV1'],
                        CUT_BOUNDARY_FIELD: delta.DEPENDS[CUT_BOUNDARY_FIELD]}
        current = SimpleNamespace(state={key: state[key] for keys in dependencies.values()
                                         for key in keys if key in state})
        changed = delta.changed_state_keys(self.state, current)
        self.state = current
        values = self.values.copy()
        for name, keys in dependencies.items():
            if name in values and changed.isdisjoint(keys):
                continue
            if name == 'brainShiftV1':
                value = None if engine.__dict__.get('_brain_shift') is None else {
                    **shift.view(engine), 'display': bridge.brain_shift_display(engine)}
            elif name == 'sourceVacancyV1':
                value = bridge.source_vacancy_display(engine, {'removed': state['removed'],
                                                               'brainShiftV1': values['brainShiftV1'], 'stateId': ''})
            else:
                value = cut_boundary_transport_view(engine)
            if name not in values or not delta._same(values[name], value):
                values[name] = value
        self.values = values
        return values


def _restore_view_mapping(values):
    return MappingProxyType(values)


def _view_process_source(engine):
    """Package the trusted scene and read-only bindings for one display process."""
    import copyreg
    import io
    import pickle
    import zlib

    class ViewPickler(pickle.Pickler):
        def reducer_override(self, value):
            # Native geometry checks scalar dtype identity. Preserve NumPy's canonical descriptors
            # when crossing the process boundary, along with the original strides and byte order.
            if (isinstance(value, np.dtype) and value.kind in 'buifc' and value.isnative
                    and value.fields is None and value.subdtype is None and value.metadata is None):
                return np.dtype, (value.str,)
            return NotImplemented

    dispatch = copyreg.dispatch_table.copy()
    dispatch[MappingProxyType] = lambda value: (_restore_view_mapping, (dict(value),))
    output = io.BytesIO()
    writer = ViewPickler(output, protocol=5)
    writer.dispatch_table = dispatch
    stages = engine._cranial_stages.as_dict() if engine._cranial_stages is not None else None
    writer.dump((engine.scene, engine._protection_contract, stages))
    return zlib.compress(output.getbuffer(), level=1)


_view_process_engine = None


def _open_view_process(source):
    """Rebind the static engine from the episode's private snapshot package."""
    import pickle
    import zlib
    from .surgical_engine import SurgicalEngine
    from .surgical_rl_protection import restore_protection_contract
    scene, contract, stages = pickle.loads(zlib.decompress(source))
    options = {'cranial_stages': stages}
    if contract is not None:
        options['protection'], options['guard_config'] = restore_protection_contract(scene, contract)
    global _view_process_engine
    _view_process_engine = SurgicalEngine(scene, **options)


def _requested_view(engine, identity, fields):
    options = {'_state_id': identity}
    if fields is not None:
        options.update(include_history='history' in fields, _omit_fields=engine._view_omit_fields.difference(fields),
                       _include_operator='operatorObservationV1' in fields)
    return engine.view(**options)


def _view_in_process(state, actions, history, identity, fields):
    """Build a view in the spawned process at the exact detached tick."""
    engine = copy.copy(_view_process_engine)
    engine.state, engine.actions, engine.history = state, actions, history
    return _requested_view(engine, identity, fields)


_GOAL_STATUS = {'done': 'accepted', 'accepted': 'accepted', 'partial': 'partial', 'refused': 'rejected',
                'rejected': 'rejected'}


def _goal_outcome(status, reason):
    """``reasonCode`` and the operator-observable ``outcomeClass`` (state_stream.outcome_class) of a goal end. An
    operator display shows the class, never the reason text, which can name the material the engine met
    (docs/rl-observation-gap.md). Cancelled and replaced goals are the operator's own: no class."""
    from . import surgical_state_stream as stream
    code = str(reason).split(':', 1)[0] if reason else None
    mapped = _GOAL_STATUS.get(status)
    if mapped is None:
        return {'reasonCode': code, 'outcomeClass': None}
    klass = stream.outcome_class({'status': mapped, 'reasonCode': code, 'reason': reason})
    return {'reasonCode': code, 'outcomeClass': stream.CLASS_NAMES[klass]}


def _percentiles(values):
    if not values:
        return {'mean': None, 'p50': None, 'p95': None, 'max': None}
    array = np.asarray(values, float)
    return {'mean': float(array.mean()), 'p50': float(np.percentile(array, 50)),
            'p95': float(np.percentile(array, 95)), 'max': float(array.max())}


def _episode_instruments(engine):
    """The scene's static exchange catalogue. Slot pose and tool state can still prevent an exchange."""
    from . import surgical_cusa_v3 as cusa_v3
    from . import surgical_cusa_v4 as cusa_v4
    from . import surgical_suction_traction as suction
    from .surgical_engine import _REFERENCE_INSTRUMENT_PROPERTIES
    from .surgical_tools import catalog

    # SurgicalEngine._validate owns these bounds. The revision selectors it also accepts are declarations,
    # rather than controls that should appear in the instrument menu.
    properties = engine.scene.properties
    physics_v2 = properties.get('tissuePhysicsV2')
    limits = {'radiusMm': (.1, 12.), 'depthMm': (.1, 20.), 'flowMm3PerSecond': (0., 1000.),
              'power': (0., 10.), 'jawOpeningMm': (0., 12.),
              'amplitudeMa': (0., 20.), 'frequencyHz': (0., 500.), 'pulseWidthUs': (0., 1000.)}
    if physics_v2:
        limits.update(rpm=(0., 80000.), forceN=(0., 20.), duty=(0., 1.))
    if any(name in properties for name in _REFERENCE_INSTRUMENT_PROPERTIES):
        limits.update(amplitude=(0., 1.), aspiration=(0., 1.), duty=(0., 1.),
                      irrigation=(0., cusa_v4.IRRIGATION_LIMIT_ML_PER_MINUTE))
    descriptors = {tool['id']: tool for tool in catalog(operative=engine._operative_tool_revision if engine._operative
                                                      else False)}
    instruments = {}
    for name, tool in engine.tools.items():
        bounds = limits.copy()
        defaults = engine.parameters({'instrument': name, 'parameters': {}})
        if engine._operative:
            bounds['radiusMm'] = (tool['radiusMm'],) * 2
        elif name == 'cranial_drill' and physics_v2:
            bounds['radiusMm'] = (.1, min(12., physics_v2['bone']['maxRadiusMm']))
        if name == 'cusa':
            if cusa_v4.enabled(engine):
                bounds['radiusMm'] = (cusa_v4.TIP_RADIUS_MM,) * 2
                parameters = cusa_v4.validate_parameters(defaults, cusa_v4.profile(engine))
                defaults.update(zip(('amplitude', 'aspiration', 'irrigation', 'duty'), parameters, strict=True))
            elif cusa_v3.profile(engine) is not None:
                bounds['radiusMm'] = (cusa_v3.TIP_RADIUS_MM,) * 2
                activation, duty = cusa_v3.validate_parameters(defaults)
                bounds['power'] = (0., 1.)
                defaults.update(power=activation, duty=duty)
        elif name == 'frazier_suction' and suction.enabled(engine):
            defaults['aspiration'] = suction.profile(engine)['defaultAspiration']
        instruments[name] = {**descriptors.get(name, {}), **tool, 'id': name,
                             'defaultParameters': {key: value for key, value in defaults.items() if key in bounds},
                             'parameterLimits': {key: list(pair) for key, pair in bounds.items()}}
    return instruments


class EpisodeRunner:
    """One persistent revision-3 episode: its mailbox (any thread) and its run (the single writer's thread)."""

    def __init__(self, episode_id, *, real_time=True, max_wall_seconds=EPISODE_MAX_WALL_S, clock=time.perf_counter,
                 tick_budget_s=None, pial_interval_s=None, publish_moved=True, publish_wall=True):
        if not isinstance(episode_id, str) or not 0 < len(episode_id.encode()) <= 128:
            raise ValueError('EPISODE_INVALID: episode id')
        self.episode_id = episode_id
        self.real_time = bool(real_time)
        self.max_wall_seconds = _number(max_wall_seconds, 'maxWallSeconds', 0., EPISODE_MAX_WALL_S)
        self.clock = clock
        self.tick_budget_s = tick_budget_s
        self.pial_interval_s = PIAL_PUBLISH_INTERVAL_S if pial_interval_s is None else _number(
            pial_interval_s, 'pialIntervalSeconds', 0., 10.)
        self.publish_moved = bool(publish_moved)
        self.publish_wall = bool(publish_wall)
        self._cond = threading.Condition()
        self._mail = []
        self._measure_latency = os.environ.get('RESSECTIONLAB_EPISODE_LATENCY') == '1'
        self._stop = None
        self._stop_seq = None
        self._seq = 0
        self._view_request_seq = None
        self.loop = None
        self.publisher = None
        # Set when ``run`` returns (or raises): a reset waits for the one writer to be gone (``wait_finished``).
        self.finished = threading.Event()
        self.thread = None
        # Optional test hook: called on the loop thread before each tick with the loop (raising inside it is a crash).
        self.before_tick = None

    # --- mailbox: any thread -------------------------------------------------------------------------------------
    def post(self, command, **payload):
        """Queue one command (EPISODE_COMMANDS); returns the sequence number it was assigned (1, 2, ...: the stream's
        ``inputSeq`` once the episode applied it), or False once the episode is stopping."""
        received_at = self.clock() if self._measure_latency and command == 'setGoal' else None
        if command not in EPISODE_COMMANDS:
            raise ValueError('EPISODE_INVALID: command')
        if command == 'setGoal':
            from .surgical_episode_loop import validate_goal
            payload = {'goal': validate_goal(payload.get('goal'))}
        elif command == 'cancelGoal':
            if payload.get('slot') not in ('left', 'right'):
                raise ValueError('EPISODE_INVALID: slot')
        elif command == 'episodeAck':
            if type(payload.get('revision')) is not int or payload['revision'] < 0:
                raise ValueError('EPISODE_INVALID: revision')
        elif command == 'saveEpisode':
            if not isinstance(payload.get('path'), str) or not payload['path']:
                raise ValueError('EPISODE_INVALID: path')
        elif command in ('pauseEpisode', 'resumeEpisode'):
            payload = {}
        elif command == 'requestView':
            fields = payload.get('fields')
            if 'fields' in payload and (not isinstance(fields, list) or len(fields) > 128
                                        or any(not isinstance(name, str) or not 0 < len(name) <= 128 for name in fields)):
                raise ValueError('EPISODE_INVALID: fields')
            payload = {'fields': None if fields is None else tuple(dict.fromkeys(fields))}
        with self._cond:
            if self._stop is not None:
                return False
            self._seq += 1
            if command == 'stopEpisode':
                self._stop = str(payload.get('reason') or 'Stopped.')[:200]
                self._stop_seq = self._seq
            else:
                if command == 'requestView':
                    self._view_request_seq = self._seq
                    self._mail = [item for item in self._mail if item[1] != 'requestView']
                self._mail.append((self._seq, command, payload, received_at))
            self._cond.notify_all()
            return self._seq

    def stop(self, reason):
        with self._cond:
            if self._stop is None:
                self._stop = str(reason)[:200]
            self._cond.notify_all()

    def wait_finished(self, timeout=None):
        """Whether the writer's ``run`` has returned (waits up to ``timeout`` seconds for it)."""
        return self.finished.wait(timeout)

    # --- the run: the single writer's thread ---------------------------------------------------------------------
    def run(self, session, args, emit, emit_binary=None, **options):
        """``_run``, registered with the session so a reset of the practice endpoint can stop and join this writer
        (``surgical_bridge.quiesce_episode``) before it replaces the committed state."""
        runners = session.__dict__.setdefault('surgical_episode_runners', {})
        identity = args.get('caseHash') if isinstance(args, dict) else None
        self.thread = threading.current_thread()
        self.finished.clear()
        runners[identity] = self
        try:
            return self._run(session, args, emit, emit_binary, **options)
        finally:
            if runners.get(identity) is self:
                del runners[identity]
            self.finished.set()

    def _run(self, session, args, emit, emit_binary=None, *, _exclusive_scene=False, _control_feed=None,
             _observe_tick=None):
        """Run the episode until stopEpisode, a stop, the wall budget or a failure; returns the summary.

        ``emit(payload)`` sends JSON events (including view replies from the view worker); ``emit_binary(kind, bytes)`` sends
        POSE and FIELD frames (state_stream.frame). A failure inside a tick ends the loop, reports it, and leaves the
        last committed state installed (each commit installs a detached fork; ticks run on the loop's own engine).
        Only the stock sidecar and deterministic profile own the scene and use detached transport callbacks.
The unpaced profiler can supply recorded mailbox entries at their original revision boundaries.
        """
        from . import surgical_bridge
        from . import surgical_removal_field as removal_field
        from . import surgical_state_stream as stream
        from .desktop_bridge import _Request
        from .surgical_episode_loop import (CATCH_UP_POLICY, CHECKPOINT_PERIOD_S, EpisodeLoop, SCHEMA as LOOP_SCHEMA,
                                            TICK_BUDGET_S)
        identity, episode = args['caseHash'], args['expectedEpisodeId']
        committed, _ = surgical_bridge.episode_admit(session, identity, episode, args.get('expectedStateId'))
        engine = committed.fork()
        # A live verified-cache capture stays with the committed engines (episode_commit), never the ticking fork.
        engine.__dict__.pop('_verified_writer', None)
        start_actions = len(engine.actions)
        profile_publication = os.environ.get('RESECTIONLAB_EPISODE_PUBLICATION_PROFILE') == '1'
        trace = None
        if os.environ.get('RESECTIONLAB_EPISODE_CONTROL_TRACE') == '1':
            trace = {'schema': EPISODE_CONTROL_TRACE, 'initialStateId': args.get('expectedStateId'),
                     'startPosition': start_actions, 'commands': [], 'commits': []}
        preparation_started = self.clock()
        publisher = FieldPublisher(pial_interval_s=self.pial_interval_s, moved=self.publish_moved,
                                   coalesce=emit_binary is not None)
        coherent = (emit_binary is not None and self.publish_moved and self.publish_wall and
                    not reference_paths.use_reference('episode-cortical-sample'))
        cortex_fields = CorticalViewFields() if coherent else None
        self.publisher = publisher
        wall = MaterialWall(engine) if self.publish_wall and removal_field.material_boundary(engine) is not None else None
        if wall is not None and not coherent:
            publisher.install_wall(wall.buffer, 0, 1)
        publisher.prepare(engine)
        preparation_ms = (self.clock() - preparation_started) * 1e3
        wall_ages = []
        stats = {'tickMs': [], 'publishMs': [], 'poseBytes': 0, 'fieldBytes': 0, 'fieldMessages': 0, 'poses': 0,
                 'commitInstallMs': [], 'pausedS': 0., 'saves': [], 'viewForkMs': [], 'viewFieldForkMs': []}
        last = {'stateId': args.get('expectedStateId'), 'position': start_actions, 'revision': 0}
        pending_state = [last['stateId']]
        window = {'t': None, 'rows': 0, 'sim': 0., 'tick': [], 'publish': [], 'bytes': 0}
        input_seq = [0]
        paused_at = None          # wall time of the pause in force (pauseEpisode), else None
        pause_state = {}
        flushed_message = [0]     # the FIELD message revision of the newest pause flush
        publication_rows, terminal_records, view_rows = [], {}, []
        mailbox_ms = 0.
        arrivals = {}
        exchanges = {}
        first_cut_goal = {}
        urgent_wall_revision = 0
        prioritize_cut_wall = wall is not None and not reference_paths.use_reference('episode-first-cut-wall')
        epoch_offset = time.time() - self.clock()

        def epoch_ms(at):
            return (epoch_offset + at) * 1000.

        def publication_time():
            return epoch_ms(self.clock()) if self._measure_latency else None

        def report_input_timing(seq, slot, revision, begin, end, owed):
            arrived = arrivals.pop(seq, None)
            if arrived is not None:
                emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'inputTiming',
                      'inputSeq': seq, 'slot': slot, 'revision': revision, 'owedTicks': owed,
                      'mailboxEpochMs': epoch_ms(arrived), 'tickStartEpochMs': epoch_ms(begin),
                      'tickEndEpochMs': epoch_ms(end)})


        def report_input_effects(revision, effects):
            if effects:
                emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'inputEffects',
                      'revision': revision, 'effects': effects})

        def disposition(seq, slot, status, reason, revision=None, **details):
            if seq is not None:
                report_input_effects(revision, [{'inputSeq': seq, 'slot': slot, 'status': status,
                                               'noEffectReason': reason, **details}])

        def send(kind, payload, count):
            if emit_binary is not None:
                emit_binary(kind, payload)
            stats[count] += len(payload)
            window['bytes'] += len(payload)

        def send_fields(revision, *, final=False, record_bytes=None):
            base, records = publisher.records(revision)
            revisions = {stream.TYPED[f][0]: rev for f, (rev, _, _) in publisher.current.items()}
            if wall is not None:
                for record in records:
                    if record['field'] != stream.WALL:
                        continue
                    if record['op'] == stream.FULL:
                        keys, data = record['buffer']
                        deleted = 0
                    else:
                        keys, data, deleted = record['keys'], record['data'], record['deleted'].nbytes
                    stats['wallRecordBytes'] += (48 + keys.nbytes + stream._pad(keys.nbytes) + data.nbytes
                                                 + deleted + stream._pad(deleted) + stream._pad(data.nbytes))
                    stats['wallRecordRows'] += len(keys)
            payload = episode_field_payload(revision, base, records, field_revisions=revisions, final=final,
                                            record_bytes=record_bytes, cortex=publisher.cortex_payload())
            send(stream.FIELD, stream.frame(stream.FIELD, self.episode_id, revision, revision, input_seq[0], payload,
                                            published_epoch_ms=publication_time()),
                 'fieldBytes')
            stats['fieldMessages'] += 1

        def on_commit(result, action):
            started = self.clock()
            fork = engine.fork()
            surgical_bridge.episode_commit(session, identity, episode, fork, result['stateId'])
            last.update(stateId=result['stateId'], position=len(engine.actions), revision=loop.revision)
            pending_state[0] = result['stateId']
            stats['commitInstallMs'].append((self.clock() - started) * 1e3)
            if trace is not None:
                trace['commits'].append({'revision': loop.revision, 'position': len(engine.actions),
                                         'stateAfter': result['stateId']})
            emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'commit', 'revision': loop.revision,
                  'stateId': result['stateId'], 'operation': action['operation'], 'status': result['status'],
                  'position': len(engine.actions)})

        def publish(revision, engine_, row):
            nonlocal mailbox_ms, urgent_wall_revision
            started = self.clock()
            timings = {} if profile_publication else None
            record_bytes = {} if profile_publication else None
            meta = {'simulatedS': row['simSeconds'], 'lagS': row['behindTicks'] / loop.rate, 'status': 'accepted',
                    'operation': None, 'stateId': pending_state[0], 'controls': row['controls'],
                    **({'startEpochMs': epoch_ms(row['startedAt']), 'committedEpochMs': epoch_ms(row['endedAt'])}
                       if self._measure_latency else {})}
            pending_state[0] = None
            flags = stream.BEHIND if row['behindTicks'] > 0 else 0
            send(stream.POSE, stream.frame(stream.POSE, self.episode_id, revision, revision, input_seq[0],
                                           stream.pose_payload(engine_, meta, flags=flags),
                                           published_epoch_ms=publication_time()), 'poseBytes')
            stats['poses'] += 1
            after_pose = self.clock() if profile_publication else None
            if prioritize_cut_wall:
                for slot, effect in row['effects'].items():
                    if effect.get('removedSubSamples') or effect.get('removedCells'):
                        seq = row['sampled'][slot]
                        if first_cut_goal.get(slot) != seq:
                            first_cut_goal[slot] = seq
                            urgent_wall_revision = revision
            sample_wall(engine_, revision, row['simSeconds'], timings)
            after_wall = self.clock() if profile_publication else None
            publisher.sample(engine_, revision, timings=timings, cortex=False if coherent else None)
            after_typed = self.clock() if profile_publication else None
            sample_view_fields(engine_, revision, row['simSeconds'])
            after_view = self.clock() if profile_publication else None
            if publisher.due(revision) and revision != flushed_message[0]:
                send_fields(revision, record_bytes=record_bytes)
            if wall is not None and stream.WALL in publisher.current:
                source = publisher.cortex[0] if coherent else publisher.current[stream.WALL][0]
                wall_ages.append(revision - source)
            report_input_effects(revision, [
                {'inputSeq': row['sampled'][slot], 'slot': slot, **effect,
                 'outcomeClass': _goal_outcome(effect['status'], effect.get('contactStop') or effect.get('noEffectReason'))['outcomeClass']}
                for slot, effect in row['effects'].items()])
            for slot, seq in row['sampled'].items():
                if seq in arrivals:
                    due = loop.due()
                    owed = max(0, math.floor((row['startedAt'] - due) * loop.rate) + 1)
                    report_input_timing(seq, slot, revision, row['startedAt'], row['endedAt'], owed)
            for seq, (slot, begin, end) in exchanges.items():
                report_input_timing(seq, slot, revision, begin, end, None)
            exchanges.clear()
            spent = (self.clock() - started) * 1e3
            if profile_publication:
                timings.update(pose=(after_pose - started) * 1e3, wall=(after_wall - after_pose) * 1e3,
                               typed=(after_typed - after_wall) * 1e3, view=(after_view - after_typed) * 1e3,
                               fields=(self.clock() - after_view) * 1e3)
                publication_rows.append({'revision': revision, 'kind': row['kind'], 'controls': row['controls'],
                                         'operations': row['operations'], 'refusals': row['refusals'],
                                         'tickMs': row['ms'], 'publishMs': spent, 'inputMs': mailbox_ms,
                                         'behindTicks': row['behindTicks'], 'stagesMs': timings,
                                         'fieldRecordBytes': record_bytes,
                                         'fieldAgeTicks': {stream.TYPED[field][0]: revision - item[0]
                                                           for field, item in publisher.current.items()}})
                mailbox_ms = 0.
            stats['tickMs'].append(row['ms'])
            stats['publishMs'].append(spent)
            row['publishMs'] = spent
            window['rows'] += 1
            window['tick'].append(row['ms'])
            window['publish'].append(spent)
            now = self.clock()
            if window['t'] is None:
                window['t'], window['sim'] = now, row['simSeconds']
            elif now - window['t'] >= EPISODE_RATE_WINDOW_S:
                window_seconds = now - window['t']
                emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'rate', 'revision': revision,
                      'ticksPerSecond': window['rows'] / window_seconds,
                      'simulatedOverWall': (row['simSeconds'] - window['sim']) / window_seconds,
                      'behindTicks': row['behindTicks'], 'tickMs': _percentiles(window['tick']),
                      'publishMs': _percentiles(window['publish']), 'bytesPerSecond': window['bytes'] / window_seconds,
                      'rateHz': loop.rate})
                window.update(t=now, rows=0, sim=row['simSeconds'], tick=[], publish=[], bytes=0)

        loop = EpisodeLoop(engine, real_time=False, publish=publish, clock=self.clock, on_commit=on_commit,
                           report_control_effects=True,
                           tick_budget_s=self.tick_budget_s or min(TICK_BUDGET_S, 1. / engine.state['worldClockV2']['rateHz']))
        self.loop = loop
        intervals = {stream.PIAL: publisher.pial_interval_s, 'viewFields': VIEW_FIELD_INTERVAL_S, **_SLOW_VIEW_FIELDS}
        if wall is not None:
            intervals['materialBoundaryV1'] = publisher.pial_interval_s
        emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'started', 'loop': LOOP_SCHEMA,
              'rateHz': loop.rate, 'catchUp': CATCH_UP_POLICY, 'realTime': self.real_time, 'stateId': last['stateId'],
              'position': start_actions, 'fieldRecords': stream.FIELD_RECORDS, 'fieldIntervalsSeconds': intervals,
              'pialRows': publisher.pial_rows, 'inputEffects': True,
              **({'coherentCortex': True} if coherent else {}),
              'pollEpisodeFence': not reference_paths.use_reference('episode-frame-fence'),
              'prioritizeCutWall': prioritize_cut_wall,
              'movedPublished': publisher.moved, 'checkpointPeriodSeconds': CHECKPOINT_PERIOD_S,
              **({'materialBoundary': wall.metadata} if wall is not None else {}),
              'instruments': _episode_instruments(engine),
              'slots': {name: {'instrument': slot['instrument'], 'parameters': dict(slot['parameters'])}
                        for name, slot in engine.state['slots'].items()}})
        reported = 0
        reported_between = 0
        failure, reason = None, None
        started_wall = self.clock()
        view_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='episode-view')
        view_process = None
        view_closed = threading.Event()
        view_future, pending_view = None, None
        field_future, field_bucket = None, None
        wall_future, wall_snapshot, wall_bucket, wall_sampled = None, None, None, 0
        stats.update(wallRecordBytes=0, wallRecordRows=0)
        view_fields = EpisodeViewFields(self.episode_id)

        def build_view_fields(snapshot, revision, *, force=False):
            if not profile_publication:
                view_fields.sample(snapshot, revision, emit, force=force, cut_transport=not coherent)
                return
            import json
            bytes_by_field, timings = {}, {}

            def measure(event):
                bytes_by_field[event['name']] = len(json.dumps(event, separators=(',', ':'), allow_nan=False).encode())
                emit(event)

            started = self.clock()
            view_fields.sample(snapshot, revision, measure, force=force, timings=timings, cut_transport=not coherent)
            view_rows.append({'revision': revision, 'ms': (self.clock() - started) * 1e3, 'bytes': bytes_by_field,
                              'buildMs': timings})

        def build_wall(snapshot, revision, edits=None):
            started = self.clock()
            result = wall.full_label_wall(snapshot) if edits is None else wall.label_edits(snapshot, *edits)
            return revision, edits is None, result, (self.clock() - started) * 1e3

        def finish_wall(rebuild, revision, *, publish=True):
            source, is_fallback, result, elapsed = rebuild.result()
            wall.build_ms.append(elapsed)
            if is_fallback:
                wall.buffer = result
                wall.fallbacks += 1
                wall.fallback_revisions.append(source)
                wall.fallback_rows += len(wall.buffer[0])
                wall.fallback_bytes += sum(array.nbytes for array in wall.buffer)
            else:
                wall._merge(*result)
                wall.membership_checks += 1
            if publish:
                publisher.install_wall(wall.buffer, source, revision)
            return source

        def complete_cortex(current, source, revision, timings=None, *, force=False):
            started = self.clock() if timings is not None else None
            fields = cortex_fields.sample(current)
            if timings is not None:
                timings['corticalViewFields'] = (self.clock() - started) * 1e3
            publisher.install_cortex(current, source, revision, fields, wall, timings=timings, force=force)

        def sample_wall(current, revision, simulated, timings):
            nonlocal wall_future, wall_snapshot, wall_bucket, wall_sampled
            if wall is None and not coherent:
                return
            if wall_future is not None:
                if not wall_future.done():
                    return
                source = finish_wall(wall_future, revision, publish=not coherent)
                wall_future = None
                if coherent:
                    complete_cortex(wall_snapshot, source, revision, timings, force=True)
                    wall_snapshot = None
                    return
            interval = publisher.pial_interval_s
            bucket = math.floor(simulated / interval + 1e-9) if interval else revision
            if bucket == wall_bucket and urgent_wall_revision <= wall_sampled:
                return
            urgent = urgent_wall_revision > wall_sampled
            if coherent and not urgent and publisher.waiting_for_reader(revision):
                publisher.coalesced_samples += 1
                return
            if wall is not None and wall.label:
                if ((view_future is not None and not view_future.done())
                        or (field_future is not None and not field_future.done())):
                    return
                inputs = wall.label_inputs(current)
                if not _same_key(inputs, wall.inputs):
                    started = self.clock()
                    edits = wall.sample_label(current, inputs, defer_membership=True)
                    if edits is True:
                        wall.build_ms.append((self.clock() - started) * 1e3)
                    else:
                        snapshot = current.fork()
                        wall_future = view_worker.submit(build_wall, snapshot, revision, None if edits is False else edits)
                        if coherent:
                            wall_snapshot = snapshot
                        wall.inputs = wall.label_inputs(snapshot)
                        wall_bucket, wall_sampled = bucket, revision
                        return
            elif wall is not None:
                started = self.clock()
                wall.sample_mask(current, revision)
                wall.build_ms.append((self.clock() - started) * 1e3)
            if coherent:
                complete_cortex(current, revision, revision, timings, force=True)
            else:
                publisher.install_wall(wall.buffer, revision, revision)
            wall_bucket, wall_sampled = bucket, revision

        def sample_view_fields(current, revision, simulated):
            nonlocal field_future, field_bucket
            if field_future is not None:
                if not field_future.done():
                    return
                field_future.result()
                field_future = None
            bucket = math.floor(simulated / VIEW_FIELD_INTERVAL_S + 1e-9)
            if (bucket == field_bucket or (view_future is not None and not view_future.done())
                    or (wall_future is not None and not wall_future.done())):
                return
            started = self.clock()
            fork = current.fork()
            stats['viewFieldForkMs'].append((self.clock() - started) * 1e3)
            field_future = view_worker.submit(build_view_fields, fork, revision)
            field_bucket = bucket

        def build_view(fork, revision, seq, fields):
            nonlocal view_process
            event = {'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'view',
                     'revision': revision, 'inputSeq': seq}
            try:
                identity = f'episode:{self.episode_id}:{revision}'
                if fields is not None and {'stateId', 'slots', 'fragments'}.issuperset(fields):
                    view = _requested_view(fork, identity, fields)
                else:
                    if view_process is None:
                        from multiprocessing import get_context
                        view_process = ProcessPoolExecutor(max_workers=1, mp_context=get_context('spawn'),
                                                           initializer=_open_view_process,
                                                           initargs=(_view_process_source(fork),))
                    from .surgical_removal_field import state_for_export
                    state = state_for_export(fork.state)
                    view = view_process.submit(_view_in_process, state, fork.actions, fork.history,
                                               identity, fields).result()
                if fields is None or 'fragments' in fields:
                    view['fragments'] = view_fields.fragments(fork)
                if fields is not None:
                    view = {key: view[key] for key in ('stateId', *fields) if key in view}
                event['view'] = view
            except Exception as error:  # noqa: BLE001 - one display failure must not stop the simulation
                event['error'] = {'code': 'EPISODE_VIEW_FAILED', 'message': str(error)[:500]}
            with self._cond:
                deliver = self._stop is None and not view_closed.is_set() and seq == self._view_request_seq
            if deliver:
                emit(event)

        def report_between(entry):
            """An exchange or extraction the loop ran between ticks (at once, or when it reached its hand's turn)."""
            goal, outcome = entry['goal'], entry['outcome']
            seq, slot, kind, status = goal.input_seq, goal.goal['slot'], goal.goal['kind'], outcome['status']
            if kind == 'exchange':
                changed = entry['instrumentBefore'] != entry['instrumentAfter']
                reason = outcome.get('reason') if status == 'rejected' else None if changed else 'TOOL_ALREADY_SELECTED'
            else:
                changed = status != 'rejected'
                reason = outcome.get('reason') if status == 'rejected' else None
            disposition(seq, slot, status, reason, entry['revision'] + 1 if status != 'rejected' else None,
                        toolStateChanged=changed, operation=kind,
                        outcomeClass=_goal_outcome(status, outcome.get('reason'))['outcomeClass'])
            if seq in arrivals and status != 'rejected':
                arrivals.pop(seq)
                exchanges[seq] = (slot, entry['startedAt'], entry['endedAt'])
            else:
                arrivals.pop(seq, None)
            emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'goal', 'revision': entry['revision'],
                  'slot': slot, 'goal': kind, 'status': status, 'reason': outcome.get('reason'), 'inputSeq': seq,
                  'setSeq': seq, **_goal_outcome(status, outcome.get('reason'))})

        def report_goals():
            """Goal events (and between-tick runs) in the order they ended."""
            nonlocal reported, reported_between
            for entry in loop.between[reported_between:]:
                if entry['endedIndex'] <= reported:
                    report_between(entry)
                    reported_between += 1
            for index, goal in enumerate(loop.ended[reported:], reported + 1):
                # inputSeq: the cancelGoal (or stopEpisode) that ended a cancelled goal, else the setGoal that created
                # it; setSeq is always the creating setGoal (a goal that is cancelled would otherwise lose it).
                if goal.input_seq in arrivals and goal.status in ('replaced', 'cancelled'):
                    arrivals.pop(goal.input_seq)
                if not goal.sampled and goal.status in ('replaced', 'cancelled'):
                    disposition(goal.input_seq, goal.goal['slot'],
                                'superseded' if goal.status == 'replaced' else 'cancelled',
                                'REPLACED_BEFORE_TICK' if goal.status == 'replaced' else 'CANCELLED_BEFORE_TICK')
                ended_by = goal.end_seq if goal.status == 'cancelled' and goal.end_seq is not None else goal.input_seq
                emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'goal', 'revision': loop.revision,
                      'slot': goal.goal['slot'], 'goal': goal.goal['kind'], 'status': goal.status, 'reason': goal.reason,
                      'inputSeq': ended_by, 'setSeq': goal.input_seq, **_goal_outcome(goal.status, goal.reason)})
                for entry in loop.between[reported_between:]:
                    if entry['endedIndex'] > index:
                        break
                    report_between(entry)
                    reported_between += 1
            reported = len(loop.ended)
            for entry in loop.between[reported_between:]:
                report_between(entry)
            reported_between = len(loop.between)

        def apply(seq, command, payload, received_at):
            nonlocal pending_view
            input_seq[0] = seq
            if paused_at is not None and command in ('setGoal', 'cancelGoal'):
                refuse_while_paused(seq, command, payload)
                return
            if command == 'setGoal':
                if received_at is not None:
                    arrivals[seq] = received_at
                goal = payload['goal']
                slot = goal['slot']
                try:
                    # An exchange or extraction that runs at once is reported with the goals (``report_between``).
                    loop.set_goal(payload['goal'], seq)
                except ValueError as error:
                    arrivals.pop(seq, None)
                    disposition(seq, slot, 'refused', str(error))
                    emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'goal', 'revision': loop.revision,
                          'slot': payload['goal']['slot'], 'goal': payload['goal']['kind'], 'status': 'refused',
                          'reason': str(error), 'inputSeq': seq, 'setSeq': seq, **_goal_outcome('refused', str(error))})
                    return
            elif command == 'cancelGoal':
                cancelled = loop.cancel_goal(payload['slot'], seq)   # with every goal waiting behind it
                disposition(seq, payload['slot'], 'cancelled' if cancelled else 'accepted',
                            'CANCELLED_GOAL' if cancelled else 'NO_GOAL_TO_CANCEL',
                            setSeq=cancelled.input_seq if cancelled else None)
            elif command == 'episodeAck':
                publisher.ack(payload['revision'])
            elif command == 'requestView':
                pending_view = (seq, payload['fields'])
            elif command == 'saveEpisode':
                paused = self.clock()
                loop.commit()
                with loop.foreign_scene_code():
                    saved = session.execute('saveCase', {'caseHash': identity, 'path': payload['path']},
                                            _Request(f'{self.episode_id}:save:{seq}'), lambda *unused, **kw: None)
                # A live verified-cache capture (episode_commit) makes the save a warm entry (publish_saved_checkpoint).
                publication = saved.get('verifiedCachePublication') if isinstance(saved, dict) else None
                # The save flushed the deferred commit; the next commit sets the sole-writer identity again.
                spent = self.clock() - paused
                if paused_at is None:   # a pause's own span is counted whole at its resume
                    stats['pausedS'] += spent
                stats['saves'].append({'revision': loop.revision, 'stateId': last['stateId'], 'position': last['position'],
                                       'ms': spent * 1e3, 'path': payload['path'], 'verifiedCachePublication': publication})
                emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'saved', 'revision': loop.revision,
                      'stateId': last['stateId'], 'position': last['position'], 'ms': spent * 1e3,
                      'verifiedCachePublication': publication})
                loop.rebase()
            elif command == 'pauseEpisode':
                pause(seq)
            elif command == 'resumeEpisode':
                resume(seq)
            report_goals()

        def finish_lanes(final_revision, *, digest=True):
            """Bring the wall, cortical and view-field lanes to the committed endpoint, labelled ``final_revision``
            (the end of the episode: its last tick plus one; a pause: its last tick)."""
            nonlocal wall_future, wall_snapshot, field_future
            if field_future is not None:
                field_future.result()
                field_future = None
            if wall is not None:
                if wall_future is not None:
                    finish_wall(wall_future, final_revision, publish=not coherent)
                    wall_future, wall_snapshot = None, None
                if wall.label:
                    inputs = wall.label_inputs(engine)
                    if not _same_key(inputs, wall.inputs) and not wall.sample_label(engine, inputs):
                        finish_wall(view_worker.submit(build_wall, engine, final_revision), final_revision,
                                    publish=not coherent)
                else:
                    wall.sample_mask(engine, final_revision)
            if coherent:
                complete_cortex(engine, final_revision, final_revision, force=True)
            if wall is not None:
                if not coherent:
                    publisher.install_wall(wall.buffer, final_revision, final_revision)
                if digest:
                    wall_revision = publisher.current[stream.WALL][0]
                    started = self.clock()
                    emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'wallDigest',
                          'revision': wall_revision, 'bandDigest': wall.digest()})
                    stats['wallDigestMs'] = (self.clock() - started) * 1e3
            view_worker.submit(build_view_fields, engine, final_revision, force=True).result()

        def event(kind, **fields):
            emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': kind, **fields})

        def pause(seq):
            """``pauseEpisode``: end every goal, deactivate the active hands through the ordinary tick path, commit, flush
            the lanes and FIELD of the committed state, then report it. No tick runs until ``resumeEpisode``."""
            nonlocal paused_at
            if paused_at is None:
                paused_at = self.clock()
                for slot in loop.pending_slots():
                    loop.cancel_goal(slot, seq, 'EPISODE_PAUSED')
                report_goals()
                # Transient activation only: a hand that holds (a suction grip, a retractor, a grasp) keeps its hold.
                active = [slot for slot in sorted(engine.state['slots']) if engine.state['slots'][slot]['active']
                          and slot not in engine.state['holds'] and not engine.state['slots'][slot].get('grip')]
                for slot in active:
                    loop.set_goal({'kind': 'deactivate', 'slot': slot}, seq)
                for _ in range(PAUSE_DEACTIVATE_TICKS):
                    if not loop.goals:
                        break
                    loop.step()
                    report_goals()
                for slot in loop.pending_slots():   # a deactivate the engine would not finish ends with the pause
                    loop.cancel_goal(slot, seq, 'EPISODE_PAUSED')
                report_goals()
                loop.commit()
                # Fields are labelled with the last tick's revision; the message takes the next number, so the first tick
                # after a resume (and a final flush at stop) never reuse a revision the consumer may have acknowledged.
                finish_lanes(loop.revision, digest=False)
                publisher.sample(engine, loop.revision, force=True, cortex=False if coherent else None)
                message = loop.revision + 1
                if publisher.coalesce or publisher.owed():
                    send_fields(message)
                    publisher.last_sent = min(publisher.last_sent, loop.revision)
                    flushed_message[0] = message
                pause_state.update(deactivated=[slot for slot in active if not engine.state['slots'][slot]['active']])
            event('paused', inputSeq=seq, revision=loop.revision, simSeconds=loop.sim_seconds(),
                  stateId=loop.state_id, deactivated=list(pause_state.get('deactivated', ())))

        def resume(seq):
            """``resumeEpisode``: re-anchor the pacing (no owed ticks, no catch-up for the paused wall time)."""
            nonlocal paused_at
            if paused_at is not None:
                stats['pausedS'] += self.clock() - paused_at
                paused_at = None
                loop.rebase()
                pause_state.clear()
                window.update(t=None, rows=0, sim=0., tick=[], publish=[], bytes=0)
            event('resumed', inputSeq=seq, revision=loop.revision)

        def refuse_while_paused(seq, command, payload):
            slot = payload['goal']['slot'] if command == 'setGoal' else payload['slot']
            kind = payload['goal']['kind'] if command == 'setGoal' else 'cancel'
            disposition(seq, slot, 'refused', 'EPISODE_PAUSED')
            event('goal', revision=loop.revision, slot=slot, goal=kind, status='refused', reason='EPISODE_PAUSED',
                  inputSeq=seq, setSeq=seq, **_goal_outcome('refused', 'EPISODE_PAUSED'))

        measure_work = profile_publication or _observe_tick is not None
        work_since_tick = 0.
        try:
            with loop.scene_scope(exclusive=_exclusive_scene, trusted_callbacks=_exclusive_scene):
                while True:
                    work_started = self.clock() if measure_work else None
                    with self._cond:
                        mail, self._mail = self._mail, []
                        stop = self._stop
                    if _control_feed is not None:
                        entries, finished = _control_feed(loop.revision)
                        mail.extend(entries)
                        if finished:
                            stop = 'Frozen workload complete.'
                    for item in mail:
                        input_started = self.clock() if profile_publication else None
                        if trace is not None and item[1] in ('setGoal', 'cancelGoal', 'saveEpisode', 'pauseEpisode', 'resumeEpisode'):
                            # Save commits at this boundary. The destination is incidental to the simulation.
                            trace['commands'].append({'afterRevision': loop.revision, 'seq': item[0], 'command': item[1],
                                                      'payload': {} if item[1] in ('saveEpisode', 'pauseEpisode', 'resumeEpisode') else item[2]})
                        apply(*item)
                        if profile_publication:
                            mailbox_ms += (self.clock() - input_started) * 1e3
                    if stop is not None:
                        if self._stop_seq is not None:
                            input_seq[0] = self._stop_seq
                        reason = stop
                        if paused_at is not None:
                            stats['pausedS'] += self.clock() - paused_at
                            paused_at = None
                        break
                    if paused_at is None and self.clock() - started_wall - stats['pausedS'] > self.max_wall_seconds:
                        reason = 'Wall budget reached.'
                        break
                    if (pending_view is not None and (view_future is None or view_future.done())
                            and (field_future is None or field_future.done())
                            and (wall_future is None or wall_future.done())):
                        seq, fields = pending_view
                        pending_view = None
                        started = self.clock()
                        fork = engine.fork()
                        stats['viewForkMs'].append((self.clock() - started) * 1e3)
                        view_future = view_worker.submit(build_view, fork, loop.revision, seq, fields)
                    if paused_at is not None:
                        # No tick and no simulated time while paused; the mailbox, requested views and the stop are served.
                        with self._cond:
                            if not self._mail and self._stop is None:
                                self._cond.wait(.05)
                        continue
                    due = loop.due()
                    if self.real_time and due is not None:
                        with self._cond:
                            remaining = due - self.clock()
                            if remaining > 0 and not self._mail and self._stop is None:
                                if measure_work:
                                    work_since_tick += self.clock() - work_started
                                self._cond.wait(remaining)
                                if measure_work:
                                    work_started = self.clock()
                            woke = bool(self._mail) or self._stop is not None
                        if woke or due - self.clock() > 0:
                            if measure_work:
                                work_since_tick += self.clock() - work_started
                            continue   # apply the command first; the tick still starts no earlier than it is due
                    if self.before_tick is not None:
                        with loop.foreign_scene_code():
                            self.before_tick(loop)
                    # Opt-in receipt only: CPU time of this thread across the tick, beside its wall time (waiting vs executing).
                    cpu_started = time.thread_time() if profile_publication else 0.
                    row = loop.step()
                    report_goals()
                    if profile_publication and publication_rows:
                        publication_rows[-1]['stepCpuMs'] = (time.thread_time() - cpu_started) * 1e3
                    if measure_work:
                        work_ms = (work_since_tick + (self.clock() - work_started)) * 1e3
                        work_since_tick = 0.
                        if profile_publication:
                            publication_rows[-1]['workMs'] = work_ms
                        if _observe_tick is not None:
                            _observe_tick(row, work_ms)
        except Exception as error:  # noqa: BLE001 - reported; the last committed state stays installed
            failure = error
        finally:
            view_closed.set()

        try:
            if failure is None:
                if field_future is not None:
                    field_future.result()
                with loop.scene_scope(exclusive=_exclusive_scene, trusted_callbacks=_exclusive_scene):
                    loop.close(self._stop_seq)
                report_goals()
                # The writer is done. Finish both lanes at the same endpoint before the terminal result.
                final_revision = loop.revision + 1
                finish_lanes(final_revision)
        except Exception as error:  # noqa: BLE001
            failure = error
        finally:
            view_worker.shutdown(wait=True, cancel_futures=True)
            if view_process is not None:
                view_process.shutdown(wait=True, cancel_futures=True)
        end_seq = None
        if failure is None:
            # Flush at stop: the interval fields are sampled from the committed endpoint, and whatever the
            # acknowledged base lacks (a change not yet sent, or sent and not acknowledged) goes in one last
            # cumulative FIELD message, seq = last tick + 1 with the FINAL flag, so the consumer ends with every field
            # of the endpoint. (After a failure the loop's engine may hold a tick that was never committed: no flush.)
            end_seq = loop.revision + 1
            publisher.sample(engine, end_seq, force=True, cortex=False if coherent else None)
            if publisher.coalesce or publisher.owed():
                if flushed_message[0] >= end_seq:   # stopped while paused: the pause flush already used this revision
                    end_seq = flushed_message[0] + 1
                send_fields(end_seq, final=True, record_bytes=terminal_records if profile_publication else None)
        rows = loop.rows
        wall_seconds = self.clock() - started_wall
        cached = session.surgical_sessions.get(identity)
        summary = {'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'reason': reason,
                   'status': 'failed' if failure is not None else 'stopped', 'catchUp': CATCH_UP_POLICY,
                   'rateHz': loop.rate, 'ticks': len(rows), 'wallSeconds': wall_seconds, 'pausedSeconds': stats['pausedS'],
                   'simulatedSeconds': rows[-1]['simSeconds'] if rows else 0.,
                   'ticksPerSecond': len(rows) / max(wall_seconds - stats['pausedS'], 1e-9),
                   'simulatedOverWall': (rows[-1]['simSeconds'] if rows else 0.) / max(wall_seconds - stats['pausedS'], 1e-9),
                   'behindTicksMax': rows.behind_max,
                   'behindTicksEnd': rows[-1]['behindTicks'] if rows else 0,
                   'overruns': rows.overruns, 'tickMs': _percentiles(stats['tickMs']),
                   'publishMs': _percentiles(stats['publishMs']), 'commitInstallMs': _percentiles(stats['commitInstallMs']),
                   'viewForkMs': _percentiles(stats['viewForkMs']), 'viewForks': len(stats['viewForkMs']),
                   'viewFieldForkMs': _percentiles(stats['viewFieldForkMs']),
                   'publicationPreparationMs': preparation_ms,
                   'poses': stats['poses'], 'poseBytes': stats['poseBytes'], 'fieldMessages': stats['fieldMessages'],
                   'coalescedFieldTicks': publisher.coalesced_frames,
                   'coalescedSampleTicks': publisher.coalesced_samples,
                   'fieldBytes': stats['fieldBytes'],
                   'bytesPerSecond': (stats['poseBytes'] + stats['fieldBytes']) / max(wall_seconds - stats['pausedS'], 1e-9),
                   'commits': loop.commits, 'checkpointPeriodSeconds': CHECKPOINT_PERIOD_S, 'saves': stats['saves'],
                   'goalEnds': [{'slot': g.goal['slot'], 'goal': g.goal['kind'], 'status': g.status, 'reason': g.reason}
                                for g in loop.ended],
                   'stateId': last['stateId'], 'position': last['position'], 'startPosition': start_actions,
                   'installedStateId': (session.__dict__.get('surgical_step_identity') or (None, None, None))[2]
                   if cached is not None and cached[1] is not engine else None}
        if profile_publication:
            summary['publicationProfile'] = {'preparationMs': preparation_ms, 'ticks': publication_rows,
                                             'viewSamples': view_rows, 'terminalRecordBytes': terminal_records}
        if trace is not None:
            summary['controlTrace'] = {**trace, 'ticks': len(rows), 'status': summary['status'],
                                       'finalStateId': last['stateId'], 'failure': str(failure)[:500] if failure is not None else None}
        if wall is not None:
            summary['wall'] = {'journalCalls': wall.changes, 'journalMisses': wall.none,
                               'missCauses': dict(wall.none_causes), 'fallbacks': wall.fallbacks,
                               'fallbackRevisions': wall.fallback_revisions,
                               'fallbackRows': wall.fallback_rows, 'fallbackBytes': wall.fallback_bytes,
                               'membershipChecks': wall.membership_checks, 'recordRows': stats['wallRecordRows'],
                               'recordBytes': stats['wallRecordBytes'], 'ageTicks': _percentiles(wall_ages),
                               'sampleMs': _percentiles(wall.build_ms), 'digestMs': stats.get('wallDigestMs')}
        if failure is not None:
            summary['failure'] = {'code': getattr(failure, 'code', 'EPISODE_TICK_FAILED'), 'message': str(failure)[:500],
                                  'lastCommittedStateId': last['stateId'], 'lastCommittedPosition': last['position'],
                                  'uncommittedTicksLost': len(loop._run), 'revision': loop.revision}
            emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'failed', **summary['failure']})
        if emit_binary is not None:
            final_seq = end_seq or loop.revision
            emit_binary(stream.END, stream.frame(stream.END, self.episode_id, final_seq, final_seq, input_seq[0], b''))
        return summary


def runtime_episode_job(runtime, runner, args, request):
    """Run ``runner`` as the job of the sidecar's numerical worker (desktop_bridge.BridgeRuntime).

    Its JSON events are ``live`` events of the request; POSE and FIELD frames go to the binary state stream when
    ``args['stateStream']`` is true. The terminal result is the summary. While it runs, any other numerical request
    stops it first (the worker never has two writers); ``episodeInput`` only posts to the mailbox.
    """
    def emit_live(payload):
        with runtime._lock:
            if not request.terminal:
                runtime.emit({'id': request.request_id, 'event': 'live', 'live': payload})

    writer = runtime.stream if args.get('stateStream') is True else None
    send = writer.put if writer is not None else None
    coalesced = None
    if getattr(runner, 'engine', None) == 'native' and hasattr(writer, 'native_delivery'):
        send, coalesced = writer.native_delivery()

    def emit_binary(kind, job):
        if writer.failure is not None:
            raise RuntimeError('STREAM_FAILED: ' + str(writer.failure))
        if not request.terminal:
            return send(kind, job)
    try:
        # BridgeRuntime accepts custom Python emitters in tests and embedded clients. The sidecar's own
        # encoder only receives detached wire data and executes on the worker that owns the scene.
        bridge = sys.modules.get(type(runtime).__module__)
        stock_session = type(runtime.session) is getattr(bridge, 'BridgeSession', None)
        emit_code = getattr(runtime.emit, '__code__', None)
        main_code = getattr(getattr(bridge, 'main', None), '__code__', None)
        stock_emit = (stock_session and main_code is not None and getattr(emit_code, 'co_name', None) == 'emit'
                      and any(code is emit_code for code in main_code.co_consts))
        summary = runner.run(runtime.session, args, emit_live, emit_binary if writer is not None else None,
                             _exclusive_scene=stock_emit)
        if writer is not None:
            writer.flush()
            if coalesced is not None:
                summary['pipeCoalesced'] = coalesced
            # Attribute writer samples to this episode and release them at END.
            if hasattr(writer, 'stats'):
                if 'nativeLatency' in summary:
                    summary['nativeLatency']['pipe'] = writer.stats
                writer.stats = []
        runtime._terminal(request, 'result', result=summary)
    except Exception as exc:  # noqa: BLE001 - the request's terminal error
        runtime._terminal(request, 'error', error={'code': getattr(exc, 'code', None) or str(exc).split(':', 1)[0][:64]
                                                    or 'OPERATION_FAILED', 'message': str(exc)})
    finally:
        runtime.session.prune_transfers()
        with runtime._lock:
            if getattr(runtime, '_episode', None) is runner:
                runtime._episode = None
            runtime._requests.pop(request.request_id, None)
