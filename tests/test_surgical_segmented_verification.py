"""Segmented, resumable verification seals only a trajectory whose every segment and seam is proven."""
import copy
import gzip
import json

import numpy as np
import pytest

from resectionlab import surgical_segmented_verification as sv
from resectionlab import surgical_verified_cache as vc
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_verified_cache import VerifiedSurgicalCache

COUNT = 9
FACTORY = {'factory': 'tests.test_surgical_segmented_verification:fixture_scene'}


def fixture_scene():
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[3:5, 3:5, 3:5] = 1
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'fixture', 'material': 'tumor', 'target': True}],
                         {'kind': 'explicit-engineering-fixture'}, {})


def recording(count=COUNT):
    engine = SurgicalEngine(fixture_scene())
    for i in range(count):
        assert engine.step({'slot': 'left' if i % 2 else 'right', 'operation': 'inspect',
                            'duration': .1 + i / 100})['status'] == 'accepted'
    record = engine.snapshot()
    receipt = {'parent': {'position': 0, 'stateId': engine.history[0]['stateBefore']},
               'actions': [{'index': i + 1, 'wallMs': 10. + i, **{k: row[k] for k in sv.RECEIPT_SEED_FIELDS}}
                           for i, row in enumerate(engine.history)]}
    return engine, record, receipt


def run(record, receipt, cache, **options):
    options.setdefault('processes', False)
    options.setdefault('scene', fixture_scene() if not options['processes'] else FACTORY)
    return sv.verify(record, receipt=receipt, cache_directory=cache, log=lambda *a: None, **options)


def sealed_entry(cache_dir, record):
    cache = VerifiedSurgicalCache(cache_dir)
    restored = cache.restore(SurgicalEngine, fixture_scene(), record, include_history=True)
    assert restored is not None, cache.last_miss
    return restored


def test_sequential_seal_matches_the_canonical_restore_entry(tmp_path):
    engine, record, receipt = recording()
    proof = run(record, receipt, tmp_path / 'mine', allow_cold=True, seal_every=4)
    assert proof['verified'], proof['problems']
    SurgicalEngine.restore(engine.scene, record, use_cache=True, verified_cache=VerifiedSurgicalCache(tmp_path / 'canon'))
    mine, mine_history = sealed_entry(tmp_path / 'mine', record)
    canon, canon_history = sealed_entry(tmp_path / 'canon', record)
    assert mine.state == canon.state and mine_history == canon_history == engine.history
    ours = VerifiedSurgicalCache(tmp_path / 'mine').summaries()
    theirs = VerifiedSurgicalCache(tmp_path / 'canon').summaries()
    assert len(ours) == 1, 'partial heads are removed once the whole record is sealed'
    assert [s['stateIds'] for s in ours.values()] == [s['stateIds'] for s in theirs.values()]
    assert list(ours.values())[0]['provenance']['proofSha256']
    assert (tmp_path / 'mine' / f'proof-{list(ours)[0]}.json').exists()


def test_identical_rev4_action_chains_with_distinct_historical_ids_share_a_cache(tmp_path):
    from tests.test_surgical_tissue_mechanics_v4 import declare4, scene
    head_scene = scene()
    original = SurgicalEngine(head_scene)
    inspect = {'slot': 'left', 'operation': 'inspect', 'duration': .1}
    assert original.step(inspect)['status'] == 'accepted'
    assert declare4(original)['status'] == 'accepted'
    for _ in range(3):
        assert original.step(inspect)['status'] == 'accepted'
    record = original.snapshot()
    stored = SurgicalEngine(head_scene)
    for action in record['actions']:
        assert stored._step_recorded(action, stored_surface_green=True)['status'] == 'accepted'
    calibrated = stored.snapshot()
    assert calibrated['actions'] == record['actions'] and calibrated['stateId'] != record['stateId']

    cache = VerifiedSurgicalCache(tmp_path)
    bad = {'actions': [{'index': 4, 'stateAfter': 'sha256:' + '0' * 64}]}
    partial = run(record, bad, tmp_path, scene=head_scene, allow_cold=True, seal_every=3)
    assert not partial['verified'] and partial['sealedHead']['position'] == 3
    other = run(calibrated, None, tmp_path, scene=head_scene, seal_every=2)
    assert other['verified'] and other['resumedFrom']['position'] == 1
    # The other format's intermediate and final seals both leave our longer partial intact.
    resumed = run(record, {'actions': [{'index': 3, 'stateAfter': original.history[2]['stateAfter']}]},
                  tmp_path, scene=head_scene)
    assert resumed['verified'] and resumed['resumedFrom']['position'] == 3
    for saved in (record, calibrated):
        warm = cache.restore(SurgicalEngine, head_scene, saved)
        assert warm is not None and warm.state_id == saved['stateId']


