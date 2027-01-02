"""The Sandbox episode on the resident native world (physics_episode.NativeEpisodeRunner).

Generated scenes only (the thermal coupon of test_surgical_episode_bridge) plus, when its local package exists, the real
prepared Sandbox start (tests/sandbox_start.py). Skipped without the extension (``python -m resectionlab.build_physics_native``).
"""
import json
import threading
import time
import weakref
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_clearance, physics_world
from resectionlab import surgical_state_stream as stream
from resectionlab.desktop_bridge import BridgeSession
from resectionlab.surgical_episode_loop import EpisodeLoop
from resectionlab.surgical_live_loop import EpisodeConsumer, EpisodeRunner

from sandbox_start import SANDBOX_START
from test_surgical_episode_bridge import HEAT, Q, request, start, thermal, wait_for  # noqa: F401 - thermal is a fixture

pytestmark = pytest.mark.skipif(not physics_world.available(), reason='native physics world not built')
needs_real_start = pytest.mark.skipif(not SANDBOX_START.exists(), reason='real prepared package absent (optional local data)')

from resectionlab.physics_episode import NativeEpisodeRunner, NativeFields, _Publication  # noqa: E402


def pose(x, y, z):
    return {'position': [x, y, z], 'quaternion': Q}


@pytest.fixture(autouse=True)
def _stop_runners():
    """A failing test must not leave a runner's threads behind (they would keep the process alive)."""
    runners.clear()
    yield
    for runner in runners:
        runner.stop('test over')
        runner.wait_finished(10)


runners = []


def run_native(session, identity, reply, episode='native-a', real_time=True, frames=None):
    runner = NativeEpisodeRunner(episode, real_time=real_time)
    runners.append(runner)
    thread, events, out = start(runner, session, identity, reply, frames=frames)
    wait_for(lambda: any(e['kind'] == 'started' for e in events) or 'error' in out)
    assert 'error' not in out, out.get('error')
    return runner, thread, events, out


def poses_of(frames):
    out = []
    for kind, data in frames:
        if kind == stream.POSE:
            header = stream.parse_header(data)
            out.append((header, stream.decode_pose(data[header[1]:])))
    return out


def committed_id(session, identity):
    return session.surgical_sessions[identity][1].state_id


def test_the_sandbox_asks_for_the_native_world_unless_python_is_selected(monkeypatch):
    from resectionlab import physics_episode
    monkeypatch.delenv(physics_episode.SELECTOR, raising=False)
    monkeypatch.setattr(physics_world, 'available', lambda: False)      # a missing build does not change the choice
    assert physics_episode.selected() is True
    monkeypatch.setenv(physics_episode.SELECTOR, 'native')
    assert physics_episode.selected() is True
    monkeypatch.setenv(physics_episode.SELECTOR, 'python')
    assert physics_episode.selected() is False


def test_started_carries_every_key_the_python_episode_sends_but_the_material_wall(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    python = EpisodeRunner('episode-p', real_time=False)
    thread, python_events, out = start(python, session, identity, reply)
    wait_for(lambda: any(e['kind'] == 'started' for e in python_events))
    python.post('stopEpisode')
    thread.join(60)
    session2, identity2 = open_session('s2')
    reply2 = child(session2)
    runner, thread2, events, out2 = run_native(session2, identity2, reply2)
    runner.post('stopEpisode')
    thread2.join(30)
    py_started = next(e for e in python_events if e['kind'] == 'started')
    native_started = next(e for e in events if e['kind'] == 'started')
    # Deliberately omitted: the material wall (and the coherent cortex that rides with it) are fields the native world
    # does not publish yet. Added: which engine ran and the build it ran on.
    assert set(py_started) - set(native_started) <= {'materialBoundary', 'coherentCortex'}
    assert set(native_started) - set(py_started) == {'engine', 'nativeBuild', 'nativeWorld', 'preparationMs',
                                                       'continuesWorld', 'keptStart', 'startTimings'}
    world = native_started['nativeWorld']
    assert world['bodySoftRevision'] == 1
    assert world['inputAdmissionRevision'] == 2
    assert world['contactParameters'] == {}  # thermal fixture has no material grid
    assert world['sheetRevision'] == 1
    assert world['schema'] == 'resectionlab.native-world-display.v1' and 'rigidBodies' in world['fields']
    assert world['gravityRasUnit'] is None or abs(np.linalg.norm(world['gravityRasUnit']) - 1) < 1e-12
    assert native_started['engine'] == 'native' and native_started['nativeBuild']['binarySha256']
    assert native_started['continuesWorld'] is False
    for key in ('rateHz', 'catchUp', 'checkpointPeriodSeconds', 'inputEffects', 'fieldRecords', 'slots', 'stateId',
                'position', 'loop', 'pollEpisodeFence'):
        assert native_started[key] == py_started[key], key
    assert native_started['instruments'] == py_started['instruments'] and native_started['inputEffects'] is True


def test_goals_give_pose_frames_equal_to_the_native_hands_in_mailbox_order_and_the_python_endpoint_is_unchanged(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    before = committed_id(session, identity)
    tools = list(next(iter([session.surgical_sessions[identity][1].tools])))
    frames = []
    runner, thread, events, out = run_native(session, identity, reply, frames=frames)
    seqs = {}

    def goal(name, **fields):
        seqs[name] = runner.post('setGoal', goal=fields)
        assert isinstance(seqs[name], int)

    def ended(name):
        return any(e['kind'] == 'goal' and e['setSeq'] == seqs[name] for e in events)
    goal('exchange', kind='exchange', slot='right', instrument=tools[-1])
    wait_for(lambda: ended('exchange'))
    goal('place', kind='place', slot='right', pose=pose(11., 10., -5.), parameters=HEAT)
    wait_for(lambda: ended('place'))
    goal('move', kind='move', slot='right', pose=pose(11., 10., 2.), speedMmPerSecond=8.)
    wait_for(lambda: ended('move'), 30)
    goal('activate', kind='activate', slot='right', parameters=HEAT)
    wait_for(lambda: ended('activate'))
    goal('steer', kind='steer', slot='left', velocityMmPerSecond=[0., 0., 2.])
    wait_for(lambda: runner._runner.frame()['hands'][0]['position'][2] > 0.5)
    runner.post('cancelGoal', slot='left')
    goal('withdraw', kind='withdraw', slot='right')
    wait_for(lambda: ended('withdraw'))
    final = runner._runner.frame()
    assert final['hands'][1]['position'][2] < -40. and not final['hands'][1]['inserted']   # withdrawn 50 mm back
    runner.post('stopEpisode', reason='Done.')
    thread.join(30)
    summary = out['summary']
    assert summary['engine'] == 'native' and summary['status'] == 'stopped' and summary['reason'] == 'Done.'
    # One POSE per published tick, seq = the tick revision, never behind it; decoded poses are the native hands.
    decoded = poses_of(frames)
    revisions = [header[3] for header, _ in decoded]
    assert revisions == sorted(set(revisions)) and revisions[0] >= 1
    assert summary['poses'] == len(decoded) and revisions[-1] <= summary['ticks']
    # The last POSE is the hands of the last tick it was built from (the tick after it can only differ by what the
    # idle hands do, which is nothing).
    last = decoded[-1][1]
    for hand in final['hands']:
        assert last['slots'][hand['slot']]['position'] == hand['position']
        assert last['slots'][hand['slot']]['quaternion'] == hand['quaternion']
        assert last['slots'][hand['slot']]['instrument'] == hand['instrument']
        assert last['slots'][hand['slot']]['inserted'] == hand['inserted'] and last['slots'][hand['slot']]['active'] == hand['active']
    # Goal events and effect rows arrive in mailbox order with the stream's sequences.
    goals = [e for e in events if e['kind'] == 'goal']
    by_goal = {e['goal']: e for e in goals if e['status'] in ('done', 'partial')}
    assert [by_goal[name]['setSeq'] for name in ('exchange', 'place', 'move', 'activate', 'withdraw') if name in by_goal] \
        == sorted(seqs[name] for name in ('exchange', 'place', 'move', 'activate', 'withdraw') if name in by_goal)
    cancelled = [e for e in goals if e['status'] == 'cancelled']
    assert cancelled and cancelled[0]['setSeq'] == seqs['steer'] and cancelled[0]['inputSeq'] > seqs['steer']
    effects = [row for e in events if e['kind'] == 'inputEffects' for row in e['effects']]
    assert {row['inputSeq'] for row in effects} >= {seqs['place'], seqs['move'], seqs['exchange']}
    assert all(e['revision'] is None or e['revision'] > 0 for e in events if e['kind'] == 'inputEffects')
    # The committed Python practice endpoint is exactly as it was.
    assert committed_id(session, identity) == before == summary['stateId'] and summary['commits'] == 0
    assert summary['position'] == summary['startPosition'] and summary['installedStateId'] is None


def test_every_input_kind_ends_in_one_outcome_under_its_own_sequence(thermal):
    """No input is lost or unexplained: every goal kind, a cancel with and without a goal, an input while paused and one
    in the same tick as the stop a Reset sends, each reported under the sequence ``post`` returned."""
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    tool = list(session.surgical_sessions[identity][1].tools)[-1]
    goals, cancels = {}, {}

    def rows(seq):
        return [r for e in events if e['kind'] == 'inputEffects' for r in e['effects'] if r['inputSeq'] == seq]

    def ends(seq):
        return [e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq]

    def goal(kind, slot, wait=True, **fields):
        seq = runner.post('setGoal', goal={'kind': kind, 'slot': slot, **fields})
        goals[seq] = kind
        if wait:
            wait_for(lambda: ends(seq) and rows(seq), 30)
        return seq

    def cancel(slot):
        seq = runner.post('cancelGoal', slot=slot)
        wait_for(lambda: rows(seq))
        return rows(seq)[0]

    goal('exchange', 'right', instrument=tool)
    goal('place', 'right', pose=pose(11., 10., -5.), parameters=HEAT)
    goal('move', 'right', pose=pose(11., 10., 0.), speedMmPerSecond=15.)
    inserted = goal('apply', 'right', seconds=.1, parameters=HEAT)
    goal('activate', 'right', parameters=HEAT)
    goal('deactivate', 'right')
    refused = [goal(kind, 'left') for kind in ('hold', 'grasp', 'release', 'extract', 'letGo')]
    steer = goal('steer', 'left', wait=False, velocityMmPerSecond=[0., 0., 2.])
    wait_for(lambda: rows(steer))
    ended = cancel('left')
    assert ended['status'] == 'cancelled' and ended['setSeq'] == steer
    assert cancel('left')['noEffectReason'] == 'NO_GOAL_TO_CANCEL'
    goal('withdraw', 'right')
    withdrawn = goal('apply', 'right', seconds=.1, parameters=HEAT)
    # A tool in the field with no native law says so; a withdrawn one says it is withdrawn, not that it has no law.
    assert {r.get('noEffectReason') for r in rows(withdrawn)} == {'TOOL_NOT_INSERTED'}, rows(withdrawn)
    assert 'NOT_YET_NATIVE' in {r.get('noEffectReason') for r in rows(inserted)}, rows(inserted)
    paused = runner.post('pauseEpisode')
    wait_for(lambda: any(e['kind'] == 'paused' and e['inputSeq'] == paused for e in events))
    held = goal('steer', 'left', velocityMmPerSecond=[0., 0., 2.])
    assert [e['reason'] for e in ends(held)] == [rows(held)[0]['noEffectReason']] == ['EPISODE_PAUSED']
    resumed = runner.post('resumeEpisode')
    wait_for(lambda: any(e['kind'] == 'resumed' and e['inputSeq'] == resumed for e in events))
    last = goal('steer', 'left', wait=False, velocityMmPerSecond=[0., 0., 2.])
    runner.stop('reset')
    assert runner.post('setGoal', goal={'kind': 'withdraw', 'slot': 'left'}) is False      # refused, nothing to report
    thread.join(30)
    for seq, kind in goals.items():
        assert len(ends(seq)) == 1 and rows(seq), (kind, ends(seq), rows(seq))
        assert ends(seq)[0]['status'] in ('done', 'refused', 'cancelled') and ends(seq)[0]['goal'] == kind, ends(seq)
    assert all(ends(seq)[0]['status'] == 'refused' and ends(seq)[0]['reason'] for seq in refused)
    assert (ends(last)[0]['status'], ends(last)[0]['reason']) == ('cancelled', 'reset')


def test_a_press_whose_check_fails_still_ends_in_one_refused_outcome_that_names_the_failure(thermal, monkeypatch):
    open_session, child = thermal
    session, identity = open_session('s')
    runner, thread, events, out = run_native(session, identity, child(session))
    admitted, asked = [], []

    def broken(*args, **kwargs):
        asked.append(list(admitted))
        raise KeyError('no solid')

    monkeypatch.setattr('resectionlab.physics_clearance.choose_stroke_native', broken)
    seq = runner.post('setGoal', admitted=admitted.append,
                      goal={'kind': 'move', 'slot': 'right', 'stroke': 'touch', 'apply': True, 'speedMmPerSecond': 15.})
    assert admitted == [seq] and asked == [[seq]]      # the sequence is known before the press is checked
    ends = lambda: [e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq]  # noqa: E731
    wait_for(lambda: ends() and any(e['kind'] == 'stroke' and e['inputSeq'] == seq for e in events), 30)
    answer, = [e['answer'] for e in events if e['kind'] == 'stroke' and e['inputSeq'] == seq]
    assert answer['status'] == 'refused' and answer['reason'] == 'the engine could not check the stroke'
    assert answer['clearance']['error'] == "KeyError: 'no solid'"
    runner.stop('done')
    thread.join(30)
    assert [(e['status'], e['reason']) for e in ends()] == [('refused', 'NO_CLEAR_STROKE: the engine could not check the stroke')]


def test_a_working_space_measure_that_fails_names_the_exception_in_its_answer(thermal, monkeypatch):
    open_session, child = thermal
    session, identity = open_session('s')
    runner, thread, events, out = run_native(session, identity, child(session))

    def broken(*args, **kwargs):
        raise ValueError('stale extension')

    monkeypatch.setattr('resectionlab.physics_clearance.surgical_freedom', broken)
    wait_for(lambda: runner.working_site(None, (11., 10., 0.), None, 'right', 0., touching=True) is not None, 30)
    found = runner.working_site(None, (11., 10., 0.), None, 'right', 0., touching={'freedomAxis': (0., 0., 1.)})
    assert found['freedom'] == found['freedomTouchFree'] == {'defined': False, 'notMeasured': 'failed'}
    assert found['clearance']['spaceError'] == 'ValueError: stale extension' and 'error' not in found


def test_a_control_the_native_world_cannot_run_is_an_honest_not_yet_native_outcome(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    seq = runner.post('setGoal', goal={'kind': 'hold', 'slot': 'left', 'parameters': {}})
    wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events))
    runner.post('stopEpisode')
    thread.join(30)
    refused = next(e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq)
    assert refused['status'] == 'refused' and refused['reason'] == 'NOT_YET_NATIVE'
    rows = [row for e in events if e['kind'] == 'inputEffects' for row in e['effects'] if row['inputSeq'] == seq]
    assert rows and rows[0]['status'] == 'rejected' and rows[0]['noEffectReason'] == 'NOT_YET_NATIVE'


def test_an_apply_with_no_tissue_physics_is_an_honest_no_effect_not_a_silent_one(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11., 10., -5.)})
    seq = runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'seconds': .2, 'parameters': HEAT})
    wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events))
    runner.post('stopEpisode')
    thread.join(30)
    rows = [row for e in events if e['kind'] == 'inputEffects' for row in e['effects'] if row['inputSeq'] == seq]
    assert rows and rows[0]['operation'] == 'apply' and rows[0]['noEffectReason'] == 'NOT_YET_NATIVE'
    assert rows[0]['removedSubSamples'] == 0 and rows[0]['removedCells'] == 0


