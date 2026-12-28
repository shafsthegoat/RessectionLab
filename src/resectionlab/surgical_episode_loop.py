"""The persistent episode loop of stepping revision 3 (``resectionlab.episode-loop.v1``).

One writer per practice episode advances the world one world tick at a time for as long as the episode is open, with
or without input. Input is a goal per slot, set or cancelled at any time:

* ``place`` (pose), ``hold``, ``grasp``, ``release``, ``activate`` and ``deactivate`` (parameters) take one tick;
* ``hold`` and ``grasp`` may carry a ``pose``: a closing stroke steered toward it as ``move`` is (the engine's hold or
  grasp along a path, as a practice hold or grasp sends it), one hold or grasp control per tick, ending done at the
  pose or partial at contact (a stroke to the hand's own pose is the one-tick hold or grasp in place);
* ``move`` to a pose (optionally ``apply`` while moving, a ``pivot``) moves at most ``speedMmPerSecond`` and
  ``angularDegPerSecond`` per second, the live loop's declared steering caps (``surgical_live_loop.steer_pose``), and
  ends when the pose is reached;
* ``steer`` is a velocity goal (``velocityMmPerSecond``, optionally ``apply``): the existing keys drive the tool
  through the same path; it lasts until cancelled or replaced;
* ``apply`` acts in place for ``seconds`` (or until cancelled);
* ``withdraw`` retracts along the shaft by ``distanceMm`` (50 mm, as the engine's withdraw) at the steering speed cap,
  then withdraws in place;
* ``exchange`` (instrument) and ``extract`` (parameters) are ordinary actions, each recorded between runs as its own
  action (``extract`` is not a quantum control: the engine extracts as a standalone action ending on a world tick).

**Order of input.** Goals of one hand keep their mailbox order; none is dropped before a tick sampled it. A newer goal
takes the hand at once only from a goal that yields (``Goal.yields``): one that a tick already sampled and that is a
pose target (``move``, ``steer``), an open-ended ``apply`` or a one-tick goal whose control ran (as before: a running
drag or dwell gives way to the next input). Otherwise the newer goal waits in the hand's queue (``queued``): behind a
goal no tick has sampled yet, behind a ``withdraw`` or an ``apply`` for ``seconds`` until it ends, and behind every
goal already waiting. The only coalescing is of a stale pose target: a ``move`` or ``steer`` that no tick sampled is
replaced (``superseded``) by a newer ``move`` or ``steer`` of the same hand. A one-tick goal whose control ran hands
its ending tick to the next waiting goal, so a burst of discrete inputs runs one per tick in order. ``cancelGoal``
ends the hand's goal and every goal waiting behind it. The reference path ``episode-goal-replace`` restores
replacement of any goal by the newest (and the refusal of a goal behind a pending ``deactivate`` or ``release``).

Each tick the goals give at most one control per slot. With a control the tick is one ``quantum`` (both hands may move
in the same tick, left then right); without one it is a one-tick ``advance`` of the world, O(1) at rest. An open bleed
keeps the world ticking with nothing held. A control that stops at contact ends its goal as partial with the engine's
reason; a refused control ends its goal and the tick runs without it. The CUSA's aspiration dwell
(``TISSUE_ASPIRATION_IN_PROGRESS``: the tip waits on tissue it is still aspirating) is not a stop: a held ``move``
or ``steer`` with ``apply``, or an ``apply``, continues on the next tick while the tick moved its hand or removed
material; a dwell that did neither (tissue ahead the tip cannot take) ends it as partial (the reference path
``episode-dwell-ends-goal`` ends it on every dwell, as before). What ran is what is recorded.

**Recording.** Ticks run on the engine without a state id (``SurgicalEngine.tick_uncommitted``). At a commit boundary
the ticks since the last one are recorded as ONE action whose execution equals them (``commit_ticks``): a run of
quanta (``operation: 'quanta'``, one control list per tick) or a coalesced ``advance``. The canonical state id is
computed only there. A goal set, replaced, ended or cancelled is NOT a boundary: the newest goal per hand is read at
the start of each tick, and a pointer drag that re-targets a goal every tick records one action per checkpoint, not
one per tick. Checkpoints (the only boundaries): the tick of an ``activate``, ``deactivate``, ``hold``, ``grasp`` or
``release`` control (an action of its own: committed before and after it), an exchange or an extraction (its own
action), a change between quanta and idle (the ``quanta`` action cannot hold an idle tick), every
``CHECKPOINT_PERIOD_S`` of simulated time (and at the latest ``ADVANCE_MAX_SECONDS``), a save, the end of the episode.
Replay needs no goal logic: the ``quanta`` action carries the controls of every tick that ran, so a cold replay
reproduces every checkpoint id. The goals themselves are provenance: ``goalRows`` on the history entry of the commit
that holds the tick (never in the action, whose canonical form enters the next state id): one row ``[tickIndexInRun,
slot, kind, inputSeq, targets]`` per hand and tick in which the hand's goal changed (at most one per tick, so at most
the tick rate per second), ``targets`` holding only the keys of ``pose``, ``velocityMmPerSecond`` and ``parameters``
that differ from the last row of that hand (an ended goal: kind ``end`` and ``{status}``). Every tick carries a revision
integer for publication (POSE frames); the publisher never makes the simulation wait.

**Pacing.** With ``real_time`` the loop starts each tick no earlier than its simulated time on the wall clock; a tick
that overruns its budget is never shortened or dropped: the loop reports how many ticks it is behind and the ratio
of simulated to wall time. A cancel and a hard wall-clock watchdog end the loop; there is no simulated-time cap and
no idle exit.
"""
from __future__ import annotations

