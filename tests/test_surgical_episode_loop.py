"""The persistent episode loop of stepping revision 3 (surgical_episode_loop): goals compiled into one control per
tick, compact recording at commit boundaries, idle advances and replay. Generated scenes only."""
import copy
import math

import numpy as np
import pytest

from resectionlab import surgical_world_clock as world_clock
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_episode_loop import CHECKPOINT_PERIOD_S, EpisodeLoop, validate_goal

from test_surgical_stepping_revision_3 import CUT, coupon, pose, prepared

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


def test_tick_effects_are_per_hand_and_excluded_from_the_recording():
    observed = prepared(3, opened=True)
    stock = observed.fork()
    controls = [{'slot': 'left', 'operation': 'move', 'path': [pose([12., 60.15, 90.])]},
                {'slot': 'right', 'operation': 'apply', 'parameters': CUT}]
    action = world_clock.quantum_of({}, controls)
    before = (stock.state_id, stock.state['elapsedSeconds'], set(stock.state['removed']))
    evidence = {}
    with_evidence = observed.tick_uncommitted(action, control_evidence=evidence)
    without = stock.tick_uncommitted(action)
    assert with_evidence == without
    assert evidence['left']['movedMm'] == pytest.approx(.15)
    assert evidence['left']['removedSubSamples'] == evidence['left']['removedCells'] == 0
    removed = [row['removalFieldV1']['carvedSubSamples'] for row in without['events']
               if row['kind'] == 'cusa_contact' and 'removalFieldV1' in row]
    assert removed and evidence['right']['removedSubSamples'] == sum(removed)
    assert evidence['right']['movedMm'] == 0
    assert '_episode_control_evidence' not in observed.__dict__
    commit = {'slot': 'left', 'operation': 'quanta', 'controls': [with_evidence['action']['controls']]}
    for engine, outcome in ((observed, with_evidence), (stock, without)):
        engine.commit_ticks(commit, [outcome], before_id=before[0], before_time=before[1], before_removed=before[2])
    assert observed.snapshot() == stock.snapshot()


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


def test_episode_grip_preserves_integer_revision_and_replays():
    from resectionlab import surgical_suction_traction as suction
    from tests.test_surgical_suction_traction import engage, run, scene

    engine = SurgicalEngine(scene())
    run(engine, [{'slot': 'left', 'operation': 'configure', 'duration': .1,
                  'clockRevision': 1, 'steppingRevision': 3}, *engage(.2),
                 {'slot': 'left', 'operation': 'deactivate', 'duration': .1}])
    assert 'left' not in engine.state['holds']
    reference = engine.fork()
    replay = engine.fork()
    goal = {'slot': 'left', 'kind': 'activate',
            'parameters': {'aspiration': .2, suction.SHIFT_REVISION_PARAMETER: suction.HOLD_FRAME_REVISION}}
    control = {'slot': 'left', 'operation': 'activate', 'parameters': goal['parameters']}
    expected = reference.step({'slot': 'left', 'operation': 'quanta', 'controls': [[control]]})
    assert expected['status'] == 'accepted', expected.get('reason')

    loop = EpisodeLoop(engine, report_control_effects=True)
    loop.set_goal(goal, 1)
    row = loop.step()
    assert row['effects']['left']['status'] == 'accepted', row['effects']['left']
    assert 'scenarioShiftAtGripMm' in engine.state['holds']['left']
    assert loop.close() == expected['stateId']
    assert len(loop.commits) == 1
    action = engine.actions[-1]
    recorded = action['controls'][0][0]['parameters'][suction.SHIFT_REVISION_PARAMETER]
    assert type(recorded) is int
    assert replay.step(action)['stateId'] == loop.commits[0]['stateId']

    float_goal = {**goal, 'parameters': {**goal['parameters'], suction.SHIFT_REVISION_PARAMETER: 1.0}}
    invalid = EpisodeLoop(reference)
    invalid.set_goal(float_goal, 2)
    invalid.step()
    assert invalid.ended[-1].status == 'refused'
    assert 'INVALID_SUCTION_TRACTION_SHIFT_REVISION' in invalid.ended[-1].reason
    acquisition_goal = {**goal, 'parameters': {suction.ACQUISITION_REVISION_PARAMETER: suction.ACQUISITION_REVISION}}
    assert type(validate_goal(acquisition_goal)['parameters'][suction.ACQUISITION_REVISION_PARAMETER]) is int