@pytest.mark.parametrize('initial', [1, 2, 3])
def test_a_later_episode_of_the_same_practice_continues_the_world_and_a_reset_starts_fresh(thermal, monkeypatch, initial):
    from resectionlab import physics_episode
    monkeypatch.setenv(physics_episode.BODY_SOFT_ENV, str(initial))
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session, steppingRevision=3, worldClockHz=40, retainBaseline=True)
    runner, thread, events, out = run_native(session, identity, reply, episode='native-1')
    start_hands = runner._runner.frame()['hands']
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11., 10., -5.)})
    wait_for(lambda: runner._runner.frame()['hands'][1]['position'][0] == 11.)
    runner.post('stopEpisode')
    thread.join(30)
    assert out['summary']['continuedWorld'] is False
    # Leaving the Sandbox ends the episode; the next one of the same practice episode continues where the hands were,
    # and the committed Python endpoint is the one it started from.
    monkeypatch.setenv(physics_episode.BODY_SOFT_ENV, '1')
    again, thread2, events2, out2 = run_native(session, identity, reply, episode='native-2')
    resumed = next(e for e in events2 if e['kind'] == 'started')
    assert resumed['continuesWorld'] is True
    assert resumed['nativeWorld']['bodySoftRevision'] == initial
    assert again._runner.frame()['hands'][1]['position'][0] == 11. and again._runner.frame()['worldTicks'] >= 1
    again.post('stopEpisode')
    thread2.join(30)
    assert out2['summary']['continuedWorld'] is True and committed_id(session, identity) == reply['view']['stateId']
    # A Reset is a new practice episode (a new episode id): a fresh world from the prepared start.
    after = request(session, 'surgicalRehearsal', caseHash=identity, command='resetPractice',
                    expectedEpisodeId=reply['branchId'], practiceHistory='selected')
    third, thread3, events3, out3 = run_native(session, identity, after, episode='native-3')
    fresh = next(e for e in events3 if e['kind'] == 'started')
    assert fresh['continuesWorld'] is False
    assert fresh['nativeWorld']['bodySoftRevision'] == 1
    assert third._runner.frame()['hands'][1]['position'] == start_hands[1]['position']
    third.post('stopEpisode')
    thread3.join(30)


def test_reset_rebuilds_the_scene_if_the_closing_edge_changes(thermal, monkeypatch):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session, steppingRevision=3, worldClockHz=40, retainBaseline=True)
    for i, (revision, kept) in enumerate([('1', False), ('2', False), ('2', True), ('1', False)]):
        if i:
            reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resetPractice',
                            expectedEpisodeId=reply['branchId'], practiceHistory='selected')
        monkeypatch.setenv('RESECTIONLAB_NATIVE_CLOSING_EDGE', revision)
        runner, thread, events, _ = run_native(session, identity, reply, episode=f'closing-{i}')
        runner.post('stopEpisode')
        thread.join(30)
        assert next(e for e in events if e['kind'] == 'started')['keptStart'] is kept


def test_ten_resets_restore_the_kept_scene_and_settled_baseline_without_a_rebuild(thermal, monkeypatch):
    """S5: a Reset (stop, ``resetPractice``, a new episode) of the same start keeps the session's native scene and settled
    baseline: no scene build, no settle; the restored world, its baseline bytes and the start hands are those of a rebuild
    (``RESECTIONLAB_REFERENCE_PATHS=episode-rebuild-reset``)."""
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session, steppingRevision=3, worldClockHz=40, retainBaseline=True)
    runner, thread, events, out = run_native(session, identity, reply, episode='native-0')
    first = next(e for e in events if e['kind'] == 'started')
    assert first['keptStart'] is False and set(first['startTimings']) >= {'sceneMs', 'startMs', 'runnerMs'}
    baseline, hands = runner._runner.baseline(), runner._runner.frame()['hands']
    scene = session.native_sandbox_starts[identity]['scene']
    for i in range(10):
        runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11. + i, 10., -5.)})
        wait_for(lambda: runner._runner.frame()['hands'][1]['position'][0] == 11. + i)
        publication = weakref.ref(runner._publication)
        runner.post('stopEpisode')
        thread.join(30)
        # The stopped mailbox can still be inspected. Its publication must
        # release the fork, field snapshots and read-only world immediately.
        assert runner.finished.is_set() and publication() is None, i
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resetPractice',
                        expectedEpisodeId=reply['branchId'], practiceHistory='selected')
        runner, thread, events, out = run_native(session, identity, reply, episode=f'native-{i + 1}')
        started = next(e for e in events if e['kind'] == 'started')
        assert started['keptStart'] is True and started['continuesWorld'] is False, i
        assert session.native_sandbox_starts[identity]['scene'] is scene
        assert runner._runner.baseline() == baseline, i
        assert runner._runner.frame()['hands'][1]['position'] == hands[1]['position'], i
    runner.post('stopEpisode')
    thread.join(30)
    # The rebuilt start (the reference) is the same world.
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'episode-rebuild-reset')
    session2, identity2 = open_session('s2')
    reply2 = child(session2, steppingRevision=3, worldClockHz=40, retainBaseline=True)
    rebuilt, thread2, events2, out2 = run_native(session2, identity2, reply2, episode='native-r')
    assert next(e for e in events2 if e['kind'] == 'started')['keptStart'] is False
    assert rebuilt._runner.baseline() == baseline
    rebuilt.post('stopEpisode')
    thread2.join(30)


def test_pause_freezes_simulated_time_refuses_goals_and_resume_owes_no_catch_up(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    frames = []
    runner, thread, events, out = run_native(session, identity, reply, frames=frames)
    moving = runner.post('setGoal', goal={'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [0., 0., 3.]})
    wait_for(lambda: runner._runner.frame()['revision'] >= 6)
    paused_seq = runner.post('pauseEpisode')
    wait_for(lambda: any(e['kind'] == 'paused' for e in events))
    paused = next(e for e in events if e['kind'] == 'paused')
    assert paused['inputSeq'] == paused_seq
    cancelled = [e for e in events if e['kind'] == 'goal' and e['status'] == 'cancelled']
    assert cancelled and cancelled[0]['reason'] == 'EPISODE_PAUSED' and cancelled[0]['setSeq'] == moving
    assert cancelled[0]['inputSeq'] == paused_seq
    ticks = runner._runner.frame()['revision']
    refused = runner.post('setGoal', goal={'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [0., 0., 3.]})
    wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == refused for e in events))
    event = next(e for e in events if e['kind'] == 'goal' and e['setSeq'] == refused)
    assert event['status'] == 'refused' and event['reason'] == 'EPISODE_PAUSED'
    time.sleep(.3)
    assert runner._runner.frame()['revision'] == ticks and runner._runner.paused     # simulated time is frozen
    resumed_seq = runner.post('resumeEpisode')
    wait_for(lambda: any(e['kind'] == 'resumed' for e in events))
    assert next(e for e in events if e['kind'] == 'resumed')['inputSeq'] == resumed_seq
    wait_for(lambda: runner._runner.frame()['revision'] >= ticks + 8)
    runner.post('stopEpisode')
    thread.join(30)
    summary = out['summary']
    assert summary['behindTicksMax'] <= 2 and summary['pausedSeconds'] >= .25     # nothing owed for the paused wall time
    stops = [e for e in events if e['kind'] == 'goal' and e['status'] == 'cancelled']
    assert len(stops) == 1


def test_latency_batches_cover_every_tick_and_every_encoded_frame(thermal, monkeypatch):
    monkeypatch.setenv('RESSECTIONLAB_EPISODE_LATENCY', '1')
    open_session, child = thermal
    session, identity = open_session('s')
    frames = []
    runner, thread, events, out = run_native(session, identity, child(session), frames=frames)
    seq = runner.post('setGoal', goal={'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [0., 0., 3.]})
    wait_for(lambda: any(e['kind'] == 'rate' for e in events))
    runner.post('stopEpisode')
    thread.join(30)
    summary = out['summary']
    batches = [e['nativeLatency'] for e in events if e['kind'] == 'rate'] + [summary['nativeLatency']]
    assert all(set(b['retained']) == {'bases', 'columns', 'bytes'} for b in batches)
    ticks = [tick for batch in batches for tick in batch['ticks']]
    assert [t['revision'] for t in ticks] == list(range(1, summary['ticks'] + 1))
    for tick in ticks:
        assert tick['hands'] >= 0 and tick['publish'] >= 0
        # Heat is timed inside cutting. Admission, reaction and workload
        # counters travel with each tick but do not represent durations.
        assert tick['admissionRevision'] == summary['inputAdmissionRevision']
        assert tick['behindTicks'] >= 0 and tick['admissionBlocked'] in (0, 1)
        assert 0 <= tick['activeWall'] <= tick['endWall']
        assert 0 <= tick.get('thermalMs', 0) <= tick.get('cutting', 0)
        assert sum(tick.get(k, 0.) for k in ('hands', 'publish', 'soft', 'materialGrid', 'contact', 'cutting',
                                             'fluid', 'rigid', 'attach', 'stay', 'grasp', 'readLateMs')) == pytest.approx(tick['tickMs'])
    timing = next(e for e in events if e['kind'] == 'inputTiming' and e['inputSeq'] == seq)
    assert timing['tickEndEpochMs'] == pytest.approx(
        batches[0]['epochMs'] + 1000 * ticks[timing['revision'] - 1]['endWall'], rel=0, abs=.001)
    rows = [r for batch in batches for r in batch['frames']]
    assert sum('poseMs' in r for r in rows) == summary['poses']
    assert sum(r.get('fieldBytes', 0) for r in rows) == sum(len(b) for k, b in frames if k == stream.FIELD)
    assert rows[-1]['final']


def test_stop_ends_with_a_terminal_field_and_end_frame_and_refuses_later_input(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    frames = []
    runner, thread, events, out = run_native(session, identity, reply, frames=frames)
    wait_for(lambda: runner._runner.frame()['revision'] >= 60)
    seq = runner.post('stopEpisode', reason='Leave.')
    assert runner.post('setGoal', goal={'kind': 'withdraw', 'slot': 'left'}) is False
    thread.join(30)
    summary = out['summary']
    kinds = [kind for kind, _ in frames]
    assert kinds[-1] == stream.END and stream.FIELD in kinds
    final = stream.parse_header(frames[-1][1])
    assert final[5] == seq                          # the stop is the newest applied input
    assert summary['reason'] == 'Leave.' and summary['simulatedOverWall'] == pytest.approx(1., abs=.06)


def test_a_save_is_refused_with_a_coded_reason(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    with pytest.raises(ValueError, match='EPISODE_SAVE_NOT_NATIVE'):
        runner.post('saveEpisode', path='/tmp/never-written.ressectionlab')
    runner.post('stopEpisode')
    thread.join(30)


def test_request_view_is_the_committed_static_view_with_the_native_hands(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    frames = []
    runner, thread, events, out = run_native(session, identity, reply, frames=frames)
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11., 10., -5.)})
    wait_for(lambda: poses_of(list(frames)) and poses_of(list(frames))[-1][1]['slots']['right']['position'] == [11., 10., -5.])
    seq = runner.post('requestView', fields=['stateId', 'slots'])
    wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == seq for e in events))
    view = next(e for e in events if e['kind'] == 'view' and e['inputSeq'] == seq)
    assert 'error' not in view and view['view']['stateId'] == f'episode:native-a:{view["revision"]}'
    assert view['view']['slots']['right']['position'] == [11., 10., -5.]
    full = runner.post('requestView')
    wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == full for e in events))
    runner.post('stopEpisode')
    thread.join(30)
    assert committed_id(session, identity) == reply['view']['stateId']


def test_a_tool_taken_up_in_the_episode_is_published_with_its_own_shape(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    committed = session.surgical_sessions[identity][1].fork()
    runner, thread, events, out = run_native(session, identity, reply)

    def right():
        seq = runner.post('requestView', fields=['stateId', 'slots'])
        wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == seq for e in events))
        return next(e for e in events if e['kind'] == 'view' and e['inputSeq'] == seq)['view']['slots']['right']

    before = right()
    tool = next(name for name in ('brain_retractor', 'frazier_suction') if name != before['instrument'])
    exchange = runner.post('setGoal', goal={'kind': 'exchange', 'slot': 'right', 'instrument': tool})
    wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == exchange and e['status'] == 'done' for e in events))
    after = right()
    assert EpisodeLoop(committed).set_goal({'kind': 'exchange', 'slot': 'right', 'instrument': tool})['status'] == 'accepted'
    expected = committed.observe()['slots']['right']
    assert after['instrument'] == tool
    for key in ('contactGeometry', 'cusaTip', 'suctionMouthGeometry'):
        assert after.get(key) == expected.get(key), key
    assert after['contactGeometry'] != before['contactGeometry']
    runner.post('stopEpisode')
    thread.join(30)


def test_an_in_place_reset_restores_the_baseline_hands(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    start_hands = runner._runner.frame()['hands']
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11., 10., -5.)})
    wait_for(lambda: runner._runner.frame()['hands'][1]['position'][0] == 11.)
    runner.reset()
    wait_for(lambda: runner._runner.stats()['resets'] == 1)
    wait_for(lambda: runner._runner.frame()['hands'][1]['position'] == start_hands[1]['position'])
    runner.post('stopEpisode')
    thread.join(30)
    assert out['summary']['stats']['resets'] == 1


def test_a_paused_reset_publishes_a_control_frame_with_the_restored_hands(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    first = runner._runner.frame()['hands'][1]['position']
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11., 10., -5.)})
    wait_for(lambda: runner._runner.frame()['hands'][1]['position'][0] == 11.)
    runner.post('pauseEpisode')
    wait_for(lambda: runner._runner.paused)
    serial = runner._runner.frame()['serial']
    runner.reset()
    wait_for(lambda: runner._runner.frame()['serial'] > serial)
    frame = runner._runner.frame()
    assert frame['control'] and frame['hands'][1]['position'] == first and frame['paused']
    runner.post('stopEpisode')
    thread.join(30)


# --- FIELD frames from the native publication ---------------------------------------------------------------------------
def _publication(native_fields):
    frames = []
    owner = type('Owner', (), {'episode_id': 'e', 'fields': native_fields, '_measure_latency': False})()
    return _Publication(owner, None, None, lambda event: None, lambda kind, data: frames.append((kind, data)), None,
                        None, 0, 40.), frames


def _deliver(consumer, frames):
    revision = None
    for kind, data in frames:
        header = stream.parse_header(data)
        if kind == stream.FIELD:
            revision = consumer.take(data[header[1]:]) or revision
    return revision


def test_native_recording_has_a_replayable_prefix_before_the_runner_stops(tmp_path):
    from resectionlab.physics_episode import _Recording
    from test_physics_world import _hands, _replay, _scene, RATE

    scene = _scene()
    runner = physics_world.module().Runner(scene, _hands(), RATE, real_time=False)
    runner.post(dict(command='setGoal', goal=dict(kind='steer', slot='right', velocityMmPerSecond=[0., 3., 0.])))
    runner.step(7)
    before = runner.snapshot()
    # A boundary read can race the next tick. The logged cancellation has no place in the prior prefix.
    runner.post(dict(command='cancelGoal', slot='right'))
    runner.step(1)
    earlier = SimpleNamespace(revision=7, baseline=runner.baseline, command_log=runner.command_log)
    journal = _Recording(tmp_path, 'prefix', earlier, (1, 2), _hands(), RATE, scene.digest, 4)
    try:
        wait_for(lambda: list(tmp_path.glob('*/recording.partial.json')))
        path = next(tmp_path.glob('*/recording.partial.json'))
        prefix = json.loads(path.read_text())
        assert not (path.parent / 'recording.json').exists()
        assert (path.parent / 'baseline.bin').read_bytes() == runner.baseline()
        assert prefix['schema'] == 'resectionlab.native-prefix.v1' and prefix['inputAdmissionRevision'] == 4
        assert len(prefix['log']) == 1 and 'finalDigest' not in prefix
        assert _replay(prefix['log'], prefix['revision']).snapshot() == before
    finally:
        journal.runner = runner
        journal.finish(dict(inputAdmissionRevision=4))
    assert not path.exists()
    final = json.loads((path.parent / 'recording.json').read_text())
    assert final['finalDigest'] == runner.digest()
    assert _replay(final['log'], final['revision']).snapshot() == (path.parent / 'final.bin').read_bytes()


