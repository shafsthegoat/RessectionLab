"""Owned material columns and exact reconstruction, independent of the engine."""
import copy

import numpy as np
import pytest

from resectionlab import surgical_material_native as material

MASK, EMPTY, FRONT = material.MASK_ROW, material.EMPTY_ROW, material.FRONT_ROW
COLUMNS = ('cells', 'flags', 'mask', 'uncut', 'revision', 'maskOrder', 'frontOrder')


@pytest.fixture(params=['numpy', 'native'])
def factory(request):
    if request.param == 'numpy':
        return material._NumpyFieldStore
    native = material._qualified_module()
    if native is None:
        pytest.skip('optional material extension unavailable')
    return native.FieldStore


def put(store, kind, cell, row):
    store.put(kind, cell, np.asarray(row, dtype='<u4'))


def check(store, record, count):
    for kind in (MASK, FRONT, EMPTY):
        assert store.keys(kind) == list(record[kind])
        assert store.size(kind) == len(record[kind])
        if kind != EMPTY:
            assert {key: store.row(kind, key) for key in store.keys(kind)} == record[kind]
    sources = np.asarray([31, 0, 0, 5, *range(32)], dtype=np.int64)
    bits, edited, front = store.gather(sources, True, True)
    for i, key in enumerate(sources.tolist()):
        words = record[MASK].get(key)
        assert edited[i] == (words is not None)
        expect = (np.unpackbits(np.asarray(words, '<u4').view(np.uint8), bitorder='little')[:count]
                  if words is not None else np.ones(count, bool))
        assert np.array_equal(bits[i], expect)
        want = np.asarray(record[FRONT].get(key, [0x7f7f7f7f] * (count // 4)), '<u4').view(np.int8)
        assert np.array_equal(front[i], want)


@pytest.mark.parametrize('n', [2, 4, 8])
def test_random_operations_match_full_reconstruction_at_every_step(factory, n):
    count = n ** 3
    store = factory(n, 128)
    record = {MASK: {}, FRONT: {}, EMPTY: {}}
    rng = np.random.default_rng(20261212 + n)
    for i in range(96):
        if i % 11 == 0:
            checkpoint, expected = store.fork(), copy.deepcopy(record)
        key = int(rng.integers(32))
        kind = int(rng.choice([MASK, FRONT, EMPTY]))
        if rng.random() < .3:
            store.drop(kind, key)
            record[kind].pop(key, None)
        else:
            width = (count + 31) // 32 if kind == MASK else count // 4 if kind == FRONT else 0
            limit = 1 << (count if count < 32 and kind == MASK else 32)
            values = rng.integers(0, limit, width, dtype=np.uint32).tolist()
            put(store, kind, key, values)
            record[kind][key] = values
            if kind == EMPTY:
                record[kind] = dict(sorted(record[kind].items()))
        check(store, record, count)
        full = factory(n, 128)
        for column, rows in record.items():
            for source, values in rows.items():
                put(full, column, source, values)
        check(full, record, count)
        check(checkpoint, expected, count)
        if i % 11 == 4:
            store, record = checkpoint.fork(), copy.deepcopy(expected)
    assert store.serial > 0


def test_views_pin_growth_and_fork_writes(factory):
    store = factory(4, 128)
    put(store, MASK, 10, [0x12345678, 1])
    put(store, FRONT, 10, [0xdf378012] * 16)
    fork = store.fork()
    columns = {name: np.asarray(store.column(name)) for name in COLUMNS}
    saved = {name: array.copy() for name, array in columns.items()}
    sliced = columns['uncut'][:, 1:]
    for column in [*columns.values(), sliced]:
        with pytest.raises(ValueError):
            column.setflags(write=True)
    put(fork, MASK, 10, [0, 0])
    assert fork.row(MASK, 10) == [0, 0] and store.row(MASK, 10) == [0x12345678, 1]
    for cell in range(11, 80):
        put(store, EMPTY, cell, [])
    store.drop(FRONT, 10)
    assert store.serial == 72
    assert np.asarray(store.column('revision'))[0] == 72
    assert fork.serial == 3
    del store, fork
    assert all(np.array_equal(columns[name], saved[name]) for name in columns)
    assert np.array_equal(sliced, saved['uncut'][:, 1:])


def test_rejects_invalid_updates_without_advancing_revision(factory):
    store = factory(2, 20)
    for kind, source, words in ((MASK, 20, [4]), (MASK, -1, [4]), (MASK, 3, [256]),
                                (MASK, 3, []), (FRONT, 2, [5]), (EMPTY, 5, [0])):
        with pytest.raises(ValueError):
            put(store, kind, source, words)
    assert store.serial == 0
    assert not len(np.asarray(store.column('cells')))


def test_ordered_field_adapters_share_one_fork_and_export_builtin_rows(factory, monkeypatch):
    monkeypatch.setattr(material, '_new_field_store', factory)
    initial = {'cells': {'10': [8], '2': [3]}, 'carryExact': [0, 1],
               'declaration': {'subSamplesPerAxis': 2}, 'uncutDistance': {'2': [0, 7], '10': [9, 2]},
               'emptied': [7, 9]}
    field = material.MaterialField(initial, 100)
    first = field.json_view()
    assert first == initial
    assert list(first) == list(initial) and list(first['cells']) == ['10', '2']
    assert list(first['uncutDistance']) == ['2', '10']
    alias = {'field': field, 'alias': field['cells']}
    cloned = copy.deepcopy(alias)
    other = cloned['field']
    assert other['cells'] is cloned['alias']
    assert other.store is other['cells'].store is other['uncutDistance'].store is other['emptied'].store
    assert other.store is not field.store
    del other['cells']['10']
    other['cells']['10'] = [6]
    other['emptied'].insert(1, 8)
    other['uncutDistance'] = {'10': [6, 0]}
    assert list(other['cells']) == ['2', '10']
    assert other.json_view()['emptied'] == [7, 8, 9]
    assert list(other['uncutDistance']) == ['10']
    assert field.json_view() == initial
    assert all(type(words) is list for words in other.json_view()['cells'].values())


def test_optional_row_probes_keep_missing_distinct_from_stored_zero(factory, monkeypatch):
    monkeypatch.setattr(material, '_new_field_store', factory)
    default = object()
    for flags in (frozenset({'material-lookup-errors'}), frozenset()):
        monkeypatch.setattr(material.reference_paths, 'REFERENCE_PATHS', flags)
        field = material.MaterialField({'cells': {}, 'uncutDistance': {}, 'emptied': [],
                                        'declaration': {'subSamplesPerAxis': 2}}, 10)
        for kind, row in [('cells', [0]), ('uncutDistance', [0, 0])]:
            rows = field[kind]
            for key in ('4', '04', 4, '-1', '10', None, 'invalid'):
                assert rows.get(key, default) is default
                assert rows.get(key) is None
                with pytest.raises(KeyError):
                    rows[key]
            rows['4'] = row
            assert rows.get('4', default) is rows['4']
            assert rows['4'] == row
            del rows['4']
            assert rows.get('4', default) is default
        assert field.json_view()['cells'] == {} and field.json_view()['uncutDistance'] == {}


def test_missing_front_keeps_its_insertion_position_only_when_present(factory, monkeypatch):
    monkeypatch.setattr(material, '_new_field_store', factory)
    field = material.MaterialField({'cells': {}, 'emptied': [], 'declaration': {'subSamplesPerAxis': 2}}, 10)
    assert 'uncutDistance' not in field.json_view()
    front = field.setdefault('uncutDistance', {})
    assert field.json_view()['uncutDistance'] == {}
    front['0'] = [0, 0x7f7f7f7f]
    assert field.json_view()['uncutDistance'] == {'0': [0, 0x7f7f7f7f]}


def test_engine_snapshot_and_cache_parts_match_reference_and_reopen(tmp_path, monkeypatch):
    import json

    from resectionlab import reference_paths, surgical_verified_cache as cache
    from resectionlab.surgical_engine import SurgicalEngine
    from resectionlab.surgical_removal_field import state
    from test_surgical_removal_field import Q, block, declaration, episode_actions

    actions = episode_actions()
    engine = block(field=declaration())
    owned_ids = [engine.step(action)['stateId'] for action in actions]
    assert isinstance(state(engine), material.MaterialField)
    assert state(engine)['cells']
    owned = engine.snapshot()
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == material.FIELD_REFERENCE or original(name))
    legacy = block(field=declaration())
    assert [legacy.step(action)['stateId'] for action in actions] == owned_ids
    assert type(state(legacy)) is dict
    legacy_snapshot = legacy.snapshot()
    compact = dict(separators=(',', ':'), allow_nan=False)
    assert json.dumps(owned, **compact) == json.dumps(legacy_snapshot, **compact)
    assert json.dumps(engine.view(include_history=False)['cusaV4'], **compact) == json.dumps(
        legacy.view(include_history=False)['cusaV4'], **compact)
    verified = cache.VerifiedSurgicalCache(tmp_path)
    fingerprint = '1' * 64
    parts = []
    for case in (engine, legacy):
        writer = cache._ReplayWriter(verified, verified._pending(), b'\0' * 32, fingerprint, None)
        writer.capture(case)
        assert not writer.closed
        parts.append({path.name: path.read_bytes() for path in writer.directory.glob('*.json.gz')})
    assert parts[0] and parts[0] == parts[1]
    monkeypatch.setattr(reference_paths, 'use_reference', original)
    reopened = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(owned)), use_cache=False)
    assert reopened.state_id == engine.state_id
    next_action = {'slot': 'left', 'operation': 'apply', 'duration': .5,
                   'pose': {'position': [12., 12., 11.], 'quaternion': Q}}
    assert reopened.step(next_action) == engine.fork().step(next_action)


