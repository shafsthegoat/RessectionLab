"""The live-tick profile driver (scripts/live_tick_profile.py) on a generated case; no patient data.

With real-time pacing off the driver is deterministic (the same state id after every quantum on two runs), and the
stage timers change no state id.
"""
import sys
from pathlib import Path

import pytest

from test_surgical_episode_bridge import thermal  # noqa: F401
from test_surgical_view_delta import ACTIONS, realism_package  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import live_tick_profile  # noqa: E402

# Up to the placed CUSA on the right (the steered loop needs an inactive instrument).
SETUP = ACTIONS[:next(i for i, a in enumerate(ACTIONS) if a.get('operation') == 'activate')]
CONFIG = {'resume': {'steppingRevision': 2, 'worldClockHz': 40}, 'setup': SETUP, 'slot': 'right'}


def test_a_seeded_profile_is_deterministic_and_the_timers_change_no_state(realism_package, tmp_path):
    first = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=5, work_dir=tmp_path / 'a')
    second = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=5, work_dir=tmp_path / 'b')
    untimed = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=5, timers=False,
                                        work_dir=tmp_path / 'c')
    assert first['quanta'] >= 10 and first['worldTicks'] >= 10
    assert first['stateIds'] == second['stateIds'] == untimed['stateIds']
    assert len(set(first['stateIds'])) > 5
    # The split names the engine step and the world tick, per quantum, and nothing without the timers.
    assert {'bridgeExecute', 'worldTick', 'stateIdentity'} <= set(first['stages'])
    assert all(row['stagesMs'] for row in first['rows']) and not untimed['stages']
    assert first['quantumMs']['n'] == first['quanta'] and first['ticksPerWallSecond'] > 0
    table = live_tick_profile.stage_table(first)
    assert 'worldTick' in table
    other = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=6, work_dir=tmp_path / 'd')
    assert other['stateIds'] != first['stateIds']


def _stage_inner(values):
    import math
    return [math.sqrt(v) for v in values]


def _stage_outer(values):
    import math
    total = sum(_stage_inner(values))
    return total + math.fsum(values)


def test_native_coverage_charges_compiled_calls_to_the_innermost_stage_and_its_parents():
    import math
    codes = {_stage_outer.__code__: 'outer', _stage_inner.__code__: 'inner'}
    with live_tick_profile.NativeCoverage(codes, prefix='math') as coverage:
        for _ in range(3):
            _stage_outer([1., 4., 9.])
        math.sqrt(2.)  # outside every stage
    take = coverage.take(ticks=3, label='unit')
    assert take['crossings'] == 3 * 4 + 1
    assert take['stages']['inner']['nativeCalls'] == 9 and take['stages']['outer']['nativeCalls'] == 3
    assert take['stages']['(outside stages)']['nativeCalls'] == 1
    assert take['stages']['inner']['entries'] == take['stages']['outer']['entries'] == 3
    inner, outer = take['stages']['inner'], take['stages']['outer']
    # Inclusive native time of the parent holds the child's; exclusive times do not overlap.
    assert outer['nativeInclMs'] >= inner['nativeInclMs'] + outer['nativeExclMs'] - 1e-9
    assert outer['wallInclMs'] >= inner['wallInclMs']
    assert set(take['functions']) == {'math.sqrt', 'math.fsum'}
    assert take['functions']['math.sqrt']['calls'] == 9 + 1
    assert take['crossingsPerTick'] == take['crossings'] / 3
    assert 'inner' in live_tick_profile.coverage_table(take)
    # Closed: the tool slot is free again and later calls are not observed.
    math.sqrt(3.)
    assert coverage.take()['crossings'] == 0


def test_stage_registry_rejects_shared_wrapper_code_and_keeps_the_original_clone():
    from functools import wraps
    from resectionlab.surgical_engine import SurgicalEngine

    def wrapped(function):
        def timed(*args, **kwargs):
            return function(*args, **kwargs)
        return timed

    originals = [lambda n=n: n for n in range(6)]
    wrappers = [(str(n), wrapped(function)) for n, function in enumerate(originals)]
    clone = SurgicalEngine._transition_clone
    with pytest.warns(UserWarning, match='Omitting ambiguous profiling stages'):
        assert live_tick_profile.stage_codes([*wrappers, ('clone', wraps(clone)(wrapped(clone)))]) == {
            clone.__code__: 'clone'}


def test_native_coverage_counts_mixed_call_sites_and_excludes_python_callbacks():
    import math

    with live_tick_profile.NativeCoverage({}, prefix='math') as coverage:
        for fn in (lambda n: n, math.sqrt, math.sqrt):
            fn(2.)
    assert coverage.take()['crossings'] == 2

    elapsed = 0

    def key(value):
        nonlocal elapsed
        elapsed += 30_000_000
        return value

    with live_tick_profile.NativeCoverage({}, prefix='builtins') as coverage:
        coverage.clock = lambda: elapsed
        sorted([2, 1], key=key)
    assert elapsed == 60_000_000
    assert coverage.take()['functions']['builtins.sorted']['ms'] == 0.


def test_episode_compare_raises_at_the_first_changed_boundary():
    row = {'position': 14, 'revision': 40, 'stateAfter': 'before', 'action': 'advance', 'outcome': {}}
    checker = live_tick_profile.CommitComparison([row, {**row, 'position': 15}])
    checker.add(row)
    with pytest.raises(live_tick_profile.CommitMismatch, match='commit 2 differs in stateAfter: after != before'):
        checker.add({**row, 'position': 15, 'stateAfter': 'after'})