def test_the_hands_of_a_recording_drive_a_live_episode_at_exactly_their_own_ticks(tmp_path):
    from test_physics_world import _hands, _scene, RATE

    def steer(speed):
        return dict(command='setGoal', goal=dict(kind='steer', slot='right', velocityMmPerSecond=[0., speed, 0.]))
    native = physics_world.module()
    recorded = native.Runner(_scene(), _hands(), RATE, real_time=False)
    for ticks, command in ((4, steer(5.)), (3, steer(-3.)), (5, dict(command='cancelGoal', slot='right'))):
        recorded.step(ticks)
        recorded.post(command)
    recorded.step(3)
    log = recorded.command_log()
    (tmp_path / 'recording.json').write_text(json.dumps(dict(revision=recorded.revision, log=[[0, 9, dict(command='resume')], *log])))
    digests = set()
    for _ in range(2):
        with native.Runner(_scene(), _hands(), RATE, real_time=True) as runner:
            owner = NativeEpisodeRunner('replayed', real_time=True)
            owner._runner = runner
            owner._replay_inputs(runner, str(tmp_path))
            refused = owner.post('setGoal', goal=steer(1.)['goal'])
            assert owner._pymail[-1][:2] == (refused, 'refuse') and owner._pymail[-1][2]['reason'] == 'INPUTS_REPLAYED'
            assert refused > log[-1][1]
            wait_for(lambda: runner.paused)
        assert runner.command_log()[:len(log)] == log          # the ticks, the sequences and the commands
        assert runner.revision == recorded.revision
        assert owner.applied_sequence(log[-1][1]) >= log[-1][1]
        digests.add(runner.digest())
    assert digests == {recorded.digest()}
    # What has passed cannot be replayed, and an episode that ends takes no more.
    with pytest.raises(ValueError, match='ticks to come'):
        recorded.replay(log)
    owner._stop = 'stopped'
    owner._replay_inputs(SimpleNamespace(), str(tmp_path))


@pytest.mark.parametrize('shift', [0., .163, -.164])
def test_native_mailbox_preserves_acquisition_age_after_a_clock_adjustment(monkeypatch, shift):
    owner = NativeEpisodeRunner('clock', real_time=True)
    owner._measure_latency = True
    posts = []

    def capture(item, *, input_wall):
        posts.append(input_wall)
        return len(posts)

    owner._runner = SimpleNamespace(post=capture, input_status=lambda: dict(behindTicks=0, blocked=False, warnTicks=4))
    owner._epoch_start, owner._monotonic_start = 300., 10.
    monkeypatch.setattr(time, 'monotonic', lambda: 30.)
    monkeypatch.setattr(time, 'time', lambda: 320. + shift)
    goal = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 5., 0.])
    for age in (.070, .130, -.005):
        owner.post('setGoal', goal=goal, inputEpochMs=(time.time()-age)*1000)
    assert posts == pytest.approx([19.93, 19.87, 20.], abs=1.e-8)
    assert list(owner._arrivals.values()) == [320.] * 3    # the meter compares them with ticks on the steady clock


def test_native_mailbox_keeps_the_gesture_clock_without_the_latency_meter():
    owner = NativeEpisodeRunner('time', real_time=True)
    owner._measure_latency = False
    posts = []

    def capture(item, *, input_wall):
        posts.append((item['command'], input_wall))
        return len(posts)

    owner._runner = SimpleNamespace(post=capture, input_status=lambda: dict(behindTicks=0, blocked=False, warnTicks=4))
    owner._epoch_start = int(time.time()) - 30
    at = owner._epoch_start * 1000 + 19000
    goal = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 5., 0.])
    owner.post('setGoal', goal=goal, inputEpochMs=at)
    owner.post('cancelGoal', slot='right', inputEpochMs=at + 2500)
    assert posts == [('setGoal', 19.), ('cancelGoal', 21.5)]
    assert not owner._arrivals
    before = time.time()
    owner.post('setGoal', goal=goal, inputEpochMs=(before + 60) * 1000)
    owner.post('cancelGoal', slot='right')
    assert before - owner._epoch_start <= posts[2][1] <= posts[3][1] <= time.time() - owner._epoch_start
    with pytest.raises(ValueError, match='inputEpochMs'):
        owner.post('setGoal', goal=goal, inputEpochMs=float('nan'))


def test_native_admission_counts_warns_blocks_and_rearms_on_the_runner_clock():
    from test_physics_world import _hands, _scene, RATE

    # Advance the real native mailbox on a recorded wall clock without sleeping.
    runner = physics_world.module().Runner(_scene(), _hands(), RATE, real_time=False)
    owner = NativeEpisodeRunner('bands')
    owner._epoch_start = 0.  # the offline clock starts at zero
    owner._runner = SimpleNamespace(input_status=lambda: runner.input_status(wall),
                                    input_admission_revision=runner.input_admission_revision, post=runner.post)
    goal = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 5., 0.])
    wall = 3 / RATE
    owner.post('setGoal', goal=goal, inputEpochMs=1000 * (owner._epoch_start + wall))
    wall = 4 / RATE
    owner.post('cancelGoal', slot='right', inputEpochMs=1000 * (owner._epoch_start + wall))
    wall = 39 / RATE
    owner.post('setGoal', goal=goal, inputEpochMs=1000 * (owner._epoch_start + wall))
    wall = 40 / RATE
    denied = [owner.post('setGoal', goal=goal)]
    runner.step(1)  # back to 39 ticks of debt, still disarmed
    denied.append(owner.post('setGoal', goal=dict(kind='activate', slot='right')))
    runner.step(35)  # back to 4 ticks of debt, still disarmed
    denied.append(owner.post('setGoal', goal=goal))
    runner.step(1)
    assert runner.input_status(wall) == dict(behindTicks=3, blocked=False, warnTicks=4, refuseTicks=40)
    owner.post('cancelGoal', slot='right', inputEpochMs=1000 * (owner._epoch_start + wall))
    runner.step(5)
    assert [r for r, _, _ in runner.command_log()] == [3, 4, 39, 40]
    assert runner.frame()['hands'][1]['position'][1] == pytest.approx(.25)
    wall = (runner.revision + 759) / RATE
    denied.append(owner.post('setGoal', goal=goal))
    owner.post('cancelGoal', slot='right')
    for kind in ('deactivate', 'release', 'letGo'):
        owner.post('setGoal', goal=dict(kind=kind, slot='right'))
    owner.post('stopEpisode')
    assert owner._stop
    assert owner._admission()['inputAdmission'] == dict(
        warnTicks=4, refuseTicks=40, acceptedBehind=2, acceptedBehindByCommand={'cancelGoal': 1, 'setGoal': 1}, tickStart='input',
        refusedBehind=4, reason='SIMULATION_BEHIND')
    reader, _ = _publication(owner.fields)
    events = []
    reader.owner, reader.emit = owner, events.append
    for seq, command, payload, _ in owner._pymail:
        assert command == 'refuse'
        reader._refuse(seq, payload)
    assert [e['inputSeq'] for e in events if e['kind'] == 'goal' and e['reasonCode'] == 'SIMULATION_BEHIND'] == denied
    assert [e['effects'][0]['inputSeq'] for e in events if e['kind'] == 'inputEffects'] == denied


@pytest.mark.parametrize('lost', [False, True])
def test_overdue_line_toggle_cannot_take_another_bite(monkeypatch, lost):
    from test_physics_grasp import bite, tongues
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', '5')
    world = tongues()
    assert bite(world)['effect'] == 'stay'
    world.tick()
    frame = dict(hands=world.hands())
    assert frame['hands'][1]['holding'] == 'stay'
    owner = NativeEpisodeRunner('release')
    owner._epoch_start = time.time() - 20
    commands = []

    def capture(command, *, input_wall):
        commands.append(command)
        return len(commands)

    owner._runner = SimpleNamespace(post=capture, input_admission_revision=5, rate_hz=40.,
                                    input_status=lambda: dict(blocked=True, warnTicks=4, behindTicks=80))
    owner._publication = SimpleNamespace(frame=frame)
    toggle = dict(kind='apply', slot='right', parameters={'jawOpeningMm': 2.})
    owner.post('setGoal', goal=dict(toggle, slot='left'))
    owner.post('setGoal', goal=dict(toggle, parameters={'pressN': 1.}))
    assert not commands
    owner.post('setGoal', goal=toggle)
    assert len(commands) == 1 and commands[0]['goal']['kind'] == 'release'
    if lost:  # same ordinary release wins before the delayed control reaches physics
        world.set_goal(dict(kind='release', slot='right'))
        world.tick()
        assert not world.stays()
    world.set_goal(commands[0]['goal'])
    world.tick()
    assert not world.stays()
    owner._publication.frame = dict(hands=world.hands())
    owner.post('setGoal', goal=toggle)
    assert len(commands) == 1


@pytest.mark.parametrize('cut', [False, True], ids=['sideways-on-bone', 'in-scalp-cut'])
@pytest.mark.parametrize('revision', [2, 3, 4, 5])
@pytest.mark.parametrize('hold', ['1', '2'])
def test_loaded_hand_admission_and_replay(monkeypatch, cut, revision, hold):
    """T01: load the spring with ordinary steering, then try both hands at 80 ticks of debt."""
    from resectionlab import reference_paths
    from test_physics_cutting import blade, coupon_scene, hands, params

    monkeypatch.setenv('RESECTIONLAB_NATIVE_INPUT_ADMISSION', str(max(3, revision)))
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'native-input-block-all' if revision == 2 else '')
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset(['native-input-block-all'] if revision == 2 else []))
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', hold)
    scene = coupon_scene(params('scalp'), tools=[physics_world._hand_hold(blade(cap=20.))])
    start = hands(right=('blade', (10., 5., 2.6) if cut else (10., -2., -1.)), left=('blade', (10., 30., 3.)))
    runner = physics_world.module().Runner(scene, start, 40., real_time=False)
    into = [0., 0., -15.] if cut else [0., 15., 0.]
    push = dict(kind='steer', slot='right', velocityMmPerSecond=into)
    runner.post(dict(command='setGoal', goal=push))
    removed = 0
    for _ in range(60):
        runner.step()
        removed += runner.frame()['hands'][1]['removedSubSamples']
    loaded = runner.frame()['hands'][1]
    runner.post(dict(command='cancelGoal', slot='right'))
    runner.step(10)
    frame = runner.frame()
    held = frame['hands'][1]
    if hold == '2' and cut:
        # The firm spring reaches the same cap, then relaxes with the scalp.
        assert np.linalg.norm(loaded['contactForceN']) == pytest.approx(20.)
        assert held['contact'] and 19.5 < np.linalg.norm(held['contactForceN']) <= 20. + 1e-9
        assert np.linalg.norm(np.subtract(held['position'], loaded['position'])) < .01
    else:
        assert held['contact'] and np.linalg.norm(held['contactForceN']) == pytest.approx(20.)
    if cut:
        assert removed > 0
    else:
        assert stream.STOP_BODIES[held['stopBodies'][0]] == 'bone'

    owner = NativeEpisodeRunner('loaded')
    owner._epoch_start = 0.
    wall = (runner.revision + 80) / 40.
    owner._runner = SimpleNamespace(input_status=lambda: runner.input_status(wall), rate_hz=40.,
                                    input_admission_revision=runner.input_admission_revision, post=runner.post)
    owner._publication = SimpleNamespace(frame=frame)
    assert owner._admission()['inputAdmissionRevision'] == revision
    assert owner._admission()['inputAdmission']['tickStart'] == 'input'
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset(['native-tick-on-schedule']))
        assert owner._admission()['inputAdmission']['tickStart'] == 'schedule'

    def post(goal, allowed):
        seq = owner.post('setGoal', goal=goal, inputEpochMs=1000 * wall)
        refused = [p['reason'] for i, op, p, _ in owner._pymail if op == 'refuse' and i == seq]
        assert refused == ([] if allowed else ['SIMULATION_BEHIND'])

    pull = dict(push, velocityMmPerSecond=[-v for v in into])
    post(push, False)
    post(dict(pull, apply=True), False)
    post(dict(pull, parameters={'pressN': 1.}), False)
    post(dict(kind='activate', slot='left'), False)
    post(dict(pull, slot='left'), revision >= 3)
    post(pull, revision >= 3)
    assert runner.step(80) == 80
    assert len(runner.command_log()) == 2  # no new input on an older tick
    runner.step(4)
    left, right = runner.frame()['hands']
    if revision >= 3:
        assert left['position'] != start['left']['position']
        assert np.linalg.norm(right['contactForceN']) < 20.
        assert np.dot(np.subtract(right['position'], held['position']), into) < 0.
        assert owner._admission()['inputAdmission']['acceptedBehind'] == 2
    else:
        assert left['position'] == start['left']['position']
        assert len(runner.command_log()) == 2  # native relaxation alone can change the resting force
    again = physics_world.module().Runner(scene, start, 40., real_time=False)
    for at, seq, command in runner.command_log():
        again.step(at - again.revision)
        assert again.post(command) == seq
    again.step(runner.revision - again.revision)
    assert again.digest() == runner.digest()

    wall += 3.
    post(dict(kind='withdraw', slot='right'), revision >= 3)
    post(dict(kind='move', slot='right', pose=dict(position=[10., -3., 8.], quaternion=[1., 0., 0., 0.])), revision >= 3)
    for kind in ('deactivate', 'release', 'letGo'):
        post(dict(kind=kind, slot='right'), True)
    owner.post('cancelGoal', slot='left')
    owner.post('stopEpisode')
    assert owner._stop


def test_native_publisher_retires_only_translated_commands(monkeypatch):
    from resectionlab import reference_paths

    def run(reference):
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset(reference))
        owner = NativeEpisodeRunner('mail')
        owner._measure_latency = False
        events = []
        reader, _ = _publication(owner.fields)
        reader.owner, reader.emit = owner, events.append
        serial = iter(range(1, 1001))
        owner._runner = SimpleNamespace(post=lambda _: next(serial))
        for n in range(1, 501):
            owner._post_native(3*n, [dict(command='setGoal', goal=dict(kind='apply'))], 1.)
            owner._python_entry(3*n + 1)
            owner._python_entry(3*n + 2)
            assert owner.applied_sequence(n - 1) == (3*n - 1 if n > 1 else 0)
            assert owner.applied_sequence(n) == 3*n + 2
            if n > 1:
                end = dict(slot='right', kind='apply', inputSeq=n - 1, endSeq=n, status='replaced', reason='')
                reader._report(dict(control=False, revision=n, outcomes=[], goalEvents=[end], lastAppliedInputSeq=n))
        return owner, events

    old, expected = run({'episode-retain-mail'})
    new, actual = run(set())
    assert actual == expected and len(actual) == 998
    assert len(old._entry_native) == 1501
    assert len(new._entry_native) == len(new._entry_python) <= 128
    assert new._seqmap == {500: 1500}
    assert new._apply_only == set(new._arrivals) == {500}


def test_direct_native_record_bytes_match_copies():
    for field, (_, kind, dtype, width) in stream.TYPED.items():
        width = 35 if width is None else width
        keys = np.arange(17, dtype='<i4')
        data = np.arange(17 * width, dtype=stream._DTYPE[dtype]).reshape(17, width)
        buffer = data if kind == 'dense' else (keys, data)
        updated = data.copy()
        if width:
            updated[4] = 0
        current = updated if kind == 'dense' else (keys, updated)
        for rec in (stream.record(field, 1, buffer), stream.record(field, 2, current, (1, buffer))):
            assert stream._record_section(rec, direct=True) == stream._record_section(rec)
    assert stream.frame(stream.UNIT, 'e', 1, 1, 0, b'pose', tail=b'field') == stream.frame(
        stream.UNIT, 'e', 1, 1, 0, b'posefield')


def test_native_field_latency_times_the_actual_sections_without_altering_their_payload():
    publication = physics_world.module().Publication()
    out, frames = _publication(NativeFields())
    publication.replace('deformation', 'f64', np.array([4]), np.array([[1., 2., 3.]]), 1)
    publication.replace('materialBoundaryV1', 'u32', np.array([7]), np.ones((1, 35), dtype='<u4'), 1)
    assert out.ingest(publication.take(), 1)
    out._send_fields(1)
    out.owner._measure_latency = True
    out.owner.clock = time.perf_counter
    out.timings.append({'revision': 1})
    out._send_fields(1)
    fields = out.timings[-1]['fields']
    assert set(fields) == {'deformation', 'materialBoundaryV1'}
    assert all(r['encodeMs'] >= 0 and r['bytes'] > 0 and r['rows'] == 1 for r in fields.values())
    result = [data[stream.parse_header(data)[1]:] for kind, data in frames]
    assert len(result) == 2 and result[0] == result[1]
    assert out.publisher.ack(1)
    # Two keyed fields. Acknowledgement shares both columns with current.
    assert out._retained_fields() == {'bases': 1, 'columns': 4, 'bytes': 2 * 4 + 3 * 8 + 35 * 4}


