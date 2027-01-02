"""Profile completeness, cache isolation and native recording portability."""
import ast
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import pickle
import re
import subprocess
import sys
import threading

import pytest

from resectionlab import physics_episode, physics_world, simulation_profile as profiles
from test_surgical_episode_bridge import request, start, thermal, wait_for  # noqa: F401 - fixture


ROOT = Path(__file__).resolve().parents[1]
N = profiles.NATIVE
needs_native = pytest.mark.skipif(not physics_world.available(), reason='native physics world not built')


def test_research_is_the_existing_start_key_and_covers_every_native_choice():
    research = profiles.resolve(environ={})
    assert research == profiles.resolve('research', environ={})
    # The previous start key, including the integer and absent declarations.
    assert research.start_key('case', 'state', 40., False, None) == (
        'case', 'state', 40., '[]', False, '1', '1', '1', '1', '1', '1', '1', '1', None, '1',
        'linear-corotational', 1, 1, 1, '1', '1', '1', '0', '1', '1', '2', '1', '1', '1', '1',
        '0', '1', '1', '1', '2', None, '4', '', '3')
    # Enumerate actual reads, including revision_of(name), constants in
    # physics_world and the selectors outside the historical key.
    used = set()
    diagnostics = {
        'RESECTIONLAB_PHYSICS_MATERIAL_CACHE', 'RESECTIONLAB_PHYSICS_STALE_SOURCES',
        'RESECTIONLAB_REFERENCE_PATHS', 'RESECTIONLAB_SANDBOX_WORLD',
        'RESECTIONLAB_HANDS_TIMING', 'RESSECTIONLAB_EPISODE_LATENCY',
        *(N + k for k in ('TICK_TRACE', 'VIEW_TRACE', 'POSE_TRACE', 'RECORD_DIR', 'REPLAY_INPUTS')),
    }
    for module in (physics_world, physics_episode):
        tree = ast.parse(Path(module.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.fullmatch('RESECTIONLAB_NATIVE_[A-Z_]+', node.value):
                used.add(node.value)
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name, key = ast.unparse(node.func), node.args[0]
            if name.endswith('revision_of') and isinstance(key, ast.Constant):
                assert research.native(key.value) == '1'
                used.add(N + key.value)
            if name in ('setting', 'simulation_profile.setting', 'read', 'os.environ.get', 'os.getenv'):
                if isinstance(key, ast.Constant):
                    flag = key.value
                elif isinstance(key, ast.Name):
                    flag = getattr(module, key.id, None)
                else:
                    continue
                if name.startswith('os.'):
                    assert flag in diagnostics, f'{flag} bypasses the profile'
                elif isinstance(flag, str) and flag.startswith('RESECTIONLAB_'):
                    used.add(flag)
                    if len(node.args) == 2:
                        assert research.values[flag] == ast.literal_eval(node.args[1]), flag
    used -= diagnostics
    physics = ROOT / 'src/resectionlab/physics'
    for path in (*physics.glob('*.cpp'), *physics.glob('*.hpp')):
        text = path.read_text()
        for key in re.findall(r'getenv\("(RESECTIONLAB_\w+)"\)', text):
            assert key in ('RESECTIONLAB_SOFT_PREPARE_DELAY_MS', 'RESECTIONLAB_REFERENCE_PATHS'), key
        used.update(re.findall(r'setting\("(RESECTIONLAB_\w+)"\)', text))
    for file in ('preload.cjs', 'simulation-profile.cjs', 'sidecar.cjs'):
        text = (ROOT / 'desktop/electron' / file).read_text()
        used.update(re.findall(r'RESECTIONLAB_(?:SANDBOX_POSE_LANE|NATIVE_\w+)', text))
    assert used == set(research.values)
    assert research.native('FAILURE') == re.search(r'uint32_t failureRevision = (\d+);', (physics / 'soft.hpp').read_text())[1]
    assert research.native('PROJECTION') == re.search(r'params_\.projectionRevision = (\d+);', (physics / 'contact.cpp').read_text())[1]
    assert research.values[profiles.FLUID] is None and research.native('COUPLING') is None
    assert research.native('INPUT_ADMISSION') == '2' and research.native('STEERING') == '1'
    assert research.native('JAW_MOTION') == research.native('STEER_RELEASE') == research.native('INDENTATION') == '1'
    assert research.native('HAND_ROLL') == research.native('HAND_HOLD') == research.native('SCRAPE') == '1'
    assert research.native('REMOVAL_CREDIT') == research.values[profiles.POSE_LANE] == '0'


def test_rehearse_selects_fast_steering_disengagement_and_direct_blade_balance():
    profile = profiles.resolve('rehearse', environ={})
    assert {k: v for k, v in profile.values.items() if v != profiles.RESEARCH[k]} == {
        N + 'INPUT_ADMISSION': '6', N + 'STEERING': '2', N + 'EDGE_BALANCE': '2'}
    assert profile.overrides == {}
    assert profiles.resolve('research', environ={}).native('EDGE_BALANCE') == '1'
    env = {N + 'INPUT_ADMISSION': '5', N + 'SCALP_LAW': '3', N + 'EDGE_BALANCE': '1',
           profiles.FLUID: 'solve=0,steady=1'}
    explicit = profiles.resolve(environ={**env, profiles.SELECTOR: 'rehearse', 'RESECTIONLAB_REFERENCE_PATHS': 'test'})
    assert explicit.name == 'rehearse' and explicit.native('FAILURE') == '8'
    assert explicit.overrides == env
    assert explicit.native('EDGE_BALANCE') == '1'
    assert profiles.resolve(environ={**env, N + 'FAILURE': '7'}).native('FAILURE') == '7'
    assert profiles.recorded(json.loads(json.dumps(explicit.declaration()))) == explicit
    with pytest.raises(TypeError):
        explicit.values[N + 'FAILURE'] = '1'
    env[N + 'SCALP_LAW'] = '1'
    assert explicit.native('SCALP_LAW') == '3'


def test_recorded_rehearse_keeps_the_previously_implicit_original_blade(monkeypatch):
    # Before the default changed, a take could use edge balance 1 without
    # an override. The name alone must never reselect a newer physical law.
    old = dict(name='rehearse', values={**profiles.resolve(environ={}).scene_input()['values'], N + 'INPUT_ADMISSION': '6', N + 'STEERING': '2'})
    declaration = dict(schema=profiles.SCHEMA, overrides={}, **old)
    monkeypatch.setenv(N + 'EDGE_BALANCE', '2')
    restored = profiles.recorded(declaration)
    assert restored.declaration() == declaration
    assert restored.native('EDGE_BALANCE') == '1'
    assert restored.scene_input() != profiles.resolve('rehearse').scene_input()
    args = ('case', 'state', 40., None, None)
    assert restored.start_key(*args) != profiles.resolve('rehearse', environ={}).start_key(*args)
    inputs = (*([None] * 8), old)
    saved = dict(simulationProfile=declaration, profiledSceneDigest='saved')
    assert profiles.replay_inputs(inputs, saved) == inputs
    with restored.activate():
        assert physics_world.revision_of('EDGE_BALANCE') == 1


@pytest.mark.parametrize('name,off_value,on_value', [('TURN_RELEASE', '1', '2'), ('STRANDS', '0', '1'), ('FIELD', '0', '1'), ('EDGE_SPLIT', '1', '2')])
def test_a_recording_from_before_a_later_setting_still_loads_and_an_unused_one_is_not_saved(name, off_value, on_value):
    key = N + name
    old = profiles.resolve('research', environ={}).declaration()
    assert key not in old['values']
    assert profiles.recorded(old).native(name) == off_value and profiles.recorded(old).declaration() == old
    saved = dict(simulationProfile=old, profiledSceneDigest='saved')
    inputs = (*([None] * 8), dict(name='research', values=old['values']))
    assert profiles.replay_inputs(inputs, saved) == inputs
    opted = profiles.resolve(environ={key: on_value})
    assert opted.scene_input()['values'] == {**old['values'], key: on_value}
    assert profiles.recorded(json.loads(json.dumps(opted.declaration()))) == opted
    off = profiles.resolve(environ={key: off_value})
    assert off.scene_input()['values'] == old['values'] and profiles.recorded(off.declaration()) == off
    with pytest.raises(ValueError, match='Incomplete'):
        profiles.recorded({**old, 'values': {k: v for k, v in old['values'].items() if k != N + 'GRIP'}})


def test_operative_scalpel_uses_the_resolved_profile_for_its_scene_declaration():
    from types import SimpleNamespace
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX

    params = dict(operativeToolProfileV1=PROFILE_INDEX['scalpel'], jawOpeningMm=0.)
    engine = SimpleNamespace(_operative=True, parameters=lambda _: params)

    def build(name, **env):
        with profiles.resolve(name, environ=env).activate():
            return physics_world._instrument_input(engine, 'scalpel', {'effect': 'incise'})

    original = build('research')
    assert 'edgeBalanceRevision' not in original
    assert build('rehearse') == {**original, 'edgeBalanceRevision': 2}
    assert build('rehearse', RESECTIONLAB_NATIVE_EDGE_BALANCE='1') == original
    assert build('research') == original


@pytest.mark.parametrize('env', [
    {profiles.SELECTOR: ''}, {profiles.SELECTOR: 'other'}, {N + 'FAILURE': '11'}, {N + 'SHEET': ''},
    {N + 'INPUT_ADMISSION': '7'}, {N + 'STEERING': '3'}, {N + 'START_EDITS': '{}'}, {N + 'START_EDITS': '[1]'},
    {profiles.FLUID: 'steady=0,steady=1'}, {profiles.FLUID: 'steady=2'}, {profiles.FLUID: 'extra=1'},
    {N + 'SHOE_LEAD': '2'}, {N + 'EPIDURAL_PLANE': '2'}, {profiles.POSE_LANE: 'true'}])
def test_invalid_declarations_are_rejected(env):
    with pytest.raises(ValueError):
        profiles.resolve(environ=env)


def test_replay_refuses_incomplete_or_contradictory_profiles():
    profile = profiles.resolve('research', environ={})
    for key in ('name', 'schema', 'values', 'overrides'):
        data = profile.declaration()
        del data[key]
        with pytest.raises(ValueError):
            profiles.recorded(data)
    data = profile.declaration()
    data['values'].pop(N + 'APERTURE')
    with pytest.raises(ValueError):
        profiles.recorded(data)
    with pytest.raises(ValueError):
        profiles.recorded({**profile.declaration(), 'overrides': {N + 'SHEET': '2'}})
    inputs = (*([None] * 8), profile.scene_input())
    with pytest.raises(ValueError):
        profiles.replay_inputs(inputs, {})
    with pytest.raises(ValueError):
        profiles.replay_inputs(inputs, dict(simulationProfile=profiles.resolve('rehearse', environ={}).declaration(),
                                           profiledSceneDigest='mismatch'))


def test_builders_and_mailbox_use_one_snapshot_even_on_another_thread(monkeypatch):
    barrier = threading.Barrier(2)
    def resolve(revision):
        profile = profiles.resolve(environ={N + 'EDGE_BALANCE': revision, N + 'JAW_MOTION': revision})
        runner = physics_episode.NativeEpisodeRunner('trial', profile=profile)
        with profile.activate():
            barrier.wait(timeout=10)
            assert physics_world.revision_of('EDGE_BALANCE') == int(revision)
        assert physics_world.revision_of('EDGE_BALANCE') == 1
        return runner
    monkeypatch.setenv(N + 'EDGE_BALANCE', '1')
    monkeypatch.setenv(N + 'JAW_MOTION', '1')
    with ThreadPoolExecutor(max_workers=2) as workers:
        runners = list(workers.map(resolve, ['1', '2']))
    payload = {'goal': dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0.})}
    assert [r._native_command('setGoal', payload)[0]['goal']['parameters'].get('jawMotionRevision', 1)
            for r in runners] == [1, 2]


