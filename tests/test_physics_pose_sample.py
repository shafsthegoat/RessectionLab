"""A tracked sample has a native lifetime even if the source disappears."""
import json
import math
import time

import pytest

import test_physics_world as free
from test_physics_contact import bone_world, native, hands, pose
from test_physics_grasp import CENTRE, block, coupon, jaws


def sample(axes=3, *, poseSampleSeq=7., **parameters):
    return dict(kind='move', slot='right', speedMmPerSecond=5., angularDegPerSecond=30.,
                pose=pose(CENTRE + [5., 0., 6.], [0., 1., 0., 0.]),
                parameters=dict(poseSampleRevision=2., poseSampleAxes=axes, poseSampleSeq=poseSampleSeq, **parameters))


@pytest.mark.parametrize('hold', [2., 56.])
def test_sample_silence_and_stillness_stop_without_cancel_while_a_key_keeps_moving(hold):
    start = CENTRE + [0., 0., 6.]
    world = native.World(coupon(jaws(couplingStiffnessNPerMm=hold)), hands(
        right=('pair', start), left=('pair', start + [0., 8., 0.])), 40.)
    world.set_goal(dict(kind='steer', slot='left', velocityMmPerSecond=[5., 0., 0.]))
    world.set_goal(sample())
    world.tick()
    first = world.hands()[1]
    assert first['position'] == pytest.approx(start + [.125, 0., 0.])
    saved = world.snapshot()

    def silent():
        for _ in range(39):
            world.tick()
        left, right = world.hands()
        assert left['position'][0] == pytest.approx(start[0] + 5.)
        assert right['position'] == first['position'] and right['quaternion'] == first['quaternion']
        assert not right['goal']
        return world.digest()

    digest = silent()
    world.restore(saved)
    assert silent() == digest
    world.set_goal(sample(2))
    world.tick()
    turn = world.hands()[1]
    assert first['quaternion'] != turn['quaternion'] and turn['position'] == first['position']
    world.set_goal(sample(1))
    world.tick()
    slide = world.hands()[1]
    assert slide['quaternion'] == pytest.approx(turn['quaternion'])
    assert slide['position'][0] == pytest.approx(start[0] + .25)
    world.set_goal(sample(0, jawMotionRevision=2., jawOpeningMm=6.))
    for _ in range(6):
        world.tick()
    jaw = world.hands()[1]
    assert jaw['position'] == slide['position'] and jaw['quaternion'] == pytest.approx(slide['quaternion'])
    assert jaw['jawOpeningMm'] == 2.5


@pytest.mark.parametrize('kind', ['apply', 'move'])
def test_a_power_sample_expires_but_an_ordinary_move_still_reaches_its_target(kind):
    world = block(coupon(jaws()), p=CENTRE + [0., 0., 6.])
    request = sample(0)
    goal = dict(request, apply=True) if kind == 'move' else dict(
        kind='apply', slot='right', parameters=request['parameters'])
    world.set_goal(goal)
    assert [o['operation'] for o in world.tick()['outcomes']] == ['apply']
    assert not world.tick()['outcomes'] and not world.hands()[1]['goal']
    world.set_goal(dict(request, parameters={}))
    for _ in range(40):
        world.tick()
    assert world.hands()[1]['position'] == pytest.approx(CENTRE + [5., 0., 6.])


def test_a_stale_translation_cannot_admit_a_turn_as_an_unloading_step():
    from resectionlab.physics_episode import _relieves_load

    held = dict(slot='right', limited=True, commandPosition=(CENTRE + [0., 0., 6.]).tolist(),
                commandQuaternion=[1., 0., 0., 0.], reactionN=[0., 0., 0.], contactForceN=[-1., 0., 0.])
    frame = {'hands': [{'slot': 'left'}, held]}
    assert _relieves_load(sample(1), frame, 40.)
    assert not _relieves_load(sample(2), frame, 40.)
    assert not _relieves_load(sample(0), frame, 40.)


def test_replay_keeps_sample_identity_and_the_silent_ticks(monkeypatch):
    from resectionlab import physics_world

    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', '2')
    scene = coupon(physics_world._hand_hold(jaws()))
    start = hands(right=('pair', CENTRE + [0., 0., 6.]))
    runner = native.Runner(scene, start, 40., real_time=False)
    expected = []
    for tick in range(12):
        if tick in (0, 4, 5):
            runner.post(dict(command='setGoal', goal=sample(2 if tick == 5 else 1, poseSampleSeq=7 + tick)))
        runner.step()
        expected.append(runner.digest())
    log = runner.command_log()
    assert [cmd['goal']['parameters']['poseSampleSeq'] for _, _, cmd in log] == [7, 11, 12]
    assert runner.frame()['hands'][1]['position'] == pytest.approx(CENTRE + [.25, 0., 6.])
    monkeypatch.delenv('RESECTIONLAB_NATIVE_HAND_HOLD')
    replay = native.Runner(scene, start, 40., real_time=False)
    for tick, digest in enumerate(expected):
        for at, seq, cmd in log:
            if at == tick:
                assert replay.post(cmd) == seq
        replay.step()
        assert replay.digest() == digest


