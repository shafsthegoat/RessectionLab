"""Authenticated disposable cache never replaces independent native replay."""
import copy
import hashlib
from importlib.machinery import ModuleSpec
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_replay_cache import SurgicalReplayCache
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_verified_cache import VerifiedSurgicalCache, DISK_BUDGET_ENV


def scene():
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[3:5, 3:5, 3:5] = 1
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'fixture', 'material': 'tumor', 'target': True}],
                         {'kind': 'explicit-engineering-fixture'}, {})


def engine(count=4):
    result = SurgicalEngine(scene())
    for i in range(count):
        assert result.step({'slot': 'left', 'operation': 'inspect', 'duration': .1 + i / 100})['status'] == 'accepted'
    return result


def test_signed_state_roundtrip_preserves_actual_contact_iteration_order(tmp_path):
    labels = np.zeros((24, 24, 24), np.uint16)
    labels[10:12, 10:12, 10:13] = 1
    source = SurgicalScene(labels, np.eye(4),
        [{'id': 1, 'name': 'target', 'material': 'tumor', 'target': True}], {},
        {'attachments': [{'id': 'generated-soft-attachment', 'kind': 'soft',
                          'cells': list(map(int, np.flatnonzero(labels)))}]})
    full = SurgicalEngine(source)
    for action in [
        {'slot': 'left', 'operation': 'exchange', 'instrument': 'dissector', 'duration': .2},
        {'slot': 'left', 'operation': 'place', 'pose': {'position': [10., 10., 5.],
            'quaternion': [0., 0., 0., 1.]}, 'parameters': {'radiusMm': .6}, 'duration': .2},
        {'slot': 'left', 'operation': 'apply', 'pose': {'position': [10., 10., 12.],
            'quaternion': [0., 0., 0., 1.]}, 'duration': 1.2},
    ]:
        assert full.step(action)['status'] in ('accepted', 'partial')
    expected = list(full.state['contact'])
    assert len(expected) > 1 and expected != sorted(expected), 'Use genuine nonsorted public contact history'
    cache = VerifiedSurgicalCache(tmp_path / 'verified')
    SurgicalEngine.restore(source, full.snapshot(), use_cache=True, verified_cache=cache)
    restored = cache.restore(SurgicalEngine, source, full.snapshot(), include_history=True)[0]
    assert cache.hits == 1
    assert list(restored.state['contact']) == expected
    assert restored.view() == full.view()
    from resectionlab.surgical_frame_replay import SurgicalFrameCache
    frames = SurgicalFrameCache(directory=tmp_path / 'observed')
    replay = SurgicalReplayCache()
    token = frames.admit(full, full.snapshot(), replay, verified_history=full.history)
    _, _, info = frames.seek(full, token.snapshot, 2, 0, replay,
                            verified_history=token.history, admission=token)
    assert frames.store.publications == 1
    reopened = SurgicalFrameCache(directory=tmp_path / 'observed')
    observed, _, _ = reopened.seek(full, token.snapshot, 2, info['frameCount'] - 1,
                                 replay, verified_history=token.history, admission=token)
    assert list(observed.state['contact']) == expected
    assert observed.view() == full.view()


def test_only_complete_independent_replay_seals_and_cached_states_are_detached(tmp_path):
    full = engine()
    record = full.snapshot()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    assert SurgicalEngine.restore(full.scene, record, verified_cache=cache).snapshot() == record
    assert not cache.directory.exists(), 'default restoration remains independent'
    restored = SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert cache.publications == 1 and cache.hits == 0
    assert restored.snapshot() == record and restored.history == full.history
    assert (cache.directory.stat().st_mode & 0o777) == 0o700
    assert ((cache.directory / 'key').stat().st_mode & 0o777) == 0o600
    cached = SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert cache.hits == 1 and cached.snapshot() == record
    cached.state['observations'].append({'untrusted': True})
    cached.history[0]['stateAfter'] = 'untrusted'
    for position in range(len(full.actions) + 1):
        actual, timeline = cache.restore(SurgicalEngine, full.scene, record, position=position, include_history=True)
        reference = full.branch(position)
        assert actual.snapshot() == reference.snapshot()
        assert actual.history == reference.history and timeline == full.history
    owner = SurgicalReplayCache(verified_cache=cache)
    assert owner.seek(full, record, 2).snapshot() == full.branch(2).snapshot()
    cursor, timeline = owner.seek(full, record, 2, include_history=True)
    timeline[0]['stateAfter'] = 'caller-owned-timeline'
    assert cursor.history[0]['stateAfter'] == full.history[0]['stateAfter']
    assert cache.statistics['ownedMemoryCacheBytes'] == 0


