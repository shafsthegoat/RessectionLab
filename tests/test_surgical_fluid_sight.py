"""Fluid law revision 4: the operator observation sees through partly carved cells down to their liquid.

Generated fixtures only; no acquired anatomy. The head is turned so that ``up`` is
the grid's +k axis, the axis the axial inspection (``_visible_field``) looks down
and the closure-readiness wall sightlines leave along. A removal field (n = 4)
carves every cell of a box except a 0.25 mm sliver on its +i side, so the cavity
is made only of partial cells: 3/4 of each cell is open space, open straight
through along k, and each i-slab is its own container (the slivers close the i
faces).
"""
import numpy as np
import pytest

from resectionlab import surgical_closure_readiness as readiness
from resectionlab import surgical_effects as effects
from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_resection_assessment import _visible_field
from tests.test_surgical_fluid_container import SHAPE, act, carve, cell, declare, make_scene

UP_K = {'preset': 'supine', 'headRotationRasDeg': [-90., 0., 0.]}
DOWN_K = [1., 0., 0., 0.]          # local +z -> RAS -k
BOX_I, BOX_J = range(5, 11), range(5, 11)
FLOOR_K = 3                        # solid floor under the cavity (z cells 4..15 are partial)


def sliver_engine(revision=4):
    engine = SurgicalEngine(make_scene([]))
    act(engine, 'configure', clockRevision=1)
    act(engine, 'position', position=UP_K)
    act(engine, 'configure', steppingRevision=2, worldClockHz=20)
    declare(engine, revision)
    assert np.allclose(hydrostatic.geometry(engine).up, [0., 0., 1.])
    for i in BOX_I:
        carve(engine, (i - .5, 4.5, 3.5), (i + .25, 10.5, 15.5))
    return engine


def pool(engine, per_slab=9.):
    """9 mm3 of blood per i-slab fills its two lowest layers (6 cells x 0.75 mm2 = 4.5 mm2 of water plane)."""
    for i in BOX_I:
        c = cell(i, 7, 8)
        engine.state['fluid'][str(c)] = engine.state['fluid'].get(str(c), 0.) + per_slab
        hydrostatic.note_inflow(engine.state, c, per_slab, 'blood')
    for _ in range(80):
        hydrostatic.tick(engine, .05)


def columns():
    ids = np.asarray([i * SHAPE[1] + j for i in BOX_I for j in BOX_J], dtype=np.int64)
    return ids[:, None] * SHAPE[2] + np.arange(SHAPE[2])


def floor_cells():
    return [cell(i, j, FLOOR_K) for i in BOX_I for j in BOX_J]


def sample(engine, monkeypatch):
    monkeypatch.setattr(readiness, 'hardware_blocked', lambda engine, origins, outward: np.zeros(len(origins), bool))
    return readiness.window_sample(engine, [7.5, 7.5, 15.], 6., [0., 0., -1.], readiness.REVISION_2)


def seen(result):
    return set(readiness.from_runs(result['seenRuns']).tolist())


def drain(engine):
    slot = engine.state['slots']['left']
    slot['instrument'] = 'frazier_suction'
    for _ in range(12):
        for i in BOX_I:
            effects.apply_effect(engine, 'left', 'apply', [], np.asarray([i - .1, 7.5, 4.2]), DOWN_K, .05)
        hydrostatic.tick(engine, .05)


