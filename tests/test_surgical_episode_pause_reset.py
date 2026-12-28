"""Pause, resume and reset of the persistent revision-3 episode (surgical_live_loop.EpisodeRunner, surgical_bridge).

The generated thermal coupon with the CUSA and suction-traction profiles added (a practice control declared for the
test): its right hand cuts, its left hand takes a suction hold. Everything runs on the one engine of the one writer.
"""
import copy
import json
import threading
import time
from dataclasses import replace

import pytest

from resectionlab import reference_paths
from resectionlab import surgical_cusa_v4 as cusa
from resectionlab import surgical_practice as practice
from resectionlab import surgical_state_stream as stream
from resectionlab import surgical_suction_traction as suction
from resectionlab.core import thaw_json
from resectionlab.desktop_bridge import BridgeSession
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_environment import SCHEMA, standardize
from resectionlab.surgical_live_loop import EpisodeRunner
from resectionlab.surgical_scene import from_case

from test_surgical_episode_bridge import SCRIPTS, Q, replay_from, request, wait_for

CUT = {'amplitude': 1., 'aspiration': .5}
FRAZIER = {'aspiration': .5}


def pose(x, y, z):
    return {'position': [x, y, z], 'quaternion': Q}


# The right hand cuts: placed above the coupon, moved to its surface, activated and applying for 8 s (cells or sub-samples are
# removed); the left hand's suction takes a hold on the tissue. Then some idle ticks.
CUTTING = [
    ('goal', {'kind': 'exchange', 'slot': 'right', 'instrument': 'cusa'}),
    ('goal', {'kind': 'place', 'slot': 'right', 'pose': pose(5., 6., -5.)}),
    ('goal', {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., 10.), 'speedMmPerSecond': 10.}),
    ('goal', {'kind': 'activate', 'slot': 'right', 'parameters': CUT}),
    ('goal', {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., 11.), 'apply': True, 'parameters': CUT,
              'speedMmPerSecond': 2.}),
    ('goal', {'kind': 'apply', 'slot': 'right', 'seconds': 8., 'parameters': CUT}),
    ('goal', {'kind': 'exchange', 'slot': 'left', 'instrument': 'frazier_suction'}),
    ('goal', {'kind': 'place', 'slot': 'left', 'pose': pose(10., 8., -3.)}),
    ('goal', {'kind': 'activate', 'slot': 'left', 'parameters': FRAZIER}),
    ('goal', {'kind': 'move', 'slot': 'left', 'pose': pose(10., 8., 10.), 'speedMmPerSecond': 5.}),
    ('settle',),
    ('wait', 20),
]
# What the state then differs by: more cutting at the same place and the hold pulled deeper.
MORE = [
    ('goal', {'kind': 'apply', 'slot': 'right', 'seconds': 2., 'parameters': CUT}),
    ('goal', {'kind': 'move', 'slot': 'left', 'pose': pose(10., 8., 11.), 'speedMmPerSecond': 5.}),
    ('settle',),
    ('wait', 10),
]


