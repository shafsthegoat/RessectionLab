"""Fluid law revision 2 (surgical_fluid_hydrostatic): hydrostatic fill-and-spill per body.

Generated fixtures only; no acquired anatomy. Supine puts ``up`` along +j, so
small j is low; a head rotation about z tilts it toward +i.
"""
import json
import math
import os
import subprocess
import sys

import numpy as np
import pytest

from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from resectionlab import surgical_world_clock as world_clock
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene

Q = [0., 0., 0., 1.]
SCALE = hydrostatic.SCALE


def make_scene(shape, free, *, sources=()):
    labels = np.ones(shape, np.uint16)
    for box in free:
        labels[box] = 0
    properties = {'tissuePhysicsV2': default_profile()}
    if sources:
        properties['bleedingSources'] = [dict(s) for s in sources]
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'generated tissue', 'material': 'soft_tissue'}],
                         {'kind': 'generated fluid-law fixture; no acquired anatomy'}, properties)


def test_sparse_flood_prefill_warms_the_previous_trace_and_preserves_misses():
    scene = make_scene((32, 16, 12), [(slice(1, 16), slice(None), slice(None))])
    engine = make_engine(scene)
    geo = hydrostatic.geometry(engine)
    trace = np.ravel_multi_index(([2, 28], [2, 13], [2, 9]), geo.shape)
    blocked = trace[:1]
    lookup = hydrostatic.FreeLookup(engine, engine.occupancy(), blocked)
    lookup.prefill_box(geo, trace, 2, sparse=True)
    memo = lookup.memo
    assert np.count_nonzero((memo >> 1) == lookup.tag) == 14
    assert np.all((memo[trace] >> 1) == lookup.tag)

    grid = np.arange(scene.labels.size, dtype=np.int64)
    scalar = lookup.scalar()
    expected = (scene.labels.ravel() == 0) & (grid != blocked[0])
    assert np.array_equal(np.asarray([scalar(cell) for cell in grid.tolist()]), expected)


def act(engine, operation, *, duration=.1, **fields):
    result = engine.step({'slot': 'left', 'operation': operation, 'duration': duration, **fields})
    assert result['status'] == 'accepted', result
    return result


def make_engine(scene, *, rate=20, position=None, law=True):
    engine = SurgicalEngine(scene)
    act(engine, 'configure', clockRevision=1)
    act(engine, 'position', position=position or {'preset': 'supine'})
    act(engine, 'configure', steppingRevision=2, worldClockHz=rate)
    if law:
        act(engine, 'configure', fluidLawRevision=2)
    return engine


def cell(shape, i, j, k):
    return int(np.ravel_multi_index((i, j, k), shape))


def pour(engine, cells, amount):
    """Liquid placed by a test writer (counted as an unattributed gain at the next tick)."""
    for c in cells:
        key = str(c)
        engine.state['fluid'][key] = engine.state['fluid'].get(key, 0.) + amount


def wait(engine, seconds):
    while seconds > 1e-9:
        step = min(seconds, 30.)
        act(engine, 'inspect', duration=step)
        seconds -= step


def ledger_balance(engine):
    law = engine.state[hydrostatic.FIELD]
    L = law['ledger']
    held = sum(b['volumeQ'] for b in law['bodies'])
    expected = (L['initialQ'] + L['bloodInQ'] + L['irrigantInQ'] + L['unattributedInQ'] - L['removedQ']
                - L['spilledQ'] - L['displacedOutQ'])
    blood = sum(b['bloodQ'] for b in law['bodies'])
    expected_blood = L['initialBloodQ'] + L['bloodInQ'] - L['removedBloodQ'] - L['spilledBloodQ'] - L['displacedOutBloodQ']
    present = math.fsum(engine.state['fluid'].values())
    return held, expected, blood, expected_blood, present


def assert_exact(engine):
    held, expected, blood, expected_blood, present = ledger_balance(engine)
    assert held == expected and blood == expected_blood
    assert present * SCALE == held          # the dict holds exactly the bodies' quanta
    capacity = engine.state[hydrostatic.FIELD]['capacityQ'] / SCALE
    assert all(0. < v <= capacity for v in engine.state['fluid'].values())
    for body in engine.state[hydrostatic.FIELD]['bodies']:
        assert 0 <= body['bloodQ'] <= body['volumeQ']