def direct(axes=3, **parameters):
    goal = sample(axes, steeringRevision=2., releasePush=0., poseSampleMaxAgeMs=120.)
    goal['parameters'].update(parameters)
    return dict(goal, speedMmPerSecond=60., angularDegPerSecond=240.,
                pose=pose([16., 0., -5.], [0., 0., 1., 0.]))


def test_only_direct_samples_opt_in_to_the_faster_steering_caps():
    native.validate_goal(direct())
    bad = [dict(direct(), speedMmPerSecond=60.001), dict(direct(), angularDegPerSecond=240.001),
           dict(direct(), pivot=[0., 0., 0.]), dict(kind='apply', slot='right', parameters=direct()['parameters']),
           direct(steeringRevision=1.), direct(steeringRevision=3.), direct(poseSampleRevision=1.),
           direct(-1), direct(1.5), direct(4), direct(poseSampleSeq=0.), direct(poseSampleSeq=1.5),
           direct(poseSampleMaxAgeMs=121.), direct(releasePush=1.), direct(pressN=1.), direct(stroke=1.)]
    for missing in ('steeringRevision', 'poseSampleRevision', 'poseSampleAxes', 'poseSampleSeq'):
        goal = direct()
        del goal['parameters'][missing]
        bad.append(goal)
    for goal in bad:
        with pytest.raises(ValueError, match='EPISODE_GOAL_INVALID'):
            native.validate_goal(goal)


@pytest.mark.parametrize('axes', [1, 2, 3])
def test_three_increments_include_a_restorable_in_flight_goal(axes):
    world = native.World(free._scene(), free._hands(), 40.)
    world.set_goal(direct(axes), 19)
    expected = []
    for i in range(1, 5):
        result = world.tick()
        hand = world.hands()[1]
        steps = min(i, 3)
        assert hand['position'] == pytest.approx([6. + (1.5 * steps if axes & 1 else 0.), 0., -5.])
        half_angle = math.radians(3. * steps if axes & 2 else 0.)
        assert hand['quaternion'] == pytest.approx([0., 0., math.sin(half_angle), math.cos(half_angle)])
        assert hand['parameters']['steeringRevision'] == 2.
        assert 'poseSampleSeq' not in hand['parameters']
        assert bool(hand['goal']) == (i <= 3)
        if i == 4:
            assert not result['outcomes']
            assert result['goalEvents'][0]['reason'] == 'SAMPLE_COMPLETE'
        expected.append(world.snapshot())
    world.restore(expected[0])
    for snapshot in expected[1:]:
        world.tick()
        assert world.snapshot() == snapshot


@pytest.mark.parametrize('rate, increments', [(10., 1), (20., 2), (40., 3), (100., 3)])
def test_even_stationary_power_is_bounded_by_both_clocks(rate, increments):
    world = native.World(free._scene(), free._hands(), rate)
    world.set_goal(dict(direct(0), apply=True))
    operations = [[o['operation'] for o in world.tick()['outcomes']] for _ in range(5)]
    assert operations == [['apply']] * increments + [[]] * (5 - increments)
    assert world.hands()[1]['position'] == free._hands()['right']['position']


def test_replacement_cancel_and_waiting_in_the_queue_end_the_sample():
    world = native.World(free._scene(), free._hands(), 40.)
    world.set_goal(direct(1), 1)
    world.tick()
    world.set_goal(direct(2, poseSampleSeq=8.), 2)
    world.tick()
    assert world.hands()[1]['position'][0] == pytest.approx(7.5)
    assert world.cancel_goal('right', 3)
    world.set_goal(dict(kind='apply', slot='right', seconds=.2), 4)
    world.set_goal(direct(1, poseSampleSeq=9.), 5)
    for _ in range(12):
        world.tick()
    assert world.hands()[1]['position'][0] == pytest.approx(7.5)
    assert not world.hands()[1]['goal']


@pytest.mark.parametrize('initialized', [False, True])
def test_a_fast_tracked_sample_cannot_cross_a_one_mm_plate(initialized):
    # A single 5 mm increment would leave the tool on the other side of the plate.
    world, top = bone_world(plate=1, rate=12.)
    if initialized:
        world.tick()
    world.set_goal(dict(direct(1), pose=pose([10., 10., 0.])))
    world.tick()
    hand = world.contact.hand('right')
    assert hand['stiff'] and hand['position'][2] > top - .25 and hand['deepestStiffMm'] <= .1
    world.tick()
    assert world.contact.hand('right')['position'][2] > top - .25


