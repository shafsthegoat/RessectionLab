"""The persistent revision-3 episode through the bridge (surgical_live_loop.EpisodeRunner).

Generated scenes only (the thermal control and the registered-cortex coupon); no acquired anatomy.
"""
import copy
import sys
import threading
import time
from pathlib import Path

import numpy as np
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

    def open_session(name, path=parent, cache=None):
        session = BridgeSession(tmp_path / name)
        if cache is not None:
            session.surgical_cache_root = cache      # what a packaged sidecar sets: verified opens keep a live capture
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


def test_the_save_of_an_episode_on_a_captured_engine_reopens_warm_with_the_cold_replays_ids(thermal, tmp_path):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    first = tmp_path / 'first.ressectionlab'
    request(session, 'saveCase', caseHash=identity, path=str(first))
    # A canonical replay of the saved episode under a cache root publishes it and keeps a live capture following it.
    cache = tmp_path / 'cache'
    captured, identity = open_session('captured', first, cache=cache)
    opened = request(captured, 'surgicalRehearsal', caseHash=identity, command='inspect', practiceHistory='selected')
    assert '_verified_writer' in captured.surgical_sessions[identity][1].__dict__
    runner = EpisodeRunner('episode-warm', real_time=False)
    saved = tmp_path / 'saved.ressectionlab'
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': {'position': [11., 10., -5.], 'quaternion': Q},
                                 'parameters': HEAT})
    thread, events, out = start(runner, captured, identity, opened)
    wait_for(lambda: runner.loop is not None and len(runner.loop.ended) >= 1)
    runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'seconds': .5, 'parameters': HEAT})
    wait_for(lambda: len(runner.loop.ended) >= 2)
    runner.post('saveEpisode', path=str(saved))
    wait_for(lambda: any(e['kind'] == 'saved' for e in events))
    runner.post('stopEpisode')
    thread.join(30)
    save = out['summary']['saves'][0]
    assert save['position'] > opened['position'] and save['verifiedCachePublication']['published'] is True
    # Warm: one authenticated read of the entry the save sealed (a cold replay would be refused with CACHE_MISS).
    warm, warm_identity = open_session('warm', saved, cache=cache)
    warm.surgical_require_warm_open = True
    began = time.perf_counter()
    reopened = request(warm, 'surgicalRehearsal', caseHash=warm_identity, command='inspect', practiceHistory='selected')
    warm_seconds = time.perf_counter() - began
    report = warm.surgical_open_reports[warm_identity]
    assert report['hit']['match'] == 'exact' and report['miss'] is None and warm_seconds < 10.
    # Cold: the same package replayed from its actions under an empty cache gives the same endpoint.
    cold, cold_identity = open_session('cold', saved, cache=tmp_path / 'empty-cache')
    replayed = request(cold, 'surgicalRehearsal', caseHash=cold_identity, command='inspect', practiceHistory='selected')
    assert cold.surgical_open_reports[cold_identity]['hit'] is None
    for view in (reopened, replayed):
        assert view['branchId'] == reply['branchId'] and view['position'] == save['position']
        assert view['view']['stateId'] == save['stateId']
    assert cold.surgical_sessions[cold_identity][1].history == warm.surgical_sessions[warm_identity][1].history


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
    publisher, consumer = FieldPublisher(pial_interval_s=0.), EpisodeConsumer()   # pial rows on every tick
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
    final = {field: thunk() for field, (_, thunk) in _field_sources(engine, band=publisher.band).items()}
    assert len(final[stream.REMOVED_CELLS][0]) > 0 and publisher.pial_rows == 'band'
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
    # The pial band rows say exactly what the view's sparse packet says over the rest surface.
    from resectionlab.surgical_pial_boundary import _surface, view as pial_view
    rest = _surface(engine.scene).ijk.astype('<f4').view('<u4')
    sparse = stream.typed_value(stream.PIAL_POSITIONS, pial_view(engine))
    by_view, by_band = rest.copy(), rest.copy()
    by_view[sparse[:, 0]] = sparse[:, 1:]
    band = held[stream.PIAL_POSITIONS][1]
    by_band[band[:, 0]] = band[:, 1:]
    assert by_band.tobytes() == by_view.tobytes() and len(np.unique(band[:, 0])) == len(band)
    # moved per tick is exactly the view's.
    from resectionlab.surgical_live_loop import moved_pairs
    pairs = moved_pairs(engine)
    assert (pairs.tolist() if pairs is not None else []) == engine.view()['moved']


