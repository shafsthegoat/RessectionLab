"""Manual child identity, checkpoint admission, partial contact and durable replay."""
import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from resectionlab import json_budget, surgical_bridge
from resectionlab.core import semantic_digest, thaw_json
from resectionlab.desktop_bridge import BridgeError, BridgeSession, _Request
from resectionlab.surgical_environment import SCHEMA
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_practice import THERMAL, verify_episode

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


def request(session, operation, **args):
    return session.execute(operation, args, _Request('practice-test'), lambda *unused: None)


@pytest.fixture
def practice_source(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    case, scene = make_case()
    assert case.semantic_hash == THERMAL
    engine = SurgicalEngine(scene)
    act = {'slot': 'left', 'operation': 'configure', 'duration': .1, 'mechanicsRevision': 2}
    assert engine.step(act)['status'] == 'accepted'
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions,
              'branchId': 'configured-start', 'position': 1, 'parents': {'configured-start': None},
              'branches': {'configured-start': engine.snapshot()}}
    session = BridgeSession(tmp_path / 'cache')
    try:
        from resectionlab.imaging import save_case
        parent = tmp_path / 'parent.ressectionlab'
        save_case(case, parent, artifacts={'surgical_toolbox': record})
        request(session, 'loadCase', path=str(parent))
        yield session, scene, record
    finally:
        session.close()


def surgical(session, command, **args):
    return request(session, 'surgicalRehearsal', caseHash=THERMAL, command=command, **args)


def selection(view):
    return {'expectedStateId': view['view']['stateId'], 'position': view['position'], 'branchId': view['branchId'],
            'checkpointSeal': view['practiceAdmission']['checkpointSeal']}


def test_practice_response_budget_keeps_exact_streaming_boundary(practice_source, monkeypatch):
    session, _, _ = practice_source
    surgical(session, 'practice', **selection(surgical(session, 'inspect')))
    prove = json_budget.builtin_json_fits
    proofs = []

    def observe_proof(value, limit):
        fits = prove(value, limit)
        proofs.append((value, fits))
        return fits

    monkeypatch.setattr(json_budget, 'builtin_json_fits', observe_proof)
    response = surgical(session, 'inspect')
    assert len(proofs) == 1 and proofs[-1][0] is response and proofs[-1][1]

    encoded = json.dumps(response, separators=(',', ':'), allow_nan=False).encode()
    monkeypatch.setattr(surgical_bridge, 'RESULT_BYTES', len(encoded))
    bounded = surgical(session, 'inspect')
    assert len(proofs) == 2 and proofs[-1][0] is bounded and not proofs[-1][1]
    assert bounded == response

    monkeypatch.setattr(surgical_bridge, 'RESULT_BYTES', len(encoded) - 1)
    with pytest.raises(BridgeError, match='Practice response exceeds the display budget') as error:
        surgical(session, 'inspect')
    assert error.value.code == 'SURGICAL_RESULT_LIMIT'


