"""Unit U0 of the resident native physics world (``resectionlab._physics_cpp``): steering and goal parity with the
Python episode loop, snapshot/restore, replay of the command log, pacing, pause, and the absence of Python in the
tick. Skipped when the extension is not built (``python -m resectionlab.build_physics_native``)."""
from __future__ import annotations

import copy
import math
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from resectionlab import surgical_episode_loop as episode  # noqa: E402
from resectionlab import surgical_live_loop as live  # noqa: E402

native = physics_world.module()
RATE = 40.
IDENTITY = [0., 0., 0., 1.]


def _scene():
    labels = np.zeros((6, 5, 4), np.uint16)
    labels[2:4, 1:3, 1:3] = 1
    affine = np.diag([0.5, 0.5, 0.5, 1.])
    affine[:3, 3] = [-10., 4., 2.]
    regions = [{'id': 1, 'material': 'tumor', 'name': 'lesion', 'stiffnessKPa': 2.5}]
    instruments = [{'id': 'cusa', 'name': 'CUSA', 'radiusMm': 1.5, 'effect': 'remove', 'shaftRadiusMm': .5},
                   {'id': 'dissector', 'name': 'Dissector', 'radiusMm': 1., 'effect': 'dissect', 'shaftRadiusMm': .5}]
    return native.Scene(labels, affine, regions, instruments)


def _hands():
    return {'left': {'instrument': 'cusa', 'position': [-6., 0., -5.], 'quaternion': list(IDENTITY)},
            'right': {'instrument': 'dissector', 'position': [6., 0., -5.], 'quaternion': list(IDENTITY)}}


def _random_quaternion(rng):
    q = rng.normal(size=4)
    return list(q / np.linalg.norm(q))


def _same_quaternion(a, b, tol):
    a, b = np.asarray(a), np.asarray(b)
    return min(np.abs(a - b).max(), np.abs(a + b).max()) <= tol


# --- steering parity -----------------------------------------------------------------------------------------------
def test_one_tick_steering_matches_live_loop():
    rng = np.random.default_rng(20261214)
    blocked = moved = pivoted = 0
    for case in range(400):
        p0 = list(rng.uniform(-60, 60, 3))
        q0 = _random_quaternion(rng)
        reach = rng.choice([0.01, 0.5, 5., 40.])
        target = {'position': list(np.add(p0, rng.normal(size=3) * reach)),
                  'quaternion': _random_quaternion(rng) if case % 5 else list(q0)}
        intent = {'target': target, 'speedMmPerSecond': float(rng.uniform(0, 15)),
                  'angularDegPerSecond': float(rng.uniform(0, 60)), 'pivot': None}
        axis = live._rotate(live._unit(q0), [0., 0., 1.])
        mode = case % 4
        if mode == 1:      # behind the tip on the shaft: aligned
            intent['pivot'] = list(np.asarray(p0) - axis * rng.uniform(0.5, 60))
        elif mode == 2:    # behind the tip, off the shaft: turns in place first
            intent['pivot'] = list(np.asarray(p0) - axis * rng.uniform(3, 60) + rng.normal(size=3) * 2)
        elif mode == 3:    # anywhere (often in front of the tip: refused)
            intent['pivot'] = list(rng.uniform(-60, 60, 3))
        state = {'position': p0, 'quaternion': q0}
        quantum = float(rng.choice([1 / RATE, 0.1]))
        want_pose, want_moved, want_blocked = live.steer_pose(state, intent, quantum)
        got_pose, got_moved, got_blocked = native.steer_pose(state, intent, quantum)
        assert got_blocked == want_blocked, case
        if want_blocked is not None:
            blocked += 1
            continue
        pivoted += intent['pivot'] is not None
        moved += want_moved
        assert got_moved == want_moved, case
        assert np.abs(np.subtract(got_pose['position'], want_pose['position'])).max() <= 1e-12, case
        assert _same_quaternion(got_pose['quaternion'], want_pose['quaternion'], 1e-12), case
    assert blocked >= 20 and moved >= 200 and pivoted >= 100   # every branch exercised
    assert live.steer_pose({'position': [0., 0., 0.], 'quaternion': IDENTITY},
                           {'target': {'position': [0., 0., 1.], 'quaternion': IDENTITY}, 'speedMmPerSecond': 5.,
                            'angularDegPerSecond': 30., 'pivot': [0., 0., 5.]}, 0.025)[2] == native.steer_pose(
        {'position': [0., 0., 0.], 'quaternion': IDENTITY},
        {'target': {'position': [0., 0., 1.], 'quaternion': IDENTITY}, 'speedMmPerSecond': 5.,
         'angularDegPerSecond': 30., 'pivot': [0., 0., 5.]}, 0.025)[2] == 'The tip must stay beyond the pivot point.'