def test_a_goal_that_presses_a_tube_into_a_wall_ends_partial_at_the_tube_limit(monkeypatch):
    """With ``tubeContactRevision: 1`` (tests/test_surgical_tube_contact.py's carved slab) a move goal pressing the CUSA
    tube past the indentation limit ends as partial ``TUBE_CONTACT_LIMIT``; the recording replays to the same ids."""
    from resectionlab import surgical_cusa_v4 as cusa
    from resectionlab import surgical_removal_field as rf
    from resectionlab import surgical_state_stream as stream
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
    poses = []
    loop = EpisodeLoop(engine, publish=lambda revision, current, row: poses.append(
        stream.decode_pose(stream.pose_payload(current, {'controls': row['controls']}))))
    for target in ([12., 12., 10.], [11.5, 13., 10.], [9.5, 13., 10.]):
        loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': {'position': target, 'quaternion': Q},
                       'speedMmPerSecond': 2.})
        assert loop.run(until=lambda: not loop.goals, ticks=200) == 'until'
    ended = [(g.status, g.reason) for g in loop.ended]
    assert ended[-1] == ('partial', 'TUBE_CONTACT_LIMIT'), ended
    stopped = poses[-1]
    assert stopped['flags'] & stream.CONTACT
    assert stopped['slots']['right']['contact'] and stopped['slots']['right']['contactStop']
    assert stopped['slots']['right']['outcomeClass'] == 'contact-limit'
    assert not stopped['slots']['left']['contact'] and stopped['slots']['left']['outcomeClass'] is None
    assert engine.state['slots']['right']['position'][0] > 10.
    loop.run(ticks=10)
    assert not poses[-1]['slots']['right']['contact'] and poses[-1]['slots']['right']['outcomeClass'] is None
    final = loop.close()
    replay = build()
    for action, receipt in zip(engine.actions[start:], engine.history[start:]):
        assert replay.step(action)['stateId'] == receipt['stateAfter'], action['operation']
    assert replay.state_id == final


def dragged(loop, ticks, start=0, seq=1):
    """A pointer drag: the move goal of the cutter re-targeted every tick, 4 um lower each (free space above the coupon)."""
    for i in range(start, start + ticks):
        loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose([-8., 60., 86.4 - .004 * (i + 1)]),
                       'speedMmPerSecond': 10.}, input_seq=seq + i)
        loop.step()


def replay_ids(engine, start, build):
    """The recording replayed from the same setup: every recorded id, and the endpoint, reproduced."""
    replay = build()
    assert len(replay.actions) == start
    for action, receipt in zip(engine.actions[start:], engine.history[start:]):
        assert replay.step(copy.deepcopy(action))['stateId'] == receipt['stateAfter'], action['operation']
    assert replay.state_id == engine.state_id


def test_a_goal_retargeted_every_tick_commits_at_checkpoints_and_a_cold_restore_reproduces_every_id():
    engine = cutter_ready(coupon(3))
    start = len(engine.actions)
    loop = EpisodeLoop(engine)
    dragged(loop, 200)
    loop.close()
    recorded = engine.actions[start:]
    assert 1 < len(recorded) <= math.ceil(200 / (40 * CHECKPOINT_PERIOD_S)) + 2        # was one action per tick
    assert {a['operation'] for a in recorded} == {'quanta'} and sum(len(a['controls']) for a in recorded) == 200
    assert all('goalRows' not in a for a in recorded)             # provenance stays out of the action and its id
    # Cold: the snapshot's actions re-executed from the scene's start give every checkpoint id and the endpoint.
    restored = SurgicalEngine.restore(engine.scene, engine.snapshot())
    assert [r['stateAfter'] for r in restored.history] == [r['stateAfter'] for r in engine.history]
    assert restored.state_id == engine.state_id
    # One row per tick for the one hand; the pose is the only target that changed after the first row.
    rows = [row for receipt in engine.history[start:] for row in receipt['goalRows']]
    assert len(rows) == 200 and [row[3] for row in rows] == list(range(1, 201))
    assert rows[0][1:3] == ['right', 'move'] and set(rows[0][4]) == {'pose', 'parameters'}
    assert all(set(row[4]) == {'pose'} for row in rows[1:]) and rows[1][0] == 1 and rows[0][0] == 0