def test_fresh_process_reads_only_matching_signed_implementation(tmp_path):
    full = engine()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    record = full.snapshot()
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    path = tmp_path / 'snapshot.json'
    path.write_text(json.dumps(record))
    script = '''
import json, sys, numpy as np
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_verified_cache import VerifiedSurgicalCache
labels=np.zeros((8,8,8),np.uint16);labels[3:5,3:5,3:5]=1
s=SurgicalScene(labels,np.eye(4),[{'id':1,'name':'fixture','material':'tumor','target':True}],{'kind':'explicit-engineering-fixture'},{})
r=json.load(open(sys.argv[1]));c=VerifiedSurgicalCache(sys.argv[2])
e=SurgicalEngine.restore(s,r,use_cache=True,verified_cache=c)
print(json.dumps({'stateId':e.state_id,'hits':c.hits,'publications':c.publications,'snapshotEqual':e.snapshot()==r}))
'''
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    out = subprocess.run([sys.executable, '-c', script, str(path), str(cache.directory)],
                         env=env, capture_output=True, text=True, check=True)
    result = json.loads(out.stdout)
    assert result == {'stateId': full.state_id, 'hits': 1, 'publications': 0, 'snapshotEqual': True}


@pytest.mark.parametrize('target', ['manifest.json.gz', 'manifest.mac', '2.json.gz'])
def test_tampered_cache_files_fall_back_to_full_verification(tmp_path, target):
    full = engine()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    record = full.snapshot()
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    entry = next(cache.directory.glob('entry-*'))
    path = entry / target
    data = bytearray(path.read_bytes()); data[len(data) // 2] ^= 1; path.write_bytes(data)
    position = 2 if target == '2.json.gz' else len(full.actions)
    assert cache.restore(SurgicalEngine, full.scene, record, position=position) is None
    restored = SurgicalEngine.restore(full.scene, record, use_cache=True, force_verify=True, verified_cache=cache)
    assert restored.snapshot() == record and cache.publications == 2


@pytest.mark.parametrize('field', ['checkpoint', 'action'])
def test_native_tampering_is_not_admitted_or_sealed(tmp_path, field):
    full = engine()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    record = full.snapshot()
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    corrupt = copy.deepcopy(record)
    if field == 'checkpoint':
        corrupt['checkpoint']['state']['fluidAddedMm3'] = 999
    else:
        corrupt['actions'][0]['duration'] = .9
    with pytest.raises(ValueError, match='Checkpoint|identity'):
        SurgicalEngine.restore(full.scene, corrupt, use_cache=True, verified_cache=cache)
    assert cache.publications == 1
    assert not list(cache.directory.glob('.pending-*'))


def test_source_mutation_cannot_reuse_a_signed_entry(tmp_path):
    full = engine()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    record = full.snapshot()
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    full.scene.properties['changed'] = True
    with pytest.raises(ValueError, match='Source scene changed'):
        SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert cache.hits == 0


def test_insecure_key_permissions_disable_cache_admission(tmp_path):
    full = engine()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    record = full.snapshot()
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    (cache.directory / 'key').chmod(0o644)
    result = SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert result.snapshot() == record
    assert cache.hits == 0 and cache.publications == 1


def test_runtime_changes_and_force_verify_do_not_skip_public_replay(tmp_path, monkeypatch):
    full = engine()
    record = full.snapshot()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert SurgicalEngine.restore(full.scene, record, use_cache=True, force_verify=True, verified_cache=cache).snapshot() == record
    assert cache.publications == 2 and cache.hits == 0
    original = SurgicalEngine.step
    calls = []
    def changed(self, action, **kwargs):
        calls.append(action)
        return original(self, action, **kwargs)
    monkeypatch.setattr(SurgicalEngine, 'step', changed)
    restored = SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert restored.snapshot() == record and len(calls) == len(full.actions)
    assert cache.hits == 0 and cache.publications == 2


@pytest.mark.parametrize(('name', 'function'), [
    ('surgical_continuum', 'tick'),
    ('surgical_vascular_graph', 'tick'),
    ('surgical_tissue_mechanics_v3', 'tick'),
    ('surgical_fluid_hydrostatic', 'tick'),
    ('surgical_pial_boundary', 'refine_contacts'),
    ('surgical_frazier_contact', 'refine_working'),
    ('surgical_passive_contact', 'project'),
    ('surgical_cusa_inactive_contact', 'effect_only_receivers'),
])
def test_opt_in_physics_runtime_replacement_disables_cache_admission(name, function, monkeypatch):
    import importlib
    from resectionlab.surgical_verified_cache import implementation_fingerprint
    module = importlib.import_module('resectionlab.' + name)
    assert implementation_fingerprint() is not None
    monkeypatch.setattr(module, function, lambda *args, **kwargs: None)
    assert implementation_fingerprint() is None


def test_fingerprint_binds_live_revision4_code_independently_of_warm_physics_caches(monkeypatch):
    from resectionlab import surgical_tissue_mechanics_v4 as mechanics, surgical_verified_cache as verified
    from resectionlab import surgical_material_boundary as boundary, surgical_removal_field as removal
    from registered_cortex_coupon import registered_cortex

    baseline = verified.implementation_fingerprint()
    assert baseline is not None
    components = verified.last_components()
    for module, function in [('surgical_tissue_mechanics_v4', 'tick'), ('surgical_mechanics_coupling', 'commit'),
                             ('surgical_embedded_vessels', 'mechanics_block'), ('surgical_membranes', 'mechanics_block'),
                             ('surgical_material_boundary', 'refine_contacts'), ('surgical_cusa_flat_tip', 'cylinder_gap'),
                             ('surgical_contact_native', 'cylinder_gap')]:
        assert f'code:resectionlab.{module}:{function}' in components

    mechanics.surface_green(.496)
    host, label = registered_cortex()
    engine = SurgicalEngine(host)
    declaration = {**removal.default_declaration(removal.REVISION_2), 'materialBoundary': boundary.LAW_2}
    assert engine.step({'slot': 'right', 'operation': 'configure', 'removalField': declaration})['status'] == 'accepted'
    boundary.table(engine).info([int(np.flatnonzero(host.labels.ravel() == label)[0])])
    assert verified.implementation_fingerprint() == baseline

    # An older function body in a long-running process keeps the same module and on-disk source.
    def older_force(e_star, radius, depth):
        return e_star * radius * depth

    monkeypatch.setattr(mechanics.hertz_force, '__code__', older_force.__code__)
    changed = verified.implementation_fingerprint()
    assert changed is not None and changed != baseline
    difference = verified.classify_change(components, verified.last_components())
    assert difference['codeChanged'] == ['code:resectionlab.surgical_tissue_mechanics_v4:hertz_force']


def test_fluid_constants_and_reference_selection_bind_the_fingerprint(monkeypatch):
    from resectionlab import reference_paths, surgical_fluid_hydrostatic as fluid
    from resectionlab import surgical_verified_cache as verified

    first = verified.implementation_fingerprint()
    assert first is not None
    before = verified.last_components()
    with monkeypatch.context() as change:
        change.setattr(fluid, 'SETTLING_TIME_SECONDS', fluid.SETTLING_TIME_SECONDS * 2)
        second = verified.implementation_fingerprint()
        assert second is not None and second != first
        settling = 'constant:resectionlab.surgical_fluid_hydrostatic:SETTLING_TIME_SECONDS'
        assert verified.last_components()[settling] != before[settling]

    selection = reference_paths.REFERENCE_PATHS ^ {'fluid-relax'}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', selection)
    third = verified.implementation_fingerprint()
    assert third is not None and third != first
    reference = 'constant:resectionlab.reference_paths:REFERENCE_PATHS'
    assert verified.last_components()[reference] != before[reference]


def test_world_reference_mode_and_hex_constants_change_fingerprint(monkeypatch):
    from resectionlab import reference_paths, surgical_contact_native as contact, surgical_tissue_mechanics_v3 as mechanics
    from resectionlab import surgical_verified_cache as verified, surgical_world_state as world

    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({contact.REFERENCE}))
    monkeypatch.setattr(world, '_native_selection', (None, None, None, None, None, None))
    assert world.strict_live_identity() == {'mode': 'reference', 'selection': 'unavailable'}
    first = verified.implementation_fingerprint()
    assert first is not None
    before = verified.last_components()
    assert {'dependency:numpy.linalg._umath_linalg', 'dependency:scipy.sparse._sparsetools',
            'dependency:scipy.sparse.csgraph._traversal',
            'dependency:scipy.sparse.linalg._dsolve._superlu'} <= before.keys()

    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({world.NATIVE, contact.REFERENCE}))
    assert world.strict_live_identity() == {'mode': 'reference', 'selection': 'explicit'}
    second = verified.implementation_fingerprint()
    assert second is not None and first != second
    assert verified.last_components()['optional-world-native'] != before['optional-world-native']

    monkeypatch.setattr(mechanics, 'CORNERS', mechanics.CORNERS + 1)
    third = verified.implementation_fingerprint()
    assert third is not None and third != second
    assert verified.last_components()['constant:resectionlab.surgical_tissue_mechanics_v3:CORNERS'] != before[
        'constant:resectionlab.surgical_tissue_mechanics_v3:CORNERS']