def test_goal_validation_matches_python():
    goals = [{'kind': 'move', 'slot': 'left', 'pose': {'position': [1, 2, 3], 'quaternion': IDENTITY}},
             {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [1., 0., 0.], 'apply': True},
             {'kind': 'withdraw', 'slot': 'left', 'distanceMm': 5},
             {'kind': 'apply', 'slot': 'left', 'seconds': 0.3, 'parameters': {'power': 0.4}},
             {'kind': 'hold', 'slot': 'left', 'pose': {'position': [0, 0, 1], 'quaternion': IDENTITY},
              'pivot': [0, 0, -9]},
             {'kind': 'exchange', 'slot': 'right', 'instrument': 'cusa'}, {'kind': 'activate', 'slot': 'left'}]
    for goal in goals:
        want = episode.validate_goal(copy.deepcopy(goal))
        got = native.validate_goal(goal)
        assert got == {**want, 'parameters': {k: float(v) for k, v in want['parameters'].items()}}
    for bad in ({'kind': 'move', 'slot': 'left'}, {'kind': 'jump', 'slot': 'left'}, {'kind': 'move', 'slot': 'x'},
                {'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [20., 0., 0.]},
                {'kind': 'apply', 'slot': 'left', 'pose': {'position': [0, 0, 0], 'quaternion': IDENTITY}},
                {'kind': 'move', 'slot': 'left', 'pose': {'position': [0, 0, 0], 'quaternion': IDENTITY}, 'apply': 1},
                {'kind': 'activate', 'slot': 'left', 'extra': 1}):
        with pytest.raises(ValueError, match='EPISODE_GOAL_INVALID'):
            episode.validate_goal(copy.deepcopy(bad))
        with pytest.raises(ValueError, match='EPISODE_GOAL_INVALID'):
            native.validate_goal(bad)


# --- goal semantics parity -----------------------------------------------------------------------------------------
class _FreeEngine:
    """The minimal ``engine.state`` the Python goals read, moved as free flight (the U0 law of the native world)."""

    def __init__(self, hands):
        self.state = {'holds': {}, 'slots': {s: {**copy.deepcopy(h), 'inserted': False, 'active': False, 'grip': [],
                                                 'parameters': {}} for s, h in hands.items()}}

    def apply(self, control):
        slot = self.state['slots'][control['slot']]
        op = control['operation']
        if op in ('hold', 'grasp', 'release', 'extract'):
            return False
        if 'path' in control:
            pose = control['path'][0]
            slot['position'] = [float(v) for v in pose['position']]
            slot['quaternion'] = [float(v) for v in (live._unit(pose['quaternion']) if op == 'place'
                                                     else pose['quaternion'])]
        if op == 'place':
            slot['inserted'] = True
        elif op in ('activate', 'deactivate'):
            slot['active'] = op == 'activate'
        elif op == 'withdraw':
            slot['inserted'] = slot['active'] = False
        return True


def _python_loop(engine):
    loop = episode.EpisodeLoop.__new__(episode.EpisodeLoop)
    loop.engine, loop.rate = engine, RATE
    loop.goals, loop.queued, loop.ended = {}, {}, []
    loop.revision, loop._noted, loop._targets, loop._goal_rows, loop._scene_failure = 0, {}, {}, {}, None
    return loop


def _python_tick(loop, engine):
    """The goal part of ``EpisodeLoop.step`` with the quantum replaced by free flight."""
    controls = {}
    for slot in loop.pending_slots():
        goal = loop._promote(slot)
        while goal is not None:
            goal.sampled += 1
            loop._note_goal(slot, goal)
            control = goal.control(engine)
            if goal.status not in ('active', 'withdrawn'):
                loop._end(slot)
                head = loop.goals.get(slot)
                if (control is None and goal.goal['kind'] in episode.ONE_TICK and goal.ticks and head is not None
                        and head.goal['kind'] not in episode.BETWEEN_TICKS):
                    goal = head
                    continue
            elif control is not None:
                controls[slot] = control
            break
    for slot in sorted(controls):
        if engine.apply(controls[slot]):
            loop.goals[slot].ticks += 1
        else:
            loop.goals[slot].finish('refused', 'NOT_YET_NATIVE')
            loop._end(slot)
    loop.revision += 1
    for slot in list(loop.goals):
        if loop.goals[slot].status not in ('active', 'withdrawn'):
            loop._end(slot)


def _pose(position, quaternion=IDENTITY):
    return {'position': [float(v) for v in position], 'quaternion': [float(v) for v in quaternion]}


TILT = [0.0, math.sin(0.2), 0.0, math.cos(0.2)]
LEFT_AT = [-4., 1., -3.]
SCRIPT = {
    0: [('set', {'kind': 'place', 'slot': 'left', 'pose': _pose(LEFT_AT, [0., 0.3, 0., 0.95])}),
        ('set', {'kind': 'place', 'slot': 'right', 'pose': _pose([5., -1., -4.], TILT)})],
    1: [('set', {'kind': 'activate', 'slot': 'left', 'parameters': {'power': 0.5}}),
        ('set', {'kind': 'move', 'slot': 'left', 'pose': _pose([-2., 2., -1.]), 'speedMmPerSecond': 8.}),
        ('set', {'kind': 'move', 'slot': 'right', 'pose': _pose([9., -1., -4.], TILT), 'speedMmPerSecond': 10.}),
        ('set', {'kind': 'move', 'slot': 'right', 'pose': _pose([8., 2., -4.], IDENTITY)})],   # coalesces
    4: [('set', {'kind': 'move', 'slot': 'right', 'pose': _pose([7., 3., -2.], TILT), 'angularDegPerSecond': 50.})],
    9: [('set', {'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [3., -1., 0.5], 'speedMmPerSecond': 5.})],
    20: [('set', {'kind': 'apply', 'slot': 'left', 'seconds': 0.2}),
         ('set', {'kind': 'move', 'slot': 'left', 'pose': _pose([-1., 1., 0.], TILT)})],      # waits for the apply
    30: [('set', {'kind': 'withdraw', 'slot': 'right', 'distanceMm': 2.}),
         ('set', {'kind': 'place', 'slot': 'right', 'pose': _pose([4., 0., -6.], TILT)})],    # waits for the withdraw
    45: [('set', {'kind': 'deactivate', 'slot': 'left'}), ('set', {'kind': 'hold', 'slot': 'left'}),
         ('set', {'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [0., 0., 0.]})],
    55: [('cancel', 'left'), ('set', {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 2., 0.],
                                      'apply': True})],
    60: [('pivot-move', 'left')],
    80: [('set', {'kind': 'move', 'slot': 'left', 'pose': _pose([0., 0., 40.]), 'pivot': [0., 0., 30.]})],
    85: [('cancel', 'right')],
}


def _expand(entry, hands):
    kind, value = entry
    if kind != 'pivot-move':
        return kind, value
    state = hands[value]
    axis = live._rotate(live._unit(state['quaternion']), [0., 0., 1.])
    pivot = np.asarray(state['position']) - axis * 30.
    return 'set', {'kind': 'move', 'slot': value, 'pivot': [float(v) for v in pivot],
                   'pose': _pose(np.asarray(state['position']) + [1.5, -1., 0.], IDENTITY)}


def test_goal_semantics_match_episode_loop_in_free_flight():
    engine = _FreeEngine(_hands())
    loop = _python_loop(engine)
    world = native.World(_scene(), _hands(), RATE)
    seq = 0
    seen = 0
    kinds = set()
    for tick in range(110):
        for entry in SCRIPT.get(tick, ()):
            kind, value = _expand(entry, engine.state['slots'])
            seq += 1
            if kind == 'set':
                loop.set_goal(copy.deepcopy(value), seq)
                world.set_goal(value, seq)
            else:
                loop.cancel_goal(value, seq)
                world.cancel_goal(value, seq)
        _python_tick(loop, engine)
        result = world.tick()
        want_events = [(g.goal['slot'], g.goal['kind'], g.input_seq, g.status) for g in loop.ended[seen:]]
        seen = len(loop.ended)
        got_events = [(e['slot'], e['kind'], e['inputSeq'], e['status']) for e in result['goalEvents']]
        assert got_events == want_events, tick
        kinds.update(e[1] + ':' + e[3] for e in got_events)
        for hand in world.hands():
            slot = hand['slot']
            state = engine.state['slots'][slot]
            assert np.abs(np.subtract(hand['position'], state['position'])).max() <= 1e-12, (tick, slot)
            assert _same_quaternion(hand['quaternion'], state['quaternion'], 1e-12), (tick, slot)
            assert (hand['inserted'], hand['active']) == (state['inserted'], state['active']), (tick, slot)
            goal = loop.goals.get(slot)
            want = None if goal is None else {'kind': goal.goal['kind'], 'status': goal.status,
                                               'inputSeq': goal.input_seq}
            assert hand['goal'] == want, (tick, slot)
            assert [s for _, s in hand['queue']] == [g.input_seq for g in loop.queued.get(slot, [])], (tick, slot)
    assert {'move:replaced', 'move:done', 'apply:done', 'withdraw:done', 'activate:done', 'steer:replaced',
            'hold:refused', 'steer:cancelled', 'place:done', 'deactivate:done', 'move:refused'} <= kinds, kinds


def test_exchange_runs_between_ticks():
    world = native.World(_scene(), _hands(), RATE)
    world.set_goal({'kind': 'activate', 'slot': 'right'}, 1)
    world.tick()
    world.set_goal({'kind': 'exchange', 'slot': 'right', 'instrument': 'cusa'}, 2)
    world.set_goal({'kind': 'exchange', 'slot': 'left', 'instrument': 'no_such_tool'}, 3)
    result = world.tick()
    rows = {(o['slot'], o['operation']): o for o in result['outcomes']}
    assert rows['right', 'exchange']['status'] == 'accepted'
    assert rows['left', 'exchange']['reasonCode'] == 'UNKNOWN_INSTRUMENT'
    right = world.hands()[1]
    assert right['instrument'] == 'cusa' and not right['active']


# --- snapshot, restore, replay -------------------------------------------------------------------------------------
def _drive(world, ticks, start=0):
    for tick in range(start, ticks):
        if tick % 37 == 0:
            world.set_goal({'kind': 'move', 'slot': 'left', 'pose': _pose([math.sin(tick) * 20, tick * 0.1, 3.],
                                                                          TILT)}, 2 * tick + 1)
        if tick % 53 == 5:
            world.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 1., -2.]}, 2 * tick + 2)
        world.tick()


def test_snapshot_restore_continue_equals_uninterrupted_run():
    whole = native.World(_scene(), _hands(), RATE)
    baseline = whole.snapshot()
    _drive(whole, 200)
    assert whole.ticks == 200
    split = native.World(_scene(), _hands(), RATE)
    _drive(split, 90)
    middle = split.snapshot()
    resumed = native.World(_scene(), _hands(), RATE)
    resumed.restore(middle)
    assert resumed.digest() == split.digest()
    _drive(resumed, 200, start=90)
    assert resumed.digest() == whole.digest()
    assert resumed.snapshot() == whole.snapshot()
    whole.restore(baseline)
    assert whole.digest() == native.World(_scene(), _hands(), RATE).digest() and whole.ticks == 0
    with pytest.raises(ValueError, match='PHYSICS_ARCHIVE_INVALID'):
        whole.restore(middle[:-3])
    assert whole.ticks == 0   # a refused archive changes nothing
    other = native.World(_scene(), _hands(), 50.)
    with pytest.raises(ValueError, match='tick rate'):
        other.restore(middle)


def _replay(log, final_revision):
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    for revision, seq, command in log:
        if command['command'] == 'stop':
            continue
        owed = revision - runner.revision
        assert runner.step(owed) == owed
        assert runner.post(command) == seq
    runner.step(final_revision - runner.revision)
    assert runner.revision == final_revision
    return runner


@pytest.mark.parametrize('immediate', [False, True])
def test_a_held_goal_runs_for_its_own_ticks_when_the_world_is_behind(monkeypatch, immediate):
    # A 2.5 s press with 759 ticks owed. The runner pays off 852 ticks before the
    # release reaches it. Drive the same mailbox with explicit times instead of sleeps.
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'native-input-immediate' if immediate else '')
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    assert runner.input_admission_revision == (1 if immediate else 2)
    press = (759 - .25) / RATE
    goal = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 5., 0.])
    runner.post(dict(command='setGoal', goal=goal), input_wall=press)
    assert runner.step(759) == 759
    if not immediate:
        assert runner.command_log() == []
        assert runner.frame()['hands'][1]['position'] == _hands()['right']['position']
    assert runner.step(852 - 759) == 852 - 759
    runner.post(dict(command='cancelGoal', slot='right'), input_wall=press + 100 / RATE)
    assert runner.step(12) == 12
    assert runner.revision == runner.stats()['ticks'] == 864
    log = runner.command_log()
    assert [r for r, _, _ in log] == ([0, 852] if immediate else [759, 859])
    assert runner.frame()['hands'][1]['position'] == pytest.approx([6., 106.5 if immediate else 12.5, -5.])
    # Replay even the old, overlong motion with the new default runner.
    monkeypatch.delenv('RESECTIONLAB_REFERENCE_PATHS')
    assert _replay(log, runner.revision).snapshot() == runner.snapshot()


