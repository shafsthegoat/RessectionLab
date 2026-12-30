"""The smooth skull behind its voxels (``physics/bone_surface.hpp``, instrument number ``boneSurfaceRevision`` 2) and the two
other opt-in numbers of a scalp incision: the thin blade and the exact balance of an edge's load (``edgeBalanceRevision`` 2).

A label grid shows a sloping skull as steps one voxel high. A blade drawn along it with a firm hand stops dead at the first
step up; on the smooth surface it goes on and leaves the scalp parted down to the bone. Controls: on a level plate the
blade stands as deep, and a real ledge three voxels high still stops the blade.
"""
from __future__ import annotations

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from test_physics_cutting import DOWN, drive, hands, native, params, scalpel_entry, scalpel_pose  # noqa: E402

SHAPE = (40, 14, 22)


def slab(height, *, scalp=4, cover=0, thick=99, tools=(), outsideBone=0., layer=None, soft=None, base='bone', **numbers):
    """Bone up to ``height(i)`` cells (its uppermost ``thick`` of them), ``cover`` cells of pericranium and ``scalp`` cells of scalp on it; 1 mm cells, x along i.
    ``base`` is what the bone is called; any other name has none of its numbers. Under thinner bone lies tissue. ``outsideBone`` tells the scalp from it, ``layer`` adds numbers to the pericranium."""
    labels = np.zeros(SHAPE, np.uint16)
    for i in range(2, SHAPE[0] - 2):
        top = int(height(i))
        labels[i, 2:-2, 1:top] = 4
        labels[i, 2:-2, max(1, top - thick):top] = 2
        labels[i, 2:-2, top:top + cover] = 3
        labels[i, 2:-2, top + cover:top + cover + scalp] = 1
    affine = np.eye(4)
    regions = [{'id': 1, 'material': 'soft_tissue', **params('scalp', **numbers), **({'outsideBone': outsideBone} if outsideBone else {})}, {'id': 2, 'material': base, **(params('bone') if base == 'bone' else {})}]
    if cover:
        regions.append({'id': 3, 'material': 'soft_tissue', 'boneCover': 1., **params('scalp'), **(layer or {})})
    if thick < 99:
        regions.append({'id': 4, 'material': 'soft_tissue', **params('scalp')})
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    return native.Scene(labels, affine, regions, list(tools), material, soft), labels


def knife(stiffness=4., **numbers):
    entry = scalpel_entry(stiffness=stiffness, cap=20., **{'bladeRevision': 2, **numbers})
    for part in entry['toolShape']['parts']:
        if part['form'] in physics_world.BLADE_FORMS:
            part['radius'] = physics_world.BLADE_2['radiusMm'][0]
    return entry


UPRIGHT = [1., 0., 0., 0.]      # the shaft straight down, the blade along x


def steer(world, velocity, seconds, **parameters):
    """An arrow or W held: the goal the desktop sends."""
    world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=velocity, angularDegPerSecond=30., parameters=parameters))
    for _ in range(int(round(seconds * world.rate_hz))):
        world.tick()


def stroke(height, *, cover=0, scalp=3, thick=99, seconds=5.2, outsideBone=0., **numbers):
    """The blade pressed to the bone and drawn along +x at 5 mm/s, with the stroke law's own lean."""
    scene, labels = slab(height, scalp=scalp, cover=cover, thick=thick, outsideBone=outsideBone, tools=[knife(**numbers)])
    top = float(height(6)) + cover + scalp
    world = native.World(scene, hands(right=('scalpel', (6., 7., top + .4), UPRIGHT)))
    steer(world, [0., 0., -5.], (scalp + cover + 1.4) / 5. + .6)
    start = world.contact.hand('right')['position'][0]
    steer(world, [5., 0., 0.], seconds, stroke=2.)
    p = np.asarray(world.contact.hand('right')['position'])
    return world, labels, float(p[0] - start)


