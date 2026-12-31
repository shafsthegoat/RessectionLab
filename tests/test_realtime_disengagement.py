"""An offline observation clock makes mailbox debt independent of machine load."""
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_world
from resectionlab.physics_episode import NativeEpisodeRunner
from test_physics_world import _scene, _hands, native, RATE


def test_failed_take_is_not_a_disengagement_trial(tmp_path):
    from scripts.realtime_disengagement import loaded_boundary
    folder = tmp_path / 'meter' / 'native' / 'failed-surgical-take'
    folder.mkdir(parents=True)
    (folder / 'recording.json').write_text('{"log":[]}')
    (tmp_path / 'meter' / 'hand-stream.json').write_text('{"phases":[]}')
    with pytest.raises(ValueError, match='Missing H1 move or lift'):
        loaded_boundary(tmp_path)


def episode(runner, debt):
    client = NativeEpisodeRunner('debt')
    client._epoch_start = 0.
    wall = (runner.revision + debt) / RATE
    client._runner = SimpleNamespace(input_status=lambda: runner.input_status(wall),
                                     input_admission_revision=runner.input_admission_revision,
                                     rate_hz=RATE, post=runner.post)
    client._publication = SimpleNamespace(frame=runner.frame())
    assert client._admission()['inputAdmissionRevision'] == 6
    assert client._runner.input_status()['behindTicks'] == debt
    return client, wall


def replay(scene, start, runner):
    """As in native_tick_trace, use each recorded input ID at the recorded boundary."""
    fresh = native.World(scene, start, RATE)
    publication = native.Publication()
    tick = 0
    for target, seq, command in [*runner.command_log(), (runner.revision, 0, {'command': 'stop'})]:
        while tick < target:
            fresh.tick_timed(publication, tick + 1, tick == 0)
            publication.take()
            tick += 1
        if command['command'] == 'setGoal':
            fresh.set_goal(command['goal'], seq)
        elif command['command'] == 'cancelGoal':
            fresh.cancel_goal(command['slot'], seq, command.get('reason', ''))
        else:
            assert command['command'] == 'stop'
    assert runner.snapshot() == fresh.snapshot()


@pytest.mark.parametrize('debt', [1, 4, 40, 80, 250, 2400])
@pytest.mark.parametrize('kind,fast', [('steer', False), ('move', False), ('move', True), ('withdraw', False)])
def test_loaded_lift_at_next_tick_even_with_two_queued_hands(monkeypatch, debt, kind, fast):
    from test_physics_cutting import blade, coupon_scene, hands, params
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '6')
    scene = coupon_scene(params('scalp'), tools=[physics_world._hand_hold(blade(cap=20.))])
    start = hands(right=('blade', (10., -2., -1.)), left=('blade', (10., 30., 3.)))
    runner = native.Runner(scene, start, RATE, real_time=False)
    push = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 15., 0.])
    runner.post(dict(command='setGoal', goal=push))
    runner.step(60)
    client, wall = episode(runner, debt)
    held = client._publication.frame['hands'][1]
    assert held['tissueReactionN'] > 0
    other = runner.post(dict(command='setGoal', goal=dict(push, slot='left')), input_wall=wall)
    stale = runner.post(dict(command='setGoal', goal=push), input_wall=wall)
    if kind == 'move':
        target = np.subtract(held['commandPosition'], [0., 1., 0.])
        pull = dict(slot='right', kind=kind, pose=dict(position=target.tolist(), quaternion=held['commandQuaternion']),
                    parameters=dict(poseSampleRevision=2, poseSampleAxes=1, poseSampleSeq=1))
        if fast:
            pull['parameters'].update(steeringRevision=2, poseSampleMaxAgeMs=120., releasePush=0.)
            pull['speedMmPerSecond'] = 60.
    elif kind == 'steer':
        pull = dict(push, velocityMmPerSecond=[0., -15., 0.])
    else:
        pull = dict(kind='withdraw', slot='right', speedMmPerSecond=15., distanceMm=3.)
    client.post('setGoal', goal=pull, inputEpochMs=wall*1000)
    assert not client._pymail
    assert runner.step() == 1
    frame = runner.frame()
    assert frame['lastAppliedInputSeq'] < other
    assert frame['hands'][0]['position'] == start['left']['position']
    assert any(event['inputSeq'] == stale and event['status'] == 'cancelled' for event in frame['goalEvents'])
    assert runner.command_log()[-1][2]['goal']['kind'] == kind
    if kind != 'withdraw':
        assert frame['hands'][1]['tissueReactionN'] < held['tissueReactionN']
    else:
        # This sideways coupon does not align the shaft with the reaction.
        # Check that retraction began without skipping the swept motion.
        assert frame['hands'][1]['position'] != held['position']
    if debt <= 80:
        runner.step(debt)
        frame = runner.frame()
        assert frame['hands'][0]['position'] != start['left']['position']
        assert frame['lastAppliedInputSeq'] == max(i for _, i, _ in runner.command_log())
    replay(scene, start, runner)