@pytest.mark.parametrize('pending', [False, True])
@pytest.mark.parametrize('slot', ['left', 'right'])
def test_overdue_release_stops_before_catchup_without_dropping_the_other_hand(monkeypatch, pending, slot):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '4')
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    other = 'left' if slot == 'right' else 'right'
    def steer(hand, speed):
        return dict(command='setGoal', goal=dict(kind='steer', slot=hand, velocityMmPerSecond=[0., speed, 0.]))
    runner.post(steer(other, 2.))
    runner.post(steer(slot, 5.))
    runner.step(8)
    if pending:
        # The modifier came up first. Its faster velocity must never get a tick.
        runner.post(steer(slot, 10.), input_wall=31.5 / RATE)
    runner.post(dict(command='cancelGoal', slot=slot), input_wall=32.5 / RATE)
    runner.step(26)
    hands = {h['slot']: h for h in runner.frame()['hands']}
    assert hands[slot]['position'][1] == pytest.approx(8 * 5. / RATE)
    assert hands[other]['position'][1] == pytest.approx(34 * 2. / RATE)
    assert runner.command_log()[-1][0] == 8
    assert runner.input_admission_revision == 4
    monkeypatch.delenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION')
    assert _replay(runner.command_log(), runner.revision).snapshot() == runner.snapshot()


