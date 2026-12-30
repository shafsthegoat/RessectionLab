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


def direct(engine, a, b, reach, **kwargs):
    """A direct native gather. The tests below substitute internals (``rf._cut_transport``, ``rf._pairs``) that are
    not inputs of a held gather, so the held sets are not consulted (``material-polytope-resident``); the held
    sets are checked against direct gathers in test_surgical_material_v3."""
    original = reference_paths.use_reference
    reference_paths.use_reference = lambda name: name == native.RESIDENT or original(name)
    try:
        return native.polytopes(engine, a, b, reach, **kwargs)
    finally:
        reference_paths.use_reference = original


def assert_same(engine, a, b, reach, **kwargs):
    want = reference(engine, a, b, reach, **kwargs)
    got = direct(engine, a, b, reach, **kwargs)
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


def test_legacy_mirror_rows_decode_like_the_field(cut, monkeypatch):
    source, end = cut
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == native.FIELD_REFERENCE or original(name))
    engine = source.fork()
    engine.state = rf.state_for_export(engine.state)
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


def test_legacy_mirror_follows_carving_forks_and_restores(monkeypatch):
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == native.FIELD_REFERENCE or original(name))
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


def test_owned_polytope_rows_do_not_reconcile_a_mirror(cut):
    engine, end = cut
    if not isinstance(rf.state(engine), native.MaterialField):
        pytest.skip('requires owned material field')
    previous = native.counters()
    for candidate in (engine, engine.fork()):
        assert_same(candidate, *queries(end)[0])
    final = native.counters()
    for name in ('uncutDecoded', 'uncutReused', 'uncutDropped'):
        assert final[name] == previous[name]


def test_run_time_memos_are_lower_case():
    """surgical_verified_cache hashes upper-case module globals as constants: none of them may hold state."""
    immutable = (str, int, float, bool, tuple, frozenset, type(None))
    for name, value in vars(native).items():
        if name.startswith('__') or isinstance(value, types.ModuleType) or callable(value):
            continue
        if name.lstrip('_')[:1].isupper():
            assert isinstance(value, immutable), name
    assert isinstance(native._mirrors, dict) and isinstance(native._counters, dict)


def _cut_transport_over(engine, owners, step):
    """A CutBoundaryTransport of one element per owner whose corners carry a smooth field; ``step`` advances the
    phase of a third of the elements (the rest keep their bits, as between Hex8 ticks)."""
    from resectionlab import surgical_tissue_mechanics_v3 as mechanics
    t = mechanics.CutBoundaryTransport.__new__(mechanics.CutBoundaryTransport)
    owners = np.asarray(sorted(owners), dtype=np.int64)
    t.affine = np.asarray(engine.scene.affine, float)
    t.cells_per_element, t._split = 1, None
    t.owner_ids = owners
    t.owner_elements = np.arange(len(owners), dtype=np.int64)
    t.element_low = np.column_stack(np.unravel_index(owners, engine.scene.shape)).astype(float) - .5
    phase = np.where(step >= owners % 3, (step - owners % 3) // 3 + 1, 0).astype(float)
    t.corners = .06 * np.sin((owners % 97 + phase)[:, None, None] + .7 * np.arange(8)[None, :, None]
                             + np.arange(3)[None, None, :])
    t.motion_bound_mm = float(np.linalg.norm(t.corners, axis=-1).max(initial=0.))
    return t


def test_cube_cache_refreshes_a_relocated_gather_after_an_edit(monkeypatch):
    from resectionlab import surgical_tissue_mechanics_v3 as mechanics

    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 6)
    reach = 1.2
    labels = engine.scene.labels.ravel()
    owners = sorted(int(c) for c in engine.cells(end, end, reach) if labels[int(c)])
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    partial = [(int(c), rf._unpack(words, frame.count)) for c, words in field['cells'].items() if int(c) in owners]
    source, retained = next((c, bits) for c, bits in partial if bits.sum() > 1)
    stride = frame.shape[1] * frame.shape[2]
    original_pairs = rf._pairs

    def relocated(engine, cover):
        cells, present = original_pairs(engine, cover)
        return [cell + stride if owner == source else cell for cell, owner in zip(cells, present)], present

    monkeypatch.setattr(rf, '_pairs', relocated)
    monkeypatch.setattr(mechanics, 'cut_transport_enabled', lambda engine: True)
    transport = _cut_transport_over(engine, owners, 0)
    monkeypatch.setattr(mechanics, 'cut_transport', lambda engine: transport)
    monkeypatch.setattr(native, '_mirrors', {})
    warm = native.polytopes(engine, end, end, reach, sources=owners)
    assert len(warm)

    take = np.zeros_like(retained)
    take[np.flatnonzero(retained)[0]] = True
    rf.remove_sub_samples(engine, {source: take})
    # Most cubes keep the same material values and draw locations. All changed elements still need new maps.
    transport = _cut_transport_over(engine, owners, 6)
    resident = native.polytopes(engine, end, end, reach, sources=owners)
    fresh = direct(engine, end, end, reach, sources=owners)
    python = reference(engine, end, end, reach, sources=owners)
    assert len(resident)
    for name in FIELDS:
        assert np.array_equal(getattr(resident, name), getattr(fresh, name)), name
        assert np.array_equal(getattr(resident, name), getattr(python, name)), name

    cubes, = (m.cubes for m in native._mirrors.values() if m.cubes is not None)
    cubes.clear()
    with monkeypatch.context() as reference_only:
        reference_only.setattr(reference_paths, 'REFERENCE_PATHS',
                               reference_paths.REFERENCE_PATHS | {'material-cube-corner-reuse'})
        remapped = native.polytopes(engine, end, end, reach, sources=owners)
    for name in FIELDS:
        assert getattr(resident, name).tobytes() == getattr(remapped, name).tobytes(), name