def test_native_cut_supersedes_an_unacknowledged_field_with_a_complete_sample():
    publication = physics_world.module().Publication()
    out, frames = _publication(NativeFields())
    publication.replace('deformation', 'f64', np.array([4]), np.array([[1., 2., 3.]]), 1)
    assert out.ingest(publication.take(), 1)
    out._send_fields(1)
    publication.replace('deformation', 'f64', np.array([4]), np.array([[4., 5., 6.]]), 2)
    assert out.ingest(publication.take(), 2)
    assert not out.publisher.due(2)
    publication.replace('materialBoundaryV1', 'u32', np.array([7]), np.ones((1, 35), dtype='<u4'), 3)
    assert out.ingest(publication.take(), 3)
    assert out.publisher.due(3)
    frames.clear()
    out._send_fields(3)
    reader = EpisodeConsumer()
    assert _deliver(reader, frames) == 3
    assert reader.buffers[stream.DEFORMATION_ROWS][1][1].tolist() == [[4., 5., 6.]]
    assert reader.buffers[stream.WALL][1][0].tolist() == [7]
    assert out.publisher.ack(3) and not out.publisher.ack(1)


def test_a_synthetic_native_delta_round_trips_through_the_episode_consumer():
    native = physics_world.module()
    publication = native.Publication()
    keys = np.array([4, 9, 20])
    rows = np.array([[1., 2., 3.], [4., 5., 6.], [7., 8., 9.]])
    publication.replace('deformation', 'f64', keys, rows, 3)
    out, frames = _publication(NativeFields())
    assert out.ingest(publication.take(), 3)
    out._send_fields(3)
    consumer = EpisodeConsumer()
    assert _deliver(consumer, frames) == 3
    held_keys, held_rows = consumer.buffers[stream.DEFORMATION_ROWS][1]
    assert held_keys.tolist() == [4, 9, 20] and held_rows.tolist() == rows.tolist()
    # Acknowledge, then a keyed change: one row changed, one added, one deleted, applied against the acknowledged base.
    out.publisher.ack(3)
    publication.upsert('deformation', 'f64', np.array([9, 11]), np.array([[0., 0., 1.], [2., 2., 2.]]), 5)
    publication.erase('deformation', 'f64', 3, np.array([20]), 5)
    frames.clear()
    assert out.ingest(publication.take(), 5)
    out._send_fields(5)
    assert _deliver(consumer, frames) == 5
    held_keys, held_rows = consumer.buffers[stream.DEFORMATION_ROWS][1]
    assert held_keys.tolist() == [4, 9, 11] and held_rows.tolist() == [[1., 2., 3.], [0., 0., 1.], [2., 2., 2.]]
    assert consumer.buffers[stream.DEFORMATION_ROWS][0] == 5
    # The native families travel under their own names and row layouts.
    out.publisher.ack(5)
    families = {'fluid': ('f64', np.array([[2.5]])), 'fluidSpeciesV1': ('f64', np.array([[1., 1.5, 0.]])),
                'woundsV1': ('f64', np.arange(12.)[None]), 'coagulationV1': ('f64', np.array([[1.25]])),
                'rigidBodies': ('f64', np.arange(13.)[None]), 'detachedCells': ('u32', np.array([[7]], '<u4')),
                'temperatureV1': ('f64', np.array([[61., 3., .5]])),
                'fluidLedgerV1': ('f64', np.arange(12.)[None]), 'injuryV1': ('u32', np.array([[65, 1]], '<u4')),
                'bodyCellsV1': ('u32', np.array([[1 << 20, 2**32 - 1, 7]], '<u4'))}
    for name, (kind, rows) in families.items():
        publication.replace(name, kind, np.array([33]), rows, 6)
    frames.clear()
    assert out.ingest(publication.take(), 6)
    out._send_fields(6)
    assert _deliver(consumer, frames) == 6
    for name, (kind, rows) in families.items():
        field = stream.BY_NAME[name]
        held_keys, held_rows = consumer.buffers[field][1]
        assert held_keys.tolist() == [33] and held_rows.tolist() == rows.tolist(), name
    # A delta of a field the stream does not carry as keyed rows is counted, never renamed or dropped silently.
    publication.replace('someFutureField', 'u32', np.array([1]), np.array([[1]]), 7)
    fields = out.owner.fields
    assert out.ingest(publication.take(), 7) is False and fields.unsupported['someFutureField'] == 1


def test_coagulation_upserts_preserve_the_keyed_wire_and_retained_bases(monkeypatch):
    from resectionlab import reference_paths

    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    candidate = NativeFields()
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'episode-coagulation-merge'}))
    reference = NativeFields()
    rng = np.random.default_rng(2040)
    key_space = np.arange(-40, 100, dtype='<i8') * 100_000
    bytes_by_key = {}
    held_candidate = held_reference = None
    retained = []

    for revision in range(1, 24):
        full = revision in (1, 12, 19)
        if revision == 12:
            keys = key_space[:0]  # a FULL clear, followed by a fresh upsert
        elif revision == 4:
            keys = np.array(sorted(bytes_by_key)[1::2], dtype='<i8')  # a partial replacement on unchanged support
        elif revision == 8:
            keys = key_space  # a superset of the held column
        else:
            keys = np.sort(rng.choice(key_space, size=int(rng.integers(8, 45)), replace=False))
        deleted = np.setdiff1d(key_space[::11], keys) if revision % 5 == 0 else key_space[:0]
        bits = rng.integers(0, 2**64 - 1, size=len(keys), dtype=np.uint64).astype('<u8')
        if len(bits):
            bits[:4] = [0x8000000000000000, 0, 0x7ff8000000000001, 0x7ff8000000000002]
        delta = dict(name='coagulationV1', type='f64', width=1, revision=revision, full=full,
                     keys=keys, rows=bits.view('<f8').reshape(-1, 1), deleted=deleted)
        assert candidate.take(delta) == reference.take(delta) == stream.COAGULATION
        actual = candidate.buffer(stream.COAGULATION)
        expected = reference.buffer(stream.COAGULATION)

        if full:
            bytes_by_key.clear()
        for key in deleted:
            bytes_by_key.pop(int(key), None)
        bytes_by_key.update(zip(map(int, keys), bits, strict=True))
        ordered = sorted(bytes_by_key)
        assert actual[0].dtype.str == '<i4' and actual[0].tolist() == ordered
        assert actual[1].dtype.str == '<f8' and actual[1].shape == (len(ordered), 1)
        assert actual[1].tobytes() == np.array([bytes_by_key[key] for key in ordered], dtype='<u8').tobytes()

        actual_record = stream.record(stream.COAGULATION, revision, actual, held_candidate)
        expected_record = stream.record(stream.COAGULATION, revision, expected, held_reference)
        assert stream._record_section(actual_record) == stream._record_section(expected_record)
        if revision % 3 == 1:
            held_candidate, held_reference = (revision, actual), (revision, expected)
            retained.append((actual, tuple(column.tobytes() for column in actual)))

    for actual, saved in retained:
        assert tuple(column.tobytes() for column in actual) == saved
    for name, outside in (('keys', -(2**31) - 1), ('keys', 2**31), ('deleted', 2**31)):
        with pytest.raises(ValueError, match='EPISODE_FIELD_KEY'):
            candidate.take({**delta, name: np.array([outside], '<i8'),
                            'rows': np.zeros((1, 1), '<f8') if name == 'keys' else delta['rows']})


# --- the Native gate in the real process ----------------------------------------------------------------------------------
def test_no_python_runs_on_the_tick_thread_during_a_two_second_episode_with_goals(thermal, monkeypatch):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_TICK_TRACE', '1')
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11., 10., -5.)})
    runner.post('setGoal', goal={'kind': 'move', 'slot': 'right', 'pose': pose(11., 10., 2.), 'speedMmPerSecond': 8.})
    runner.post('setGoal', goal={'kind': 'steer', 'slot': 'left', 'velocityMmPerSecond': [0., 0., 2.]})
    time.sleep(2.)
    runner.post('stopEpisode')
    thread.join(30)
    gate = out['summary']['nativeGate']
    assert gate['tickThreadId'] > 0 and gate['tickThreadIsPythonThread'] is False
    assert gate['tickThreadPythonCalls'] == 0 and gate['pythonEntries'] == 0 and gate['passes'] is True
    assert gate['publisherPythonCalls'] > 0           # the I/O thread is counted separately, and it is not zero
    assert out['summary']['ticks'] >= 60
    assert threading.get_ident() not in {row['ident'] for row in gate['threads'] if row['role'] == 'publisher'}


# --- the real prepared Sandbox start --------------------------------------------------------------------------------------
@needs_real_start
def test_the_real_start_runs_on_the_native_world_and_leaves_the_practice_endpoint_unchanged(tmp_path):
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                        practiceHistory='selected', retainBaseline=True)
        before = committed_id(session, identity)
        frames = []
        runner, thread, events, out = run_native(session, identity, reply, frames=frames)
        started = next(e for e in events if e['kind'] == 'started')
        assert started['engine'] == 'native' and 'cusa' in started['instruments']
        slot = started['slots']['right']
        # A pose clear of the head: a tool placed inside tissue displaces and may fail it (unit P2b), and moves.
        seq = runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(1., 2., 300.)})
        wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events))
        view = runner.post('requestView', fields=['stateId', 'slots'])
        wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == view for e in events), 120)
        assert next(e for e in events if e['kind'] == 'view')['view']['slots']['right']['position'] == [1., 2., 300.]
        runner.post('stopEpisode')
        thread.join(60)
        summary = out['summary']
        assert summary['stateId'] == before == committed_id(session, identity) and summary['ticks'] > 0 and slot
    finally:
        session.close()


@needs_real_start
def test_a_tool_change_never_places_the_new_instrument_inside_anatomy(tmp_path):
    """December 24, the prepared start: the left hand, parked, took the brain retractor and its ``place`` set it 54 mm away inside dura, cortex, bone and a vessel
    (1267 to 6028 N of soft reaction and an overload injury). That place is refused and the hand stays parked; a clear one is still taken."""
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
        frames = []
        runner, thread, events, out = run_native(session, identity, reply, frames=frames)

        def goal(**fields):
            seq = runner.post('setGoal', goal=fields)
            wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events), 60)
            return next(e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq)

        def view():
            seq = runner.post('requestView', fields=['slots', 'injuryV1'])
            wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == seq for e in events), 120)
            return next(e for e in events if e['kind'] == 'view' and e['inputSeq'] == seq)['view']
        before = view()
        assert goal(kind='exchange', slot='left', instrument='brain_retractor')['status'] == 'done'
        refused = goal(kind='place', slot='left', pose={'position': [7.8002, 9.4357, 88.3001], 'quaternion': [.101987, -.118864, -.987583, .012275]})
        assert refused['status'] == 'refused' and refused['reason'].startswith('PLACE_OCCUPIED: ') and 'Dura (assumed)' in refused['reason']
        after = view()
        assert after['slots']['left']['position'] == before['slots']['left']['position'] and not after['slots']['left']['inserted']
        assert after.get('injuryV1') == before.get('injuryV1')
        left = [pose_['slots']['left'] for _, pose_ in poses_of(frames)]
        assert left and not any(hand['inserted'] or hand.get('reactionN') for hand in left)
        assert goal(kind='place', slot='left', pose=pose(1., 2., 300.))['status'] == 'done'
        runner.post('stopEpisode')
        thread.join(60)
    finally:
        session.close()


@needs_real_start
def test_the_working_site_of_a_native_episode_is_chosen_by_clearance_from_the_worlds_own_state(tmp_path):
    """N3: ``sandboxWorkingSite`` on a native episode keeps no fixed separation from the other tip: the site is the nearest one from which the
    hand's tool has a clear approach given the tools in the field now, and a start with the other hand's tool at the site still answers."""
    from resectionlab import physics_clearance
    from resectionlab.desktop_bridge import sandbox_working_site
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                        practiceHistory='selected', retainBaseline=True)
        runner, thread, events, out = run_native(session, identity, reply)
        view = runner.post('requestView', fields=['stateId', 'slots'])
        wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == view for e in events), 120)
        right = next(e for e in events if e['kind'] == 'view')['view']['slots']['right']
        axis = physics_clearance.shaft_axis(right['quaternion'])
        point = [float(v) for v in np.asarray(right['position']) + 4. * axis]
        answer = sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': point, 'slot': 'right',
                                                'rollQuaternion': right['quaternion']}, runner.working_site)
        assert answer['status'] == 'site' and answer['distanceFromPointMm'] < 6., answer
        assert answer['clearance']['tiltDeg'] == 0. and answer['clearance']['checked'] >= 0
        # whether the straight way to the nearest site's stand-off (about 2 mm above the prepared one, among the bone samples of the opening's rim) is
        # clear is the world's answer, not the test's: it is a flag either way
        assert isinstance(answer['routeViaExterior'], bool)
        # a hand lifted over tissue is lifted from where the engine has it, which the desktop may not have drawn yet
        assert answer['routeFrom']['position'] == pytest.approx(right['position']) and answer['routeFrom']['quaternion'] == pytest.approx(right['quaternion'])
        # the tool comes down the corridor's own axis (toward the tissue), the stand-off is on it
        assert np.dot(-np.asarray(answer['approachRasUnit']), -np.asarray(answer['outwardRasUnit'])) > .999
        # the Python rule is untouched when no clearance is given
        plain = sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': point})
        assert plain['status'] == 'site' and 'clearance' not in plain
        # a hand that names no slot gets the Python rule as well
        assert 'clearance' not in sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': point}, runner.working_site)
        runner.post('stopEpisode')
        thread.join(60)
    finally:
        session.close()


def test_scripted_start_setups_use_the_families_entry_points():
    """``RESECTIONLAB_NATIVE_START_EDITS`` setups (development only): a fill holds liquid below the level through its
    point, a class-restricted external cut clears only that class, damage and heat reach their families."""
    import test_physics_fluid as tf
    from resectionlab.physics_episode import _capsule_cells, _scripted_setup
    native = physics_world.module()
    labels, scene = tf.cavity_block()
    world = native.World(scene)
    world.tick()
    _scripted_setup(world, scene, {'kind': 'fill', 'point': [12., 12., 8.], 'halfMm': 20., 'species': 'blood'})
    held, mm3 = world.fluid.liquid()
    assert len(held) and mm3[:, 0].sum() > 0 and not mm3[:, 1:].any(), 'blood added'
    heights = {int(c) % 30 for c in held}
    assert max(heights) <= 8 and min(heights) >= 4, heights        # below the level (k = 8 at z = 8 mm), above the floor
    cells = _capsule_cells(scene, [2., 2., 2.], [2., 2., 10.], .6, ['bone'])
    assert len(cells) == 9 and all(labels.flat[c] == 1 for c in cells)
    assert len(_capsule_cells(scene, [12., 12., 12.], [12., 12., 14.], .6, ['bone'])) == 0   # the cavity holds no bone
    _scripted_setup(world, scene, {'kind': 'externalCut', 'a': [2., 2., 2.], 'b': [2., 2., 10.], 'radius': .6,
                                   'classes': ['bone']})
    assert all(not world.grid.mask(int(c)) for c in cells)
    _scripted_setup(world, scene, {'kind': 'damage', 'a': [2., 3., 2.], 'b': [2., 3., 4.], 'radius': .6, 'omega': 2.})
    assert len(world.fluid.damage()) == 3
    _scripted_setup(world, scene, {'kind': 'heat', 'a': [3., 3., 3.], 'b': [3., 3., 3.], 'radius': .1,
                                   'joulesPerCell': .1})
    with pytest.raises(ValueError, match='MATERIAL_EDIT_INVALID'):
        _scripted_setup(world, scene, {'kind': 'teleport'})


def test_a_persistence_view_reads_the_native_world_not_the_committed_engine(thermal):
    """requestView of the persistence fields on a native episode: the world's own removal, holds, liquid and identity.

    The identity is the world's digest at a tick boundary; the baseline digest is the retained baseline's and does not
    move while the world runs; the same fields of the committed engine's view are not what is returned."""
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner, thread, events, out = run_native(session, identity, reply)
    fields = ['removed', 'holds', 'fluid', 'cusaV4', 'nativeWorldV1']
    first = runner.post('requestView', fields=fields)
    wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == first for e in events))
    one = next(e for e in events if e['kind'] == 'view' and e['inputSeq'] == first)
    assert 'error' not in one, one.get('error')
    view = one['view']
    native = view['nativeWorldV1']
    assert view['stateId'] == f'episode:native-a:{one["revision"]}' and native['stateId'] == 'native:' + native['digest']
    assert native['schema'] == 'resectionlab.native-world-view.v1'
    assert isinstance(view['removed'], list) and view['holds'] == {} and native['placed'] == []
    assert view['cusaV4']['removalFieldV1']['removedSubSamples'] == native['removedSubSamples'] == 0
    assert set(view['fluid']) <= {'liquid'}
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': pose(11., 10., -5.)})
    wait_for(lambda: runner._runner.frame()['hands'][1]['position'][0] == 11.)
    second = runner.post('requestView', fields=fields)
    wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == second for e in events))
    later = next(e for e in events if e['kind'] == 'view' and e['inputSeq'] == second)['view']['nativeWorldV1']
    assert later['baselineDigest'] == native['baselineDigest'] and later['digest'] != native['digest']
    assert later['ticks'] > native['ticks']
    runner.post('stopEpisode')
    thread.join(30)
    assert committed_id(session, identity) == reply['view']['stateId']