@pytest.mark.parametrize('ticks,reference,expected', [(1, '', 1), (3, '', 3), (4, '', 0), (20, 'native-timed-release', 20)])
def test_overdue_powered_steering_releases_on_the_warning_boundary(monkeypatch, ticks, reference, expected):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '4')
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    runner.post(dict(command='setGoal', goal=dict(kind='steer', slot='left', apply=True,
                                                 velocityMmPerSecond=[0., 4., 0.])), input_wall=.0)
    runner.post(dict(command='cancelGoal', slot='left'), input_wall=ticks / RATE)
    runner.step(ticks + 1)
    assert [t for t, *_ in runner.command_log()] == [0, expected]
    assert runner.frame()['hands'][0]['position'][1] == pytest.approx(expected * 4 / RATE)
    assert _replay(runner.command_log(), runner.revision).snapshot() == runner.snapshot()


@pytest.mark.parametrize('revision,debt,wait', [(4, 2400, 2400), (5, 3, 3), (5, 4, 0), (5, 2400, 0)])
def test_overdue_withdrawal_starts_at_the_next_boundary_without_skipping_the_shaft_path(monkeypatch, revision, debt, wait):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', str(revision))
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    runner.post(dict(command='setGoal', goal=dict(kind='place', slot='right',
                                                 pose=dict(position=[6., 0., -5.], quaternion=list(IDENTITY)))))
    runner.step(1)
    assert runner.frame()['hands'][1]['inserted']
    runner.post(dict(command='setGoal', goal=dict(kind='withdraw', slot='right', distanceMm=3.,
                                                 speedMmPerSecond=5.)), input_wall=(debt+1) / RATE)
    runner.step(wait + 1)
    assert runner.input_admission_revision == revision
    assert runner.command_log()[-1][0] == wait+1
    hand = runner.frame()['hands'][1]
    assert hand['inserted']
    assert np.linalg.norm(np.subtract(hand['position'], _hands()['right']['position'])) == pytest.approx(5. / RATE)
    assert _replay(runner.command_log(), runner.revision).snapshot() == runner.snapshot()


