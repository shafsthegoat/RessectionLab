"""Order of input and the grasp and extraction routes of the persistent revision-3 episode.

D2 of the Sandbox milestone: a hand's discrete inputs (activate, deactivate, hold, grasp, release, extract, exchange,
place, withdraw) are applied in mailbox order and each is acknowledged; only a stale pose target nobody sampled is
coalesced by a newer one. D1: ``grasp`` (a one-tick checkpointed control) and ``extract`` (its own recorded action) run
live, are recorded with their goal rows and replay cold to the same commit ids; a pause keeps a grasping hand's hold.

The generated thermal coupon (scripts/qualify_bipolar_thermal.py: brain, a 50-cell tumour on its surface at
z 12-13 mm, three vessel stubs) with the CUSA and suction-traction profiles, as in test_surgical_episode_pause_reset.
"""
import copy

import pytest

from resectionlab import reference_paths
from resectionlab.surgical_episode_loop import EpisodeLoop

from test_surgical_episode_bridge import Q, replay_from, wait_for
from test_surgical_episode_pause_reset import CUT, Writer, cutter, engine_of, pose  # noqa: F401 - fixture

TUMOUR_ABOVE = pose(11., 10., -5.)
TUMOUR_SURFACE = pose(11., 10., 11.5)     # the tumour's lower face is z = 11.5 mm (the inactive jaws stop at 11.0)
INTO_TUMOUR = pose(11., 10., 12.)
EXIT = pose(11., 10., -4.)                # beyond the occupied anatomy's bounding box (z < 3 after the shift)
JAWS_CLOSED = {'jawOpeningMm': 0.}
# The closing stroke: the jaws close while the hand advances onto the tumour, at the declared speed caps; it ends at the
# first tick on which the hand holds.
GRASP = {'kind': 'grasp', 'slot': 'left', 'pose': INTO_TUMOUR, 'speedMmPerSecond': 2., 'parameters': JAWS_CLOSED}


def effects(writer):
    return [{'revision': event['revision'], **row} for event in writer.events('inputEffects') for row in event['effects']]


def effect_rows(writer, seq):
    return [row for row in effects(writer) if row['inputSeq'] == seq]


def first_revision(writer, seq):
    return min(row['revision'] for row in effect_rows(writer, seq) if row['revision'] is not None)


def run_to_rest(writer, goals):
    """Post each goal once the hand is idle; returns their sequences."""
    runner, seqs = writer.runner, []
    for goal in goals:
        wait_for(lambda: runner.loop is not None and not runner.loop.goals, 30)
        seqs.append(runner.post('setGoal', goal=goal))
        wait_for(lambda: writer.events('goal', setSeq=seqs[-1]), 30)
    wait_for(lambda: not runner.loop.goals, 30)
    return seqs