@pytest.mark.parametrize('has_priority_flood', [False, True])
def test_world_native_fingerprint_rejects_replacement_after_loading(tmp_path, monkeypatch, has_priority_flood):
    from resectionlab import build_world_native as recipe, reference_paths, surgical_contact_native as contact
    from resectionlab import surgical_world_state as world

    name = 'resectionlab._world_cpp'
    binary = tmp_path / '_world_cpp.test.so'
    binary.write_bytes(b'initial build')
    source = tmp_path / recipe.SOURCE
    source.write_bytes(b'world source')

    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    receipt = binary.with_name('_world_cpp.build.json')
    receipt.write_text(json.dumps({'schema': recipe.SCHEMA, 'module': name, 'flags': list(recipe.FLAGS),
                                   'binaryName': binary.name, 'binarySha256': digest(binary),
                                   'sourceSha256': digest(source), 'recipeSha256': digest(Path(recipe.__file__))}))
    module = ModuleType(name)
    module.__spec__ = ModuleSpec(name, None, origin=str(binary))
    module.field_laws = lambda: None
    module.point_triangles = lambda: None
    if has_priority_flood:
        module.priority_flood = lambda: None

    def load(module_name):
        monkeypatch.setitem(sys.modules, module_name, module)
        return module

    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({contact.REFERENCE}))
    monkeypatch.setattr(world, '_native_selection', None)
    monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(world, 'find_spec', lambda unused: None)
    assert world.native_module() is None
    assert world.strict_live_identity() == {'mode': 'reference', 'selection': 'unavailable'}
    monkeypatch.setattr(world, '_native_selection', None)
    monkeypatch.setattr(world, 'find_spec', lambda unused: module.__spec__)
    monkeypatch.setattr(world, 'import_module', load)
    assert world.native_module() is module
    identity = world.strict_live_identity()
    assert identity['binarySha256'] == digest(binary)
    assert identity['priorityFlood'] == ('native' if has_priority_flood else 'reference')
    assert identity['pointTriangles'] == 'native'

    with monkeypatch.context() as change:
        change.setattr(module, 'priority_flood', lambda: None, raising=False)
        with pytest.raises(ValueError, match='priority-flood entry point changed since load'):
            world.strict_live_identity()
        change.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({world.PRIORITY_FLOOD}))
        assert world.strict_live_identity()['priorityFlood'] == 'reference'

    with monkeypatch.context() as change:
        change.setattr(module, 'point_triangles', lambda: None)
        with pytest.raises(ValueError, match='point-triangle entry point changed since load'):
            world.strict_live_identity()
        change.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({world.POINT_TRIANGLES}))
        assert world.strict_live_identity()['pointTriangles'] == 'reference'

    binary.write_bytes(b'rebuilt code!')
    with pytest.raises(ValueError, match='changed since load'):
        world.strict_live_identity()