def surface_heights(engine, cells_filter=None, film=.01):
    """Open-top surface heights (supine: up = +j; the cell above is (i, j+1, k))."""
    shape = engine.scene.shape
    fluid = {int(k): v for k, v in engine.state['fluid'].items()}
    occupancy = engine.occupancy()
    out = []
    for c, v in fluid.items():
        if v < film or (cells_filter is not None and c not in cells_filter):
            continue
        i, j, k = np.unravel_index(c, shape)
        above = cell(shape, i, j + 1, k)
        if occupancy[above] or fluid.get(above, 0.) >= film:
            continue
        out.append(j + min(1., v) - .5)
    return np.asarray(out)


# ---------------------------------------------------------------------------
# Fixtures

U_SHAPE = (20, 30, 6)
U_FREE = [np.s_[3:6, 4:22, 1:5], np.s_[13:16, 4:22, 1:5], np.s_[3:16, 4:7, 1:5]]   # two arms joined at the floor


def u_engine(**kw):
    return make_engine(make_scene(U_SHAPE, U_FREE), **kw)


def test_without_the_declaration_nothing_changes():
    engine = u_engine(law=False)
    assert hydrostatic.FIELD not in engine.state
    with pytest.raises(ValueError):
        engine._validate({'slot': 'left', 'operation': 'inspect', 'fluidLawRevision': 2})