def test_pial_band_rows_are_stable_so_a_changed_moved_set_is_a_row_diff_of_the_views_exact_positions():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_surgical_pial_boundary import prepare
    from resectionlab import surgical_pial_boundary as pial
    from resectionlab.surgical_live_loop import PialBand
    engine, _ = prepare()
    surface = pial._surface(engine.scene)
    rest = np.ascontiguousarray(surface.ijk, '<f4').view('<u4')
    band = PialBand(engine)
    cells = np.flatnonzero(engine.scene.labels.ravel())
    held, previous, keys, order = None, rest.copy(), [], None
    # The moved set grows, swaps to other vertices, returns to rest and moves everywhere.
    for revision, (chosen, dz) in enumerate(((cells[:0], 0.), (cells[:4], .25), (cells[-4:], .25), (cells[:0], 0.),
                                              (cells, .125), (cells, .125)), 1):
        engine.state['deformation'] = {str(int(c)): [0., 0., dz] for c in chosen}
        key, rows = band.rows(engine)
        keys.append(key)
        sparse = stream.typed_value(stream.PIAL_POSITIONS, pial.view(engine))
        expected = rest.copy()
        expected[sparse[:, 0]] = sparse[:, 1:]
        got = rest.copy()
        got[rows[:, 0]] = rows[:, 1:]
        assert got.tobytes() == expected.tobytes()                     # exact: the view's float32 bits
        order = rows[:, 0].copy() if order is None else order
        assert rows[:, 0].tobytes() == order.tobytes()                 # stable rows for the episode
        rec = stream.record(stream.PIAL_POSITIONS, revision, rows, held)
        moved_vertices = int(np.any(expected != previous, axis=1).sum())
        if held is not None and rec['op'] == stream.RANGES:
            assert int(rec['ranges'][:, 1].sum()) == moved_vertices    # changed rows only
        elif held is not None:
            assert moved_vertices * 2 > len(rows)                      # FULL only when most rows changed
        held, previous = (revision, rows), expected


