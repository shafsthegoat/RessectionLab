"""The persistent revision-3 episode through the bridge (surgical_live_loop.EpisodeRunner).

Generated scenes only (the thermal control and the registered-cortex coupon); no acquired anatomy.
"""
import copy
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from resectionlab import surgical_state_stream as stream
from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_environment import SCHEMA
from resectionlab.surgical_episode_loop import CATCH_UP_POLICY, EpisodeLoop
from resectionlab.surgical_live_loop import FIELD_RESEND_TICKS, EpisodeConsumer, EpisodeRunner, FieldPublisher, MaterialWall, \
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
    warm_history = warm.surgical_sessions[warm_identity][1].history
    cold_history = cold.surgical_sessions[cold_identity][1].history
    assert any(row.get('goalRows') for row in warm_history)
    assert cold_history == [{key: value for key, value in row.items() if key != 'goalRows'} for row in warm_history]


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


def test_pial_band_overlay_restores_a_base_vertex_and_retains_the_row_of_a_patch_extra(monkeypatch):
    from resectionlab import reference_paths, surgical_pial_boundary as pial
    from resectionlab.surgical_live_loop import PialBand

    surface = SimpleNamespace(motion_vertices=np.array([0, 2]),
                              ijk=np.array([[-0., 0., 0.], [1., 0., 0.], [2., 0., 0.]], '<f4'))
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    monkeypatch.setattr(pial, '_surface', lambda _: surface)
    band = PialBand(SimpleNamespace(scene=None))
    base_vertices = np.array([0, 2])
    base_voxels = np.array([[0., 0., 1.], [2., 0., 1.]], '<f4')
    patch_vertices = np.array([0, 1])
    patch = np.array([[0., 0., 0.], [1., 0., 2.]], '<f4')
    first = band._overlay_rows(base_vertices, base_voxels, (patch_vertices, patch))
    assert first[:, 0].tolist() == [0, 2, 1]
    assert first[:, 1:].tobytes() == np.vstack((surface.ijk[0], base_voxels[1], patch[1])).tobytes()
    second = band._overlay_rows(base_vertices, base_voxels, None)
    assert second[:, 0].tolist() == [0, 2, 1]
    assert second[:, 1:].tobytes() == np.vstack((base_voxels, surface.ijk[1])).tobytes()