def test_declaration_requires_stepping_revision_2():
    engine = make_engine(make_scene(U_SHAPE, U_FREE), law=False)
    fresh = SurgicalEngine(engine.scene)
    act(fresh, 'configure', clockRevision=1)
    act(fresh, 'position', position={'preset': 'supine'})
    assert fresh.step({'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 2})['status'] != 'accepted'
    assert fresh.step({'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 1})['status'] != 'accepted'


def test_local_transport_keeps_a_pulse_in_the_chute_until_it_can_reach_the_outlet():
    shape = (7, 108, 7)
    scene = make_scene(shape, [np.s_[3, :106, 3]])
    inventories = []
    for hz in (20, 40, 80, 160):
        engine = make_engine(scene, rate=hz, law=False)
        act(engine, 'configure', fluidLawRevision=3)
        inlet = cell(shape, 3, 100, 3)
        pour(engine, [inlet], 1.375)
        hydrostatic.note_inflow(engine.state, inlet, .875, 'irrigant')
        hydrostatic.note_inflow(engine.state, inlet, .5, 'blood')
        for _ in range(hz // 5):
            hydrostatic.tick(engine, 1 / hz)
            assert_exact(engine)
        wet = engine.state['fluid']
        assert wet and min(np.unravel_index(int(c), shape)[1] for c in wet) >= 68
        assert engine.state[hydrostatic.FIELD]['ledger']['spilledQ'] == 0
        inventories.append(dict(wet))
    assert inventories == [inventories[0]] * len(inventories)


def test_local_transport_spills_at_an_open_exit_and_respects_retained_material():
    shape = (7, 12, 7)
    scene = make_scene(shape, [np.s_[3, :5, 3], np.s_[3, 6:11, 3]])
    engine = make_engine(scene, rate=40, law=False)
    act(engine, 'configure', fluidLawRevision=3)
    above = cell(shape, 3, 8, 3)
    pour(engine, [above], .5)
    hydrostatic.note_inflow(engine.state, above, .25, 'blood')
    for _ in range(20):
        hydrostatic.tick(engine, .025)
        assert_exact(engine)
    ledger = engine.state[hydrostatic.FIELD]['ledger']
    assert ledger['spilledQ'] == 0
    assert min(np.unravel_index(int(c), shape)[1] for c in engine.state['fluid']) >= 6
    retained = cell(shape, 3, 5, 3)
    engine.state['removed'] = [retained]
    engine._occupancy_cache = None
    for _ in range(320):
        hydrostatic.tick(engine, .025)
        assert_exact(engine)
    assert ledger['spilledQ'] > 0
    assert ledger['spilledBloodQ'] > 0
    assert sum(engine.state['fluid'].values()) < .02


def test_local_transport_settles_both_sides_of_a_closed_cavity():
    engine = u_engine(law=False, rate=40)
    act(engine, 'configure', fluidLawRevision=3)
    pour(engine, [cell(U_SHAPE, i, j, k) for i in (3, 4, 5) for j in (4, 5) for k in (1, 2, 3, 4)], .25)
    for _ in range(200):
        hydrostatic.tick(engine, .025)
        assert_exact(engine)
    law = engine.state[hydrostatic.FIELD]
    assert law['ledger']['spilledQ'] == 0
    assert any(np.unravel_index(int(c), U_SHAPE)[0] >= 13 for c in engine.state['fluid'])
    assert sum(engine.state['fluid'].values()) == 6.
    assert np.ptp(surface_heights(engine)) < .003


def test_local_transport_does_not_mix_separate_bodies_sharing_a_future_basin():
    shape = (7, 35, 7)
    scene = make_scene(shape, [np.s_[3, 2:33, 3]])
    engine = make_engine(scene, rate=40, law=False)
    act(engine, 'configure', fluidLawRevision=3)
    blood = cell(shape, 3, 23, 3)
    clear = cell(shape, 3, 11, 3)
    pour(engine, [blood, clear], .25)
    hydrostatic.note_inflow(engine.state, blood, .25, 'blood')
    hydrostatic.note_inflow(engine.state, clear, .25, 'irrigant')
    hydrostatic.tick(engine, .025)
    assert_exact(engine)
    assert sorted(b['bloodQ'] / b['volumeQ'] for b in engine.state[hydrostatic.FIELD]['bodies']) == [0., 1.]


def test_local_transport_accounts_for_mixed_partial_aspiration():
    shape = (7, 20, 7)
    scene = make_scene(shape, [np.s_[3, 3:18, 3]])
    engine = make_engine(scene, rate=40, law=False)
    act(engine, 'configure', fluidLawRevision=3)
    source = cell(shape, 3, 3, 3)
    pour(engine, [source], .5)
    hydrostatic.note_inflow(engine.state, source, .25, 'blood')
    hydrostatic.note_inflow(engine.state, source, .25, 'irrigant')
    hydrostatic.tick(engine, .025)
    assert_exact(engine)
    take, remaining = hydrostatic.aspirate(engine, [source], .125)
    assert take == .125 and remaining == 0.
    hydrostatic.tick(engine, .025)
    assert_exact(engine)
    law = engine.state[hydrostatic.FIELD]
    assert law['ledger']['removedQ'] / SCALE == .125
    assert law['ledger']['removedBloodQ'] / SCALE == .0625
    assert sum(b['volumeQ'] for b in law['bodies']) / SCALE == .375
    assert sum(b['bloodQ'] for b in law['bodies']) / SCALE == .1875


def test_u_shaped_cavity_fills_level_on_both_arms():
    engine = u_engine()
    left_arm = [cell(U_SHAPE, i, j, k) for i in range(3, 6) for j in range(14, 20) for k in range(1, 5)]
    pour(engine, left_arm, 1.)        # 72 mm3 high in the left arm only; the floor channel holds 39
    wait(engine, 3.)
    assert_exact(engine)
    right = {cell(U_SHAPE, i, j, k) for i in range(13, 16) for j in range(4, 22) for k in range(1, 5)}
    left = {cell(U_SHAPE, i, j, k) for i in range(3, 6) for j in range(4, 22) for k in range(1, 5)}
    l, r = surface_heights(engine, left), surface_heights(engine, right)
    assert len(l) == 12 and len(r) == 12
    assert np.ptp(np.concatenate([l, r])) < 1e-3
    # Both arms hold the same liquid above the channel: the level is shared.
    body, = engine.state[hydrostatic.FIELD]['bodies']
    assert abs(body['levelMm'] - float(l.mean())) < 1e-3   # identity affine: height is j
    over = [v for v in engine.state['fluid'].values() if v > 1.]
    assert not over


TILT_SHAPE = (40, 16, 6)
TILT_FREE = [np.s_[2:38, 2:10, 1:5]]
TILTED = {'preset': 'supine', 'headRotationRasDeg': [0., 0., 20.]}   # up leans toward +i: low end at small i


def slug_engine(rate):
    engine = make_engine(make_scene(TILT_SHAPE, TILT_FREE), rate=rate, position=TILTED)
    slug = [cell(TILT_SHAPE, i, j, k) for i in range(30, 37) for j in range(2, 5) for k in range(1, 5)]
    pour(engine, slug, 1.)            # 84 mm3 at the high end
    return engine


def test_released_slug_reaches_the_low_point_takes_time_and_stays_level():
    engine = slug_engine(20)
    geo = hydrostatic.geometry(engine)

    def centroid():
        cells = np.asarray([int(k) for k in engine.state['fluid']]); v = np.asarray(list(engine.state['fluid'].values()))
        return float((geo.heights(cells) * v).sum() / v.sum())
    act(engine, 'inspect', duration=.05)
    early = centroid()
    wait(engine, .2)
    middle = centroid()
    wait(engine, 3.)
    late = centroid()
    assert early > middle > late                    # the liquid takes simulated time to descend
    assert_exact(engine)
    body, = engine.state[hydrostatic.FIELD]['bodies']
    assert body['equilibriumGapQ'] * 1000 <= body['volumeQ']
    cells = np.asarray([int(k) for k in engine.state['fluid']])
    v = np.asarray(list(engine.state['fluid'].values()))
    i = np.unravel_index(cells, TILT_SHAPE)[0]
    assert i.min() == 2 and i.max() < 20               # collected at the low end
    partial = (v > .01) & (v < .99)
    surface = geo.heights(cells[partial]) + (v[partial] - .5) * geo.thickness
    assert np.ptp(surface) < 1e-3                    # a level free surface along up
    assert abs(float(surface.mean()) - body['levelMm']) < 1e-3
    wait(engine, 2.)
    assert centroid() == pytest.approx(late, abs=1e-6)   # and it stays there


SADDLE_SHAPE = (30, 20, 5)
# Basin A (i 3-8, floor j 4) and basin B (i 12-18, floor j 3) under a common chamber
# (j 10-13); a mouth channel from the chamber (floor j 12) runs out to the grid border at i = 29.
SADDLE_FREE = [np.s_[3:9, 4:11, 1:4], np.s_[12:19, 3:11, 1:4], np.s_[3:19, 10:14, 1:4], np.s_[19:30, 12:14, 1:4]]
SOURCE = {'id': 'generated-basin-a-source', 'cell': None, 'rateMm3PerSecond': 60.}


def saddle_engine(rate=20):
    source = dict(SOURCE, cell=cell(SADDLE_SHAPE, 5, 4, 2))
    return make_engine(make_scene(SADDLE_SHAPE, SADDLE_FREE, sources=[source]), rate=rate)


def basin_volumes(engine):
    a = b = rest = 0.
    for key, v in engine.state['fluid'].items():
        i, j, k = np.unravel_index(int(key), SADDLE_SHAPE)
        if j < 10 and 3 <= i < 9:
            a += v
        elif j < 10 and 12 <= i < 19:
            b += v
        else:
            rest += v
    return a, b, rest


def test_filling_past_a_saddle_spills_into_the_next_basin_then_out_of_the_mouth():
    engine = saddle_engine()
    cap_a, cap_b = 6 * 6 * 3, 7 * 7 * 3            # cells below the ridge top (j < 10)
    wait(engine, 1.5)                                 # 90 mm3 < A's 108
    a, b, rest = basin_volumes(engine)
    assert b == 0 and rest == 0 and a == pytest.approx(engine.state['fluidAddedMm3'], abs=1e-4)
    wait(engine, 2.5)                                 # 240 mm3: A full to its sill, the rest in B
    a, b, rest = basin_volumes(engine)
    assert a == pytest.approx(cap_a, abs=2.) and 0 < b < cap_b
    body = max(engine.state[hydrostatic.FIELD]['bodies'], key=lambda r: r['volumeQ'])
    spilled_before = engine.state[hydrostatic.FIELD]['ledger']['spilledQ']
    assert spilled_before == 0
    wait(engine, 6.)                                  # 600 mm3: past the mouth sill
    ledger = engine.state[hydrostatic.FIELD]['ledger']
    assert ledger['spilledQ'] > 0
    assert engine.state['fluidEscapedMm3'] == pytest.approx(ledger['spilledQ'] / SCALE, abs=1e-9)
    assert_exact(engine)
    added = engine.state['fluidAddedMm3']
    present = math.fsum(engine.state['fluid'].values())
    assert present + ledger['spilledQ'] / SCALE == pytest.approx(added, abs=1e-3)
    # The level stands at the mouth sill (floor of the channel, j = 12, bottom face at 11.5).
    body = max(engine.state[hydrostatic.FIELD]['bodies'], key=lambda r: r['volumeQ'])
    assert 11.5 - 1e-6 <= body['levelMm'] <= 12.5
    assert all(v <= 1. for v in engine.state['fluid'].values())


LONG_TICKS = 100_000 if os.environ.get('RESECTIONLAB_FLUID_LAW_LONG') == '1' else 10_000


def test_capacity_never_exceeded_and_exact_conservation_over_1e5_ticks():
    """10^5 ticks (``RESECTIONLAB_FLUID_LAW_LONG=1``; 10^4 by default) of the law itself with a
    bleeding inflow, an irrigant inflow and suction-like removal."""
    engine = u_engine()
    rng = np.random.default_rng(7)
    law = engine.state[hydrostatic.FIELD]
    left_floor = [cell(U_SHAPE, i, 5, k) for i in range(3, 6) for k in range(1, 5)]
    right_floor = [cell(U_SHAPE, i, 5, k) for i in range(13, 16) for k in range(1, 5)]
    capacity = law['capacityQ'] / SCALE
    for tick in range(LONG_TICKS):
        if tick % 3 == 0:
            c = left_floor[tick % len(left_floor)]
            amount = float(rng.uniform(0., .02))
            engine.state['fluid'][str(c)] = engine.state['fluid'].get(str(c), 0.) + amount
            hydrostatic.note_inflow(engine.state, c, amount, 'blood')
        if tick % 5 == 0:
            c = right_floor[tick % len(right_floor)]
            amount = float(rng.uniform(0., .02))
            engine.state['fluid'][str(c)] = engine.state['fluid'].get(str(c), 0.) + amount
            hydrostatic.note_inflow(engine.state, c, amount, 'irrigant')
        if tick % 7 == 0 and engine.state['fluid']:
            hydrostatic.aspirate(engine, [int(next(iter(engine.state['fluid'])))], float(rng.uniform(0., .03)))
        hydrostatic.tick(engine, .05)
        if tick % 1_000 == 0:
            assert max(engine.state['fluid'].values(), default=0.) <= capacity
            assert_exact(engine)
    assert_exact(engine)
    assert max(engine.state['fluid'].values()) <= capacity
    assert law['ledger']['bloodInQ'] > 0 and law['ledger']['irrigantInQ'] > 0 and law['ledger']['removedQ'] > 0


TWO_POCKETS = (24, 16, 5)
POCKETS_FREE = [np.s_[2:8, 2:8, 1:4], np.s_[12:18, 2:8, 1:4]]
WALL = [(i, j, k) for i in range(8, 12) for j in range(2, 4) for k in range(1, 4)]


def test_blood_share_per_body_under_inflow_dilution_merge_and_split():
    source = {'id': 'generated-pocket-bleed', 'cell': cell(TWO_POCKETS, 4, 2, 2), 'rateMm3PerSecond': 20.}
    engine = make_engine(make_scene(TWO_POCKETS, POCKETS_FREE, sources=[source]))
    irrigated = [cell(TWO_POCKETS, 15, 2, k) for k in range(1, 4)]
    for _ in range(20):                               # irrigation into pocket 2 through the writer hook
        for c in irrigated:
            engine.state['fluid'][str(c)] = engine.state['fluid'].get(str(c), 0.) + .5
            hydrostatic.note_inflow(engine.state, c, .5, 'irrigant')
        act(engine, 'inspect', duration=.1)
    assert_exact(engine)
    bodies = sorted(engine.state[hydrostatic.FIELD]['bodies'], key=lambda b: b['seedCell'])
    assert len(bodies) == 2
    bleeding, irrigant = bodies
    # Only blood entered pocket 1 after the declaration (the 2 mm3 present before it were adopted
    # with the ledger's field-wide estimate, here 0: no vessel-bleeding deposits).
    assert bleeding['volumeQ'] - bleeding['bloodQ'] == engine.state[hydrostatic.FIELD]['ledger']['initialQ']
    assert irrigant['bloodQ'] == 0                            # only irrigant entered pocket 2
    # Merge: open the wall between the pockets (removal enlarges the cavity).
    b1, b2 = bleeding['bloodQ'], irrigant['bloodQ']
    engine.state['removed'] = sorted(engine.state['removed'] + [cell(TWO_POCKETS, *ijk) for ijk in WALL])
    blood_in = engine.state[hydrostatic.FIELD]['ledger']['bloodInQ']
    hydrostatic.tick(engine, .05)
    merged, = engine.state[hydrostatic.FIELD]['bodies']
    # Merging adds the parts' blood exactly (no inflow was noted since the last tick).
    assert engine.state[hydrostatic.FIELD]['ledger']['bloodInQ'] == blood_in
    assert merged['bloodQ'] == b1 + b2
    share = merged['bloodQ'] / merged['volumeQ']
    assert 0.2 < share < 0.8
    assert_exact(engine)
    # Split: a declared obstacle wall divides the pool; both parts keep the mixture.
    for _ in range(80):
        hydrostatic.tick(engine, .05)
    divider = np.asarray(sorted(cell(TWO_POCKETS, i, j, k) for i in range(9, 11) for j in range(0, 16) for k in range(5)),
                         dtype=np.int64)
    original = hydrostatic.object_cells
    hydrostatic.object_cells = lambda e: divider
    try:
        hydrostatic.tick(engine, .05)
    finally:
        hydrostatic.object_cells = original
    parts = engine.state[hydrostatic.FIELD]['bodies']
    assert len(parts) == 2
    shares = [p['bloodQ'] / p['volumeQ'] for p in parts]
    assert abs(shares[0] - shares[1]) < 1e-3
    assert_exact(engine)


def test_suction_removes_at_the_body_share_and_draws_down_the_surface():
    engine = u_engine()
    left = [cell(U_SHAPE, i, j, k) for i in range(3, 6) for j in range(4, 12) for k in range(1, 5)]
    for c in left:
        engine.state['fluid'][str(c)] = 1.
        hydrostatic.note_inflow(engine.state, c, 1., 'blood' if c % 2 else 'irrigant')
    wait(engine, 3.)
    body, = engine.state[hydrostatic.FIELD]['bodies']
    share = body['bloodQ'] / body['volumeQ']
    level = body['levelMm']
    mouth = [cell(U_SHAPE, 14, 4, 2)]          # on the floor under the right arm, under the surface
    taken, rest = hydrostatic.aspirate(engine, mouth, 20.)
    assert taken == pytest.approx(20.) and rest == 0.
    hydrostatic.tick(engine, .05)
    after, = engine.state[hydrostatic.FIELD]['bodies']
    ledger = engine.state[hydrostatic.FIELD]['ledger']
    assert ledger['removedQ'] == round(20. * SCALE)
    assert ledger['removedBloodQ'] == pytest.approx(share * 20. * SCALE, abs=2)
    assert after['levelMm'] < level
    assert_exact(engine)


def test_gravity_direction_follows_the_patient_position():
    engine = u_engine()
    pour(engine, [cell(U_SHAPE, i, 5, k) for i in range(3, 16) for k in range(1, 5)], 1.)
    wait(engine, 2.)
    js = [np.unravel_index(int(k), U_SHAPE)[1] for k in engine.state['fluid']]
    assert max(js) <= 6                                   # supine: on the floor channel
    act(engine, 'position', position={'preset': 'prone'})  # up is now -j: the arms' closed tops are low
    wait(engine, 3.)
    ijk = [np.unravel_index(int(k), U_SHAPE) for k in engine.state['fluid']]
    assert min(j for _, j, _ in ijk) >= 12               # the arms' closed ends (j = 21) are the new floor
    assert {i < 10 for i, _, _ in ijk} == {True, False}   # the channel is now a ridge: two bodies, one per arm
    assert len(engine.state[hydrostatic.FIELD]['bodies']) == 2
    assert_exact(engine)


def test_displacement_by_an_obstacle_raises_the_level():
    engine = u_engine()
    pour(engine, [cell(U_SHAPE, i, j, k) for i in range(3, 16) for j in (5, 6) for k in range(1, 5)], 1.)
    wait(engine, 2.)
    before, = engine.state[hydrostatic.FIELD]['bodies']          # 104 mm3: level 5.5
    # A patty stand-in on the channel floor, submerged (the pool stays connected over it).
    patty = np.asarray(sorted(cell(U_SHAPE, i, j, k) for i in range(7, 12) for j in range(4, 5) for k in range(1, 5)),
                       dtype=np.int64)
    original = hydrostatic.object_cells
    hydrostatic.object_cells = lambda e: patty
    try:
        for _ in range(60):
            hydrostatic.tick(engine, .05)
        after, = engine.state[hydrostatic.FIELD]['bodies']
        # 20 displaced voxels over the 52-cell water plane of the channel: about 0.38 mm higher.
        assert after['levelMm'] - before['levelMm'] == pytest.approx(20 / 52, abs=.02)
        assert not set(map(str, patty.tolist())) & set(engine.state['fluid'])
        assert after['volumeQ'] == before['volumeQ']
        assert_exact(engine)
    finally:
        hydrostatic.object_cells = original


def test_removal_enlarges_the_body_and_its_level_falls():
    engine = u_engine()
    pour(engine, [cell(U_SHAPE, i, 5, k) for i in range(3, 16) for k in range(1, 5)], 1.)
    wait(engine, 2.)
    before, = engine.state[hydrostatic.FIELD]['bodies']
    floor = [cell(U_SHAPE, i, 3, k) for i in range(3, 16) for k in range(1, 5)]   # tissue under the channel
    engine.state['removed'] = sorted(engine.state['removed'] + floor)
    wait(engine, 3.)
    after, = engine.state[hydrostatic.FIELD]['bodies']
    assert after['levelMm'] < before['levelMm'] - .5
    assert_exact(engine)


def _scenario_state_id():
    engine = saddle_engine()
    wait(engine, 4.)
    return engine.state_id


def test_deterministic_across_runs_and_processes():
    first = _scenario_state_id()
    hydrostatic._flood_cache.clear()
    assert _scenario_state_id() == first
    code = ('import sys; sys.path.insert(0, "tests"); import test_surgical_fluid_hydrostatic as t; '
            'print(t._scenario_state_id())')
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert out.stdout.strip().splitlines()[-1] == first


@pytest.mark.parametrize('tilted', [False, True])
def test_native_flood_reproduces_heap_order_outlets_and_cache_dependencies(tilted):
    from resectionlab import surgical_world_state
    module = surgical_world_state.native_module()
    if not hasattr(module, 'priority_flood'):
        pytest.skip('optional world priority flood not built')
    engine = u_engine()
    geo = hydrostatic.Geometry(engine)
    if tilted:
        # A second physical height plane with nearly equal values on diagonals.
        for name, slope in [('zi', -.1875), ('zj', .18750000002), ('zk', .875)]:
            values = np.arange(len(getattr(geo, name)), dtype=float) * slope
            setattr(geo, name, values)
            setattr(geo, '_' + name, values.tolist())
        geo.thickness = 1.25000000002
    rng = np.random.default_rng(827)
    seed = cell(U_SHAPE, 3, 5, 2)
    for need, limit, steps in [(1, 400000, 4096), (117, 400000, 4096), (137, 35, 3), (10000, 400000, 4096)]:
        for holes in (False, True):
            solid = ((engine.scene.labels.ravel() != 0).copy() if not holes
                     else rng.random(np.prod(U_SHAPE)) < .17)
            blocked = np.flatnonzero(rng.random(len(solid)) < .025)
            solid[seed] = False
            blocked = blocked[blocked != seed]
            effective = solid.copy()
            effective[blocked] = True
            traces = [seed]

            def reference_free(c):
                traces.append(c)
                return not effective[c]

            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(hydrostatic, 'FLOOD_LIMIT', limit)
                patch.setattr(hydrostatic, 'DESCENT_LIMIT', steps)
                expected = hydrostatic._flood(geo, seed, need, 1, reference_free)
            memo = np.uint32(2) | solid.astype(np.uint32)
            memo[::7] = 0  # cells not in the resident prefill use the ordinary free lookup
            cells, z, theta, end, end_level, inspected = module.priority_flood(
                geo.zi, geo.zj, geo.zk, geo.h0, geo.thickness / 2, seed, int((need + 1) * 1.25) + 64,
                limit, steps, hydrostatic.EPS, memo, 1, blocked, lambda c: bool(not effective[c]))
            assert (end, end_level) == (expected.end, expected.end_level)
            assert cells.tobytes() == expected.cells.tobytes()
            assert z.tobytes() == expected.z.tobytes()
            assert theta.tobytes() == expected.theta.tobytes()
            np.testing.assert_array_equal(inspected, np.unique(traces))


def _slug_final(rate, seconds=.6):
    engine = slug_engine(rate)
    wait(engine, seconds)
    return {int(k): v for k, v in engine.state['fluid'].items()}


def test_settling_converges_in_the_world_rate():
    """The released slug, 0.6 s at five world rates (L1 distance of the liquid from the 160 Hz result)."""
    finals = {rate: _slug_final(rate) for rate in (10, 20, 40, 80, 160)}
    total = sum(finals[160].values())
    errors = {rate: sum(abs(finals[rate].get(c, 0.) - finals[160].get(c, 0.)) for c in set(finals[rate]) | set(finals[160])) / total
              for rate in (10, 20, 40, 80)}
    print('fluid law 2 world-rate L1 error / total vs 160 Hz:', {r: round(e, 6) for r, e in errors.items()})
    # Exponential settling toward a solved equilibrium is exact in dt: only quantum rounding differs.
    assert max(errors.values()) < 1e-3


def test_view_contract():
    engine = u_engine()
    pour(engine, [cell(U_SHAPE, i, 5, k) for i in range(3, 16) for k in range(1, 5)], 1.)
    wait(engine, 1.)
    view = hydrostatic.view(engine)['fluidBodiesV2']
    json.dumps(view)
    body, = view['bodies']
    assert set(body) >= {'id', 'cells', 'volumeMm3', 'bloodShare', 'levelMm', 'bloodInflowMm3PerSecond'}
    assert view['upRasUnit'] == pytest.approx([0., 1., 0.])


def test_view_of_liquid_adopted_at_the_declaration_before_the_first_tick():
    """Liquid present when the law is declared forms a body with no solved level yet.

    The integrated real-case run hit ``KeyError: 'levelMm'`` here: a view taken
    between the declaration and the first world tick must report the level as
    not yet known rather than fail.
    """
    engine = u_engine(law=False)
    pour(engine, [cell(U_SHAPE, i, 5, k) for i in range(3, 16) for k in range(1, 5)], 1.)
    before = engine.state_id
    state = engine.state
    hydrostatic.configure(engine)
    view = hydrostatic.view(engine)['fluidBodiesV2']
    json.dumps(view)
    body, = view['bodies']
    assert body['levelMm'] is None and body['settled'] is False
    assert body['bloodInflowCells'] == [] and body['volumeMm3'] > 0.
    assert engine.state is state and before != engine.state_id
    wait(engine, 1.)
    settled, = hydrostatic.view(engine)['fluidBodiesV2']['bodies']
    assert settled['levelMm'] is not None