# --- D2: order of input ---------------------------------------------------------------------------------------------
def test_a_burst_applies_every_discrete_input_in_order_and_only_a_stale_move_is_superseded(cutter):
    open_session, child = cutter
    session, identity = open_session('s')
    reply = child(session, identity)
    start = engine_of(session, identity).fork()
    writer = Writer(session, identity, reply, episode='episode-burst').start()
    runner = writer.runner
    run_to_rest(writer, [{'kind': 'exchange', 'slot': 'right', 'instrument': 'cusa'},
                         {'kind': 'place', 'slot': 'right', 'pose': pose(5., 6., -5.)},
                         {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., 10.), 'speedMmPerSecond': 10.}])
    # One mailbox batch, no tick in between: the writer takes all five before its next tick.
    burst = [{'kind': 'activate', 'slot': 'right', 'parameters': CUT},
             {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., 10.5)},
             {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., 11.)},
             {'kind': 'deactivate', 'slot': 'right'},
             {'kind': 'exchange', 'slot': 'right', 'instrument': 'frazier_suction'}]
    with runner._cond:   # the mailbox lock (re-entrant): the writer drains the five together
        seqs = [runner.post('setGoal', goal=goal) for goal in burst]
    activate, stale, move, deactivate, exchange = seqs
    wait_for(lambda: writer.events('goal', setSeq=exchange), 30)
    # Every input has its disposition row.
    for seq in seqs:
        assert effect_rows(writer, seq), (seq, effects(writer)[-12:])
    # Only the stale pose target is superseded, before any tick sampled it.
    assert [row['status'] for row in effect_rows(writer, stale)] == ['superseded']
    assert effect_rows(writer, stale)[0]['noEffectReason'] == 'REPLACED_BEFORE_TICK'
    for seq in (activate, move, deactivate):
        assert all(row['status'] in ('accepted', 'partial') for row in effect_rows(writer, seq)), effect_rows(writer, seq)
    # Applied in mailbox order: activate's tick, then the move's first tick, then deactivate's tick, then the exchange
    # (refused by the engine for a hand still inside: it is acknowledged with the engine's reason, never dropped).
    assert first_revision(writer, activate) < first_revision(writer, move) < first_revision(writer, deactivate)
    exchanged = writer.events('goal', setSeq=exchange)[0]
    assert exchanged['goal'] == 'exchange' and exchanged['status'] == 'rejected'
    assert exchanged['reason'].startswith('WITHDRAW_BEFORE_EXCHANGE') and exchanged['revision'] >= first_revision(writer, deactivate)
    assert [row['status'] for row in effect_rows(writer, exchange)] == ['rejected']
    statuses = {seq: writer.events('goal', setSeq=seq)[0]['status'] for seq in (activate, stale, move, deactivate)}
    # (the active CUSA's move into the coupon may end partial at its cutting dwell, with the engine's reason)
    assert statuses == {activate: 'done', stale: 'replaced', move: statuses[move], deactivate: 'done'}, statuses
    assert statuses[move] in ('done', 'partial')
    assert not runner.loop.engine.state['slots']['right']['active']
    runner.post('stopEpisode')
    writer.finish()
    committed = engine_of(session, identity)
    operations = [action['operation'] for action in committed.actions[len(start.actions):]]
    assert 'exchange' in operations and operations.count('quanta') >= 3
    # The burst's ticks replay cold to every checkpoint id.
    assert replay_from(start, committed.actions[len(start.actions):],
                       committed.history[len(start.history):]) == committed.state_id


def burst_loop(engine, goals):
    loop = EpisodeLoop(engine)
    for index, goal in enumerate(goals, 1):
        loop.set_goal(goal, index)
    return loop


def test_unsampled_goals_wait_their_turn_and_the_reference_path_restores_replacement(monkeypatch):
    from test_surgical_episode_tool_matrix import _generated_start
    engine = _generated_start()[0].fork()
    place = {'kind': 'place', 'slot': 'right', 'pose': pose(5., 6., -5.)}
    goals = [place, {'kind': 'activate', 'slot': 'right'},
             {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., -4.)},
             {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., 1.]},
             {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., -3.)},
             {'kind': 'deactivate', 'slot': 'right'}]
    loop = burst_loop(engine.fork(), goals)
    # The place runs; activate, the newest pose target and deactivate wait; two stale pose targets were coalesced.
    assert [g.input_seq for g in loop.ended] == [3, 4] and all(g.status == 'replaced' for g in loop.ended)
    assert loop.goals['right'].input_seq == 1 and [g.input_seq for g in loop.queued['right']] == [2, 5, 6]
    assert loop.run(until=lambda: not loop.goals, ticks=200) == 'until'
    # In order: the place, the activate, one tick of the pose target (which then gives way), the deactivate.
    assert [(g.input_seq, g.status) for g in loop.ended[2:]] == [(1, 'done'), (2, 'done'), (5, 'replaced'), (6, 'done')]
    assert loop.ended[4].sampled == 1 and not loop.engine.state['slots']['right']['active']
    # A withdraw is a transition: an input behind it waits until the hand is out.
    loop = burst_loop(loop.engine, [{'kind': 'withdraw', 'slot': 'right'},
                                    {'kind': 'exchange', 'slot': 'right', 'instrument': 'irrigation'}])
    assert loop.run(until=lambda: not loop.goals, ticks=400) == 'until'
    assert loop.ended[-1].status == 'done' and loop.between[-1]['outcome']['status'] == 'accepted'
    assert loop.engine.state['slots']['right']['instrument'] == 'irrigation'
    # A cancel ends the running goal and every goal waiting behind it.
    loop = burst_loop(engine.fork(), goals)
    assert loop.cancel_goal('right', 99).input_seq == 1
    assert not loop.goals and not loop.queued and [g.status for g in loop.ended[-4:]] == ['cancelled'] * 4
    # The reference path: each newer goal replaces the unsampled one (the activate is lost).
    real = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == 'episode-goal-replace' or real(name))
    loop = burst_loop(engine.fork(), goals)
    assert loop.goals['right'].input_seq == 6 and not loop.queued
    assert [g.input_seq for g in loop.ended] == [1, 2, 3, 4, 5]


