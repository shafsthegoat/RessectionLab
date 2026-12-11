"""The persistent revision-3 episode through the bridge (surgical_live_loop.EpisodeRunner).

Generated scenes only (the thermal control and the registered-cortex coupon); no acquired anatomy.
"""
import copy
import sys
import threading
import time
from pathlib import Path

import pytest

from resectionlab import surgical_state_stream as stream
from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_environment import SCHEMA
from resectionlab.surgical_episode_loop import CATCH_UP_POLICY, EpisodeLoop
from resectionlab.surgical_live_loop import FIELD_RESEND_TICKS, EpisodeConsumer, EpisodeRunner, FieldPublisher, \
    _field_sources, episode_field_payload
from resectionlab.surgical_practice import THERMAL

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
Q = [0., 0., 0., 1.]
HEAT = {'radiusMm': 1.5, 'power': 1., 'duty': 1.}


def request(session, operation, **args):
    return session.execute(operation, args, _Request('episode-bridge-test'), lambda *unused, **kw: None)


@pytest.fixture
def thermal(tmp_path, monkeypatch):
    """A saved thermal-control boundary, opened in fresh sessions; ``child(session)`` resumes it under revision 3."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    from resectionlab.imaging import save_case
    case, scene = make_case()
    engine = SurgicalEngine(scene)
    for field in ({'mechanicsRevision': 2}, {'clockRevision': 1}):
        assert engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, **field})['status'] == 'accepted'
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions, 'branchId': 'configured-start', 'position': 2,
              'parents': {'configured-start': None}, 'branches': {'configured-start': engine.snapshot()}}
    parent = tmp_path / 'parent.ressectionlab'
    save_case(case, parent, artifacts={'surgical_toolbox': record})
    sessions = []

    def open_session(name, path=parent):
        session = BridgeSession(tmp_path / name)
        identity = request(session, 'loadCase', path=str(path))['caseHash']
        sessions.append(session)
        return session, identity

    def child(session, **declaration):
        return request(session, 'surgicalRehearsal', caseHash=THERMAL, command='resumeSavedState',
                       practiceHistory='selected', **(declaration or {'steppingRevision': 3, 'worldClockHz': 40}))
    try:
        yield open_session, child
    finally:
        for session in sessions:
            session.close()


def start(runner, session, identity, reply, *, frames=None):
    """Run ``runner`` on its own thread (the single writer), as the sidecar's numerical worker does."""
    events, out = [], {}
    args = {'caseHash': identity, 'expectedEpisodeId': reply['branchId'], 'expectedStateId': reply['view']['stateId']}

    def body():
        try:
            out['summary'] = runner.run(session, args, events.append,
                                        None if frames is None else lambda kind, data: frames.append((kind, data)))
        except Exception as error:  # noqa: BLE001 - surfaced by the test
            out['error'] = error
    thread = threading.Thread(target=body, name='episode-writer')
    thread.start()
    return thread, events, out


def wait_for(predicate, seconds=20.):
    deadline = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < deadline, 'timed out'
        time.sleep(.01)


def replay_from(engine, actions, history):
    """Step ``actions`` on ``engine``; every recorded state id must be reproduced."""
    for action, receipt in zip(actions, history):
        outcome = engine.step(copy.deepcopy(action))
        assert outcome['stateId'] == receipt['stateAfter'], (action['operation'], outcome.get('reason'))
    return engine.state_id