def test_the_pose_carries_a_bit_for_an_instrument_a_hand_left_in_the_field():
    from types import SimpleNamespace
    slots = {name: {'instrument': 'brain_retractor', 'position': [0., 0., 0.], 'quaternion': Q, 'active': False,
                    'inserted': True, 'grip': False, **({'placed': True} if name == 'left' else {})}
             for name in ('left', 'right')}
    shim = SimpleNamespace(state={'slots': slots, 'worldClockV2': {'ticks': 1}, 'holds': {}, 'elapsedSeconds': 0.,
                                  'contact': None})
    meta = {'simulatedS': 0., 'lagS': 0., 'status': 'accepted', 'operation': None, 'stateId': None, 'controls': {}}
    decoded = stream.decode_pose(stream.pose_payload(shim, meta))
    assert decoded['slots']['left']['placed'] and not decoded['slots']['right']['placed']
    assert not decoded['slots']['left']['held'] and not decoded['slots']['left']['grip']


def test_a_hand_holding_with_a_placed_or_suction_grip_has_the_held_bit_and_a_left_instrument_has_its_own():
    """``_Publication._pose`` maps the frame's hands to the slot bits: held (8) for all holds, additionally grip (4) for jaws,
    placed (64) for an instrument a hand left in the field."""
    frames = []
    owner = SimpleNamespace(episode_id='e', _measure_latency=False, clock=time.perf_counter)
    pub = _Publication.__new__(_Publication)
    pub.owner, pub.rate = owner, 40.
    pub.emit_binary = lambda kind, payload: frames.append((kind, payload))
    pub.stats = {'poseBytes': 0, 'poses': 0}
    pub.window = {'bytes': 0}

    def hand(slot, holding=None, instrument='cusa'):
        return {'slot': slot, 'instrument': instrument, 'position': [0., 0., 0.], 'quaternion': Q, 'active': False,
                'inserted': True, 'holding': holding, 'contact': False}

    def pose_bits(hands, placed=(), outcomes=()):
        frames.clear()
        frame = {'hands': hands, 'placed': list(placed), 'outcomes': list(outcomes), 'revision': 3, 'worldTicks': 3, 'simSeconds': .075,
                 'behindTicks': 0, 'control': False}
        pub._pose(frame, 1, 0)
        kind, payload = frames[-1]
        header = stream.parse_header(payload)
        left[:] = stream.decode_pose(payload[header[1]:]).get('left', ())
        return stream.decode_pose(payload[header[1]:])['slots']

    left = []
    slots = pose_bits([hand('left', 'placed', 'brain_retractor'), hand('right', 'jaw')])
    assert slots['left']['held'] and not slots['left']['grip'] and not slots['left']['placed']
    assert slots['right']['grip'] and slots['right']['held']
    assert 'gripContents' not in slots['right']  # old publication, no evidence about what the jaws hold

    def jaw(side, contents):
        return dict(hand(side, 'jaw', 'tumor_forceps'), gripContents=contents, reactionN=[.003, .004, 0.],
                    stopBodies=[0] * 4, stiffForceN=0., jawOpeningMm=1., softReactionN=0., stopForceN=0.)

    slots = pose_bits([jaw('right', 2), jaw('left', 1)])
    assert slots['left']['gripContents'] == 'attached' and slots['right']['gripContents'] == 'free'
    assert slots['right']['gripReactionN'] == pytest.approx(.005, abs=1e-5)
    assert slots['right']['softReactionN'] == 0.
    slots = pose_bits([jaw('left', 3), dict(jaw('right', 2), holding=None)])
    assert slots['left']['gripContents'] == 'mixed'
    assert 'gripContents' not in slots['right'] and 'gripReactionN' not in slots['right']
    slots = pose_bits([hand('left', 'suction', 'frazier_suction'), hand('right')])
    assert slots['left']['held'] and not slots['right']['held']
    tool = {'id': 1, 'attached': False, 'owner': 'left', 'instrument': 'brain_retractor'}
    slots = pose_bits([hand('left', None, 'tumor_forceps'), hand('right')], [tool])
    assert slots['left']['placed'] and not slots['left']['held'] and not slots['right']['placed']
    slots = pose_bits([hand('left', 'placed', 'brain_retractor'), hand('right')], [{**tool, 'attached': True}])
    assert slots['left']['held'] and not slots['left']['placed']
    # POSE revision 2 (O1): each hand's tissue reaction, 0 when the tool touches nothing (never absent).
    touching = {**hand('right'), 'contact': True, 'tissueReactionN': .013}
    slots = pose_bits([{**hand('left'), 'tissueReactionN': .5}, touching])
    assert slots['left']['reactionN'] == 0. and slots['right']['reactionN'] == pytest.approx(.013, rel=1e-6)
    assert 'reactionN' not in pose_bits([hand('left'), hand('right')])['right']   # a build without the field: revision 1
    # Revision 3 (O1), on a build with the split view: the soft reaction, the stiff stop's force and the load on each hand's
    # placed instruments (0 for a hand with none or an unloaded one).
    split = {'tissueReactionN': 0., 'softReactionN': 0., 'stopForceN': 0.}
    stopped = {**hand('right'), 'contact': True, 'tissueReactionN': 2.5, 'softReactionN': .013, 'stopForceN': 2.5}
    slots = pose_bits([{**hand('left', 'placed', 'brain_retractor'), **split}, stopped],
                      [{**tool, 'attached': True, 'reactionN': (0., .6, .8)}])
    assert slots['left']['placedReactionN'] == 1. and slots['right']['placedReactionN'] == 0.
    assert slots['right']['stopForceN'] == 2.5 and slots['right']['reactionN'] == 2.5
    assert slots['right']['softReactionN'] == pytest.approx(.013, rel=1e-3) and 'stopTip' not in slots['right']
    # Revision 4: what stops each hand, from the frame's codes.
    named = pose_bits([{**hand('left'), **split, 'stiffForceN': 0., 'stopBodies': (0, 0, 0, 0)}, {**stopped, 'stiffForceN': 2.5, 'stopBodies': (1, 5, 0, 8)}])
    assert [named['right'][k] for k in ('stiffForceN', 'stopTip', 'stopShaft', 'instrumentShaft')] == [2.5, 'bone', 'vein', 'placedInstrument'] and named['left']['stopTip'] is None
    slots = pose_bits([{**hand('left', 'placed', 'brain_retractor'), **split}, {**hand('right'), **split}],
                      [{**tool, 'attached': True, 'reactionN': (0., 0., 0.)}])
    assert slots['left']['placedReactionN'] == 0.
    # Revision 5: the jaws' opening; driven is the engine's own rule (an apply that was not refused, or the latched switch, of a
    # tool in the field); an instrument left in the field comes with its pose, one still in the hand does not.
    pub.instrument_ids = ['cusa', 'brain_retractor']
    full = {**split, 'stiffForceN': 0., 'stopBodies': (0, 0, 0, 0), 'jawOpeningMm': 2.}
    resting = {**tool, 'jawOpeningMm': 0., 'position': (1., 2., 3.), 'quaternion': Q}
    press = {'slot': 'right', 'operation': 'apply', 'status': 'partial', 'reasonCode': None}
    slots = pose_bits([{**hand('left'), **full}, {**hand('right'), **full, 'jawOpeningMm': .5}], [resting], [press])
    assert (slots['left']['driven'], slots['right']['driven'], slots['right']['jawOpeningMm']) == (False, True, .5)
    assert left == [{'id': 1, 'index': 1, 'jawOpeningMm': 0., 'position': [1., 2., 3.], 'quaternion': list(Q)}]
    for hands, outcomes in (([{**hand('left'), **full}, {**hand('right'), **full}], [{**press, 'status': 'refused'}]),
                            ([{**hand('left'), **full}, {**hand('right'), **full}], [{**press, 'operation': 'steer'}]),
                            ([{**hand('left'), **full}, {**hand('right'), **full, 'inserted': False}], [press])):
        assert not pose_bits(hands, [{**resting, 'attached': True}], outcomes)['right']['driven'] and left == []
    assert pose_bits([{**hand('left'), **full}, {**hand('right'), **full, 'active': True}])['right']['driven']
    # A build without the split view stays revision 2.
    assert 'placedReactionN' not in pose_bits([hand('left', 'placed', 'brain_retractor'), hand('right')],
                                              [{**tool, 'attached': True, 'reactionN': (0., .6, .8)}])['left']


def test_steer_release_is_recorded_only_on_opted_in_hand_motion(monkeypatch):
    from resectionlab.physics_episode import _native_goal
    steer = dict(kind='steer', slot='left', velocityMmPerSecond=[0., 0., -5.])
    key = 'steerReleaseRevision'
    monkeypatch.delenv('RESECTIONLAB_NATIVE_STEER_RELEASE', raising=False)
    assert key not in _native_goal(steer)['parameters']
    for release in (2, 3):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_STEER_RELEASE', str(release))
        assert _native_goal(steer)['parameters'][key] == release
    assert _native_goal(dict(steer, parameters={key: 1.}))['parameters'][key] == 1
    for other in (dict(steer, parameters={'pressN': 2.}), dict(kind='move', slot='right'),
                  dict(kind='apply', slot='right'), dict(kind='steer', slot='left', pose={})):
        assert key not in _native_goal(other).get('parameters', {})
    monkeypatch.setenv('RESECTIONLAB_NATIVE_STEER_RELEASE', '4')
    move = dict(kind='move', slot='left', pose=dict(position=[1., 2., 3.], quaternion=Q))
    assert _native_goal(move)['parameters'][key] == 4.
    assert _native_goal(steer)['parameters'][key] == 4.
    for other in [dict(move, apply=True), dict(move, pivot=[0., 0., 1.]),
                  *(dict(move, parameters={name: 2.}) for name in ('pressN', 'poseSampleRevision', 'jawMotionRevision'))]:
        assert key not in _native_goal(other).get('parameters', {})


def test_turn_release_is_recorded_only_on_opted_in_moves(monkeypatch):
    from resectionlab.physics_episode import _native_goal
    move = dict(kind='move', slot='left', pose=dict(position=[1., 2., 3.], quaternion=Q))
    key = 'turnReleaseRevision'
    monkeypatch.delenv('RESECTIONLAB_NATIVE_TURN_RELEASE', raising=False)
    assert key not in _native_goal(move)['parameters']
    monkeypatch.setenv('RESECTIONLAB_NATIVE_TURN_RELEASE', '2')
    assert _native_goal(move)['parameters'] == {'releasePush': 1., key: 2.}
    assert _native_goal(dict(move, parameters={key: 1.}))['parameters'][key] == 1.
    for other in (dict(move, pivot=[0., 0., 1.]), dict(move, parameters={'releasePush': 0.}), dict(move, parameters={'pressN': 2.}),
                  dict(move, parameters={'steeringRevision': 2}), dict(kind='steer', slot='left', velocityMmPerSecond=[0., 0., 1.]),
                  dict(kind='apply', slot='right'), dict(kind='withdraw', slot='left')):
        assert key not in _native_goal(other).get('parameters', {})


def test_the_scene_keeps_the_stroke_law_and_the_bring_path_a_session_declares_and_says_neither_otherwise(monkeypatch):
    from resectionlab.physics_episode import _native_goal
    goal = {'kind': 'steer', 'slot': 'right', 'parameters': {'stroke': 4., 'releasePush': 1.}}
    assert _native_goal(goal) is goal           # the goal goes to the world with the law it was given
    monkeypatch.delenv('RESECTIONLAB_NATIVE_BLADE_STROKE', raising=False)
    assert physics_world.blade_stroke() == 0
    for value in ('2', '3', '4', '5'):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE_STROKE', value)
        assert physics_world.blade_stroke() == int(value)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE_STROKE', '6')
    with pytest.raises(ValueError, match='BLADE_STROKE'):
        physics_world.blade_stroke()


def test_a_live_goal_names_the_irrigators_flow_and_the_release_of_a_lean():
    from resectionlab.physics_episode import _native_goal
    goal = {'kind': 'apply', 'slot': 'right', 'parameters': {'depthMm': 2., 'flowMm3PerSecond': 20.}}
    mapped = _native_goal(goal)
    assert mapped['parameters'] == {'depthMm': 2., 'flowMm3PerSecond': 20., 'irrigationMlPerMin': 1.2}
    assert goal['parameters'] == {'depthMm': 2., 'flowMm3PerSecond': 20.}, 'the goal itself is not edited'
    named = {'kind': 'apply', 'slot': 'right', 'parameters': {'flowMm3PerSecond': 20., 'irrigationMlPerMin': 3.}}
    assert _native_goal(named) is named
    for other in ({'kind': 'place', 'slot': 'left'}, {'kind': 'apply', 'slot': 'left', 'parameters': {'aspiration': .5}},
                  {'kind': 'apply', 'slot': 'left', 'parameters': {'flowMm3PerSecond': -1.}},
                  {'kind': 'steer', 'slot': 'left', 'parameters': {'pressN': .02}}):
        assert _native_goal(other) is other
    for kind in ('steer', 'move', 'withdraw'):
        assert _native_goal({'kind': kind, 'slot': 'left'}) == {'kind': kind, 'slot': 'left', 'parameters': {'releasePush': 1.}}
    for kind in ('release', 'letGo'):
        assert _native_goal({'kind': kind, 'slot': 'left'}) == {'kind': kind, 'slot': 'left', 'parameters': {'handBack': 1.}}
    from resectionlab import physics_world
    physics_world.module().validate_goal(mapped)     # the native world takes the mapped goal


@pytest.mark.parametrize('name', ['cortical_probe', 'subcortical_probe'])
def test_native_probe_contact_without_coagulation(name):
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX
    from resectionlab.surgical_tools import TOOLS
    from test_physics_fluid import cavity_block, hands
    params = dict(radiusMm=1., operativeToolProfileV1=PROFILE_INDEX[name],
                  operativeToolAssemblyRevision=2, jawOpeningMm=0.)
    engine = SimpleNamespace(_operative=True, parameters=lambda slot: params)
    _, scene = cavity_block(tools=[physics_world._instrument_input(engine, name, TOOLS[name])])
    world = physics_world.module().World(scene, hands(right=(name, [12., 12., 3.5]), active=False))
    world.set_goal(dict(kind='apply', slot='right', seconds=.1))
    for _ in range(4):
        sample = world.tick()['outcomes'][0]['tipSample']
        assert sample['contact'] and sample['contactClasses'] and sample['cells']
    assert world.fluid.ledger()['electricalJ'] == 0.