def test_a_pool_only_in_partial_cells_hides_the_floor_under_it_and_is_reported_as_visible_liquid():
    engine = sliver_engine()
    dry = _visible_field(engine, columns(), 0)
    # Dry: the axial view crosses the open sub-columns of twelve partial layers to the floor.
    assert dry['visibleColumns'] == 36 and dry['obscuredColumns'] == 0 and dry['pools'] == []
    assert dry['surfaceRasMm'] == pytest.approx([5., 5., FLOOR_K])
    pool(engine)
    law = engine.state[hydrostatic.FIELD]
    assert len(law['bodies']) == 6 and all(b['levelMm'] == pytest.approx(5.5, abs=1e-6) for b in law['bodies'])
    held = {int(k) for k in engine.state['fluid']}
    assert held and all(engine.occupancy()[c] != 0 for c in held)          # every wet cell is a partial cell
    wet = _visible_field(engine, columns(), 0)
    # 1.5 voxel-equivalents of blood per column: the floor is hidden, its depth UNKNOWN, the pool itself reported.
    assert wet['obscuredColumns'] == 36 and wet['visibleColumns'] == 0 and wet['centerObscured']
    assert wet['surfaceRasMm'] is None
    assert wet['mixedFluidMm3'] == pytest.approx(54., abs=1e-6) and len(wet['pools']) == 36
    survey = _visible_field(engine, columns(), 0, survey=True)
    assert all(row[2] is None for row in survey['columns'])
    drain(engine)
    assert hydrostatic.ledger_v4(engine)['outMm3']['suctionQ'] > 50.
    clear = _visible_field(engine, columns(), 0)
    assert clear['obscuredColumns'] == 0 and clear['surfaceRasMm'] == pytest.approx([5., 5., FLOOR_K])


def test_window_sightlines_cross_the_open_space_and_the_pool_hides_the_floor_until_suctioned(monkeypatch):
    engine = sliver_engine()
    floor = set(floor_cells())
    dry = sample(engine, monkeypatch)
    assert floor <= seen(dry) and dry['hiddenByLiquid'] == 0 and dry['visibleLiquidMm3'] == 0.
    pool(engine)
    wet = sample(engine, monkeypatch)
    assert not floor & seen(wet)                                   # the floor under the pool is not seen
    assert wet['hiddenByLiquid'] >= len(floor)
    assert wet['visibleLiquidMm3'] == pytest.approx(54., abs=1e-6)   # the pool in partial cells is attributed
    assert wet['visibleBloodMm3'] == pytest.approx(54., abs=1e-6)
    drain(engine)
    clear = sample(engine, monkeypatch)
    assert floor <= seen(clear) and clear['hiddenByLiquid'] == 0


def test_clear_irrigant_in_partial_cells_is_seen_through(monkeypatch):
    engine = sliver_engine()
    for i in BOX_I:
        c = cell(i, 7, 8)
        engine.state['fluid'][str(c)] = 9.
        hydrostatic.note_inflow(engine.state, c, 9., 'irrigant')
    for _ in range(80):
        hydrostatic.tick(engine, .05)
    assert _visible_field(engine, columns(), 0)['obscuredColumns'] == 36   # axial rule: any liquid voxel-equivalent
    result = sample(engine, monkeypatch)
    assert set(floor_cells()) <= seen(result) and result['visibleLiquidMm3'] == pytest.approx(54., abs=1e-6)


def test_revision_2_keeps_the_first_occupied_cell_as_the_surface():
    engine = sliver_engine(revision=2)
    dry = _visible_field(engine, columns(), 0)
    assert dry['surfaceRasMm'] == pytest.approx([5., 5., 15.])


def test_closure_wall_and_unseeable_test_use_the_open_space_under_revision_4():
    from resectionlab.surgical_fluid_container import Sight
    engine = sliver_engine()
    occupied = readiness._occupied(engine)
    wall = readiness.wall_cells(engine, occupied)
    assert len(wall) == 0                                   # no emptied cell: the raster sees no cavity at all
    sight = Sight(engine, occupied)
    extended = sight.wall(wall)
    floor = np.asarray(floor_cells(), dtype=np.int64)
    assert np.isin(floor, extended).all()
    hidden = readiness.unseeable(engine, occupied, extended, sight)
    # The floor under the open slabs is seen straight down through their open sub-samples.
    assert not hidden[np.searchsorted(extended, floor)].any()
    assert hidden.sum() < len(extended)