def test_an_episode_runs_on_its_own_thread_through_the_bridge_publishes_every_tick_and_replays(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    start_engine = session.surgical_sessions[identity][1].fork()
    frames = []
    runner = EpisodeRunner('episode-a', real_time=True)
    thread, events, out = start(runner, session, identity, reply, frames=frames)
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': {'position': [11., 10., -5.], 'quaternion': Q},
                                 'parameters': HEAT})
    wait_for(lambda: any(e['kind'] == 'goal' and e['goal'] == 'place' for e in events))   # one goal per slot
    runner.post('setGoal', goal={'kind': 'move', 'slot': 'right', 'pose': {'position': [11., 10., 2.], 'quaternion': Q},
                                 'speedMmPerSecond': 2.})
    wait_for(lambda: runner.loop.revision >= 12)
    runner.post('cancelGoal', slot='right')                       # mid-goal: 7 mm at 2 mm/s takes 3.5 s
    wait_for(lambda: runner.loop.revision >= 30)                  # idle
    runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'seconds': .2, 'parameters': HEAT})
    wait_for(lambda: any(e['kind'] == 'goal' and e['goal'] == 'apply' for e in events))
    runner.post('stopEpisode', reason='Leave.')
    thread.join(30)
    summary = out['summary']
    assert summary['status'] == 'stopped' and summary['reason'] == 'Leave.' and summary['catchUp'] == CATCH_UP_POLICY
    ends = [(g['goal'], g['status']) for g in summary['goalEnds']]
    assert ends[:3] == [('place', 'done'), ('move', 'cancelled'), ('apply', 'done')]
    # Real time at 40 Hz on a cheap scene: no tick is owed at the end.
    assert summary['behindTicksEnd'] == 0 and summary['rateHz'] == 40
    # The committed endpoint is installed in the bridge (cache, record, deferred commit, sole-writer identity).
    engine, record = session.surgical_sessions[identity][1], session.surgical_sessions[identity][2]
    assert engine.state_id == summary['stateId'] and record['position'] == len(engine.actions) == summary['position']
    assert session.surgical_step_identity[2] == summary['stateId'] and session.surgical_pending_commit == identity
    commits = [e for e in events if e['kind'] == 'commit']
    assert commits and commits[-1]['stateId'] == summary['stateId']
    # One POSE per tick, its seq the tick revision; the state id only on the first tick after a commit boundary.
    poses = [stream.parse_header(data) for kind, data in frames if kind == stream.POSE]
    assert [header[3] for header in poses] == list(range(1, summary['ticks'] + 1))
    decoded = [stream.decode_pose(data[header[1]:]) for (kind, data), header in
               zip([f for f in frames if f[0] == stream.POSE], poses)]
    assert decoded[0]['stateId'] == reply['view']['stateId']
    stamped = {row['stateId'] for row in decoded if row['stateId'] != 'sha256:' + '00' * 32}
    assert stamped <= {reply['view']['stateId'], *(c['stateId'] for c in commits)}
    assert [row['worldTicks'] for row in decoded] == sorted(row['worldTicks'] for row in decoded)
    # The recording replays from the episode's start to every recorded id; an ordinary step continues it.
    # (A resumed episode's history starts at the saved boundary, so actions and receipts have their own offsets.)
    a0, h0 = len(start_engine.actions), len(start_engine.history)
    assert len(engine.actions) - a0 == len(engine.history) - h0 > 3
    assert replay_from(start_engine, engine.actions[a0:], engine.history[h0:]) == summary['stateId']
    stepped = request(session, 'surgicalRehearsal', caseHash=identity, command='step', expectedStateId=summary['stateId'],
                      expectedEpisodeId=reply['branchId'], practiceHistory='selected',
                      action={'slot': 'right', 'operation': 'inspect', 'duration': .1})
    assert stepped['outcome']['status'] == 'accepted'


def test_a_revision_2_episode_keeps_the_gesture_loops(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session, steppingRevision=2, worldClockHz=40)
    with pytest.raises(ValueError, match='EPISODE_LOOP_REQUIRES_STEPPING_REVISION_3'):
        EpisodeRunner('episode-r2', real_time=False).run(
            session, {'caseHash': identity, 'expectedEpisodeId': reply['branchId'],
                      'expectedStateId': reply['view']['stateId']}, lambda payload: None)
    with pytest.raises(ValueError, match='SURGICAL_STATE_STALE'):
        EpisodeRunner('episode-stale', real_time=False).run(
            session, {'caseHash': identity, 'expectedEpisodeId': reply['branchId'], 'expectedStateId': 'sha256:0'},
            lambda payload: None)