@pytest.mark.parametrize('n', [2, 4, 8])
@pytest.mark.parametrize('size', [1, 2, 3, 4])
def test_grouped_transport_repeats_original_point_order(n, size):
    from types import SimpleNamespace

    from resectionlab.surgical_cusa_flat_tip import _grouped_transport, _table_weights
    from resectionlab.surgical_removal_field import _Frame
    from resectionlab.surgical_tissue_mechanics_v3 import CutBoundaryTransport

    rng = np.random.default_rng(91534)
    shape = (24, 24, 24)
    frame = _Frame(SimpleNamespace(shape=shape, affine=np.eye(4), spacing=(1., 1., 1.)), n)
    owners = np.array([1, 144, 200, 512, 654, 1077], dtype=np.int64)
    ijk = np.column_stack(np.unravel_index(owners, shape))
    transport = CutBoundaryTransport.__new__(CutBoundaryTransport)
    transport.affine = rng.normal(size=(4, 4))
    transport.owner_ids = owners
    transport.owner_elements = np.arange(len(owners), dtype=np.int64)
    transport.element_low = (ijk // size) * size - .5
    transport.cells_per_element = size
    transport.corners = rng.normal(size=(len(owners), 8, 3))
    transport._split = None
    rows = np.array([4, 3, 4, 2, 1])
    points = ijk[rows, None] + frame.offsets[None]
    expected, admitted = transport.points_ras(np.repeat(owners[rows], frame.count), points.reshape(-1, 3))
    assert admitted.all()
    assert _table_weights(frame, size, ijk[rows], transport.element_low[rows]) is not None
    assert _table_weights(frame, size, ijk[rows], transport.element_low[rows] + .25) is None
    got = _grouped_transport(frame, transport, owners[rows])
    assert got.tobytes() == expected.tobytes()


def test_native_batch_writes_match_ordered_reference_rows():
    native = material._qualified_module()
    if native is None:
        pytest.skip('optional material extension unavailable')
    store = native.FieldStore(4, 30)
    sources = np.array([17, 8, 10], dtype=np.int64)
    bits = np.zeros((3, 64), bool)
    bits[0, [0, 4, 57]] = bits[2, 12] = True
    values = np.arange(192, dtype=np.int8).reshape(3, 64)
    put(store, MASK, 8, [0, 128])
    store.put_masks(sources, bits)
    store.put_front(sources, values)
    assert store.keys(MASK) == [17, 10]
    assert store.keys(FRONT) == [17, 8, 10]
    assert store.keys(EMPTY) == [8]
    assert np.array_equal(store.gather(sources, False, True)[2], values)
    serial = store.serial
    with pytest.raises(ValueError, match='invalid material sources'):
        store.put_front(np.array([17, 8, 17], dtype=np.int64), values)
    assert store.serial == serial


def test_engine_uses_numpy_store_when_extension_is_absent(monkeypatch):
    from resectionlab import reference_paths
    from resectionlab.surgical_removal_field import state
    from test_surgical_removal_field import block, declaration, episode_actions

    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == material.FIELD_REFERENCE or original(name))
    legacy = block(field=declaration())
    want = [legacy.step(action)['stateId'] for action in episode_actions()]
    monkeypatch.setattr(reference_paths, 'use_reference', original)
    monkeypatch.setattr(material, '_selection', (None, None, None, 'not built'))
    engine = block(field=declaration())
    assert type(state(engine).store) is material._NumpyFieldStore
    got = [engine.step(action)['stateId'] for action in episode_actions()]
    assert got == want
    assert engine.snapshot() == legacy.snapshot()


def test_memo_seed_keeps_fork_and_checkpoint_native_and_preserves_aliases(monkeypatch):
    from resectionlab import native_backend, reference_paths
    from resectionlab.surgical_engine import _microstep_checkpoint
    from resectionlab.surgical_removal_field import state
    from test_surgical_removal_field import block, declaration

    if native_backend._module is None:
        pytest.skip('native graph copier unavailable')
    engine = block(field=declaration())
    field = state(engine)
    engine.state['materialAlias'] = field['cells']
    before = native_backend._counters['engineCopyFallbackCalls']
    fork = engine.fork().state
    checkpoint = _microstep_checkpoint(engine.state)
    assert native_backend._counters['engineCopyFallbackCalls'] == before
    for graph in (fork, checkpoint):
        cloned = graph['cusaV4']['removalFieldV1']
        assert graph['materialAlias'] is cloned['cells'] and cloned.store is not field.store
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == 'material-copy-memo' or original(name))
    assert engine.fork().state == fork
    assert _microstep_checkpoint(engine.state) == checkpoint
    assert native_backend._counters['engineCopyFallbackCalls'] > before