@pytest.fixture
def cutter(tmp_path, monkeypatch):
    """``(open_session, child)``: a saved thermal-coupon boundary that can cut and hold, opened in fresh sessions."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    from resectionlab.imaging import save_case
    case, scene = make_case()
    properties = thaw_json(case.metadata)
    properties['surgical_properties'][cusa.PROPERTY] = cusa.default_profile()
    properties['surgical_properties'][suction.PROPERTY] = {'schema': suction.SCHEMA}
    case = replace(case, metadata=properties)
    scene = standardize(from_case(case, scene.regions))
    engine = SurgicalEngine(scene)
    for field in ({'mechanicsRevision': 2}, {'clockRevision': 1}):
        assert engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, **field})['status'] == 'accepted'
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions, 'branchId': 'configured-start', 'position': 2,
              'parents': {'configured-start': None}, 'branches': {'configured-start': engine.snapshot()}}
    parent = tmp_path / 'parent.ressectionlab'
    save_case(case, parent, artifacts={'surgical_toolbox': record})
    sessions = []

    def open_session(name):
        session = BridgeSession(tmp_path / name)
        identity = request(session, 'loadCase', path=str(parent))['caseHash']
        # The coupon is a control of this test: its scene and physics are the qualified ones.
        monkeypatch.setitem(practice.CONTROLS, identity,
                            (scene.identity, practice.model_hash(record['branches']['configured-start'])))
        sessions.append(session)
        return session, identity

    def child(session, identity, **options):
        declaration = {'steppingRevision': 3, 'worldClockHz': 40}
        return request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                       practiceHistory='selected', **declaration, **options)
    try:
        yield open_session, child
    finally:
        for session in sessions:
            session.close()


class Writer:
    """One episode runner on its own thread (the single writer), its JSON events and binary frames in one ordered log."""

    def __init__(self, session, identity, reply, *, episode='episode', real_time=False, expected=None, script=None,
                 tail=20, binary=True):
        self.runner = EpisodeRunner(episode, real_time=real_time)
        self.log, self.out, self.lock = [], {}, threading.Lock()
        self.args = {'caseHash': identity, 'expectedEpisodeId': reply['branchId'],
                     'expectedStateId': expected or reply['view']['stateId']}
        self.session, self.binary = session, binary
        if script is not None:
            self.runner.before_tick = self._driver(script, tail)
        self.thread = threading.Thread(target=self._body, name='episode-writer')

    def _emit(self, event):
        with self.lock:
            self.log.append(('event', event))

    def _emit_binary(self, kind, data):
        with self.lock:
            self.log.append(('frame', (kind, data)))

    def _body(self):
        try:
            self.out['summary'] = self.runner.run(self.session, self.args, self._emit,
                                                  self._emit_binary if self.binary else None)
        except Exception as error:  # noqa: BLE001 - surfaced by the test
            self.out['error'] = error

    def start(self):
        self.thread.start()
        wait_for(lambda: self.events('started'))
        return self

    def _driver(self, script, tail):
        """The script's items one after another (each goal once the hands' goals ended), as the loop's own tick hook:
        the same script gives the same ticks on every run."""
        state = {'i': 0, 'wait': 0, 'idle_from': None}

        def hook(loop):
            if state['i'] >= len(script):
                if state['idle_from'] is None:
                    state['idle_from'] = loop.revision
                if loop.revision - state['idle_from'] >= tail:
                    self.runner.post('stopEpisode')
                return
            item = script[state['i']]
            if item[0] == 'settle':            # until every goal ended
                if not loop.goals:
                    state['i'] += 1
            elif item[0] == 'until':             # up to a tick of the run, whoever ran the ticks before it
                if loop.revision >= item[1]:
                    state['i'] += 1
            elif item[0] == 'wait':
                state['wait'] = state['wait'] or item[1]
                state['wait'] -= 1
                if not state['wait']:
                    state['i'] += 1
            elif item[0] == 'pause':           # a pause and its resume in the same mailbox batch
                self.runner.post('pauseEpisode')
                self.runner.post('resumeEpisode')
                state['i'] += 1
            elif item[0] == 'raw':             # commands posted whatever the hands do
                for command, payload in item[1]:
                    self.runner.post(command, **payload)
                state['i'] += 1
            elif item[0] == 'goal' and not loop.goals:
                self.runner.post('setGoal', goal=item[1])
                state['i'] += 1
        return hook

    def events(self, kind=None, **match):
        with self.lock:
            rows = [item for tag, item in self.log if tag == 'event']
        return [e for e in rows if (kind is None or e['kind'] == kind) and all(e.get(k) == v for k, v in match.items())]

    def frames(self, kind=None):
        with self.lock:
            rows = [item for tag, item in self.log if tag == 'frame']
        return [data for k, data in rows if kind is None or k == kind]

    def frame_rows(self):
        with self.lock:
            return [item for tag, item in self.log if tag == 'frame']

    def finish(self):
        self.thread.join(60)
        assert not self.thread.is_alive()
        assert 'error' not in self.out, self.out.get('error')
        return self.out['summary']

    def commit_ids(self):
        return [e['stateId'] for e in self.events('commit')]


def run_script(session, identity, reply, script, *, expected=None, episode='episode', **options):
    writer = Writer(session, identity, reply, script=script, episode=episode, expected=expected, **options).start()
    return writer, writer.finish()


def engine_of(session, identity):
    return session.surgical_sessions[identity][1]


def view_digest(view):
    return json.dumps(view, sort_keys=True, default=str)


def removed_something(engine):
    """Tissue is gone (cells or sub-samples) or the CUSA has aspirated some of it."""
    from resectionlab import surgical_removal_field as removal_field
    field = removal_field.state(engine)
    return (bool(engine.state['removed']) or (field is not None and field['removedSubSamples'] > 0)
            or any(value > 0 for value in engine.state['cusaV4']['progressMm3'].values()))


# --- P1: pause and resume ---------------------------------------------------------------------------------------------
def test_pause_ends_goals_deactivates_the_cutter_keeps_the_hold_and_resume_does_not_burst(cutter):
    open_session, child = cutter
    session, identity = open_session('s')
    reply = child(session, identity)
    writer = Writer(session, identity, reply, episode='episode-pause', real_time=True).start()
    runner = writer.runner
    def do(goal):
        seq = runner.post('setGoal', goal=goal)
        wait_for(lambda: writer.events('goal', slot=goal['slot'], goal=goal['kind'], setSeq=seq), 30)
        # (a move into the tissue ends partial at contact)
        assert writer.events('goal', setSeq=seq)[0]['status'] in ('done', 'partial', 'accepted'), writer.events('goal', setSeq=seq)

    for _, goal in (CUTTING[0], CUTTING[1], CUTTING[2], CUTTING[3]):
        do(goal)
    # The left hand takes a suction hold: it must outlive the pause.
    for _, goal in CUTTING[6:10]:
        do(goal)
    assert 'left' in engine_state(runner)['holds'], writer.events('goal')[-3:]
    # The cutter applies, moving: a goal in flight with the tool active.
    moving = runner.post('setGoal', goal={'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., 13.), 'apply': True,
                                          'parameters': CUT, 'speedMmPerSecond': 1.})
    wait_for(lambda: runner.loop.goals.get('right') is not None and runner.loop.goals['right'].input_seq == moving
             and runner.loop.goals['right'].sampled >= 5)
    state = engine_state(runner)
    assert state['slots']['right']['active'] and runner.loop.goals['right'].goal['kind'] == 'move'

    pause = runner.post('pauseEpisode')
    wait_for(lambda: writer.events('paused'), 30)
    paused = writer.events('paused')[0]
    assert paused['inputSeq'] == pause and paused['deactivated'] == ['right'] and paused['schema'] == writer.events()[0]['schema']
    assert paused['revision'] == runner.loop.revision and paused['simSeconds'] == runner.loop.rows[-1]['simSeconds']
    # The goal ended as a cancelled goal: the pause's sequence ends it, its own set sequence is kept.
    ended = writer.events('goal', goal='move', status='cancelled')[0]
    assert ended['reason'] == 'EPISODE_PAUSED' and ended['inputSeq'] == pause and ended['setSeq'] == moving
    # The tool is inactive in the engine; the hold, the other hand and its instrument are kept.
    state = engine_state(runner)
    assert not state['slots']['right']['active'] and state['slots']['right']['instrument'] == 'cusa'
    assert 'left' in state['holds'] and state['slots']['left']['active']
    # The order of the log: the deactivate's commit, the FIELD of the committed state, then the paused event.
    tags = [(tag, item['kind'] if tag == 'event' else item[0]) for tag, item in writer.log]
    index = tags.index(('event', 'paused'))
    assert ('event', 'commit') in tags[:index] and ('frame', stream.FIELD) in tags[index - 3:index]
    last_commit = max(i for i, tag in enumerate(tags[:index]) if tag == ('event', 'commit'))
    assert writer.events('commit')[-1]['stateId'] == runner.loop.state_id
    assert last_commit < index and tags[last_commit + 1:index].count(('frame', stream.FIELD)) == 1
    # The deactivate ran through the ordinary tick path, as an input effect of the pause.
    effects = [row for e in writer.events('inputEffects') for row in e['effects'] if row['inputSeq'] == pause]
    assert effects and effects[0]['slot'] == 'right' and effects[0]['operation'] == 'deactivate'
    assert effects[0]['toolStateChanged'] is True
    # No tick runs and no simulated time passes while paused.
    ticks, elapsed = len(runner.loop.rows), engine_state(runner)['elapsedSeconds']
    time.sleep(1.2)
    assert len(runner.loop.rows) == ticks and engine_state(runner)['elapsedSeconds'] == elapsed
    # A goal or a cancel is answered, never dropped: refused with the pause's reason.
    again = runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'seconds': .1, 'parameters': CUT})
    cancel = runner.post('cancelGoal', slot='left')
    wait_for(lambda: len(writer.events('goal', status='refused')) >= 2)
    refused = {e['inputSeq']: e for e in writer.events('goal', status='refused')}
    assert refused[again]['reason'] == refused[cancel]['reason'] == 'EPISODE_PAUSED' and refused[again]['goal'] == 'apply'
    rows = {row['inputSeq']: row for e in writer.events('inputEffects') for row in e['effects']}
    assert rows[again]['noEffectReason'] == rows[cancel]['noEffectReason'] == 'EPISODE_PAUSED'
    assert len(runner.loop.rows) == ticks and 'left' in engine_state(runner)['holds']
    # A second pause is idempotent; a view is still served.
    second = runner.post('pauseEpisode')
    wait_for(lambda: len(writer.events('paused')) == 2)
    assert writer.events('paused')[1]['inputSeq'] == second and writer.events('paused')[1]['revision'] == paused['revision']
    view = runner.post('requestView', fields=['slots'])
    wait_for(lambda: writer.events('view', inputSeq=view))
    assert len(runner.loop.rows) == ticks

    # Resume: pacing is re-anchored, so the 1.2 s that passed are not owed.
    resume = runner.post('resumeEpisode')
    wait_for(lambda: writer.events('resumed'))
    assert writer.events('resumed')[0]['inputSeq'] == resume and writer.events('resumed')[0]['revision'] == paused['revision']
    began = time.perf_counter()
    first = runner.loop.revision
    time.sleep(1.0)
    gained = runner.loop.revision - first
    assert gained <= 40 + 4, f'a burst of {gained} ticks in the first second after the resume'
    assert gained >= 20 and runner.loop.rows[-1]['behindTicks'] <= 1
    assert time.perf_counter() - began >= 1.0
    assert 'left' in engine_state(runner)['holds'] and not engine_state(runner)['slots']['right']['active']
    # Goals are accepted again.
    runner.post('setGoal', goal={'kind': 'activate', 'slot': 'right', 'parameters': CUT})
    wait_for(lambda: engine_state(runner)['slots']['right']['active'])
    runner.post('resumeEpisode')            # not paused: the same event, nothing else
    wait_for(lambda: len(writer.events('resumed')) == 2)
    runner.post('stopEpisode')
    summary = writer.finish()
    assert summary['status'] == 'stopped' and summary['pausedSeconds'] >= 1.2
    assert summary['ticksPerSecond'] < 40 * 1.15      # the paused span is outside the rate
    # The recording replays: every commit id is reproduced from the episode's start.
    engine = engine_of(session, identity)
    assert engine.state_id == summary['stateId']


def engine_state(runner):
    return runner.loop.engine.state


# --- P2: pause equivalence --------------------------------------------------------------------------------------------
def commits_of(session, identity, reply, script):
    """The commit ids, the summary and the endpoint engine of ``script``; the recording replays to every id."""
    start = engine_of(session, identity).fork()
    writer, summary = run_script(session, identity, reply, script)
    engine = engine_of(session, identity)
    assert engine.state_id == summary['stateId']
    first = len(start.actions)
    assert replay_from(start, engine.actions[first:], engine.history[len(start.history):]) == summary['stateId']
    return writer.commit_ids(), summary, engine


@pytest.mark.parametrize('active', [True, False])
def test_a_pause_between_commit_boundaries_equals_the_explicit_cancel_and_deactivate_plus_one_commit(cutter, active):
    """Documented expectation. ``pauseEpisode`` = ``cancelGoal`` of every hand + ``deactivate`` of every transiently active
    hand + one commit (and the lanes' flush). So against a run that sends those inputs itself (no pause), the commit state
    ids are equal up to and including the deactivate checkpoint; the pause adds exactly ONE commit, an idle ``advance`` of
    the tick that ended the deactivate goal (with nothing active: of whatever ran since the last checkpoint); and, as every
    tick is the same tick, the final state id is equal (a state id hashes the state, not how its ticks were chunked into
    actions; only the commits between the pause and the end sit at other ticks). The ``resume`` adds nothing. A pause that is only resumed (no inputs between) is unpaced and takes no time."""
    open_session, child = cutter
    head = CUTTING[:6] if active else CUTTING[:3]
    moving = ('goal', {'kind': 'move', 'slot': 'right', 'pose': pose(5., 6., 13. if active else 5.), 'apply': active,
                       **({'parameters': CUT} if active else {}), 'speedMmPerSecond': 1.})
    tail = [('until', 700)]
    paused_script = [*head, moving, ('wait', 25), ('pause',), *tail]
    equivalent = [*head, moving, ('wait', 25),
                  ('raw', [('cancelGoal', {'slot': 'right'}),
                           *([('setGoal', {'goal': {'kind': 'deactivate', 'slot': 'right'}})] if active else [])]),
                  *tail]
    session_a, identity = open_session('a')
    reply_a = child(session_a, identity)
    ids_a, summary_a, engine_a = commits_of(session_a, identity, reply_a, equivalent)
    session_b, identity = open_session('b')
    reply_b = child(session_b, identity)
    ids_b, summary_b, engine_b = commits_of(session_b, identity, reply_b, paused_script)
    assert not engine_b.state['slots']['right']['active'] and engine_a.state['slots']['right']['active'] is False
    if not active:
        # Nothing to deactivate: the commit the pause makes is the one the change from motion to idle makes anyway.
        assert ids_a == ids_b
    else:
        # Equal up to the pause's own extra commit, which follows the deactivate checkpoint of both runs ...
        common = next(i for i, (a, b) in enumerate(zip(ids_a, ids_b)) if a != b)
        assert common >= 3 and len(ids_b) >= len(ids_a)
        offset_a, offset_b = len(engine_a.actions) - len(ids_a), len(engine_b.actions) - len(ids_b)
        assert engine_b.history[len(engine_b.history) - len(ids_b) + common]['stateBefore'] == ids_a[common - 1] == ids_b[common - 1]
        deactivate = engine_a.actions[offset_a + common - 1]
        assert deactivate['operation'] == 'quanta' and deactivate['controls'][0][0]['operation'] == 'deactivate'
        # ... and is the idle tick that ended the deactivate goal, an ``advance`` of one tick.
        assert engine_b.actions[offset_b + common]['operation'] == 'advance'
        assert engine_b.actions[offset_b + common]['duration'] == pytest.approx(1 / 40)
    assert summary_a['ticks'] == summary_b['ticks'] and summary_a['simulatedSeconds'] == summary_b['simulatedSeconds']
    # The same ticks end in the same world, whatever the chunking of the commits in between.
    from test_surgical_stepping_revision_3 import world
    assert world(engine_a) == world(engine_b)
    assert engine_a.state_id == summary_a['stateId'] == summary_b['stateId'] == engine_b.state_id


def test_a_pause_while_idle_with_nothing_active_only_adds_a_commit_and_the_same_final_state(cutter):
    open_session, child = cutter
    script = [*CUTTING[:3], ('until', 100), ('pause',), ('until', 200)]
    plain = [item for item in script if item[0] != 'pause']
    session_a, identity = open_session('a')
    ids_a, summary_a, engine_a = commits_of(session_a, identity, child(session_a, identity), plain)
    session_b, identity = open_session('b')
    reply = child(session_b, identity)
    ids_b, summary_b, engine_b = commits_of(session_b, identity, reply, script)
    from test_surgical_stepping_revision_3 import world
    assert summary_a['ticks'] == summary_b['ticks'] > 200 and world(engine_a) == world(engine_b)
    assert engine_a.state_id == engine_b.state_id
    common = next(i for i, (a, b) in enumerate(zip(ids_a, ids_b)) if a != b)
    pause = engine_b.history[len(engine_b.history) - len(ids_b) + common]
    # The one commit the pause adds closes the idle run so far: an advance of the ticks since the last checkpoint.
    action = engine_b.actions[len(engine_b.actions) - len(ids_b) + common]
    assert action['operation'] == 'advance' and pause['stateBefore'] == ids_b[common - 1] == ids_a[common - 1]
    assert len(ids_b) in (len(ids_a) + 1, len(ids_a))


# --- P3-P5: reset to the retained baseline ----------------------------------------------------------------------------
def reset(session, identity, episode):
    return request(session, 'surgicalRehearsal', caseHash=identity, command='resetPractice', expectedEpisodeId=episode,
                   practiceHistory='selected')


def reference_store(monkeypatch, on):
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference',
                        lambda name: (on and name == 'material-field-store') or original(name))


@pytest.mark.parametrize('mode', ['whole-cell', 'removal-field', 'removal-field-reference-store'])
def test_reset_restores_the_baseline_and_the_same_script_gives_the_same_ids(cutter, monkeypatch, mode):
    """P3 and P5: after cutting, a hold, more cutting and a hold pulled deeper, ``resetPractice`` gives the baseline's
    state id and view, a new practice episode id, and the same script again gives the same commit ids (and twice in a row,
    on both stores of the sub-cell removal field)."""
    open_session, child = cutter
    reference_store(monkeypatch, mode == 'removal-field-reference-store')
    session, identity = open_session('s')
    options = {} if mode == 'whole-cell' else {'removalField': True}
    reply = child(session, identity, retainBaseline=True, **options)
    base_id, v1 = reply['view']['stateId'], view_digest(reply['view'])
    baseline_engine = session.surgical_practice_baselines[identity].engine
    assert baseline_engine is not engine_of(session, identity) and baseline_engine.state_id == base_id
    if mode != 'whole-cell':
        from resectionlab import surgical_removal_field as removal_field
        assert removal_field.state(baseline_engine) is not None

    first, summary = run_script(session, identity, reply, CUTTING, episode='script-1')
    ids, final = first.commit_ids(), summary['stateId']
    cut = engine_of(session, identity)
    assert removed_something(cut) and 'left' in cut.state['holds'] and final != base_id and len(ids) >= 6
    # The baseline was not touched by the episode that ran on its fork.
    assert baseline_engine.state_id == base_id and not baseline_engine.state['holds']

    _, more = run_script(session, identity, reply, MORE, expected=final, episode='script-2')
    assert more['stateId'] not in (base_id, final)

    after = reset(session, identity, reply['branchId'])
    assert after['branchId'] != reply['branchId'] and after['practiceEpisode']['episodeId'] == after['branchId']
    assert after['view']['stateId'] == base_id and view_digest(after['view']) == v1
    assert set(after) == set(reply)
    restored = engine_of(session, identity)
    assert restored is not baseline_engine and restored.state_id == base_id
    assert not restored.state['holds'] and not any(slot['active'] for slot in restored.state['slots'].values())
    assert not removed_something(restored) and restored.actions == baseline_engine.actions

    again, summary = run_script(session, identity, after, CUTTING, episode='script-3')
    assert again.commit_ids() == ids and summary['stateId'] == final
    assert baseline_engine.state_id == base_id          # still the baseline for the next reset

    # Twice in a row: each reset names the episode it replaces, and each gives a new id and the baseline again.
    one = reset(session, identity, after['branchId'])
    two = reset(session, identity, one['branchId'])
    assert len({reply['branchId'], after['branchId'], one['branchId'], two['branchId']}) == 4
    assert one['view']['stateId'] == two['view']['stateId'] == base_id and view_digest(two['view']) == v1
    third, summary = run_script(session, identity, two, CUTTING, episode='script-4')
    assert third.commit_ids() == ids and summary['stateId'] == final
    # An old episode id is refused: nothing of it can be started or reset again.
    with pytest.raises(ValueError, match='EPISODE_STALE'):
        reset(session, identity, after['branchId'])
    with pytest.raises(ValueError, match='EPISODE_STALE'):
        EpisodeRunner('late', real_time=False).run(
            session, {'caseHash': identity, 'expectedEpisodeId': reply['branchId'],
                      'expectedStateId': summary['stateId']}, lambda payload: None)


def test_reset_while_a_goal_is_active_and_fields_are_unacknowledged_ends_the_writer_cleanly(cutter):
    open_session, child = cutter
    session, identity = open_session('s')
    reply = child(session, identity, retainBaseline=True, removalField=True)
    base_id = reply['view']['stateId']
    writer = Writer(session, identity, reply, episode='live-episode').start()
    runner = writer.runner

    def do(goal):
        seq = runner.post('setGoal', goal=goal)
        wait_for(lambda: writer.events('goal', setSeq=seq), 30)
    for _, goal in CUTTING[:5]:
        do(goal)
    # A steering goal with no velocity, applying: it lasts until it is cancelled.
    steer = runner.post('setGoal', goal={'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., 0.],
                                         'apply': True, 'parameters': CUT})
    wait_for(lambda: runner.loop.goals.get('right') is not None and runner.loop.goals['right'].input_seq == steer
             and runner.loop.goals['right'].sampled >= 60 and writer.frames(stream.FIELD))
    assert writer.thread.is_alive()
    sent = len(writer.frames(stream.FIELD))                      # no acknowledgement was ever sent

    result = reset(session, identity, reply['branchId'])
    assert not writer.thread.is_alive()                          # the writer was joined before the state was replaced
    summary = writer.finish()
    assert summary['status'] == 'stopped' and summary['reason'] == 'reset' and summary['saves'] == []
    assert result['view']['stateId'] == base_id and engine_of(session, identity).state_id == base_id
    # Its goal ended as cancelled, its terminal frames went out (the final FIELD, then END), all with the old loop id.
    assert writer.events('goal', status='cancelled')[-1]['goal'] == 'steer'
    kinds = [kind for kind, data in writer.frame_rows()]
    assert kinds[-1] == stream.END and stream.FIELD in kinds[-3:] and len(writer.frames(stream.FIELD)) >= sent
    assert {stream.parse_header(data)[6] for kind, data in writer.frame_rows()} == {'live-episode'}
    # The old practice episode id (the one its events and frames belong to) is stale for every later request.
    assert result['branchId'] != reply['branchId']
    with pytest.raises(ValueError, match='EPISODE_STALE'):
        EpisodeRunner('late', real_time=False).run(
            session, {'caseHash': identity, 'expectedEpisodeId': reply['branchId'], 'expectedStateId': base_id},
            lambda payload: None)
    # The new endpoint runs an episode from the baseline.
    _, again = run_script(session, identity, result, [CUTTING[0], ('wait', 5)], episode='after-reset')
    assert again['status'] == 'stopped' and again['startPosition'] == len(session.surgical_practice_baselines[identity].engine.actions)


def test_reset_without_a_baseline_or_for_another_episode_is_refused_and_a_plain_resume_keeps_none(cutter, tmp_path):
    open_session, child = cutter
    session, identity = open_session('plain')
    reply = child(session, identity)
    assert identity not in session.__dict__.get('surgical_practice_baselines', {})
    with pytest.raises(ValueError, match='PRACTICE_BASELINE_MISSING') as refused:
        reset(session, identity, reply['branchId'])
    assert refused.value.code == 'PRACTICE_BASELINE_MISSING'      # the code the sidecar reports
    # The refusal changed nothing: the endpoint still runs.
    _, summary = run_script(session, identity, reply, [CUTTING[0], ('wait', 5)], episode='still-runs')
    assert summary['status'] == 'stopped'
    with pytest.raises(ValueError, match='INVALID_ARGUMENT'):
        child(session, identity, retainBaseline='yes')
    # The reply of a resume with the argument is the reply of a resume without it (apart from the episode's own id), and
    # the baseline it keeps names the displayed episode (a request for any other is stale).
    other, other_identity = open_session('retaining')
    retained = child(other, other_identity, retainBaseline=True)
    assert view_digest(retained['view']) == view_digest(reply['view']) and set(retained) == set(reply)
    assert other.surgical_practice_baselines[other_identity].current == retained['branchId']
    with pytest.raises(ValueError, match='EPISODE_STALE'):
        reset(other, other_identity, reply['branchId'])


def test_a_save_after_a_reset_reopens_at_the_baseline(cutter, tmp_path):
    open_session, child = cutter
    session, identity = open_session('s')
    reply = child(session, identity, retainBaseline=True)
    run_script(session, identity, reply, CUTTING[:6], episode='cut')
    after = reset(session, identity, reply['branchId'])
    saved = tmp_path / 'after-reset.ressectionlab'
    request(session, 'saveCase', caseHash=identity, path=str(saved))
    assert session.__dict__.get('surgical_pending_commit') is None
    fresh = BridgeSession(tmp_path / 'fresh')
    try:
        reopened = request(fresh, 'loadCase', path=str(saved))['caseHash']
        inspected = request(fresh, 'surgicalRehearsal', caseHash=reopened, command='inspect', practiceHistory='selected')
        assert inspected['branchId'] == after['branchId'] and inspected['view']['stateId'] == reply['view']['stateId']
    finally:
        fresh.close()


# --- P3 on the real Sandbox start (tests/sandbox_start.py; skipped when absent) -------------------------------------------
from sandbox_start import SANDBOX_START, declared_tissue_mechanics  # noqa: E402

needs_real_start = pytest.mark.skipif(not SANDBOX_START.exists(), reason='real prepared package absent (optional local data)')


def _real_script():
    """CUSA from the prepared stand-off: withdraw, onto A, cut 1.5 mm, leave; then onto B, 14 mm away (the box follows
    the tool, so A's elements go dormant under persistence revision 1); then idle."""
    import test_surgical_episode_tool_matrix as matrix
    import test_surgical_episode_persistence as persistence
    sites = persistence._sites()
    goal = lambda kind, **rest: ('goal', {'kind': kind, 'slot': 'right', **rest})
    steps = [goal('withdraw')]
    for label, step in matrix._approach(sites['A']):
        steps.append(goal(**{'kind': step['kind'], **{k: v for k, v in step.items() if k != 'kind'}}))
    steps += [goal('activate', parameters=CUT),
              goal('move', apply=True, parameters=CUT, **{**matrix._stroke(sites['A'], 1.5), 'speedMmPerSecond': 1.}),
              goal('deactivate'), goal('withdraw')]
    for label, step in matrix._approach(sites['B'], into=-1.):
        steps.append(goal(**{'kind': step['kind'], **{k: v for k, v in step.items() if k != 'kind'}}))
    return steps + [('settle',), ('wait', 80)]


def _dormant(engine):
    from resectionlab.core import semantic_digest
    store = engine.state['tissueMechanicsV3'].get('persistence')
    return None if store is None else (sum(len(b) for b in store['buckets'].values()), semantic_digest(store['buckets']))


@needs_real_start
def test_real_reset_restores_the_start_and_its_dormant_store_and_the_same_script_gives_the_same_ids(tmp_path):
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                        practiceHistory='selected', retainBaseline=True)
        base_id = reply['view']['stateId']
        base_store = _dormant(engine_of(session, identity))
        script = _real_script()
        first, summary = run_script(session, identity, reply, script, episode='real-1')
        worked = engine_of(session, identity)
        store = _dormant(worked)
        if declared_tissue_mechanics(SANDBOX_START).get('persistenceRevision') == 1:
            assert store[0] > 0 and store != base_store         # A's elements went dormant when the box followed the tool
        after = reset(session, identity, reply['branchId'])
        restored = engine_of(session, identity)
        assert after['view']['stateId'] == base_id == restored.state_id and _dormant(restored) == base_store
        assert not any(slot['active'] for slot in restored.state['slots'].values())
        again, summary_again = run_script(session, identity, after, script, episode='real-2')
        assert again.commit_ids() == first.commit_ids() and summary_again['stateId'] == summary['stateId']
        assert _dormant(engine_of(session, identity)) == store
    finally:
        session.close()