import array
import contextlib
import copy
import math
import time
from collections import deque

import numpy as np

from . import reference_paths, surgical_scene, surgical_world_clock as world_clock
from .surgical_suction_traction import ACQUISITION_REVISION_PARAMETER, SHIFT_REVISION_PARAMETER

SCHEMA = 'resectionlab.episode-loop.v1'
# The declared catch-up policy of a real-time episode: a tick that overruns is never shortened, skipped or rescaled;
# the owed ticks run back to back without sleeping until the loop is on time again. A deliberate pause (a save, or
# ``pauseEpisode`` until ``resumeEpisode``) re-anchors the pacing instead of being owed (``EpisodeLoop.rebase``), and is
# reported as paused wall time.
CATCH_UP_POLICY = {'schema': 'resectionlab.episode-catch-up.v1', 'name': 'run-owed-ticks', 'sleepWhileBehind': False,
                   'skipPhysics': False, 'rescaleDt': False, 'rebasedPauses': ['save', 'pause']}
GOAL_KINDS = ('place', 'move', 'steer', 'apply', 'hold', 'grasp', 'release', 'withdraw', 'activate', 'deactivate',
              'exchange', 'extract')
ONE_TICK = ('place', 'hold', 'grasp', 'release', 'activate', 'deactivate')
# Ordinary actions recorded between runs (their own action and checkpoint), run when they reach the head of the hand.
BETWEEN_TICKS = ('exchange', 'extract')
# Pose targets: the only goals an unsampled newer goal may coalesce (replace before any tick sampled them).
POSE_TARGETS = ('move', 'steer')
# Discrete controls that may carry a pose: a closing stroke toward it, one control of their own kind per tick.
STROKES = ('hold', 'grasp')
GOAL_REPLACE_REFERENCE = 'episode-goal-replace'
WITHDRAW_DISTANCE_MM = 50.
TICK_BUDGET_S = 0.025
# A commit costs a canonical state id (2.9 ms on the late CTRL_1277 state) and, in the packaged sidecar, a verified-cache
# capture (up to 80 ms at p95): ticks are committed at checkpoints, at the latest every this much simulated time.
# The uncommitted ticks a failure would lose are bounded by it. 2 s until the capture is incremental, then 1 s.
CHECKPOINT_PERIOD_S = 2.0
SCENE_PROOF_INTERVAL_TICKS = 40
SCENE_PROOF_REFERENCE = 'episode-scene-proof-per-tick'
LEDGER_DIGEST_REFERENCE = 'episode-ledger-digest'
# Controls whose tick is a checkpoint of its own: a discrete change of what the instrument does.
CHECKPOINT_OPERATIONS = ('activate', 'deactivate', 'hold', 'grasp', 'release')
# The tick rows an episode keeps for its consumers: the newest ``ROWS_WINDOW`` (one minute at 40 Hz) and exact running
# aggregates over all of them (count, tick ms, overruns, the largest ``behindTicks``). Rows are reports, never state:
# no id depends on them. ``episode-rows-unbounded`` keeps every row (the earlier list).
ROWS_WINDOW = 2400
ROWS_UNBOUNDED_REFERENCE = 'episode-rows-unbounded'
DWELL_ENDS_GOAL_REFERENCE = 'episode-dwell-ends-goal'
# A held cut continues through the CUSA's aspiration dwell (the tip waits while tissue ahead is aspirated).
CONTINUING_DWELL = frozenset(('TISSUE_ASPIRATION_IN_PROGRESS',))
DWELL_PROGRESS_MM = 1e-6   # a dwell tick moving the hand less than this (numerical noise) and removing nothing ends the goal
_TARGET_KEYS = ('pose', 'velocityMmPerSecond', 'parameters')
_INTEGER_PARAMETERS = {SHIFT_REVISION_PARAMETER, ACQUISITION_REVISION_PARAMETER}
_GOAL_FIELDS = {'kind', 'slot', 'pose', 'parameters', 'apply', 'speedMmPerSecond', 'angularDegPerSecond', 'pivot',
                'velocityMmPerSecond', 'seconds', 'distanceMm', 'instrument'}


class EpisodeSceneChanged(RuntimeError):
    """The live source changed. Discard ticks since the last installed commit."""

    code = 'EPISODE_SCENE_CHANGED'


def _number(value, label, low=-math.inf, high=math.inf, *, keep_type=False):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'EPISODE_GOAL_INVALID: {label}')
    return value if keep_type else float(value)


