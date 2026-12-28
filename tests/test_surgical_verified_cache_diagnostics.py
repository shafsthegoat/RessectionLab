"""Verified cache: stable fingerprint during episodes, explicit miss reasons, prefixes, fail-fast, provisional and live capture."""
import ast
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

from scripts.generated_glioma_walkthrough_case import build_glioma_case
from resectionlab import surgical_brain_shift as shift, surgical_verified_cache as vc
from resectionlab import surgical_vessel_bleeding as vb
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def scene():
    _, base, _ = build_glioma_case()
    properties = {**base.properties, 'brainShiftV1': shift.default_property(base, settlingSeconds=1.0, settlingSteps=2),
                  vb.PROPERTY: vb.declare(base.labels, base.regions, base.affine)}
    return propagate_original_target_memberships(base, SurgicalScene(
        base.labels, base.affine, base.regions, base.source, properties))


def inspect(duration=.2):
    return {'slot': 'left', 'operation': 'inspect', 'duration': duration}


def episode(scene, count=3):
    engine = SurgicalEngine(scene)
    for n in range(count):
        assert engine.step(inspect(.2 + .1 * n))['status'] == 'accepted'
    return engine


def test_no_fingerprinted_module_keeps_a_runtime_mutated_uppercase_container():
    """A memo named like a constant is hashed as one and silently blocks every publication."""
    mutators = {'append', 'extend', 'update', 'pop', 'popitem', 'clear', 'setdefault', 'add', 'discard',
                'remove', 'insert', 'move_to_end'}
    offenders = []
    for name in vc._MODULES:
        path = ROOT / 'src' / 'resectionlab' / (name + '.py')
        tree = ast.parse(path.read_text())
        names = {t.id for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
                 for t in (node.targets if isinstance(node, ast.Assign) else [node.target])
                 if isinstance(t, ast.Name) and t.id.isupper()}
        for function in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            for n in ast.walk(function):
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                        and n.func.value.id in names and n.func.attr in mutators):
                    offenders.append((name, n.func.value.id))
                targets = n.targets if isinstance(n, (ast.Assign, ast.Delete)) else [n.target] if isinstance(n, ast.AugAssign) else []
                offenders += [(name, t.value.id) for t in targets
                              if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id in names]
    # WeakKeyDictionary registries are not hashed as constants; JSON containers are.
    assert sorted(set(offenders)) == [('surgical_rl_protection', '_GEOMETRY'), ('surgical_rl_protection', '_INDEXES')]
    import weakref
    from resectionlab import surgical_rl_protection as protection
    assert isinstance(protection._GEOMETRY, weakref.WeakKeyDictionary)


def test_fingerprint_is_unchanged_by_shift_lining_and_bleeding_and_a_replay_publishes(scene, tmp_path):
    before = vc.implementation_fingerprint()
    engine = SurgicalEngine(scene)
    bodies = engine.state['operativeExposureV1']['bodies']
    bone = scene.properties['operativeExposureV1']['bodies']['bone']
    bodies['scalp'].update(angleRad=math.pi / 2, status='supported')
    bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
    bodies['dura'].update(angleRad=math.pi / 2, status='supported')
    assert engine.step(inspect(1.5))['status'] == 'accepted' and engine.state['brainShiftV1']['level'] == 2
    shift.active_map(engine)  # The memo that used to be hashed as a constant.
    from resectionlab import surgical_cavity_lining as lining, surgical_field_pools as pools
    lining._reach_memo[('probe',)] = frozenset()
    pools._view_memo[('probe',)] = {}
    assert vc.implementation_fingerprint() == before
    cache = vc.VerifiedSurgicalCache(tmp_path / 'verified')
    record = episode(scene).snapshot()
    SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache)
    assert cache.publications == 1 and cache.last_skip is None
    assert SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache).state_id == record['stateId']
    assert cache.hits == 1 and cache.last_miss is None and cache.last_hit['match'] == 'exact'


def test_a_runtime_mutated_constant_is_named_and_told_apart_from_a_code_change(scene, tmp_path, monkeypatch):
    cache = vc.VerifiedSurgicalCache(tmp_path / 'verified')
    engine = SurgicalEngine(scene)
    record = engine.snapshot()
    writer = cache._begin_replay(engine, record)
    writer.capture(engine)
    monkeypatch.setitem(vb.PARAMETERS, 'probe', 1)  # A covered module's uppercase container changes at runtime.
    writer.publish(engine, record)
    skip = cache.last_skip
    assert skip['reason'] == 'implementation-changed' and skip['kind'] == 'module-level container mutated at runtime'
    assert skip['runtimeContainerMutated'] == ['constant:resectionlab.surgical_vessel_bleeding:PARAMETERS']
    assert skip['codeChanged'] == [] and cache.publications == 0