def test_navigation_ball_replaces_only_the_pointer_and_rests_at_its_reported_pole(monkeypatch):
    from resectionlab.surgical_tools import NAVIGATION_POINTER, OPERATIVE_TOOLS, navigation_pointer_parameters
    from test_physics_cutting import hands, soft_block

    params = navigation_pointer_parameters({'jawOpeningMm': 0.}, 3)
    engine = SimpleNamespace(_operative=True, parameters=lambda slot: params)
    name = 'navigation_pointer'
    monkeypatch.delenv('RESECTIONLAB_NATIVE_POINTER', raising=False)
    old = physics_world._instrument_input(engine, name, NAVIGATION_POINTER)
    probe = physics_world._instrument_input(engine, 'cortical_probe', OPERATIVE_TOOLS['cortical_probe'])
    assert old['toolShape'] == probe['toolShape']
    assert [s['radius'] for s in probe['toolShape']['parts'] if s['role'] == 'working'] == [.32, .32]
    monkeypatch.setenv('RESECTIONLAB_NATIVE_POINTER', '2')
    assert physics_world._instrument_input(engine, 'cortical_probe', OPERATIVE_TOOLS['cortical_probe']) == probe
    tool = physics_world._instrument_input(engine, name, NAVIGATION_POINTER)
    shape = tool['toolShape']
    assert shape['profileId'] == name and tool['pointerGeometryRevision'] == 2
    tip, = (s for s in shape['parts'] if s['role'] == 'working')
    assert tip['a0'] == tip['b0'] == (0., 0., -1.25) and tip['radius'] == 1.25
    assert not any(tip['a1'] + tip['b1']) and tool['electrodePowerW'] == 0.
    native = physics_world.module()
    scene = soft_block(dict(bluntRevision=2., punctureStrengthMPa=.010), young=866., tools=[tool])
    monkeypatch.delenv('RESECTIONLAB_NATIVE_POINTER')
    assert next(t for t in scene.instruments if t['id'] == name)['numbers']['pointerGeometryRevision'] == 2
    assert scene.tool_shape(name)['profileId'] == name
    assert physics_world._instrument_input(engine, name, NAVIGATION_POINTER) == old
    world = native.World(scene, hands(right=(name, (8., 8., 10.2))), 40.)
    world.soft.set_parameters(dict(workers=2))
    world.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
    world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=[0., 0., -1.]))
    for _ in range(200):
        world.tick()
        if np.linalg.norm(world.contact.hand('right')['softForceN']) >= .00495:
            break
    world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=[0., 0., 0.],
                        parameters=dict(pressN=.005, pressDirZ=-1.)))
    for _ in range(20):
        world.tick()
    assert np.linalg.norm(world.contact.hand('right')['softForceN']) == pytest.approx(.005, abs=.00025)
    checkpoint = world.snapshot()
    for trial in range(2):
        if trial:
            world.restore(checkpoint)
        world.set_goal(dict(slot='right', kind='apply', seconds=.025))
        sample = world.tick()['outcomes'][0]['tipSample']
        assert sample['contact'] and sample['tipRasMm'] == pytest.approx(world.hands()[1]['position'])
        if trial:
            assert world.digest() == prior
        prior = world.digest()
    ledger = world.cutting.ledger()
    # A blunt overload remains visible. A 5 mN rest is not a safety criterion.
    assert set(ledger['lacerated'].values()) == {256} and not ledger['removedByLabel']


def test_native_bipolar_outcome_reports_each_ticks_delivered_heat():
    from test_physics_fluid import bipolar, cavity_block, hands
    tool = {**bipolar(), 'effect': 'coagulate'}
    _, scene = cavity_block(tools=[tool])
    world = physics_world.module().World(scene, hands(right=(tool['id'], [12., 12., 3.5]), active=False))
    world.set_goal(dict(kind='apply', slot='right', seconds=.1))
    delivered = 0.
    for _ in range(4):
        row = world.tick()['outcomes'][0]
        assert not row['effectReason']
        delivered += row.get('electricalJ', 0.)
    assert delivered > 0 and delivered == pytest.approx(world.fluid.ledger()['electricalJ'])


def test_native_tip_readout_supplied_site_and_missing_evidence():
    from resectionlab.physics_episode import _tip_readout
    evidence = {'cell': 42, 'probe': 'cortical', 'result': 'positive', 'uncertainty': 'fixture'}
    engine = SimpleNamespace(scene=SimpleNamespace(properties={'functionalEvidence': [evidence]}),
                             _navigation=None, parameters=lambda slot: slot['parameters'])
    sample = dict(instrument='cortical_probe', tipRasMm=[1., 2., 3.], cells=[42], removed=[],
                  parameters={'amplitudeMa': 3.}, contact=True, contactClasses=2)
    reading = _tip_readout(engine, sample)
    assert reading['evidence'] == [evidence] and reading['result'] == 'supplied_evidence'
    assert reading['parameters'] == sample['parameters']
    for change in ({'instrument': 'subcortical_probe'}, {'cells': []}):
        assert _tip_readout(engine, {**sample, **change})['result'] == 'unknown'
    engine.scene.properties.clear()
    assert _tip_readout(engine, sample)['result'] == 'unknown'


@needs_real_start
def test_native_tray_outcomes(tmp_path):
    """Exercise Space for the entire started catalogue, including tools missing a native action.

    Use the same empty space for each tool: a law can report no purchase, but exchanging or
    moving a tool alone is not evidence of its advertised effect. Run with -s to print the ledger.
    """
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                        practiceHistory='selected', retainBaseline=True)
        runner, thread, events, out = run_native(session, identity, reply)
        tools = next(e['instruments'] for e in events if e['kind'] == 'started')

        def send(kind, **fields):
            seq = runner.post('setGoal', goal=dict(slot='right', kind=kind, **fields))
            assert seq
            wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events), 30)
            end = next(e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq)
            rows = [r for e in events if e['kind'] == 'inputEffects' for r in e['effects'] if r['inputSeq'] == seq]
            assert rows and all(r['operation'] == kind for r in rows), (name, kind, end, rows)
            reasons = {r.get('noEffectReason') or r.get('gripReason') or r.get('holding') or
                       r.get('removalLaw') or ('liquid' if r.get('liquidChanged') else r['status']) for r in rows}
            print(name, kind, end['status'], sorted(reasons))
            if kind == 'apply' and name in ('navigation_pointer', 'cortical_probe', 'subcortical_probe'):
                for row in rows:
                    reading = row['readout']
                    assert reading['tipRasMm'] == [1., 2., 300.]
                    assert not reading['contact'] and not reading['contactClasses'] and not reading['cells']
                    if name == 'navigation_pointer':
                        assert reading['kind'] == 'navigation' and len(reading['reportedImageRasMm']) == 3
                        assert reading['registration']['evidenceClass'] == 'assumed-research'
                    else:
                        assert reading['probe'] == name.removesuffix('_probe')
                        assert reading['kind'] == 'model-estimate' or reading['result'] == 'unknown'
            if kind in ('exchange', 'place'):
                assert end['status'] == 'done'
            return reasons

        missing = set()
        in_air = {'cusa', 'scalpel', 'micro_scissors', 'dural_scissors'}
        # HandKeys in sandbox.ts: Space closes jaws, G is a distinct retained
        # action (momentary suction), and only the three graspers have X.
        for name, tool in tools.items():
            send('exchange', instrument=name)
            send('place', pose=pose(1., 2., 300.))
            params = dict(tool['defaultParameters'])
            effect = tool['effect']
            if effect in ('grasp', 'coagulate', 'transect', 'sheet_cut'):
                params['jawOpeningMm'] = 0
            reasons = send('apply', parameters=params, seconds=.1)
            if name in in_air:
                assert reasons == {'NO_TISSUE_IN_CUTTING_REGION'}
            elif name in ('cranial_drill', 'craniotome'):
                assert reasons == {'NO_CUTTER_FEED'}
            elif effect == 'grasp':
                assert reasons == {'NO_MATERIAL_BETWEEN_JAWS'}
            elif name == 'brain_retractor':
                assert reasons == {'NO_TISSUE_WITHIN_REACH'}
            elif name == 'frazier_suction':
                assert reasons == {'NO_LIQUID_AT_MOUTH'}
            elif name == 'bipolar_forceps':
                assert reasons == {'NO_ELECTRODE_HEAT_DELIVERED'}
            elif name in ('dissector', 'periosteal_elevator'):
                assert reasons == {'NO_INTERFACE_SWEPT'}
            elif name in ('needle_driver', 'raney_clip_applier'):
                assert reasons == {'NO_OPPOSED_PURCHASE'}
            elif name == 'fixation_driver':
                assert reasons == {'NO_FIXED_PURCHASE'}
            elif name == 'dressing_forceps':
                assert reasons == {'NO_COVERED_SURFACE'}
            elif name == 'irrigation':
                assert 'liquid' in reasons
            if 'NOT_YET_NATIVE' in reasons:
                missing.add(name)
            if effect in ('grasp', 'retract', 'suction'):
                take = {'grasp': 'grasp', 'retract': 'hold', 'suction': 'activate'}[effect]
                assert 'NOT_YET_NATIVE' not in send(take, parameters=params)
                if effect == 'grasp':
                    assert 'NOT_YET_NATIVE' not in send('extract')
                assert 'NOT_YET_NATIVE' not in send('deactivate' if effect == 'suction' else 'release')
        runner.post('stopEpisode')
        thread.join(60)
        assert out['summary']['engine'] == 'native' and out['summary']['status'] == 'stopped'
        assert out['summary']['unsupportedFields'] == {}
        print('NOT_YET_NATIVE', sorted(missing))
        assert in_air | {'irrigation'} <= tools.keys()
        assert not missing
    finally:
        session.close()


@needs_real_start
def test_irrigating_adds_liquid_to_the_ledger_a_view_reads(tmp_path):
    """The irrigator's Space (an ``apply`` with the desktop's flow) reaches the fluid family on the real start: the liquid
    ledger a view reports grows and the effect row says what was irrigated, not that the control is not native."""
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                        practiceHistory='selected', retainBaseline=True)
        runner, thread, events, out = run_native(session, identity, reply)
        at = runner._runner.frame()['hands'][1]
        exchange = runner.post('setGoal', goal={'kind': 'exchange', 'slot': 'right', 'instrument': 'irrigation'})
        wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == exchange for e in events), 30)
        apply = runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'seconds': 1.,
                                             'parameters': {'depthMm': 2., 'flowMm3PerSecond': 20.}})
        wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == apply for e in events), 60)
        seq = runner.post('requestView', fields=['fluid', 'nativeWorldV1'])
        wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == seq for e in events), 60)
        view = next(e for e in events if e['kind'] == 'view' and e['inputSeq'] == seq)['view']
        rows = [row for e in events if e['kind'] == 'inputEffects' for row in e['effects'] if row['inputSeq'] == apply]
        runner.post('stopEpisode')
        thread.join(60)
        ledger = view['nativeWorldV1']['fluidLedger']
        assert at['instrument'] == 'cusa' and at['inserted']
        assert ledger['addedMm3'] > 0 and view['fluid']['liquid']['volumeMm3'] > 0, (ledger, rows[:3])
        assert any(row.get('irrigatedMm3', 0) > 0 and row.get('liquidChanged') for row in rows), rows[:3]
        assert not any(row.get('noEffectReason') == 'NOT_YET_NATIVE' for row in rows)
    finally:
        session.close()


@needs_real_start
def test_a_reset_after_a_cut_and_a_hold_keeps_no_edit_hold_or_pending_input(tmp_path):
    """Reset on the real start, as the sidecar does it (stop, ``resetPractice``, a new episode), with a move posted in the
    same tick: tissue removed by the CUSA, the retractor's hold and the pending move are all gone, and the world is the
    first episode's baseline byte for byte."""
    site = json.loads((SANDBOX_START.parent / 'registered-site.json').read_text())
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                        practiceHistory='selected', retainBaseline=True)
        runner, thread, events, out = run_native(session, identity, reply)

        def view():
            seq = runner.post('requestView', fields=['removed', 'holds', 'nativeWorldV1'])
            wait_for(lambda: any(e['kind'] == 'view' and e['inputSeq'] == seq for e in events), 120)
            return next(e for e in events if e['kind'] == 'view' and e['inputSeq'] == seq)['view']

        def hands():
            return [{k: hand[k] for k in ('instrument', 'position', 'quaternion', 'inserted', 'active', 'holding')}
                    for hand in runner._runner.frame()['hands']]

        def goal(kind, slot, **fields):
            seq = runner.post('setGoal', goal={'kind': kind, 'slot': slot, **fields})
            wait_for(lambda: any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events), 60)
            assert next(e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq)['status'] == 'done', kind

        start, baseline, start_hands = view(), runner._runner.baseline(), hands()
        first = start['nativeWorldV1']
        quat = start_hands[1]['quaternion']
        axis = np.array(physics_clearance.shaft_axis(quat))
        side = np.cross(axis, [0., 0., 1.])
        side /= np.linalg.norm(side)
        pia, cut = np.array(site['posedPiaRasMm']), {'amplitude': 1., 'aspiration': .5}
        at = lambda point: {'position': point.tolist(), 'quaternion': quat}  # noqa: E731
        goal('activate', 'right', parameters=cut)
        goal('move', 'right', pose=at(pia + 3. * axis), apply=True, parameters=cut, speedMmPerSecond=2.)
        goal('deactivate', 'right')
        goal('withdraw', 'right')
        goal('exchange', 'left', instrument='brain_retractor')
        goal('place', 'left', pose=at(pia - 6. * side - 3.5 * axis))
        goal('move', 'left', pose=at(pia - 6. * side + .5 * axis), speedMmPerSecond=3.)
        goal('hold', 'left')
        worked = view()
        # ``removed`` lists every empty cell, the prepared exposure's included.
        assert worked['nativeWorldV1']['removedSubSamples'] > first['removedSubSamples'] and len(worked['removed']) > len(start['removed'])
        assert worked['holds']['left']['kind'] == 'placed'
        cuts = [r for e in events if e['kind'] == 'inputEffects' for r in e['effects'] if r['removedSubSamples']]
        names = {region['name'] for region in session.surgical_sessions[identity][1].scene.regions}
        assert cuts and all(sum(r['removedByLabel'].values()) == r['removedSubSamples'] and set(r['removedByLabel']) <= names for r in cuts)
        pending = runner.post('setGoal', goal={'kind': 'move', 'slot': 'right', 'pose': at(pia), 'speedMmPerSecond': 2.})
        runner.stop('reset')
        thread.join(60)
        assert [(e['status'], e['reason']) for e in events if e['kind'] == 'goal' and e['setSeq'] == pending] == \
            [('cancelled', 'reset')]
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resetPractice',
                        expectedEpisodeId=reply['branchId'], practiceHistory='selected')
        runner, thread, events, out = run_native(session, identity, reply, episode='native-b')
        wait_for(lambda: runner._runner.frame()['revision'] >= 20)     # ticks in which a leaked input would act
        after = view()
        world = after['nativeWorldV1']
        assert runner._runner.baseline() == baseline and world['baselineDigest'] == first['baselineDigest']
        assert after['removed'] == start['removed'] and world['removedSubSamples'] == first['removedSubSamples']
        assert after['holds'] == {} and world['placed'] == [] and hands() == start_hands
        assert not [e for e in events if e['kind'] in ('goal', 'inputEffects')]
        runner.post('stopEpisode')
        thread.join(60)
    finally:
        session.close()


def test_closing_a_session_ends_an_episode_its_client_never_stopped(thermal):
    """A client that raises with an episode running must still be able to exit: its episode runs on a thread the
    interpreter waits for, so ``BridgeSession.close`` stops it."""
    open_session, child = thermal
    session, identity = open_session('s')
    runner, thread, events, out = run_native(session, identity, child(session))
    wait_for(lambda: runner._runner.frame()['revision'] >= 4)
    session.close()
    thread.join(10)
    assert not thread.is_alive() and runner.finished.is_set() and out['summary']['status'] == 'stopped'


def test_native_untraced_writer_retains_no_per_unit_history(monkeypatch):
    import os

    monkeypatch.delenv('RESSECTIONLAB_EPISODE_LATENCY', raising=False)
    read, write = os.pipe()
    writer = stream.StreamWriter(write)
    try:
        send, _ = writer.native_delivery()
        for _ in range(100):
            send(stream.UNIT, b'u')
        send(stream.FIELD, b'f')
        send(stream.END, b'e')
        writer.flush()
        assert writer.failure is None
        assert os.read(read, 1024) == b'u' * 100 + b'fe'
        assert writer.stats == []
        writer.put(stream.POSE, b'p')  # a subsequent ordinary loop still reports its timings
        writer.flush()
        assert [r['kind'] for r in writer.stats] == [stream.POSE]
    finally:
        writer.close()
        os.close(read)
        os.close(write)


def test_native_stalled_writer_holds_one_successor_per_lane_and_drains_before_end(monkeypatch):
    import os

    monkeypatch.setenv('RESSECTIONLAB_EPISODE_LATENCY', '1')
    read, write = os.pipe()
    waiting, release = threading.Event(), threading.Event()
    writer = stream.StreamWriter(write)

    def block():
        waiting.set()
        assert release.wait(5)
        return b'busy '

    try:
        writer.put(stream.POSE, block)
        assert waiting.wait(5)
        send, skipped = writer.native_delivery()
        for n in range(100):
            send(stream.POSE, f'P{n} '.encode())
            send(stream.FIELD, f'F{n} '.encode())
        send(stream.POSE, b'P100 ')
        assert writer._queue.qsize() == 2
        send(stream.END, b'end')
        release.set()
        writer.flush()
        assert writer.failure is None
        assert os.read(read, 1024) == b'busy F99 P100 end'
        assert skipped == {'pose': 100, 'field': 99}
        assert max(row['depth'] for row in writer.stats) <= 2
    finally:
        release.set()
        writer.close()
        os.close(read)
        os.close(write)