def visit(session, identity, reply, episode):
    runner = physics_episode.NativeEpisodeRunner(episode)
    thread, events, out = start(runner, session, identity, reply)
    try:
        wait_for(lambda: any(e['kind'] == 'started' for e in events) or 'error' in out)
        assert 'error' not in out, out.get('error')
        wait_for(lambda: runner._runner.revision >= 3)
        runner.post('stopEpisode')
    finally:
        runner.stop('test over')
        thread.join(30)
    assert not thread.is_alive() and 'error' not in out
    return next(e for e in events if e['kind'] == 'started')


@needs_native
def test_profile_survives_continuation_and_resets_do_not_reuse_another_profile(thermal, monkeypatch):
    open_session, child = thermal
    session, identity = open_session('s')
    reply = child(session, steppingRevision=3, worldClockHz=40, retainBaseline=True)
    monkeypatch.setenv(profiles.SELECTOR, 'research')
    first = visit(session, identity, reply, 'first')
    monkeypatch.setenv(profiles.SELECTOR, 'rehearse')
    held = visit(session, identity, reply, 'resumed')
    assert held['continuesWorld']
    assert held['nativeWorld']['simulationProfile'] == first['nativeWorld']['simulationProfile']
    digests = set()
    for i, (revision, kept) in enumerate([('6', False), ('6', True), ('5', False)]):
        monkeypatch.setenv(N + 'INPUT_ADMISSION', revision)
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resetPractice',
                        expectedEpisodeId=reply['branchId'], practiceHistory='selected')
        event = visit(session, identity, reply, f'visit-{i}')
        assert not event['continuesWorld'] and event['keptStart'] is kept
        world = event['nativeWorld']
        assert world['simulationProfile']['name'] == 'rehearse'
        assert world['inputAdmissionRevision'] == int(revision)
        assert world['sceneDigest'] == first['nativeWorld']['sceneDigest']
        assert world['profiledSceneDigest'] != first['nativeWorld']['profiledSceneDigest']
        digests.add(world['profiledSceneDigest'])
    assert len(digests) == 2