@pytest.mark.parametrize('kind', ['release', 'deactivate', 'letGo', 'stop', 'cancel'])
@pytest.mark.parametrize('trailing_cancel', [True, False])
def test_controls_preempt_old_work_without_advancing_the_other_hand(monkeypatch, kind, trailing_cancel):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '6')
    scene, start = _scene(), _hands()
    runner = native.Runner(scene, start, RATE, real_time=False)
    runner.post(dict(command='setGoal', goal=dict(kind='activate', slot='right')))
    runner.step()
    runner.post(dict(command='setGoal', goal=dict(kind='apply', slot='right', seconds=5.)))
    runner.step()
    client, wall = episode(runner, 250)
    runner.post(dict(command='setGoal', goal=dict(kind='steer', slot='left',
                velocityMmPerSecond=[0., 5., 0.])), input_wall=wall)
    if kind == 'stop':
        client.post('stopEpisode')
    elif kind == 'cancel':
        client.post('cancelGoal', slot='right', inputEpochMs=wall*1000)
    else:
        client.post('setGoal', goal=dict(kind=kind, slot='right'), inputEpochMs=wall*1000)
    if trailing_cancel and kind != 'stop':
        client.post('cancelGoal', slot='right', inputEpochMs=wall*1000)
    assert not client._pymail
    assert runner.step() == (0 if kind == 'stop' else 1)
    assert runner.command_log()[-1][0] == 2
    frame = runner.frame()
    assert frame['hands'][0]['position'] == start['left']['position']
    if kind == 'deactivate':
        assert client._publication.frame['hands'][1]['active'] and not frame['hands'][1]['active']
    if kind in ('cancel', 'stop'):
        assert not frame['hands'][1]['goal']
    replay(scene, start, runner)


@pytest.mark.parametrize('debt', [40, 250, 2400])
def test_grasped_material_is_released_at_the_first_boundary(monkeypatch, debt):
    from test_physics_grasp import CENTRE, block, coupon, goal, grasp, hands, jaws, move
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '6')
    scene = coupon(jaws(), fold=True, prony=[[.5, .1]])
    top = CENTRE + [0, 0, 1]
    world = block(scene, p=top)
    goal(world, 'grasp', parameters={'jawOpeningMm': 0.})
    move(world, 'right', top + [0, 0, 1])
    for _ in range(6):
        world.tick()
    assert grasp(world)['holding'] and np.linalg.norm(grasp(world)['reactionN']) > 0.
    runner = native.Runner(scene, hands(right=('pair', top)), RATE, real_time=False, snapshot=world.snapshot())
    runner.step()
    client, wall = episode(runner, debt)
    client.post('setGoal', goal=dict(slot='right', kind='release'), inputEpochMs=wall*1000)
    client.post('cancelGoal', slot='right', inputEpochMs=wall*1000)
    assert not client._pymail and runner.step() == 1
    frame = runner.frame()
    assert not frame['hands'][1]['holding'] and not any(frame['hands'][1]['reactionN'])
    assert any(row['operation'] == 'release' and row['status'] == 'accepted' for row in frame['outcomes'])


def test_neither_a_push_nor_a_free_mate_uses_the_unloading_lane(monkeypatch):
    from test_physics_cutting import blade, coupon_scene, hands, params
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '6')
    scene = coupon_scene(params('scalp'), tools=[physics_world._hand_hold(blade(cap=20.))])
    start = hands(right=('blade', (10., -2., -1.)), left=('blade', (10., 30., 3.)))
    runner = native.Runner(scene, start, RATE, real_time=False)
    push = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 15., 0.])
    runner.post(dict(command='setGoal', goal=push))
    runner.step(60)
    client, wall = episode(runner, 250)
    pull = dict(push, velocityMmPerSecond=[0., -15., 0.])
    for goal in [push, dict(pull, apply=True), dict(pull, parameters={'pressN': 1.}),
                 dict(kind='activate', slot='left')]:
        client.post('setGoal', goal=goal, inputEpochMs=wall*1000)
    client.post('setGoal', goal=dict(pull, slot='left'), inputEpochMs=wall*1000)
    assert [p['reason'] for _, op, p, _ in client._pymail if op == 'refuse'] == ['SIMULATION_BEHIND']*4
    runner.step(3)
    assert runner.frame()['hands'][0]['position'] == start['left']['position']
    assert len(runner.command_log()) == 1