def test_segments_from_snapshots_seal_in_parallel_processes_and_reopen_warm(tmp_path):
    _, record, receipt = recording()
    first = run(record, receipt, tmp_path / 'a', allow_cold=True, snapshot_directory=tmp_path / 'snaps', snapshot_every=2)
    assert first['verified'], first['problems']
    snapshots = sorted((tmp_path / 'snaps').rglob('*.json.gz'))
    assert [int(p.name[:6]) for p in snapshots] == [2, 4, 6, 8]
    existing = {path: (path.stat().st_ino, path.read_bytes()) for path in snapshots}
    proof = run(record, receipt, tmp_path / 'b', allow_cold=True, snapshot_directory=tmp_path / 'snaps',
                workers=3, processes=True, snapshot_every=0)
    assert proof['verified'], proof['problems']
    assert sorted((tmp_path / 'snaps').rglob('*.json.gz')) == snapshots
    assert {path: (path.stat().st_ino, path.read_bytes()) for path in snapshots} == existing
    assert len(proof['segments']) == 3 and proof['cuts'][0] == 0 and proof['cuts'][-1] == COUNT
    assert all(s['source']['kind'] == ('intact' if s['index'] == 0 else 'snapshot') for s in proof['segments'])
    assert proof['peakTotalRssMb'] is not None
    restored, history = sealed_entry(tmp_path / 'b', record)
    assert restored.state_id == record['stateId'] and len(history) == COUNT


def test_a_snapshot_whose_digest_differs_is_rejected_and_nothing_is_sealed(tmp_path):
    _, record, receipt = recording()
    run(record, receipt, tmp_path / 'a', allow_cold=True, snapshot_directory=tmp_path / 'snaps', snapshot_every=3)
    path = sorted((tmp_path / 'snaps').rglob('000003-*.json.gz'))[0]
    snapshot = json.loads(gzip.decompress(path.read_bytes()))
    snapshot['state']['elapsedSeconds'] += 1.  # The declared id is left as recorded.
    path.write_bytes(gzip.compress(json.dumps(snapshot).encode()))
    proof = run(record, receipt, tmp_path / 'b', allow_cold=True, snapshot_directory=tmp_path / 'snaps', workers=3)
    assert not proof['verified']
    assert proof['problems'][0]['reason'] == 'snapshot-digest-differs-from-recorded-id'
    assert VerifiedSurgicalCache(tmp_path / 'b').diagnose(record['sceneId'], record)['status'] == 'miss'


def test_a_reordered_snapshot_with_the_same_id_fails_the_seam_order_check(tmp_path):
    _, record, receipt = recording()
    run(record, receipt, tmp_path / 'a', allow_cold=True, snapshot_directory=tmp_path / 'snaps', snapshot_every=4)
    path = sorted((tmp_path / 'snaps').rglob('000004-*.json.gz'))[0]
    snapshot = json.loads(gzip.decompress(path.read_bytes()))
    snapshot['state'] = dict(reversed(list(snapshot['state'].items())))
    path.write_bytes(gzip.compress(json.dumps(snapshot).encode()))
    proof = run(record, receipt, tmp_path / 'b', allow_cold=True, snapshot_directory=tmp_path / 'snaps', workers=3)
    assert not proof['verified'] and proof['problems'][0]['reason'] == 'seam-order-differs'


def _states_file(tmp_path, engine_record):
    engine = SurgicalEngine(fixture_scene())
    rows = [{'position': 0, 'stateId': engine.state_id, 'state': engine.state}]
    for i, action in enumerate(engine_record['actions']):
        engine.step(action)
        rows.append({'position': i + 1, 'stateId': engine.state_id, 'state': engine.state})
    path = tmp_path / 'run.states.jsonl.gz'
    path.write_bytes(gzip.compress(''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in rows).encode()))
    return path