def validate_goal(goal):
    """A checked copy of a goal (``setGoal``'s payload)."""
    from .surgical_live_loop import STEER_MAX_ANGULAR_DEG_PER_S, STEER_MAX_SPEED_MM_PER_S, _pose
    if not isinstance(goal, dict) or set(goal) - _GOAL_FIELDS or goal.get('kind') not in GOAL_KINDS:
        raise ValueError('EPISODE_GOAL_INVALID: fields or kind')
    if goal.get('slot') not in ('left', 'right'):
        raise ValueError('EPISODE_GOAL_INVALID: slot')
    kind = goal['kind']
    checked = {'kind': kind, 'slot': goal['slot']}
    parameters = goal.get('parameters', {})
    if not isinstance(parameters, dict) or len(parameters) > 32:
        raise ValueError('EPISODE_GOAL_INVALID: parameters')
    # Revision selectors must reach the engine in the original JSON numeric type.
    checked['parameters'] = {str(k): _number(v, 'parameter ' + str(k), keep_type=k in _INTEGER_PARAMETERS)
                             for k, v in parameters.items()}
    stroke = kind in STROKES and 'pose' in goal
    if kind in ('place', 'move') or stroke:
        try:
            checked['pose'] = _pose(goal.get('pose'), 'pose')
        except ValueError:
            raise ValueError('EPISODE_GOAL_INVALID: pose') from None
    elif 'pose' in goal:
        raise ValueError('EPISODE_GOAL_INVALID: only place, move, hold and grasp take a pose')
    if kind in ('move', 'steer', 'withdraw') or stroke:
        checked['speedMmPerSecond'] = _number(goal.get('speedMmPerSecond', STEER_MAX_SPEED_MM_PER_S), 'speed', 0.,
                                              STEER_MAX_SPEED_MM_PER_S)
        checked['angularDegPerSecond'] = _number(goal.get('angularDegPerSecond', 30.), 'angular speed', 0.,
                                                 STEER_MAX_ANGULAR_DEG_PER_S)
    if kind in ('move', 'steer'):
        if type(goal.get('apply', False)) is not bool:
            raise ValueError('EPISODE_GOAL_INVALID: apply')
        checked['apply'] = goal.get('apply', False)
    if kind == 'move' or stroke:
        pivot = goal.get('pivot')
        if pivot is not None and (not isinstance(pivot, list) or len(pivot) != 3):
            raise ValueError('EPISODE_GOAL_INVALID: pivot')
        checked['pivot'] = None if pivot is None else [_number(v, 'pivot') for v in pivot]
    if kind == 'steer':
        velocity = goal.get('velocityMmPerSecond')
        if not isinstance(velocity, list) or len(velocity) != 3:
            raise ValueError('EPISODE_GOAL_INVALID: velocity')
        checked['velocityMmPerSecond'] = [_number(v, 'velocity') for v in velocity]
        if float(np.linalg.norm(checked['velocityMmPerSecond'])) > checked['speedMmPerSecond'] + 1e-9:
            raise ValueError('EPISODE_GOAL_INVALID: velocity above the speed cap')
    if kind == 'apply' and 'seconds' in goal:
        checked['seconds'] = _number(goal['seconds'], 'seconds', 0., 3600.)
    if kind == 'withdraw':
        checked['distanceMm'] = _number(goal.get('distanceMm', WITHDRAW_DISTANCE_MM), 'distance', 0., 250.)
    if kind == 'exchange':
        if not isinstance(goal.get('instrument'), str):
            raise ValueError('EPISODE_GOAL_INVALID: instrument')
        checked['instrument'] = goal['instrument']
    return checked


def _holding(engine, slot):
    """Whether the hand holds something (a grasp or hold of the engine, a suction grip or an operative body)."""
    if slot in engine.state['holds'] or engine.state['slots'][slot].get('grip'):
        return True
    if getattr(engine, '_operative', False):
        from .surgical_operative_exposure import holding
        return holding(engine, slot)
    return False


def _axis(quaternion):
    from .surgical_live_loop import _rotate, _unit
    return _rotate(_unit(quaternion), [0., 0., 1.])


class Goal:
    """One slot's goal compiled into one control per tick."""

    def __init__(self, goal, rate, input_seq=None):
        self.goal = goal
        self.rate = rate
        # The mailbox sequence of the ``setGoal`` that created this goal, and of the ``cancelGoal`` that ended it (the
        # stream's goal events carry both so a renderer can match a reply's ``inputSeq`` to the goal it concerns).
        self.input_seq = input_seq
        self.end_seq = None
        self.ticks = 0
        self.status = 'active'
        self.sampled = 0
        self.no_effect_reason = None
        self.reason = None
        self.retracted = 0.
        self.limit = None if 'seconds' not in goal else max(1, round(goal['seconds'] * rate))

    def finish(self, status, reason=None):
        self.status, self.reason = status, reason

    def yields(self):
        """Whether a newer goal of the hand may take this one's place: only once a tick sampled it, and then a pose
        target (``move``, ``steer``), an open-ended ``apply`` or a one-tick goal whose control ran; a ``withdraw`` and
        an ``apply`` for ``seconds`` are transitions that finish first."""
        kind = self.goal['kind']
        return bool(self.sampled) and (kind in POSE_TARGETS or kind in ONE_TICK
                                       or kind == 'apply' and 'seconds' not in self.goal)

    def control(self, engine):
        """This tick's control, or None (the goal has nothing to do this tick; a finished goal is then removed)."""
        from .surgical_live_loop import steer_pose
        self.no_effect_reason = None
        goal, tick = self.goal, 1. / self.rate
        kind, slot = goal['kind'], goal['slot']
        state = engine.state['slots'][slot]
        if kind in ONE_TICK and 'pose' not in goal or kind == 'place':
            if self.ticks:
                self.finish('done')
                return None
            control = {'slot': slot, 'operation': kind}
            if kind == 'place':
                control['path'] = [copy.deepcopy(goal['pose'])]
            if goal['parameters']:
                control['parameters'] = dict(goal['parameters'])
            return control
        if kind == 'apply':
            if self.limit is not None and self.ticks >= self.limit:
                self.finish('done')
                return None
            return {'slot': slot, 'operation': 'apply', **({'parameters': dict(goal['parameters'])} if goal['parameters'] else {})}
        if kind == 'withdraw':
            if self.retracted >= goal['distanceMm'] - 1e-9:
                if self.ticks and self.status == 'withdrawn':
                    self.finish('done')
                    return None
                self.status = 'withdrawn'
                return {'slot': slot, 'operation': 'withdraw',
                        'pose': {'position': list(state['position']), 'quaternion': list(state['quaternion'])}}
            step = min(goal['speedMmPerSecond'] * tick, goal['distanceMm'] - self.retracted)
            self.retracted += step
            end = (np.asarray(state['position'], float) - _axis(state['quaternion']) * step).tolist()
            return {'slot': slot, 'operation': 'move', 'path': [{'position': end, 'quaternion': list(state['quaternion'])}]}
        if kind == 'steer':
            velocity = np.asarray(goal['velocityMmPerSecond'])
            if not velocity.any() and not goal['apply']:
                self.no_effect_reason = 'ZERO_STEERING_VELOCITY'
                return None
            end = (np.asarray(state['position'], float) + velocity * tick).tolist()
            return {'slot': slot, 'operation': 'apply' if goal['apply'] else 'move',
                    'path': [{'position': end, 'quaternion': list(state['quaternion'])}],
                    **({'parameters': dict(goal['parameters'])} if goal['parameters'] else {})}
        # move, or a hold or grasp stroke
        intent = {'target': goal['pose'], 'speedMmPerSecond': goal['speedMmPerSecond'],
                  'angularDegPerSecond': goal['angularDegPerSecond'], 'pivot': goal['pivot']}
        pose, moved, blocked = steer_pose(state, intent, tick)
        if blocked is not None:
            self.finish('refused', blocked)
            return None
        parameters = {'parameters': dict(goal['parameters'])} if goal['parameters'] else {}
        if kind in STROKES:
            if not moved and not self.ticks:
                return {'slot': slot, 'operation': kind, **parameters}   # at the pose already: in place
            if not moved or self.ticks and _holding(engine, slot):
                self.finish('done')   # at the pose, or the jaws (blade) took hold: the stroke ends there
                return None
            return {'slot': slot, 'operation': kind, 'path': [pose], **parameters}
        if not moved:
            self.no_effect_reason = 'TARGET_ALREADY_REACHED'
            self.finish('done')
            return None
        return {'slot': slot, 'operation': 'apply' if goal['apply'] else 'move', 'path': [pose], **parameters}


