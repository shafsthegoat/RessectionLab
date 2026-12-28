"""Authenticated bridge opening, cursor selection and resumed-practice publication."""
import pytest

from resectionlab.desktop_bridge import BridgeError, BridgeSession, _Request
from resectionlab.imaging import save_case
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_practice import THERMAL
from resectionlab.surgical_verified_cache import VerifiedSurgicalCache
from tests.test_surgical_practice import practice_source, request, selection, surgical  # noqa: F401


def test_a_resumed_practice_package_publishes_its_saved_checkpoints_and_reopens_warm(practice_source, tmp_path):
    session, _, _ = practice_source
    child = surgical(session, 'practice', **selection(surgical(session, 'inspect')))
    episode = child['practiceEpisode']['episodeId']
    pose = {'position': [11., 10., -5.], 'quaternion': [0., 0., 0., 1.]}
    placed = surgical(session, 'step', expectedStateId=child['view']['stateId'], expectedEpisodeId=episode,
                      action={'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': pose,
                              'parameters': {'radiusMm': 1.5, 'power': 1., 'duty': 1.}})
    first = tmp_path / 'first.ressectionlab'
    saved = request(session, 'saveCase', caseHash=THERMAL, path=str(first))
    assert saved['verifiedCachePublication'] == {'published': False, 'reason': 'no-live-capture'}
    cache_root = tmp_path / 'signed-cache'

    def open_session(name, path, **policy):
        fresh = BridgeSession(tmp_path / name)
        fresh.surgical_cache_root = cache_root
        for key, value in policy.items():
            setattr(fresh, key, value)
        progress = []
        loaded = fresh.execute('loadCase', {'path': str(path)}, _Request(name), lambda *unused: None)
        view = fresh.execute('surgicalRehearsal', {'caseHash': loaded['caseHash'], 'command': 'inspect',
                                                   'practiceHistory': 'selected'},
                             _Request(name), lambda *event: progress.append(event))
        replayed = [e for e in progress if len(e) > 2 and 'replayTotal' in (e[2] or {})]
        return fresh, loaded['caseHash'], view, replayed

    resumed, case_hash, view, replayed = open_session('resume', first)
    try:
        assert replayed and view['verifiedCache']['liveCapture'] is True and view['view']['stateId'] == placed['view']['stateId']
        moved = resumed.execute('surgicalRehearsal', {
            'caseHash': case_hash, 'command': 'step', 'practiceHistory': 'selected', 'expectedStateId': view['view']['stateId'],
            'expectedEpisodeId': episode, 'action': {'slot': 'right', 'operation': 'withdraw', 'duration': .1,
                                                     'pose': {**pose, 'position': [11., 10., -6.]}}},
            _Request('resume'), lambda *unused: None)
        second = tmp_path / 'second.ressectionlab'
        saved = resumed.execute('saveCase', {'caseHash': case_hash, 'path': str(second)}, _Request('resume'),
                                lambda *unused: None)
        assert saved['verifiedCachePublication']['published'], saved['verifiedCachePublication']
    finally:
        resumed.close()
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from verified_cache_status import status
    answer = status(second, cache_root)
    assert answer['status'] == 'hit' and answer['match'] == 'exact' and len(answer['entries']) == 2

    warm, warm_hash, view, replayed = open_session('warm', second, surgical_require_warm_open=True)
    try:
        assert view['view']['stateId'] == moved['view']['stateId'] and not replayed
        assert view['verifiedCache']['hit']['match'] == 'exact'
        cache = warm.surgical_replay_cache.verified_cache
        assert cache.hits == 1
        withdrawn = warm.execute('surgicalRehearsal', {
            'caseHash': warm_hash, 'command': 'step', 'practiceHistory': 'selected', 'expectedStateId': view['view']['stateId'],
            'expectedEpisodeId': episode, 'action': {'slot': 'right', 'operation': 'withdraw', 'duration': .1,
                                                     'pose': {**pose, 'position': [11., 10., -7.]}}},
            _Request('warm'), lambda *unused: None)
        third = tmp_path / 'third.ressectionlab'
        saved = warm.execute('saveCase', {'caseHash': warm_hash, 'path': str(third)}, _Request('warm'), lambda *unused: None)
        publication = saved['verifiedCachePublication']
        assert publication['published'] and publication['positions'] == withdrawn['position']
        summaries = cache.summaries()
        original = summaries[view['verifiedCache']['hit']['entry']]
        continued = summaries[publication['entry']]
        assert continued['stateIds'] == [*original['stateIds'], withdrawn['view']['stateId']]
        assert continued['provenance']['replayVerifiedThrough'] == original['provenance']['replayVerifiedThrough']
    finally:
        warm.close()
    with pytest.raises((BridgeError, ValueError), match='CACHE_MISS'):
        cache_root = tmp_path / 'empty-cache'
        cold, *_ = open_session('cold', second, surgical_require_warm_open=True)


