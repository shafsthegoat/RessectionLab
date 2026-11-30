"""Bridge: a resumed practice package keeps capturing, publishes each saved checkpoint, and fail-fast names a miss."""
import pytest

from resectionlab.desktop_bridge import BridgeError, BridgeSession, _Request
from resectionlab.surgical_practice import THERMAL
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
    warm, _, view, replayed = open_session('warm', second, surgical_require_warm_open=True)
    warm.close()
    assert view['view']['stateId'] == moved['view']['stateId'] and not replayed
    assert view['verifiedCache']['hit']['match'] == 'exact'
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from verified_cache_status import status
    answer = status(second, cache_root)
    assert answer['status'] == 'hit' and answer['match'] == 'exact' and len(answer['entries']) == 2
    with pytest.raises((BridgeError, ValueError), match='CACHE_MISS'):
        cache_root = tmp_path / 'empty-cache'
        cold, *_ = open_session('cold', second, surgical_require_warm_open=True)