@pytest.mark.parametrize('debt,expected', [(0.75, 1), (1., 0), (2.75, 0), (4., 0)])
def test_overdue_key_up_does_not_add_a_full_tick_of_live_motion(monkeypatch, debt, expected):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '5')
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    runner.post(dict(command='setGoal', goal=dict(kind='steer', slot='left', apply=True,
                                                 velocityMmPerSecond=[0., 4., 0.])))
    runner.step(2)
    runner.post(dict(command='cancelGoal', slot='left'), input_wall=(2 + debt) / RATE)
    runner.step(5)
    assert runner.command_log()[-1][0] == 2 + expected
    assert runner.frame()['hands'][0]['position'][1] == pytest.approx((2 + expected) * 4 / RATE)
    assert _replay(runner.command_log(), runner.revision).snapshot() == runner.snapshot()


@pytest.mark.parametrize('debt', [1., 3., 8.07 * RATE])
def test_overdue_key_up_does_not_cancel_the_explicit_one_tick_release(monkeypatch, debt):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '5')
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    runner.post(dict(command='setGoal', goal=dict(kind='release', slot='right')), input_wall=8.)
    runner.post(dict(command='cancelGoal', slot='right'), input_wall=debt / RATE)
    runner.step(2)
    assert [at for at, *_ in runner.command_log()] == [0, 1]
    assert _replay(runner.command_log(), runner.revision).snapshot() == runner.snapshot()


@pytest.mark.parametrize('revision', ['4', '5'])
def test_overdue_stop_never_advances_the_opposite_hand(monkeypatch, revision):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', revision)
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    runner.post(dict(command='setGoal', goal=dict(kind='steer', slot='left',
                                                  velocityMmPerSecond=[0., 4., 0.])), input_wall=5 / RATE)
    runner.post(dict(command='cancelGoal', slot='right'), input_wall=11 / RATE)
    runner.step(6)
    assert [t for t, *_ in runner.command_log()] == [5, 5]
    assert runner.frame()['hands'][0]['position'][1] == pytest.approx(4 / RATE)
    assert _replay(runner.command_log(), runner.revision).snapshot() == runner.snapshot()


def test_both_edges_already_in_the_mailbox_use_separate_tick_boundaries():
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    for bad in (-.1, float('inf'), float('nan')):
        with pytest.raises(ValueError, match='input time'):
            runner.post(dict(command='cancelGoal', slot='left'), input_wall=bad)
    for slot, start in [('right', 4), ('left', 5)]:
        goal = dict(kind='steer', slot=slot, velocityMmPerSecond=[0., 2., 0.])
        runner.post(dict(command='setGoal', goal=goal), input_wall=start / RATE)
    runner.post(dict(command='cancelGoal', slot='left'), input_wall=7 / RATE)
    runner.post(dict(command='cancelGoal', slot='right'), input_wall=9 / RATE)
    assert runner.step(11) == 11
    assert [r for r, _, _ in runner.command_log()] == [4, 5, 7, 9]
    assert [h['position'][1] for h in runner.frame()['hands']] == pytest.approx([.1, .25])


def test_resume_retains_pre_pause_debt_and_duplicate_resume_does_not_move_the_schedule():
    runner = native.Runner(_scene(), _hands(), RATE, real_time=False)
    assert runner.step(20) == 20
    runner.post({'command': 'pause'})
    assert runner.step() == 0
    runner.post({'command': 'resume'})
    assert runner.step() == 1
    runner.post({'command': 'resume'})
    runner.post({'command': 'setGoal', 'goal': dict(kind='steer', slot='left', velocityMmPerSecond=[0., 1., 0.])},
                input_wall=24.5 / RATE + runner.stats()['pausedWallSeconds'])
    assert runner.step(5) == 5
    assert [r for r, _, _ in runner.command_log()] == [20, 20, 21, 25]
    assert runner.frame()['hands'][0]['position'][1] == pytest.approx(1 / RATE)