@pytest.mark.parametrize(('restore_reference', 'clone_reference'), [(False, False), (True, False), (False, True)])
def test_full_case_warm_open_uses_authenticated_selected_endpoint(
        practice_source, tmp_path, monkeypatch, restore_reference, clone_reference):
    from sys import monitoring
    from resectionlab import reference_paths

    switches = {'warm-verified-endpoint': restore_reference, 'warm-verified-inspect-clone': clone_reference}
    selection = reference_paths.REFERENCE_PATHS - switches.keys()
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', selection | {name for name, use in switches.items() if use})
    source, scene, original = practice_source
    first_branch = original['branchId']
    engines = {}
    owner = VerifiedSurgicalCache(tmp_path / 'cache-root' / 'verified')
    for branch, x in ((first_branch, 11.), ('alternative', 12.)):
        engine = SurgicalEngine.restore(scene, original['branches'][first_branch])
        assert engine.step({'slot': 'right', 'operation': 'place', 'duration': .1,
                            'pose': {'position': [x, 10., -5.], 'quaternion': [0., 0., 0., 1.]},
                            'parameters': {'radiusMm': 1.5, 'power': 1., 'duty': 1.}})['status'] == 'accepted'
        engines[branch] = engine
        assert SurgicalEngine.restore(scene, engine.snapshot(), use_cache=True, verified_cache=owner,
                                      force_verify=True).history == engine.history
    assert owner.publications == 2
    case = source.cases[THERMAL].case
    raw = {**original, 'position': 2, 'branches': {branch: engine.snapshot() for branch, engine in engines.items()},
           'parents': {first_branch: None, 'alternative': {'branchId': first_branch, 'position': 1}},
           'fullCase': {first_branch: {'recorded': True}}}
    endpoint = tmp_path / 'endpoint.ressectionlab'
    prefix = tmp_path / 'prefix.ressectionlab'
    save_case(case, endpoint, artifacts={'surgical_toolbox': raw})
    save_case(case, prefix, artifacts={'surgical_toolbox': {**raw, 'position': 1}})

    fresh = BridgeSession(tmp_path / 'opens')
    fresh.surgical_cache_root = owner.directory.parent
    fresh.surgical_require_warm_open = True
    try:
        request(fresh, 'loadCase', path=str(endpoint))
        restored = []

        def remember_endpoint(code, offset, result):
            if type(result) is SurgicalEngine:
                restored.append(result)

        profile_tool = next(tool for tool in range(6) if monitoring.get_tool(tool) is None)
        restore_code = VerifiedSurgicalCache.restore.__code__
        monitoring.use_tool_id(profile_tool, 'test verified inspect engine ownership')
        try:
            monitoring.register_callback(profile_tool, monitoring.events.PY_RETURN, remember_endpoint)
            monitoring.set_local_events(profile_tool, restore_code, monitoring.events.PY_RETURN)
            shown = surgical(fresh, 'inspect', practiceHistory='selected')
        finally:
            monitoring.set_local_events(profile_tool, restore_code, 0)
            monitoring.register_callback(profile_tool, monitoring.events.PY_RETURN, None)
            monitoring.free_tool_id(profile_tool)
        cache = fresh.surgical_replay_cache.verified_cache
        endpoint_engine = engines[first_branch]
        assert cache.hits == (2 if restore_reference else 1)
        assert shown['branchId'] == first_branch and shown['position'] == 2
        assert shown['view']['stateId'] == endpoint_engine.state_id
        assert shown['verifiedCache']['hit']['match'] == 'exact'
        assert shown['verifiedCache']['liveCapture'] is True
        _, opened, record, *_ = fresh.surgical_sessions[THERMAL]
        assert len(restored) == 1
        assert (opened is restored[0]) == (not restore_reference and not clone_reference)
        assert opened.snapshot() == endpoint_engine.snapshot()
        timeline = record['timeline'][first_branch]
        assert timeline == opened.history == endpoint_engine.history
        timeline[0]['action']['duration'] = 99
        assert opened.history == endpoint_engine.history
        shown['timeline'][0]['action']['duration'] = 88
        assert opened.history == endpoint_engine.history and timeline[0]['action']['duration'] == 99
        shown['view']['slots']['right']['position'][0] = 98
        assert opened.state['slots']['right']['position'] == endpoint_engine.state['slots']['right']['position']

        hits = cache.hits
        hot = surgical(fresh, 'inspect', practiceHistory='selected')
        hot_engine = fresh.surgical_sessions[THERMAL][1]
        assert cache.hits == hits and hot['view']['stateId'] == endpoint_engine.state_id
        assert hot_engine is not opened
        hot_position = hot_engine.state['slots']['right']['position']
        original_x = hot_position[0]
        hot_position[0] = 97
        assert opened.state['slots']['right']['position'][0] == original_x
        hot_position[0] = original_x

        hits = cache.hits
        alternative = surgical(fresh, 'inspect', branchId='alternative')
        assert cache.hits - hits == (2 if restore_reference else 1)
        assert alternative['branchId'] == 'alternative' and alternative['position'] == 2
        assert alternative['view']['stateId'] == engines['alternative'].state_id
        assert alternative['verifiedCache']['hit']['entry'] != shown['verifiedCache']['hit']['entry']

        request(fresh, 'loadCase', path=str(prefix))
        hits = cache.hits
        earlier = surgical(fresh, 'inspect')
        assert cache.hits - hits == 2
        assert earlier['branchId'] == first_branch and earlier['position'] == 1
        assert earlier['view']['stateId'] == endpoint_engine.history[0]['stateAfter']
        assert len(earlier['timeline']) == 2

        entry = owner.directory / shown['verifiedCache']['hit']['entry']
        (entry / 'manifest.mac').write_bytes(b'0' * 64)
        request(fresh, 'loadCase', path=str(endpoint))
        hits = cache.hits
        with pytest.raises((BridgeError, ValueError), match='CACHE_MISS.*authentication-failed'):
            surgical(fresh, 'inspect')
        assert cache.hits == hits
    finally:
        fresh.close()
