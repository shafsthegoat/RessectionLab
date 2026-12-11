"""The resident-array container path of fluid law revision 4 against its reference, tick by tick.

The reference (``RESECTIONLAB_REFERENCE_PATHS=fluid-container``) answers container
queries cell by cell from the partial-cell dict and rebuilds every flood whenever the
container changes. The default path keeps resident arrays of the partial cells, joins
components with a sparse graph, memoises sub-sample elements per edited source and
keeps a flood across container changes that touch none of the cells it read. Both
must give the same quanta, bodies and ledger on every tick. Generated scenes only.
"""
import copy

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_fluid_container as container
from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from test_surgical_fluid_container import (OPEN_ROOM, assert_ledger, carve, cell, irrigate, make_engine, make_scene,
                                           operative_episode, require_recorded)


def recorded_ticks(monkeypatch, reference, run):
    """Run ``run`` with the reference or the default container path; the fluid and law after every tick."""
    original = reference_paths.use_reference
    ticks = []
    real_tick = hydrostatic.tick

    def tick(engine, dt):
        real_tick(engine, dt)
        ticks.append((dict(engine.state['fluid']), copy.deepcopy(engine.state[hydrostatic.FIELD])))
    hydrostatic._flood_cache.clear()
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'use_reference',
                      lambda name: name == container.REFERENCE if reference else original(name))
        patch.setattr(hydrostatic, 'tick', tick)
        engine = run()
    hydrostatic._flood_cache.clear()
    return ticks, engine


def assert_same(reference, fast):
    assert len(reference) == len(fast) > 0
    for n, ((fluid_a, law_a), (fluid_b, law_b)) in enumerate(zip(reference, fast)):
        assert fluid_a == fluid_b, n
        assert law_a == law_b, n


def test_the_operative_episode_is_identical_on_every_tick(monkeypatch):
    leak = {'id': 'generated-leak', 'cell': cell(12, 5, 7), 'rateMm3PerSecond': 4., 'coagulationExposure': 1e9,
            'patent': True}

    def run():
        engine = make_engine(make_scene(OPEN_ROOM, sources=[leak]))
        require_recorded(engine)
        operative_episode(engine)
        return engine
    reference, engine_a = recorded_ticks(monkeypatch, True, run)
    fast, engine_b = recorded_ticks(monkeypatch, False, run)
    assert len(fast) >= 40
    assert_same(reference, fast)
    assert engine_a.state_id == engine_b.state_id


@pytest.mark.parametrize('seed', [0, 2, 3])
def test_a_randomized_carve_bleed_suction_sequence_is_identical_on_every_tick(monkeypatch, seed):
    def run():
        rng = np.random.default_rng(seed)
        engine = make_engine(make_scene([np.s_[6:10, 9:16, 6:10]]))
        carve(engine, (4.6, 3.3, 4.6), (11.4, 9.5, 11.4))
        for n in range(90):
            roll = rng.random()
            if roll < .35:
                # A sub-sample box carved into the wall or floor (sub-sample aligned at n = 4).
                lo = np.round(rng.uniform((3., 1.5, 3.), (11., 8., 11.)) * 4) / 4
                carve(engine, lo, lo + np.round(rng.uniform(.25, 1.5, 3) * 4) / 4)
            if roll < .7:
                where = cell(int(rng.integers(5, 11)), int(rng.integers(4, 8)), int(rng.integers(5, 11)))
                if container.container_lookup(engine).many(np.asarray([where]))[0]:
                    engine.state['fluid'][str(where)] = engine.state['fluid'].get(str(where), 0.) + .5
                    hydrostatic.note_inflow(engine.state, where, .5, 'blood')
            elif roll < .85:
                taken, _ = hydrostatic.aperture_aspirate(engine, np.array([8., rng.uniform(3.5, 7.), 8.]),
                                                         np.array([0., -1., 0.]), .96, .6)
                engine.state['fluidRemovedMm3'] += taken
                hydrostatic.note_removal(engine.state, taken)
            else:
                irrigate(engine, cell(8, 8, 8), 1.)
            hydrostatic.tick(engine, .05)
            assert_ledger(engine)
        return engine
    reference, _ = recorded_ticks(monkeypatch, True, run)
    kept = hydrostatic._counters['floodsKeptAcrossContainerChange']
    fast, engine = recorded_ticks(monkeypatch, False, run)
    assert hydrostatic._counters['floodsKeptAcrossContainerChange'] > kept      # the reuse path ran
    assert_same(reference, fast)
    assert max(len(fluid) for fluid, _ in fast) > 50                             # a real pool, not a puddle
    assert hydrostatic.ledger_v4(engine)['diagnosticCount'] == 0