def test_selected_practice_history_keeps_cursor_receipts_and_exact_replay(practice_source, monkeypatch):
    session, scene, _ = practice_source
    selected = {'practiceHistory': 'selected'}
    child = surgical(session, 'practice', **selection(surgical(session, 'inspect')), **selected)
    branch = child['branchId']
    pose = {'position': [11., 10., -5.], 'quaternion': [0., 0., 0., 1.]}

    def step(previous, operation, **extra):
        return surgical(session, 'step', expectedStateId=previous['view']['stateId'], expectedEpisodeId=branch,
                        action={'slot': 'right', 'operation': operation, 'duration': .1, **extra}, **selected)

    placed = step(child, 'place', path=[pose])
    moved = step(placed, 'move', path=[pose] * 80)
    last = step(moved, 'inspect')
    full = surgical(session, 'inspect')
    position = last['position']
    assert position == 4 and last['timeline'][1]['action']['path'] == [pose]
    assert 'path' not in last['timeline'][2]['action'] and last['timeline'][2]['recordedPathPoseCount'] == 80
    assert last['timeline'][2]['recordedEventCount'] == len(full['timeline'][2]['events'])
    assert [row['stateAfter'] for row in last['timeline']] == [row['stateAfter'] for row in full['timeline']]
    assert last['timeline'][-1] == full['timeline'][-1] and last['outcome']['events'] == full['timeline'][-1]['events']
    assert last['view']['history'] == last['timeline']

    # A dropped edit reply requires no prior token. A fresh inspect can discover the committed cursor.
    compact = surgical(session, 'inspect', **selected)
    with monkeypatch.context() as patch:
        patch.setattr(surgical_bridge, 'RESULT_BYTES', len(json.dumps(compact, separators=(',', ':')).encode()))
        with pytest.raises(BridgeError, match='display budget'):
            surgical(session, 'inspect')
        assert surgical(session, 'inspect', **selected) == compact
    state = full['view']['stateId']
    for operation, expected in [('inspect', 'accepted'), ('not-an-operation', 'rejected')]:
        args = {'expectedStateId': state, 'expectedEpisodeId': branch,
                'action': {'slot': 'right', 'operation': operation, 'duration': .1}}
        original = surgical(session, 'preview', **args)
        history = original['view']['history']
        original_view = SurgicalEngine.view
        with monkeypatch.context() as patch:
            def checked_view(engine, **kwargs):
                assert kwargs.get('include_history') is False
                return original_view(engine, **kwargs)
            patch.setattr(SurgicalEngine, 'view', checked_view)
            preview = surgical(session, 'preview', **args, **selected)
        assert preview['status'] == expected
        assert preview['view']['history'] == surgical_bridge._practice_timeline(history, len(history))
        assert preview['view']['stateId'] == original['view']['stateId']
    assert surgical(session, 'inspect')['view']['stateId'] == state
    with pytest.raises(BridgeError, match='scene changed'):
        step(moved, 'inspect')
    with pytest.raises(ValueError, match='own episode'):
        surgical(session, 'seek', expectedStateId=state, position=1, branchId='other', **selected)
    earlier = surgical(session, 'seek', expectedStateId=state, position=3, **selected)
    assert earlier['view']['history'] == earlier['timeline'][:3]
    assert earlier['timeline'][2] == full['timeline'][2] and earlier['timeline'][3]['receiptDetail'] == 'index'
    frame_args = {'position': 2, 'expectedStateId': earlier['view']['stateId']}
    start = surgical(session, 'seekFrame', frameIndex=0, **frame_args, **selected)
    finish = surgical(session, 'seekFrame', frameIndex=start['playback']['frameCount']-1,
                      timelineToken=start['timelineToken'], **frame_args, **selected)
    assert start['outcome'] is None and finish['timelineOmitted'] and finish['outcome'] == full['timeline'][2]
    old_contract = surgical(session, 'seekFrame', frameIndex=0, timelineToken=start['timelineToken'], **frame_args)
    assert not old_contract['timelineOmitted'] and old_contract['timelineToken'] != start['timelineToken']
    snapshot = thaw_json(session._get_case(THERMAL).artifacts)['surgical_toolbox']['branches'][branch]
    restored = SurgicalEngine.restore(scene, snapshot, use_cache=False, force_verify=True)
    assert restored.history == full['timeline'] and restored.state_id == state


def test_cancellation_after_practice_response_proof_does_not_publish(practice_source, monkeypatch):
    session, _, _ = practice_source
    child = surgical(session, 'practice', **selection(surgical(session, 'inspect')))
    entry = session._get_case(THERMAL)
    artifacts = entry.artifacts
    committed = session.surgical_sessions[THERMAL]
    args = {'expectedStateId': child['view']['stateId'], 'expectedEpisodeId': child['branchId'],
            'action': {'slot': 'left', 'operation': 'exchange', 'instrument': 'brain_retractor', 'duration': .1}}
    cancelled = _Request('cancelled-practice')
    prove = json_budget.builtin_json_fits
    proposals = []

    def cancel_at_proof(value, limit):
        assert prove(value, limit)
        assert value['outcome']['status'] == 'accepted'
        proposals.append(value)
        assert cancelled.cancel()
        return True

    with monkeypatch.context() as patch:
        patch.setattr(json_budget, 'builtin_json_fits', cancel_at_proof)
        with pytest.raises(BridgeError) as error:
            session.execute('surgicalRehearsal', {'caseHash': THERMAL, 'command': 'step', **args},
                            cancelled, lambda *_: None)
    assert error.value.code == 'CANCELLED' and not cancelled.committing
    assert entry.artifacts is artifacts and session.surgical_sessions[THERMAL] is committed
    assert len(proposals) == 1
    assert surgical(session, 'step', **args) == proposals[0]


