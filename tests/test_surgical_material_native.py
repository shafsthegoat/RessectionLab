"""Native polytope builder of ``pia-clipped-v3`` (``surgical_material_native``) against the Python reference.

Generated geometry only (the registered cortical coupon of test_surgical_material_v3, random and degenerate
lattice values, a synthetic smooth transport). Every check is bit equality of the ``Polytopes`` arrays with
``surgical_material_boundary.polytopes`` run as the reference, so the declared law is unchanged by
construction; these are not tissue validations.
"""
from contextlib import contextmanager
import types

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_material_native as native
from resectionlab import surgical_removal_field as rf

from test_surgical_material_v3 import AXIS, engine_v3, plunge

FIELDS = ('owners', 'bits', 'codes', 'vertices', 'counts', 'centres', 'radii')


@pytest.fixture(autouse=True)
def built():
    if native.module() is None:
        pytest.skip(f"native builder unavailable: {native.status()['reason']}")


@contextmanager
def reference_selected():
    """RESECTIONLAB_REFERENCE_PATHS=material-polytope-builder for the duration."""
    original = reference_paths.use_reference
    reference_paths.use_reference = lambda name: name == native.REFERENCE or original(name)
    try:
        yield
    finally:
        reference_paths.use_reference = original


def reference(engine, a, b, reach, **kwargs):
    """The Python builder, also once surgical_material_boundary selects the native one."""
    with reference_selected():
        return boundary.polytopes(engine, a, b, reach, **kwargs)


def assert_same(engine, a, b, reach, **kwargs):
    want = reference(engine, a, b, reach, **kwargs)
    got = native.polytopes(engine, a, b, reach, **kwargs)
    assert got is not None
    for name in FIELDS:
        x, y = getattr(got, name), getattr(want, name)
        assert x.dtype == y.dtype and x.shape == y.shape, name
        assert np.array_equal(x, y), name
    return want


def queries(end):
    end = np.asarray(end, float)
    side = np.array([1., 0., 0.])
    return [(end - 3. * AXIS, end + AXIS, 2.5), (end - AXIS, end, 1.1), (end + side, end + side - 2. * AXIS, .6),
            (end, end, .3), (end + [0., 1.4, -.8], end + [0., 1.4, -.8], 1.), (end + 40. * side, end + 41. * side, .5)]


@pytest.fixture(scope='module')
def cut():
    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 24)
    return engine, end


def test_reference_selection_and_status(monkeypatch, cut):
    engine, end = cut
    assert native.status()['mode'] == 'native'
    identity = native.strict_live_identity()
    assert identity['mode'] == 'native' and identity['binarySha256'] == native.status()['binarySha256']
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == native.REFERENCE or original(name))
    assert native.module() is None and native.status() == {'mode': 'reference', 'reason': 'selected'}
    assert native.strict_live_identity() == {'mode': 'reference', 'reason': 'selected'}
    assert native.polytopes(engine, end - AXIS, end, 1.) is None


def test_cut_coupon_matches_the_reference_bit_for_bit(cut):
    engine, end = cut
    sizes = [len(assert_same(engine, a, b, r)) for a, b, r in queries(end)]
    assert sizes[0] > 1000 and sizes[-1] == 0
    # Restricted to sources, as Frazier acquisition asks.
    full = reference(engine, *queries(end)[1])
    some = np.unique(full.owners)[::3]
    assert len(assert_same(engine, *queries(end)[1], sources=some.tolist())) > 0
    assert len(assert_same(engine, *queries(end)[1], sources=[])) == 0


def test_mirror_rows_decode_like_the_field(cut):
    engine, end = cut
    field = rf.state(engine)
    native.polytopes(engine, *queries(end)[0])
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    tab = boundary._table(engine, frame.n)
    mirror = native._mirror(native.module(), engine, frame, tab)
    stored = sorted(int(k) for k in field[boundary.UNCUT])
    assert len(stored) > 10
    want = boundary.uncut_values(field, stored, frame.count)
    for row, cell in enumerate(stored):
        assert np.array_equal(mirror.lattice.uncut_row(cell), want[row])
    labelled = [c for c in stored if engine.scene.labels.ravel()[c] > 0]
    _, _, pia = tab.info(labelled)
    for row, cell in enumerate(labelled):
        assert np.array_equal(mirror.lattice.pia_row(cell), pia[row])


class _RandomTable:
    """A stand-in pial table with random, often degenerate, quantised distances per cell."""

    def __init__(self, count, seed):
        self.count, self.rng, self.values = count, np.random.default_rng(seed), {}

    def info(self, cells):
        rows = []
        for cell in (int(c) for c in cells):
            if cell not in self.values:
                self.values[cell] = degenerate_row(self.rng, self.count)
            rows.append(self.values[cell])
        values = np.asarray(rows, dtype=np.int8).reshape(len(rows), self.count)
        return np.zeros(len(rows), np.int64), values > 0, values


def degenerate_row(rng, count):
    """Random rows from a small alphabet (zeros, +-1, clamps) or one of the degenerate patterns."""
    kind = rng.integers(0, 6)
    if kind == 0:
        return np.full(count, rng.choice([-127, 0, 127]), dtype=np.int8)
    if kind == 1:
        return np.where(rng.random(count) < .5, 1, -1).astype(np.int8)
    if kind == 2:
        return rng.integers(-127, 128, size=count).astype(np.int8)
    return rng.choice(np.array([-127, -3, -1, 0, 0, 1, 2, 127], dtype=np.int8), size=count)