def test_cube_cache_repeats_direct_gathers_over_carves_displacements_and_forks(monkeypatch):
    """Resident gathers (the held sets and the cube cache) equal direct gathers and the Python reference bit for bit
    over real carves, a cut transport whose elements change a third at a time, owners joining and leaving the patch,
    and alternating lineages."""
    from resectionlab import surgical_tissue_mechanics_v3 as mechanics
    if not hasattr(native.module(), 'CubeCache'):
        pytest.skip('binary without CubeCache')
    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 6)
    # Count only this scene's gathers, regardless of the field backend or earlier tests.
    monkeypatch.setattr(native, '_mirrors', {})
    labels = engine.scene.labels.ravel()
    near = sorted(int(c) for c in engine.cells(end - 4. * AXIS, end + 2. * AXIS, 3.) if labels[int(c)])
    current = {}
    monkeypatch.setattr(mechanics, 'cut_transport_enabled', lambda e: True)
    monkeypatch.setattr(mechanics, 'cut_transport', lambda e: current.get(id(e.state)))
    counts = native.counters()
    fork = None
    for step in range(8):
        owners = near[::2] if step < 5 else near[1::2] + near[:6]  # a changed owner set from step 5
        current[id(engine.state)] = _cut_transport_over(engine, owners, step)
        if step in (2, 4, 6):
            end = plunge(engine, end, 2)
            current[id(engine.state)] = _cut_transport_over(engine, owners, step)
        if step == 3:
            fork = engine.fork()
            plunge(fork, end, 3)
        lineages = [engine] if fork is None else [engine, fork]
        for state in lineages:
            current.setdefault(id(state.state), _cut_transport_over(state, owners, step - 1))
            for a, b, r in queries(end)[:5]:
                for _ in range(2):
                    held = native.polytopes(state, a, b, r)
                    want = assert_same(state, a, b, r)
                    for name in FIELDS:
                        assert np.array_equal(getattr(held, name), getattr(want, name)), name
                # Sourced gathers (contact refinement) are answered from the same cubes.
                some = np.unique(want.owners)[step % 2::2].tolist()
                sourced, expected = native.polytopes(state, a, b, r, sources=some), reference(state, a, b, r, sources=some)
                for name in FIELDS:
                    assert np.array_equal(getattr(sourced, name), getattr(expected, name)), name
    # Owners drawn at another raster cell (deformation): the cubes they own are mapped again, then reused.
    original = rf._pairs
    stride = np.asarray(engine.scene.shape[1:]).prod()
    for shift in (0, 1, 1, 0):
        def relocated(engine, cover, shift=shift):
            spatial, sources = original(engine, cover)
            return [c + stride if shift and s % 3 == 0 else c for c, s in zip(spatial, sources)], sources
        monkeypatch.setattr(rf, '_pairs', relocated)
        for a, b, r in queries(end)[:3]:
            want = reference(engine, a, b, r)
            owners = np.unique(want.owners).tolist()  # sourced: answered by the cube cache, not the held sets
            got = native.polytopes(engine, a, b, r, sources=owners)
            for name in FIELDS:
                assert np.array_equal(getattr(got, name), getattr(want, name)), name
    monkeypatch.setattr(rf, '_pairs', original)
    cubes, = (m.cubes for m in native._mirrors.values() if m.cubes is not None)
    sizes = cubes.sizes()
    assert sizes['reused'] > 0 and sizes['built'] > 0 and sizes['mapped'] > sizes['built']
    after = native.counters()
    assert after['cubeStampBumps'] > counts['cubeStampBumps'] and after['residentHits'] > counts['residentHits']


def test_pial_closest_points_match_float_bits_in_cold_batches(monkeypatch):
    from resectionlab import surgical_world_state as world

    kernel = world.pial_closest_points_kernel()
    if kernel is None:
        pytest.skip('optional pial closest-points kernel unavailable')
    assert boundary._pial_closest_qualified(kernel)
    rng = np.random.default_rng(217)
    triangles = rng.normal(size=(193, 3, 3)) + [-4., 64., 82.]
    triangles[0, 2] = triangles[0, 1]
    for count in (1, 8, 64, 512):
        points = rng.normal(size=(count, 3)) + [-4., 64., 82.]
        points[0] = triangles[0, 0]
        actual = boundary._closest_points(points, triangles)
        with monkeypatch.context() as reference_only:
            reference_only.setattr(reference_paths, 'REFERENCE_PATHS',
                                   reference_paths.REFERENCE_PATHS | {'pial-closest-points'})
            expected = boundary._closest_points(points, triangles)
        assert actual.tobytes() == expected.tobytes()
    assert kernel(points[:, ::-1], triangles) is None
    assert boundary._closest_points(points[:, ::-1], triangles).tobytes() == (
        boundary._closest_points_reference(points[:, ::-1], triangles).tobytes())