def test_live_reference_selection_precedes_recording_and_never_rewrites_a_replay(monkeypatch):
    from resectionlab import physics_episode, reference_paths

    goal = direct(1)
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'native-steering-1'}))
    old = physics_episode._native_goal(goal)
    assert old['speedMmPerSecond'] == 15. and old['angularDegPerSecond'] == 60.
    assert 'steeringRevision' not in old['parameters']
    for saved, end in [(old, 6.375), (goal, 10.5)]:
        runner = native.Runner(free._scene(), free._hands(), 40., real_time=False)
        runner.post(dict(command='setGoal', goal=saved))
        runner.step(5)
        assert runner.frame()['hands'][1]['position'][0] == pytest.approx(end)
        assert free._replay(runner.command_log(), runner.revision).digest() == runner.digest()


@pytest.mark.parametrize('admission', ['', 'native-input-immediate'])
def test_stale_at_startup_never_moves_and_expiry_is_a_replayable_boundary(monkeypatch, admission):
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', admission)
    with native.Runner(free._scene(), free._hands(), 40., real_time=True) as runner:
        seq = runner.post(dict(command='setGoal', goal=direct()), input_wall=-.15)
        runner.wait_frame(runner.revision + 3, 1.)
    log = runner.command_log()
    assert log[1] == (log[0][0], -1 - seq, dict(command='cancelGoal', slot='right',
                                               reason='POSE_SAMPLE_EXPIRED', expiredInputSeq=seq))
    assert runner.frame()['hands'][1]['position'] == free._hands()['right']['position']
    assert free._replay(log, runner.revision).snapshot() == runner.snapshot()


def test_a_late_expiry_replays_from_the_prior_snapshot_and_cannot_cancel_a_new_sample():
    runner = native.Runner(free._scene(), free._hands(), 40., real_time=False)
    first = runner.post(dict(command='setGoal', goal=direct()))
    runner.step()
    before = runner.snapshot()
    expiry = dict(command='cancelGoal', slot='right', reason='POSE_SAMPLE_EXPIRED', expiredInputSeq=first)
    expiry_id = runner.post(expiry)
    runner.step()
    assert runner.frame()['hands'][1]['position'][0] == pytest.approx(7.5)
    resumed = native.World(free._scene(), free._hands(), 40.)
    resumed.restore(before)
    assert resumed.cancel_goal('right', expiry_id, expiry['reason'])
    resumed.tick()
    assert resumed.snapshot() == runner.snapshot()
    assert runner.post(dict(command='setGoal', goal=direct(1, poseSampleSeq=8.))) == first + 1
    runner.post(expiry)
    runner.step(4)
    assert runner.frame()['hands'][1]['position'][0] == pytest.approx(12.)
    assert free._replay(runner.command_log(), runner.revision).snapshot() == runner.snapshot()


def test_a_fresh_sample_can_expire_while_waiting_for_the_first_tick():
    # Pause the low-level scheduler to stall a boundary without stalling the
    # test process or relying on a particular machine's solver cost.
    with native.Runner(free._scene(), free._hands(), 40., real_time=True) as runner:
        runner.post(dict(command='pause'))
        runner.snapshot()  # wait for the pause to cross the mailbox
        assert runner.paused
        seq = runner.post(dict(command='setGoal', goal=dict(direct(), apply=True)))
        runner.snapshot()
        time.sleep(.15)
        runner.post(dict(command='resume'))
        runner.wait_frame(runner.revision + 2, 1.)
    log = runner.command_log()
    assert [c.get('expiredInputSeq') for _, _, c in log if c['command'] == 'cancelGoal'] == [seq]
    assert runner.frame()['hands'][1]['position'] == free._hands()['right']['position']
    assert free._replay(log, runner.revision).snapshot() == runner.snapshot()


def test_live_input_replay_keeps_an_expiry_with_its_goal(tmp_path):
    from resectionlab.physics_episode import NativeEpisodeRunner

    runner = native.Runner(free._scene(), free._hands(), 40., real_time=False)
    owner = NativeEpisodeRunner('sample-clock', real_time=True)
    owner._runner = runner
    log = [[0, 5, dict(command='setGoal', goal=direct())],
           [0, -6, dict(command='cancelGoal', slot='right', reason='POSE_SAMPLE_EXPIRED', expiredInputSeq=5)]]
    (tmp_path / 'recording.json').write_text(json.dumps(dict(revision=1, log=log)))
    owner._replay_inputs(runner, str(tmp_path))
    runner.step()
    assert owner._entry_native == [0, 5]
    assert runner.command_log()[-1][2]['expiredInputSeq'] == 5
    assert runner.frame()['hands'][1]['position'] == free._hands()['right']['position']
