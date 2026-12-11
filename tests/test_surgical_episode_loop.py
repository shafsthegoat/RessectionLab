"""The persistent episode loop of stepping revision 3 (surgical_episode_loop): goals compiled into one control per
tick, compact recording at commit boundaries, idle advances and replay. Generated scenes only."""
import pytest

from resectionlab import surgical_world_clock as world_clock
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_episode_loop import EpisodeLoop, validate_goal

from test_surgical_stepping_revision_3 import CUT, coupon, pose

DOWN = [1., 0., 0., 0.]


def cutter_ready(engine):
    for action in ({'slot': 'right', 'operation': 'exchange', 'instrument': 'cusa', 'duration': .1},
                   {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': pose([-8., 60., 86.4])}):
        assert engine.step(action)['status'] == 'accepted'
    return engine


def test_a_run_of_quanta_equals_the_same_quanta_one_by_one():
    ticks = []
    for i in range(6):
        z = 86.4 - .3 * (i + 1)
        tick = [{'slot': 'left', 'operation': 'move', 'path': [pose([12., 60. + .2 * (i + 1), 90.])]},
                {'slot': 'right', 'operation': 'move', 'path': [pose([-8., 60., z])]}]
        ticks.append(tick)
    runs, singles = cutter_ready(coupon(3)), cutter_ready(coupon(3))
    for engine in (runs, singles):
        for action in ({'slot': 'left', 'operation': 'exchange', 'instrument': 'irrigation', 'duration': .1},
                       {'slot': 'left', 'operation': 'place', 'duration': .1, 'pose': pose([12., 60., 90.])}):
            assert engine.step(action)['status'] == 'accepted'
    result = runs.step({'slot': 'left', 'operation': 'quanta', 'controls': ticks})
    assert result['status'] == 'accepted', result.get('reason')
    for tick in ticks:
        assert singles.step({'slot': 'left', 'operation': 'quantum', 'controls': tick})['status'] == 'accepted'
    assert runs.state == singles.state
    assert runs.step({'slot': 'left', 'operation': 'quanta', 'controls': []})['status'] == 'rejected'


def goals_episode(loop):
    """Approach, cut with a reversal, the second hand placed and acting, release, withdraw, revisit, idle."""
    def until_idle(limit=400):
        assert loop.run(until=lambda: not loop.goals, ticks=limit) == 'until'
    loop.set_goal({'kind': 'exchange', 'slot': 'right', 'instrument': 'cusa'})
    loop.set_goal({'kind': 'place', 'slot': 'right', 'pose': pose([-8., 60., 86.4])}); until_idle()
    loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose([-8., 60., 84.8])}); until_idle()
    loop.set_goal({'kind': 'activate', 'slot': 'right', 'parameters': CUT}); until_idle()
    loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose([-8., 60., 84.6]), 'apply': True, 'parameters': CUT,
                   'speedMmPerSecond': 2.})
    loop.set_goal({'kind': 'exchange', 'slot': 'left', 'instrument': 'irrigation'})
    loop.set_goal({'kind': 'place', 'slot': 'left', 'pose': pose([12., 60., 90.])}); until_idle()
    loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose([-8., 60., 85.4]), 'apply': True, 'parameters': CUT,
                   'speedMmPerSecond': 2.})
    loop.set_goal({'kind': 'apply', 'slot': 'left', 'seconds': .3}); until_idle()
    loop.set_goal({'kind': 'deactivate', 'slot': 'right'}); until_idle()
    loop.set_goal({'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [0., 5., 0.]})
    loop.run(ticks=6)
    loop.cancel_goal('left')
    loop.set_goal({'kind': 'withdraw', 'slot': 'left', 'distanceMm': 5.}); until_idle()
    loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose([-8., 60., 84.8])}); until_idle()
    loop.run(ticks=20)


def test_the_episode_loop_records_compact_actions_that_replay_to_the_same_ids():
    engine = coupon(3)
    start = len(engine.actions)
    loop = EpisodeLoop(engine)
    goals_episode(loop)
    final = loop.close()
    ended = [(g.goal['kind'], g.status) for g in loop.ended]
    assert ('steer', 'cancelled') in ended and all(status != 'refused' for _, status in ended), ended
    recorded = engine.actions[start:]
    assert {a['operation'] for a in recorded} >= {'quanta', 'advance', 'exchange'}
    assert len(recorded) < len(loop.rows) / 3
    assert final == engine.state_id == engine.history[-1]['stateAfter']
    replay = coupon(3)
    for action, receipt in zip(recorded, engine.history[start:]):
        outcome = replay.step(action)
        assert outcome['stateId'] == receipt['stateAfter'], action['operation']
        assert outcome['status'] == receipt['status'] and outcome['events'] == receipt['events']
    assert replay.state_id == final