def test_receipt_seeded_history_is_checked_against_the_replayed_rows(tmp_path):
    _, record, receipt = recording()
    states = _states_file(tmp_path, record)
    proof = run(record, receipt, tmp_path / 'a', allow_cold=True, states_files=[states], workers=3)
    assert proof['verified'], proof['problems']
    reads = [s['seedReads'] for s in proof['segments'][1:]]
    assert all(r for r in reads), 'metrics read each earlier row status through its seed'
    tampered = copy.deepcopy(receipt)
    tampered['actions'][1]['status'] = 'partial'
    proof = run(record, tampered, tmp_path / 'b', allow_cold=True, states_files=[states], workers=3)
    assert not proof['verified']
    assert proof['problems'][0] == {'segment': 1, 'reason': 'seed-history-differs', 'position': 1, 'field': 'status'}


def test_partial_heads_are_sealed_and_a_later_run_resumes_from_the_longest(tmp_path):
    _, record, receipt = recording()
    broken = copy.deepcopy(receipt)
    broken['actions'][6]['stateAfter'] = 'sha256:' + '0' * 64
    proof = run(record, broken, tmp_path / 'c', allow_cold=True, seal_every=2)
    assert not proof['verified'] and proof['problems'][0]['reason'] == 'state-id-differs'
    assert proof['problems'][0]['position'] == 7 and proof['sealedHead']['position'] == 6
    heads = VerifiedSurgicalCache(tmp_path / 'c').summaries()
    assert [len(s['stateIds']) - 1 for s in heads.values()] == [6], 'only the longest head of the run is kept'
    proof = run(record, receipt, tmp_path / 'c', seal_every=2)  # No allow_cold needed: it resumes.
    assert proof['verified'], proof['problems']
    assert proof['resumedFrom']['position'] == 6 and proof['segments'][0]['source']['kind'] == 'head'
    restored, history = sealed_entry(tmp_path / 'c', record)
    assert len(history) == COUNT and len(VerifiedSurgicalCache(tmp_path / 'c').summaries()) == 1


def test_a_source_edit_stops_the_run_at_the_next_action_and_keeps_the_sealed_head(tmp_path, monkeypatch):
    _, record, receipt = recording()
    calls = {'n': 0}

    def changed(self):
        calls['n'] += 1
        return calls['n'] >= 5

    def problem(fingerprint, components):
        return {'reason': 'implementation-changed', 'codeChanged': ['source:surgical_effects.py']}
    monkeypatch.setattr(sv.SourceStamp, 'changed', changed)
    monkeypatch.setattr(sv, 'implementation_problem', lambda f, c: problem(f, c) if calls['n'] >= 5 else None)
    proof = run(record, receipt, tmp_path / 'd', allow_cold=True, seal_every=2)
    assert not proof['verified']
    stop = proof['problems'][0]
    assert stop['reason'] == 'implementation-changed' and stop['position'] == 5 and stop['sealedHead'] == 4
    assert stop['codeChanged'] == ['source:surgical_effects.py'] and proof['sealedHead']['position'] == 4


def test_a_cold_replay_must_be_allowed_and_says_why(tmp_path):
    _, record, receipt = recording()
    with pytest.raises(sv.VerificationStopped) as stopped:
        run(record, receipt, tmp_path / 'e')
    assert stopped.value.evidence['reason'] == 'cold-replay-not-allowed'


def test_seed_rows_answer_only_held_fields_and_log_each_read():
    reads = {}
    row = sv.SeedRow(3, {'status': 'accepted', 'reason': None}, reads)
    assert isinstance(row, dict) and row['status'] == 'accepted' and row.get('reason') is None
    assert reads == {3: {'status': sv.order_digest('accepted'), 'reason': sv.order_digest(None)}}
    for use in (lambda: row['events'], lambda: row.get('events', []), lambda: list(row), lambda: len(row),
                lambda: row == {}, lambda: copy.deepcopy(row), lambda: json.dumps(row), lambda: dict(row),
                lambda: {**row}, lambda: row.items(), lambda: bool(row)):
        with pytest.raises(sv.SeedHistoryRead):
            use()
    try:
        raise sv.SeedHistoryRead('x')
    except Exception:  # noqa: BLE001
        pytest.fail('a domain handler must not catch a seed read')
    except BaseException:
        pass


def test_json_exact_names_types_and_aliasing_a_round_trip_would_change():
    shared = [1]
    assert sv.json_exact({'a': [1, 2.5, 'x', None, True], 'b': {}}) is None
    assert sv.json_exact({'a': (1,)}) == ('/a', 'tuple')
    assert sv.json_exact({'a': [np.float64(1.)]}) == ('/a/0', 'float64')
    scalars = []
    assert sv.json_exact({'a': [np.float64(1.)], 'b': np.float32(1.)}, scalars) == ('/b', 'float32')
    shared_types = sv.json_exact({'a': shared, 'b': shared})
    assert shared_types[1] == 'shared list'