@needs_native
@pytest.mark.parametrize('blade', [None, '1'], ids=['default-blade', 'original-blade'])
def test_rehearse_recording_replays_from_its_declaration_in_a_clean_or_conflicting_process(thermal, tmp_path, monkeypatch, blade):
    open_session, child = thermal
    session, identity = open_session('s')
    monkeypatch.setenv(profiles.SELECTOR, 'rehearse')
    if blade is None:
        monkeypatch.delenv(N + 'EDGE_BALANCE', raising=False)
    else:
        monkeypatch.setenv(N + 'EDGE_BALANCE', blade)
    monkeypatch.setenv(N + 'PROJECTION', '3')
    monkeypatch.setenv(physics_episode.RECORD, str(tmp_path / 'records'))
    event = visit(session, identity, child(session), 'recorded')
    folder, = (tmp_path / 'records').iterdir()
    meta = json.loads((folder / 'recording.json').read_text())
    assert meta['simulationProfile'] == event['nativeWorld']['simulationProfile']
    assert meta['simulationProfile']['name'] == 'rehearse'
    assert meta['simulationProfile']['values'][N + 'EDGE_BALANCE'] == (blade or '2')
    assert meta['simulationProfile']['overrides'].get(N + 'EDGE_BALANCE') == blade
    assert meta['inputAdmissionRevision'] == 6
    assert meta['inputAdmission']['tickStart'] == 'input'
    assert meta['delivery'] == dict(unitWindow=0, removalCredit=False, poseLaneVersion=0)
    assert meta['profiledSceneDigest'] == event['nativeWorld']['profiledSceneDigest']
    inputs = pickle.loads((folder / 'scene.pkl').read_bytes())
    assert inputs[8] == profiles.recorded(meta['simulationProfile']).scene_input()
    native = physics_world.module()
    with pytest.raises(ValueError, match='digest'):
        profiles.replay_scene(native, inputs, {**meta, 'profiledSceneDigest': 'wrong'})
    ambient = {k: v for k, v in os.environ.items() if not k.startswith(('RESECTIONLAB_', 'RESSECTIONLAB_'))}
    for changes in ({}, {profiles.SELECTOR: 'invalid', N + 'SHEET': 'invalid', N + 'FAILURE': 'invalid',
                         N + 'EDGE_BALANCE': '2' if blade else '1',
                         N + 'PROJECTION': '5', N + 'INPUT_ADMISSION': '2', profiles.FLUID: 'solve=0'}):
        code = """import sys
from pathlib import Path
from scripts.native_tick_trace import replay_once
directory = Path(sys.argv[1])
rows, actual, expected, final = replay_once(directory)
assert rows and actual == expected and final == (directory / 'final.bin').read_bytes()
"""
        subprocess.run([sys.executable, '-c', code, str(folder)], cwd=ROOT, env={**ambient, **changes},
                       check=True, timeout=60)