def test_native_stable_keys_match_full_join_bytes_and_never_change_the_old_base():
    fields = NativeFields()
    field = stream.DEFORMATION_ROWS
    rng = np.random.default_rng(77)
    reference = {}
    for revision in range(1, 61):
        full = revision % 10 == 1
        ids = np.arange(100) if full or revision % 5 == 2 else np.sort(rng.choice(100, 24, replace=False))
        deleted = np.setdiff1d([0, 4, 9], ids) if revision % 5 == 4 else np.array([], dtype=int)
        values = rng.normal(size=(len(ids), 3))
        values[0, 0] = -0. if revision % 2 else 0.
        held = fields.rows.get(field)
        before = None if held is None else tuple(a.tobytes() for a in held)
        assert fields.take(dict(name='deformation', revision=revision, keys=ids, deleted=deleted,
                                type='f64', rows=values, width=3, full=full)) == field
        if full:
            reference.clear()
        for i in deleted:
            reference.pop(i, None)
        reference.update(zip(ids, values))
        keys, rows = fields.buffer(field)
        assert keys.tolist() == sorted(reference)
        assert rows.tobytes() == np.array([reference[i] for i in keys]).tobytes()
        if held is None:
            continue
        assert tuple(a.tobytes() for a in held) == before
        if np.array_equal(held[0], keys) and not deleted.size:
            assert keys is held[0]
        fast = stream.record(field, revision, (keys, rows), (revision - 1, held))
        joined = stream.record(field, revision, (keys.copy(), rows), (revision - 1, held))
        assert stream._record_section(fast) == stream._record_section(joined)


def test_native_signed_wall_folds_edits_until_the_display_fence():
    out, frames = _publication(NativeFields())
    out.fence_cuts = True
    publication = physics_world.module().Publication()
    reader = EpisodeConsumer()
    for i in range(1, 4):
        publication.replace('materialBoundaryV1', 'u32', np.arange(i), np.full((i, 35), i, dtype='<u4'), i)
        assert out.ingest(publication.take(), i)
        if i == 1:
            out._send_fields(i)
            assert _deliver(reader, frames) == i
            frames.clear()
        else:
            assert not out.publisher.due(i)
    assert out.publisher.ack(1)
    assert out.publisher.due(4)
    out._send_fields(4)
    assert _deliver(reader, frames) == 4
    keys, values = reader.buffers[stream.WALL][1]
    assert keys.tolist() == [0, 1, 2]
    assert np.all(values == 3)


@pytest.mark.parametrize('window', [1, 2, 3])
def test_ordered_native_units_keep_a_sent_base_across_stalls_and_pause(thermal, monkeypatch, window):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_UNIT_WINDOW', str(window))
    monkeypatch.setenv('RESSECTIONLAB_EPISODE_LATENCY', '1')
    if window == 2:
        from resectionlab import reference_paths

        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'episode-ordered-unit'}))
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner = NativeEpisodeRunner('ordered')
    runners.append(runner)
    events, frames, summaries = [], [], []
    args = dict(caseHash=identity, expectedEpisodeId=reply['branchId'], expectedStateId=reply['view']['stateId'],
                stateStream=True, **({'poseLaneVersion': 1} if window == 2 else {}))
    thread = threading.Thread(target=lambda: summaries.append(runner.run(
        session, args, events.append, lambda kind, data: frames.append((kind, data)))))
    thread.start()
    wait_for(lambda: len(frames) >= window)
    assert next(e for e in events if e['kind'] == 'started')['unitWindow'] == window
    wait_for(lambda: runner._runner.revision >= window + 3)
    assert len(frames) == window
    runner.post('episodeAck', revision=999999)
    runner.post('episodeAck', revision=stream.parse_header(frames[0][1])[3])
    runner.post('episodeAck', revision=stream.parse_header(frames[0][1])[3])
    wait_for(lambda: len(frames) > window)
    runner.post('pauseEpisode')
    wait_for(lambda: any(e['kind'] == 'paused' for e in events))
    assert len(frames) == window + 1
    runner.post('episodeAck', revision=stream.parse_header(frames[1][1])[3])
    runner.post('resumeEpisode')
    wait_for(lambda: len(frames) >= window + 2)
    runner.post('stopEpisode')
    thread.join(30)
    assert summaries[0]['status'] == 'stopped' and summaries[0]['unitOccupancy'][window] > 0
    assert [k for k, _ in frames[-2:]] == [stream.FIELD, stream.END]
    consumer = EpisodeConsumer()
    last = 0
    for kind, data in frames[:-2]:
        assert kind == stream.UNIT
        _, offset, _, revision, quantum, seq, episode = stream.parse_header(data)
        assert revision == quantum and revision > last
        pose = stream.parse_header(data, offset)
        assert pose[0] == stream.POSE and pose[3:] == (revision, quantum, seq, episode)
        field = data[offset + pose[1] + pose[2]:]
        head = stream.parse_header(field)
        assert head[0] == stream.FIELD and head[3:] == pose[3:]
        assert consumer.take(field[head[1]:]) == revision
        last = revision
    assert _deliver(consumer, frames[-2:]) == summaries[0]['ticks'] + 1
    assert stream.parse_header(frames[window][1])[3] >= window + 3


def test_zero_travel_move_requires_unchanged_native_orientation_and_position():
    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(episode_id='e', _measure_latency=False, _lock=threading.Lock(),
                                _pending_cancels={}, _seqmap={})
    pub.sampled = set()
    events = []
    pub.emit = events.append
    hand = dict(slot='right', instrument='cusa', position=[1., 2., 3.], quaternion=Q)
    outcome = dict(slot='right', operation='move', status='accepted', inputSeq=2, reasonCode=None, movedMm=0.)
    frame = dict(hands=[hand], outcomes=[outcome], control=False, revision=5, goalEvents=[], lastAppliedInputSeq=2)

    def report(before):
        pub._report(frame, before)
        return events[-1]['effects'][0]

    assert 'noEffectReason' not in report(None)
    assert report(frame)['noEffectReason'] == 'NO_POSE_CHANGE'
    hand['contact'] = True
    assert report(frame)['noEffectReason'] == 'CONTACT_NO_TRAVEL'
    rotation = report({'hands': [dict(hand, quaternion=[1., 0., 0., 0.])]})
    assert rotation['rotated'] and 'noEffectReason' not in rotation
    # A blade held by contact and asked to turn ends 2e-6 rad on: nothing that could be drawn.
    def by(half):
        return {'hands': [dict(hand, quaternion=[np.sin(half), 0., 0., np.cos(half)])]}
    held = report(by(1e-6))
    assert held['noEffectReason'] == 'CONTACT_NO_TRAVEL' and 'rotated' not in held
    assert report(by(1e-4))['rotated']
    outcome.update(status='partial', reasonCode='CONTACT_FORCE_LIMIT')
    assert report(frame)['noEffectReason'] == 'CONTACT_FORCE_LIMIT'


@pytest.mark.parametrize('instrument', ['scalp_hook', 'stay_suture'])
def test_stay_release_followed_by_held_apply_keeps_the_release_and_real_miss(instrument):
    pub, _ = _publication({})
    pub.owner._lock, pub.owner._pending_cancels, pub.owner._seqmap = threading.Lock(), {}, {}
    pub._stay_tools = {instrument}
    pub.emit = (events := []).append
    hand = dict(slot='right', instrument=instrument, inserted=True, holding=None)
    outcome = dict(slot='right', operation='apply', status='accepted', inputSeq=1, reasonCode=None, movedMm=.125)
    previous = None

    def press(**changes):
        nonlocal previous
        frame = dict(hands=[hand], outcomes=[{**outcome, **changes}], control=False, revision=3,
                     goalEvents=[], lastAppliedInputSeq=2)
        pub._report(frame, previous)
        previous = frame
        return events[-1]['effects'][0]

    assert press(effect='stay')['placedDevice'] == 'stay'
    for _ in range(2):
        repeated = press(inputSeq=2, movedMm=0.)
        assert repeated.get('noEffectReason') == 'TOOL_STATE_ALREADY_SET'
        assert not repeated.get('toolStateChanged')
    assert press(status='refused', reasonCode='NO_PURCHASE')['noEffectReason'] == 'NO_PURCHASE'
    hand['instrument'] = 'unsupported'
    assert press()['noEffectReason'] == 'NOT_YET_NATIVE'


def test_a_navigation_pointer_that_touches_is_read_without_a_key():
    from resectionlab import surgical_navigation as navigation
    from test_surgical_navigation import small_scene
    engine = SimpleNamespace(scene=small_scene(navigationV1=navigation.default_property()))
    engine._navigation = navigation.declaration(engine.scene)
    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(episode_id='e', _measure_latency=False, _lock=threading.Lock(), _pending_cancels={}, _seqmap={},
                                _jaw_moves=set())
    pub.engine, pub.sampled, pub.emit = engine, set(), (events := []).append
    hand = dict(slot='right', instrument='navigation_pointer', position=[3., 4., 5.], quaternion=Q, inserted=True, contact=True)
    outcome = dict(slot='right', operation='steer', status='accepted', inputSeq=2, reasonCode=None, movedMm=.4)

    def readout(status='accepted', **state):
        pub._report(dict(hands=[{**hand, **state}], outcomes=[{**outcome, 'status': status}], control=False, revision=5, goalEvents=[],
                         lastAppliedInputSeq=2))
        return events[-1]['effects'][0].get('readout')

    # What the system reports is the tip through the declared registration, not the tip: the scene says the two differ.
    for tip in ([3., 4., 5.], [6., 2., 7.]):
        reported = readout(position=tip)['reportedImageRasMm']
        assert reported == pytest.approx(navigation.registration(engine).to_image(tip)) and reported != pytest.approx(tip)
    assert readout('partial')['contact'] is True
    # Clear of tissue, out of the field, refused, or another tool: no reading of its own.
    assert not any((readout(contact=False), readout(inserted=False), readout('refused'), readout(instrument='cusa')))


DWELL, STEER = {'kind': 'apply', 'slot': 'right'}, {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., 4.], 'apply': True}


@pytest.mark.parametrize('first, sampled, second, dropped', [
    (DWELL, 0, STEER, True),
    (DWELL, 0, {'kind': 'move', 'slot': 'right', 'pose': pose(6., 0., 5.), 'apply': True}, True),
    (DWELL, 1, STEER, False),                                      # a tick ran it: ended as before, not dropped
    (dict(DWELL, seconds=.05), 0, STEER, False),
    ({'kind': 'withdraw', 'slot': 'right', 'distanceMm': .5}, 0, STEER, False),
    (DWELL, 0, dict(STEER, apply=False), False),                   # the device off
    (DWELL, 0, STEER, None),                                       # native-dwell-waits
])
def test_a_live_feed_takes_the_place_of_a_dwell_no_tick_sampled(monkeypatch, first, sampled, second, dropped):
    """The contract's Order of input, with the effect rows a client sees; the log replays to the same state under either selection."""
    import test_physics_world as free
    native = physics_world.module()
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'native-dwell-waits' if dropped is None else '')
    runner = native.Runner(free._scene(), free._hands(), 40., real_time=False)
    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(episode_id='e', _measure_latency=False, _lock=threading.Lock(), _pending_cancels={}, _seqmap={},
                                _apply_only=set())
    pub.sampled, pub.goal_ends, pub.emit = set(), [], (events := []).append

    def tick():
        runner.step(1)
        pub._report(runner.frame())
        return [r['inputSeq'] for e in events[-9:] if e['kind'] == 'inputEffects' and e['revision'] == runner.revision for r in e['effects']
                if r['status'] == 'accepted']
    runner.post({'command': 'setGoal', 'goal': {'kind': 'place', 'slot': 'right', 'pose': pose(6., 0., -5.)}})
    tick()
    one = runner.post({'command': 'setGoal', 'goal': first})
    for _ in range(sampled):
        assert tick() == [one]
    two = runner.post({'command': 'setGoal', 'goal': second})
    ran = [tick() for _ in range(6)]
    rows = [r for e in events if e['kind'] == 'inputEffects' for r in e['effects'] if r['inputSeq'] == one]
    ends = [(e['status'], e['revision']) for e in events if e['kind'] == 'goal' and e['setSeq'] == one]
    assert len(ends) == 1 and [two] in ran           # each input ends once and the feed runs
    if dropped:
        assert ran[0] == [two] and ends == [('replaced', 2)]
        assert rows == [{'inputSeq': one, 'slot': 'right', 'status': 'superseded', 'noEffectReason': 'REPLACED_BEFORE_TICK'}]
    else:
        assert rows and all(r['status'] == 'accepted' for r in rows) and (ran[0] == [two]) == bool(sampled)
    log = runner.command_log()
    assert [c['goal'].get('overDwell', False) for _, _, c in log] == [False] * (len(log) - 1) + [bool(dropped)]
    for paths in ('', 'native-dwell-waits'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        again = native.World(free._scene(), free._hands(), 40.)
        for revision in range(runner.revision):
            for at, seq, command in log:
                if at == revision:
                    again.set_goal(command['goal'], seq)
            again.tick()
        assert again.digest() == runner.digest()


def test_native_dry_suction_keeps_the_fluid_reason_during_passive_contact_motion():
    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(episode_id='e', _measure_latency=False, _lock=threading.Lock(),
                                _pending_cancels={}, _seqmap={}, _apply_only={2})
    pub.sampled = set()
    events = []
    pub.emit = events.append
    hand = dict(slot='right', instrument='frazier_suction', position=[1., 2., 3.], quaternion=Q)
    outcome = dict(slot='right', operation='apply', status='accepted', inputSeq=2, reasonCode=None,
                   movedMm=.00015, effectReason='NO_LIQUID_AT_MOUTH')
    frame = dict(hands=[hand], outcomes=[outcome], control=False, revision=5, goalEvents=[], lastAppliedInputSeq=2)
    pub._report(frame)
    assert events[-1]['effects'][0]['noEffectReason'] == 'NO_LIQUID_AT_MOUTH'
    outcome.update(inputSeq=3)
    pub._report(frame)
    assert 'noEffectReason' not in events[-1]['effects'][0]  # a moving hand
    outcome.update(inputSeq=2, liquidChanged=True)
    pub._report(frame)
    assert 'noEffectReason' not in events[-1]['effects'][0]


@pytest.mark.parametrize('new_sample_ready', [False, True])
def test_install_credit_between_ticks_releases_only_the_current_complete_sample(new_sample_ready):
    from collections import deque
    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(_lock=threading.Lock(), _pymail=deque([
        (9, 'episodeAck', {'revision': r}, None) for r in (2, 3, 3)]))
    pub.outstanding, pub.unit_window = {3}, 1
    pub.publisher = SimpleNamespace(last_sent=3)
    pub.frame, pub.input_seq = dict(revision=6, control=False, paused=False), 5
    sent = []
    pub._unit = lambda frame, seq, retry=False: sent.append((frame['revision'], seq, retry))
    pub._mail(acks_only=new_sample_ready)
    assert sent == ([] if new_sample_ready else [(6, 5, True)])
    assert not pub.outstanding


def test_first_removal_credit_is_opt_in_and_reversible(monkeypatch):
    from resectionlab import physics_episode as module
    monkeypatch.delenv('RESECTIONLAB_NATIVE_UNIT_WINDOW', raising=False)
    monkeypatch.delenv('RESECTIONLAB_NATIVE_REMOVAL_CREDIT', raising=False)
    monkeypatch.setattr(module.reference_paths, 'REFERENCE_PATHS', frozenset())
    assert module._native_unit_policy() == (1, False)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_REMOVAL_CREDIT', '1')
    assert module._native_unit_policy() == (2, True)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_UNIT_WINDOW', '2')
    assert module._native_unit_policy() == (2, False)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_UNIT_WINDOW', '1')
    monkeypatch.setattr(module.reference_paths, 'REFERENCE_PATHS', {'episode-single-credit'})
    assert module._native_unit_policy() == (1, False)


@pytest.mark.parametrize('reference', [False, True])
def test_pose_lane_does_not_silently_spend_the_first_removal_reservation(monkeypatch, reference):
    from resectionlab import reference_paths
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {'episode-pose-window-only'} if reference else set())
    owner = SimpleNamespace(_measure_latency=False, episode_id='e', unit_window=2,
                            removal_credit=True, pose_lane=True, applied_sequence=lambda seq: seq)
    runner = SimpleNamespace(take_poses=lambda serial: [dict(serial=serial, revision=serial, lastAppliedInputSeq=serial)])
    packets = []
    pub = _Publication(owner, None, runner, None, lambda kind, data: packets.append((kind, pub.frame['revision'])),
                       None, 'start', 0, 40)
    pub._pose = lambda frame, applied, skipped, independent=False: b'p' * 8
    pub._send_fields = lambda revision, bundled=False: b'f' * 8
    pub.publisher = SimpleNamespace(coalesced_frames=0, current={}, ack=lambda r: True, last_sent=0)

    def tick(revision, seq, removed=0):
        pub.frame = dict(serial=revision, revision=revision, control=False, paused=False,
                         outcomes=[dict(slot='right', inputSeq=seq, removedSubSamples=removed)])
        before = pub.last_cut_input.copy()
        pub._drain_poses(pub.frame)
        assert pub.last_cut_input == before  # a peek cannot consume the first loss
        pub._unit(pub.frame, seq)

    tick(1, 11)
    tick(2, 12)  # one occupied slot, second reserved
    tick(3, 12, 2)  # first removal, carried in the UNIT
    tick(4, 12, 4)  # both occupied
    pub.outstanding.remove(1)
    tick(5, 13, 1)  # a new cut before the whole pair has drained
    assert pub.outstanding == {3} and pub.extra_cuts == 1 and pub.pose_overflows == 0
    assert packets == ([(stream.UNIT, 1), (stream.UNIT, 3), (stream.POSE, 4)] if reference else
                       [(stream.UNIT, 1), (stream.POSE, 2), (stream.UNIT, 3), (stream.POSE, 4), (stream.POSE, 5)])