class Sidecar:
    """The real sidecar entry (``python -m resectionlab.desktop_bridge``) speaking its JSONL protocol, with the
    binary state stream on an inherited pipe, as Electron main runs it."""

    def __init__(self, tmp_path, *, world='python'):
        import json
        import os
        import subprocess
        self.json = json
        env = os.environ.copy()
        if world is None:
            env.pop('RESECTIONLAB_SANDBOX_WORLD', None)
        else:
            env['RESECTIONLAB_SANDBOX_WORLD'] = world
        self.read_fd, write_fd = os.pipe()
        self.process = subprocess.Popen(
            [sys.executable, '-u', '-m', 'resectionlab.desktop_bridge', '--transfer-dir', str(tmp_path / 'transfer'),
             '--stream-fd', str(write_fd)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            pass_fds=(write_fd,), env=env)
        os.close(write_fd)
        self.messages, self.frames, self.cond, self.seq = [], [], threading.Condition(), 0
        self.input_seqs = []      # the input seq of each frame's header, in arrival order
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
                kind, header, size, seq, _, input_seq, _ = stream.parse_header(buffer)
                if len(buffer) < header + size:
                    break
                payload, buffer = buffer[header:header + size], buffer[header + size:]
                with self.cond:
                    self.frames.append((kind, seq, payload))
                    self.input_seqs.append(input_seq)
                if kind in (stream.FIELD, stream.UNIT) and self.episode is not None:
                    if kind == stream.UNIT:     # one tick's POSE and FIELD messages in one: take the FIELD, as the app does
                        field = payload[sum(stream.parse_header(payload)[1:3]):]
                        _, at, length, *_ = stream.parse_header(field)
                        payload = field[at:at + length]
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


@pytest.mark.parametrize('world,sandbox', [(None, True), ('python', True), ('native', True),
                                           ('native', None), (None, None), ('native', False)])
def test_only_sandbox_requests_select_the_native_world(thermal, tmp_path, world, sandbox):
    from resectionlab import physics_world
    sidecar = Sidecar(tmp_path, world=world)
    try:
        identity = sidecar.call('loadCase', path=str(tmp_path / 'parent.ressectionlab'))['caseHash']
        reply = sidecar.call('surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                             practiceHistory='selected', steppingRevision=3, worldClockHz=40)
        args = dict(caseHash=identity, expectedEpisodeId=reply['branchId'], expectedStateId=reply['view']['stateId'],
                    practiceHistory='selected', stateStream=True)
        invalid = sidecar.wait(sidecar.send('surgicalEpisode', **args, sandbox=1))
        assert invalid['error']['code'] == 'INVALID_ARGUMENT'
        if sandbox is not None:
            args['sandbox'] = sandbox
        episode = sidecar.send('surgicalEpisode', **args)
        sidecar.episode = episode
        if sandbox and world != 'python' and not physics_world.available():
            assert sidecar.wait(episode)['error']['code'] == 'PHYSICS_WORLD_UNAVAILABLE'
            return
        wait_for(lambda: any(e['kind'] == 'started' for e in sidecar.live(episode)))
        started = next(e for e in sidecar.live(episode) if e['kind'] == 'started')
        expected = 'native' if sandbox and world != 'python' else 'python'
        assert started.get('engine', 'python') == expected
        sidecar.call('episodeInput', episodeId=episode, command='stopEpisode', reason='selection test')
        assert sidecar.wait(episode)['result'].get('engine', 'python') == expected
    finally:
        sidecar.close()


@pytest.mark.parametrize('reference', ['', 'episode-ordered-unit'])
def test_the_pose_lane_a_page_asks_for_runs_through_the_sidecar_unless_the_reference_path_is_selected(
        thermal, tmp_path, monkeypatch, reference):
    from resectionlab import physics_world
    if not physics_world.available():
        pytest.skip('the native physics world is not built')
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
    sidecar = Sidecar(tmp_path, world='native')
    try:
        identity = sidecar.call('loadCase', path=str(tmp_path / 'parent.ressectionlab'))['caseHash']
        reply = sidecar.call('surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                             practiceHistory='selected', steppingRevision=3, worldClockHz=40)
        args = dict(caseHash=identity, expectedEpisodeId=reply['branchId'], expectedStateId=reply['view']['stateId'],
                    practiceHistory='selected', stateStream=True, sandbox=True, cavityWall=True)
        for bad in (2, True, '1'):
            refused = sidecar.wait(sidecar.send('surgicalEpisode', **args, poseLaneVersion=bad))
            assert refused['error']['code'] == 'INVALID_ARGUMENT'
        episode = sidecar.send('surgicalEpisode', **args, poseLaneVersion=1)
        sidecar.episode = episode
        wait_for(lambda: sum(kind == stream.UNIT for kind, *_ in sidecar.frames) >= 5)
        started = next(e for e in sidecar.live(episode) if e['kind'] == 'started')
        assert started.get('poseLaneVersion') == (None if reference else 1)
        sidecar.call('episodeInput', episodeId=episode, command='stopEpisode', reason='pose lane test')
        summary = sidecar.wait(episode)['result']
        wait_for(lambda: any(kind == stream.END for kind, *_ in sidecar.frames))
        poses = [seq for kind, seq, _ in sidecar.frames if kind == stream.POSE]
        units = [seq for kind, seq, _ in sidecar.frames if kind == stream.UNIT]
        assert summary.get('poseRows') == (None if reference else len(poses))
        if reference:
            assert not poses
        else:
            assert poses == sorted(set(poses)) and sorted({*poses, *units}) == list(range(1, summary['ticks'] + 1))
    finally:
        sidecar.close()


def test_a_sandbox_without_native_physics_is_refused_with_the_reason_and_both_remedies(tmp_path, monkeypatch):
    """A missing or stale build never moves a Sandbox to the Python engine behind the user's back."""
    from resectionlab import physics_world
    from resectionlab.desktop_bridge import BridgeRuntime
    monkeypatch.delenv('RESECTIONLAB_SANDBOX_WORLD', raising=False)
    monkeypatch.setattr(physics_world, 'available', lambda: False)
    monkeypatch.setattr(physics_world, 'unavailable_reason', lambda: 'sources changed since the build')
    events = []
    runtime = BridgeRuntime(tmp_path / 'transfer', events.append)
    try:
        runtime.submit({'id': 'start', 'op': 'surgicalEpisode', 'args': {
            'caseHash': 'sha256:any', 'expectedStateId': 'any', 'expectedEpisodeId': 'any', 'practiceHistory': 'selected',
            'sandbox': True}})
        error = next(e for e in events if e.get('id') == 'start')['error']
    finally:
        runtime.close()
    assert error['code'] == 'PHYSICS_WORLD_UNAVAILABLE'
    for words in ('sources changed since the build', 'python -m resectionlab.build_physics_native',
                  'RESECTIONLAB_SANDBOX_WORLD=python'):
        assert words in error['message'], words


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
        assert accepted['episodeId'] == episode and accepted['accepted'] is True and accepted['inputSeq'] >= 1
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


def test_a_cancelled_or_refused_request_leaves_the_running_episode_and_its_goal_alone(thermal, tmp_path):
    """The desktop sends ``cancel`` for a request that outlives its budget (sidecar.cjs ``expire``). Cancelling any
    request but the episode's own, or refusing one at admission, never ends the episode."""
    package = tmp_path / 'parent.ressectionlab'
    sidecar = Sidecar(tmp_path)
    try:
        identity = sidecar.call('loadCase', path=str(package))['caseHash']
        reply = sidecar.call('surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected',
                             steppingRevision=3, worldClockHz=40)
        start = {'caseHash': identity, 'expectedEpisodeId': reply['branchId'], 'expectedStateId': reply['view']['stateId'],
                 'practiceHistory': 'selected', 'stateStream': True}
        episode = sidecar.send('surgicalEpisode', **start)
        sidecar.episode = episode
        sidecar.wait(episode, ('started',))

        def goals(name):
            return [e for e in sidecar.live(episode) if e.get('kind') == 'goal' and e['goal'] == name]
        sidecar.call('episodeInput', episodeId=episode, command='setGoal', goal={
            'kind': 'place', 'slot': 'right', 'pose': {'position': [11., 10., -5.], 'quaternion': Q}, 'parameters': HEAT})
        wait_for(lambda: goals('place'))
        sidecar.call('episodeInput', episodeId=episode, command='setGoal',
                     goal={'kind': 'apply', 'slot': 'right', 'parameters': HEAT})
        # A slow read given up on, an unknown request, a second episode refused at admission and a malformed cancel.
        query = sidecar.send('sandboxWorkingSite', caseHash=identity, pointRasMm=[0., 0., 0.])
        assert sidecar.call('cancel', requestId=query) == {'requestId': query, 'cancelled': False}
        assert sidecar.call('cancel', requestId='gone') == {'requestId': 'gone', 'cancelled': False}
        for refused in (sidecar.send('surgicalEpisode', **start, sandbox=1), sidecar.send('cancel')):
            assert sidecar.wait(refused)['error']['code'] == 'INVALID_ARGUMENT'
        # Still running, the open-ended apply still held: it ends only when its own cancelGoal says so.
        seen = len(sidecar.live(episode))
        wait_for(lambda: any(e.get('kind') == 'rate' for e in sidecar.live(episode)[seen:]))
        assert not goals('apply') and not any(m.get('id') == episode and m['event'] != 'live' and m['event'] != 'started'
                                              for m in sidecar.messages)
        cancel = sidecar.call('episodeInput', episodeId=episode, command='cancelGoal', slot='right')
        assert cancel['accepted'] is True
        wait_for(lambda: goals('apply'))
        assert [(g['status'], g['inputSeq']) for g in goals('apply')] == [('cancelled', cancel['inputSeq'])]
        # The episode's own request is still its to cancel.
        assert sidecar.call('cancel', requestId=episode) == {'requestId': episode, 'cancelled': True}
        assert sidecar.wait(episode)['event'] == 'cancelled'
    finally:
        sidecar.close()


def test_the_sandbox_working_site_query_answers_while_an_episode_runs_and_names_its_refusals(thermal, tmp_path):
    from resectionlab.desktop_bridge import choose_working_site
    # The choice: nearest to the point, a site clear of vessel estimates first, at least `separation` from the other tip.
    sites = [{'site': np.array(p, float), 'veins': v} for p, v in (((0., 0., 0.), 0), ((1., 0., 0.), 3), ((5., 0., 0.), 0), ((9., 0., 0.), 0))]
    point = np.array([.8, 0., 0.])
    assert choose_working_site(sites, point, None, 0.)['site'].tolist() == [0., 0., 0.]
    assert choose_working_site(sites, point, np.array([0., 0., 0.]), 6.)['site'].tolist() == [9., 0., 0.]
    assert choose_working_site(sites, point, np.array([0., 0., 0.]), 20.) is None
    package = tmp_path / 'parent.ressectionlab'
    sidecar = Sidecar(tmp_path)
    try:
        identity = sidecar.call('loadCase', path=str(package))['caseHash']
        reply = sidecar.call('surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected',
                             steppingRevision=3, worldClockHz=40)
        episode = sidecar.send('surgicalEpisode', caseHash=identity, expectedEpisodeId=reply['branchId'],
                               expectedStateId=reply['view']['stateId'], practiceHistory='selected', stateStream=True)
        sidecar.episode = episode
        assert sidecar.wait(episode, ('started',))['event'] == 'started'
        # A generated start has no registered pia: a named refusal, and the episode is not stopped by the query.
        answer = sidecar.call('sandboxWorkingSite', caseHash=identity, pointRasMm=[0., 0., 0.])
        assert answer['status'] == 'refused' and answer['code'] == 'NO_REGISTERED_PIA'
        assert sidecar.call('sandboxWorkingSite', caseHash='sha256:none', pointRasMm=[0., 0., 0.])['code'] == 'NO_OPEN_SESSION'
        bad = sidecar.wait(sidecar.send('sandboxWorkingSite', caseHash=identity, pointRasMm=[0., 0.]))
        assert bad['event'] == 'error' and bad['error']['code'] == 'INVALID_ARGUMENT'
        assert sidecar.call('episodeInput', episodeId=episode, command='cancelGoal', slot='right')['accepted'] is True
        wait_for(lambda: any(e.get('kind') == 'rate' for e in sidecar.live(episode)))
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

    def sources(engine, *, pial=True, band=None, moved=True, timings=None, cortex=None):
        out = original(engine, pial=pial, band=band, moved=moved, timings=timings, cortex=cortex)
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


def test_every_reply_names_the_mailbox_sequence_its_goal_event_and_later_frames_carry(thermal, tmp_path):
    """``post`` returns the sequence it assigned, the ``episodeInput`` reply carries it (``inputSeq``), and the goal
    events (and from then on the frame headers) carry it: a goal ends with the seq of its setGoal, or of the
    cancelGoal that cancelled it."""
    package = tmp_path / 'parent.ressectionlab'
    sidecar = Sidecar(tmp_path)
    try:
        identity = sidecar.call('loadCase', path=str(package))['caseHash']
        reply = sidecar.call('surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected',
                             steppingRevision=3, worldClockHz=40)
        episode = sidecar.send('surgicalEpisode', caseHash=identity, expectedEpisodeId=reply['branchId'],
                               expectedStateId=reply['view']['stateId'], practiceHistory='selected', stateStream=True)
        sidecar.episode = episode
        sidecar.wait(episode, ('started',))

        def post(**args):
            result = sidecar.call('episodeInput', episodeId=episode, **args)
            assert result['accepted'] is True and type(result['inputSeq']) is int
            return result['inputSeq']

        def goal_event(slot_goal, seq_key, seq):
            wait_for(lambda: any(e.get('kind') == 'goal' and e['goal'] == slot_goal and e[seq_key] == seq
                                 for e in sidecar.live(episode)))
            return next(e for e in sidecar.live(episode) if e.get('kind') == 'goal' and e['goal'] == slot_goal
                        and e[seq_key] == seq)
        place = post(command='setGoal', goal={'kind': 'place', 'slot': 'right', 'parameters': HEAT,
                                              'pose': {'position': [11., 10., -5.], 'quaternion': Q}})
        ended = goal_event('place', 'inputSeq', place)
        assert ended['status'] == 'done' and ended['setSeq'] == place
        view_seq = post(command='requestView', fields=['slots'])
        wait_for(lambda: any(e.get('inputSeq') == view_seq and e['kind'] == 'view' for e in sidecar.live(episode)))
        view = next(e for e in sidecar.live(episode) if e.get('inputSeq') == view_seq and e['kind'] == 'view')
        assert view['view']['stateId'] == f"episode:{episode}:{view['revision']}"
        assert set(view['view']) == {'stateId', 'slots'}
        full_seq = post(command='requestView')
        wait_for(lambda: any(e.get('inputSeq') == full_seq and e['kind'] == 'view' for e in sidecar.live(episode)))
        full = next(e for e in sidecar.live(episode) if e.get('inputSeq') == full_seq and e['kind'] == 'view')
        assert 'view' in full, full.get('error')
        assert full['view']['stateId'] == f"episode:{episode}:{full['revision']}"
        assert full['view']['slots'] == view['view']['slots'] and 'history' in full['view']
        apply_ = post(command='setGoal', goal={'kind': 'apply', 'slot': 'right', 'parameters': HEAT})
        cancel = post(command='cancelGoal', slot='right')
        assert place < apply_ < cancel
        cancelled = goal_event('apply', 'inputSeq', cancel)
        assert cancelled['status'] == 'cancelled' and cancelled['setSeq'] == apply_
        # The frames' header input seq is the newest command applied before that tick.
        wait_for(lambda: any(seq >= cancel for seq in sidecar.input_seqs))
        assert sidecar.input_seqs == sorted(sidecar.input_seqs) and max(sidecar.input_seqs) >= cancel
        denied = post(command='setGoal', goal={'kind': 'exchange', 'slot': 'right', 'instrument': 'absent'})
        assert goal_event('exchange', 'inputSeq', denied)['outcomeClass'].startswith('refused-')
        # A stop is a sequence too, and a command after it is not accepted.
        stop = post(command='stopEpisode', reason='Done.')
        assert stop > cancel
        ended = sidecar.wait(episode)
        assert ended['event'] == 'result' and ended['result']['reason'] == 'Done.'
        wait_for(lambda: sidecar.frames and sidecar.frames[-1][0] == stream.END)
        assert sidecar.input_seqs[-1] == stop
        late = sidecar.call('episodeInput', episodeId=episode, command='cancelGoal', slot='right')
        assert late == {'episodeId': episode, 'accepted': False, 'inputSeq': None}
    finally:
        sidecar.close()


def test_post_returns_the_assigned_sequence_and_false_once_stopping():
    runner = EpisodeRunner('episode-seq')
    goal = {'kind': 'apply', 'slot': 'right', 'parameters': HEAT}
    assert runner.post('setGoal', goal=goal) == 1 and runner.post('episodeAck', revision=0) == 2
    assert runner.post('cancelGoal', slot='left') == 3 and runner.post('stopEpisode') == 4
    assert runner.post('setGoal', goal=goal) is False


def test_started_describes_the_exchange_catalogue_and_slot_parameters(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    original = session.surgical_sessions[identity][1].fork()
    runner = EpisodeRunner('episode-instruments')
    thread, events, out = start(runner, session, identity, reply)
    try:
        wait_for(lambda: events and events[0]['kind'] == 'started')
        started = events[0]
        tools = started['instruments']
        assert set(tools) == set(original.tools)
        assert {'cusa', 'frazier_suction', 'bipolar_forceps', 'brain_retractor'} <= tools.keys()
        for name, tool in tools.items():
            result = EpisodeLoop(original.fork()).set_goal({'kind': 'exchange', 'slot': 'right', 'instrument': name})
            assert result['status'] == 'accepted', (name, result.get('reason'))
            assert tool['id'] == name and tool['radiusMm'] == original.tools[name]['radiusMm']
            assert tool['defaultParameters']['radiusMm'] == tool['radiusMm']
            assert tool['parameterLimits']['power'] == [0., 1. if name == 'cusa' else 10.]
        assert started['slots'] == {
            name: {field: slot[field] for field in ('instrument', 'parameters')}
            for name, slot in original.state['slots'].items()}
        denied = runner.post('setGoal', goal={'kind': 'exchange', 'slot': 'right', 'instrument': 'absent'})
        wait_for(lambda: any(event.get('inputSeq') == denied for event in events))
        refused = next(event for event in events if event.get('inputSeq') == denied)
        assert refused['kind'] == 'goal' and refused['reasonCode'] == 'UNKNOWN_INSTRUMENT'
    finally:
        runner.post('stopEpisode')
        thread.join(30)
    assert out['summary']['status'] == 'stopped'


def test_request_view_uses_a_detached_revision_and_coalesces_waiting_requests(thermal, monkeypatch):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session)
    runner = EpisodeRunner('episode-view')
    entered, release = threading.Event(), threading.Event()
    snapshots = {}
    original = SurgicalEngine.view

    def view(engine, **kwargs):
        assert threading.current_thread().name.startswith('episode-view')
        assert engine is not runner.loop.engine
        saved = copy.deepcopy(engine.state['slots'])
        if not entered.is_set():
            entered.set()
            assert release.wait(20.)
            assert engine.state['slots'] == saved
        result = original(engine, **kwargs)
        snapshots[result['stateId']] = result['slots']
        return result

    monkeypatch.setattr(SurgicalEngine, 'view', view)
    thread, events, out = start(runner, session, identity, reply)
    try:
        wait_for(lambda: events and events[0]['kind'] == 'started')
        first = runner.post('requestView', fields=['slots'])
        assert entered.wait(20.)
        revision = runner.loop.revision
        runner.post('setGoal', goal={'kind': 'place', 'slot': 'right',
                                     'pose': {'position': [11., 10., -5.], 'quaternion': Q}})
        superseded = runner.post('requestView', fields=['thermal'])
        latest = runner.post('requestView', fields=['slots'])
        wait_for(lambda: runner.loop.revision >= revision + 5)
        assert not any(event['kind'] == 'view' for event in events)
        release.set()
        wait_for(lambda: any(event.get('inputSeq') == latest and event['kind'] == 'view' for event in events))
        views = [event for event in events if event['kind'] == 'view']
        assert [event['inputSeq'] for event in views] == [latest] and first < superseded < latest
        captured = views[0]
        assert captured['revision'] >= revision + 5
        display_id = f"episode:{runner.episode_id}:{captured['revision']}"
        assert captured['view'] == {'stateId': display_id, 'slots': snapshots[display_id]}
        assert captured['view']['slots']['right']['position'] == [11., 10., -5.]
    finally:
        release.set()
        runner.post('stopEpisode')
        thread.join(30)
    assert out['summary']['status'] == 'stopped' and out['summary']['viewForks'] == 2


def test_view_process_scene_preserves_geometry_arrays(thermal, monkeypatch):
    from resectionlab import surgical_live_loop as live

    open_session, child = thermal
    session, identity = open_session('s')
    child(session)
    engine = session.surgical_sessions[identity][1]
    monkeypatch.setattr(live, '_view_process_engine', None)
    live._open_view_process(live._view_process_source(engine))
    scene = live._view_process_engine.scene
    scene.require_cache_source()
    for name in ('affine', 'spacing', 'inverse', 'labels'):
        original = getattr(engine.scene, name)
        restored = getattr(scene, name)
        assert restored.dtype is original.dtype
        assert restored.strides == original.strides and not restored.flags.writeable
        np.testing.assert_array_equal(restored, original)


def configure_episode(engine, **declarations):
    result = engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1,
                          'clockRevision': 1, 'steppingRevision': 3, 'worldClockHz': 20, **declarations})
    assert result['status'] == 'accepted', result.get('reason')


def run_generated_episode(engine, ticks, goals=(), *, frames=None, observe=None):
    """Install the generated engine as a bridge practice endpoint without a case archive."""
    episode, identity, artifacts = 'practice', 'generated', {}
    record = {'branchId': episode, 'practiceEpisodes': {episode: {}}, 'position': len(engine.actions),
              'branches': {episode: {'actions': engine.actions[:]}}, 'timeline': {episode: engine.history[:]}}
    session = SimpleNamespace(cases={identity: SimpleNamespace(artifacts=artifacts)},
                              surgical_sessions={identity: (None, engine, record, artifacts)})
    runner = EpisodeRunner(episode, real_time=False)
    for goal in goals:
        runner.post('setGoal', goal=goal)

    def before_tick(loop):
        if loop.revision == ticks - 1:
            runner.post('stopEpisode')

    runner.before_tick = before_tick
    events, consumer = [], EpisodeConsumer()

    def emit(event):
        event = json.loads(json.dumps(event, allow_nan=False))
        if event['kind'] == 'viewField':
            consumer.take_view_field(event)
        events.append(event)

    with patch.object(SurgicalEngine, 'view', side_effect=AssertionError('full view in episode publication')):
        summary = runner.run(session, {'caseHash': identity, 'expectedEpisodeId': episode,
                                       'expectedStateId': engine.state_id}, emit,
                             None if frames is None else lambda kind, data: frames.append((kind, data)),
                             _observe_tick=None if observe is None else lambda *_: observe(runner.loop))
    assert summary['status'] == 'stopped', summary.get('failure')
    endpoint = session.surgical_sessions[identity][1]
    assert replay_from(engine.fork(), endpoint.actions[len(engine.actions):],
                       endpoint.history[len(engine.history):]) == endpoint.state_id
    return endpoint, consumer, events, summary


def test_episode_view_fields_follow_vessel_bleeding_and_lumen():
    from tests.test_surgical_vessel_lumen import fixture, public_side_stroke

    engine, _, _ = fixture()
    configure_episode(engine)
    target, _ = public_side_stroke(engine)
    endpoint, consumer, events, _ = run_generated_episode(
        engine, 23, [{'kind': 'move', 'slot': 'right', 'pose': target['pose'], 'parameters': target['parameters'],
                      'apply': True, 'speedMmPerSecond': 12.}])
    view = endpoint.view()
    assert any(segment.get('lateralBreach') for segment in view['vesselLumenV1']['segments'])
    assert endpoint.state['fluid']
    for name in ('vesselLumenV1', 'vesselBleedingV1', 'vesselWounds', 'sources'):
        assert consumer.view_fields[name] == view[name]
    assert any(event.get('name') == 'vesselLumenV1' and 'patch' in event for event in events)


def test_episode_view_fields_follow_pools_with_hydrostatic_bodies():
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from resectionlab import surgical_fluid_hydrostatic as hydrostatic

    engine = SurgicalEngine(build_glioma_case()[1])
    configured = engine.step({'slot': 'left', 'operation': 'position', 'duration': .1, 'position': {'preset': 'supine'}})
    assert configured['status'] == 'accepted', configured.get('reason')
    free = np.flatnonzero(engine.scene.labels == 0)
    cell = int(free[len(free) // 2])
    configure_episode(engine)
    engine.state['fluid'][str(cell)] = .5
    hydrostatic.configure(engine, 2)
    endpoint, consumer, _, _ = run_generated_episode(engine, 8)
    view = endpoint.view()
    assert view['fluidBodiesV2']['bodies'] and view['displayFieldPoolsV1']['pools']
    for name in ('displayFieldPoolsV1', 'fluidBodiesV2'):
        assert consumer.view_fields[name] == view[name]


def test_episode_view_fields_follow_a_detached_tissue_fragment():
    from tests.test_surgical_tissue_fragments import ISLAND, fracture, scene, shell
    from resectionlab import surgical_tissue_mechanics_v4 as hex4

    engine = SurgicalEngine(scene())
    configure_episode(engine, tissueMechanics=hex4.default_declaration((14., 14., 8.), half_width_mm=4.,
                                                                      cells_per_element=1, fractureRevision=2))
    engine.state['removed'] = sorted(set(shell(engine.scene.shape)))
    assert not fracture(engine)['fragments']
    endpoint, consumer, _, _ = run_generated_episode(engine, 3)
    (_, piece), = fracture(endpoint)['fragments'].items()
    assert consumer.view_fields['fragments'] == [
        {'id': 0, 'cells': len(ISLAND), 'holder': None, 'offsetMm': piece['displacementMm']}]


def test_episode_view_fields_follow_bipolar_heating(thermal):
    open_session, child = thermal
    session, identity = open_session('s')
    child(session)
    engine = session.surgical_sessions[identity][1].fork()
    pose = lambda z: {'position': [4.5, 6., z], 'quaternion': Q}
    for action in ({'operation': 'exchange', 'instrument': 'bipolar_forceps'},
                   {'operation': 'place', 'pose': pose(-5.), 'parameters': {'jawOpeningMm': .5, 'power': 0.}},
                   {'operation': 'apply', 'pose': pose(11.8), 'parameters': {'power': 0.}}):
        result = engine.step({'slot': 'left', 'duration': .5, **action})
        assert result['status'] == 'accepted', result.get('reason')
    endpoint, consumer, _, _ = run_generated_episode(
        engine, 8, [{'kind': 'apply', 'slot': 'left', 'seconds': .3, 'parameters': {'power': 1.}}])
    view = endpoint.view()
    assert endpoint.metrics()['bipolarHeatInputJ'] > 0.
    for name in ('thermal', 'bipolarThermalV1'):
        assert consumer.view_fields[name] == view[name]


def test_episode_view_fields_follow_cuts_and_flap_state():
    from tests.test_surgical_revised_tools import coupon, pose, prepare

    engine = coupon('membrane', ((8, 7, 10), (8, 8, 10), (8, 9, 10)))
    configure_episode(engine)
    prepare(engine, 'dural_scissors')
    endpoint, consumer, _, _ = run_generated_episode(
        engine, 12, [{'kind': 'move', 'slot': 'left', 'pose': pose(9.8), 'apply': True, 'speedMmPerSecond': 12.}])
    view = endpoint.view()
    assert view['cutEdges']
    for name in ('cuts', 'cutEdges', 'transectedEdges', 'flapComponents', 'separatedAttachments'):
        assert consumer.view_fields[name] == view[name]


def wall_coupon(law, label=False, n=4):
    from resectionlab import surgical_label_boundary as label_boundary
    from resectionlab import surgical_removal_field as rf
    from resectionlab import surgical_tissue_mechanics_v4 as hex4
    from registered_cortex_coupon import registered_cortex

    engine = SurgicalEngine(registered_cortex(84.2)[0])
    declaration = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': law, 'subSamplesPerAxis': n,
                   'cusaTipRevision': 3 if law == 'pia-clipped-v3' else 2}
    if label:
        declaration['labelBoundary'] = {'law': label_boundary.LAW}
    configure_episode(engine, removalField=declaration, tissueMechanics=hex4.default_declaration(
        (-8., 60., 82.), half_width_mm=3., cells_per_element=2, cutBoundaryRevision=1))
    for action in ({'operation': 'exchange', 'instrument': 'cusa'},
                   {'operation': 'place', 'pose': {'position': [-8., 60., 85.], 'quaternion': [1., 0., 0., 0.]}}):
        result = engine.step({'slot': 'right', 'duration': .1, **action})
        assert result['status'] == 'accepted', result.get('reason')
    return engine


def test_cortical_samples_match_their_fresh_view_through_removal():
    from resectionlab import surgical_pial_boundary as pial
    from resectionlab.surgical_bridge import _with_display_fields

    engine = wall_coupon('pia-clipped-v2')
    frames, snapshots = [], {}

    def observe(loop):
        if frames[-1][0] != stream.FIELD:
            return
        data = frames[-1][1]
        _, header, size, *_ = stream.parse_header(data)
        _, sections = stream.decode_field(data[header:header + size])
        sample = sections[stream.REPLY_JSON].get('cortex')
        if sample and sample['revision'] == loop.revision and loop.revision not in snapshots:
            snapshots[loop.revision] = loop.engine.fork()

    endpoint, consumer, _, summary = run_generated_episode(
        engine, 24, [{'kind': 'move', 'slot': 'right', 'pose': {'position': [-8., 60., 82.8],
                                                              'quaternion': [1., 0., 0., 0.]},
                      'parameters': {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.},
                      'apply': True, 'speedMmPerSecond': 3.}], frames=frames, observe=observe)
    snapshots[summary['ticks'] + 1] = endpoint
    rest = pial._surface(engine.scene).ijk.view('<u4')
    wall = MaterialWall(engine)
    checked = set()
    for kind, data in frames:
        if kind != stream.FIELD:
            continue
        _, header, size, *_ = stream.parse_header(data)
        consumer.take(data[header:header + size])
        sampled = consumer.cortex_revision
        if not sampled or sampled in checked:
            continue
        checked.add(sampled)
        settled = snapshots[sampled]
        expected = _with_display_fields(settled, settled.view(include_history=False))
        for name in ('brainShiftV1', 'sourceVacancyV1', 'cutBoundaryTransportV1'):
            actual = consumer.view_fields.get(name)
            wanted = expected.get(name)
            if wanted is not None and name == 'sourceVacancyV1':
                wanted = {**wanted, 'stateId': ''}
            assert actual == wanted
        before = rest.copy()
        stream_rows = consumer.buffers[stream.PIAL_POSITIONS][1]
        before[stream_rows[:, 0]] = stream_rows[:, 1:]
        after = rest.copy()
        fresh_rows = stream.typed_value(stream.PIAL_POSITIONS, expected[stream.PIAL])
        after[fresh_rows[:, 0]] = fresh_rows[:, 1:]
        np.testing.assert_array_equal(before, after)
        wall.buffer = consumer.buffers[stream.WALL][1]
        assert wall.json_rows() == expected['materialBoundaryV1']['rows']
        for field in (stream.REMOVED_CELLS, stream.MOVED_PAIRS, stream.DEFORMATION_ROWS):
            value = expected.get(stream.TYPED[field][0])
            buffer = consumer.buffers.get(field)
            assert (stream.json_value(field, buffer[1]) if buffer is not None else None) == (
                value if field == stream.REMOVED_CELLS else value or None)
    assert len(checked) >= 3 and summary['ticks'] + 1 in checked


@pytest.mark.parametrize(('law', 'label', 'force_fallback'), [
    ('pia-clipped-v2', False, False), ('pia-clipped-v3', False, False), ('pia-clipped-v3', True, False),
    ('pia-clipped-v3', True, True)])
def test_cusa_episode_wall_reconstructs_exact_view_rows(law, label, force_fallback, monkeypatch):
    from resectionlab import reference_paths
    from resectionlab import surgical_material_boundary as boundary
    from resectionlab import surgical_removal_field as rf

    engine = wall_coupon(law, label)
    frames = []
    if force_fallback:
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {'material-journal'})
    with patch.object(boundary, 'view', side_effect=AssertionError('material view in episode publication')):
        endpoint, consumer, events, summary = run_generated_episode(
            engine, 16, [{'kind': 'move', 'slot': 'right', 'pose': {'position': [-8., 60., 82.8],
                                                                  'quaternion': [1., 0., 0., 0.]},
                          'parameters': {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.},
                          'apply': True, 'speedMmPerSecond': 3.}], frames=frames)
    assert rf.state(endpoint)['removedSubSamples'] > 0
    view = boundary.view(endpoint)
    for kind, data in frames:
        if kind == stream.FIELD:
            _, header, size, *_ = stream.parse_header(data)
            consumer.take(data[header:header + size])
    revision, packed = consumer.buffers[stream.WALL]
    decoder = MaterialWall(engine)
    decoder.buffer = packed
    assert decoder.json_rows() == view['rows']
    if label:
        assert any(row[2] for row in view['rows'])    # vacant rows travel in WALL
        assert summary['wall']['journalCalls'] > 0
        if force_fallback:
            assert summary['wall']['fallbacks'] > 0
            assert summary['wall']['missCauses'] == {'reference': summary['wall']['journalMisses']}
        else:
            assert summary['wall']['journalCalls'] > summary['wall']['journalMisses']
            assert summary['wall']['fallbacks'] == summary['wall']['journalMisses']
    started = events[0]['materialBoundary']
    assert started['wallRowWords'] == (49 if label else 35)
    assert {name: started[name] for name in view if name not in ('rows', 'bandDigest')} == {
        name: value for name, value in view.items() if name not in ('rows', 'bandDigest')}
    digest = next(event for event in events if event['kind'] == 'wallDigest')
    assert digest['revision'] == revision and digest['bandDigest'] == view['bandDigest']
    endpoint_view = endpoint.view()
    assert consumer.view_fields['cutBoundaryTransportV1'] == endpoint_view['cutBoundaryTransportV1']


@pytest.mark.parametrize('label', [False, True])
def test_an_incremental_wall_drops_cells_that_left_publication(label):
    from resectionlab import surgical_material_boundary as boundary
    from resectionlab import surgical_removal_field as rf

    engine = wall_coupon('pia-clipped-v3', label)
    wall = MaterialWall(engine)
    base_field = copy.deepcopy(rf.state(engine))
    point = (engine.scene.inverse @ [-8., 60., 83., 1.])[:3].round().astype(int)
    source = int(np.ravel_multi_index(point, engine.scene.shape))
    mask = np.zeros(wall.frame.count, bool)
    mask[0] = True
    rf.remove_sub_samples(engine, {source: mask})
    if label:
        assert wall.sample_label(engine, wall.label_inputs(engine))
    else:
        wall.sample_mask(engine)
    consumer = EpisodeConsumer()
    set_buffer = wall.buffer
    assert source in set_buffer[0]
    record = stream.record(stream.WALL, 1, set_buffer)
    consumer.take(episode_field_payload(1, 0, [record]))
    if label:
        # A journaled coverage change can drop label rows when a previously displaced body is restored.
        bone = engine.state['operativeExposureV1']['bodies']['bone']
        bone['status'] = 'parked'
        assert wall.sample_label(engine, wall.label_inputs(engine))
        consumer.take(episode_field_payload(2, 1, [stream.record(stream.WALL, 2, wall.buffer,
                                                                consumer.buffers[stream.WALL])]))
        assert len(wall.buffer[0]) > len(set_buffer[0])
        bone['status'] = 'attached'
        assert wall.sample_label(engine, wall.label_inputs(engine))
        assert len(wall.buffer[0]) == len(set_buffer[0])
        revision = 3
    else:
        engine.state['cusaV4'][rf.PROPERTY] = base_field
        wall.sample_mask(engine)
        assert source not in wall.buffer[0]
        revision = 2
    record = stream.record(stream.WALL, revision, wall.buffer, consumer.buffers[stream.WALL])
    consumer.take(episode_field_payload(revision, revision - 1, [record]))
    wall.buffer = consumer.buffers[stream.WALL][1]
    assert wall.json_rows() == boundary.view(engine)['rows']


def test_label_wall_cursor_survives_an_accepted_episode_tick():
    from resectionlab import surgical_material_boundary as boundary

    engine = wall_coupon('pia-clipped-v3', label=True)
    cursor = boundary.wall_cursor(engine)
    outcome = engine.tick_uncommitted({'slot': 'left', 'operation': 'advance', 'duration': .05})
    assert outcome['status'] == 'accepted'
    assert boundary.wall_changes(engine.fork(), cursor) is None
    assert boundary.wall_changes(engine, cursor) is not None


_PUBLICATION_REFERENCES = ('episode-publication-cold', 'episode-pial-binding', 'episode-wall-owned-rows',
                           'episode-field-coalescing', 'episode-pial-display-rows', 'episode-pial-band-overlay')


@pytest.mark.parametrize('references', [(), *((name,) for name in _PUBLICATION_REFERENCES),
                                         (*_PUBLICATION_REFERENCES, 'episode-pial-sparse')],
                         ids=['candidate', *_PUBLICATION_REFERENCES, 'combined-and-sparse'])
def test_sampled_wall_pial_and_transport_match_a_full_view_with_delayed_ack(references, monkeypatch):
    from resectionlab import reference_paths, surgical_material_boundary as boundary
    from resectionlab import surgical_pial_boundary as pial
    from resectionlab.surgical_live_loop import EpisodeViewFields, _buffers_equal

    references = frozenset(references)
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', references)
    engine = wall_coupon('pia-clipped-v2')
    wall = MaterialWall(engine)
    publisher = FieldPublisher(pial_interval_s=0., coalesce=True)
    publisher.prepare(engine)
    assert (publisher.band is not None) == ('episode-publication-cold' not in references)
    publisher.install_wall(wall.buffer, 0, 1)
    every_tick = FieldPublisher(pial_interval_s=0.)
    consumer, json_fields = EpisodeConsumer(), EpisodeViewFields('frame-oracle')
    checked = []

    def fresh_view(current):
        fresh = current.fork()
        for key in ('_source_pial_single_transport', '_source_pial_view', '_source_pial_sparse_motion',
                    '_cut_boundary_transport', '_occupancy_pin'):
            fresh.__dict__.pop(key, None)
        with monkeypatch.context() as scope:
            scope.setattr(reference_paths, 'REFERENCE_PATHS', references | {'episode-pial-binding'})
            return fresh.view(include_history=False)

    def verify(buffers, expected):
        packed_wall = wall.buffer
        wall.buffer = buffers[stream.WALL][1]
        try:
            assert wall.json_rows() == expected['materialBoundaryV1']['rows']
        finally:
            wall.buffer = packed_wall
        rest = pial._surface(engine.scene).ijk.astype('<f4').view('<u4')
        full_rows = stream.typed_value(stream.PIAL_POSITIONS, expected[stream.PIAL])
        want = rest.copy()
        want[full_rows[:, 0]] = full_rows[:, 1:]
        published = buffers[stream.PIAL_POSITIONS][1]
        got = rest.copy()
        got[published[:, 0]] = published[:, 1:]
        assert got.tobytes() == want.tobytes()
        for field in (stream.REMOVED_CELLS, stream.MOVED_PAIRS, stream.DEFORMATION_ROWS, stream.FLUID_CELLS):
            value = expected.get(stream.TYPED[field][0])
            want = stream.typed_value(field, value) if value or field == stream.REMOVED_CELLS else None
            if want is None:
                assert field not in buffers
            else:
                assert _buffers_equal(buffers[field][1], want)
        assert consumer.view_fields['cutBoundaryTransportV1'] == expected['cutBoundaryTransportV1']

    def verify_sent(revision, expected, *, final=False):
        base, records = publisher.records(revision)
        assert consumer.take(episode_field_payload(revision, base, records, final=final)) == revision
        verify(consumer.buffers, expected)
        checked.append(revision)

    def publish(revision, current, _):
        wall.sample_mask(current)
        publisher.install_wall(wall.buffer, revision, revision)
        publisher.sample(current, revision)
        json_fields.sample(current, revision, consumer.take_view_field)
        expected = fresh_view(current)
        every_tick.install_wall(wall.buffer, revision, revision)
        every_tick.sample(current, revision, force=True)
        verify(every_tick.current, expected)
        if publisher.due(revision):
            verify_sent(revision, expected)
        if revision % 5 == 0 and consumer.revision:
            publisher.ack(consumer.revision)

    loop = EpisodeLoop(engine, publish=publish)
    loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': {'position': [-8., 60., 82.8],
                                                           'quaternion': [1., 0., 0., 0.]},
                   'parameters': {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.},
                   'apply': True, 'speedMmPerSecond': 3.})
    loop.run(ticks=16)
    loop.close()
    assert boundary.rf.state(engine)['removedSubSamples'] > 0
    final = loop.revision + 1
    publisher.sample(engine, final, force=True)
    json_fields.sample(engine, final, consumer.take_view_field, force=True)
    verify_sent(final, fresh_view(engine), final=True)
    assert checked[-1] == 17 and len(checked) >= 3
    assert bool(publisher.coalesced_samples) == ('episode-field-coalescing' not in references)