class EpisodeLoop:
    """The single writer of one revision-3 practice episode (see the module docstring)."""

    def __init__(self, engine, *, real_time=False, watchdog_s=math.inf, publish=None, clock=time.perf_counter,
                 tick_budget_s=TICK_BUDGET_S, on_commit=None, report_control_effects=False):
        if not world_clock.revision_3(engine):
            raise ValueError('EPISODE_LOOP_REQUIRES_STEPPING_REVISION_3')
        refusal = engine.uncommitted_ticks_refusal()
        if refusal is not None:
            raise ValueError(refusal)
        self.engine = engine
        self.rate = engine.state[world_clock.FIELD]['rateHz']
        self.tick = 1. / self.rate
        self.real_time, self.watchdog_s, self.publish, self.clock = real_time, watchdog_s, publish, clock
        self.tick_budget_s = tick_budget_s
        # ``on_commit(result, action)`` after each recorded action (the bridge installs the committed state).
        self.on_commit = on_commit
        self.report_control_effects = report_control_effects
        self.goals = {}
        self.queued = {}          # slot -> goals waiting their turn, in mailbox order
        self.between = []         # exchanges and extractions run between ticks: {goal, outcome, instrumentBefore, ...}
        self.ended = []
        self.revision = 0
        self.cancelled = None
        self.state_id = engine.state_id
        self.rows = TickRows(None if reference_paths.use_reference(ROWS_UNBOUNDED_REFERENCE) else ROWS_WINDOW)
        self.commits = []
        self._run = []
        self._run_kind = None
        self.checkpoint_ticks = max(1, round(min(CHECKPOINT_PERIOD_S, world_clock.ADVANCE_MAX_SECONDS) * self.rate))
        self._noted = {}          # slot -> the goal whose row was last written
        self._targets = {}        # slot -> the targets of that row (rows carry only what changed)
        self._goal_rows = {}      # (tick revision, slot) -> row not yet attached to a commit
        self._open_run()
        self._started = None
        self._sim0 = engine.state['elapsedSeconds']
        self._scoped_scene = None
        self._scene_failure = None
        self._trusted_callbacks = False
        self._ledger_bytes = None
        self._proved_revision = 0

    @contextlib.contextmanager
    def scene_scope(self, *, exclusive=False, trusted_callbacks=False):
        """Reuse the scene proof only for a caller that owns the scene for this episode."""
        from .surgical_engine import SurgicalEngine

        if (not exclusive or self._scoped_scene is not None or self.clock is not time.perf_counter
                or type(self.engine) is not SurgicalEngine
                or type(self.engine.state) is not dict
                or type(self.engine.scene) is not surgical_scene.SurgicalScene or surgical_scene.metadata_scope_open()
                or any(reference_paths.use_reference(path) for path in
                       (SCENE_PROOF_REFERENCE, 'scene-check-scope', 'scene-metadata'))):
            yield
            return
        with surgical_scene.metadata_scope():
            self._scoped_scene = self.engine.scene
            self._trusted_callbacks = trusted_callbacks
            if trusted_callbacks and not reference_paths.use_reference(LEDGER_DIGEST_REFERENCE):
                self._ledger_bytes = {}
            try:
                self._prove_scene()
                try:
                    yield
                finally:
                    self._prove_scene()
            finally:
                self._scoped_scene = None
                self._trusted_callbacks = False
                self._ledger_bytes = None

    def _check_scene_error(self, reason):
        if reason == surgical_scene._SCENE_CHANGED:
            self._scene_failure = EpisodeSceneChanged(reason)
            raise self._scene_failure

    def _require_live_scene(self):
        if self._scene_failure is not None:
            raise self._scene_failure

    def _prove_scene(self):
        if self._scoped_scene is not None and self._scene_failure is None:
            if self.engine.scene is not self._scoped_scene:
                self._check_scene_error(surgical_scene._SCENE_CHANGED)
            try:
                surgical_scene.metadata_recheck(self.engine.scene)
            except ValueError as error:
                self._check_scene_error(str(error))
                raise
            self._proved_revision = self.revision

    @contextlib.contextmanager
    def foreign_scene_code(self):
        """Suspend the proof across a caller hook and validate the scene on return."""
        self._prove_scene()
        try:
            with surgical_scene.metadata_scope_suspended():
                yield
        except ValueError as error:
            self._check_scene_error(str(error))
            raise
        finally:
            if self._ledger_bytes is not None:
                self._ledger_bytes.clear()
            self._prove_scene()

    def _notify(self, callback, *args):
        if callback is None:
            return
        if self._trusted_callbacks:
            try:
                callback(*args)
            except ValueError as error:
                self._check_scene_error(str(error))
                raise
            return
        with self.foreign_scene_code():
            callback(*args)

    def _ledger_digest_scope(self):
        """Reuse bytes of the stock writer's immutable append-only ledger entries."""
        from .surgical_engine import _ledger_digest_scope

        if self._ledger_bytes is not None:
            return _ledger_digest_scope(self._ledger_bytes)
        return contextlib.nullcontext()

    # --- commands (the bridge's setGoal / cancelGoal) -------------------------------------------------------------
    def set_goal(self, goal, input_seq=None):
        """Start or queue ``goal`` for its hand (see *Order of input*). Returns the outcome of an exchange or an
        extraction that ran at once (nothing unsampled was before it), else None (``between`` holds every such run)."""
        self._require_live_scene()
        goal = validate_goal(goal)
        slot = goal['slot']
        new = Goal(goal, self.rate, input_seq)
        if reference_paths.use_reference(GOAL_REPLACE_REFERENCE):
            pending = self.goals.get(slot)
            if pending is not None and pending.goal['kind'] in ('deactivate', 'release'):
                raise ValueError('EPISODE_TRANSITION_PENDING: wait for the hand transition to finish')
            self._replace(slot)
        else:
            queue = self.queued.get(slot)
            tail = queue[-1] if queue else self.goals.get(slot)
            if (tail is not None and not tail.sampled and goal['kind'] in POSE_TARGETS
                    and tail.goal['kind'] in POSE_TARGETS):
                # A stale pose target that no tick sampled: the newer target takes its place.
                if queue:
                    queue.pop()
                    tail.finish('replaced')
                    self.ended.append(tail)
                    if not queue:
                        del self.queued[slot]
                else:
                    self._replace(slot)
            current = self.goals.get(slot)
            if self.queued.get(slot) or (current is not None and not current.yields()):
                self.queued.setdefault(slot, []).append(new)   # waits its turn: an unsampled goal is never dropped
                return None
            self._replace(slot)
        self.goals[slot] = new
        if goal['kind'] in BETWEEN_TICKS:
            return self._run_between_ticks(slot)
        return None

    def _replace(self, slot):
        """End the hand's goal because a newer one takes its place: a one-tick goal whose control ran is done,
        anything else is replaced."""
        previous = self.goals.pop(slot, None)
        if previous is not None:
            previous.finish('done' if previous.goal['kind'] in ONE_TICK and previous.ticks else 'replaced')
            self.ended.append(previous)
            self._note_end(slot, previous)

    def _take_next(self, slot):
        queue = self.queued.get(slot)
        if queue:
            self.goals[slot] = queue.pop(0)
            if not queue:
                del self.queued[slot]

    def _promote(self, slot):
        """The hand's goal for this tick: exchanges and extractions at the head run first (between ticks); a goal
        that yields (``Goal.yields``) gives way to the next waiting goal."""
        while True:
            current = self.goals.get(slot)
            if current is not None and current.goal['kind'] in BETWEEN_TICKS:
                self._run_between_ticks(slot)
                self._take_next(slot)
                continue
            if self.queued.get(slot) and (current is None or current.yields()):
                self._replace(slot)
                self._take_next(slot)
                continue
            return current

    def pending_slots(self):
        """Hands with a goal running or waiting."""
        return sorted(set(self.goals) | set(self.queued))

    def _run_between_ticks(self, slot):
        """Run the hand's exchange or extraction goal as its own recorded action, between ticks; the goal ends."""
        goal = self.goals.pop(slot)
        kind = goal.goal['kind']
        self.commit()
        self._prove_scene()
        before = self.engine.state['slots'][slot]['instrument']
        started = self.clock()
        action = {'slot': slot, 'operation': kind, 'duration': self.tick}
        if kind == 'exchange':
            action['instrument'] = goal.goal['instrument']
        elif goal.goal['parameters']:
            action['parameters'] = dict(goal.goal['parameters'])
        try:
            outcome = self.engine.step(action)
        except ValueError as error:
            # A refusal of the action itself (never the episode's failure): the goal ends refused with the reason.
            self._check_scene_error(str(error))
            outcome = {'status': 'rejected', 'reason': str(error), 'completedFraction': 0., 'events': []}
        self._check_scene_error(outcome.get('reason'))
        self._prove_scene()
        accepted = outcome['status'] != 'rejected'
        self.state_id = outcome['stateId'] if accepted else self.state_id
        self._open_run()
        self.commits.append({'action': kind, 'status': outcome['status'], 'stateId': self.state_id})
        goal.sampled += 1
        goal.ticks += accepted
        goal.finish('done' if accepted else 'refused', outcome.get('reason'))
        self.between.append({'goal': goal, 'outcome': outcome, 'instrumentBefore': before,
                             'instrumentAfter': self.engine.state['slots'][slot]['instrument'],
                             'revision': self.revision, 'endedIndex': len(self.ended),
                             'startedAt': started, 'endedAt': self.clock()})
        if accepted:
            targets = ({'instrument': goal.goal['instrument']} if kind == 'exchange'
                       else {'parameters': dict(goal.goal['parameters'])} if goal.goal['parameters'] else {})
            self.engine.history[-1]['goalRows'] = [[0, slot, kind, goal.input_seq, targets]]
            self._notify(self.on_commit, outcome, self.engine.actions[-1])
        return outcome

    def cancel_goal(self, slot, input_seq=None, reason=None):
        """End the hand's goal and every goal waiting behind it; returns the running goal (else the first waiting
        one), or None."""
        goal = self.goals.pop(slot, None)
        waiting = self.queued.pop(slot, [])
        for ended in ([goal] if goal is not None else []) + waiting:
            ended.finish('cancelled', reason)
            ended.end_seq = input_seq
            self.ended.append(ended)
            self._note_end(slot, ended)
        return goal if goal is not None else (waiting[0] if waiting else None)

    def cancel(self, reason='Cancelled.'):
        self.cancelled = reason

    # --- recording ---------------------------------------------------------------------------------------------------
    def _open_run(self):
        self._run, self._run_kind = [], None
        self._before = (self.state_id, self.engine.state['elapsedSeconds'], set(self.engine.state['removed']))

    # --- goal provenance ---------------------------------------------------------------------------------------------
    def _note_goal(self, slot, goal):
        """The goal ``slot`` runs this tick, when it is not the one the last row wrote: its row, with only the targets
        that changed since the hand's previous row."""
        if self._noted.get(slot) is goal:
            return
        self._noted[slot] = goal
        held = self._targets.setdefault(slot, {})
        changed = {key: copy.deepcopy(goal.goal[key]) for key in _TARGET_KEYS
                   if key in goal.goal and goal.goal[key] != held.get(key)}
        held.update(changed)
        self._goal_rows[self.revision + 1, slot] = [slot, goal.goal['kind'], goal.input_seq, changed]

    def _note_end(self, slot, goal):
        """A goal that ended (done, partial, refused or cancelled) ends the hand's row sequence."""
        if self._noted.get(slot) is not goal:
            return  # This goal was replaced or cancelled before any tick sampled it.
        del self._noted[slot]
        ended_by = goal.end_seq if goal.status == 'cancelled' and goal.end_seq is not None else goal.input_seq
        at = self.revision + 1
        if (at, slot) in self._goal_rows:
            at += 1  # Preserve the start of a goal that ended on its first tick.
        self._goal_rows[at, slot] = [slot, 'end', ended_by, {'status': goal.status}]

    def _attach_goal_rows(self):
        """The rows of the completed ticks, with indices within the recorded run."""
        first = self.revision - len(self._run) + 1
        return [[key[0] - first, *self._goal_rows.pop(key)] for key in sorted(self._goal_rows)
                if key[0] <= self.revision]

    def commit(self):
        """Record the completed ticks since the last commit as one action."""
        self._require_live_scene()
        if not self._run:
            return None
        self._prove_scene()
        if self._run_kind == 'advance':
            action = {'slot': 'left', 'operation': 'advance', 'duration': len(self._run) / self.rate}
        else:
            action = {'slot': self._run[0][0][0]['slot'], 'operation': 'quanta',
                      'controls': [controls for controls, _ in self._run]}
        before_id, before_time, before_removed = self._before
        started = self.clock()
        try:
            with self._ledger_digest_scope():
                result = self.engine.commit_ticks(action, [outcome for _, outcome in self._run], before_id=before_id,
                                                  before_time=before_time, before_removed=before_removed)
        except ValueError as error:
            self._check_scene_error(str(error))
            raise
        self.state_id = result['stateId']
        rows = self._attach_goal_rows()
        if rows:
            self.engine.history[-1]['goalRows'] = rows
        self.commits.append({'action': action['operation'], 'ticks': len(self._run), 'status': result['status'],
                             'stateId': self.state_id, 'ms': (self.clock() - started) * 1e3, 'revision': self.revision})
        self._open_run()
        self._notify(self.on_commit, result, self.engine.actions[-1])
        return result

    # --- pacing (CATCH_UP_POLICY) ------------------------------------------------------------------------------------
    def due(self):
        """The wall-clock time (``clock``) at which the next tick is due, or None before the first tick."""
        if self._started is None:
            return None
        return self._started + (self.engine.state['elapsedSeconds'] - self._sim0)

    def sim_seconds(self):
        """Simulated seconds of this run so far (the ``simSeconds`` of the newest tick's row)."""
        return self.engine.state['elapsedSeconds'] - self._sim0

    def rebase(self, now=None):
        """Re-anchor real-time pacing so the next tick is due ``now``: a deliberate pause is not owed."""
        now = self.clock() if now is None else now
        if self._started is not None:
            self._started = now - (self.engine.state['elapsedSeconds'] - self._sim0)

    # --- the tick ----------------------------------------------------------------------------------------------------
    def step(self):
        """Run one world tick; returns its row."""
        self._require_live_scene()
        if self._started is None:
            self._started = self.clock()
        if self.real_time:
            due = self._started + (self.engine.state['elapsedSeconds'] - self._sim0)
            pause = due - self.clock()
            if pause > 0:
                time.sleep(pause)
        begin = self.clock()
        controls = {}
        sampled, effects = {}, {}
        for slot in self.pending_slots():
            goal = self._promote(slot)
            while goal is not None:
                sampled[slot] = goal.input_seq
                goal.sampled += 1
                self._note_goal(slot, goal)
                control = goal.control(self.engine)
                if self.report_control_effects and goal.input_seq is not None and control is None:
                    if goal.status == 'refused':
                        effects[slot] = {'status': 'refused', 'noEffectReason': goal.reason}
                    elif goal.no_effect_reason is not None:
                        effects[slot] = {'status': 'accepted', 'noEffectReason': goal.no_effect_reason}
                if goal.status != 'active' and goal.status != 'withdrawn':
                    self._end(slot)
                    head = self.goals.get(slot)
                    if (control is None and goal.goal['kind'] in ONE_TICK and goal.ticks and head is not None
                            and head.goal['kind'] not in BETWEEN_TICKS):
                        # A one-tick goal whose control ran on an earlier tick ends here without a control: the next
                        # waiting goal of the hand takes this tick (a burst of discrete inputs runs one per tick).
                        goal = head
                        continue
                elif control is not None:
                    controls[slot] = control
                break
        outcome, kind = None, None
        refusals = 0
        progress = _progress(self.engine, controls)
        while outcome is None:
            if controls:
                kind = 'quanta'
                action = world_clock.quantum_of({}, [controls[s] for s in sorted(controls)])
            else:
                kind = 'advance'
                action = {'slot': 'left', 'operation': 'advance', 'duration': self.tick}
            # Checkpoints before the tick: a change between quanta and idle, and the tick of a discrete control (its own
            # action: the state before it is a state id too).
            discrete = kind == 'quanta' and any(c['operation'] in CHECKPOINT_OPERATIONS for c in controls.values())
            if self._run and (kind != self._run_kind or discrete):
                self.commit()
            control_evidence = {} if self.report_control_effects and any(
                sampled[s] is not None for s in controls) else None
            try:
                with self._ledger_digest_scope():
                    result = (self.engine.tick_uncommitted(action) if control_evidence is None
                              else self.engine.tick_uncommitted(action, control_evidence=control_evidence))
            except ValueError as error:
                self._check_scene_error(str(error))
                result = {'status': 'rejected', 'reason': str(error)}
            if result['status'] == 'rejected':
                refusals += 1
                self._check_scene_error(result.get('reason'))
                slot = _refused_slot(result.get('reason'), controls)
                if kind == 'advance' or slot is None:
                    raise ValueError('EPISODE_TICK_REFUSED: ' + str(result.get('reason')))
                if self.report_control_effects and sampled[slot] is not None:
                    effects[slot] = {'status': 'refused', 'noEffectReason': result.get('reason')}
                self.goals[slot].finish('refused', result.get('reason'))
                self._end(slot)
                controls.pop(slot)
                continue
            outcome = result
            if control_evidence:
                effects.update((slot, value) for slot, value in control_evidence.items() if sampled[slot] is not None)
            if kind == 'quanta':
                # The controls as the engine recorded-prepared them (for example the breach revision of scissors).
                controls = {control['slot']: control for control in result.get('action', action)['controls']}
        control_outcomes = {}
        if kind == 'quanta':
            summary = next(event for event in outcome['events'] if event['kind'] == 'quantum')
            for row in summary['controls']:
                control_outcomes[row['slot']] = {
                    'status': row['status'], 'reasonCode': (row['reason'] or '').partition(':')[0] or None}
                goal = self.goals.get(row['slot'])
                if goal is not None:
                    goal.ticks += 1
                    if row['status'] == 'partial' and not _continues(goal, row['reason'], progress, self.engine,
                                                                     row['slot']):
                        goal.finish('partial', row['reason'])
            self._run.append(([controls[s] for s in sorted(controls)], outcome))
        else:
            self._run.append((None, outcome))
        self._run_kind = kind
        self.revision += 1
        for slot in list(self.goals):
            if self.goals[slot].status not in ('active', 'withdrawn'):
                self._end(slot)
        # Checkpoints after the tick: a discrete control's tick, and every CHECKPOINT_PERIOD_S of simulated time.
        if discrete or len(self._run) >= self.checkpoint_ticks:
            self.commit()
        if self._scoped_scene is not None and self.revision - self._proved_revision >= SCENE_PROOF_INTERVAL_TICKS:
            self._prove_scene()
        end = self.clock()
        sim = self.engine.state['elapsedSeconds'] - self._sim0
        wall = end - self._started
        row = {'revision': self.revision, 'kind': kind, 'controls': control_outcomes, 'ms': (end - begin) * 1e3,
               'operations': {slot: action['operation'] for slot, action in controls.items()}, 'refusals': refusals,
               'simSeconds': sim, 'wallSeconds': wall, 'behindTicks': max(0, math.floor((wall - sim) * self.rate)),
               'overrun': (end - begin) > self.tick_budget_s, 'startedAt': begin, 'endedAt': end,
               'sampled': sampled, 'effects': effects}
        self.rows.append(row)
        self._notify(self.publish, self.revision, self.engine, row)
        return row

    def _end(self, slot):
        goal = self.goals.pop(slot, None)
        if goal is not None:
            self.ended.append(goal)
            self._note_end(slot, goal)
        # Keep the hand busy (``goals``) while input waits; the next tick starts it (``_promote``).
        self._take_next(slot)

    def run(self, *, ticks=None, until=None):
        """Tick until ``ticks`` ticks ran, ``until()`` holds, a cancel or the watchdog; returns why it stopped."""
        start = self.clock()
        count = 0
        while True:
            if self.cancelled is not None:
                return 'cancelled'
            if self.clock() - start > self.watchdog_s:
                self.cancelled = 'Watchdog.'
                return 'watchdog'
            if ticks is not None and count >= ticks:
                return 'ticks'
            if until is not None:
                with self.foreign_scene_code():
                    if until():
                        return 'until'
            self.step()
            count += 1

    def close(self, input_seq=None):
        """End of the episode (save, leave or reopen): record what ran. ``input_seq``: the ``stopEpisode`` that ended it."""
        for slot in self.pending_slots():
            self.cancel_goal(slot, input_seq)
        self.commit()
        self._goal_rows.clear()  # The episode ended without a tick to sample the final cancellations.
        return self.state_id

    def report(self):
        """Ticks per wall second, simulated over wall time, tick cost percentiles, ticks behind, overruns, actions."""
        if not self.rows:
            return {}
        ms = np.frombuffer(self.rows.ms, dtype=float)
        last = self.rows[-1]
        return {'ticks': len(self.rows), 'ticksPerWallSecond': len(self.rows) / max(last['wallSeconds'], 1e-9),
                'simulatedOverWall': last['simSeconds'] / max(last['wallSeconds'], 1e-9),
                'tickMs': {'p50': float(np.percentile(ms, 50)), 'p95': float(np.percentile(ms, 95)),
                           'max': float(ms.max())},
                'behindTicks': last['behindTicks'], 'overruns': self.rows.overruns,
                'commits': len(self.commits), 'commitMs': [c.get('ms') for c in self.commits],
                'checkpointPeriodSeconds': CHECKPOINT_PERIOD_S}