def test_an_activation_in_the_middle_of_a_drag_is_an_action_of_its_own():
    def build():
        return cutter_ready(coupon(3))
    engine = build()
    start = len(engine.actions)
    loop = EpisodeLoop(engine)
    dragged(loop, 30)
    loop.set_goal({'kind': 'activate', 'slot': 'right', 'parameters': CUT}, input_seq=99)
    loop.step()
    dragged(loop, 30, start=30, seq=100)
    loop.close()
    recorded = engine.actions[start:]
    assert [len(a['controls']) for a in recorded] == [30, 1, 30]
    assert recorded[1]['controls'][0][0]['operation'] == 'activate'
    assert [receipt['goalRows'][0][1:4] for receipt in engine.history[start:]] == [
        ['right', 'move', 1], ['right', 'activate', 99], ['right', 'move', 130]]
    replay_ids(engine, start, build)


def test_idle_ticks_are_committed_every_checkpoint_period_and_a_cancel_is_a_row_without_a_commit():
    engine = cutter_ready(coupon(3))
    start = len(engine.actions)
    loop = EpisodeLoop(engine)
    loop.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., -1.]}, input_seq=7)
    loop.run(ticks=10)
    loop.cancel_goal('right', input_seq=8)
    loop.run(ticks=int(CHECKPOINT_PERIOD_S * 40) + 20)
    loop.close()
    kinds = [(a['operation'], len(a['controls']) if a['operation'] == 'quanta' else round(a['duration'] * 40))
             for a in engine.actions[start:]]
    # 10 steered ticks (their own run: the cancel is no boundary, the change to idle is), then idle in checkpoint runs.
    assert kinds == [('quanta', 10), ('advance', int(CHECKPOINT_PERIOD_S * 40)), ('advance', 20)], kinds
    assert [row[1:4] for row in engine.history[start]['goalRows']] == [['right', 'steer', 7]]
    # The cancel is a row of the first tick that no longer has the goal: index 0 of the idle run that follows.
    ended = engine.history[start + 1]['goalRows']
    assert [row[1:4] for row in ended] == [['right', 'end', 8]] and ended[0][0] == 0 and ended[0][4] == {'status': 'cancelled'}
    replay_ids(engine, start, lambda: cutter_ready(coupon(3)))


def test_only_the_newest_goal_for_a_hand_is_recorded_on_a_tick():
    engine = cutter_ready(coupon(3))
    loop = EpisodeLoop(engine)
    goal = {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., -1.]}
    loop.set_goal(goal, input_seq=1)
    loop.cancel_goal('right', input_seq=2)
    loop.set_goal(goal, input_seq=3)
    loop.set_goal({**goal, 'velocityMmPerSecond': [0., 0., -.5]}, input_seq=4)
    loop.step()
    loop.close(input_seq=5)
    assert engine.history[-1]['goalRows'] == [
        [0, 'right', 'steer', 4, {'velocityMmPerSecond': [0., 0., -.5], 'parameters': {}}]]


def test_replacing_then_cancelling_a_goal_before_the_next_tick_records_the_end():
    engine = cutter_ready(coupon(3))
    loop = EpisodeLoop(engine)
    goal = {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., -1.]}
    loop.set_goal(goal, input_seq=1)
    loop.step()
    loop.set_goal(goal, input_seq=2)
    loop.cancel_goal('right', input_seq=3)
    loop.step()
    loop.close()
    assert engine.history[-1]['goalRows'] == [[0, 'right', 'end', 1, {'status': 'replaced'}]]


def test_scene_scope_bounds_proofs_and_keeps_each_commit_id(monkeypatch):
    from resectionlab import reference_paths, surgical_scene
    from resectionlab.surgical_episode_loop import SCENE_PROOF_REFERENCE

    start = coupon(3)
    original = surgical_scene.SurgicalScene._metadata_proof
    calls = []

    def prove(scene, value):
        calls.append(scene)
        return original(scene, value)

    monkeypatch.setattr(surgical_scene.SurgicalScene, '_metadata_proof', prove)
    checked = []
    counts = []
    for switched in (False, True):
        monkeypatch.setattr(reference_paths, 'use_reference', lambda name: switched and name == SCENE_PROOF_REFERENCE)
        loop = EpisodeLoop(start.fork())
        calls.clear()
        with loop.scene_scope(exclusive=True):
            loop.run(ticks=120)
            loop.close()
        checked.append([row['stateId'] for row in loop.commits])
        counts.append(len(calls))
    assert checked[0] == checked[1]
    assert counts[0] <= 7 and counts[1] >= 120, counts