def test_fork_partial_rejection_save_and_fresh_process_reopen(practice_source, tmp_path):
    session, scene, record = practice_source
    source = surgical(session, 'inspect')
    args = selection(source)
    before = semantic_digest(thaw_json(session._get_case(THERMAL).artifacts))
    for changed in ({'branchId': 'wrong'}, {'position': True}, {'position': 0}, {'checkpointSeal': 'other'},
                    {'expectedStateId': 'stale'}, {'frameIndex': 1}):
        with pytest.raises((ValueError, RuntimeError)):
            surgical(session, 'practice', **{**args, **changed})
        assert semantic_digest(thaw_json(session._get_case(THERMAL).artifacts)) == before
    child = surgical(session, 'practice', **args)
    episode = child['practiceEpisode']
    assert episode['parent']['stateId'] == source['view']['stateId'] == child['view']['stateId']
    assert episode['parent']['position'] == 1 and episode['parent']['branchId'] == source['branchId']
    assert child['branchId'] == episode['episodeId'] != source['branchId']
    assert child['practiceMetrics']['originalTargetVolumeMm3'] > 0
    assert child['practiceMetrics']['nonTargetBrainRemovedMm3'] == 0
    assert child['view']['metrics'] == source['view']['metrics']
    assert len(child['branches']) == 1
    state = child['view']['stateId']
    def step(state_id, operation, **extra):
        action = {'slot': 'right', 'operation': operation, 'duration': .1, **extra}
        return surgical(session, 'step', expectedStateId=state_id, expectedEpisodeId=episode['episodeId'], action=action)
    with pytest.raises(ValueError, match='displayed practice episode'):
        surgical(session, 'step', expectedStateId=state, expectedEpisodeId='other', action={})
    placed = step(state, 'place', pose={'position': [11., 10., -5.], 'quaternion': [0., 0., 0., 1.]},
                  parameters={'radiusMm': 1.5, 'power': 1., 'duty': 1.})
    requested = [11., 10., 21.2]
    partial = step(placed['view']['stateId'], 'apply', pose={'position': requested, 'quaternion': [0., 0., 0., 1.]},
                   duration=3.)
    assert partial['outcome']['status'] == 'partial' and 0 < partial['outcome']['completedFraction'] < 1
    assert partial['position'] == placed['position'] + 1 and partial['view']['slots']['right']['position'] != requested
    before = semantic_digest(thaw_json(session._get_case(THERMAL).artifacts))
    rejected = step(partial['view']['stateId'], 'exchange', instrument='bipolar_forceps')
    assert rejected['outcome']['status'] == 'rejected' and rejected['position'] == partial['position']
    assert rejected['view'] == partial['view'] and rejected['practiceEpisode'] == episode
    assert semantic_digest(thaw_json(session._get_case(THERMAL).artifacts)) == before
    frame = surgical(session, 'seekFrame', expectedStateId=partial['view']['stateId'], position=2, frameIndex=0)
    assert frame['readOnly'] and frame['practiceEpisode'] == episode
    assert frame['practiceMetrics'] == placed['practiceMetrics'] and frame['view']['stateId'] == placed['view']['stateId']
    earlier = surgical(session, 'seek', expectedStateId=partial['view']['stateId'], position=1)
    assert earlier['readOnly'] and earlier['view']['stateId'] == source['view']['stateId']
    with pytest.raises(ValueError, match='endpoint'):
        step(earlier['view']['stateId'], 'withdraw')
    tip = surgical(session, 'seek', expectedStateId=earlier['view']['stateId'], position=partial['position'])
    released = step(tip['view']['stateId'], 'deactivate')
    final = step(released['view']['stateId'], 'withdraw',
                 pose={'position': [11., 10., -5.], 'quaternion': [0., 0., 0., 1.]}, duration=1.)
    assert final['outcome']['status'] == 'accepted' and not final['view']['slots']['right']['inserted']
    parent_file = tmp_path / 'parent.ressectionlab'
    original_sha = hashlib.sha256(parent_file.read_bytes()).hexdigest()
    with pytest.raises(BridgeError) as blocked:
        request(session, 'saveCase', caseHash=THERMAL, path=str(parent_file), overwrite=True)
    assert blocked.value.code == 'PRACTICE_SAVE_AS' and hashlib.sha256(parent_file.read_bytes()).hexdigest() == original_sha
    archive = tmp_path / 'child.ressectionlab'
    request(session, 'saveCase', caseHash=THERMAL, path=str(archive))
    request(session, 'saveCase', caseHash=THERMAL, path=str(archive), overwrite=True)
    from resectionlab.surgical_rl_env import SurgicalRLEnv
    with pytest.raises(ValueError, match='STUDY_REPLAY_ONLY'):
        SurgicalRLEnv.from_patient(archive)
    for op in ('generateRoutes', 'trainPatient', 'createRehearsal'):
        with pytest.raises(BridgeError) as restricted:
            request(session, op, caseHash=THERMAL)
        assert restricted.value.code == 'STUDY_REPLAY_ONLY'
    cold = subprocess.check_output([sys.executable, '-c', """
import json,sys
from pathlib import Path
from resectionlab.desktop_bridge import BridgeSession,_Request
s=BridgeSession(Path(sys.argv[1]))
try:
    def call(op,**args):return s.execute(op,args,_Request('cold'),lambda *unused:None)
    c=call('loadCase',path=sys.argv[2])
    nav=c['artifacts']['surgical_toolbox']
    assert nav['requiresReplayVerification'] and 'archivePreviewAvailable' not in nav and 'branches' not in nav
    result=call('surgicalRehearsal',caseHash=c['caseHash'],command='inspect')
    assert nav['practiceEpisodeId']==result['branchId']
    print(json.dumps({k:result[k] for k in ('practiceEpisode','practiceMetrics','view','position','branchId','timeline')}))
finally:s.close()
""", str(tmp_path / 'cold'), str(archive)])
    assert json.loads(cold) == {k: final[k] for k in json.loads(cold)}
    saved = thaw_json(session._get_case(THERMAL).artifacts)['surgical_toolbox']
    engine = SurgicalEngine.restore(scene, saved['branches'][episode['episodeId']])
    for field in ('stateId', 'targetBinding', 'actionsHash', 'modelHash', 'checkpointSeal'):
        bad = copy.deepcopy(saved)
        bad['practiceEpisodes'][episode['episodeId']]['parent'][field] = 'wrong'
        with pytest.raises(ValueError, match='parent checkpoint'):
            verify_episode(engine, bad, THERMAL)