def test_scene_edit_in_foreign_hook_discards_tentative_episode_ticks(thermal):
    from resectionlab.surgical_scene import metadata_scope_open

    open_session, child = thermal
    session, identity = open_session('scene-hook')
    endpoint = child(session)
    initial_id = endpoint['view']['stateId']
    engine = session.surgical_sessions[identity][1]
    runner = EpisodeRunner('scene-hook', real_time=False)
    events = []

    def mutate(loop):
        assert not metadata_scope_open()
        if loop.revision == 5:
            loop.engine.scene.properties['injectedEdit'] = True

    runner.before_tick = mutate
    try:
        summary = runner.run(session, {'caseHash': identity, 'expectedStateId': initial_id,
                                       'expectedEpisodeId': endpoint['branchId']}, events.append,
                             _exclusive_scene=True)
    finally:
        engine.scene.properties.pop('injectedEdit', None)
    assert summary['failure']['code'] == 'EPISODE_SCENE_CHANGED'
    assert summary['failure']['uncommittedTicksLost'] == 5
    assert summary['failure']['lastCommittedStateId'] == initial_id
    assert session.surgical_sessions[identity][1] is engine
    assert events[-1]['kind'] == 'failed'
    full = request(session, 'surgicalRehearsal', caseHash=identity, command='inspect', practiceHistory='selected')
    assert full['view']['stateId'] == initial_id