def test_a_refused_control_ends_its_goal_and_the_tick_runs_without_it():
    engine = cutter_ready(coupon(3))
    loop = EpisodeLoop(engine)
    loop.set_goal({'kind': 'activate', 'slot': 'left'})  # no instrument inserted on the left: refused
    loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose([-8., 60., 85.6])})
    loop.run(until=lambda: not loop.goals, ticks=50)
    ended = {g.goal['slot']: g.status for g in loop.ended}
    assert ended['right'] == 'done' and ended['left'] in ('refused', 'done')
    loop.close()
    replay = cutter_ready(coupon(3))
    for action in engine.actions[len(replay.actions):]:
        replay.step(action)
    assert replay.state_id == engine.state_id


def test_with_no_goal_an_open_bleed_keeps_ticking_and_the_pool_rises():
    from test_surgical_world_clock import act, scene
    engine = SurgicalEngine(scene())
    assert act(engine, 'configure', clockRevision=1)['status'] == 'accepted'
    assert act(engine, 'position', position={'preset': 'prone'})['status'] == 'accepted'
    assert act(engine, 'configure', steppingRevision=3)['status'] == 'accepted'
    loop = EpisodeLoop(engine)
    pools = []
    for _ in range(15):
        row = loop.step()
        assert row['kind'] == 'advance'
        pools.append(sum(engine.state['fluid'].values()) + sum(s.get('reservoirMm3', 0.) for s in engine.state['sources']))
    assert all(b > a for a, b in zip(pools, pools[1:])), pools
    loop.close()
    assert engine.actions[-1]['operation'] == 'advance'
    advance = next(e for e in engine.history[-1]['events'] if e['kind'] == 'world_advance')
    assert advance['ticks'] == 15 and advance['restTicks'] == 0 and not advance['atRest']


def test_goals_are_validated():
    for bad in ({'kind': 'teleport', 'slot': 'left'}, {'kind': 'move', 'slot': 'left'},
                {'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [100., 0., 0.]},
                {'kind': 'place', 'slot': 'middle', 'pose': pose([0., 0., 0.])}):
        with pytest.raises(ValueError, match='EPISODE_GOAL_INVALID'):
            validate_goal(bad)
    with pytest.raises(ValueError, match='EPISODE_LOOP_REQUIRES_STEPPING_REVISION_3'):
        EpisodeLoop(coupon(2))


def test_a_goal_that_presses_a_tube_into_a_wall_ends_partial_at_the_tube_limit(monkeypatch):
    """With ``tubeContactRevision: 1`` (tests/test_surgical_tube_contact.py's carved slab) a move goal pressing the CUSA
    tube past the indentation limit ends as partial ``TUBE_CONTACT_LIMIT``; the recording replays to the same ids."""
    from resectionlab import surgical_cusa_v4 as cusa
    from resectionlab import surgical_removal_field as rf
    from resectionlab import surgical_tissue_mechanics_v4 as hex4
    from tests.test_surgical_suction_traction import scene
    from tests.test_surgical_tube_contact import ACTIONS, Q, _carve_only
    _carve_only(monkeypatch)

    def build():
        engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
        result = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 3,
                              'worldClockHz': 20, 'removalField': rf.default_declaration(),
                              'tissueMechanics': hex4.default_declaration((13., 12., 8.), half_width_mm=6.,
                                                                          cells_per_element=1, cutBoundaryRevision=1,
                                                                          tubeContactRevision=1)})
        assert result['status'] == 'accepted', result.get('reason')
        for action in ACTIONS:
            assert engine.step(action)['status'] == 'accepted', action
        return engine
    engine = build()
    start = len(engine.actions)
    loop = EpisodeLoop(engine)
    for target in ([12., 12., 10.], [11.5, 13., 10.], [9.5, 13., 10.]):
        loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': {'position': target, 'quaternion': Q},
                       'speedMmPerSecond': 2.})
        assert loop.run(until=lambda: not loop.goals, ticks=200) == 'until'
    ended = [(g.status, g.reason) for g in loop.ended]
    assert ended[-1] == ('partial', 'TUBE_CONTACT_LIMIT'), ended
    assert engine.state['slots']['right']['position'][0] > 10.
    loop.run(ticks=10)
    final = loop.close()
    replay = build()
    for action, receipt in zip(engine.actions[start:], engine.history[start:]):
        assert replay.step(action)['stateId'] == receipt['stateAfter'], action['operation']
    assert replay.state_id == final