def test_cancellation_never_publishes_a_partial_seal_and_cache_hits_still_check(tmp_path):
    full = engine()
    record = full.snapshot()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    checks = 0
    failure = ValueError('cancelled canonical replay')
    def check():
        nonlocal checks
        checks += 1
        if checks == 12:
            raise failure
    with pytest.raises(ValueError) as caught:
        SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache, check=check)
    assert caught.value is failure
    assert cache.publications == 0 and not list(cache.directory.glob('entry-*'))
    assert not list(cache.directory.glob('.pending-*'))
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    def cancelled():
        raise InterruptedError('cancelled cached read')
    with pytest.raises(InterruptedError):
        SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache, check=cancelled)


def test_disk_budget_is_bounded_and_oversized_admission_retains_normal_replay(tmp_path):
    cache = VerifiedSurgicalCache(tmp_path / 'tiny', max_disk_bytes=100)
    full = engine()
    assert SurgicalEngine.restore(full.scene, full.snapshot(), use_cache=True, verified_cache=cache).state_id == full.state_id
    assert cache.publications == 0 and cache.statistics['diskBytes'] <= 100
    bounded = VerifiedSurgicalCache(tmp_path / 'bounded', max_disk_bytes=6000)
    for count in range(2, 9):
        full = engine(count)
        assert SurgicalEngine.restore(full.scene, full.snapshot(), use_cache=True, verified_cache=bounded).state_id == full.state_id
        assert bounded.statistics['diskBytes'] <= bounded.max_disk_bytes
    assert bounded.statistics['ownedMemoryCacheBytes'] == 0


