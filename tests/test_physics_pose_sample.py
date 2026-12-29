"""A tracked sample has a native lifetime even if the source disappears."""
import pytest

from test_physics_contact import native, hands, pose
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