def test_trusted_episode_ledger_bytes_end_at_the_foreign_boundary():
    from resectionlab import surgical_engine

    if not surgical_engine.native_backend.canonical_bytes_available():
        pytest.skip('canonical bytes extension unavailable')
    loop = EpisodeLoop(coupon(3))
    value = {'scene': '', 'state': {'observations': [{'index': i} for i in range(80)]}}
    with loop.scene_scope(exclusive=True, trusted_callbacks=True):
        with loop._ledger_digest_scope():
            before = surgical_engine._chunked_owned_digest(value)
        assert loop._ledger_bytes
        with loop.foreign_scene_code():
            value['state']['observations'][0]['index'] = -1
        assert loop._ledger_bytes == {}
        with loop._ledger_digest_scope():
            after = surgical_engine._chunked_owned_digest(value)
        assert after != before and after == surgical_engine._owned_digest_reference(value)
    assert loop._ledger_bytes is None


def test_scene_edit_is_fatal_before_the_next_periodic_publication(monkeypatch):
    from resectionlab.surgical_episode_loop import EpisodeSceneChanged, SCENE_PROOF_INTERVAL_TICKS

    engine = coupon(3)
    published = []
    loop = EpisodeLoop(engine, publish=lambda revision, *_: published.append(revision))
    original = world_clock.world_tick

    def world_tick(*args, **kwargs):
        if loop.revision == 4:
            engine.scene.properties['injectedEdit'] = True
        return original(*args, **kwargs)

    monkeypatch.setattr(world_clock, 'world_tick', world_tick)
    monkeypatch.setattr(world_clock, '_awake_before_tick', lambda engine: ['sources'])
    try:
        with pytest.raises(EpisodeSceneChanged, match='Source scene changed'):
            with loop.scene_scope(exclusive=True, trusted_callbacks=True):
                loop.run(ticks=45)
        assert published == list(range(1, SCENE_PROOF_INTERVAL_TICKS))
        assert not loop.commits
    finally:
        engine.scene.properties.pop('injectedEdit', None)
    with pytest.raises(EpisodeSceneChanged):
        loop.close()


@pytest.mark.parametrize('boundary', ['publish', 'until', 'exchange'])
def test_untrusted_episode_boundaries_are_revalidated(boundary):
    from resectionlab.surgical_episode_loop import EpisodeSceneChanged
    from resectionlab.surgical_scene import metadata_scope_open

    engine = coupon(3)

    def mutate(*args):
        assert not metadata_scope_open()
        with loop.scene_scope(exclusive=True):
            assert not metadata_scope_open()
        engine.scene.properties['injectedEdit'] = True

    loop = EpisodeLoop(engine, publish=mutate if boundary == 'publish' else None)
    try:
        with pytest.raises(EpisodeSceneChanged, match='Source scene changed'):
            with loop.scene_scope(exclusive=True):
                if boundary == 'exchange':
                    engine.scene.properties['injectedEdit'] = True
                    loop.set_goal({'slot': 'right', 'kind': 'exchange', 'instrument': 'cusa'})
                else:
                    loop.run(ticks=1, until=mutate if boundary == 'until' else None)
        assert not loop.commits
    finally:
        engine.scene.properties.pop('injectedEdit', None)


def test_scene_error_from_the_reference_tick_is_not_a_control_refusal(monkeypatch):
    from resectionlab.surgical_episode_loop import EpisodeSceneChanged

    engine = coupon(3)
    loop = EpisodeLoop(engine)
    loop.set_goal({'kind': 'activate', 'slot': 'right'})

    def fail(action):
        raise ValueError('Source scene changed; construct a newly versioned scene before cached replay')

    monkeypatch.setattr(engine, 'tick_uncommitted', fail)
    with pytest.raises(EpisodeSceneChanged, match='Source scene changed'):
        loop.step()
    assert not loop.ended


def test_scene_error_during_exchange_install_is_fatal():
    from resectionlab.surgical_episode_loop import EpisodeSceneChanged
    from resectionlab.surgical_scene import _SCENE_CHANGED

    def install(result, action):
        raise ValueError(_SCENE_CHANGED)

    loop = EpisodeLoop(coupon(3), on_commit=install)
    with pytest.raises(EpisodeSceneChanged, match='Source scene changed'):
        with loop.scene_scope(exclusive=True, trusted_callbacks=True):
            loop.set_goal({'slot': 'right', 'kind': 'exchange', 'instrument': 'cusa'})
    with pytest.raises(EpisodeSceneChanged):
        loop.close()