def test_canonical_disk_policy_is_opt_in_and_independent_of_file_limit(tmp_path,monkeypatch):
    monkeypatch.delenv(DISK_BUDGET_ENV,raising=False)
    default=VerifiedSurgicalCache(tmp_path)
    assert default.max_disk_bytes==default.max_file_bytes==512*1024**2
    monkeypatch.setenv(DISK_BUDGET_ENV,str(8*1024**3))
    expanded=VerifiedSurgicalCache(tmp_path)
    assert expanded.max_disk_bytes==8*1024**3
    assert expanded.max_file_bytes==expanded.statistics['maxFileBytes']==512*1024**2
    assert expanded.statistics['maxTransientJsonBytes']==128*1024**2
    assert expanded.statistics['ownedMemoryCacheBytes']==0
    explicit=VerifiedSurgicalCache(tmp_path,max_disk_bytes=4096)
    assert explicit.max_disk_bytes==explicit.max_file_bytes==4096
    for invalid in (0,-1,8*1024**3+1,True,1.5):
        with pytest.raises(ValueError): VerifiedSurgicalCache(tmp_path,max_disk_bytes=invalid)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('value',['invalid','0','-1',str(8*1024**3+1),'1.5'])
def test_invalid_canonical_budget_environment_fails_early_unless_overridden(tmp_path,monkeypatch,value):
    monkeypatch.setenv(DISK_BUDGET_ENV,value)
    with pytest.raises(ValueError,match=DISK_BUDGET_ENV): VerifiedSurgicalCache(tmp_path)
    assert VerifiedSurgicalCache(tmp_path,max_disk_bytes=4096).max_disk_bytes==4096
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('target',['manifest','descriptor','part'])
def test_expanded_disk_budget_rejects_oversized_files_before_read(tmp_path,monkeypatch,target):
    from resectionlab.surgical_verified_cache import _decode
    full=engine(2); record=full.snapshot()
    cache=VerifiedSurgicalCache(tmp_path,max_disk_bytes=8*1024**3)
    SurgicalEngine.restore(full.scene,record,use_cache=True,verified_cache=cache)
    assert cache.publications==1
    entry=next(tmp_path.glob('entry-*'))
    descriptor=entry/'1.json.gz'
    part=entry/_decode(descriptor.read_bytes())['fields']['slots']['file']
    path={'manifest':entry/'manifest.json.gz','descriptor':descriptor,'part':part}[target]
    with path.open('wb') as stream: stream.truncate(cache.max_file_bytes+1)
    original_fdopen=os.fdopen
    reads=[]

    class CheckedStream:
        def __init__(self,stream): self.stream=stream
        def __enter__(self): return self
        def __exit__(self,*args): return self.stream.__exit__(*args)
        def __getattr__(self,name): return getattr(self.stream,name)
        def read(self,*args):
            size=os.fstat(self.stream.fileno()).st_size
            assert size<=cache.max_file_bytes, 'Oversized cache file reached stream.read'
            reads.append(size)
            return self.stream.read(*args)

    monkeypatch.setattr(os,'fdopen',lambda *args,**kwargs:CheckedStream(original_fdopen(*args,**kwargs)))
    assert cache.restore(SurgicalEngine,full.scene,record,position=1) is None
    assert cache.hits==0 and reads
    if target=='manifest': assert reads==[32]