def container_kernel():
    from resectionlab import surgical_world_state as world_state
    return getattr(world_state.native_module(), 'priority_flood_container', None)


def compare_floods(engine, kernel, seeds, needs):
    """The native container flood against ``_flood`` with the container lookup: every field, every seed."""
    geo = hydrostatic.geometry(engine)
    capacity_q = engine.state[hydrostatic.FIELD]['capacityQ']
    compared = 0
    for seed in seeds:
        for need in needs:
            python = container.container_lookup(engine)
            trace = [seed]
            if not python.scalar()(seed):
                continue
            expected = hydrostatic._flood(geo, seed, need, capacity_q, python.scalar(trace), False, None, python.link,
                                          python.key_height())
            native = container.container_lookup(engine)
            partial_cells, lifts, words, full, extend = native.kernel_arrays()
            target = min(hydrostatic.FLOOD_LIMIT + 1, hydrostatic._flood_target(need, capacity_q))
            cells, z, theta, end, end_level, inspected = kernel(
                geo.zi, geo.zj, geo.zk, geo.h0, geo.thickness / 2., seed, target, hydrostatic.FLOOD_LIMIT,
                hydrostatic.DESCENT_LIMIT, hydrostatic.EPS, native.memo, native.tag, native.blocked,
                hydrostatic.FreeLookup.scalar(native), partial_cells, lifts, words, full, extend)
            assert cells.tolist() == expected.cells.tolist()
            assert z.tolist() == expected.z.tolist() and theta.tolist() == expected.theta.tolist()
            assert (end, end_level) == (expected.end, expected.end_level)
            assert inspected.tolist() == np.unique(np.asarray(trace, dtype=np.int64)).tolist()
            compared += 1
    return compared