# --- D1: grasp and extraction ---------------------------------------------------------------------------------------
def forceps_coupon():
    """The revised-tool coupon of test_surgical_revised_tools (one tumour cell at (8, 8, 10), declared without
    attachments, distant anatomy at z 5 and 15) under stepping revision 3. The thermal coupon declares no
    ``attachments``: moving a fragment held there is refused MISSING_ATTACHMENT_PROPERTIES."""
    from test_surgical_revised_tools import accepted, coupon
    engine = coupon(obstacles=((20, 20, 5), (20, 20, 15)))
    accepted(engine, 'configure', clockRevision=1, duration=.1)
    accepted(engine, 'configure', steppingRevision=3, worldClockHz=40, duration=.1)
    return engine


def at(z):
    return {'position': [8., 8., z], 'quaternion': Q}


def test_grasp_and_extract_run_live_in_order_and_replay_cold():
    start = forceps_coupon()
    engine = start.fork()
    loop = EpisodeLoop(engine, report_control_effects=True)
    script = [{'kind': 'exchange', 'slot': 'left', 'instrument': 'tumor_forceps'},
              {'kind': 'place', 'slot': 'left', 'pose': at(5.)},
              {'kind': 'move', 'slot': 'left', 'pose': at(9.8), 'speedMmPerSecond': 10.},
              {'kind': 'grasp', 'slot': 'left', 'pose': at(10.), 'speedMmPerSecond': 2., 'parameters': JAWS_CLOSED},
              {'kind': 'extract', 'slot': 'left'},
              {'kind': 'move', 'slot': 'left', 'pose': at(3.8), 'speedMmPerSecond': 10.},
              {'kind': 'extract', 'slot': 'left'},
              {'kind': 'withdraw', 'slot': 'left'}]
    for index, goal in enumerate(script, 1):   # each to its end, as a user waits for the hand
        loop.set_goal(goal, index)
        assert loop.run(until=lambda: not loop.goals, ticks=600) == 'until'
    loop.close()
    runs = {entry['goal'].input_seq: entry['outcome'] for entry in loop.between}
    ended = {goal.input_seq: goal for goal in loop.ended}
    assert runs[1]['status'] == 'accepted'
    # The inactive jaws stop short of the cell centre (done or partial at contact, by the speed's substeps); the
    # closing stroke takes the fragment and ends at the first holding tick.
    assert ended[3].status in ('done', 'partial')
    assert ended[4].goal['kind'] == 'grasp' and ended[4].status == 'done' and ended[4].ticks >= 1
    # Extraction inside the field is refused by the law; after the checked move out it detaches the fragment.
    assert runs[5]['status'] == 'rejected' and runs[5]['reason'] == 'MOVE_FRAGMENT_THROUGH_EXIT_BEFORE_EXTRACTION'
    assert ended[6].status == 'done'
    assert runs[7]['status'] == 'accepted' and 'left' not in engine.state['holds']
    assert [event['cells'] for event in runs[7]['events'] if event['kind'] == 'detached_extraction'] == [1]
    assert engine.state['evacuatedForcepsMm3'] == 1. and len(engine.state['removed']) == 1
    assert ended[8].status == 'done' and not engine.state['slots']['left']['inserted']
    # Recorded: every grasp tick is a checkpoint of its own with the goal's row; the extraction is its own action.
    new = engine.history[len(start.history):]
    grasps = [h for h in new if h['action']['operation'] == 'quanta'
              and h['action']['controls'][0][0]['operation'] == 'grasp']
    assert len(grasps) == ended[4].ticks and all(len(h['action']['controls']) == 1 for h in grasps)
    assert grasps[0]['goalRows'][0][1:4] == ['left', 'grasp', 4]
    extraction = [h for h in new if h['action']['operation'] == 'extract']
    assert len(extraction) == 1 and extraction[0]['goalRows'] == [[0, 'left', 'extract', 7, {}]]
    # Cold replay of the recorded actions reproduces every commit id.
    assert replay_from(start.fork(), engine.actions[len(start.actions):], new) == engine.state_id
    assert start.replay(engine.actions).state_id == engine.state_id