class TickRows:
    """The rows of an episode's ticks: the newest ``window`` rows and exact aggregates over every row appended.

    Indices are absolute (row ``i`` is the episode's ``i``-th tick): ``len`` counts every row, ``rows[-1]`` is the
    newest, and ``rows[first:]`` with ``first = len(rows)`` taken earlier gives the rows since then, while they are in
    the window (an index older than the window raises ``IndexError``, never a silently shorter answer). Iteration
    yields the retained window. ``ms`` holds every tick's cost (8 bytes per tick) so percentiles stay exact;
    ``overruns`` and ``behind_max`` are running totals. With ``window=None`` every row is kept.
    """

    def __init__(self, window=ROWS_WINDOW):
        self.window = window
        self._rows = deque(maxlen=window)
        self.ms = array.array('d')
        self.overruns = 0
        self.behind_max = 0

    def append(self, row):
        self._rows.append(row)
        self.ms.append(row['ms'])
        self.overruns += bool(row['overrun'])
        self.behind_max = max(self.behind_max, row['behindTicks'])

    @property
    def dropped(self):
        """Rows appended before the window (no longer retained)."""
        return len(self.ms) - len(self._rows)

    def __len__(self):
        return len(self.ms)

    def __bool__(self):
        return bool(self.ms)

    def __iter__(self):
        return iter(self._rows)

    def __getitem__(self, index):
        total, dropped = len(self.ms), self.dropped
        if isinstance(index, slice):
            start, stop, step = index.indices(total)
            if step != 1:
                raise ValueError('TickRows slices are contiguous')
            if start < dropped and stop > start:
                raise IndexError(f'rows before {dropped} are no longer retained (window {self.window})')
            return [self._rows[i - dropped] for i in range(start, max(start, stop))]
        if index < 0:
            index += total
        if not 0 <= index < total:
            raise IndexError('row index out of range')
        if index < dropped:
            raise IndexError(f'row {index} is no longer retained (window {self.window})')
        return self._rows[index - dropped]