def test_the_native_container_flood_matches_the_python_flood_on_carved_partial_cells():
    kernel = container_kernel()
    if kernel is None:
        pytest.skip('optional _world_cpp without priority_flood_container (python -m resectionlab.build_world_native)')
    rng = np.random.default_rng(7)
    engine = make_engine(make_scene([np.s_[6:10, 9:16, 6:10]]))
    carve(engine, (4.6, 3.3, 4.6), (11.4, 9.5, 11.4))
    for _ in range(12):
        lo = np.round(rng.uniform((3., 1.5, 3.), (11., 8., 11.)) * 4) / 4
        carve(engine, lo, lo + np.round(rng.uniform(.25, 1.5, 3) * 4) / 4)
    seeds = [cell(i, j, k) for i in range(4, 12, 2) for j in range(2, 10) for k in range(4, 12, 3)]
    needs = [hydrostatic.SCALE // 2, 40 * hydrostatic.SCALE, 400 * hydrostatic.SCALE]
    assert compare_floods(engine, kernel, seeds, needs) > 100


def test_the_native_container_flood_matches_the_python_flood_on_the_pia_clipped_boundary():
    kernel = container_kernel()
    if kernel is None:
        pytest.skip('optional _world_cpp without priority_flood_container (python -m resectionlab.build_world_native)')
    from registered_cortex_coupon import registered_cortex
    from test_surgical_fluid_pia import carved, grid_cell
    from resectionlab import surgical_removal_field as rf
    scene, _ = registered_cortex(84.2)
    engine = carved(scene)
    edited = sorted(int(c) for c in rf.state(engine)['cells'])
    assert container.container_lookup(engine).pia
    needs = [hydrostatic.SCALE // 8, hydrostatic.SCALE, 30 * hydrostatic.SCALE]
    assert compare_floods(engine, kernel, edited, needs) > 10


def test_the_verified_cache_fingerprint_is_unchanged_by_a_revision_4_episode():
    """Run-time memos and counters of revision 4 are lower-case: no fingerprinted constant changes."""
    from resectionlab import surgical_verified_cache as verified
    from resectionlab.surgical_resection_assessment import _visible_field
    before = verified.implementation_fingerprint()
    assert before is not None, verified.__dict__.get('_last_unavailable')
    leak = {'id': 'generated-leak', 'cell': cell(12, 5, 7), 'rateMm3PerSecond': 4., 'coagulationExposure': 1e9,
            'patent': True}
    engine = make_engine(make_scene(OPEN_ROOM, sources=[leak]))
    require_recorded(engine)
    operative_episode(engine)
    columns = np.arange(16 * 16, dtype=np.int64)[:, None] * 16 + np.arange(16)
    _visible_field(engine, columns, 0)
    assert hydrostatic._counters['floods'] > 0
    assert verified.implementation_fingerprint() == before


class _Located:
    """The two engine members ``surgical_removal_field.locations`` reads: the scene's labels and the occupancy."""

    def __init__(self, labels, owner):
        self.scene = type('Scene', (), {'labels': labels})()
        self._owner = owner

    def occupancy(self):
        return self._owner


def _random_material(rng, shape=(7, 6, 5)):
    from resectionlab.surgical_occupancy import MaterialOccupancy
    size = int(np.prod(shape))
    labels = (rng.random(shape) < .8).astype(np.int16)
    cleared = set(rng.choice(size, size // 4, replace=False).tolist())
    # Moved keys may share an owner (several cells answer one source) and may sit on cleared or empty cells.
    moved = {int(k): int(rng.integers(0, size)) + 1 for k in rng.choice(size, size // 6, replace=False)}
    for k in rng.choice(size, 6, replace=False).tolist():
        moved[int(k)] = moved[next(iter(moved))]
    memberships = {int(c): [int(o) for o in rng.choice(size, int(rng.integers(2, 4)), replace=False)]
                   for c in rng.choice(size, size // 10, replace=False)}
    return labels, MaterialOccupancy(labels, cleared, moved, memberships)


def _random_shifted(rng, shape=(7, 6, 5)):
    from resectionlab.surgical_brain_shift import ShiftMap, ShiftedOccupancy
    size = int(np.prod(shape))
    labels = (rng.random(shape) < .8).astype(np.int16)
    shift = object.__new__(ShiftMap)
    shift.members = {int(c): tuple(int(o) for o in rng.choice(size, int(rng.integers(2, 4)), replace=False))
                     for c in rng.choice(size, size // 8, replace=False)}
    locations = rng.choice(size, size // 3, replace=False).astype(np.int64)
    # Sparse owners: a vacated cell (0), a forward claim, an inverse-field fill of an already claimed source.
    owners = np.where(rng.random(len(locations)) < .15, 0, rng.integers(0, size, len(locations)) + 1).astype(np.int64)
    owners[:5] = owners[5]
    shift._publish(locations, owners)
    cleared = set(rng.choice(size, size // 4, replace=False).tolist())
    cleared.update(o for owners_ in list(shift.members.values())[:4] for o in owners_[:1])
    moved = {int(k): int(rng.integers(0, size)) + 1 for k in rng.choice(size, size // 7, replace=False)}
    memberships = {int(c): [int(rng.integers(0, size))] for c in rng.choice(size, 3, replace=False)}
    return labels, ShiftedOccupancy(labels, cleared, moved, memberships, shift, np.zeros(4, dtype=np.int64))


@pytest.mark.parametrize('seed', range(8))
@pytest.mark.parametrize('build', [_random_material, _random_shifted])
def test_source_cells_equal_the_full_raster_scan_of_the_removal_field(seed, build):
    """``source_cells`` reads only the cells that can hold a source; ``locations`` scans every raster cell."""
    from resectionlab import surgical_removal_field as rf
    rng = np.random.default_rng(seed)
    labels, owner = build(rng)
    engine = _Located(labels, owner)
    everything = list(range(labels.size))
    expected = rf.locations(engine, everything)
    assert container.source_cells(engine, everything) == expected
    # One source at a time: then only that source's holders are read (all of them together cover the raster).
    for s in everything:
        assert container.source_cells(engine, [s]) == {s: expected[s]}, s
    some = sorted(set(rng.choice(labels.size, 9).tolist()))
    assert container.source_cells(engine, some) == {s: expected[s] for s in some}
    # Highest holder, membership fallback and unplaced sources all occur in these scenes.
    assert any(v is None for v in expected.values()) and any(v not in (None, s) for s, v in expected.items())


def test_source_cells_fall_back_to_the_scan_for_an_unknown_owner_and_under_the_reference(monkeypatch):
    from resectionlab import surgical_removal_field as rf
    labels, owner = _random_material(np.random.default_rng(5))
    calls = []
    real = rf.locations
    monkeypatch.setattr(rf, 'locations', lambda engine, sources: calls.append(len(sources)) or real(engine, sources))
    plain = np.asarray(owner.values_many(np.arange(labels.size)))  # an indexable without a known owner type
    engine = _Located(labels, plain)
    assert container.source_cells(engine, [1, 2, 3]) == real(engine, [1, 2, 3])
    assert calls == [3]
    engine = _Located(labels, owner)
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference',
                        lambda name: name == container.LOCATIONS_REFERENCE or original(name))
    assert container.source_cells(engine, [4, 5]) == real(engine, [4, 5])
    assert calls == [3, 2]