@needs_native
def test_default_and_archived_native_scenes_are_isolated_from_later_environment_changes(monkeypatch):
    import numpy as np
    from scripts.physics_reference import EMPTY_GRID

    for key in profiles.RESEARCH:
        monkeypatch.delenv(key, raising=False)
    native = physics_world.module()
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[2:6, 2:6, 2:6] = 1
    soft = dict(regions=[dict(name='brain', labels=[1], youngPa=[866.], poissonRatio=.495,
                              prony=[], cellsPerElement=2, slidingLabels=[])])
    inputs = (labels, np.eye(4), [dict(id=1, material='soft_tissue')], [], EMPTY_GRID, soft)
    plain = native.Scene(*inputs)
    original = native.World(plain)
    initial = original.snapshot()
    research = profiles.resolve('research')
    bound = native.Scene(*inputs, profile=research.scene_input())
    assert bound.digest == plain.digest and bound.profile_digest and not plain.profile_digest
    same = profiles.resolve(environ={N + 'FAILURE': '7'})
    assert native.Scene(*inputs, profile=same.scene_input()).profile_digest == bound.profile_digest
    monkeypatch.setenv(N + 'SHEET', 'invalid')
    monkeypatch.setenv(N + 'FAILURE', 'invalid')
    monkeypatch.setenv(N + 'COUPLING', 'invalid')
    monkeypatch.setenv(N + 'FREE_SOFT', 'invalid')
    monkeypatch.setenv(N + 'PROJECTION', '1')
    monkeypatch.setenv(N + 'INPUT_ADMISSION', '6')
    monkeypatch.setenv(profiles.FLUID, 'steady=1')
    archived = profiles.replay_scene(native, inputs, {'sceneDigest': plain.digest})
    original.tick()
    for scene in (bound, archived):
        world = native.World(scene)
        assert world.snapshot() == initial
        world.tick()
        assert world.snapshot() == original.snapshot()
        runner = native.Runner(scene, real_time=False)
        assert runner.input_admission_revision == 2
        runner.stop()