class Sidecar:
    """The real sidecar entry (``python -m resectionlab.desktop_bridge``) speaking its JSONL protocol, with the
    binary state stream on an inherited pipe, as Electron main runs it."""

    def __init__(self, tmp_path):
        import json
        import os
        import subprocess
        self.json = json
        self.read_fd, write_fd = os.pipe()
        self.process = subprocess.Popen(
            [sys.executable, '-u', '-m', 'resectionlab.desktop_bridge', '--transfer-dir', str(tmp_path / 'transfer'),
             '--stream-fd', str(write_fd)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            pass_fds=(write_fd,))
        os.close(write_fd)
        self.messages, self.frames, self.cond, self.seq = [], [], threading.Condition(), 0
        self.consumer, self.episode = EpisodeConsumer(), None
        threading.Thread(target=self._read_messages, daemon=True).start()
        threading.Thread(target=self._read_frames, daemon=True).start()

    def _read_messages(self):
        for line in self.process.stdout:
            with self.cond:
                self.messages.append(self.json.loads(line))
                self.cond.notify_all()

    def _read_frames(self):
        import os
        buffer = b''
        while chunk := os.read(self.read_fd, 1 << 20):
            buffer += chunk
            while len(buffer) >= 32:
                kind, header, size, seq, *_ = stream.parse_header(buffer)
                if len(buffer) < header + size:
                    break
                payload, buffer = buffer[header:header + size], buffer[header + size:]
                with self.cond:
                    self.frames.append((kind, seq, payload))
                if kind == stream.FIELD and self.episode is not None:
                    revision = self.consumer.take(payload)
                    if revision is not None:      # the acknowledgement rule: ack every FIELD message applied
                        self.send('episodeInput', episodeId=self.episode, command='episodeAck', revision=revision)

    def send(self, op, **args):
        with self.cond:
            self.seq += 1
            request_id = f'r{self.seq}'
        self.process.stdin.write((self.json.dumps({'id': request_id, 'op': op, 'args': args, 'timeoutMs': 3600000 if op == 'surgicalEpisode' else 300000})
                                  + '\n').encode())
        self.process.stdin.flush()
        return request_id

    def wait(self, request_id, events=('result', 'error', 'cancelled'), seconds=60.):
        deadline = time.monotonic() + seconds
        with self.cond:
            while True:
                found = next((m for m in self.messages if m.get('id') == request_id and m['event'] in events), None)
                if found is not None:
                    return found
                assert time.monotonic() < deadline, f'no {events} for {request_id}'
                self.cond.wait(.2)

    def call(self, op, **args):
        message = self.wait(self.send(op, **args))
        assert message['event'] == 'result', message
        return message['result']

    def live(self, request_id):
        with self.cond:
            return [m['live'] for m in self.messages if m.get('id') == request_id and m['event'] == 'live']

    def close(self):
        self.send('shutdown')
        self.process.stdin.close()
        self.process.wait(30)


def test_the_real_sidecar_runs_an_episode_from_its_protocol_and_any_other_request_stops_it_first(thermal, tmp_path):
    package = tmp_path / 'parent.ressectionlab'      # written by the thermal fixture
    sidecar = Sidecar(tmp_path)
    try:
        identity = sidecar.call('loadCase', path=str(package))['caseHash']
        reply = sidecar.call('surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected',
                             steppingRevision=3, worldClockHz=40)
        start = {'caseHash': identity, 'expectedEpisodeId': reply['branchId'], 'expectedStateId': reply['view']['stateId'],
                 'practiceHistory': 'selected', 'stateStream': True}
        episode = sidecar.send('surgicalEpisode', **start)
        sidecar.episode = episode
        assert sidecar.wait(episode, ('started',))['event'] == 'started'
        accepted = sidecar.call('episodeInput', episodeId=episode, command='setGoal', goal={
            'kind': 'place', 'slot': 'right', 'pose': {'position': [11., 10., -5.], 'quaternion': Q}, 'parameters': HEAT})
        assert accepted == {'episodeId': episode, 'accepted': True}
        refused = sidecar.wait(sidecar.send('episodeInput', episodeId=episode, command='setGoal', goal={'kind': 'fly'}))
        assert refused['event'] == 'error' and refused['error']['code'] == 'INVALID_ARGUMENT'
        assert sidecar.call('episodeInput', episodeId='another', command='cancelGoal', slot='right')['accepted'] is False
        wait_for(lambda: any(e.get('kind') == 'goal' and e['goal'] == 'place' for e in sidecar.live(episode)))
        sidecar.call('episodeInput', episodeId=episode, command='setGoal',
                     goal={'kind': 'apply', 'slot': 'right', 'parameters': HEAT})
        wait_for(lambda: any(e.get('kind') == 'rate' for e in sidecar.live(episode)))
        # Any other numerical request stops the episode first: the episode's result precedes the request's.
        inspect = sidecar.send('surgicalRehearsal', caseHash=identity, command='inspect', practiceHistory='selected')
        ended = sidecar.wait(episode)
        inspected = sidecar.wait(inspect)
        assert ended['event'] == 'result' and inspected['event'] == 'result'
        order = [m.get('id') for m in sidecar.messages if m.get('event') == 'result']
        assert order.index(episode) < order.index(inspect)
        summary = ended['result']
        assert summary['status'] == 'stopped' and summary['reason'] == 'Superseded by surgicalRehearsal'
        assert inspected['result']['view']['stateId'] == summary['stateId']
        assert inspected['result']['position'] == summary['position']
        wait_for(lambda: any(kind == stream.END for kind, _, _ in sidecar.frames))
        poses = [seq for kind, seq, _ in sidecar.frames if kind == stream.POSE]
        assert poses == list(range(1, summary['ticks'] + 1))
        assert summary['fieldMessages'] == sum(kind == stream.FIELD for kind, _, _ in sidecar.frames)
        # The stop cancelled the open-ended apply goal and committed what ran.
        assert any(e.get('kind') == 'goal' and e['goal'] == 'apply' and e['status'] == 'cancelled'
                   for e in sidecar.live(episode))
    finally:
        sidecar.close()


def test_a_practice_view_of_a_host_scene_publishes_the_patch_centre_by_rule(tmp_path, monkeypatch):
    from contextlib import closing
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent))
    from rehearse_glioma_walkthrough import DesktopEpisode
    from test_surgical_host_rehearsal import sphere_host
    from resectionlab import surgical_patch_centre as rule
    from resectionlab.imaging import save_case
    from resectionlab.surgical_host_rehearsal import build_host_rehearsal
    case, scene, marks = build_host_rehearsal(sphere_host(), operative_scenario=True)
    source = tmp_path / 'source.ressectionlab'
    record = {'mapping': scene.regions, 'branches': {'main': SurgicalEngine(scene).snapshot()}, 'branchId': 'main',
              'position': 0, 'parents': {'main': None}, 'timeline': {'main': []}}
    save_case(case, source, artifacts={'surgical_toolbox': record})
    with closing(BridgeSession(tmp_path / 'transfers')) as bridge:
        live = DesktopEpisode(bridge, source, tmp_path, marks, False)
        stepped = live.dispatch('surgicalRehearsal', command='step', caseHash=live.case_hash, practiceHistory='selected',
                                expectedStateId=live.last['view']['stateId'], expectedEpisodeId=live.episode,
                                action={'slot': 'right', 'operation': 'inspect', 'duration': .1})
        assert stepped['outcome']['status'] == 'accepted' and 'patchCentre' not in stepped    # not on step replies
        # The practice episode's playback frame (seekFrame) carries the rule's record for the displayed engine.
        frame = live.dispatch('surgicalRehearsal', command='seekFrame', caseHash=live.case_hash,
                              practiceHistory='selected', position=0, frameIndex=0,
                              expectedStateId=stepped['view']['stateId'])
        published = frame['patchCentre']
        engine = bridge.surgical_sessions[case.semantic_hash][1]
        assert published == rule.publication(engine.scene, engine=engine)
        assert published['status'] in ('declared-by-rule', 'UNKNOWN') and published['staticLattice'] in ('needed', 'not-needed')
        if published['status'] == 'declared-by-rule':
            assert published['source'] == rule.EXPOSED_FIELD and len(published['centreRasMm']) == 3