def test_native_coverage_changes_no_state_id_and_reports_layers_fallbacks_and_memory(realism_package, tmp_path):
    from resectionlab import native_backend
    plain = live_tick_profile.profile(realism_package, CONFIG, quanta=16, seed=5, timers=False, work_dir=tmp_path / 'a')
    covered = live_tick_profile.profile(realism_package, CONFIG, quanta=16, seed=5, native_coverage=True,
                                        work_dir=tmp_path / 'b')
    assert covered['stateIds'] == plain['stateIds']
    cover = covered['nativeCoverage']
    assert cover['ticks'] == covered['worldTicks'] and cover['wallInStagesMs'] > 0
    assert set(cover['nativeLayers']) == {'geometry (_geometry_cpp)', 'material (_material_cpp)',
                                          'contact (_contact_cpp)', 'world (_world_cpp)'}
    assert 'worldTick' in cover['stages'] and cover['pythonStages']
    assert cover['memory']['rssStartMb'] is None or cover['rssGrowthMb'] is not None
    assert isinstance(cover['fallbackCounters'], dict)
    if native_backend._module is not None:
        # The qualified extension answers digests and copies on every step.
        assert cover['crossings'] > 0 and 0 < cover['nativeShare'] < 1
        assert any(name.startswith('geometry_cpp.') for name in cover['functions'])


def test_recorded_episode_replays_mailbox_boundaries_and_commit_ids(thermal, tmp_path, monkeypatch):
    from resectionlab.surgical_live_loop import EpisodeRunner
    from test_surgical_episode_bridge import request

    open_session, child = thermal
    session, identity = open_session('trace')
    reply = child(session)
    package = tmp_path / 'start.ressectionlab'
    request(session, 'saveCase', caseHash=identity, path=str(package))
    monkeypatch.setenv('RESECTIONLAB_EPISODE_CONTROL_TRACE', '1')
    monkeypatch.setenv('RESECTIONLAB_EPISODE_PUBLICATION_PROFILE', '1')
    runner = EpisodeRunner('original', real_time=False)
    pose = {'position': [11., 10., -5.], 'quaternion': [0., 0., 0., 1.]}

    def emit(event):
        if event['kind'] != 'started':
            return
        runner.post('setGoal', goal={'slot': 'right', 'kind': 'place', 'pose': pose})
        runner.post('setGoal', goal={'slot': 'left', 'kind': 'exchange', 'instrument': 'bipolar'})
        step = runner.loop.step

        def advance():
            row = step()
            if row['revision'] == 3:
                runner.post('setGoal', goal={'slot': 'right', 'kind': 'move',
                                             'pose': {**pose, 'position': [11., 10., 2.]}})
            if row['revision'] == 7:
                runner.post('saveEpisode', path=str(tmp_path / 'during.ressectionlab'))
                runner.post('cancelGoal', slot='right')
            if row['revision'] == 9:
                runner.post('stopEpisode')
            return row
        runner.loop.step = advance

    summary = runner.run(session, {'caseHash': identity, 'expectedEpisodeId': reply['branchId'],
                                   'expectedStateId': reply['view']['stateId']}, emit)
    assert summary['status'] == 'stopped'
    ticks = summary['publicationProfile']['ticks']
    assert len(ticks) == 9
    assert all(row['workMs'] >= row['tickMs'] + row['publishMs'] + row['inputMs'] for row in ticks)
    monkeypatch.delenv('RESECTIONLAB_EPISODE_PUBLICATION_PROFILE')
    trace = summary['controlTrace']
    assert [row['afterRevision'] for row in trace['commands']] == [0, 0, 3, 7, 7]
    assert [row['command'] for row in trace['commands']] == ['setGoal', 'setGoal', 'setGoal', 'saveEpisode', 'cancelGoal']
    assert trace['commands'][3]['payload'] == {}
    monkeypatch.delenv('RESECTIONLAB_EPISODE_CONTROL_TRACE')
    recorded = live_tick_profile.RecordedControls({'episode': {'ends': [{'summary': summary}]}})
    kwargs = dict(mode='wall', seed=None, recorded=recorded, tick_ids=True)
    profile = live_tick_profile.profile_episode(package, 'recorded', **kwargs)
    assert profile['status'] == 'completed', profile.get('reason')
    assert profile['appCommitIdsChecked'] == profile['replayIdsChecked'] == len(trace['commits'])
    assert len(profile['tickStateIds']) == profile['timing']['all']['ticks'] == 9
    assert set(profile['timing']) >= {'idle', 'right:place/left:exchange', 'right:move'}
    assert profile['effectiveDeclarations']['worldClockV2']['revision'] == 3
    former_config = {**profile, 'integratedConfigurationSha256': 'previous preparation configuration'}
    assert live_tick_profile.profile_episode(package, 'recorded', **kwargs, expected=former_config)['status'] == 'completed'
    trace['commits'][0]['stateAfter'] = 'wrong'
    diff = live_tick_profile.profile_episode(package, 'recorded', **kwargs)
    assert diff['status'] == 'failed' and 'commit 1 differs in stateAfter' in diff['reason']