def test_diagnose_names_exact_prefix_and_missing_entries_without_replay(scene, tmp_path):
    cache = vc.VerifiedSurgicalCache(tmp_path / 'verified')
    full = episode(scene, 3)
    record = full.snapshot()
    assert cache.diagnose(scene.identity, record) == {'status': 'miss', 'reason': 'no-cache',
                                                      'directory': str(cache.directory)}
    SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache)
    assert cache.diagnose(scene.identity, record)['match'] == 'exact'
    prefix = episode(scene, 2).snapshot()
    found = cache.diagnose(scene.identity, prefix)
    assert found['status'] == 'hit' and found['match'] == 'prefix' and found['position'] == 2
    restored = SurgicalEngine.restore(scene, prefix, use_cache=True, verified_cache=cache)
    assert restored.state_id == prefix['stateId'] and cache.last_hit['match'] == 'prefix'
    other = SurgicalEngine(scene)
    other.step(inspect(.7))
    assert cache.diagnose(scene.identity, other.snapshot())['reason'] == 'no-entry'
    tampered = json.loads(json.dumps(prefix))
    tampered['checkpoint']['state']['fluidAddedMm3'] = 9.
    assert SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache) is not None
    with pytest.raises(ValueError):
        SurgicalEngine.restore(scene, tampered, use_cache=True, verified_cache=cache)
    assert cache.entries()[0]['positions'] == 3


def test_fail_fast_refuses_a_cold_replay_with_the_reason(scene, tmp_path, monkeypatch):
    cache = vc.VerifiedSurgicalCache(tmp_path / 'verified')
    record = episode(scene, 1).snapshot()
    with pytest.raises(ValueError, match='CACHE_MISS') as refused:
        SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache, require_warm=True)
    assert json.loads(str(refused.value).split('CACHE_MISS: ', 1)[1])['reason'] == 'no-entry'
    monkeypatch.setenv('RESSECTIONLAB_REQUIRE_WARM_OPEN', '1')
    with pytest.raises(ValueError, match='CACHE_MISS'):
        SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache)
    monkeypatch.setenv('RESSECTIONLAB_ALLOW_COLD_REPLAY', '1')
    assert SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache).state_id == record['stateId']
    monkeypatch.delenv('RESSECTIONLAB_ALLOW_COLD_REPLAY')
    assert SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache).state_id == record['stateId']


def test_provisional_restore_is_labelled_never_published_and_upgraded_only_by_replay(scene, tmp_path, monkeypatch):
    cache = vc.VerifiedSurgicalCache(tmp_path / 'verified')
    record = episode(scene, 2).snapshot()
    SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache)
    real = vc.implementation_fingerprint()
    changed = dict(vc.last_components())
    name = next(k for k in changed if k.startswith('code:resectionlab.surgical_effects:'))
    changed[name] = '0' * 64
    monkeypatch.setattr(vc, 'implementation_fingerprint', lambda: 'f' * 64)
    monkeypatch.setattr(vc, 'last_components', lambda: changed)
    missed = cache.restore(SurgicalEngine, scene, record)
    assert missed is None and cache.last_miss['reason'] == 'implementation-differs'
    assert cache.last_miss['codeChanged'] == ['resectionlab.surgical_effects']
    engine = cache.restore(SurgicalEngine, scene, record, provisional=True)
    label = engine.__dict__['_provisional']
    assert label['status'] == 'provisional: implementation changed since verification'
    assert engine.snapshot()['provisional']['codeChanged'] == ['resectionlab.surgical_effects']
    assert vc.publish_live(engine, engine.snapshot())['reason'] == 'provisional-state-never-published'
    monkeypatch.setattr(vc, 'implementation_fingerprint', lambda: real)
    replayed = SurgicalEngine.restore(scene, engine.snapshot(), use_cache=False)
    assert '_provisional' not in replayed.__dict__ and 'provisional' not in replayed.snapshot()


def test_live_capture_publishes_each_saved_checkpoint_for_a_warm_resume(scene, tmp_path):
    cache = vc.VerifiedSurgicalCache(tmp_path / 'verified')
    record = episode(scene, 2).snapshot()
    live = SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=cache, continue_capture=True)
    assert cache.publications == 1 and live.__dict__['_verified_writer'].verified_through == 2
    live.step(inspect(.4))
    clone = live.clone()
    clone.step(inspect(.9))  # A clone's steps are never captured.
    saved = live.snapshot()
    status = vc.publish_live(live, saved)
    assert status['published'] and status['positions'] == 3
    warm = SurgicalEngine.restore(scene, saved, use_cache=True, verified_cache=cache, require_warm=True,
                                  continue_capture=True)
    assert warm.state_id == saved['stateId'] and cache.last_hit['match'] == 'exact'
    pending = warm.__dict__['_verified_writer']
    assert pending.base is not None and not list(pending.directory.glob('part-*')), 'a warm open links nothing yet'
    warm.step(inspect(.5))
    again = warm.snapshot()
    assert vc.publish_live(warm, again)['published']
    summary = next(s for s in cache.summaries().values() if len(s['stateIds']) == 5)
    assert summary['provenance'] == {'provenance': 'canonical-replay-then-live-canonical-steps',
                                     'replayVerifiedThrough': 2}
    # A history whose states were never captured (edited outside a step) is refused with its reason.
    warm.state['elapsedSeconds'] += 1.  # Edited outside a step: its state was never captured.
    warm.step(inspect(.6))
    status = vc.publish_live(warm, warm.snapshot())
    assert not status['published'] and status['reason'] == 'live-capture-does-not-match-this-history'


def test_pending_capture_of_a_dead_process_is_swept(tmp_path):
    cache = vc.VerifiedSurgicalCache(tmp_path / 'verified')
    cache._key()
    pending = cache._pending()
    (pending / 'owner.pid').write_text('999999')
    cache._sweep_pending()
    assert not pending.exists()
    alive = cache._pending()
    cache._sweep_pending()
    assert alive.exists() and int((alive / 'owner.pid').read_text()) == os.getpid()