def test_read_only_recording_and_unqualified_case_stay_closed(practice_source):
    session, _, record = practice_source
    entry = session._get_case(THERMAL)
    from resectionlab.core import freeze_json
    receipt = {'branchId': record['branchId']}
    entry.artifacts = freeze_json({'surgical_toolbox': record, 'nativeStudyReplay': receipt})
    observed = surgical(session, 'inspect')
    assert observed['readOnly'] and not observed['practiceAdmission']['available']
    with pytest.raises(ValueError, match='STUDY_REPLAY_ONLY'):
        surgical(session, 'practice', **selection(observed))
    generated = request(session, 'createSurgicalFixture')['caseHash']
    other = request(session, 'surgicalRehearsal', command='create', caseHash=generated)
    assert not other['practiceAdmission']['available']
    with pytest.raises(ValueError, match='qualified manual practice domain'):
        request(session, 'surgicalRehearsal', caseHash=generated, command='practice', **selection(other))


def test_explicit_generated_procedure_policy_admits_existing_guarded_case(tmp_path):
    from test_structure_aware_cranial_planning import procedure_case
    case, base, record = procedure_case(cleanup=False)
    session = BridgeSession(tmp_path / 'procedure')
    try:
        session._install_case(case, {'surgical_toolbox': record}, _Request('install'))
        def run(command, **kwargs):
            return request(session, 'surgicalRehearsal', caseHash=case.semantic_hash, command=command, **kwargs)
        shown = run('inspect')
        assert shown['practiceAdmission']['available']
        child = run('practice', **selection(shown))
        assert child['view']['stateId'] == shown['view']['stateId'] and child['practiceMetrics']['nonTargetBrainRemovedMm3'] is None
        saved = thaw_json(session._get_case(case.semantic_hash).artifacts)['surgical_toolbox']
        restored = SurgicalEngine.restore(base, saved['branches'][child['branchId']])
        verify_episode(restored, saved, case.semantic_hash)
        assert restored.protection is not None and restored._procedure_policy['policyHash'] == shown['planningAdmission']['policyHash']
    finally:
        session.close()