def test_a_crash_inside_a_tick_reports_and_leaves_the_last_committed_state(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner = EpisodeRunner('episode-crash', real_time=False)

    def crash(loop):
        if loop.revision == 40:
            raise RuntimeError('injected failure inside a tick')
    runner.before_tick = crash
    thread, events, out = start(runner, session, identity, reply)
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': {'position': [11., 10., -5.], 'quaternion': Q},
                                 'parameters': HEAT})
    wait_for(lambda: any(e['kind'] == 'goal' and e['goal'] == 'place' for e in events))
    runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'parameters': HEAT})   # until cancelled
    thread.join(30)
    summary = out['summary']
    failure = summary['failure']
    assert summary['status'] == 'failed' and 'injected failure' in failure['message']
    assert failure['uncommittedTicksLost'] > 0 and failure['revision'] == 40
    assert events[-1]['kind'] == 'failed'
    # The cached engine is the last committed state, untouched by the uncommitted ticks.
    engine, record = session.surgical_sessions[identity][1], session.surgical_sessions[identity][2]
    assert engine.state_id == failure['lastCommittedStateId'] and record['position'] == len(engine.actions)
    assert failure['lastCommittedStateId'] != reply['view']['stateId']   # the place was committed
    stepped = request(session, 'surgicalRehearsal', caseHash=identity, command='step',
                      expectedStateId=failure['lastCommittedStateId'], expectedEpisodeId=reply['branchId'],
                      practiceHistory='selected', action={'slot': 'right', 'operation': 'inspect', 'duration': .1})
    assert stepped['outcome']['status'] == 'accepted'


def test_a_save_mid_episode_commits_and_a_reopened_package_continues_the_same_episode(thermal, tmp_path):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner = EpisodeRunner('episode-save', real_time=False)
    saved = tmp_path / 'saved.ressectionlab'
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': {'position': [11., 10., -5.], 'quaternion': Q},
                                 'parameters': HEAT})
    thread, events, out = start(runner, session, identity, reply)
    wait_for(lambda: runner.loop is not None and runner.loop.revision >= 20)
    runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'parameters': HEAT})
    wait_for(lambda: runner.loop.revision >= 40)
    runner.post('saveEpisode', path=str(saved))                    # mid-goal: the apply continues after the save
    wait_for(lambda: any(e['kind'] == 'saved' for e in events))
    wait_for(lambda: runner.loop.revision >= 80)
    runner.post('stopEpisode')
    thread.join(30)
    summary = out['summary']
    save = summary['saves'][0]
    assert summary['status'] == 'stopped' and summary['position'] > save['position'] > summary['startPosition']
    assert any(g['goal'] == 'apply' and g['status'] == 'cancelled' for g in summary['goalEnds'])
    # Reopen in a fresh process-like session: the package verifies and opens at the saved boundary of the same episode.
    fresh, reopened_identity = open_session('fresh', saved)
    inspected = request(fresh, 'surgicalRehearsal', caseHash=reopened_identity, command='inspect', practiceHistory='selected')
    assert inspected['branchId'] == reply['branchId'] and inspected['position'] == save['position']
    assert inspected['view']['stateId'] == save['stateId']
    again = EpisodeRunner('episode-save-2', real_time=False)
    again.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'seconds': .25, 'parameters': HEAT})
    thread, _, out = start(again, fresh, reopened_identity, inspected)
    wait_for(lambda: again.loop is not None and len(again.loop.ended) >= 1)
    again.post('stopEpisode')
    thread.join(30)
    continued = out['summary']
    assert continued['status'] == 'stopped' and continued['startPosition'] == save['position']
    engine = fresh.surgical_sessions[reopened_identity][1]
    assert fresh.surgical_sessions[reopened_identity][2]['branchId'] == reply['branchId']
    assert engine.state_id == continued['stateId'] and len(engine.actions) == continued['position']