def test_exposure_bodies_are_an_ordered_view_field_equal_to_the_full_view():
    """`operativeExposureV1` rides the viewField lane: a full value first, then patches, equal to the full view's field."""
    import math
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from resectionlab.surgical_live_loop import EpisodeViewFields

    engine = SurgicalEngine(build_glioma_case()[1])
    fields, consumer, events = EpisodeViewFields('exposure-field'), EpisodeConsumer(), []

    def emit(event):
        event = json.loads(json.dumps(event, allow_nan=False))
        events.append(event)
        consumer.take_view_field(event)

    def full(current):
        return json.loads(json.dumps(current.view(include_history=False)['operativeExposureV1'], allow_nan=False))

    fields.sample(engine, 1, emit)
    exposure = [event for event in events if event['name'] == 'operativeExposureV1']
    assert len(exposure) == 1 and 'value' in exposure[0]
    assert consumer.view_fields['operativeExposureV1'] == full(engine)
    fields.sample(engine, 2, emit)          # nothing changed: nothing is sent
    assert len([event for event in events if event['name'] == 'operativeExposureV1']) == 1

    cut = engine.fork()                      # an incision under way: some seam edges cut, the scalp incised
    scalp = cut.state['operativeExposureV1']['bodies']['scalp']
    scalp.update(status='incised', cut=list(range(12)))
    fields.sample(cut, 3, emit)
    cutting = [event for event in events if event['name'] == 'operativeExposureV1'][-1]
    assert 'patch' in cutting and len(json.dumps(cutting)) < 4000     # the cut edges, not the whole field again
    wanted = full(cut)
    assert consumer.view_fields['operativeExposureV1'] == wanted
    assert wanted['bodies']['scalp']['cutCount'] == 12 and len(wanted['bodies']['scalp']['seamEdges']) == 12

    reflected = cut.fork()                   # a reflected, held flap: pose and holder change
    body = reflected.state['operativeExposureV1']['bodies']['dura']
    body.update(status='reflected', angleRad=math.radians(70), heldBy='left')
    fields.sample(reflected, 4, emit)
    assert consumer.view_fields['operativeExposureV1'] == full(reflected)
    assert consumer.view_fields['operativeExposureV1']['bodies']['dura']['heldBy'] == 'left'
    assert consumer.view_revisions['operativeExposureV1'] == 4