def test_paced_run_and_replayed_command_log_give_the_same_state():
    runner = native.Runner(_scene(), _hands(), RATE, real_time=True)
    commands = [{'command': 'setGoal', 'goal': {'kind': 'place', 'slot': 'left', 'pose': _pose([0., 0., 0.], TILT)}},
                {'command': 'setGoal', 'goal': {'kind': 'move', 'slot': 'left', 'pose': _pose([10., 5., 2.])}},
                {'command': 'setGoal', 'goal': {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [1., 2., 3.]}},
                {'command': 'pause'}, {'command': 'resume'}, {'command': 'reset'},
                {'command': 'setGoal', 'goal': {'kind': 'move', 'slot': 'right', 'pose': _pose([3., 3., 3.], TILT)}},
                {'command': 'cancelGoal', 'slot': 'right', 'reason': 'test'},
                {'command': 'setGoal', 'goal': {'kind': 'apply', 'slot': 'left', 'seconds': 0.1}}]
    for index, command in enumerate(commands):
        runner.post(command)
        time.sleep(0.03 + 0.01 * (index % 3))
    runner.wait_frame(runner.revision + 3, 1.)
    runner.stop()
    log = runner.command_log()
    assert [c['command'] for _, _, c in log] == [c['command'] for c in commands] + ['stop']
    assert runner.stats()['resets'] == 1
    replayed = _replay(log, runner.revision)
    assert replayed.digest() == runner.digest()
    # The unpaced runner replays its own log too.
    again = _replay(replayed.command_log(), replayed.revision)
    assert again.snapshot() == replayed.snapshot()


# --- pacing, pause, and no Python in the tick ----------------------------------------------------------------------
def test_boundary_reads_measure_only_the_time_owed_by_the_next_tick():
    def read(runner):
        runner.stroke_query('right', 'dissector', [6., 0., -5.], IDENTITY, [0., 0., 1.], None, None,
                            np.empty((0, 3)), np.empty((0, 4)), np.empty(0))

    with native.Runner(_scene(), _hands(), RATE, real_time=True, measure_latency=True) as runner:
        runner.post({'command': 'pause'})
        deadline = time.monotonic() + 2.
        while not runner.paused:
            assert time.monotonic() < deadline
            time.sleep(.001)
        before = runner.snapshot()
        read(runner)
        assert runner.snapshot() == before
        paused = runner.stats()
        assert paused['worldReads'] == 1 and paused['readLateMs'] == 0.
        runner.post({'command': 'resume'})
        for _ in range(20):
            read(runner)
        runner.wait_frame(runner.revision, 2.)
        runner.stop()
        rows = runner.take_timings()
        stats = runner.stats()
        assert stats['worldReads'] == 21 and stats['readMs'] >= stats['readMaxMs'] > 0.
        assert sum(r['readMs'] for r in rows) == pytest.approx(stats['readMs'] - paused['readMs'])
        assert sum(r['readLateMs'] for r in rows) == pytest.approx(stats['readLateMs'])
        assert stats['readDelayedTicks'] == sum(r['readLateMs'] > 0. for r in rows)
        for row in rows:
            assert 0. <= row['readLateMs'] <= row['readMs']
            assert row['tickMs'] == row['workMs'] + row['readLateMs']
            assert row['behindTicks'] >= 0 and row['admissionBlocked'] in (0, 1)
            assert row['admissionRevision'] == runner.input_admission_revision
            assert 0 <= row['activeWall'] <= row['endWall']
            assert sum(row.get(key, 0) for key in (
                'hands', 'publish', 'soft', 'materialGrid', 'contact', 'cutting', 'fluid',
                'rigid', 'attach', 'stay', 'grasp', 'readLateMs')) == pytest.approx(row['tickMs'])
        assert stats['overruns'] == sum(r['tickMs'] > stats['overrunMs'] for r in rows)
        assert stats['recentTickMs'] == [r['tickMs'] for r in rows]


def test_pause_flag_never_precedes_the_published_control_frame():
    """A Reset after observing Pause must not see the earlier pause frame as its own reply."""
    with native.Runner(_scene(), _hands(), RATE, real_time=True) as runner:
        for _ in range(10):
            runner.post({'command': 'pause'})
            deadline = time.monotonic() + 2.
            while not runner.paused:
                assert time.monotonic() < deadline
            paused = runner.frame()
            assert paused['paused'] and paused['control']
            runner.post({'command': 'resume'})
            assert runner.wait_frame(paused['revision'], 2.)['revision'] > paused['revision']