def test_frozen_cranial_opening_keeps_stage_and_child_identity_at_boundary_zero(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from demonstrate_generated_kerf_cleanup import square_source
    from resectionlab.surgical_cranial_planning_roots import bind_branch_root
    from resectionlab.surgical_environment import resolve_branch_scene
    from resectionlab.surgical_scene import from_case

    case, record = square_source()
    base = from_case(case, record['mapping'])
    root = record['cranialPlanningRoots']['roots'][0]
    parent_id = 'declared-opening'
    record['branches'][parent_id] = root['sourceSnapshot']
    record['parents'][parent_id] = {'branchId': 'main', 'position': 0}
    record['timeline'][parent_id] = []
    bind_branch_root(base, record, parent_id, root['id'])
    record['branchId'] = parent_id
    session = BridgeSession(tmp_path / 'cranial')
    try:
        session._install_case(case, {'surgical_toolbox': record}, _Request('shell'))
        def run(command, **kwargs):
            return request(session, 'surgicalRehearsal', caseHash=case.semantic_hash, command=command, **kwargs)
        shown = run('inspect')
        child = run('practice', **selection(shown))
        assert child['practiceMetrics'] == {'originalTargetVolumeMm3': 27., 'nonTargetBrainRemovedMm3': None}
        response = run('step', expectedEpisodeId=child['branchId'], expectedStateId=child['view']['stateId'],
                       action=root['planning']['openingSkill']['actions'][0])
        assert response['outcome']['status'] == 'accepted' and response['branchId'] == child['branchId']
        saved = thaw_json(session._get_case(case.semantic_hash).artifacts)['surgical_toolbox']
        snapshot = saved['branches'][response['branchId']]
        native = SurgicalEngine.restore(resolve_branch_scene(base, saved), snapshot)
        verify_episode(native, saved, case.semantic_hash)
        assert snapshot['cranialStagesContract'] == root['sourceSnapshot']['cranialStagesContract']
    finally:
        session.close()


def test_unsaved_parent_siblings_survive_starting_practice(practice_source):
    session, _, _ = practice_source
    source = surgical(session, 'inspect')
    sibling = surgical(session, 'branch', expectedStateId=source['view']['stateId'])
    entry = session._get_case(THERMAL)
    original = thaw_json(entry.artifacts)['surgical_toolbox']
    assert len(original['branches']) == 2
    child = surgical(session, 'practice', **selection(sibling))
    assert len(child['branches']) == 1 and thaw_json(entry.artifacts['surgical_prior_scenes'])[-1] == original


def test_exact_enclosed_outlet_control_preserves_native_blockage(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from prepare_blocked_outlet_practice import control
    from resectionlab.imaging import save_case
    from resectionlab.surgical_practice import BLOCKED_OUTLET, CONTROLS, model_hash
    case, record = control()
    assert case.semantic_hash == BLOCKED_OUTLET
    native = record['branches']['main']
    assert (native['sceneId'], model_hash(native)) == CONTROLS[BLOCKED_OUTLET]
    session = BridgeSession(tmp_path / 'cache')
    parent = tmp_path / 'enclosed.ressectionlab'
    save_case(case, parent, artifacts={'surgical_toolbox': record})
    try:
        request(session, 'loadCase', path=str(parent))
        def run(command, **args):
            return request(session, 'surgicalRehearsal', caseHash=BLOCKED_OUTLET, command=command, **args)
        source = run('inspect')
        assert source['practiceAdmission']['available']
        child = run('practice', **selection(source))
        episode = child['practiceEpisode']['episodeId']
        def step(result, operation, duration=.1, **args):
            return run('step', expectedStateId=result['view']['stateId'], expectedEpisodeId=episode,
                       action={'slot': 'left', 'operation': operation, 'duration': duration, **args})
        waiting = step(child, 'inspect', 15.)
        assert waiting['view']['fluid'] == {}
        assert waiting['view']['sources'][0]['reservoirMm3'] == pytest.approx(1.5)
        assert waiting['view']['metrics']['fluidPresentMm3'] == pytest.approx(1.5)
        exchanged = step(waiting, 'exchange', instrument='cusa')
        def pose(z):
            return {'position': [9., 9., z], 'quaternion': [0., 0., 0., 1.]}
        placed = step(exchanged, 'place', pose=pose(-5.), parameters={'radiusMm': 1.5, 'power': 1., 'duty': 1.})
        opened = step(placed, 'apply', 3., pose=pose(8.8))
        assert opened['outcome']['status'] == 'partial'
        view = opened['view']
        assert view['sources'][0]['reservoirMm3'] == 0
        assert sum(view['fluid'].values()) == pytest.approx(view['metrics']['fluidPresentMm3'])
        assert view['metrics']['fluidPresentMm3'] > 1.5
    finally:
        session.close()


def test_workspace_save_keeps_only_the_admitted_live_surgery_owner(practice_source, tmp_path, monkeypatch):
    from resectionlab.core import freeze_json

    session, _, _ = practice_source
    source = surgical(session, 'inspect')
    child = surgical(session, 'practice', **selection(source))
    key = child['caseHash']
    entry = session._get_case(key)
    toolbox = entry.artifacts['surgical_toolbox']
    owner = session.surgical_sessions[key]
    assert owner[3] is entry.artifacts

    calls = []
    original_restore = SurgicalEngine.restore.__func__

    def restore(cls, *args, **kwargs):
        calls.append(args[0].identity)
        return original_restore(cls, *args, **kwargs)

    monkeypatch.setattr(SurgicalEngine, 'restore', classmethod(restore))
    archive = tmp_path/'layout.ressectionlab'
    request(session, 'saveCase', caseHash=key, path=str(archive), workspace={'cursor': [1, 2, 3]})
    assert session.surgical_sessions[key][1] is owner[1]
    assert session.surgical_sessions[key][3] is entry.artifacts
    assert entry.artifacts['surgical_toolbox'] is toolbox
    assert surgical(session, 'inspect')['view']['stateId'] == child['view']['stateId']
    assert not calls

    # A failed save cannot publish its layout or rebind an admission.
    owner = session.surgical_sessions[key]
    prior = entry.artifacts
    canceled = _Request('cancel-save')
    other = tmp_path/'canceled.ressectionlab'
    with pytest.raises(ValueError, match='cancel'):
        session.execute('saveCase', {'caseHash':key, 'path':str(other), 'workspace':{'cursor':[4, 5, 6]}},
                        canceled, lambda *_: canceled.cancel())
    assert entry.artifacts is prior and session.surgical_sessions[key] is owner
    assert not other.exists()

    # Even byte-equal externally replaced input cannot inherit hot admission via Save.
    entry.artifacts = freeze_json(thaw_json(entry.artifacts))
    request(session, 'saveCase', caseHash=key, path=str(tmp_path/'changed.ressectionlab'),
            workspace={'cursor':[7, 8, 9]})
    assert session.surgical_sessions[key][3] is not entry.artifacts
    assert surgical(session, 'inspect')['view']['stateId'] == child['view']['stateId']
    assert calls

    # A newly evaluated route inventory still invalidates that hot owner.
    owner = session.surgical_sessions[key]
    entry.routes = freeze_json({'candidates': []})
    request(session, 'saveCase', caseHash=key, path=str(tmp_path/'routes.ressectionlab'), workspace={})
    assert session.surgical_sessions[key] is owner
    assert owner[3] is not entry.artifacts and entry.artifacts['route_search'] is entry.routes


def test_practice_reopen_replays_once_then_admits_the_signed_entry_until_code_or_file_changes(
        practice_source, tmp_path, monkeypatch):
    from resectionlab import surgical_verified_cache
    session, _, _ = practice_source
    child = surgical(session, 'practice', **selection(surgical(session, 'inspect')))
    episode = child['practiceEpisode']['episodeId']
    def step(view, operation, **extra):
        action = {'slot': 'right', 'operation': operation, 'duration': .1, **extra}
        return surgical(session, 'step', expectedStateId=view['view']['stateId'], expectedEpisodeId=episode, action=action)
    placed = step(child, 'place', pose={'position': [11., 10., -5.], 'quaternion': [0., 0., 0., 1.]},
                  parameters={'radiusMm': 1.5, 'power': 1., 'duty': 1.})
    archive = tmp_path / 'child.ressectionlab'
    request(session, 'saveCase', caseHash=THERMAL, path=str(archive))
    cache_root = tmp_path / 'signed-cache'

    def reopen(path, name):
        fresh = BridgeSession(tmp_path / name)
        fresh.surgical_cache_root = cache_root
        progress = []
        try:
            loaded = fresh.execute('loadCase', {'path': str(path)}, _Request(name), lambda *unused: None)
            shown = fresh.execute('surgicalRehearsal', {'caseHash': loaded['caseHash'], 'command': 'inspect'},
                                  _Request(name), lambda *event: progress.append(event))
            verified = fresh.surgical_replay_cache.verified_cache
            return shown, verified.hits, verified.publications, progress
        finally:
            fresh.close()

    shown, hits, publications, progress = reopen(archive, 'first')
    assert shown['view']['stateId'] == placed['view']['stateId'] and shown['position'] == placed['position']
    assert (hits, publications) == (1, 1), 'canonical replay sealed the entry the endpoint seek then read'
    replayed = [event[2] for event in progress if len(event) > 2 and 'replayTotal' in (event[2] or {})]
    assert replayed[0] == {'replayVerified': 0, 'replayTotal': placed['position']}
    assert replayed[-1] == {'replayVerified': placed['position'], 'replayTotal': placed['position']}
    shown, hits, publications, progress = reopen(archive, 'second')
    # One read, not two: the endpoint seek reuses the engine the signed open just admitted (8f3206d0; the second
    # read is selectable as RESECTIONLAB_REFERENCE_PATHS=warm-verified-endpoint).
    assert shown['view']['stateId'] == placed['view']['stateId'] and (hits, publications) == (1, 0)
    assert not [event for event in progress if len(event) > 2 and 'replayTotal' in (event[2] or {})]
    # Different loaded code: the entry is not admitted and the history replays again.
    monkeypatch.setattr(surgical_verified_cache, 'implementation_fingerprint', lambda: 'f' * 64)
    shown, hits, publications, _ = reopen(archive, 'changed-code')
    assert shown['view']['stateId'] == placed['view']['stateId'] and (hits, publications) == (1, 1)
    monkeypatch.undo()
    # A changed file (one more accepted action) is a different snapshot: full replay.
    final = step(placed, 'withdraw', pose={'position': [11., 10., -6.], 'quaternion': [0., 0., 0., 1.]})
    changed = tmp_path / 'child-changed.ressectionlab'
    request(session, 'saveCase', caseHash=THERMAL, path=str(changed))
    shown, hits, publications, _ = reopen(changed, 'changed-file')
    assert shown['view']['stateId'] == final['view']['stateId'] and (hits, publications) == (1, 1)