@pytest.mark.parametrize('instrument,kind,reason', [
    ('cusa', 'grasp', 'UNSUPPORTED_OPERATION_FOR_TOOL'),
    ('cusa', 'extract', 'UNSUPPORTED_EXTRACTION'),
    ('tumor_forceps', 'extract', 'GRASP_BEFORE_EXTRACTION'),
    ('brain_retractor', 'grasp', 'UNSUPPORTED_OPERATION_FOR_TOOL')])
def test_grasp_and_extract_are_refused_with_the_engines_reason(instrument, kind, reason):
    from test_surgical_episode_tool_matrix import _generated_start
    engine = _generated_start()[0].fork()
    loop = EpisodeLoop(engine, report_control_effects=True)
    for index, goal in enumerate([{'kind': 'exchange', 'slot': 'left', 'instrument': instrument},
                                  {'kind': 'place', 'slot': 'left', 'pose': TUMOUR_ABOVE},
                                  {'kind': kind, 'slot': 'left', 'parameters': JAWS_CLOSED}], 1):
        loop.set_goal(goal, index)
        assert loop.run(until=lambda: not loop.goals, ticks=100) == 'until'
    if kind == 'grasp':
        refused = next(g for g in loop.ended if g.input_seq == 3)
        assert refused.status == 'refused' and reason in refused.reason
        assert any(row['effects'].get('left', {}).get('status') == 'refused' for row in loop.rows)
    else:
        outcome = loop.between[-1]['outcome']
        assert loop.between[-1]['goal'].input_seq == 3 and outcome['status'] == 'rejected'
        assert reason in outcome['reason']
    assert 'left' not in engine.state['holds']


def test_a_pause_keeps_the_grasp_and_release_ends_it(cutter):
    open_session, child = cutter
    session, identity = open_session('s')
    reply = child(session, identity)
    start = engine_of(session, identity).fork()
    writer = Writer(session, identity, reply, episode='episode-grasp-pause').start()
    runner = writer.runner
    seqs = run_to_rest(writer, [{'kind': 'exchange', 'slot': 'left', 'instrument': 'tumor_forceps'},
                                {'kind': 'place', 'slot': 'left', 'pose': TUMOUR_ABOVE},
                                {'kind': 'move', 'slot': 'left', 'pose': TUMOUR_SURFACE, 'speedMmPerSecond': 10.},
                                GRASP])
    assert writer.events('goal', setSeq=seqs[-1])[0]['status'] == 'done'
    held = copy.deepcopy(runner.loop.engine.state['holds']['left'])
    assert len(held['cells']) == 50
    runner.post('pauseEpisode')
    wait_for(lambda: writer.events('paused'), 30)
    assert writer.events('paused')[0]['deactivated'] == []
    assert runner.loop.engine.state['holds']['left']['cells'] == held['cells']
    runner.post('resumeEpisode')
    wait_for(lambda: writer.events('resumed'), 30)
    release = run_to_rest(writer, [{'kind': 'release', 'slot': 'left'}])[0]
    assert writer.events('goal', setSeq=release)[0]['status'] == 'done'
    assert 'left' not in runner.loop.engine.state['holds'] and not runner.loop.engine.state['slots']['left']['active']
    runner.post('stopEpisode')
    writer.finish()
    committed = engine_of(session, identity)
    assert replay_from(start, committed.actions[len(start.actions):],
                       committed.history[len(start.history):]) == committed.state_id