def test_a_seam_rejects_numpy_scalars_without_an_allowlist_entry():
    state = {'operativeExposureV1': {'objects': [{'surfaceOffsetMm': np.float64(.5)}]}}
    scalars = []
    assert sv.json_exact(state, scalars) == ('/operativeExposureV1/objects/0/surfaceOffsetMm',
                                             'float64 (NumPy scalar without an allowlist entry)')
    assert sv.NUMPY_FLOAT64_ALLOWLIST == {}
    scalars = []
    assert sv.json_exact(state, scalars, allowlist={'/operativeExposureV1/objects/*/surfaceOffsetMm': 'reason'}) is None
    assert scalars == ['/operativeExposureV1/objects/0/surfaceOffsetMm']
    scalars = []
    assert sv.json_exact({'a': [np.float64(1.)]}, scalars, accept_float64=True) is None and scalars == ['/a/0']
    assert sv.json_exact({'a': np.int64(1)}, [], accept_float64=True) == ('/a', 'int64')


def test_operative_objects_store_their_surface_offset_as_a_builtin_float():
    from tests.test_surgical_closure_readiness import OpenCoupon, _scene, step
    engine = OpenCoupon(_scene(False))
    offsets = [o['surfaceOffsetMm'] for o in engine.state['operativeExposureV1']['objects'] if 'surfaceOffsetMm' in o]
    if not offsets:
        from resectionlab import surgical_operative_exposure as exposure
        exposure._place_object(engine, 'dura', 'retaining-stay', [0., 0., 0.],
                               cell=next(iter(engine.scene.properties[exposure.PROPERTY]['bodies']['dura']['cells'])))
        offsets = [o['surfaceOffsetMm'] for o in engine.state['operativeExposureV1']['objects'] if 'surfaceOffsetMm' in o]
    assert offsets and all(type(v) is float for v in offsets)
    assert sv.json_exact(engine.state, []) is None


def test_live_capture_writes_snapshots_a_later_verification_can_segment_on(tmp_path):
    _, record, receipt = recording()
    cache = VerifiedSurgicalCache(tmp_path / 'live')
    cache.snapshots = sv.SnapshotStore(tmp_path / 'live-snaps', 3)
    scene = fixture_scene()
    start = SurgicalEngine(scene).snapshot()
    engine = SurgicalEngine.restore(scene, start, use_cache=True, verified_cache=cache, continue_capture=True)
    for action in record['actions']:
        engine.step(action)
    assert engine.state_id == record['stateId']
    written = sorted((tmp_path / 'live-snaps').rglob('*.json.gz'))
    assert [int(p.name[:6]) for p in written] == [3, 6, 9]
    assert json.loads(gzip.decompress(written[0].read_bytes()))['historyFrom'] == 0
    proof = run(record, receipt, tmp_path / 'v', allow_cold=True, snapshot_directory=tmp_path / 'live-snaps',
                snapshot_every=3, workers=3)
    assert proof['verified'], proof['problems']
    assert [s['source']['kind'] for s in proof['segments']] == ['intact', 'snapshot', 'snapshot']


def test_plan_cuts_balances_the_recorded_cost_on_allowed_positions():
    weights = {p: 1. for p in range(1, 13)}
    cuts, makespan = sv.plan_cuts(0, 12, [3, 6, 8], weights, 3)
    assert cuts == [0, 3, 8, 12] and makespan == 5.
    assert sv.plan_cuts(0, 12, [], weights, 4)[0] == [0, 12]
    assert sv.plan_cuts(4, 12, [3, 6, 8], weights | {12: 20.}, 3)[0] == [4, 8, 12]


def test_a_bridge_cache_root_gets_live_snapshots_every_50_actions_unless_disabled(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from resectionlab.surgical_bridge import _verified_cache
    cache = _verified_cache(SimpleNamespace(surgical_cache_root=tmp_path))
    assert cache.snapshots.directory == tmp_path / 'snapshots' and cache.snapshots.every == 50
    assert _verified_cache(SimpleNamespace(surgical_cache_root=tmp_path, surgical_snapshot_every=0)).snapshots is None
    monkeypatch.setenv('RESSECTIONLAB_SEGMENT_SNAPSHOT_EVERY', '0')
    assert _verified_cache(SimpleNamespace(surgical_cache_root=tmp_path)).snapshots is None
    assert _verified_cache(SimpleNamespace(surgical_cache_root=None)).snapshots is None