def test_content_addressed_field_tampering_and_missing_fields_refuse_admission(tmp_path):
    from resectionlab.surgical_verified_cache import _decode
    full = engine()
    record = full.snapshot()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    entry = next(cache.directory.glob('entry-*'))
    descriptor = _decode((entry / '2.json.gz').read_bytes())
    part = entry / descriptor['fields']['slots']['file']
    original = part.read_bytes()
    altered = bytearray(original); altered[len(altered) // 2] ^= 1
    part.write_bytes(altered)
    assert cache.restore(SurgicalEngine, full.scene, record, position=2) is None
    part.write_bytes(original)
    assert cache.restore(SurgicalEngine, full.scene, record, position=2).snapshot() == full.branch(2).snapshot()
    part.unlink()
    assert cache.restore(SurgicalEngine, full.scene, record, position=2) is None


def test_real_repeated_bone_topology_is_stored_once_and_all_positions_remain_exact(tmp_path):
    from resectionlab.surgical_verified_cache import _decode, _encode
    labels = np.zeros((32, 32, 32), np.uint16)
    labels[4:28, 4:28, 8:24] = 1
    source = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'bone', 'material': 'bone'}],
                           {'kind': 'explicit-topology-storage-fixture'}, {})
    full = SurgicalEngine(source)
    snapshots = [full.snapshot()]
    flat_bytes = len(_encode(full.state))
    actions = [
        {'operation': 'exchange', 'instrument': 'craniotome'},
        {'operation': 'place', 'pose': {'position': [16., 16., 4.], 'quaternion': [0., 0., 0., 1.]}},
        {'operation': 'apply', 'pose': {'position': [16., 16., 7.], 'quaternion': [0., 0., 0., 1.]}},
        *[{'operation': 'inspect', 'duration': .01} for _ in range(12)],
    ]
    for action in actions:
        assert full.step({'slot': 'left', 'duration': .2, **action})['status'] in ('accepted', 'partial')
        snapshots.append(full.snapshot())
        flat_bytes += len(_encode(full.state))
    assert len(full.state['flapComponents'][0]['cells']) > 9000
    record = full.snapshot()
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    SurgicalEngine.restore(source, record, use_cache=True, verified_cache=cache)
    assert cache.publications == 1
    entry = next(cache.directory.glob('entry-*'))
    topology_files = set()
    for position in range(len(actions) + 1):
        actual = cache.restore(SurgicalEngine, source, record, position=position)
        assert actual.snapshot() == snapshots[position]
        if position >= 3:
            descriptor = _decode((entry / f'{position}.json.gz').read_bytes())
            topology_files.add(descriptor['fields']['flapComponents']['file'])
    assert len(topology_files) == 1
    assert cache.statistics['diskBytes'] < flat_bytes / 2
    assert cache.statistics['ownedMemoryCacheBytes'] == 0


