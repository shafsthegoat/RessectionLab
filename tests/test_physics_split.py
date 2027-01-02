"""Cutting 1b: a declared blade (``edgeSplitRevision`` 2) parts the tissue and takes nothing away."""
import itertools

import numpy as np
import pytest

import test_physics_cutting as C
from resectionlab import physics_world
from resectionlab.surgical_tools import TOOLS

native = physics_world.module()
pytestmark = pytest.mark.skipif(native is None, reason=str(physics_world.unavailable_reason()))
SPLIT = {'edgeSplitRevision': 2.}
TOP = 5.


def scalp(**kw):
    return {'regions': [dict(name='scalp', labels=[1], youngPa=[4.4e5], poissonRatio=.45, prony=[], cellsPerElement=1, slidingLabels=[], tiedLabels=[2],
                             tensileTearStrain=9., **kw)]}


def probe():
    """A thin blunt instrument for the other hand."""
    tool = C.blade(edge=2., radius=.3)
    tool['id'] = 'probe'
    tool['toolShape']['parts'][0]['form'] = 'probe-tip'
    return tool


def stroke(split, soft=False, length=10., depth=None, force=5., world=None, lift=True):
    """A scalpel drawn along x at y = 6 under a constant press, or along a line at ``depth``."""
    tool = C.scalpel_entry(stiffness=2. if soft else C.K_DRIVE, cap=20., **(SPLIT if split else {}))
    if world is None:
        scene = C.coupon_scene(C.params('scalp', cuttingToughnessNPerMm=.6), size=(24, 12, TOP), tools=[tool, probe()], soft=scalp() if soft else None)
        world = native.World(scene, C.hands(right=('scalpel', (5., 6., TOP + .6), C.scalpel_pose(45.))))
    k, rate, moved = tool['couplingStiffnessNPerMm'], 5., 0.
    while moved < length:
        moved += rate / world.rate_hz
        p = world.contact.hand('right')['position']
        C.drive(world, 'right', (5. + moved, 6., p[2] - force / k if depth is None else TOP - depth))
        world.tick()
    if lift:
        go(world, (5. + length, 6., TOP + 8.))
    return world


def go(world, position, speed=15.):
    C.move(world, 'right', position, speed=speed, q=C.scalpel_pose(45.))
    for _ in range(400):
        world.tick()
        if np.allclose(world.hands()[1]['commandPosition'], position, atol=1e-6):
            return
    raise AssertionError('the hand did not arrive')