def test_tick_rows_keep_a_window_and_exact_aggregates_without_changing_any_id(monkeypatch):
    """The loop keeps the newest ROWS_WINDOW tick rows; counts, overruns, the largest lag and every tick's cost stay exact
    over the whole episode, and no id or recorded action depends on the window (``episode-rows-unbounded`` keeps all)."""
    from resectionlab import reference_paths, surgical_episode_loop as episode_loop

    def run(window, reference):
        monkeypatch.setattr(episode_loop, 'ROWS_WINDOW', window)
        monkeypatch.setattr(reference_paths, 'use_reference',
                            lambda path: reference and path == episode_loop.ROWS_UNBOUNDED_REFERENCE)
        engine = coupon(3)
        start = len(engine.actions)
        loop = EpisodeLoop(engine)
        shadow, append = [], loop.rows.append
        loop.rows.append = lambda row: (shadow.append(row), append(row))
        goals_episode(loop)
        loop.close()
        return engine, start, loop, shadow

    bounded, start, loop, shadow = run(7, False)
    unbounded, _, full, _ = run(7, True)
    assert full.rows.window is None and len(list(full.rows)) == len(full.rows)
    assert [a for a in bounded.actions[start:]] == [a for a in unbounded.actions[start:]]
    assert [h['stateAfter'] for h in bounded.history] == [h['stateAfter'] for h in unbounded.history]
    assert [c['stateId'] for c in loop.commits] == [c['stateId'] for c in full.commits]
    rows = loop.rows
    assert len(rows) == len(shadow) == len(full.rows) > 7 and len(list(rows)) == 7 and rows.dropped == len(shadow) - 7
    assert rows[-1] is shadow[-1] and rows[len(rows) - 3:] == shadow[-3:] and rows[-7] is shadow[-7]
    with pytest.raises(IndexError):
        rows[len(rows) - 8]
    with pytest.raises(IndexError):
        rows[0:]
    report = loop.report()
    ms = [row['ms'] for row in shadow]
    assert report['ticks'] == len(shadow) and report['overruns'] == sum(row['overrun'] for row in shadow)
    assert report['tickMs'] == {'p50': float(np.percentile(ms, 50)), 'p95': float(np.percentile(ms, 95)), 'max': max(ms)}
    assert rows.behind_max == max(row['behindTicks'] for row in shadow)
    assert report['behindTicks'] == shadow[-1]['behindTicks']



@pytest.mark.parametrize('reference', [False, True])
def test_a_held_cut_continues_through_the_aspiration_dwell(monkeypatch, reference):
    """A held cut (``move`` or ``steer`` with ``apply``, or an ``apply``) whose control waits on tissue it is still
    aspirating (``TISSUE_ASPIRATION_IN_PROGRESS``) keeps its goal; any other partial, and the dwell of a goal that does
    not apply, ends it. The reference path ``episode-dwell-ends-goal`` ends it on the dwell too. (The integration on the
    real start: test_surgical_episode_tool_matrix.test_real_held_cut_advances_after_a_switched_off_press.)"""
    from resectionlab import reference_paths
    from resectionlab import surgical_episode_loop as episode
    real = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference',
                        lambda name: (reference and name == episode.DWELL_ENDS_GOAL_REFERENCE) or real(name))
    dwell = 'TISSUE_ASPIRATION_IN_PROGRESS: the tip waits'

    def goal(**fields):
        return episode.Goal(validate_goal({'slot': 'right', **fields}), 40)
    held = [goal(kind='move', pose=pose([0., 0., 0.]), apply=True), goal(kind='apply'),
            goal(kind='steer', velocityMmPerSecond=[0., 0., -1.], apply=True)]
    for g in held:
        assert episode._continues(g, dwell) is (not reference)
        assert not episode._continues(g, 'TUBE_CONTACT_LIMIT: depth')
    assert not episode._continues(goal(kind='move', pose=pose([0., 0., 0.])), dwell)
    # A dwell that neither moved the hand nor removed material (tissue ahead the tip cannot take) ends the goal.
    engine = cutter_ready(coupon(3))
    before = episode._progress(engine, ['right'])
    assert not episode._continues(held[0], dwell, before, engine, 'right')
    engine.state['slots']['right']['position'][2] -= .1
    assert episode._continues(held[0], dwell, before, engine, 'right') is (not reference)