def test_pause_freezes_simulated_time_and_resume_owes_nothing():
    with native.Runner(_scene(), _hands(), RATE, real_time=True) as runner:
        assert runner.wait_frame(9, 2.)['revision'] >= 10
        runner.post({'command': 'pause'})
        time.sleep(0.05)
        frozen = runner.frame()
        assert runner.paused
        time.sleep(0.5)
        assert runner.revision == frozen['revision'] and runner.frame()['worldTicks'] == frozen['worldTicks']
        runner.post({'command': 'resume'})
        first = runner.wait_frame(frozen['revision'], 1.)
        assert first['revision'] == frozen['revision'] + 1
        assert first['simSeconds'] == pytest.approx(frozen['simSeconds'] + 1 / RATE, abs=1e-12)
        time.sleep(0.25)
        after = runner.revision - frozen['revision']
        assert after <= 0.25 * RATE + 4   # no catch-up burst for the 0.5 s pause (20 ticks)
        stats = runner.stats()
        assert stats['pausedWallSeconds'] >= 0.5
        # The tick a fresh input started early is not given again by the resume (a resume's own tick is due at once).
        for _ in range(10):
            time.sleep(0.05)
            runner.post(FEED)
            time.sleep(0.004)
            runner.post({'command': 'pause'})
            time.sleep(0.01)
            held = runner.revision
            time.sleep(0.03)
            assert runner.revision == held
            runner.post({'command': 'resume'})
        stats = runner.stats()
        assert stats['ticks'] <= (stats['wallSeconds'] - stats['pausedWallSeconds']) * RATE + 11 + 2


FEED = {'command': 'setGoal', 'goal': {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., .1], 'apply': True}}