def links(world):
    """Where each cut link lies (coupon frame, mm): the middle between its two samples."""
    shape = (30, 18, int(TOP) + 8)
    out = []
    for cell, sub, axis, _, normal in world.grid.cuts():
        q = np.array(np.unravel_index(cell, shape), float) + (np.array([sub // 16, sub // 4 % 4, sub % 4]) + .5) / 4 - .5
        q[axis] += .125
        out.append((*(q + .5 - 3. - np.array([0., 0., 2.])), *(np.array(normal) / np.linalg.norm(normal))))
    return np.array(out)


def openings(world):
    """Per cut link how far its two samples stand apart along the cut's normal, mm."""
    x = links(world)
    shape, pairs = (30, 18, int(TOP) + 8), []
    for cell, sub, axis, _, normal in world.grid.cuts():
        q = np.array(np.unravel_index(cell, shape), float) + (np.array([sub // 16, sub // 4 % 4, sub % 4]) + .5) / 4 - 3. - np.array([0., 0., 2.])
        b = q.copy()
        b[axis] += .25
        pairs.append((q, b))
    a, b = (np.array([p[i] for p in pairs]) for i in (0, 1))
    moved = np.asarray(world.soft.deformed('scalp', b)) - b - np.asarray(world.soft.deformed('scalp', a)) + a
    return (moved * x[:, 3:]).sum(1), x


def test_a_static_stroke_pays_the_kerfs_work_and_removes_nothing():
    kerf, split = stroke(False), stroke(True)
    a, b = (w.cutting.hand('right') for w in (kerf, split))
    assert kerf.grid.removed_sub_samples > 100 and not kerf.grid.cuts()
    assert split.grid.removed_sub_samples == 0
    # The split also parts the last quarter millimetre over the plate, which the kerf leaves standing.
    assert b['areaTotalMm2'] == pytest.approx(a['areaTotalMm2'], rel=.05) and b['areaTotalMm2'] > .98 * a['areaTotalMm2']
    assert b['workTotalNmm'] == pytest.approx(a['workTotalNmm'], rel=.05)
    x = links(split)
    assert np.allclose(x[:, 1], 6., atol=.13) and np.allclose(abs(x[:, 4]), 1., atol=.02)
    for at in np.arange(5.5, 14.5, .5):   # one separation: every half millimetre, from the skin down
        here = x[(x[:, 0] >= at) & (x[:, 0] < at + .5)]
        assert len(here) and here[:, 2].max() > TOP - .26
    ledger = split.cutting.ledger() if callable(split.cutting.ledger) else split.cutting.ledger
    assert not ledger['removedByLabel'] and len(ledger['lacerated'])


def test_b1_a_split_bridge_transmits_nothing():
    case = C.CASES['B1']
    scene, entry = C.b1_scene, C.blade
    C.blade = lambda *a, **k: {**entry(*a, **k), **SPLIT}
    try:
        world = native.World(scene(case['material']['E_Pa']), C.hands(right=('blade', (7., 1., 30.), C.ACROSS)))
    finally:
        C.blade = entry
    world.contact.set_parameters({'autoRegion': False})
    world.soft.set_parameters({'maxElements': 20000})
    world.soft.declare('strip', (7., 3., 1.), (8., 4., 2.))
    for row, x, u in ((1, 2., 0.), (2, 12., .2)):
        world.soft.set_dirichlet('strip', row, (x, 3., 1.), (.01, 3.5, 1.5), (u, 0., 0.), 1)
        world.soft.set_dirichlet('strip', row + 2, (x, 3., 1.), (.01, 3.5, .01), (0., 0., 0.), 4)
        for offset, y in [(4, 1.), (6, 5.)]:
            world.soft.set_dirichlet('strip', row + offset, (x, y, 1.), (.01, .01, .01), (0., 0., 0.), 2)
    before = C.b1_force(world)
    assert C.b1_cut(world, 1.) == 0
    one = C.b1_force(world)
    assert C.b1_cut(world, 5.) == 0
    two = C.b1_force(world)
    assert world.grid.cuts() and world.grid.removed_sub_samples == 0
    assert one == pytest.approx(case['reference']['values']['F_after_bridge1_cut_N'], rel=.01)
    assert abs(two) <= .01 * before


def pulled(world, newton):
    """``newton`` on either side, 1.5 mm from the cut, shared by nine points along it and in depth."""
    for i, (x, z, (y, sign)) in enumerate(itertools.product((8.5, 10., 11.5), (.3, .8, 1.3), ((4.5, -1.), (7.5, 1.)))):
        world.soft.set_load('scalp', i + 1, (x, y, TOP - z), (0., sign * newton / 9., 0.))
    for _ in range(40):
        world.tick()
    return openings(world)


def test_lips_lie_closed_and_open_only_when_pulled():
    world = stroke(True, soft=True, depth=2.)
    assert world.grid.removed_sub_samples == 0
    gap, x = openings(world)
    assert abs(gap).max() < .02
    gap, _ = pulled(world, 1.)
    middle = abs(x[:, 0] - 10.) < 1.5
    assert gap[middle].max() > .1 and gap.min() > -.03, (gap[middle].max(), gap.min())
    gap, _ = pulled(world, 0.)
    assert gap.max() < .05


def test_pushed_together_the_lips_bear_on_each_other():
    world = stroke(True, soft=True, depth=2.)
    gap, _ = pulled(world, -.5)
    print('pushed', gap.min())
    assert -.05 < gap.min() < -.005   # past the film, and then held


def test_another_instrument_enters_the_opening_and_holds_the_lips_apart():
    world = stroke(True, soft=True, depth=2.)
    gap, x = pulled(world, 4.)
    there = (abs(x[:, 0] - 10.) < .75) & (x[:, 2] > TOP - .3)
    assert gap[there].max() > .8, gap[there]
    q = C.DOWN   # its 2 mm lie along the cut, 0.6 mm wide
    world.set_goal({'kind': 'exchange', 'slot': 'left', 'instrument': 'probe', 'parameters': {}})
    for _ in range(80):
        world.tick()
    world.set_goal({'kind': 'place', 'slot': 'left', 'pose': C.pose((10., 6., TOP + 2.), q)})
    for _ in range(40):
        world.tick()
    C.move(world, 'left', (10., 6., TOP - .8), speed=5., q=q)
    for _ in range(60):
        world.tick()
    gap, x = pulled(world, 0.)
    there = (abs(x[:, 0] - 10.) < .75) & (x[:, 2] > TOP - .8)
    assert world.contact.hand('left')['contact'] and world.contact.hand('left')['position'][2] < TOP - .2
    assert gap[there].max() > .25, gap[there]   # held open; without it they closed to less than 0.05
    assert world.grid.removed_sub_samples == 0


def test_a_blade_goes_back_into_its_own_cut_for_nothing():
    world = stroke(True, depth=1.5)
    cuts, paid = len(world.grid.cuts()), world.cutting.hand('right')['areaTotalMm2']
    go(world, (5., 6., TOP + 8.))
    go(world, (5., 6., TOP + .6))
    stroke(True, depth=1.5, world=world)
    assert world.contact.hand('right')['position'][2] > TOP
    assert world.cutting.hand('right')['areaTotalMm2'] - paid < .15 * paid   # the ends of the line differ a little
    assert len(world.grid.cuts()) < 1.15 * cuts and world.grid.removed_sub_samples == 0


def test_a_cut_survives_a_save_and_goes_on_the_same():
    world = stroke(True, soft=True, depth=2., length=5., lift=False)
    other = native.World(C.coupon_scene(C.params('scalp', cuttingToughnessNPerMm=.6), size=(24, 12, TOP),
                                        tools=[C.scalpel_entry(stiffness=2., cap=20., **SPLIT), probe()], soft=scalp()),
                         C.hands(right=('scalpel', (5., 6., TOP + .6), C.scalpel_pose(45.))))
    other.restore(world.snapshot())
    assert other.grid.cuts() == world.grid.cuts() and other.digest() == world.digest()
    for w in (world, other):
        go(w, (14., 6., TOP - 1.), speed=5.)
    assert other.digest() == world.digest()


def test_an_undeclared_blade_writes_the_old_archive():
    world = stroke(False, length=2.)
    assert world.grid.cuts() == []


def test_only_a_sharp_blade_can_be_declared_to_split():
    shape = C.blade()['toolShape']
    blunt = {**C.blade(), **SPLIT, 'toolShape': {**shape, 'parts': [{**p, 'form': 'probe-tip'} for p in shape['parts']]}}
    with pytest.raises(ValueError):
        C.coupon_scene(C.params('scalp'), tools=[blunt])


def joined(w, shape):
    """The pieces of the strip through whole links."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    cells = [int(np.ravel_multi_index((i, j, 5), shape)) for i in range(3, 25) for j in range(3, 7)]
    masks = np.asarray(w.grid.mask(np.array(cells, np.int64)), np.uint64)
    index = {key: n for n, key in enumerate((c, s) for c, m in zip(cells, masks) for s in range(64) if int(m) >> s & 1)}
    cut = {(cell, sub, axis) for cell, sub, axis, _, _ in w.grid.cuts()}
    pairs = []
    for (c, s), n in index.items():
        for axis, stride in enumerate((16, 4, 1)):
            if (c, s, axis) in cut:
                continue
            at = np.unravel_index(c, shape)
            other = (c, s + stride) if s // stride % 4 < 3 else (
                int(np.ravel_multi_index([v + (a == axis) for a, v in enumerate(at)], shape)), s - 3 * stride)
            if other in index:
                pairs.append((n, index[other]))
    a, b = np.array(pairs).T
    return np.bincount(connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(index),) * 2), directed=False)[1])


@pytest.mark.parametrize('name, offset', [('scalp', 0.), ('scalp', .1), ('scalp', .175), ('scalp', .225), ('scalp', .25), ('dura', .05), ('dura', .15), ('dura', .25)])
def test_a_pressed_strip_comes_apart_and_peels_from_the_bone(name, offset, monkeypatch):
    """One press, down to the bone that holds the strip. Then only the near lip lifts. (Of 11 offsets each 11 and 10 pass.)"""
    entry = C.coupon_scene
    monkeypatch.setattr(C, 'coupon_scene', lambda numbers, **k: entry(numbers, **{**k, 'tools': [{**t, **SPLIT} for t in k['tools']]}))
    w, shape = C._strip_pass(name, 18. + offset, thin=True, revision=3)
    assert w.grid.removed_sub_samples == 0 and not w.cutting.ledger()['removedByLabel']
    parts = joined(w, shape)
    assert len(parts) == 2 and parts.sum() == 22 * 4 * 64
    C._peel_strip(w, shape, name, 0)
    assert len(joined(w, shape)) == 2


def scissors(at, gc, soft=None, size=(3., 10., 1.), name='dural_scissors', opening=12., **numbers):
    """A strip lying between the open blades, which then close on it in the plane y = ``at``."""
    from resectionlab import surgical_tool_profiles as profiles
    shape = physics_world.tool_shape_input(profiles.PROFILE_INDEX[name], default_aperture=12.)
    tool = dict(id='scissors', gripForceCapN=2., toolShape=shape, closingEdgeRevision=3., **{**SPLIT, **numbers})
    scene = C.coupon_scene(dict(cuttingToughnessNPerMm=gc, wedgeResistanceMPa=0.), size=size, plate=0, tools=[tool], soft=soft)
    start = C.hands(right=('scissors', (size[0] + 1., at, .5), C.SCISSORS_ACROSS))
    start['right']['parameters'] = {'jawOpeningMm': opening}
    w = native.World(scene, start)
    w.tick()
    assert not w.grid.removed_sub_samples and not w.grid.cuts()
    return w


def close(w, ticks=1):
    w.set_goal({'kind': 'apply', 'slot': 'right', 'parameters': {'jawOpeningMm': 0.}})
    for _ in range(ticks):
        w.tick()
    return w.cutting.hand('right')


def strip_parts(w, size=(3, 10, 1)):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    shape = tuple(n + 6 for n in size)
    index = {key: n for n, key in enumerate(itertools.product(*(range(4 * n) for n in size)))}
    cut = set()
    for cell, sub, axis, _, _ in w.grid.cuts():
        q = 4 * (np.array(np.unravel_index(cell, shape)) - 3) + (sub // 16, sub // 4 % 4, sub % 4)
        cut.add((*q, axis))
    pairs = [(n, index[other]) for key, n in index.items() for axis in range(3)
             if (*key, axis) not in cut and (other := tuple(v + (a == axis) for a, v in enumerate(key))) in index]
    a, b = np.array(pairs).T
    return np.bincount(connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(index),) * 2), directed=False)[1])


@pytest.mark.parametrize('at', [5., 5.1, 5.2])
@pytest.mark.parametrize('soft', [False, True])
def test_closing_scissors_part_a_strip_and_take_nothing(at, soft):
    w = scissors(at, .1, soft=scalp() if soft else None)
    cut = close(w)
    parts = strip_parts(w)
    print('scissors at', at, 'soft', soft, 'pieces', parts, 'area', cut['areaTotalMm2'], 'links', len(w.grid.cuts()), cut['reason'])
    assert not w.grid.removed_sub_samples and not w.cutting.ledger()['removedByLabel']
    assert len(parts) == 2 and parts.sum() == 3 * 10 * 64 and abs(parts[0] - parts[1]) <= 2 * 3 * 16
    assert cut['law'] == 'sharpEdge' and abs(cut['areaTotalMm2'] - 3.) < .5   # the strip's section, by the rows' own raster


def test_the_grip_still_decides_whether_scissors_cut():
    gc = physics_world.CUTTING_PARAMETERS['dura']['cuttingToughnessNPerMm'][0]
    w = scissors(5., gc)
    cut = close(w)
    assert not w.grid.cuts() and not w.grid.removed_sub_samples and cut['reason'] == 'BELOW_CUTTING_LOAD'


def test_scissors_cut_a_vessel_through_without_taking_any_of_it():
    from resectionlab import surgical_tool_profiles as profiles
    tool = dict(id='scissors', gripForceCapN=50., closingEdgeRevision=3., **SPLIT,
                toolShape=physics_world.tool_shape_input(profiles.PROFILE_INDEX['micro_scissors'], default_aperture=12.))
    work = {}
    for split in (False, True):
        scene, _, _ = C.vessel_scene(1., tools=[{**tool, 'id': 'split'}])
        name = 'split' if split else 'scissors'
        start = C.hands(right=(name, (7.5, 4., 0.), C.SCISSORS_ACROSS))
        start['right']['parameters'] = {'jawOpeningMm': 12., 'gripForceN': 50.}
        w = native.World(scene, start)
        w.tick()
        work[split] = close(w)['workTotalNmm']
        assert w.cutting.ledger()['vesselCut'] and bool(w.grid.removed_sub_samples) != split
    assert work[True] == pytest.approx(work[False], rel=.15)


def test_the_split_is_a_recorded_opt_in_for_knives_and_scissors(monkeypatch):
    from types import SimpleNamespace

    from resectionlab import surgical_tool_profiles as profiles
    engine = SimpleNamespace(_operative=True, parameters=lambda query: dict(
        operativeToolProfileV1=profiles.PROFILE_INDEX[query['instrument']], jawOpeningMm=3., radiusMm=1.))
    tools = {name: tool for name, tool in TOOLS.items() if name in profiles.PROFILE_INDEX}
    entries = lambda: {name: physics_world._instrument_input(engine, name, tool) for name, tool in tools.items()}
    before = entries()
    monkeypatch.setenv('RESECTIONLAB_NATIVE_EDGE_SPLIT', '2')
    after = entries()
    declared = {name for name in tools if after[name] != before[name]}
    assert declared == {'scalpel', 'dural_scissors', 'micro_scissors'}
    assert all(after[name] == {**before[name], 'edgeSplitRevision': 2} for name in declared)