def _progress(engine, controls):
    """What a dwell's progress is measured against: the removal counters and the controlled hands' poses."""
    from . import surgical_removal_field as removal_field
    field = removal_field.state(engine)
    return ((len(engine.state['removed']), field['removedSubSamples'] if field else 0),
            {slot: (tuple(engine.state['slots'][slot]['position']), tuple(engine.state['slots'][slot]['quaternion']))
             for slot in controls})


def _continues(goal, reason, progress=None, engine=None, slot=None):
    """Whether a partial control leaves its goal running: the aspiration dwell of a held cut, while the tick moved the
    hand or removed material (``progress``, taken before the tick; omitted: assumed)."""
    kind = goal.goal['kind']
    held = kind == 'apply' or kind in POSE_TARGETS and goal.goal.get('apply')
    if not (held and (reason or '').partition(':')[0] in CONTINUING_DWELL
            and not reference_paths.use_reference(DWELL_ENDS_GOAL_REFERENCE)):
        return False
    if progress is None:
        return True
    after = _progress(engine, [slot])
    if after[0] != progress[0]:
        return True
    start = progress[1].get(slot)
    return start is None or math.dist(after[1][slot][0], start[0]) > DWELL_PROGRESS_MM or after[1][slot][1] != start[1]


def _refused_slot(reason, controls):
    """The slot a refused quantum names (``QUANTUM_CONTROL_REJECTED:slot`` / ``_REFUSED:slot``), else the only one."""
    text = str(reason or '')
    for prefix in ('QUANTUM_CONTROL_REJECTED:', 'QUANTUM_CONTROL_REFUSED:'):
        if text.startswith(prefix):
            slot = text[len(prefix):].split(':', 1)[0].strip()
            if slot in controls:
                return slot
    return next(iter(controls)) if len(controls) == 1 else None