@pytest.mark.parametrize('material,tool,operations', [
    ('bone', 'cranial_drill', [('apply', [8., 8., 10.], .3)]),
    ('vessel', 'micro_scissors', [('apply', [8., 8., 7.], 1.), ('inspect', None, .4)]),
    ('soft_tissue', 'brain_retractor', [('hold', [8., 8., 7.], .2), ('move', [8.4, 8., 7.], .4), ('release', None, .01)]),
])
def test_signed_v2_state_continues_with_identical_physics_after_reconstruction(tmp_path, material, tool, operations):
    from resectionlab.surgical_physics_v2 import default_profile
    labels = np.zeros((24, 24, 20), np.uint16)
    if material == 'soft_tissue':
        labels[6:11, 6:11, 8] = 1
    else:
        labels[8, 7:10, 8] = 1
    source = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'fixture', 'material': material}], {},
                           {'tissuePhysicsV2': default_profile()})
    full = SurgicalEngine(source)
    actions = [{'slot': 'left', 'operation': 'exchange', 'instrument': tool, 'duration': .2},
               {'slot': 'left', 'operation': 'place', 'duration': .2,
                'pose': {'position': [8., 8., 4.], 'quaternion': [0., 0., 0., 1.]},
                'parameters': {'radiusMm': 1.5, 'jawOpeningMm': 0.}}]
    for operation, point, duration in operations:
        actions.append({'slot': 'left', 'operation': operation, 'duration': duration,
                        **({'pose': {'position': point, 'quaternion': [0., 0., 0., 1.]}} if point else {}),
                        **({'parameters': {'rpm': 1000., 'forceN': .1, 'duty': 1.}} if material == 'bone' else {})})
    for action in actions:
        assert full.step(action)['status'] in ('accepted', 'partial')
    record = full.snapshot()
    cache = VerifiedSurgicalCache(tmp_path / material)
    SurgicalEngine.restore(source, record, use_cache=True, verified_cache=cache)
    cached = SurgicalEngine.restore(source, record, use_cache=True, verified_cache=cache)
    assert cache.hits == 1 and cached.snapshot() == record
    reference = full.clone()
    next_action = {'slot': 'right', 'operation': 'inspect', 'duration': .3}
    assert cached.step(next_action) == reference.step(next_action)
    assert cached.snapshot() == reference.snapshot()


def test_long_capture_recounts_the_cache_tree_in_windows_not_per_file(tmp_path):
    """Per-file recounts made a 1,500-action capture quadratic in its own part files."""
    full = engine(300)
    record = full.snapshot()
    counted = []
    class Counting(VerifiedSurgicalCache):
        # A subclass outside the fingerprinted module keeps cache admission enabled.
        def _bytes(self):
            counted.append(1)
            return super()._bytes()
    cache = Counting(tmp_path / 'cache')
    restored = SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert restored.snapshot() == record and cache.publications == 1
    entry = next(cache.directory.glob('entry-*'))
    files = len(list(entry.iterdir()))
    assert files > 300 and len(counted) <= 3 * (files // 128 + 2), (files, len(counted))
    # The disk budget still holds: a budget below one complete entry publishes nothing.
    small = VerifiedSurgicalCache(tmp_path / 'small', max_disk_bytes=cache.statistics['diskBytes'] // 2)
    assert SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=small).state_id == full.state_id
    assert small.publications == 0 and small.statistics['diskBytes'] <= small.max_disk_bytes
    hit = SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    assert cache.hits == 1 and hit.snapshot() == record


def test_replay_progress_reports_every_action_without_changing_verification(tmp_path):
    full = engine(6)
    record = full.snapshot()
    seen = []
    restored = SurgicalEngine.restore(full.scene, record, progress=lambda done, total: seen.append((done, total)))
    assert restored.snapshot() == record
    assert seen == [(index, 6) for index in range(7)]
    branched = []
    assert full.branch(4, progress=lambda done, total: branched.append((done, total))).state_id == full.branch(4).state_id
    assert branched == [(index, 4) for index in range(4)]
    cache = VerifiedSurgicalCache(tmp_path / 'cache')
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache)
    hit = []
    SurgicalEngine.restore(full.scene, record, use_cache=True, verified_cache=cache, progress=lambda *a: hit.append(a))
    assert cache.hits == 1 and hit == [], 'a signed hit replays nothing and reports no replay'