@needs_native
def test_profiled_take_scorers_agree_at_final_boundary_and_reject_tampering(tmp_path, monkeypatch):
    import numpy as np
    from scripts import sandbox_take_scores as takes
    from scripts.physics_reference import EMPTY_GRID

    monkeypatch.setattr(sys, 'path', [str(ROOT / 'scripts'), *sys.path])
    monkeypatch.setenv('RESECTIONLAB_PHYSICS_STALE_SOURCES', '0')
    import hands_session_scores as hands
    import sandbox_material_ledger as material
    monkeypatch.setattr(material, 'environment', lambda: {})
    native = physics_world.module()
    profile = profiles.resolve('rehearse', environ={})
    labels = np.ones((4, 4, 4), np.uint16)
    labels[1:3, 1:3, 1:3] = 2
    table = [dict(id=1, name='brain', material='brain'), dict(id=2, name='tumour', material='tumor')]
    inputs = (labels, np.eye(4), table, [dict(id='probe')], EMPTY_GRID, None, None, None, profile.scene_input())
    scene = native.Scene(*inputs)
    initial = dict(right=dict(instrument='probe', inserted=True, position=[0., 0., 20.], quaternion=[0., 0., 0., 1.]))
    world = native.World(scene, initial, 40.)
    folder = tmp_path / 'rec' / 'trial'
    folder.mkdir(parents=True)
    (folder / 'scene.pkl').write_bytes(pickle.dumps(inputs))
    (folder / 'baseline.bin').write_bytes(world.snapshot())
    goal = dict(kind='steer', slot='right', velocityMmPerSecond=[4., 0., 0.])
    world.set_goal(goal, 1)
    world.tick()
    world.tick()
    world.cancel_goal('right', 2)
    (folder / 'final.bin').write_bytes(world.snapshot())
    log = [[0, 1, dict(command='setGoal', goal=goal)], [2, 2, dict(command='cancelGoal', slot='right')]]
    meta = dict(schema='resectionlab.native-recording.v1', episodeId='trial', rateHz=40., hands=initial,
                sceneDigest=scene.digest, revision=2, log=log, finalDigest=world.digest(),
                simulationProfile=profile.declaration(), profiledSceneDigest=scene.profile_digest)
    file = folder / 'recording.json'
    file.write_text(json.dumps(meta))
    monkeypatch.setenv(N + 'PROJECTION', '5')
    assert hands.score(folder)['finalBytesMatch']
    assert takes.endpoints(tmp_path, ROOT / 'src')['sampleMm3'] == 1 / 64
    for with_ledger in (False, True):
        out = tmp_path / str(with_ledger)
        out.mkdir()
        takes.replay(tmp_path, ROOT / 'src', out, with_ledger=with_ledger)
        assert takes.load_ticks(out / 'ticks.npz')['meta']['declarations'] == profile.scene_input()['values']
        if with_ledger:
            assert json.loads((out / 'ledger/ledger.json').read_text())['finalBytesMatch']
    meta['simulationProfile']['values'][N + 'SHEET'] = '2'
    file.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match='disagree'):
        hands.score(folder)
    with pytest.raises(ValueError, match='disagree'):
        takes.endpoints(tmp_path, ROOT / 'src')


