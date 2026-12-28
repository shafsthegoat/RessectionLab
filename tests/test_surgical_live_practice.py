"""Real-time practice from a saved state: stepping-revision declaration, deferred commits, action-scoped file checks.

Generated thermal control only; no acquired anatomy.
"""
import hashlib
import sys
from pathlib import Path

import pytest

from resectionlab import native_backend, surgical_bridge
from resectionlab.core import semantic_digest, thaw_json
from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_environment import SCHEMA
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_practice import THERMAL

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
Q = [0., 0., 0., 1.]


def request(session, operation, **args):
    return session.execute(operation, args, _Request('live-practice-test'), lambda *unused: None)


def surgical(session, command, **args):
    return request(session, 'surgicalRehearsal', caseHash=THERMAL, command=command, **args)


@pytest.fixture
def clocked_source(tmp_path, monkeypatch):
    """The thermal control at a saved boundary with the shared physical clock declared (revision 2 needs it)."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    case, scene = make_case()
    engine = SurgicalEngine(scene)
    for field in ({'mechanicsRevision': 2}, {'clockRevision': 1}):
        assert engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, **field})['status'] == 'accepted'
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions, 'branchId': 'configured-start', 'position': 2,
              'parents': {'configured-start': None}, 'branches': {'configured-start': engine.snapshot()}}
    from resectionlab.imaging import save_case
    parent = tmp_path / 'parent.ressectionlab'
    save_case(case, parent, artifacts={'surgical_toolbox': record})
    sessions = []

    def open_session(name='cache'):
        session = BridgeSession(tmp_path / name)
        request(session, 'loadCase', path=str(parent))
        sessions.append(session)
        return session
    try:
        yield open_session, engine
    finally:
        for session in sessions:
            session.close()


def step(session, result, operation, **extra):
    action = {'slot': 'right', 'operation': operation, 'duration': .1, **extra}
    return surgical(session, 'step', expectedStateId=result['view']['stateId'],
                    expectedEpisodeId=result['branchId'], action=action, practiceHistory='selected')


def operate(session, start):
    placed = step(session, start, 'place', pose={'position': [11., 10., -5.], 'quaternion': Q},
                  parameters={'radiusMm': 1.5, 'power': 1., 'duty': 1.})
    moved = step(session, placed, 'move', pose={'position': [11., 10., 2.], 'quaternion': Q}, duration=.5)
    held = step(session, moved, 'inspect', duration=.3)
    return [placed, moved, held]


def test_resumed_saved_state_declares_revision_2_as_its_first_action_and_says_it_is_unverified(clocked_source, tmp_path):
    open_session, parent_engine = clocked_source
    session = open_session()
    child = surgical(session, 'resumeSavedState', steppingRevision=2, worldClockHz=20, practiceHistory='selected')
    episode = child['practiceEpisode']
    assert child['branchId'] == episode['episodeId'] and episode['parent']['branchId'] == 'configured-start'
    assert episode['parent']['position'] == 2 and episode['parent']['stateId'] == parent_engine.state_id
    assert child['position'] == 3 and child['outcome']['status'] == 'accepted'
    assert child['timeline'][-1]['action'] == {'slot': 'left', 'operation': 'configure', 'steppingRevision': 2,
                                               'worldClockHz': 20}
    assert child['view']['steppingModelV1']['revision'] == 2 and child['view']['steppingModelV1']['worldClockHz'] == 20
    assert child['view']['steppingModelV1']['label'] == 'Stepping revision 2 · world clock 20 Hz'
    resumed = child['savedStateResume']
    assert resumed['replayVerified'] is False and resumed['position'] == 2 and resumed['episodeId'] == child['branchId']
    assert resumed['label'] == 'Resumed from a saved state, not replay-verified'
    rows = operate(session, child)
    assert all(row['outcome']['status'] != 'rejected' for row in rows)
    assert rows[-1]['view']['steppingModelV1']['worldTicks'] > 0 and rows[-1]['savedStateResume'] == resumed
    archive = tmp_path / 'resumed-child.ressectionlab'
    request(session, 'saveCase', caseHash=THERMAL, path=str(archive))
    # A fresh process verifies the saved child by full replay: the model it declared replays with it.
    fresh = BridgeSession(tmp_path / 'fresh')
    try:
        reopened_case = request(fresh, 'loadCase', path=str(archive))['caseHash']
        reopened = request(fresh, 'surgicalRehearsal', caseHash=reopened_case, command='inspect',
                           practiceHistory='selected')
        assert reopened['view']['stateId'] == rows[-1]['view']['stateId']
        assert reopened['view']['steppingModelV1'] == rows[-1]['view']['steppingModelV1']
        assert 'savedStateResume' not in reopened
    finally:
        fresh.close()


def test_obstructed_prepared_field_is_view_only_after_resume_and_reopen(clocked_source, tmp_path):
    from resectionlab.core import freeze_json
    open_session, parent_engine = clocked_source
    session = open_session()
    entry = session._get_case(THERMAL)
    reason = "The full CUSA profile intersects the reflected scalp."
    entry.artifacts = freeze_json({**thaw_json(entry.artifacts), 'preparedCusaAccess': {
        'cusaAccess': 'view-only', 'cusaAccessReason': reason}})
    child = surgical(session, 'resumeSavedState', practiceHistory='selected')
    assert child['view']['stateId'] == parent_engine.state_id
    assert child['readOnly'] and child['preparedViewOnlyReason'] == reason
    assert not child['practiceAdmission']['available']
    with pytest.raises(ValueError, match='PREPARED_FIELD_VIEW_ONLY'):
        step(session, child, 'apply')
    with pytest.raises(ValueError, match='PREPARED_FIELD_VIEW_ONLY'):
        surgical_bridge.episode_admit(session, THERMAL, child['branchId'], child['view']['stateId'])
    archive = tmp_path / 'view-only.ressectionlab'
    request(session, 'saveCase', caseHash=THERMAL, path=str(archive))
    fresh = BridgeSession(tmp_path / 'reopened')
    try:
        request(fresh, 'loadCase', path=str(archive))
        reopened = surgical(fresh, 'inspect', practiceHistory='selected')
        assert reopened['readOnly'] and reopened['preparedViewOnlyReason'] == reason
        with pytest.raises(ValueError, match='PREPARED_FIELD_VIEW_ONLY'):
            step(fresh, reopened, 'apply')
    finally:
        fresh.close()


def test_legacy_episode_never_switches_model(clocked_source):
    open_session, parent_engine = clocked_source
    session = open_session()
    child = surgical(session, 'resumeSavedState', practiceHistory='selected')
    assert child['position'] == 2 and child['view']['stateId'] == parent_engine.state_id
    assert 'steppingModelV1' not in child['view']  # absent: the legacy revision-1 reference law
    rows = operate(session, child)
    assert all('steppingModelV1' not in row['view'] for row in rows)
    for bad in ({'worldClockHz': 20}, {'steppingRevision': 4}, {'steppingRevision': 2, 'worldClockHz': 0},
                {'steppingRevision': True}):
        with pytest.raises(ValueError):
            surgical(open_session('other-' + str(len(bad))), 'resumeSavedState', **bad)


@pytest.mark.parametrize('inserted', [False, True])
def test_saved_revision_2_state_resumes_under_revision_3_when_withdrawn(tmp_path, monkeypatch, inserted):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    from resectionlab.imaging import save_case
    case, scene = make_case()
    engine = SurgicalEngine(scene)
    actions = [{'operation': 'configure', 'mechanicsRevision': 2}, {'operation': 'configure', 'clockRevision': 1},
               {'operation': 'position', 'position': {'preset': 'supine'}},
               {'operation': 'configure', 'steppingRevision': 2, 'worldClockHz': 40},
               {'operation': 'inspect', 'duration': .113}]
    for action in actions:
        assert engine.step({'slot': 'left', 'duration': .1, **action})['status'] == 'accepted'
    if inserted:
        engine.state['slots']['left']['inserted'] = True  # a saved state with an instrument still in the field
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions, 'branchId': 'declared', 'position': len(engine.actions),
              'parents': {'declared': None}, 'branches': {'declared': engine.snapshot()}}
    parent = tmp_path / 'parent.ressectionlab'
    save_case(case, parent, artifacts={'surgical_toolbox': record})
    session = BridgeSession(tmp_path / 'child')
    try:
        request(session, 'loadCase', path=str(parent))
        if inserted:
            with pytest.raises(ValueError, match='STEPPING_DECLARATION_REFUSED.*WITHDRAW'):
                surgical(session, 'resumeSavedState', steppingRevision=3, worldClockHz=40, practiceHistory='selected')
            return
        child = surgical(session, 'resumeSavedState', steppingRevision=3, worldClockHz=40, practiceHistory='selected')
        assert child['timeline'][-1]['action'] == {'slot': 'left', 'operation': 'configure', 'steppingRevision': 3}
        assert child['view']['steppingModelV1']['revision'] == 3 and child['view']['steppingModelV1']['worldClockHz'] == 40
        with pytest.raises(ValueError, match='SAVED_STATE_LAW_DIFFERS'):
            other = BridgeSession(tmp_path / 'other')
            try:
                request(other, 'loadCase', path=str(parent))
                surgical(other, 'resumeSavedState', steppingRevision=3, worldClockHz=20, practiceHistory='selected')
            finally:
                other.close()
    finally:
        session.close()


def test_verified_practice_start_can_declare_revision_2(clocked_source):
    open_session, _ = clocked_source
    session = open_session()
    source = surgical(session, 'inspect', practiceHistory='selected')
    seal = source['practiceAdmission']['checkpointSeal']
    child = surgical(session, 'practice', expectedStateId=source['view']['stateId'], branchId=source['branchId'],
                     position=source['position'], checkpointSeal=seal, steppingRevision=2, worldClockHz=40,
                     practiceHistory='selected')
    assert child['practiceEpisode']['parent']['checkpointSeal'] == seal and 'savedStateResume' not in child
    assert child['position'] == source['position'] + 1 and child['view']['steppingModelV1']['worldClockHz'] == 40


def test_resumed_saved_state_can_declare_fluid_law_2_after_the_stepping_law(tmp_path, monkeypatch):
    """The hydrostatic fluid law is declared last (after the stepping law) and labelled; legacy never declares it."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    from resectionlab.imaging import save_case
    case, scene = make_case()
    engine = SurgicalEngine(scene)
    for action in ({'operation': 'configure', 'mechanicsRevision': 2}, {'operation': 'configure', 'clockRevision': 1},
                   {'operation': 'position', 'position': {'preset': 'supine'}}):
        assert engine.step({'slot': 'left', 'duration': .1, **action})['status'] == 'accepted'
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions, 'branchId': 'positioned-start', 'position': 3,
              'parents': {'positioned-start': None}, 'branches': {'positioned-start': engine.snapshot()}}
    parent = tmp_path / 'parent.ressectionlab'
    save_case(case, parent, artifacts={'surgical_toolbox': record})
    sessions = []
    try:
        def open_session(name):
            session = BridgeSession(tmp_path / name)
            request(session, 'loadCase', path=str(parent))
            sessions.append(session)
            return session
        child = surgical(open_session('law'), 'resumeSavedState', steppingRevision=2, worldClockHz=40, fluidLawRevision=2,
                         practiceHistory='selected')
        assert child['position'] == 5 and child['outcome']['status'] == 'accepted'
        assert [row['action'] for row in child['timeline'][-2:]] == [
            {'slot': 'left', 'operation': 'configure', 'steppingRevision': 2, 'worldClockHz': 40},
            {'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 2}]
        assert child['view']['fluidLawModelV1'] == {'schema': 'resectionlab.fluid-law-model.v1', 'revision': 2,
                                                    'label': 'Fluid law 2 · hydrostatic bodies'}
        plain = surgical(open_session('plain'), 'resumeSavedState', steppingRevision=2, worldClockHz=40, practiceHistory='selected')
        assert 'fluidLawModelV1' not in plain['view'] and plain['position'] == 4
        for bad in ({'fluidLawRevision': 2}, {'steppingRevision': 2, 'worldClockHz': 40, 'fluidLawRevision': 1},
                    {'steppingRevision': 2, 'worldClockHz': 40, 'fluidLawRevision': True}):
            with pytest.raises(ValueError):
                surgical(open_session('bad-' + str(len(sessions))), 'resumeSavedState', **bad)
    finally:
        for session in sessions:
            session.close()


def test_resumed_state_that_already_declares_the_laws_is_not_declared_twice(tmp_path, monkeypatch):
    """A saved state recorded under stepping revision 2 and fluid law 2 resumes under them with no new declaration;
    a request for a different world-clock rate is refused rather than switching law."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    from resectionlab.imaging import save_case
    case, scene = make_case()
    engine = SurgicalEngine(scene)
    for action in ({'operation': 'configure', 'mechanicsRevision': 2}, {'operation': 'configure', 'clockRevision': 1},
                   {'operation': 'position', 'position': {'preset': 'supine'}},
                   {'operation': 'configure', 'steppingRevision': 2, 'worldClockHz': 40},
                   {'operation': 'configure', 'fluidLawRevision': 2}):
        assert engine.step({'slot': 'left', 'duration': .1, **action})['status'] == 'accepted'
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions, 'branchId': 'declared', 'position': 5,
              'parents': {'declared': None}, 'branches': {'declared': engine.snapshot()}}
    parent = tmp_path / 'parent.ressectionlab'
    save_case(case, parent, artifacts={'surgical_toolbox': record})
    sessions = []
    try:
        def open_session(name):
            session = BridgeSession(tmp_path / name)
            request(session, 'loadCase', path=str(parent))
            sessions.append(session)
            return session
        for name, laws in (('same', {'steppingRevision': 2, 'worldClockHz': 40, 'fluidLawRevision': 2}), ('none', {})):
            child = surgical(open_session(name), 'resumeSavedState', practiceHistory='selected', **laws)
            assert child['position'] == 5 and child['savedStateResume']['position'] == 5
            assert child['view']['steppingModelV1']['worldClockHz'] == 40 and child['view']['fluidLawModelV1']['revision'] == 2
        with pytest.raises(ValueError, match='SAVED_STATE_LAW_DIFFERS'):
            surgical(open_session('other-rate'), 'resumeSavedState', steppingRevision=2, worldClockHz=20, practiceHistory='selected')
    finally:
        for session in sessions:
            session.close()


def _archive_branch(session):
    toolbox = thaw_json(session._get_case(THERMAL).artifacts['surgical_toolbox'])
    return toolbox, toolbox['branches'][toolbox['branchId']]


def test_deferred_practice_commit_writes_the_same_archive_before_any_reader(clocked_source, tmp_path):
    open_session, _ = clocked_source
    results = {}
    for defer in (False, True):
        session = open_session('defer-' + str(defer))
        session.surgical_defer_practice_commit = defer
        child = surgical(session, 'resumeSavedState', steppingRevision=2, worldClockHz=20, practiceHistory='selected')
        rows = operate(session, child)
        if defer:
            # The archive still holds the last full commit; the reply already shows the new state.
            toolbox, branch = _archive_branch(session)
            assert toolbox['position'] == child['position'] and session.surgical_pending_commit == THERMAL
            assert rows[-1]['branches'] == [{'id': child['branchId'], 'steps': child['position'] + 3, 'parent': {
                'branchId': 'configured-start', 'position': 2}}]
            # A preview of the same episode does not flush; any other request (which may read the archive) does.
            surgical(session, 'preview', expectedStateId=rows[-1]['view']['stateId'],
                     expectedEpisodeId=child['branchId'], action={'slot': 'right', 'operation': 'inspect', 'duration': .1})
            assert session.surgical_pending_commit == THERMAL
            # The resumed episode has no verified prefix history to seek through.
            with pytest.raises(ValueError, match='SAVED_STATE_RESUME_NO_REPLAY'):
                surgical(session, 'seek', expectedStateId=rows[-1]['view']['stateId'], position=1)
            assert 'surgical_pending_commit' not in session.__dict__
        toolbox, branch = _archive_branch(session)
        assert toolbox['position'] == rows[-1]['position'] and branch['stateId'] == rows[-1]['view']['stateId']
        assert branch['checkpoint']['stateId'] == branch['stateId'] and 'pendingCommit' not in branch
        results[defer] = (branch['actions'], branch['stateId'], semantic_digest(branch['checkpoint']['state']),
                          [row['view']['stateId'] for row in rows], [row['outcome'] for row in rows])
    assert results[True] == results[False]


def test_save_flushes_a_pending_practice_step(clocked_source, tmp_path):
    open_session, _ = clocked_source
    session = open_session()
    child = surgical(session, 'resumeSavedState', practiceHistory='selected')
    rows = operate(session, child)
    assert session.surgical_pending_commit == THERMAL
    archive = tmp_path / 'saved.ressectionlab'
    request(session, 'saveCase', caseHash=THERMAL, path=str(archive))
    from resectionlab.imaging import read_case_artifacts
    saved = read_case_artifacts(archive)['surgical_toolbox']
    branch = saved['branches'][saved['branchId']]
    assert saved['position'] == rows[-1]['position'] == len(branch['actions'])
    assert branch['stateId'] == rows[-1]['view']['stateId'] and branch['checkpoint']['stateId'] == branch['stateId']


def test_a_step_reuses_the_previous_steps_own_state_identity(clocked_source, monkeypatch):
    open_session, _ = clocked_source
    session = open_session()
    child = surgical(session, 'resumeSavedState', practiceHistory='selected')
    placed = operate(session, child)[-1]
    calls = []
    original = SurgicalEngine.state_id.fget
    monkeypatch.setattr(SurgicalEngine, 'state_id', property(lambda self: calls.append(1) or original(self)))
    moved = step(session, placed, 'inspect', duration=.1)
    assert moved['outcome']['status'] == 'accepted'
    # Only the engine's own before/after identities of the step: no bridge re-hash of the same state.
    assert len(calls) <= 2
    with pytest.raises(Exception, match='scene changed'):
        step(session, placed, 'inspect', duration=.1)


needs_native = pytest.mark.skipif(native_backend._module is None, reason='compiled backend not built')


@needs_native
def test_action_scope_checks_backend_files_at_entry_and_exit_only(tmp_path, monkeypatch):
    watched = tmp_path / 'simulation_watched.cpp'
    watched.write_text('original')
    digest = hashlib.sha256(watched.read_bytes()).hexdigest()
    monkeypatch.setitem(native_backend._files, watched, (native_backend._stat(watched), digest))
    monkeypatch.setattr(native_backend, '_file_cache', None)
    native_backend._check_live()
    with pytest.raises(native_backend.NativeIntegrityError, match='simulation_watched.cpp'):
        with native_backend.action_scope():
            watched.write_text('replaced during the action')
            native_backend._check_live()  # inner calls skip the disk; the exit check catches the change
    assert getattr(native_backend._execution, 'depth', 0) == 0
    watched.write_text('original')


@needs_native
def test_action_scope_keeps_in_memory_binding_checks_and_the_reference_switch(tmp_path, monkeypatch):
    with native_backend.action_scope():
        monkeypatch.setitem(sys.modules, native_backend._MODULE_NAME, object())
        with pytest.raises(native_backend.NativeIntegrityError, match='implementation changed'):
            native_backend._check_live()
        monkeypatch.undo()
    watched = tmp_path / 'simulation_reference.cpp'
    watched.write_text('original')
    monkeypatch.setitem(native_backend._files, watched,
                        (native_backend._stat(watched), hashlib.sha256(b'original').hexdigest()))
    monkeypatch.setattr(native_backend, '_file_cache', None)
    from resectionlab import reference_paths
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == 'native-file-check')
    with native_backend.action_scope():
        watched.write_text('changed')
        with pytest.raises(native_backend.NativeIntegrityError, match='simulation_reference.cpp'):
            native_backend._check_live()
        watched.write_text('original')


def test_stepping_display_reads_only_the_declared_state():
    class Engine:
        state = {}
    assert surgical_bridge.stepping_display(Engine) is None
    Engine.state = {'worldClockV2': {'revision': 2, 'rateHz': 40, 'ticks': 7, 'originSeconds': 0.}}
    assert surgical_bridge.stepping_display(Engine) == {'schema': 'resectionlab.stepping-model.v1', 'revision': 2,
        'worldClockHz': 40, 'worldTicks': 7, 'label': 'Stepping revision 2 · world clock 40 Hz'}


def test_hidden_timing_counts_engine_substeps_and_world_ticks(clocked_source):
    from resectionlab.desktop_bridge import _count_physical_updates
    from resectionlab.rehearsal_timing import RehearsalTimingMonitor, RequestTiming
    open_session, _ = clocked_source
    session = open_session()
    child = surgical(session, 'resumeSavedState', steppingRevision=2, worldClockHz=20, practiceHistory='selected')
    monitor = RehearsalTimingMonitor()
    try:
        _count_physical_updates(monitor)
        timing = RequestTiming('timing-test', 'step', {})
        with monitor.sample(timing):
            held = step(session, child, 'inspect', duration=.5)
    finally:
        monitor.close()
    assert held['outcome']['status'] == 'accepted'
    assert timing.calls['worldTick'] == held['view']['steppingModelV1']['worldTicks'] == 10
    assert timing.calls['engineSubstep'] >= 1


def test_source_surface_folders_are_absolute_existing_directories(tmp_path, monkeypatch):
    import os
    from resectionlab.desktop_bridge import _source_surface_dirs
    monkeypatch.setenv('RESSECTIONLAB_SOURCE_SURFACE_DIRS', os.pathsep.join(
        [str(tmp_path), 'relative/folder', str(tmp_path / 'missing'), '']))
    assert _source_surface_dirs() == [tmp_path]
    monkeypatch.delenv('RESSECTIONLAB_SOURCE_SURFACE_DIRS')
    assert _source_surface_dirs() == []