def test_owed_ticks_run_without_sleeping_and_time_is_never_rescaled(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner = EpisodeRunner('episode-late', real_time=True)

    def slow(loop):
        if loop.revision < 10:
            time.sleep(3. / loop.rate)     # ten ticks that each cost three ticks of wall time
    runner.before_tick = slow
    thread, events, out = start(runner, session, identity, reply)
    wait_for(lambda: runner.loop is not None and runner.loop.revision >= 80)
    runner.post('stopEpisode')
    thread.join(30)
    summary = out['summary']
    rows = runner.loop.rows
    assert summary['behindTicksMax'] >= 15 and summary['behindTicksEnd'] == 0
    # Every tick ran (consecutive revisions) at the declared dt: simulated time is ticks / rate exactly.
    assert [row['revision'] for row in rows] == list(range(1, len(rows) + 1))
    assert all(abs(row['simSeconds'] - row['revision'] / 40.) < 1e-9 for row in rows)
    # While behind, the owed ticks ran back to back: the slow ticks' debt was repaid in fewer wall seconds than owed.
    recovered = next(row for row in rows if row['revision'] > 10 and row['behindTicks'] == 0)
    assert recovered['revision'] < 40


def coupon_episode():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_surgical_stepping_revision_3 import coupon, open_access
    engine = coupon(3)
    open_access(engine)
    return engine


def test_field_records_are_cumulative_so_a_consumer_dropping_every_second_message_reaches_the_same_bytes():
    engine = coupon_episode()
    publisher, consumer = FieldPublisher(), EpisodeConsumer()
    sent = []

    def publish(revision, engine_, row):
        publisher.sample(engine_, revision)
        if publisher.due(revision):
            base, records = publisher.records(revision)
            sent.append(episode_field_payload(revision, base, records))
            if len(sent) % 2 == 1:                     # every second message is lost
                acknowledged = consumer.take(sent[-1])
                publisher.ack(acknowledged)
    loop = EpisodeLoop(engine, publish=publish)
    down = [1., 0., 0., 0.]
    cut = {'amplitude': 1., 'aspiration': .5}

    def go(goal, limit=400):
        loop.set_goal(goal)
        loop.run(until=lambda: not loop.goals, ticks=limit)
    go({'kind': 'exchange', 'slot': 'right', 'instrument': 'cusa'})
    go({'kind': 'place', 'slot': 'right', 'pose': {'position': [-8., 60., 86.4], 'quaternion': down}})
    go({'kind': 'move', 'slot': 'right', 'pose': {'position': [-8., 60., 84.4], 'quaternion': down}, 'speedMmPerSecond': 10.})
    go({'kind': 'activate', 'slot': 'right', 'parameters': cut})
    go({'kind': 'move', 'slot': 'right', 'pose': {'position': [-8., 60., 83.4], 'quaternion': down}, 'apply': True,
        'parameters': cut, 'speedMmPerSecond': 2.})
    loop.run(ticks=8)
    loop.close()
    assert len(sent) >= 6
    # Nothing changes any more: the publisher re-sends while the acknowledged base predates the newest change, so the
    # consumer converges whichever messages are lost.
    loop.run(ticks=4 * FIELD_RESEND_TICKS)
    assert publisher.base[0] >= publisher.last_change
    final = {field: thunk() for field, (_, thunk) in _field_sources(engine).items()}
    assert len(final[stream.REMOVED_CELLS][0]) > 0
    held = consumer.buffers
    assert set(held) == {field for field, value in final.items() if value is not None}
    for field, value in final.items():
        got = held[field][1]
        if isinstance(value, tuple):
            assert got[0].tobytes() == value[0].tobytes() and got[1].tobytes() == value[1].tobytes()
        else:
            assert got.tobytes() == value.tobytes()
    # A consumer never applies a message older than the one it holds, and refuses a base it never acknowledged.
    assert consumer.take(sent[0]) is None
    based = next(payload for payload in sent if int(stream.decode_field(payload)[0]['base']) > 0)
    with pytest.raises(ValueError, match='EPISODE_STREAM_BASE'):
        EpisodeConsumer().take(based)