def test_oversized_archive_admits_its_verified_endpoint_without_a_second_replay(monkeypatch):
    full = engine(5)
    record = full.snapshot()
    owner = SurgicalReplayCache(max_bytes=1)
    calls = []
    original = SurgicalEngine.step
    def counted(self, action, **kwargs):
        calls.append(action)
        return original(self, action, **kwargs)
    monkeypatch.setattr(SurgicalEngine, 'step', counted)
    admitted = SurgicalEngine.restore(full.scene, record)
    assert len(calls) == 5
    seen = []
    endpoint, timeline = owner.seek(admitted, record, 5, include_history=True,
                                    progress=lambda *value: seen.append(value))
    assert len(calls) == 5 and seen == [], 'the endpoint was not replayed a second time'
    assert endpoint.snapshot() == record and timeline == full.history and endpoint.history == full.history
    assert endpoint.state is not admitted.state and endpoint.history is not admitted.history
    endpoint.state['observations'].append({'detached': True})
    timeline[0]['stateAfter'] = 'caller-owned'
    assert admitted.state_id == full.state_id and admitted.history == full.history
    # Earlier positions of an oversized archive still replay from the intact start.
    earlier = owner.seek(admitted, record, 3, progress=lambda *value: seen.append(value))
    assert len(calls) == 8 and earlier.state_id == full.branch(3).state_id
    assert seen == [(0, 3), (1, 3), (2, 3)]


def test_verified_cache_bytes_counts_regular_inodes_once(tmp_path, monkeypatch):
    directory = tmp_path / 'cache'
    cache = VerifiedSurgicalCache(directory)
    assert cache._bytes() == 0
    nested = directory / 'nested'
    nested.mkdir(parents=True)
    assert cache._bytes() == 0
    shared = directory / 'shared'
    shared.write_bytes(b'shared')
    (nested / 'shared').hardlink_to(shared)
    (nested / 'unique').write_bytes(b'12')
    (nested / 'file-link').symlink_to(shared)
    other = directory / 'other'
    other.mkdir()
    (nested / 'dir-link').symlink_to(other, target_is_directory=True)
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'unrelated').write_bytes(b'external data')
    (nested / 'outside-link').symlink_to(outside, target_is_directory=True)
    (nested / 'dangling-link').symlink_to(tmp_path / 'missing')
    if hasattr(os, 'mkfifo'):
        os.mkfifo(nested / 'special')
    for selection in (frozenset(), frozenset({'verified-cache-byte-scan'})):
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', selection)
        assert cache._bytes() == 8
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    monkeypatch.delattr(os, 'fwalk', raising=False)
    assert cache._bytes() == 8


@pytest.mark.skipif(not hasattr(os, 'fwalk'), reason='descriptor-based walk unavailable')
def test_verified_cache_bytes_skips_swapped_directory_and_missing_file(tmp_path, monkeypatch):
    directory = tmp_path / 'cache'
    child = directory / 'child'
    child.mkdir(parents=True)
    (child / 'inside').write_bytes(b'old contents')
    (directory / 'surviving').write_bytes(b'123')
    missing = directory / 'missing'
    missing.write_bytes(b'gone')
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'unrelated').write_bytes(b'external data')
    moved = tmp_path / 'moved'
    walk = os.fwalk

    def replace_after_listing(*args, **kwargs):
        files = walk(*args, **kwargs)
        root = next(files)
        child.rename(moved)
        child.symlink_to(outside)
        missing.unlink()
        try:
            yield root
            yield from files
        finally:
            child.unlink()
            moved.rename(child)

    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    with monkeypatch.context() as patch:
        patch.setattr(os, 'fwalk', replace_after_listing)
        assert VerifiedSurgicalCache(directory)._bytes() == 3
    assert (child / 'inside').read_bytes() == b'old contents'