@pytest.mark.parametrize('early', [True, False])
def test_a_fresh_input_starts_an_idle_runners_next_tick_and_later_ticks_keep_the_schedule(monkeypatch, early):
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', '' if early else 'native-tick-on-schedule')
    posted, dwell = {}, {'command': 'setGoal', 'goal': {'kind': 'apply', 'slot': 'right'}}
    with native.Runner(_scene(), _hands(), RATE, real_time=True, measure_latency=True) as runner:
        for index in range(60):
            runner.wait_frame(runner.revision + 1, 1.)
            time.sleep(.004)
            at = runner.stats()['wallSeconds']
            posted[runner.post(dwell if index % 3 == 2 else FEED)] = (at, index % 3 == 2)
        for _ in range(200):                       # input faster than the ticks: one tick ahead, never more
            runner.post(FEED)
            time.sleep(.004)
        runner.stop()
        start = {int(t['revision']): t['endWall'] - t['workMs'] / 1000. for t in runner.take_timings()}
        log, stats = runner.command_log(), runner.stats()
    due = {n: (n - 1) / RATE for n in start}       # tick n of a run never paused
    assert all(start[n] >= due[n] - (1. / RATE if early else 0.) - 1e-4 for n in start)
    assert stats['ticks'] <= stats['wallSeconds'] * RATE + 2 and list(start) == list(range(1, stats['ticks'] + 1))
    fed = {revision + 1 for revision, _, c in log if c['command'] == 'setGoal' and c['goal']['kind'] == 'steer'}
    assert all(start[n] >= due[n] - 1e-4 for n in start if n not in fed)    # idle and dwelling ticks wait for their time
    waits = sorted(1000. * (start[revision + 1] - posted[seq][0]) for revision, seq, _ in log
                   if seq in posted and not posted[seq][1] and revision + 1 in start)
    print(f'input to tick start, early={early}: p50 {waits[len(waits) // 2]:.1f} ms, p95 {waits[int(.95 * len(waits))]:.1f} ms')
    assert (waits[len(waits) // 2] < 5.) == early


def test_paced_idle_run_keeps_real_time():
    """Tolerant of a loaded machine: simulated over wall within 5 % and no tick skipped."""
    with native.Runner(_scene(), _hands(), RATE, real_time=True) as runner:
        time.sleep(3.)
        # A tick can finish between these two reads. Compare the final
        # publication with the counters after the worker has joined.
        runner.stop()
        frame = runner.frame()
        stats = runner.stats()
    ratio = stats['simSeconds'] / stats['wallSeconds']
    print(f"\npaced idle 3 s: ticks={stats['ticks']} sim/wall={ratio:.4f} tick ms p50={stats['tickMs']['p50']:.4f} "
          f"p95={stats['tickMs']['p95']:.4f} max={stats['tickMs']['max']:.4f} maxBehind={stats['maxBehindTicks']} "
          f"overruns={stats['overruns']}")
    assert abs(ratio - 1.) <= 0.05
    assert frame['worldTicks'] == frame['revision'] == stats['ticks'] == len(stats['recentTickMs'])
    assert frame['simSeconds'] == pytest.approx(stats['ticks'] / RATE, abs=1e-12)
    if stats['maxBehindTicks'] == 0:
        assert abs(stats['ticks'] - 120) <= 2


def test_no_python_runs_in_the_tick():
    main = threading.get_ident()
    calls = []

    def hook(frame, event, arg):
        if threading.get_ident() != main:
            calls.append((threading.get_ident(), event))

    threading.setprofile_all_threads(hook)
    try:
        with native.Runner(_scene(), _hands(), RATE, real_time=True) as runner:
            runner.post({'command': 'setGoal', 'goal': {'kind': 'steer', 'slot': 'left',
                                                        'velocityMmPerSecond': [1., 0., 0.]}})
            deadline = time.monotonic() + 1.
            revision = 0
            while time.monotonic() < deadline:
                revision = runner.wait_frame(revision, 0.2)['revision']
            thread_id = runner.tick_thread_id
            stats = runner.stats()
    finally:
        threading.setprofile_all_threads(None)
        sys.setprofile(None)
    assert calls == []
    assert stats['ticks'] >= 30 and stats['pythonEntries'] == 0
    assert thread_id != 0 and thread_id not in {t.native_id for t in threading.enumerate()}
    assert physics_world.receipt()['physicsObjectsPythonSymbols'] == 0


def test_engine_helpers_convert_scene_and_hands():
    labels = np.zeros((3, 3, 3), np.uint16)
    labels[1, 1, 1] = 7
    engine = SimpleNamespace(
        scene=SimpleNamespace(labels=labels, affine=np.eye(4), regions=[{'id': 7, 'material': 'tumor', 'note': 'x'}]),
        tools={'cusa': {'name': 'CUSA', 'radiusMm': 1.5, 'effect': 'remove', 'materials': ['tumor'],
                        'shaftRadiusMm': .5}},
        state={'slots': {s: {'instrument': 'cusa', 'position': [1, 2, 3], 'quaternion': [0, 0, 0, 1],
                             'inserted': False, 'active': False, 'parameters': {'power': 1}}
                         for s in ('left', 'right')}})
    scene = physics_world.scene_from_engine(engine)
    assert scene.shape == (3, 3, 3) and scene.labels[1, 1, 1] == 7 and scene.digest.startswith('sha256:')
    assert scene.instruments[0]['numbers'] == {'shaftRadiusMm': .5}
    world = native.World(scene, physics_world.hands_from_engine(engine))
    assert world.hands()[0]['parameters'] == {'power': 1.}
    with pytest.raises(ValueError, match='PHYSICS_SCENE_INVALID'):
        native.Scene(labels, np.eye(4), [], [])   # label 7 without a material


def test_publication_coalesces_rows_per_key_and_keeps_a_pending_full():
    """The field store between the tick and the stream: the newest row of a key wins, a deletion removes a pending
    row and is remembered, a re-upsert cancels the deletion, a full replacement drops what came before, and a reader
    that takes finds the store empty. (publication.hpp; families publish through it on the tick thread.)"""
    held, newer = native.Publication(), native.Publication()
    held.upsert('wall', 'u32', [3, 5, 9], [[1, 1], [2, 2], [3, 3]], 1)
    newer.upsert('wall', 'u32', [5, 7], [[20, 20], [40, 40]], 2)
    newer.erase('wall', 'u32', 2, [9, 11], 2)
    held.merge(newer)
    assert newer.take() == []
    held.upsert('moved', 'f64', [4], [[.5, -0., 2.]], 3)
    held.upsert('wall', 'u32', [11], [[7, 7]], 3)          # the deleted key comes back
    moved, wall = held.take()
    assert (wall['name'], wall['type'], wall['width'], wall['full'], wall['revision']) == ('wall', 'u32', 2, False, 3)
    assert wall['keys'].tolist() == [3, 5, 7, 11] and wall['rows'].tolist() == [[1, 1], [20, 20], [40, 40], [7, 7]]
    assert wall['deleted'].tolist() == [9] and wall['rows'].dtype == np.dtype('<u4')
    assert moved['rows'].dtype == np.dtype('<f8') and np.signbit(moved['rows'][0, 1])
    assert held.take() == []
    held.replace('wall', 'u32', [1], [[9, 9]], 4)
    newer.upsert('wall', 'u32', [2], [[8, 8]], 5)
    newer.erase('wall', 'u32', 2, [1, 6], 5)
    held.merge(newer)
    (wall,) = held.take()
    assert wall['full'] and wall['keys'].tolist() == [2] and wall['deleted'].tolist() == []
    with pytest.raises(ValueError):
        held.upsert('wall', 'u32', [2, 2], [[0, 0], [0, 0]])
    held.upsert('wall', 'u32', [1], [[0, 0]])
    with pytest.raises(ValueError):
        held.upsert('wall', 'f64', [1], [[0., 0.]])


@pytest.mark.parametrize('full', [False, True])
def test_publication_repeated_keys_and_erases_match_the_row_merge(monkeypatch, full):
    def run(flags):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', flags)
        held, tick = native.Publication(), native.Publication()
        writer = tick.replace if full else tick.upsert
        writer('surface', 'f64', [1, 4, 7], [[1.], [2.], [3.]], 1)
        tick.erase('surface', 'f64', 1, [0, 3, 9], 2)
        held.merge(tick)
        assert tick.take() == []
        tick.upsert('surface', 'f64', [1, 4, 7], [[-0.], [6.], [7.]], 3)
        held.merge(tick)
        tick.erase('surface', 'f64', 1, [4, 8], 4)
        tick.upsert('surface', 'f64', [3], [[5.]], 5)
        held.merge(tick)
        (row,) = held.take()
        assert row['full'] == full and row['revision'] == 5
        assert row['keys'].tolist() == [1, 3, 7]
        assert row['deleted'].tolist() == ([] if full else [0, 4, 8, 9])
        return tuple(row[key].tobytes() for key in ('keys', 'rows', 'deleted'))

    assert run('') == run('publication-copy-rows')


def test_a_runner_without_families_publishes_no_fields():
    runner = native.Runner(_scene(), real_time=False)
    runner.step(3)
    assert runner.take_fields() == [] and 'fields' not in runner.frame()