@pytest.mark.parametrize('credits', [(1, 3), (3, 1)])
def test_reserved_credit_drains_both_units_before_another_exception(credits):
    from collections import deque
    owner = SimpleNamespace(_measure_latency=True, episode_id='e', unit_window=2, removal_credit=True,
                            _lock=threading.Lock(), _pymail=deque())
    sent = []
    pub = _Publication(owner, None, None, None, lambda kind, data: sent.append(kind), None, 'start', 0, 40)
    published = []
    pub._pose = lambda frame, applied, skipped: b'p' * 8
    pub._send_fields = lambda revision, bundled=False: b'f' * 8

    def accept(revision):
        assert revision > pub.publisher.last_sent
        pub.publisher.last_sent = revision
        published.append(revision)
        return True

    pub.publisher = SimpleNamespace(coalesced_frames=0, current={}, ack=accept, last_sent=0)

    def tick(revision, seq, loss=0, slot='right'):
        pub.timings.append({'revision': revision})
        pub.frame = dict(revision=revision, control=False, paused=False,
                         outcomes=[dict(slot=slot, inputSeq=seq, removedSubSamples=loss)])
        pub._unit(pub.frame, seq)

    def retire(revision):
        owner._pymail.append((11, 'episodeAck', {'revision': revision}, None))
        pub._mail()

    tick(1, 30)
    tick(2, 31)
    tick(3, 31, 2)
    assert published == [1, 3] and pub.timings[-1]['extraRemovalCredit']
    tick(4, 31, 4)
    retire(credits[0])
    retire(credits[0])
    tick(5, 32, 5, 'left')
    assert published == [1, 3] and pub.timings[-1]['waitingForAck']
    retire(credits[1])
    assert published == [1, 3, 5] and pub.outstanding == {5}
    tick(6, 31, 7)
    tick(7, 32, 8, 'left')
    assert published == [1, 3, 5]  # still the same strokes
    tick(8, 33, 3)
    assert published == [1, 3, 5, 8] and len(sent) == 4 and pub.extra_cuts == 2
    assert pub.outstanding == {5, 8} and pub.publisher.coalesced_frames == 4


def test_credit_retry_timing_row_names_the_wall_it_sends():
    """A unit sent on a credit between ticks carries the newest wall; its fresh timing row must name it (A11)."""
    from resectionlab import surgical_state_stream as stream
    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(_measure_latency=True, episode_id='e')
    pub.timings, pub.outstanding, pub.unit_window, pub.occupancy = [], set(), 1, [0, 0]
    pub.pose_lane, pub.removal_credit = False, False
    pub.pose_row, pub.pose_resync, pub.units_sent = None, False, 0
    pub.envelope_bytes, pub.window = 0, {'bytes': 0}
    pub.publisher = SimpleNamespace(coalesced_frames=1, current={stream.WALL: (41, b'')}, ack=lambda revision: True)
    pub._pose = lambda frame, applied, skipped: b'p' * 8
    pub._send_fields = lambda revision, bundled=False: b'f' * 8
    sent = []
    pub.emit_binary = lambda kind, data: sent.append(kind)
    pub._unit(dict(revision=44, control=False), 7, retry=True)
    assert sent == [stream.UNIT]
    assert pub.timings[-1]['creditRetry'] and pub.timings[-1]['wallRevision'] == 41
    assert pub.timings[-1]['unitBytes'] > 0


def test_opt_in_keyboard_jaws_use_the_same_revision_as_an_explicit_finger(monkeypatch):
    from resectionlab.physics_episode import _native_goal
    monkeypatch.setenv('RESECTIONLAB_NATIVE_JAW_MOTION', '2')
    for fields in [dict(kind='move', apply=True), dict(kind='steer', apply=True), dict(kind='grasp'), dict(kind='apply')]:
        goal = {**fields, 'parameters': {'jawOpeningMm': 0.}}
        assert _native_goal(goal)['parameters']['jawMotionRevision'] == 2
        assert 'jawMotionRevision' not in goal['parameters']
        goal['parameters']['jawMotionRevision'] = 1
        assert _native_goal(goal)['parameters']['jawMotionRevision'] == 1
    assert 'jawMotionRevision' not in _native_goal(dict(kind='move'))['parameters']
    assert 'jawMotionRevision' not in _native_goal(dict(kind='move', parameters={'jawOpeningMm': 0.}))['parameters']


def test_untracked_native_outcome_does_not_read_or_report_a_mailbox_jaw_target():
    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(episode_id='direct', _measure_latency=False, _lock=threading.Lock(),
                                _pending_cancels={}, _seqmap={})
    pub.sampled, pub.goal_ends, pub.emit = set(), [], (events := []).append
    hand = dict(slot='right', instrument='tumor_forceps', position=[1., 2., 3.], quaternion=Q, jawOpeningMm=1.)
    outcome = dict(slot='right', operation='move', status='accepted', inputSeq=2, reasonCode=None, movedMm=0.)
    frame = dict(hands=[hand], outcomes=[outcome], control=False, revision=5, goalEvents=[], lastAppliedInputSeq=2)
    pub._report(frame, {'hands': [dict(hand, jawOpeningMm=2.)]})
    effect = events[-1]['effects'][0]
    assert effect['inputSeq'] == 2 and effect['noEffectReason'] == 'NO_POSE_CHANGE'
    assert 'jawTargetMm' not in effect and 'toolStateChanged' not in effect


@pytest.mark.parametrize('jaw_revision', [1, 2])
def test_stationary_jaw_effect_reports_actual_opening_including_under_load(jaw_revision):
    pub = _Publication.__new__(_Publication)
    owner = pub.owner = NativeEpisodeRunner('jaw')
    owner._measure_latency = True
    owner._runner = SimpleNamespace(post=lambda _: 2)
    owner._post_native(7, [dict(command='setGoal', goal=dict(kind='move', parameters=dict(
        jawMotionRevision=jaw_revision, jawOpeningMm=6. if jaw_revision == 2 else 1.5)))], None)
    pub.sampled, pub.goal_ends = set(), []
    events = []
    pub.emit = events.append
    hand = dict(slot='right', instrument='tumor_forceps', position=[1., 2., 3.], quaternion=Q,
                inserted=True, active=False, contact=True, jawOpeningMm=1.5)
    outcome = dict(slot='right', operation='move', status='accepted', inputSeq=2, reasonCode=None, movedMm=0.)
    frame = dict(hands=[hand], outcomes=[outcome], control=False, revision=5, goalEvents=[], lastAppliedInputSeq=2)

    def report(before):
        pub._report(frame, {'hands': [before]})
        return events[-1]['effects'][0]

    changed = report(dict(hand, jawOpeningMm=2.))
    assert changed['toolStateChanged'] and changed['acceptedHand']['jawOpeningMm'] == 1.5
    if jaw_revision == 2:
        assert changed['jawTargetMm'] == 6. and changed['jawOpeningMm'] == 1.5
        assert changed['jawTargetReached'] is False
    else:
        assert 'jawTargetMm' not in changed
    assert 'noEffectReason' not in changed and not changed.get('rotated') and changed['movedMm'] == 0.
    assert report(hand)['noEffectReason'] == 'CONTACT_NO_TRAVEL'
    assert 'toolStateChanged' not in report(dict(hand, instrument='other'))
    outcome.update(status='partial', reasonCode='CONTACT_FORCE_LIMIT')
    limited = report(dict(hand, jawOpeningMm=2.))
    assert limited['toolStateChanged'] and limited['contactStop'] == 'CONTACT_FORCE_LIMIT'

    outcome.update(status='accepted', reasonCode=None)
    frame['goalEvents'] = [dict(slot='right', kind='move', inputSeq=2, endSeq=2, status='done', reason='')]
    pub._report(frame, frame)
    assert not owner._jaw_moves
    frame['goalEvents'] = []
    # A remembered tray setting must not borrow an unrelated opening change.
    assert report(dict(hand, jawOpeningMm=2.))['noEffectReason'] == 'CONTACT_NO_TRAVEL'


def test_ordered_pose_ring_preserves_each_hand_without_changing_a_tick_or_reset():
    from test_physics_world import _hands, _scene, RATE

    scene = _scene()
    plain, lane = [physics_world.module().Runner(scene, _hands(), RATE, real_time=False, pose_lane=enabled)
                   for enabled in (False, True)]
    before = []
    for tick in range(1, 73):
        for runner in (plain, lane):
            if tick in (1, 11, 27, 50):
                for slot, speed in [('left', 4.), ('right', -3.)]:
                    runner.post({'command': 'setGoal', 'goal': {'kind': 'steer', 'slot': slot,
                                 'velocityMmPerSecond': [0., speed if tick != 11 else -speed, 0.]}})
            if tick == 30:
                runner.post({'command': 'reset'})
            runner.step(1)
        assert plain.digest() == lane.digest()
        before.append(plain.frame())
    assert plain.snapshot() == lane.snapshot()
    assert plain.take_poses(before[-1]['serial']) == []
    # The first eight older poses have expired. Splitting the drain at a
    # previous serial cannot pull a newer hand into the previous field.
    batch = lane.take_poses(before[19]['serial']) + lane.take_poses(before[-1]['serial'])
    assert len(batch) == 64
    assert lane.take_poses(before[-1]['serial']) == []
    for expected, pose in zip(before[-64:], batch, strict=True):
        for key in ('serial', 'revision', 'lastAppliedInputSeq', 'hands', 'placed'):
            np.testing.assert_equal(pose.get(key), expected.get(key))
        assert 0 < pose['poseGeometry'] <= pose['revision']
        assert pose['poseGeneration'] == (1 if pose['revision'] < 30 else 2)


def test_ordered_pose_lane_keeps_sending_while_the_only_install_credit_is_held(thermal, monkeypatch):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_UNIT_WINDOW', '1')
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner = NativeEpisodeRunner('pose-lane')
    runners.append(runner)
    events, frames, summaries = [], [], []
    args = dict(caseHash=identity, expectedEpisodeId=reply['branchId'], expectedStateId=reply['view']['stateId'],
                stateStream=True, poseLaneVersion=1)
    thread = threading.Thread(target=lambda: summaries.append(runner.run(
        session, args, events.append, lambda kind, data: frames.append((kind, data)))))
    thread.start()
    def revisions(kind):
        return [stream.parse_header(data)[3] for lane, data in frames if lane == kind]
    try:
        wait_for(lambda: len(revisions(stream.POSE)) >= 5)
        assert next(e for e in events if e['kind'] == 'started')['poseLaneVersion'] == 1
        first, = revisions(stream.UNIT)
        assert len(revisions(stream.POSE)) >= 5
        runner.post('episodeAck', revision=first)
        wait_for(lambda: len(revisions(stream.UNIT)) >= 2)
    finally:
        runner.post('stopEpisode')
        thread.join(30)
    summary, = summaries
    assert summary['status'] == 'stopped' and summary['poseOverflows'] == 0
    rows, units = revisions(stream.POSE), revisions(stream.UNIT)
    assert rows == sorted(set(rows)) and sorted({*rows, *units}) == list(range(1, summary['ticks'] + 1))
    assert first not in rows and summary['poseRows'] == len(rows) and summary['poses'] == summary['ticks']
    assert [k for k, _ in frames[-2:]] == [stream.FIELD, stream.END]
    consumer = EpisodeConsumer()
    for kind, data in frames[:-2]:
        if kind == stream.POSE:
            assert int.from_bytes(data[22:24], 'little') == 1
            continue
        assert kind == stream.UNIT
        _, offset, _, revision, *_ = stream.parse_header(data)
        pose = stream.parse_header(data, offset)
        field = data[offset + pose[1] + pose[2]:]
        assert consumer.take(field[stream.parse_header(field)[1]:]) == revision
    assert _deliver(consumer, frames[-2:]) == summary['ticks'] + 1


def test_pose_overflow_resumes_at_a_complete_unit_without_using_install_credit():
    from test_physics_world import _scene, _hands, RATE

    runner = physics_world.module().Runner(_scene(), _hands(), RATE, real_time=False, pose_lane=True)
    events, frames = [], []

    def offer(kind, data):
        revision = stream.parse_header(data)[3]
        if kind == stream.POSE and revision == 3:
            return False
        frames.append((kind, revision))

    owner = SimpleNamespace(episode_id='lane', _measure_latency=False, clock=time.perf_counter, unit_window=1,
                            pose_lane=True, applied_sequence=lambda n: n)
    pub = _Publication(owner, None, runner, events.append, offer, None, 's', 0, RATE)
    pub._send_fields = lambda revision, bundled: b'f'
    pub.publisher.ack = lambda r: True
    for tick in (1, 2, 3, 4, 5):
        runner.step(1)
        frame = runner.frame()
        pub._drain_poses(frame)
        if tick == 4:
            pub.outstanding.remove(1)
        pub._unit(frame, 0)
    assert frames == [(stream.UNIT, 1), (stream.POSE, 2), (stream.UNIT, 4), (stream.POSE, 5)]
    assert len(events) == 1 and (events[0]['kind'], events[0]['after'], events[0]['revision']) == ('poseOverflow', 2, 3)
    assert pub.pose_overflows == pub.pose_restarts == 1
    # With the same field held, a stopped reader can also overrun the native ring.
    runner.step(65)
    pub._drain_poses(runner.frame())
    assert events[-1]['after'] == 5 and events[-1]['revision'] == 7
    assert pub.outstanding == {4} and pub.pose_resync
    pub.outstanding.clear()
    pub._unit(runner.frame(), 0)
    assert frames[-1] == (stream.UNIT, 70)
    assert pub.pose_overflows == pub.pose_restarts == 2


def test_a_reset_while_paused_sends_restored_tissue_only_with_its_restored_hands():
    from test_physics_world import _hands, _scene, RATE

    runner = physics_world.module().Runner(_scene(), _hands(), RATE, real_time=False, pose_lane=True)
    frames = []
    owner = SimpleNamespace(episode_id='lane', _measure_latency=False, clock=time.perf_counter, unit_window=1,
                            pose_lane=True, applied_sequence=lambda n: n)
    pub = _Publication(owner, None, runner, lambda row: None, lambda kind, data: frames.append((kind, data)),
                       None, 's', 0, RATE)
    pub._send_fields = lambda revision, bundled: b'f'
    pub.publisher.ack = lambda r: True

    def turn():
        runner.step(1)
        frame = runner.frame()
        pub.frame = frame
        pub._drain_poses(frame)
        if not frame['control'] or frame['paused']:
            pub._unit(frame, 0)
        return frame

    assert turn()['revision'] == 1
    pub.outstanding.clear()
    runner.post({'command': 'pause'})
    runner.post({'command': 'reset'})
    paused = turn()
    assert paused['control'] and paused['revision'] == 1 and paused['poseGeometry'] == 2
    assert [kind for kind, _ in frames] == [stream.UNIT]
    runner.post({'command': 'resume'})
    first = turn()
    assert not first['control'] and first['poseGeneration'] == 2 and first['poseGeometry'] <= first['revision'] == 2
    assert [(kind, stream.parse_header(data)[3]) for kind, data in frames[1:]] == [(stream.UNIT, 2)]