def test_the_stop_flushes_what_the_acknowledged_base_lacks_in_a_final_field_frame(thermal, monkeypatch):
    """An interval field (here a stand-in for moved, keyed on simulated time) changes after its last sample, and the
    last FIELD messages are never acknowledged: the stop must still leave the consumer with the endpoint's fields."""
    from resectionlab import surgical_live_loop as live
    original = live._field_sources

    def sources(engine, *, pial=True, band=None, moved=True):
        out = original(engine, pial=pial, band=band, moved=moved)
        if moved:
            tick = int(round(engine.state['elapsedSeconds'] * 40))
            out[stream.MOVED_PAIRS] = (tick, lambda: np.asarray([[tick, 0]], '<i4'))
        return out
    monkeypatch.setattr(live, '_field_sources', sources)
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    frames = []
    runner = EpisodeRunner('episode-flush', real_time=False, pial_interval_s=10.)   # sampled once in this episode
    runner.post('setGoal', goal={'kind': 'place', 'slot': 'right', 'pose': {'position': [11., 10., -5.], 'quaternion': Q},
                                 'parameters': HEAT})
    thread, events, out = start(runner, session, identity, reply, frames=frames)
    wait_for(lambda: runner.loop is not None and runner.loop.revision >= 30)
    runner.post('stopEpisode')
    thread.join(30)
    summary = out['summary']
    consumer = EpisodeConsumer()
    fields = []
    for kind, data in frames:
        frame_kind, header, size, seq, *_ = stream.parse_header(data)
        if frame_kind == stream.FIELD:
            fields.append((seq, stream.decode_field(data[header:header + size])[0]))
            consumer.take(data[header:header + size])          # applied, never acknowledged
    final_seq, final_header = fields[-1]
    assert final_header['final'] and final_seq == summary['ticks'] + 1 and summary['fieldMessages'] == len(fields)
    engine = session.surgical_sessions[identity][1]
    tick = int(round(engine.state['elapsedSeconds'] * 40))
    assert tick > 0 and consumer.buffers[stream.MOVED_PAIRS][1].tolist() == [[tick, 0]]
    end_kind, _, _, end_seq, *_ = stream.parse_header(frames[-1][1])
    assert end_kind == stream.END and end_seq == final_seq
    # Nothing is owed once the consumer acknowledges the final message: a publisher flush then has nothing to send.
    runner.publisher.ack(final_seq)
    assert not runner.publisher.owed()