@needs_native
@pytest.mark.skipif(os.name == 'nt', reason='the test sidecar uses a POSIX binary stream pipe')
def test_invalid_native_profile_is_refused_before_start_and_does_not_change_saved_practice(thermal, tmp_path, monkeypatch):
    from test_surgical_episode_bridge import Sidecar

    monkeypatch.setenv(profiles.SELECTOR, 'mistyped')
    sidecar = Sidecar(tmp_path, world='native')
    try:
        identity = sidecar.call('loadCase', path=str(tmp_path / 'parent.ressectionlab'))['caseHash']
        reply = sidecar.call('surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                             practiceHistory='selected', steppingRevision=3, worldClockHz=40)
        args = dict(caseHash=identity, expectedEpisodeId=reply['branchId'], expectedStateId=reply['view']['stateId'],
                    practiceHistory='selected', stateStream=True)
        refused = sidecar.wait(sidecar.send('surgicalEpisode', **args, sandbox=True))
        assert refused['error']['code'] == 'INVALID_ARGUMENT'
        assert 'research or rehearse' in refused['error']['message']
        episode = sidecar.send('surgicalEpisode', **args)
        sidecar.episode = episode
        wait_for(lambda: any(e['kind'] == 'started' for e in sidecar.live(episode)))
        sidecar.call('episodeInput', episodeId=episode, command='stopEpisode', reason='profile isolation')
        assert sidecar.wait(episode)['result'].get('engine', 'python') == 'python'
    finally:
        sidecar.close()