def test_random_and_degenerate_lattices_match_the_reference(monkeypatch):
    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 6)
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    labels = engine.scene.labels.ravel()
    near = [int(c) for c in engine.cells(end - 3. * AXIS, end + AXIS, 3.5) if labels[int(c)]]
    for seed in range(4):
        rng = np.random.default_rng(100 + seed)
        table = _RandomTable(frame.count, seed)
        monkeypatch.setattr(boundary, '_table', lambda engine, n, law=None, table=table: table)
        words = {}
        for cell in rng.choice(near, size=len(near) // 2, replace=False):
            words[str(int(cell))] = boundary._uncut_words(degenerate_row(rng, frame.count))
        field[boundary.UNCUT] = words
        field['emptied'] = sorted(int(c) for c in rng.choice(near, size=len(near) // 10, replace=False))
        for a, b, r in queries(end)[:5]:
            assert_same(engine, a, b, r)


class _SmoothTransport:
    """A smooth non-uniform owner map (bend and shear), the same function for every owner it holds."""

    def __init__(self, scene, owners):
        self.owner_ids = np.asarray(sorted(owners), dtype=np.int64)
        self.affine = np.asarray(scene.affine, dtype=float)
        self.low = np.column_stack(np.unravel_index(self.owner_ids, scene.shape)) - .5
        self.motion_bound_mm = .35

    @staticmethod
    def displacement(ras):
        x, z = ras[:, 0], ras[:, 2]
        return np.column_stack((.08 * (z - 82.), .05 * np.sin(1.1 * x), .2 * np.sin(.9 * (x + 8.)) * (z - 79.5) / 5.))

    def points_ras(self, owners, points_index):
        owners = np.asarray(owners, dtype=np.int64)
        points = np.asarray(points_index, float)
        ras = points @ self.affine[:3, :3].T + self.affine[:3, 3]
        rows = np.searchsorted(self.owner_ids, owners).clip(0, len(self.owner_ids) - 1)
        inside = np.all(np.abs(points - (self.low[rows] + .5)) <= .5 + 1e-9, axis=1)
        supported = (self.owner_ids[rows] == owners) & inside
        ras[supported] += self.displacement(ras[supported])
        return ras, supported


def test_transported_and_relocated_owners_match_the_reference(monkeypatch, cut):
    engine, end = cut
    labels = engine.scene.labels.ravel()
    near = sorted(int(c) for c in engine.cells(end - 3. * AXIS, end + AXIS, 3.) if labels[int(c)])
    transport = _SmoothTransport(engine.scene, near[::2])

    def cut_transport(engine, field, a, b, radius, *, edited_only=True):
        cover = engine.cells(a, b, radius + transport.motion_bound_mm + 1e-6)
        return transport, transport.owner_ids, np.intersect1d(transport.owner_ids, cover)

    monkeypatch.setattr(rf, '_cut_transport', cut_transport)
    for a, b, r in queries(end)[:5]:
        assert_same(engine, a, b, r)
    # Owners drawn at another raster cell (the location shift of _map_lattice_points).
    original = rf._pairs
    stride = np.asarray(engine.scene.shape[1:]).prod()

    def relocated(engine, cover):
        spatial, sources = original(engine, cover)
        return [c + stride if s % 3 == 0 else c for c, s in zip(spatial, sources)], sources

    monkeypatch.setattr(rf, '_pairs', relocated)
    for a, b, r in queries(end)[:5]:
        assert_same(engine, a, b, r)


def test_mirror_follows_carving_forks_and_restores():
    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 8)
    a, b, r = queries(end)[0]
    assert_same(engine, a, b, r)
    saved = engine.clone()
    before = dict(rf.state(engine)[boundary.UNCUT])
    counts = native.counters()
    with reference_selected():  # the carve's own queries must not reconcile the mirror in between
        end = plunge(engine, end, 6)
    after = rf.state(engine)[boundary.UNCUT]
    changed = sum(1 for key, words in after.items() if before.get(key) != words)
    assert changed > 0
    assert_same(engine, a, b, r)
    # Only the entries whose words changed were decoded again.
    assert native.counters()['uncutDecoded'] - counts['uncutDecoded'] == changed
    # The saved lineage (a detached copy: every list is a new object) is reconciled by content.
    counts = native.counters()
    assert_same(saved, a, b, r)
    reconciled = native.counters()
    differ = sum(1 for key, words in before.items() if after.get(key) != words)
    assert reconciled['uncutDecoded'] - counts['uncutDecoded'] == differ
    assert reconciled['uncutReused'] - counts['uncutReused'] == len(before) - differ
    assert reconciled['uncutDropped'] - counts['uncutDropped'] == sum(1 for key in after if key not in before)
    # Alternating lineages, a fork and a restore of the field's own earlier lists.
    fork = engine.fork()
    plunge(fork, end, 4)
    for state in (engine, fork, saved, engine):
        assert_same(state, a, b, r)
    rf.state(engine)[boundary.UNCUT] = before
    assert_same(engine, a, b, r)
    # A whole-cell removal drops its front (reconcile): the mirror drops the row.
    dropped = native.counters()['uncutDropped']
    rf.state(fork)[boundary.UNCUT].pop(next(iter(rf.state(fork)[boundary.UNCUT])))
    assert_same(fork, a, b, r)
    assert native.counters()['uncutDropped'] > dropped


def test_run_time_memos_are_lower_case():
    """surgical_verified_cache hashes upper-case module globals as constants: none of them may hold state."""
    immutable = (str, int, float, bool, tuple, frozenset, type(None))
    for name, value in vars(native).items():
        if name.startswith('__') or isinstance(value, types.ModuleType) or callable(value):
            continue
        if name.lstrip('_')[:1].isupper():
            assert isinstance(value, immutable), name
    assert isinstance(native._mirrors, dict) and isinstance(native._counters, dict)