def reached(world, labels, i):
    """Whether a passage in slab ``i`` runs from the air over the scalp down to bone (six-connected)."""
    from scipy import ndimage
    sub = np.zeros((4, 4 * SHAPE[1], 4 * SHAPE[2]), bool)
    for j in range(SHAPE[1]):
        cells = [int(np.ravel_multi_index((i, j, k), SHAPE)) for k in range(SHAPE[2])]
        masks = np.asarray(world.grid.mask(np.asarray(cells)), np.uint64)
        bits = ((masks[:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool).reshape(-1, 4, 4, 4)
        sub[:, 4 * j:4 * j + 4, :] = np.concatenate(list(bits), axis=2)
    bone = np.repeat(np.repeat(labels[i] == 2, 4, 0), 4, 1)
    inner = np.zeros_like(sub); inner[:, 12:-12, :] = True       # not round the slab's own ends
    free, _ = ndimage.label(~sub & inner)
    top = set(np.unique(free[:, :, -1])) - {0}
    touch = ndimage.binary_dilation(np.broadcast_to(bone, sub.shape)) & ~sub
    return bool(top & (set(np.unique(free[touch])) - {0}))


def slope(i):
    return 4 + (i - 6) // 4 if i >= 6 else 4


@pytest.mark.parametrize('cover', [0, 1])
def test_a_blade_on_sloping_bone_goes_on_over_the_voxel_steps(cover):
    _, _, raw = stroke(slope, cover=cover)
    world, labels, smooth = stroke(slope, cover=cover, boneSurfaceRevision=2)
    print(f'cover {cover}: raw {raw:.1f} mm, smooth {smooth:.1f} mm')
    assert smooth > 20. and raw < smooth - 5.
    assert world.cutting.ledger()['removedByLabel'].get(2, 0) == 0
    through = [reached(world, labels, i) for i in range(9, 25)]
    print('through', through)
    assert np.mean(through) >= .9


def test_on_level_bone_the_smooth_surface_lies_on_top_of_the_cubes():
    """The blade reaches the same depth on both, and the smooth one takes no bone."""
    a, _, _ = stroke(lambda i: 5)
    b, labels, smooth = stroke(lambda i: 5, boneSurfaceRevision=2)
    za, zb = (float(w.contact.hand('right')['position'][2]) for w in (a, b))
    assert abs(za - zb) < .15 and smooth > 20.
    assert all(reached(b, labels, i) for i in range(9, 25)) and b.cutting.ledger()['removedByLabel'].get(2, 0) == 0


def test_a_real_ledge_still_stops_the_blade():
    _, _, travel = stroke(lambda i: 5 if i < 18 else 9, scalp=6, boneSurfaceRevision=2)
    assert travel < 14.


@pytest.mark.parametrize('thick', [1, 2])
@pytest.mark.parametrize('height', [slope, lambda i: 7 + round(1.4 * np.sin(i / 3.))], ids=['slope', 'waves'])
def test_a_blade_slides_on_a_vault_as_thin_as_a_voxel(height, thick):
    """A surface smoothed from thin bone alone fades out and its inner face comes through: what lies inside counts as solid."""
    _, _, bare = stroke(height, thick=thick, boneSurfaceRevision=2)
    world, labels, travel = stroke(height, thick=thick, boneSurfaceRevision=2, outsideBone=1.)
    print(f'bone alone {bare:.1f} mm, with the inside {travel:.1f} mm')
    assert bare < 5. and travel > 20. and world.cutting.ledger()['removedByLabel'].get(2, 0) == 0
    assert np.mean([reached(world, labels, i) for i in range(9, 25)]) >= .9
    assert not world.cutting.ledger()['removedByLabel'].get(4, 0)


def test_a_blade_pays_for_what_its_body_meets_and_nothing_beside_it_is_lost():
    """``bladeRevision`` 2: all that goes lies within the blade's own thickness of its path, one sample's rounding aside."""
    world, labels, travel = stroke(lambda i: 5, boneSurfaceRevision=2)
    assert travel > 20.
    cells, masks = (np.asarray(x) for x in world.grid.edited())
    gone = np.asarray(world.grid.rest_mask(cells), np.uint64) & ~masks.astype(np.uint64)
    bits = ((gone[:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
    at, sub = np.nonzero(bits)
    y = np.array(np.unravel_index(cells[at], SHAPE))[1] + (sub // 4 % 4 + .5) / 4 - .5
    assert np.abs(y - 7.).max() <= .19 + .125


def test_an_unknown_revision_is_refused():
    scene, _ = slab(lambda i: 5, tools=[knife(boneSurfaceRevision=3)])
    with pytest.raises(ValueError, match='boneSurfaceRevision'):
        world = native.World(scene, hands(right=('scalpel', (6., 7., 9.4), scalpel_pose(45))))
        world.tick()


@pytest.mark.parametrize('height', [slope, lambda i: 5], ids=['slope', 'level'])
def test_the_edge_search_measures_no_more_than_it_must_with_the_same_result(height, monkeypatch):
    digests = []
    for paths in ('', 'cutting-kerf-rescan'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        world, _, _ = stroke(height, seconds=3.)
        assert world.cutting.ledger()['removedByLabel'].get(1, 0) > 0
        digests.append(world.digest())
    assert digests[0] == digests[1]


def test_the_exact_balance_of_an_edge_takes_what_the_sweeps_take():
    """Same stroke, same tissue, clear of the bone: the converged balance (revision 2) opens the same cut for the same work.
    On bone, whose rows are a hundred times stiffer, the sweeps do not converge and the two part ways."""
    def leant(**numbers):               # at 45 degrees, its command never more than half a millimetre under it
        world = native.World(slab(lambda i: 5, scalp=10, tools=[knife(**numbers)])[0], hands(right=('scalpel', (6., 7., 15.4), scalpel_pose(45))))
        for n in range(int(4. * world.rate_hz)):
            p = world.contact.hand('right')['position']
            drive(world, 'right', (min(6. + max(0., n / world.rate_hz - 1.) * 5., 32., p[0] + 4.), 7., p[2] - .5))
            world.tick()
        return world, world.contact.hand('right')['position'][0] - 6.
    a, first = leant()
    b, second = leant(edgeBalanceRevision=2)
    assert a.cutting.hand('right')['areaTotalMm2'] > 5.
    assert abs(first - second) < .5
    wa, wb = a.cutting.hand('right'), b.cutting.hand('right')
    assert abs(wa['areaTotalMm2'] - wb['areaTotalMm2']) <= .05 * wa['areaTotalMm2']


@pytest.mark.parametrize('cover', [0, 1])
@pytest.mark.parametrize('reference', ['bone-clear-placements', 'bone-every-cut'])
def test_cover_cut_only_invalidates_dependent_placements(monkeypatch, reference, cover):
    """Share a placement through a cut, invalidate it at a bone edit, then restore."""
    scene, _ = slab(slope, cover=cover, scalp=2, tools=[knife(boneSurfaceRevision=2)])
    worlds = []
    for path in (reference, ''):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        worlds.append(native.World(scene, hands(right=('scalpel', (6., 7., 6.4 + cover), scalpel_pose(45)))))
    for step in range(70):
        for world in worlds:
            if step == 20 and cover:
                world.grid.clear(int(np.ravel_multi_index((7, 7, 4), SHAPE)), 0xff)
            if step == 40:
                world.grid.clear(int(np.ravel_multi_index((6, 7, 3), SHAPE)), 0xffff)
            if step == 55:
                world.restore(saved)
            p = world.contact.hand('right')['position']
            drive(world, 'right', (6. + step * .06, 7., p[2] - 1.5))
            world.tick()
        first, second = worlds
        assert first.digest() == second.digest(), step
        assert first.snapshot() == second.snapshot(), step
        if step == 39:
            assert first.cutting.ledger()['removedByLabel'].get(1, 0) > 0
            saved = first.snapshot()


def elevator(**numbers):
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX
    return dict(id='elevator', couplingStiffnessNPerMm=2., couplingForceCapN=10., bluntSeparation=1., boneSurfaceRevision=2.,
                toolShape=physics_world.tool_shape_input(PROFILE_INDEX['periosteal_elevator']), **numbers)


def halted(how, *, seconds=1.6, after=80, **numbers):
    """The blade drawn through 2 mm of skin and 3 mm of fat on level bone, then the hand stops: the key is let go, or it has come to the pose it was given.
    `how` may also be a stream, a function (step, start, z) that gives the pose [x, y, z] the hand is sent to on that tick, or None for nothing new.
    Returns the blade's place and the hand's lead along the stroke, tick by tick, and the tick the hand stopped at."""
    scalp = dict(necksTear=2., tipOverloads=1.)
    young = [physics_world.SCALP_LAW_2['youngPa'][0], .56e6]
    sheet = dict(name='scalp', labels=[1, 3], tiedLabels=[2], poissonRatio=.45, cellsPerElement=2, viscositySeconds=.1, youngPa=young,
                 tensileTearStrain=physics_world.SCALP_LAW_2['tensileTearStrain'][0])
    tool = knife(**{'bladeRevision': 3, 'boneSurfaceRevision': 2, 'edgeBalanceRevision': 2, **numbers})
    scene, _ = slab(lambda i: 5, scalp=2, cover=3, outsideBone=1., tools=[tool], soft=dict(regions=[sheet], failureRevision=8), **scalp,
                    layer=dict(cuttingToughnessNPerMm=.94, outsideBone=1., boneCover=0., **scalp))
    world = native.World(scene, hands(right=('scalpel', (6., 7., 10.4), UPRIGHT)))
    world.contact.set_parameters({'autoRegion': False, 'projectionRevision': 4})
    world.soft.declare('scalp', (20., 7., 7.5), (18., 6., 3.))
    steer(world, [0., 0., -5.], 1.6)
    x, lead = [], []

    def note():
        hand = world.hands()[1]
        x.append(hand['position'][0]); lead.append(hand['commandPosition'][0] - hand['position'][0])
    ticks = int(seconds * world.rate_hz)
    z = world.hands()[1]['commandPosition'][2]
    x0 = world.hands()[1]['commandPosition'][0]
    if how == 'key':
        world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=[5., 0., 0.], angularDegPerSecond=30., parameters=dict(stroke=2.)))
    elif how == 'pose':
        world.set_goal(dict(slot='right', kind='move', pose=dict(position=[x0 + 5. * seconds, 7., z], quaternion=UPRIGHT), speedMmPerSecond=5.))
    for step in range(ticks + after):
        if how == 'key' and step == ticks:
            world.cancel_goal('right', 99)
        if callable(how) and (point := how(step, x0, z)) is not None:
            world.set_goal(dict(slot='right', kind='move', pose=dict(position=list(point), quaternion=UPRIGHT), speedMmPerSecond=5.))
        world.tick(); note()
    return np.array(x), np.array(lead), ticks, world


FIRM = physics_world.FIRM_BLADE_HOLD['couplingStiffnessNPerMm'][0]


@pytest.mark.parametrize('how', ['key', 'pose'])
def test_a_firmly_held_blade_starts_and_stops_with_the_hand(how):
    """The tissue takes newtons before it parts. A soft hold lets the hand lead the blade by 2 mm and draws it on, cutting, after the hand has stopped."""
    x, lead, stop, _ = halted(how)
    assert lead[:stop].max() > 2. and x[-1] - x[stop - 1] > 1.             # the hold of blade revision 2, 4 N/mm
    soft = x
    x, lead, stop, world = halted(how, stiffness=FIRM)
    assert lead[:stop].max() < .5 and x[-1] - x[stop - 1] < .25
    assert x[stop - 1:].max() - x[-1] < .05                              # nor is it thrown back
    assert np.diff(x[:stop]).min() > 0. and np.diff(x).max() < .2        # no shaking: the hand moves .125 mm a tick
    assert x[stop - 1] - x[0] > soft[stop - 1] - soft[0] + 1.
    assert world.contact.hand('right')['forceN'][2] < -1.                # it still leans on the bone


def square(law, degrees=81.):
    """A blade pressed through skin and fat onto bone, `degrees` across the line it is then drawn along, for one second. Its path from there and what it cut."""
    from scipy.spatial.transform import Rotation
    sheet = dict(name='scalp', labels=[1, 3], tiedLabels=[2], poissonRatio=.45, cellsPerElement=2, viscositySeconds=.1,
                 youngPa=[physics_world.SCALP_LAW_2['youngPa'][0], .56e6], tensileTearStrain=physics_world.SCALP_LAW_2['tensileTearStrain'][0])
    scalp = dict(necksTear=2., tipOverloads=1.)
    scene, _ = slab(lambda i: 5, scalp=2, cover=3, outsideBone=1., soft=dict(regions=[sheet], failureRevision=8), **scalp,
                    tools=[knife(stiffness=FIRM, bladeRevision=3, boneSurfaceRevision=2, edgeBalanceRevision=2)],
                    layer=dict(cuttingToughnessNPerMm=.94, outsideBone=1., boneCover=0., **scalp))
    held = (Rotation.from_euler('z', degrees, degrees=True) * Rotation.from_quat(UPRIGHT)).as_quat()
    world = native.World(scene, hands(right=('scalpel', (10., 7., 10.4), held)))
    world.contact.set_parameters({'autoRegion': False, 'projectionRevision': 4})
    world.soft.declare('scalp', (20., 7., 7.5), (18., 6., 3.))
    steer(world, [0., 0., -5.], 1.6)
    taken = lambda: sum(world.cutting.ledger()['removedByLabel'].values())
    before, path = taken(), [world.hands()[1]['position']]
    world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=[5., 0., 0.], angularDegPerSecond=30., parameters=dict(stroke=law)))
    for _ in range(40):
        world.tick(); path.append(world.hands()[1]['position'])
    return np.asarray(path) - path[0], taken() - before


@pytest.mark.parametrize('law', [3., 4.])
def test_a_blade_standing_across_the_line_asked_for_is_set_to_it_first(law):
    """Under stroke law 2 a limb begun square to the edge stood still for .4 s and began with a bend. Law 3 rolls the blade to the line at once."""
    old, _ = square(2.)
    new, cut = square(law)
    assert np.argmax(old[:, 0] > .25) > 14 and np.ptp(old[:, 1]) > 1.5
    assert np.argmax(new[:, 0] > .25) < 11 and np.ptp(new[:, 1]) < 1.
    assert new[-1, 0] > old[-1, 0] + 1.5 and np.abs(np.diff(new, axis=0)).max() < .2    # no jump: the hand moves .125 mm a tick
    assert cut > 0
    near = [square(law, 15.)[0] for law in (2., 3.)]                                    # a small correction is steered as before
    np.testing.assert_array_equal(*near)


def layered(top=1, bed=4, *, bone=lambda i: 5, ask=None, base='bone', **numbers):
    """``top`` mm of one tissue over ``bed`` mm of another on bone, each layer paid for with ``ask`` (N/mm) or as skin over fat, and the firmly held blade of
    a scalp session. The world and the height of the upper face where the blade stands."""
    extra = dict(cuttingToughnessNPerMm=ask) if ask else {}
    scene, labels = slab(bone, scalp=top, cover=bed, base=base, tools=[knife(stiffness=FIRM, **{'bladeRevision': 3, 'boneSurfaceRevision': 2, 'edgeBalanceRevision': 2, **numbers})],
                         layer=dict(cuttingToughnessNPerMm=ask or .94, boneCover=0.), **extra)
    face = float(bone(6)) + bed + top
    return native.World(scene, hands(right=('scalpel', (6., 7., face + .4), UPRIGHT))), face, labels


def drawn(world, face, depth, law, seconds, *, velocity=(3., 0., 0.), press=5.):
    """W held until the tip is ``depth`` mm under the face and let go, then an arrow held. The depth at the start and after each tick of the draw, and what
    the draw took of each label."""
    under = lambda: face - world.contact.hand('right')['position'][2]
    for _ in range(200):
        steer(world, [0., 0., -press], 1. / world.rate_hz, stroke=law)
        if under() >= depth:
            break
    world.cancel_goal('right', 99)
    for _ in range(4):
        world.tick()
    before, depths = dict(world.cutting.ledger()['removedByLabel']), [under()]
    world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=list(velocity), angularDegPerSecond=30., parameters=dict(stroke=law)))
    for _ in range(int(round(seconds * world.rate_hz))):
        world.tick(); depths.append(under())
    after = world.cutting.ledger()['removedByLabel']
    return np.array(depths), {label: after.get(label, 0) - before.get(label, 0) for label in after}


def test_a_blade_drawn_sideways_through_a_membrane_stays_at_the_depth_it_was_given():
    """1 mm of membrane that asks .23 N/mm, like dura, on a bed that asks as little. Stroke law 3 leaned on the blade with 4 N, again every tick, and it went
    down .07 mm a tick until bone stopped it. Under law 4 the depth is the hand's."""
    old, taken = drawn(*layered(ask=.23)[:2], .5, 3., .75)
    assert old[-1] - old[0] > 1.5 and taken[3] > 0
    new, taken = drawn(*layered(ask=.23)[:2], .5, 4., .75)
    assert len(new) == 31 and np.abs(new - new[0]).max() < .1
    assert taken[1] > 0 and not taken.get(3, 0)


def test_a_shallow_draw_stays_in_the_skin():
    old, taken = drawn(*layered(top=2, bed=3)[:2], 1., 3., 2.)
    assert old[-1] > 3. and taken[3] > 0
    new, taken = drawn(*layered(top=2, bed=3)[:2], 1., 4., 4.)
    assert np.abs(new - new[0]).max() < .1 and taken[1] > 0 and not taken.get(3, 0)


def test_a_hand_that_pushes_while_it_draws_goes_deeper_and_as_fast_as_it_pushes():
    world, face, labels = layered(top=2, bed=3)
    depths, taken = drawn(world, face, 1., 4., .5, velocity=(3., 0., -2.))
    assert depths[-1] - depths[0] == pytest.approx(1., abs=.15) and taken[1] > 0
    world, face, labels = layered(top=1, bed=2)                         # and on, down to the bone and along it
    steer(world, [3., 0., -2.], 2.5, stroke=4.)
    steer(world, [3., 0., 0.], 2., stroke=4.)
    last = world.contact.hand('right')
    assert last['position'][0] > 16. and last['forceN'][2] < -1. and world.cutting.ledger()['removedByLabel'].get(2, 0) == 0
    assert all(reached(world, labels, i) for i in range(13, int(last['position'][0]) - 1))


@pytest.mark.parametrize('height', [slope, lambda i: 9 - (i - 6) // 4 if i >= 6 else 9, lambda i: 7 + round(1.4 * np.sin(i / 3.)), lambda i: 5],
                         ids=['rising', 'falling', 'waves', 'level'])
def test_a_blade_pressed_onto_the_bone_follows_it_as_far_as_under_law_3(height):
    """The hand leans on the bone with what it was pressed on with, and goes on doing so where the bone falls away."""
    out = {}
    for law in (3., 4.):
        world, face, labels = layered(top=1, bed=2, bone=height)
        steer(world, [0., 0., -5.], 1.6, stroke=law)
        steer(world, [5., 0., 0.], 4., stroke=law)
        end = world.contact.hand('right')['position'][0]
        out[law] = end, [i for i in range(7, int(end) - 1) if reached(world, labels, i)]
    assert out[4.][0] > out[3.][0] - .5 and len(out[4.][1]) >= len(out[3.][1]) and len(out[4.][1]) > 14


@pytest.mark.parametrize('base', ['bone', 'plate'])
def test_any_stiff_support_is_followed_and_what_yields_is_none(base):
    """The law knows no bone: it follows what stopped the hand, here a plate that is called something else and has no numbers. Skin that is only slow to
    part stops the hand for a tick or two and is no support."""
    world, _, _ = layered(top=1, bed=2, bone=lambda i: 6 if i < 16 else 5, base=base)
    steer(world, [0., 0., -5.], 1.6, stroke=4.)
    on = world.contact.hand('right')['position'][2]
    steer(world, [5., 0., 0.], 3., stroke=4.)
    x, _, z = world.contact.hand('right')['position']
    assert x > 18. and .8 < on - z < 1.2 and world.contact.hand('right')['forceN'][2] < -1.
    world, face, _ = layered(top=2, bed=3, base=base)
    old, taken = drawn(world, face, 1., 4., 2.)
    assert np.abs(old - old[0]).max() < .1 and not taken.get(3, 0)


def test_the_contact_laws_name_no_material_and_no_instrument():
    import re
    from pathlib import Path
    code = (Path(__file__).parents[1] / 'src/resectionlab/physics/contact.cpp').read_text()
    code = re.sub(r'//.*', '', code)
    assert not re.search(r'"[^"\n]*(bone|scalp|skin|dura|cortex|tumor|soft_tissue|scalpel|forceps|cusa|elevator|retractor)[^"\n]*"', code, re.I)


def test_a_blade_that_slides_off_an_edge_of_bone_does_not_plunge():
    """Where the bone it leaned on ends, six millimetres above the next, the hand goes on after it for STROKE_SINK_MM and no further."""
    last = {}
    for law in (3., 4.):
        world, _, _ = layered(top=1, bed=2, bone=lambda i: 9 if i < 14 else 3)
        steer(world, [0., 0., -5.], 1.6, stroke=law)
        on, z = world.contact.hand('right')['position'][2], []
        for _ in range(12):
            steer(world, [5., 0., 0.], .25, stroke=law)
            z.append(world.contact.hand('right')['position'][2])
        assert world.contact.hand('right')['position'][0] > 16.
        last[law] = on - z[-1], np.ptp(z[-5:])
    assert last[3.][0] > 4.
    assert .5 < last[4.][0] < 1.6 and last[4.][1] < .01                 # the smooth skull rounds the edge off before it ends


def test_a_stroke_goes_on_the_same_after_a_restore_and_forgets_the_bone_once_the_hand_is_brought_elsewhere():
    world, face, _ = layered(top=2, bed=3)
    steer(world, [0., 0., -5.], 1.8, stroke=4.)
    steer(world, [5., 0., 0.], .5, stroke=4.)
    saved = world.snapshot()
    steer(world, [5., 0., 0.], .5, stroke=4.)
    end = world.snapshot()
    world.restore(saved)
    steer(world, [5., 0., 0.], .5, stroke=4.)
    assert world.snapshot() == end
    world.set_goal(dict(slot='right', kind='withdraw', distanceMm=12., speedMmPerSecond=15.))
    for _ in range(60):
        world.tick()
    world.set_goal(dict(slot='right', kind='move', pose=dict(position=[24., 7., face - .5], quaternion=UPRIGHT), speedMmPerSecond=5.))
    for _ in range(300):
        if world.tick()['goalEvents']:
            break
    z = world.contact.hand('right')['position'][2]
    steer(world, [3., 0., 0.], 1.5, stroke=4.)
    assert world.contact.hand('right')['position'][2] == pytest.approx(z, abs=.1)


def test_a_firmly_held_blade_rests_on_bone_without_chatter():
    scene, _ = slab(slope, tools=[knife(stiffness=FIRM, boneSurfaceRevision=2, edgeBalanceRevision=2)])
    world = native.World(scene, hands(right=('scalpel', (6., 7., float(slope(6)) + 4.4), UPRIGHT)))
    steer(world, [0., 0., -5.], 2.)
    z = []
    for _ in range(80):
        world.tick(); z.append(world.contact.hand('right')['position'][2])
    assert np.ptp(z) < .01
    world, _, travelled = stroke(slope, stiffness=FIRM, boneSurfaceRevision=2, edgeBalanceRevision=2)
    assert travelled > 20. and world.cutting.ledger()['removedByLabel'].get(2, 0) == 0


def test_the_firm_hold_is_a_recorded_opt_in_of_the_blade(monkeypatch):
    from types import SimpleNamespace

    from resectionlab import surgical_tool_profiles as profiles
    engine = SimpleNamespace(_operative=True, parameters=lambda query: dict(
        operativeToolProfileV1=profiles.PROFILE_INDEX[query['instrument']], jawOpeningMm=0., radiusMm=1.))
    entry = lambda name, effect: physics_world._instrument_input(engine, name, {'effect': effect})
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE', '3')
    for other in ('BLADE_HOLD', 'BLADE_STROKE', 'BRING_PATH'):
        monkeypatch.delenv('RESECTIONLAB_NATIVE_' + other, raising=False)
    plain, probe = entry('scalpel', 'incise'), entry('cortical_probe', 'probe')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE_HOLD', '2')
    assert entry('scalpel', 'incise') == {**plain, 'couplingStiffnessNPerMm': FIRM}
    assert entry('cortical_probe', 'probe') == probe
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE_HOLD', '3')
    with pytest.raises(ValueError, match='RESECTIONLAB_NATIVE_BLADE_HOLD'):
        entry('scalpel', 'incise')
    monkeypatch.delenv('RESECTIONLAB_NATIVE_BLADE_HOLD')
    # So are the law of its strokes, which only a blade has, and the way a Bring takes, which every tool has.
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE_STROKE', '4')
    assert entry('scalpel', 'incise') == {**plain, 'strokeRevision': 4} and entry('cortical_probe', 'probe') == probe
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BRING_PATH', '2')
    assert entry('cortical_probe', 'probe') == {**probe, 'bringPathRevision': 2}


ACROSS = [2 ** -.5, 2 ** -.5, 0., 0.]     # the shaft straight down, the paddle's width along y


def press(world, lead, x, *, y=7.):
    """One tick of a hand that bears ``lead`` mm under where the elevator stands and draws it toward ``x``, at most 5 mm/s ahead."""
    p = world.contact.hand('right')['position']
    at = world.hands()[1]['commandPosition'][0]
    drive(world, 'right', (min(x, at + .125, p[0] + 2.), y, p[2] - lead))
    return world.tick()


@pytest.mark.parametrize('cover', [0, 1])
def test_a_blunt_tool_pressed_on_bone_is_probed_only_where_it_reaches(monkeypatch, cover):
    """The bounds of the sweep, the placements kept away from a cut and the cells a blunt edge asks change no digest."""
    scene, _ = slab(slope, cover=cover, scalp=0, tools=[elevator()])
    worlds = []
    for paths in ('contact-full-admissible,bone-cover-placements,cutting-whole-gather', ''):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        worlds.append(native.World(scene, hands(right=('elevator', (8., 7., float(slope(8)) + cover + .8), ACROSS))))
    start = worlds[0].contact.hand('right')['position'][0]
    for step in range(160):
        for world in worlds:
            if step in (40, 90) and cover:       # a cut in the cover beside the tool, and one far from it
                world.grid.clear(int(np.ravel_multi_index((12 if step == 40 else 34, 7, int(slope(12 if step == 40 else 34))), SHAPE)), 0xff)
            press(world, 3., 30. if step < 110 else 10.)
        assert worlds[0].digest() == worlds[1].digest(), step
    assert abs(worlds[0].contact.hand('right')['position'][0] - start) > 2.
    assert worlds[0].contact.hand('right')['forceN'][2] < -3.


PERICRANIUM = {key: value for key, (value, _) in physics_world.SCRAPE.items()}


def scraped(lead, *, height=slope, layer=PERICRANIUM, to=24., world=None):
    """The elevator borne down with ``lead`` mm of its 2 N/mm on bone under pericranium and drawn from x = 8 to ``to``."""
    if world is None:
        scene, _ = slab(height, cover=1, scalp=0, tools=[elevator()], layer=layer)
        world = native.World(scene, hands(right=('elevator', (8., 7., float(height(8)) + 1.8), ACROSS)))
    for step in range(260):
        press(world, lead, 8. if step < 24 else to)
        if step >= 24 and world.contact.hand('right')['position'][0] > to - .3:
            break
    return world


def left(world, x, y, height=slope):
    """The part of the layer left in the cells of columns ``x`` by ``y``."""
    cells = np.array([np.ravel_multi_index((i, j, int(height(i))), SHAPE) for i in x for j in y], np.int64)
    return sum(int(m).bit_count() for m in np.asarray(world.grid.mask(cells))) / (64. * len(cells))


@pytest.mark.parametrize('height', [slope, lambda i: 5], ids=['slope', 'level'])
def test_a_pressed_elevator_strips_the_pericranium_where_it_is_swept(height):
    world = scraped(2., height=height)
    assert world.contact.hand('right')['position'][0] > 20.
    assert left(world, range(11, 19), (6, 7, 8), height) < .05          # bare bone in its lane ...
    assert left(world, range(11, 19), (3, 4, 11), height) == 1.         # ... and beside it nothing is missing
    assert left(world, range(28, 36), (6, 7, 8), height) == 1.          # nor where it has not been
    assert set(world.cutting.ledger()['removedByLabel']) == {3}
    # it comes off for the work declared: the resistance times the lane's area
    hand = world.cutting.hand('right')
    assert hand['workTotalNmm'] == pytest.approx(PERICRANIUM['scrapeNPerMm'] * hand['areaTotalMm2'], rel=1e-6)
    assert hand['law'] == 'scrape' or hand['reason'] in ('BELOW_SCRAPING_LOAD', 'NO_INTERFACE_SWEPT', None)


def test_a_light_or_a_still_elevator_strips_nothing():
    glides = scraped(.6)                                                # 1.2 N, under the declared 2
    assert glides.contact.hand('right')['position'][0] > 20. and not glides.grid.removed_sub_samples
    assert glides.cutting.hand('right')['reason'] == 'BELOW_SCRAPING_PRESSURE'
    still = scraped(3., height=lambda i: 5, to=8.)                      # pressed at one place
    assert not still.grid.removed_sub_samples


@pytest.mark.parametrize('offset', [-3, 3])
def test_removing_a_sample_beside_the_lane_does_not_disable_a_supported_scrape(offset):
    def height(i):
        return 5

    def trial(revision, lead):
        scene, _ = slab(height, cover=1, scalp=0, tools=[elevator()],
                        layer={**PERICRANIUM, 'scrapeRevision': revision})
        w = native.World(scene, hands(right=('elevator', (8., 7., 6.8), ACROSS)))
        beside = int(np.ravel_multi_index((13, 7 + offset, 4), SHAPE))
        w.grid.clear(beside, 1 << 35)
        before = w.snapshot()
        # The query does not edit contact or change the archive.
        assert w.contact.surface_shifts(w.grid, [64 * beside + 34]).shape == (1, 3)
        assert before == w.snapshot()
        for step in range(180):
            press(w, lead, 8. if step < 24 else 22.)
        assert left(w, range(11, 16), (3, 4, 11), height) == 1.
        assert w.grid.removed_by_label().get(2) == 1
        return left(w, range(11, 16), (6, 7, 8), height)

    assert trial(2., 2.) > .9      # old law preserved
    assert trial(3., 2.) < .05
    assert trial(3., .6) == 1.


def test_no_scraping_on_an_unsupported_span():
    scene, _ = slab(lambda i: 5, cover=1, scalp=0, tools=[elevator()],
                    layer={**PERICRANIUM, 'scrapeRevision': 3.})
    w = native.World(scene, hands(right=('elevator', (8., 7., 6.8), ACROSS)))
    w.grid.clear_solid(dict(kind='box', centre=[13., 7., 2.5], axes=np.eye(3).tolist(), half=[2.5, 4., 2.]))
    for step in range(140):
        press(w, 2., 8. if step < 24 else 19.)
    assert left(w, range(12, 15), (6, 7, 8), lambda i: 5) == 1.


def test_undeclared_pericranium_stays_under_the_elevator():
    world = scraped(2., layer={})
    assert not world.grid.removed_sub_samples


def test_scraping_goes_on_after_a_restore():
    world = scraped(2., to=14.)
    saved = world.snapshot()
    end = scraped(2., world=world).digest()
    world.restore(saved)
    assert scraped(2., world=world).digest() == end



@pytest.mark.parametrize('side', [-.094, .15])
def test_released_cross_blade_remainder_ends_partial_without_turning_or_cutting(side):
    """Do not own a hand forever when the last fraction of a drag points straight into the flat."""
    for law, released in ((4., True), (5., False), (5., True)):
        world, face, _ = layered(top=2, bed=3)
        steer(world, [0., 0., -5.], .6, stroke=law)
        world.cancel_goal('right', 41)
        for _ in range(8):
            world.tick()
        h = world.hands()[1]
        p = list(h['commandPosition'])
        p[1] += side
        before = world.grid.removed_sub_samples
        world.set_goal(dict(slot='right', kind='move', pose=dict(position=p, quaternion=UPRIGHT),
                            parameters=dict(stroke=law, strokeEnd=float(released)), speedMmPerSecond=5.), 42)
        events = [e for _ in range(12) for e in world.tick()['goalEvents']]
        if law == 5. and released:
            assert len(events) == 1 and events[0]['status'] == 'partial'
            assert events[0]['reason'] == 'BLADE_FLAT_ACROSS_CUT'
        else:
            assert not events
        assert world.grid.removed_sub_samples == before
        assert abs(world.hands()[1]['position'][1] - h['position'][1]) < .01


@pytest.mark.parametrize('run', [3, 4])
def test_combined_stroke_unloads_excess_axial_spring_on_a_rise(run):
    """A rising support can wind up a spring even when the hand stops feeding it."""
    peaks = []
    for law in (4., 5.):
        world, _, _ = layered(top=1, bed=2, bone=lambda i: 4 + i // run)
        steer(world, [0., 0., -5.], 1.3, stroke=law)
        world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=[3., 0., -3.],
                            parameters=dict(stroke=law)))
        loads = []
        for step in range(108):
            world.tick()
            held = world.hands()[1]
            if step > 8:
                loads.append(FIRM * (held['position'][2] - held['commandPosition'][2]))
        peaks.append(np.median(loads))
        assert held['position'][0] > 11.
    assert peaks[0] > 12. and peaks[1] < 10., peaks
