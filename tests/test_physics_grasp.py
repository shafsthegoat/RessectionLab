"""P2c, material attachments in the resident world. Synthetic fixtures use millimetres and newtons."""
import os
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(physics_world.unavailable_reason(), allow_module_level=True)

from test_physics_contact import DOWN, _site, _start, _world, hands, move, place, pose, sphere

native = physics_world.module()
CENTRE = np.array([12., 12., 15.875])
G = [0., 0., -9.80665]


def jaws(**params):
    return dict(id='pair', toolShape=dict(profileId='pair', parts=[
        dict(a0=[0, 0, -2], b0=[0, 0, 0], a1=[i, 0, 0], b1=[i, 0, 0],
             radius=.35, role='working', form='fine-jaw') for i in (-.5, .5)],
        distalCount=2, minAperture=0., maxAperture=6., defaultAperture=2.), **params)


def coupon(*tools, friction=.5, tear=0., prony=(), fold=False, loose=False, gravity=None, density=None, ledge=False, piece=False):
    labels = np.zeros((28, 28, 24), np.uint16)
    labels[2:26, 2:26, 2:18] = 1
    if piece:
        labels[12:16, 12:16, 20:23] = 1  # 4 x 4 x 3 mm in the air, 1 mm from where the rim would start
    if ledge:
        labels[17:26, 2:26, 19:23] = 2  # a rim of bone over one side of the field
    if fold:
        labels[13:15, 11:17, 18:19] = 1
    if loose:
        labels[14, 14, 20] = 1 if loose == 'soft' else 2
        labels[2, 2, 21] = 2  # the exterior extends past the free fragment
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    regions = [dict(id=1, material='coupon', gripFriction=friction, **({'densityKgPerM3': density} if density else {})),
               dict(id=2, material='chip')]
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                    piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8),
                    startEmptied=np.zeros(0, np.int64), startCells=np.zeros(0, np.int64),
                    startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    soft = dict(regions=[dict(name='block', labels=[1], youngPa=[1000.], poissonRatio=.45, prony=list(prony),
                              cellsPerElement=2, slidingLabels=[], tensileTearStrain=tear)])
    return native.Scene(labels, affine, regions, list(tools), material, soft, gravity)


def goal(w, kind, slot='right', **fields):
    w.set_goal(dict(kind=kind, slot=slot, **fields))
    return w.tick()


def block(scene, tool='pair', p=CENTRE, q=DOWN, *, left=None):
    w = native.World(scene, hands(right=(tool, p, q), left=left))
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.declare('block', CENTRE, (6., 6., 8.))
    return w


def grasp(w):
    return w.grasp.hand('right')


@pytest.mark.parametrize('ticks', [60, pytest.param(50, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason='Shear viscosity leaves 0.001723 mm of lift after 50 ticks (limit 0.001 mm)'))])
def test_lift_fold_restore_release_and_relax(ticks):
    top = CENTRE + [0, 0, 1]
    w = block(coupon(jaws(), fold=True, prony=[[.5, .1]]), p=top)
    result = goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    assert result['outcomes'][0]['status'] == 'accepted'
    assert grasp(w)['material'] == 'coupon' and grasp(w)['samples'] > 0
    move(w, 'right', top + [0, 0, 1])
    w.tick()
    snap = w.snapshot()
    w.tick()
    expected = w.digest()
    w.restore(snap)
    w.tick()
    assert w.digest() == expected
    w.tick()
    lift = lambda: w.soft.displacement_at('block', top[None])[0, 2]
    print('fold', lift(), grasp(w))
    assert lift() > .7 and grasp(w)['reactionN'][2] < 0
    goal(w, 'release')
    assert not grasp(w)['holding'] and not np.any(grasp(w)['reactionN'])
    first = lift()
    for _ in range(ticks):
        w.tick()
    assert first > 0 and abs(lift()) < .001


def test_air_and_open_jaws():
    w = block(coupon(jaws()), p=CENTRE + [0, 0, 2])
    result = goal(w, 'grasp')
    assert result['outcomes'][0]['reasonCode'] == 'NO_MATERIAL_BETWEEN_JAWS'
    result = goal(w, 'grasp', pose=pose(CENTRE))
    for _ in range(6):
        if grasp(w)['holding']:
            break
        result = w.tick()
    assert grasp(w)['holding']
    assert result['goalEvents'][0]['status'] == 'done'
    result = goal(w, 'activate', parameters={'jawOpeningMm': 4.})
    assert result['holdEnds'][0]['reason'] == 'JAWS_OPENED'
    assert not grasp(w)['holding']


def test_rigid_follows_then_falls():
    p = np.array([12.5, 12.5, 20.5])
    w = block(coupon(jaws(), loose=True, gravity=G), p=p)
    cell = int(np.ravel_multi_index((14, 14, 20), (28, 28, 24)))
    w.rigid.make_body_from_cells(7, [cell], {2: 1200.}, position=p)
    goal(w, 'grasp')
    assert grasp(w)['body'] == 7
    move(w, 'right', p + [1, 0, 0])
    for _ in range(4):
        w.tick()
    np.testing.assert_allclose(w.rigid.state(7)['position'], p + [1, 0, 0])
    assert grasp(w)['reactionN'][2] == pytest.approx(1.2e-6 * G[2])
    goal(w, 'release')
    assert w.rigid.state(7)['position'][2] == pytest.approx(p[2] + .5 * G[2] * 1000/40**2)


BLOCK_KG = 4 * 4 * 3 * 1e-9 * 1040.
# A piece let go like this comes to rest. One that lands flat but for a millionth to half a degree rattles by 0.01 mm and never
# sleeps: that is the resting contact in rigid.cpp, not the grip.
ASKEW = [np.cos(.05), 0., np.sin(.05), 0.]
TURNED = [np.sqrt(.5), -np.sqrt(.5), 0., 0.]     # DOWN after a quarter turn about the shaft: the jaws close along y


def held_block(gravity=G, tear=0., parts=True, grip=2, **params):
    """Grip revision 2 holding a 4 x 4 x 3 mm block of the coupon whose sides are cut and whose base still holds."""
    scene = coupon(jaws(**params), gravity=gravity, density=1040., ledge=True, tear=tear)
    w = block(scene, p=CENTRE + [0, 0, 1.])
    w.attach.set_parameters(dict(farSamples=20000))   # the coupon is its own far field
    if parts:
        w.attach.set_parameters(dict(separationRevision=max(2, int(parts))))
    w.grasp.set_grip_revision(grip)
    for axis in (0, 1):
        for side in (-1, 1):
            half = np.array([3., 3., 2.])
            half[axis] = .5
            centre = np.array([12., 12., 14.])
            centre[axis] += 2.5 * side
            w.grid.clear_solid(dict(kind='box', centre=centre.tolist(), axes=np.eye(3).tolist(), half=half.tolist()))
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.}, pose=pose(CENTRE - [0, 0, 1.]))
    for _ in range(12):
        w.tick()
    assert grasp(w)['holding'] and not grasp(w)['body']
    return w


def test_cancelling_a_steer_keeps_the_gripped_load():
    worlds = [held_block() for _ in range(3)]
    for revision, w in enumerate(worlds, 1):
        goal(w, 'steer', velocityMmPerSecond=[0., 0., 4.], parameters={'steerReleaseRevision': revision})
        for _ in range(5):
            w.tick()
        assert grasp(w)['holding']
        w.cancel_goal('right')
        for _ in range(10):
            w.tick()
        assert grasp(w)['holding']
    for name in ('position', 'commandPosition', 'jawOpeningMm'):
        for w in worlds[1:]:
            np.testing.assert_array_equal(worlds[0].hands()[1][name], w.hands()[1][name])


def undercut(w):
    w.grid.clear_solid(dict(kind='box', centre=[12., 12., 12.5], axes=np.eye(3).tolist(), half=[3., 3., .5]))


def block_cells(w):
    """The body of each cell of the block, and its retained sub-samples by body (0: tissue)."""
    cells = np.array([np.ravel_multi_index((i, j, k), (28, 28, 24)) for i in range(12, 16) for j in range(12, 16) for k in (15, 16, 17)])
    owners = np.array([w.grid.owner(int(c)) for c in cells])
    kept = np.array([int(m).bit_count() for m in w.grid.mask(cells)])
    return owners, {int(o): int(kept[owners == o].sum()) for o in set(owners[kept > 0])}


def test_grip_revision_2_holds_along_the_whole_jaw():
    held = []
    for revision in (1, 2):
        w = block(coupon(jaws()), p=CENTRE - [0, 0, 1.5])
        w.grasp.set_grip_revision(revision)
        goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
        held.append(grasp(w)['samples'])
    assert held[1] > 2.5 * held[0] > 0   # 2 mm of jaw against the two tip discs


def test_a_grip_that_ends_with_part_of_its_material_lets_go_of_the_rest():
    """Revision 1: one lost sample ends the grip. The tissue that is left goes back to where it was."""
    w = block(coupon(jaws()), p=CENTRE - [0, 0, 1.])
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    move(w, 'right', CENTRE + [0, 0, .5])
    for _ in range(8):
        w.tick()
    below = lambda: w.soft.displacement_at('block', np.array([[12., 12., 12.]]))[0, 2]
    lifted = below()
    assert grasp(w)['holding'] and lifted > .02
    w.grid.clear_solid(dict(kind='box', centre=[13., 12., 15.5], axes=np.eye(3).tolist(), half=[1., 5., 2.]))
    assert [e['reason'] for e in w.tick()['holdEnds']] == ['GRIPPED_MATERIAL_LOST']
    for _ in range(60):
        w.tick()
    assert abs(below()) < .02 * lifted


def ridge(half, offset=0., clamp=1., p=CENTRE - [0, 0, 1.], opened=6., **scene):
    """Grip revision 2, open jaws round a ridge of the coupon ``2 half`` mm wide, its middle ``offset`` from theirs."""
    w = block(coupon(jaws(gripForceCapN=clamp), **scene), p=p)
    w.grasp.set_grip_revision(2)
    for side in (-1, 1):
        w.grid.clear_solid(dict(kind='box', centre=[12. + offset + side * (half + 2.), 12., 14.5], axes=np.eye(3).tolist(), half=[2., 4., 1.6]))
    goal(w, 'activate', parameters={'jawOpeningMm': opened})
    return w


def opening(w):
    return w.hands()[1]['jawOpeningMm']


def close(w, **parameters):
    """The jaws close on what is between them. Their opening tick by tick, and whether they hold."""
    w.set_goal(dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0., **parameters}))
    way = [(opening(w), False)]
    for _ in range(30):
        w.tick()
        way.append((opening(w), grasp(w)['holding']))
    return way


def test_the_jaws_press_what_they_hold_until_it_bears_their_force():
    """Between the faces (each .35 mm from the axis that the opening is measured at) a ridge of 4 and one of 3 mm."""
    reached = {}
    for half, clamp in ((2., 1.), (2., .1), (1.5, 1.), (1.5, .1)):
        w = ridge(half, clamp=clamp)
        way = close(w)
        steps = -np.diff([x for x, _ in way])
        assert np.all(steps > -1e-9) and steps.max() <= .5 + 1e-9                        # 20 mm/s
        first = next(x for x, held in way if held)
        assert 2 * half + .7 - .5 <= first < 2 * half + .7                                 # they hold it when both have reached it
        g, gap = grasp(w), way[-1][0] - .7
        thin, face = gap / (2 * half), g['samples'] * .25**3 / (2 * half)
        stress = 2e6 / 19. * 1000. / 3. * 1e-6 * (thin**-20. - thin**8.5) * 1e-6           # N/mm2, the declared law
        reached[half, clamp] = gap
        print(half, clamp, way[-1][0], thin, stress * face, g['bearsN'], g['samples'])
        assert g['bearsN'] == pytest.approx(clamp) and stress * face == pytest.approx(clamp, rel=.02)
        assert g['clampN'] == pytest.approx(clamp)
        assert g['stiffnessNPerMm'] == pytest.approx(4. * clamp * thin**2 / (2 * half * (1. - thin**3)), rel=.02)   # its shear
    assert reached[2., 1.] < reached[2., .1] < 4. and reached[1.5, 1.] < reached[1.5, .1] < 3.


def test_jaws_hold_only_what_both_of_them_press():
    w = ridge(.75, offset=-1.75)                               # 1.5 mm wide, against one jaw, nothing against the other
    way = close(w)
    held = [x for x, holds in way if holds]
    assert held and max(held) < 1.5 + .7                       # not before the other has come up to it
    u = w.soft.displacement_at('block', np.array([[10.25, 12., 15.]]))[0, 0]
    assert .8 < u < 2.                                         # and then they have it in the middle between them
    snap, digests = w.snapshot(), []
    for _ in range(2):
        for _ in range(4):
            goal(w, 'move', pose=pose(CENTRE - [0, 0, 1.]), speedMmPerSecond=15., parameters={'jawOpeningMm': 0.})
        digests.append(w.digest())
        w.restore(snap)
    assert digests[0] == digests[1]
    assert goal(w, 'activate', parameters={'jawOpeningMm': 3.})['holdEnds'][0]['reason'] == 'JAWS_OPENED'
    w = ridge(.75, offset=-1.75, opened=3.)
    assert not any(holds for _, holds in close(w)) or opening(w) < 2.2


def test_jaws_close_on_what_is_left_between_them():
    w = ridge(2.)
    close(w)
    whole, held = opening(w), grasp(w)['samples']
    w.grid.clear_solid(dict(kind='box', centre=[13., 12., 14.5], axes=np.eye(3).tolist(), half=[1., 4., 1.6]))   # half of its width goes
    w.tick()
    g = grasp(w)
    assert g['holding'] and g['samples'] < .6 * held and opening(w) - .7 < .6 * (whole - .7)
    w.grid.clear_solid(dict(kind='box', centre=[12., 12., 14.5], axes=np.eye(3).tolist(), half=[2., 4., 1.6]))
    assert [e['reason'] for e in w.tick()['holdEnds']] == ['GRIPPED_MATERIAL_LOST']


def test_a_grasp_reaches_ahead_with_open_jaws_and_closes_at_the_end_of_its_stroke():
    w = ridge(.75, offset=.25, p=CENTRE + [0, 0, 1.], opened=3.)
    stroke = dict(kind='grasp', slot='right', pose=pose(CENTRE - [0, 0, 1.]), speedMmPerSecond=8., parameters={'jawOpeningMm': 0.})
    w.set_goal(stroke)
    seen = []
    for _ in range(30):
        w.tick()
        seen.append((opening(w), grasp(w)['holding']))
    assert [x for x, _ in seen[:9]] == [3.] * 9 and seen[9][0] == pytest.approx(2.5)        # 2 mm at 0.2 mm a tick, then .5 mm a tick
    assert seen[-1][1] and seen[-1][0] < 2.2
    w = block(coupon(jaws()), p=CENTRE + [0, 0, 6.])     # nothing within the stroke: refused, and open as before
    w.grasp.set_grip_revision(2)
    goal(w, 'activate', parameters={'jawOpeningMm': 3.})
    w.set_goal({**stroke, 'pose': pose(CENTRE + [0, 0, 4.])})
    ends = [o for _ in range(20) for o in w.tick()['outcomes']]
    assert [o['reasonCode'] for o in ends if o['status'] == 'refused'] == ['NO_MATERIAL_BETWEEN_JAWS']
    assert opening(w) == 3. and not grasp(w)['holding']


@pytest.mark.parametrize('sever', [False, True])
def test_grip_sample_order_matches_the_original_scan(monkeypatch, sever):
    """Compare a free piece and the transfer of an attached piece to a new body."""
    def start(flags):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', flags)
        if sever:
            w = held_block(parts=True)
            undercut(w)
        else:
            w = free_piece()
            move(w, 'right', FREE + [2., 3., 2.])
        return w

    original = start('grid-scan-samples,grid-search-masks,attach-hash-window,attach-repeat-faces')
    fast = start('')
    assert fast.snapshot() == original.snapshot()
    for tick in range(8):
        if tick == 4:
            for w in (original, fast):
                w.restore(w.snapshot())
        original.tick()
        fast.tick()
        assert fast.snapshot() == original.snapshot()
        if tick == 0:
            assert grasp(fast)['body']


def test_a_held_piece_that_comes_free_is_handed_to_its_body_in_that_tick():
    w = held_block(parts=True)
    move(w, 'right', CENTRE + [0, 0, 1.5])
    for _ in range(12):
        w.tick()
    held, removed = grasp(w)['samples'], w.grid.removed_sub_samples
    middle, top = 14.5 + w.soft.displacement_at('block', np.array([[12., 12., 14.5]]))[0, 2], w.soft.displacement_at('block', np.array([[12., 12., 15.5]]))[0, 2] + 15.5
    snap = w.snapshot()
    undercut(w)
    cut = w.grid.removed_sub_samples - removed
    w.tick()
    g = grasp(w)
    assert g['holding'] and g['body'] and g['samples'] == held
    state = w.rigid.state(g['body'])
    assert state['sourceCells'] == 48 and state['mass'] == pytest.approx(BLOCK_KG)
    assert w.grid.removed_sub_samples == removed + cut          # nothing was lost at the hand-over
    assert top - middle > 1.2      # stretched by a quarter and more, it recoils to its own below the jaws
    assert middle < state['position'][2] == pytest.approx(top - 1., abs=.4)
    for _ in range(12):
        w.tick()
    # The severed base carries nothing: the jaws hold the weight of the piece alone.
    np.testing.assert_allclose(grasp(w)['reactionN'], [0, 0, BLOCK_KG * G[2]], atol=.01 * BLOCK_KG * 9.80665)
    digest = w.digest()
    w.restore(snap)
    undercut(w)
    for _ in range(13):
        w.tick()
    assert w.digest() == digest


def test_bone_stops_a_held_piece_and_a_weak_clamp_loses_it():
    w = held_block()
    undercut(w)
    move(w, 'right', CENTRE + [0, 0, 4.])
    for _ in range(20):
        w.tick()
    body = grasp(w)['body']
    assert body
    edge = lambda: w.rigid.state(body)['position'][0] + 2.
    assert edge() < 14.1
    # The rim starts at x = 15. The jaws go on by half a millimetre, the piece may not.
    move(w, 'right', CENTRE + [1.5, 0, 4.])
    for _ in range(12):
        w.tick()
        assert edge() < 15.01
    g = grasp(w)
    assert g['holding'] and edge() > 14.9
    lag = w.hands()[1]['position'][0] - w.rigid.state(body)['position'][0]
    assert lag > .4 and g['reactionN'][0] == pytest.approx(-g['stiffnessNPerMm'] * lag, rel=.02)
    w.set_goal(dict(kind='grasp', slot='right', parameters={'gripForceN': .001, 'jawOpeningMm': 0.}))
    ends = []
    for _ in range(4):
        ends += w.tick()['holdEnds']
    assert ends[0]['reason'] == 'CLAMP_FORCE_LIMIT'           # it is stopped along the closing direction
    assert w.rigid.state(body)['sourceCells'] == 48


def free_piece(clamp=1., friction=.5, q=DOWN, **scene):
    """Grip revision 2 holding a free piece of 50 mg by its upper two thirds, the jaws closed along x."""
    w = native.World(coupon(jaws(gripForceCapN=clamp), friction=friction, density=1040., piece=True, **scene), hands(right=('pair', FREE, q)))
    w.grasp.set_grip_revision(2)
    w.contact.set_parameters(dict(autoRegion=False))
    cells = [int(np.ravel_multi_index((i, j, k), (28, 28, 24))) for i in range(12, 16) for j in range(12, 16) for k in (20, 21, 22)]
    w.rigid.make_body_from_cells(7, cells, {1: 1040.}, friction=.5)
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    assert grasp(w)['body'] == 7
    return w


FREE = np.array([12., 12., 18.5])


def passed_on(w):
    """One tick of a free piece in zero gravity: what the jaws gave it by its momentum (N), less what struck it."""
    before = np.array(w.rigid.state(7)['velocity'])
    ends = w.tick()['holdEnds']
    state = w.rigid.state(7)
    struck = sum((np.array(c['impulseNs']) * (1 if c['a'] == 7 else -1) for c in w.rigid.contacts()['impulses']), np.zeros(3)) * 40.
    return state['mass'] * (np.array(state['velocity']) - before) * .04 - struck, struck, ends


def test_a_loose_piece_does_not_let_a_held_one_through_to_the_wall_behind_it():
    """The jaws push what they hold against a loose piece and that against the rim. All three stop, and the clamp ends it."""
    w = free_piece(ledge=True)
    w.rigid.make_body_from_cells(8, [int(np.ravel_multi_index((i, j, k), (28, 28, 24))) for i in (17, 18) for j in range(11, 17)
                                     for k in range(19, 23)], {2: 1900.}, friction=.5)
    move(w, 'right', FREE + [3.8, 0, 1.])
    ends = []
    while not ends:
        ends = w.tick()['holdEnds']
        held, loose = w.rigid.state(7)['position'][0], w.rigid.state(8)['position'][0]
        assert held + 2. < loose - 1. + 1e-3 and loose + 1. < 17. + 1e-3
    assert ends[0]['reason'] == 'CLAMP_FORCE_LIMIT' and held + 2. > 14.99


@pytest.mark.parametrize('friction,clamp', [(0., 1.), (.5, 2e-5), (.5, 4e-5), (.2, .01), (1., 1e-5)])
def test_jaws_give_a_free_piece_no_more_than_their_clamp_and_friction(friction, clamp):
    w = free_piece(clamp, friction)
    move(w, 'right', FREE + [2., 3., 2.])                    # along the closing direction and across it at once
    largest = np.zeros(2)
    for _ in range(16):
        held = grasp(w)
        force, _, ends = passed_on(w)
        largest = np.maximum(largest, [abs(force[0]), np.hypot(*force[1:])])
        if ends:
            break
        np.testing.assert_allclose(grasp(w)['reactionN'], -force, atol=1e-9 + 1e-6 * clamp)
    assert largest[0] <= clamp * (1. + 1e-9) and largest[1] <= friction * clamp * (1. + 1e-9)
    if friction == 0.:
        assert largest[1] < 1e-15 and ends[0]['reason'] == 'GRIP_SLIP'       # they slide off it
        np.testing.assert_allclose(w.rigid.state(7)['position'][1:], [12., 19.5], atol=1e-9)
    if 0. < friction * clamp <= 2e-5:
        assert largest[1] > .9 * friction * clamp        # and where more is asked, they give that


def test_a_piece_that_is_stopped_is_lost_at_its_clamp_and_not_beside_it():
    held, stretched = [], []
    for clamp in (.01, .02, .025, .03125, .04, .05, .06, .07, .1, .3, 1., 3.):
        w = free_piece(clamp, ledge=True)
        move(w, 'right', FREE + [5., 0., 0.])
        ends = []
        for _ in range(60):
            force, struck, ended = passed_on(w)
            ends += ended
            assert abs(force[0]) <= clamp * (1. + 1e-9) and abs(struck[0]) <= clamp * 1.02 + 2.1 * w.rigid.state(7)['mass'] * 15. * .04
            if ends:
                break
            np.testing.assert_allclose(grasp(w)['reactionN'], -force, atol=1e-9 + 1e-6 * clamp)    # the hand reads what is passed on
        assert [e['reason'] for e in ends] in ([], ['CLAMP_FORCE_LIMIT'])
        held.append(not ends)
        g = grasp(w)
        if g['holding']:
            stretched.append(g['stiffnessNPerMm'] * g['lagMm'])
            assert stretched[-1] <= clamp and -g['reactionN'][0] == pytest.approx(stretched[-1], rel=.02)
    assert held == sorted(held) and False in held and True in held          # every weaker clamp loses it, every stronger one holds


def test_jaws_are_never_beside_a_piece_that_they_hold():
    """A rim of bone stops the piece across the closing direction: the jaws slide off it, and until then they are on it."""
    w = free_piece(q=TURNED, ledge=True)
    move(w, 'right', FREE + [6., 0., 0.], q=TURNED)
    slid, ends = 0., []
    for _ in range(40):
        ends += w.tick()['holdEnds']
        g = grasp(w)
        slid += g['slidMm']
        if ends:
            break
        assert g['lagMm'] <= .35 * (1. + 1e-9) and np.hypot(*np.array(g['reactionN'])[[0, 2]]) <= .5 + 1e-9
    assert [e['reason'] for e in ends] == ['GRIP_SLIP'] and slid > .5
    assert w.rigid.state(7)['position'][0] < 13.51                             # it stands at the rim, 1 mm on


@pytest.mark.parametrize('friction,clamp,way', [
    (0., 1., (0., 3., 0.)), (.5, .004, (0., 3., 0.)), (.5, .006, (.5, 3., 1.)), (.2, .02, (-.5, 3., 1.)), (.5, .001, (3., 0., 0.))])
def test_jaws_give_attached_tissue_no_more_than_their_clamp_and_friction(friction, clamp, way):
    w = strip(clamp, friction)
    move(w, 'right', TONGUE + way, speed=10.)
    largest, ends = np.zeros(2), []
    for tick in range(60):
        if tick == 1:
            snap = w.snapshot()                  # in the middle of a slide
        ends += w.tick()['holdEnds']
        g, root = grasp(w), np.array(w.soft.report('strip')['dirichlet'][501])
        # What the fixed root bears is what the jaws gave, but for the little that the strip's own mass takes.
        largest = np.maximum(largest, [abs(root[0]), np.hypot(*root[1:])])
        assert abs(g['reactionN'][0]) <= clamp * (1. + 1e-6) and np.hypot(*g['reactionN'][1:]) <= friction * clamp * (1. + 1e-6) + 1e-12
        assert abs(g['momentNmm'][0]) <= friction * clamp * 1.2 + 1e-12 and np.hypot(*g['momentNmm'][1:]) <= clamp * 1.2
        if ends:
            break
    digest = w.digest()
    print(friction, clamp, way, largest, ends, tick, g)
    assert largest[0] <= clamp + 1e-4 and .9 * friction * clamp * (way[0] < 3.) <= largest[1] <= friction * clamp + 1e-4
    assert [e['reason'] for e in ends] == ['CLAMP_FORCE_LIMIT' if way[0] == 3. else 'GRIP_SLIP']
    w.restore(snap)
    for _ in range(tick):
        w.tick()
    assert w.digest() == digest


TONGUE = np.array([12., 12., 10.5])


def strip(clamp, friction):
    """A tongue of tissue 8 mm long, 2 wide and 3 high on a fixed root, jaws closed on its sides near the free end."""
    labels = np.zeros((26, 26, 20), np.uint16)
    labels[2:24, 2:8, 2:14] = 1
    labels[13:15, 8:16, 11:14] = 1
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                    piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8),
                    startEmptied=np.zeros(0, np.int64), startCells=np.zeros(0, np.int64),
                    startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    soft = dict(regions=[dict(name='strip', labels=[1], youngPa=[3000.], poissonRatio=.45, prony=[], cellsPerElement=1,
                              slidingLabels=[], tensileTearStrain=0.)])
    scene = native.Scene(labels, affine, [dict(id=1, material='coupon', gripFriction=friction, densityKgPerM3=1040.)],
                         [jaws(gripForceCapN=clamp)], material, soft, None)
    w = native.World(scene, hands(right=('pair', TONGUE)))
    w.grasp.set_grip_revision(2)
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.declare('strip', [12., 8., 11.], [5., 8., 4.])
    w.soft.set_dirichlet('strip', 501, (12., 3., 11.), (5., .1, 3.), (0., 0., 0.), 7)
    goal(w, 'activate', parameters={'jawOpeningMm': 4.})
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    for _ in range(12):
        w.tick()
    assert grasp(w)['samples'] > 60
    return w


@pytest.mark.parametrize('revision', [2, 3])
def test_a_released_piece_falls_strikes_and_rests(revision):
    w = held_block(parts=revision)
    undercut(w)
    move(w, 'right', CENTRE + [0, 0, 4.], q=ASKEW)
    for _ in range(24):
        w.tick()
    body, removed = grasp(w)['body'], w.grid.removed_sub_samples
    height = w.rigid.state(body)['position'][2]
    goal(w, 'release')
    first = w.rigid.state(body)['position'][2] - height
    assert -.004 < first - .5 * G[2] * 1000 / 40**2 < .004     # free fall although the closed jaws still stand in it
    struck = 0.
    for _ in range(60):
        speed = -w.rigid.state(body)['velocity'][2]
        w.tick()
        struck = max(struck, speed if w.rigid.contacts()['impulses'] else 0.)
    state = w.rigid.state(body)
    assert struck > 100. and state['asleep']
    assert state['position'][2] < height - 2. and w.grid.removed_sub_samples == removed


def test_jaws_leave_the_dent_of_a_piece_they_let_go_but_do_not_pass_through_it():
    pushed = {}
    for way in ([0., 0., 4.], [6., 0., 0.], [-6., 0., 0.]):
        w = free_piece()
        goal(w, 'release', parameters={'jawOpeningMm': 0.})          # they stay closed, in the piece
        move(w, 'right', FREE + way)
        struck = 0.
        for _ in range(20):
            w.tick()
            struck += sum(np.linalg.norm(c['impulseNs']) for c in w.rigid.contacts()['impulses'])
        pushed[way[0]] = w.rigid.state(7)['position'][0] - 12., struck
    assert abs(pushed[0.][0]) < .01 and pushed[0.][1] == 0.          # back out along the shaft: free
    assert pushed[6.][0] > 1. and pushed[-6.][0] < -1. and min(pushed[6.][1], pushed[-6.][1]) > 0.


def test_the_grip_revision_does_not_change_under_jaws_that_still_stand_in_a_piece():
    w = free_piece()
    with pytest.raises(ValueError, match='holds'):
        w.grasp.set_grip_revision(1)
    goal(w, 'release', parameters={'jawOpeningMm': 0.})
    with pytest.raises(ValueError, match='let go'):
        w.grasp.set_grip_revision(1)
    move(w, 'right', FREE + [6., 0., 0.])
    snap = w.snapshot()
    w.tick()
    digest = w.digest()
    w.restore(snap)                                                    # the overlap is not state: the poses say it
    w.tick()
    assert w.digest() == digest
    move(w, 'right', FREE + [0., 0., 8.])
    for _ in range(40):
        w.tick()
    w.grasp.set_grip_revision(1)
    snap = w.snapshot()
    w.tick()
    digest = w.digest()
    w.restore(snap)
    w.tick()
    assert w.digest() == digest


def test_a_grip_outlives_the_samples_it_loses_until_none_is_left():
    w = held_block()
    held = grasp(w)['samples']
    clear = lambda x, half: w.grid.clear_solid(dict(kind='box', centre=[x, 12., 15.], half=[half, 2., 1.], axes=np.eye(3).tolist()))
    clear(11., 1.)                                          # the tool of the other hand takes a part of the patch
    assert not w.tick()['holdEnds'] and 0 < grasp(w)['samples'] < held
    move(w, 'right', CENTRE + [0, 0, 1.])
    for _ in range(12):
        assert not w.tick()['holdEnds']
    assert -grasp(w)['reactionN'][2] > BLOCK_KG * 9.80665   # and the rest still pulls
    clear(12., 2.)
    assert [e['reason'] for e in w.tick()['holdEnds']] == ['GRIPPED_MATERIAL_LOST']


@pytest.mark.parametrize('revision', [2, 3])
@pytest.mark.parametrize('order', ['grasped, then freed', 'freed, then grasped'])
def test_a_free_piece_is_a_body_on_every_tick_until_it_rests(order, revision):
    w = held_block(parts=revision)
    cells = [int(np.ravel_multi_index((i, j, k), (28, 28, 24))) for i in range(12, 16) for j in range(12, 16) for k in (15, 16, 17)]
    if order == 'freed, then grasped':
        goal(w, 'release')
    assert {w.grid.owner(c) for c in cells} == {0}
    undercut(w)
    removed, ids = w.grid.removed_sub_samples, set()

    def tick():
        w.tick()
        owners = {w.grid.owner(c) for c in cells}
        ids.update(owners)
        assert len(owners) == 1 and 0 not in owners                       # every cell belongs to one and the same body
        state = w.rigid.state(owners.pop())
        assert state['sourceCells'] == 48 and w.attach.report()['held'] == 0 and w.grid.removed_sub_samples == removed
        assert state['position'][2] > 12.9                               # from where the sagged tissue had it, never through what is under it
        return state

    for _ in range(12):
        tick()
    if order == 'freed, then grasped':
        # the jaws that let it go stand on it: a piece that yields goes down under them, so they reach a little deeper
        goal(w, 'grasp', parameters={'jawOpeningMm': 0.}, pose=pose(CENTRE - [0, 0, 1. if revision == 2 else 1.7]))
    move(w, 'right', CENTRE + [0, 0, 4.], q=ASKEW)
    for _ in range(28):
        state = tick()
    assert grasp(w)['body'] in ids and state['position'][2] > 17.
    goal(w, 'release')
    path = np.array([tick()['position'] for _ in range(100)])
    assert len(ids) == 1 and not grasp(w)['holding']
    assert path[-1, 2] < 14. and np.ptp(path[-40:], axis=0).max() < .05          # it lies on the floor of its pit


@pytest.mark.parametrize('grip,parts,edited_elsewhere', [(1, True, False), (1, True, True), (2, False, False)])
def test_a_piece_that_its_hold_keeps_as_tissue_is_a_body_once_it_is_let_go(grip, parts, edited_elsewhere):
    """Without both revisions 2 held tissue moves as tissue. Free but held it is asked about every tick, and falls when let go."""
    w = held_block(parts=parts, grip=grip)
    undercut(w)
    for i in range(60):
        w.tick()
        owners, _ = block_cells(w)
        assert set(owners) == {0} and w.attach.report()['held'] == 1, i
        if i == 10:
            move(w, 'right', CENTRE + [0, 0, 6.])
    if edited_elsewhere:
        w.grid.clear_solid(dict(kind='box', centre=[3., 3., 14.], axes=np.eye(3).tolist(), half=[.5, .5, .5]))
    removed = w.grid.removed_sub_samples
    goal(w, 'release')
    heights = []
    for _ in range(100):
        owners, kept = block_cells(w)
        assert len(set(owners)) == 1 and 0 not in owners and w.grid.removed_sub_samples == removed
        heights.append(w.rigid.state(int(owners[0]))['position'][2])
        w.tick()
    assert heights[0] > 16. and min(heights) > 12.9 and heights[-1] < 13.6 and np.ptp(heights[-40:]) < .01


@pytest.mark.parametrize('slit', [0., .25])
def test_both_pieces_between_the_jaws_are_bodies_in_the_tick_that_frees_them(slit):
    """A slit across the jaws and a cut under both halves. The jaws keep the half with more between them. The other falls."""
    w = held_block(parts=True)
    if slit:
        w.grid.clear_solid(dict(kind='box', centre=[11.75, 12., 14.], axes=np.eye(3).tolist(), half=[slit, 3., 2.]))
    w.tick()
    _, kept = block_cells(w)
    undercut(w)
    removed = w.grid.removed_sub_samples
    w.tick()
    owners, bodies = block_cells(w)
    assert 0 not in bodies and len(bodies) == (2 if slit else 1) and sum(bodies.values()) == sum(kept.values())
    held = grasp(w)['body']
    assert held in bodies and grasp(w)['holding'] and w.attach.report()['held'] == 0
    move(w, 'right', CENTRE + [0, 0, 6.], q=ASKEW)
    for _ in range(40):
        assert not w.tick()['holdEnds']
        assert block_cells(w)[1] == bodies and w.grid.removed_sub_samples == removed
    assert w.rigid.state(held)['position'][2] > 18.
    for other in set(bodies) - {held}:
        assert w.rigid.state(other)['position'][2] < 14.
    goal(w, 'release')
    for _ in range(100):
        w.tick()
    assert all(w.rigid.state(b)['asleep'] for b in bodies)


@pytest.mark.parametrize('z,half', [(12.5, .5), (12.5, .125), (13., .125), (13.25, .125)])
def test_a_cut_through_the_middle_of_cells_loses_nothing_beside_it(z, half):
    """A thin cut leaves parts of one source cell on both sides. Each cell goes whole to the side with more of it."""
    w = held_block(parts=True)
    before = w.grid.removed_sub_samples
    w.grid.clear_solid(dict(kind='box', centre=[12., 12., z], axes=np.eye(3).tolist(), half=[3., 3., half]))
    cut = w.grid.removed_sub_samples
    assert cut > before
    w.tick()
    assert w.grid.removed_sub_samples - cut == sum(n for *_, n in w.attach.crumbs()[0])      # nothing vanishes: crumbs lie there
    assert grasp(w)['body'] and 0 not in block_cells(w)[1]


def test_a_blade_that_cuts_the_held_end_off_books_all_that_leaves_the_tissue():
    """A strip on a broad root, drawn by the forceps and cut through by a real blade."""
    from test_physics_cutting import ACROSS, blade
    labels = np.zeros((26, 26, 20), np.uint16)
    labels[2:8, 2:24, 2:14] = 1
    labels[8:16, 13:15, 12:14] = 1
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    entries = [dict(id=1, material='soft_tissue', densityKgPerM3=1040., gripFriction=.5, cuttingToughnessNPerMm=.1, wedgeResistanceMPa=0.)]
    region = dict(name='strip', labels=[1], youngPa=[2.25e7], poissonRatio=.45, prony=[], cellsPerElement=1, slidingLabels=[], tensileTearStrain=.34)
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                    piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8), startEmptied=np.zeros(0, np.int64),
                    startCells=np.zeros(0, np.int64), startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    scene = native.Scene(labels, affine, entries, [jaws(gripForceCapN=3.), blade(edge=6., radius=.2, stiffness=4., cap=10.)], material, dict(regions=[region]), None)
    w = native.World(scene, hands(right=('pair', [12., 12., 11.], TURNED), left=('blade', [8., 12., 13.], ACROSS)))
    w.grasp.set_grip_revision(2)
    w.attach.set_parameters(dict(separationRevision=2, farSamples=20000))
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.declare('strip', [8., 12., 11.], [8., 5., 4.])
    w.soft.set_dirichlet('strip', 501, (3., 12., 11.), (.1, 4., 3.), (0., 0., 0.), 7)
    goal(w, 'activate', parameters={'jawOpeningMm': 4.})
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    for _ in range(12):
        w.tick()
    move(w, 'right', [12., 12., 11.2], 5., TURNED)
    for _ in range(12):
        w.tick()
    load = np.linalg.norm(grasp(w)['reactionN'])
    move(w, 'left', [8., 12., 8.5], 1., ACROSS)
    def beside():
        """What is gone and no edge took: on every tick it lies there as crumbs."""
        return w.grid.removed_sub_samples - sum(w.cutting.ledger()['removedByLabel'].values()) - sum(n for *_, n in w.attach.crumbs()[0])
    for _ in range(240):
        assert not w.tick()['holdEnds'] and not beside()
        if grasp(w)['body']:
            break
    assert w.cutting.ledger()['removedByLabel'][1] > 50 and grasp(w)['body']                    # the edge is through
    move(w, 'right', [16., 12., 12.], 5., TURNED)                   # clear of the blade and the stump
    for _ in range(40):
        assert not w.tick()['holdEnds'] and not beside() and grasp(w)['body']
    assert load > 0. and np.linalg.norm(grasp(w)['reactionN']) < .01 * load      # a cut attachment carries nothing


def test_a_loaded_pull_parts_the_bed_and_loses_nothing():
    w = held_block(tear=.34, parts=True)
    removed, load, parted = w.grid.removed_sub_samples, [-grasp(w)['reactionN'][2]], 0
    move(w, 'right', CENTRE + [0, 0, 5.])
    for _ in range(80):
        ended = w.tick()['holdEnds']
        assert not ended
        parted += w.attach.report()['parted']
        load.append(-grasp(w)['reactionN'][2])
        if grasp(w)['body']:
            break
    body = grasp(w)['body']
    assert body and parted >= 16                     # the 4 x 4 cells of the neck, as one or more planes
    assert load[0] < .5 * max(load) and max(load) > 8 * BLOCK_KG * 9.80665     # it resists, and more the further it is drawn
    for _ in range(20):
        w.tick()
    weight = w.rigid.state(body)['mass'] * 9.80665
    assert abs(-grasp(w)['reactionN'][2] - weight) < .01 * max(load)            # a parted bed carries nothing
    assert w.grid.removed_sub_samples == removed


def test_a_pull_on_uncut_lesion_tears_a_piece_out():
    """The prepared start, no trench: the wide patch between the jaws shuts the faces at the most stretched place, and the bed parts all the same."""
    w = _world(*_start('prepared'))
    w.grasp.set_grip_revision(2)
    w.attach.set_parameters(dict(separationRevision=2))
    q = w.hands()[1]['quaternion']
    out = np.array([-.204, .232, .951]) / np.linalg.norm([-.204, .232, .951])
    at = lambda mm: dict(position=(np.array([5.335, 18.626, 97.105]) + mm * out).tolist(), quaternion=list(q))
    goal(w, 'exchange', instrument='tumor_forceps')
    goal(w, 'place', pose=at(6.), parameters={'jawOpeningMm': 6.})
    goal(w, 'move', pose=at(-3.1), speedMmPerSecond=12., parameters={'jawOpeningMm': 6.})
    for _ in range(32):
        w.tick()
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    goal(w, 'move', pose=at(12.), speedMmPerSecond=5., parameters={'jawOpeningMm': 0.})
    for _ in range(120):
        assert not w.tick()['holdEnds']
        if grasp(w)['body']:
            break
    loose, taken = w.attach.crumbs()
    assert w.rigid.state(grasp(w)['body'])['sourceCells'] > 10 and w.grid.removed_sub_samples == sum(n for *_, n in loose) and not taken


def test_a_world_restored_in_the_middle_of_a_separation_goes_on_the_same():
    w = held_block(tear=.34, parts=True)
    move(w, 'right', CENTRE + [0, 0, 5.])
    while not w.attach.report()['parted']:
        w.tick()
    digests = []
    snap = w.snapshot()              # the faces open in the next tick
    for again in range(2):
        digests.append([])
        for _ in range(12):
            w.tick()
            digests[-1].append(w.digest())
        w.restore(snap)
    assert digests[0] == digests[1]


def test_parted_faces_carry_no_load_and_free_whole_cells():
    w = held_block(parts=True)
    move(w, 'right', CENTRE + [0, 0, 1.5])
    for _ in range(40):
        w.tick()
    load, removed = -grasp(w)['reactionN'][2], w.grid.removed_sub_samples
    assert load > 5 * BLOCK_KG * 9.80665
    k = 14                                          # cells 14 and 15 meet at z = 13, the foot of the block
    faces = [(int(np.ravel_multi_index((i, j, k), (28, 28, 24))), 2) for i in range(12, 16) for j in range(12, 16)]
    assert w.grid.part(faces) == 16 and w.grid.part(faces) == 0
    snap = w.snapshot()
    for _ in range(12):
        w.tick()
    state = w.rigid.state(grasp(w)['body'])
    assert state['sourceCells'] == 48 and w.grid.removed_sub_samples == removed
    assert abs(-grasp(w)['reactionN'][2] - BLOCK_KG * 9.80665) < .01 * load
    digest = w.digest()
    w.restore(snap)
    for _ in range(12):
        w.tick()
    assert w.digest() == digest


@pytest.mark.parametrize('revision', [2, 3])
@pytest.mark.parametrize('drawn', [0., 2.])           # parted at rest, and after the pull has drawn piece and bed up
def test_a_piece_leaves_the_bed_it_fits_and_meets_it_again(drawn, revision):
    w = block(coupon(jaws(), gravity=G, density=1040.), p=CENTRE + [.75, .5, -1.])
    w.attach.set_parameters(dict(farSamples=20000, separationRevision=revision))
    w.grasp.set_grip_revision(2)
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    if drawn:
        move(w, 'right', CENTRE + [.75, .5, drawn - 1.])
        for _ in range(40):
            w.tick()
    cell = lambda *at: int(np.ravel_multi_index(at, (28, 28, 24)))
    span = range(12, 16)                               # 4 x 4 x 3 cells inside whole tissue: a bed on five sides
    faces = [(cell(i, j, 14), 2) for i in span for j in span]
    faces += [(cell(*((n, j) if axis == 0 else (j, n)), k), axis) for axis in (0, 1) for n in (11, 15) for j in span for k in (15, 16, 17)]
    w.grid.part(faces)
    removed, load, weight = w.grid.removed_sub_samples, [], BLOCK_KG * 9.80665
    move(w, 'right', CENTRE + [.75, .5, 5.])
    for _ in range(120):
        assert not w.tick()['holdEnds']
        load.append(np.linalg.norm(grasp(w)['reactionN']) if grasp(w)['body'] else 0.)
    body = grasp(w)['body']
    assert w.rigid.state(body)['sourceCells'] == 48 and max(load[3:]) < 3 * weight     # it does not wedge
    goal(w, 'release')
    for _ in range(80):
        w.tick()
    state = w.rigid.state(body)
    assert state['asleep'] and state['position'][2] > (14.4 if revision == 2 else 14.3) and w.grid.removed_sub_samples == removed   # back on its floor or rim


PIECE = [int(np.ravel_multi_index((i, j, k), (28, 28, 24))) for i in range(12, 16) for j in range(12, 16) for k in (20, 21, 22)]
LAYER = .59 * 48. ** (1 / 3)                             # mm of each side that is squeezed (rigid_yield.hpp), for 48 mm3


def loose_piece(revision, **scene):
    w = native.World(coupon(jaws(), density=1040., piece=True, **scene), hands())
    w.contact.set_parameters(dict(autoRegion=False))
    w.attach.set_parameters(dict(separationRevision=revision))
    return w


@pytest.mark.parametrize('revision', [2, 3])
def test_a_soft_piece_is_drawn_out_past_lips_that_stand_in_its_way(revision):
    """4 mm of 1 kPa tissue through a gap of 3 mm in the same tissue. Stiff boxes (revision 2) never move, whatever the pull."""
    w = native.World(coupon(jaws(), gravity=G, density=1040.), hands(right=('pair', [12., 12., 10.5])))
    w.contact.set_parameters(dict(autoRegion=False))
    w.attach.set_parameters(dict(farSamples=20000, separationRevision=revision))
    w.grasp.set_grip_revision(2)
    cells = [int(np.ravel_multi_index((i, j, k), (28, 28, 24))) for i in range(12, 16) for j in range(12, 16) for k in (12, 13, 14)]
    w.rigid.make_body_from_cells(7, cells, {1: 1040.}, friction=.5)
    w.grid.clear_solid(dict(kind='box', centre=[12., 12., 14.5], axes=np.eye(3).tolist(), half=[1.5, 2.5, 1.5]))
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    assert grasp(w)['body'] == 7
    move(w, 'right', [12., 12., 18.5])
    peak = 0.
    for i in range(60):
        lost = w.tick()['holdEnds']
        if i == 10:
            snap = w.snapshot()                          # between the lips
        peak = max(peak, np.linalg.norm(grasp(w)['reactionN']))
        if lost:
            break
    z = w.rigid.state(7)['position'][2]
    print('revision', revision, 'peak mN', 1e3 * peak, 'z', z, 'held', grasp(w)['holding'])
    if revision == 2:
        assert peak > .1 and z < 11.6
        return
    # Each lip presses .5 mm deep on at most 4 x 3 mm: 1.6 mN, friction .5, the weight .5 mN, and as much again to part them.
    assert grasp(w)['body'] == 7 and z > 19. and peak < 6e-3
    assert w.grid.removed_sub_samples == 64 * 3 * 5 * 3
    digest = w.digest()
    w.restore(snap)
    for _ in range(49):
        w.tick()
    assert w.digest() == digest


def test_a_soft_piece_thrown_down_on_a_slope_neither_bounces_nor_slides():
    """950 mm/s, a fall of 46 mm; gravity 18 degrees off the surface's normal, friction .5. (The released piece of the prepared head.)"""
    w = loose_piece(3, gravity=[2.02, -2.27, -9.32])
    w.rigid.make_body_from_cells(7, PIECE[:22], {1: 1040.}, position=(8., 14., 19.), velocity=(190., -218., -950.), friction=.5)
    path, struck = [], None
    for i in range(40):
        w.tick()
        path.append(w.rigid.state(7)['position'])
        struck = i if struck is None and w.rigid.contacts()['impulses'] else struck
    path = np.array(path)
    print('struck in tick', struck, 'highest after', path[struck:, 2].max(), 'way', np.ptp(path[struck + 4:], axis=0))
    assert w.rigid.state(7)['asleep'] and path[struck:, 2].max() < 19. and np.ptp(path[struck + 4:], axis=0).max() < .5
    assert 16. < path[-1, 2] < 18. and np.all((path[-1, :2] > 1.) & (path[-1, :2] < 24.))


@pytest.mark.parametrize('floor', ['tissue', 'bone'])
def test_a_dropped_soft_piece_never_passes_through_and_lies_as_deep_as_its_weight_presses_it(floor):
    w = loose_piece(3, gravity=G, ledge=floor == 'bone')
    top, x = (16., 8.) if floor == 'tissue' else (21., 19.5)
    w.rigid.make_body_from_cells(7, PIECE, {1: 1040.}, position=(x, 12., top + 20.), friction=.5)
    low = top + 20.
    for _ in range(80):
        w.tick()
        low = min(low, w.rigid.state(7)['position'][2])
        if not w.rigid.state(7)['asleep']:
            force = 40. * sum(np.array(c['impulseNs']) for c in w.rigid.contacts()['impulses']) if w.rigid.contacts()['impulses'] else np.zeros(3)
    state = w.rigid.state(7)
    pressure = 48. * 1040e-9 * 9806.65 / 16.              # mN/mm2 on its 4 x 4 mm; E is 1 mN/mm2
    soft = LAYER * (2. if floor == 'tissue' else 1.)
    depth = pressure * soft / (1. + pressure)
    print(floor, 'lowest', low - top, 'rests', state['position'][2] - top, 'expected', 1.5 - depth, 'force mN', 1e3 * force)
    assert state['asleep'] and state['position'][2] == pytest.approx(top + 1.5 - depth, abs=.01)
    assert force == pytest.approx([0., 0., state['mass'] * 9.80665], rel=.02, abs=1e-6)
    assert low > top + 1.5 - soft


def test_two_soft_pieces_that_meet_keep_their_momentum():
    w = loose_piece(3)
    half = lambda low: [c for c in PIECE if (np.unravel_index(c, (28, 28, 24))[0] < 14) == low]
    w.rigid.make_body_from_cells(7, half(True), {1: 1040.}, position=(8., 12., 20.), velocity=(60., 0., 0.), friction=.5)
    w.rigid.make_body_from_cells(8, half(False), {1: 1040.}, position=(12., 12.7, 20.4), friction=.5)

    def momentum():
        states = [w.rigid.state(b) for b in (7, 8)]
        p = [np.array(s['momentumKgMS']) for s in states]
        return np.concatenate([sum(p), sum(np.array(s['angularMomentumKgM2S']) + np.cross(np.array(s['position']) * 1e-3, q)
                                       for s, q in zip(states, p))])
    first, met = momentum(), 0
    for _ in range(12):
        w.tick()
        met += bool(w.rigid.contacts()['impulses'])
        assert momentum() == pytest.approx(first, abs=1e-12 * np.abs(first).max())
    apart = np.array(w.rigid.state(8)['position']) - w.rigid.state(7)['position']
    speed = [np.linalg.norm(w.rigid.state(b)['velocity']) for b in (7, 8)]
    print('met', met, 'apart', apart, 'speed', speed)
    assert met and apart[0] > 2. and speed[1] > 10.


@pytest.mark.parametrize('wide', [1, 2])                 # one cell becomes a crumb, two a body
def test_a_corner_that_breaks_off_in_the_jaws_leaves_the_rest_in_them(wide):
    w = held_block(parts=True)
    move(w, 'right', CENTRE + [0, 0, 1.])
    for _ in range(30):
        w.tick()
    held, load = grasp(w)['samples'], -grasp(w)['reactionN'][2]
    cell = lambda *at: int(np.ravel_multi_index(at, (28, 28, 24)))
    corner = {(13, 14, k) for k in range(17, 17 - wide, -1)}          # under the middle of the jaws, at the top of the block
    faces = [(cell(*c), axis) for c in corner for axis in (0, 1, 2)]
    faces += [(cell(*(np.array(c) - np.eye(3, dtype=int)[axis])), axis) for c in corner for axis in (0, 1, 2)]
    w.grid.part([f for f in faces if wide == 1 or f != (cell(13, 14, 16), 2)])        # two cells stay one piece
    for _ in range(12):
        assert not w.tick()['holdEnds']
    g = grasp(w)
    assert g['holding'] and not g['body'] and held > g['samples'] > .5 * held
    assert -g['reactionN'][2] > .5 * load                             # the attached rest still resists
    bodies = w.attach.detachments()
    assert [b['samples'] for b in bodies] == [128] * (wide - 1) and sum(n for *_, n in w.attach.crumbs()[0]) == 64 * (2 - wide)
    w.grid.part([(cell(i, j, 14), 2) for i in range(12, 16) for j in range(12, 16)])
    for _ in range(4):
        assert not w.tick()['holdEnds']
    assert w.rigid.state(grasp(w)['body'])['sourceCells'] == 48 - wide


def test_blunt_pressure_neither_clears_nor_parts():
    w = block(coupon(jaws(), tear=.05), p=CENTRE + [0, 0, 1.])
    w.attach.set_parameters(dict(separationRevision=2))
    removed = w.grid.removed_sub_samples
    move(w, 'right', CENTRE - [0, 0, 3.])
    for _ in range(30):
        w.tick()
        assert w.attach.report()['parted'] == 0
    assert w.soft.exposure('block')['peakTensile'] > .05 and w.grid.removed_sub_samples == removed


def test_a_crumb_stays_where_it_lands_until_suction_takes_it():
    from test_physics_cutting import tube_tool
    w = native.World(coupon(tube_tool(), gravity=G, density=1040.), hands(right=('tube', CENTRE + [0, 0, 6.], DOWN)))
    w.contact.set_parameters(dict(autoRegion=False))
    w.attach.set_parameters(dict(farSamples=20000, separationRevision=2))
    cell = lambda *at: int(np.ravel_multi_index(at, (28, 28, 24)))
    kept = 0x33                                        # four sub-samples left hanging in a pit of 3 x 3 x 5 cells
    for i in range(12, 15):
        for j in range(12, 15):
            for k in range(13, 18):
                w.grid.clear(cell(i, j, k), (1 << 64) - 1 & ~(kept if (i, j, k) == (13, 13, 16) else 0))
    cut = w.grid.removed_sub_samples
    w.tick()
    fell = [(cell(13, 13, 13), 1, 4)]                  # on the floor of the pit
    assert w.attach.crumbs() == (fell, {}) and not w.attach.detachments()
    assert w.grid.removed_sub_samples == cut + 4
    snap, digest = w.snapshot(), w.digest()
    goal(w, 'place', pose=pose([11.5, 11.5, 12.2]))    # the mouth over it, switched off
    assert w.attach.crumbs() == (fell, {})
    goal(w, 'activate')
    w.tick()
    assert w.attach.crumbs() == ([], {1: 4})
    w.restore(snap)
    assert w.attach.crumbs() == (fell, {}) and w.digest() == digest


def device(name, **overrides):
    from types import SimpleNamespace
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX
    from resectionlab.surgical_tools import OPERATIVE_TOOLS
    params = dict(operativeToolProfileV1=PROFILE_INDEX[name], operativeToolAssemblyRevision=2, jawOpeningMm=2.)
    engine = SimpleNamespace(_operative=True, parameters=lambda slot: params)
    return {**physics_world._instrument_input(engine, name, OPERATIVE_TOOLS[name]), **overrides}


def test_plate_carries_gravity_then_fails_under_load():
    from test_physics_fluid import box_scene
    labels = np.zeros((14,14,14), np.uint16)
    labels[1:6, 1:10, 1:6] = 1
    labels[7,5,5] = 1
    tool = device('fixation_driver', plateStrengthN=.001)
    scene = box_scene(labels, tools=[tool], regions=[dict(id=1, material='bone', platePurchase=1.)])
    w = native.World(scene, hands(right=(tool['id'], [6.,5.,6.5], DOWN)))
    cell = int(np.ravel_multi_index((7,5,5), labels.shape))
    w.rigid.make_body_from_cells(7, [cell], {1: 1200.})
    assert goal(w,'apply')['outcomes'][0]['effect'] == 'fixation'
    for _ in range(4):
        w.tick()
    assert w.attach.bonds()[0]['loadN'] == pytest.approx(1200.e-9*9.80665, rel=.01)
    np.testing.assert_allclose(w.rigid.state(7)['position'], [7,5,5], atol=.001)
    saved = w.snapshot()
    def overload():
        w.rigid.load(7, [0.,0.,-.002], [0.]*3)
        w.tick()
        assert not w.attach.bonds()
        w.tick()
        assert w.rigid.state(7)['position'][2] < 5.
        return w.digest()
    expected = overload()
    w.restore(saved)
    assert overload() == expected


def test_suture_pulls_opposed_margins_and_releases_on_loss():
    from test_physics_fluid import box_scene
    labels = np.zeros((16,16,16), np.uint16)
    labels[:, :, :8] = 1
    labels[8,:,:] = 0
    tool = device('needle_driver', threadStrengthN=.12)
    soft = dict(regions=[dict(name='block', labels=[1], youngPa=[10000.], poissonRatio=.45, prony=[],
                              cellsPerElement=2, slidingLabels=[])])
    scene = box_scene(labels, tools=[tool], regions=[dict(id=1, material='coupon', threadPurchase=1.)],
                      gravity=[0.]*3, soft=soft)
    w = native.World(scene, hands(right=(tool['id'], [8.,8.,8.], DOWN)))
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.declare('block', [8.,8.,7.], (5.,5.,5.))
    w.tick()
    assert goal(w,'apply')['outcomes'][0]['effect'] == 'suture'
    assert 0 < w.attach.bonds()[0]['loadN'] < .12
    saved = w.snapshot()
    w.tick()
    digest = w.digest()
    w.restore(saved)
    w.tick()
    assert w.digest() == digest
    for j in (7,8,9):
        w.grid.clear(int(np.ravel_multi_index((7,j,7), labels.shape)), (1<<64)-1)
    w.tick()
    assert not w.attach.bonds()
    w.restore(saved)
    # Pull the still intact pieces apart. The loaded thread should break, not pin them.
    for n, x in enumerate((7., 9.)):
        w.soft.set_hold('block', n+1, (x,8.,7.25), (x+2.*(x-8.),8.,7.25), 2.)
    for _ in range(4):
        w.tick()
    assert not w.attach.bonds()


def test_clip_pressure_on_open_wound_persists_and_stops_when_edge_lost():
    from test_physics_fluid import box_scene, cut, whole, MMHG
    shape = (16,16,32)
    labels = np.zeros(shape, np.uint16)
    labels[:,:,:8] = 1
    labels[2:15,8,7] = 2
    fluid = dict(segments=[dict(id='row', kind=1, calibreMm=.5, lengthMm=2.,
                                cells=np.flatnonzero(labels == 2))])
    tool = device('raney_clip_applier')
    scene = box_scene(labels, tools=[tool], regions=[dict(id=1, material='soft_tissue', clipPurchase=1.),
                      dict(id=2, material='vessel', vesselWall=1.)], fluid=fluid)
    q = [2**-.5,2**-.5,0.,0.]
    w = native.World(scene,hands(right=(tool['id'], [8.,8.,7.9],q)))
    w.fluid.declare(whole(shape))
    cut(w,shape)
    w.tick()
    assert w.fluid.wounds()[0]['flowMm3PerS'] > 0.
    assert goal(w,'apply')['outcomes'][0]['effect'] == 'clip'
    assert w.grasp.clamp_count == 1
    saved = w.snapshot()
    w.restore(saved)
    goal(w,'withdraw')
    for _ in range(5):
        w.tick()
    assert w.fluid.wounds()[0]['flowMm3PerS'] == 0.
    expected = tool['clipForceN'] * 1e6 / (np.pi * tool['clipRadiusMm']**2)
    assert w.fluid.wounds()[0]['contactMmHg'] * MMHG == pytest.approx(expected)
    w.grid.clear(int(np.ravel_multi_index((8,7,7),shape)),(1<<64)-1)
    w.tick()
    assert w.grasp.clamp_count == 0
    assert w.fluid.wounds()[0]['flowMm3PerS'] > 0.


def test_dressing_is_a_placed_rigid_body():
    from test_physics_fluid import cavity_block
    tool = device('dressing_forceps')
    _, scene = cavity_block(tools=[tool])
    w = native.World(scene,hands(right=(tool['id'], [12.,12.,4.1],DOWN)))
    assert goal(w,'apply')['outcomes'][0]['effect'] == 'dressing'
    snap = w.snapshot()
    w.restore(snap)
    pad = w.rigid.state(0x60000000)
    assert pad['parts'] == 1 and pad['mass'] == pytest.approx(tool['padMassKg'])
    assert np.linalg.norm(np.array(pad['position'])-[12.,12.,4.1]) < 2.


def test_no_instrument_or_material_names_in_laws():
    path = Path(__file__).parents[1] / 'src/resectionlab/physics/grasp.cpp'
    assert not re.search(r'forceps|frazier|cusa|retractor|bone|scalp|cortex|dura|tumor|soft_tissue', path.read_text(), re.I)


@pytest.mark.parametrize('mode', ['slip', 'tear', 'clamp'])
def test_limits(mode):
    p = CENTRE + [0, 0, .25]
    cap = .01 if mode == 'slip' else .002 if mode == 'clamp' else 1.
    limit = .15
    w = block(coupon(jaws(gripForceCapN=cap), friction=.5 if mode == "clamp" else .2, tear=limit), p=p)
    goal(w, 'grasp', parameters={'gripForceN': 2.})
    assert grasp(w)['clampN'] == cap
    move(w, 'right', p + ([0, 2, 0] if mode == 'slip' else [0, 0, 2] if mode == 'tear' else [2, 0, 0]), speed=1.)
    last = []
    for _ in range(80):
        result = w.tick()
        g = grasp(w)
        if not g['holding']:
            break
        last.append([g['tensileStrain'], np.linalg.norm(g['reactionN'])])
    if mode == 'tear':
        # Extrapolate the pre-failure load/strain curve, excluding the breaking tick.
        predicted = np.polyval(np.polyfit(*np.array(last[-6:]).T, 1), limit)
        measured = np.linalg.norm(g['reactionN'])
        assert w.grasp.tears == 1 and limit < g['tensileStrain'] < 1.1 * limit
        reason = 'GRIP_TEAR'
    elif mode == 'slip':
        predicted, measured, reason = .2 * cap, g['tangentialN'], 'GRIP_SLIP'
    else:
        predicted, measured, reason = cap, abs(g['reactionN'][0]), 'CLAMP_FORCE_LIMIT'
    print(f'{mode} predicted {predicted:.8f} N measured {measured:.8f} N strain {g["tensileStrain"]:.6f}')
    assert result['holdEnds'][0]['reason'] == reason
    assert g['reason'] == result['outcomes'][0]['reasonCode'] == reason
    assert not g['holding'] and measured == pytest.approx(predicted, rel=.1)


def paddle(limit):
    return dict(id='blade', holdingForceN=limit, toolShape=dict(profileId='flat', parts=[
        dict(a0=[0, y, -5], b0=[0, y, 0], a1=[0, 0, 0], b1=[0, 0, 0],
             radius=.54, role='working', form='paddle-strip') for y in (-1.5, -.5, .5, 1.5)],
        distalCount=4, minAperture=0., maxAperture=0., defaultAperture=0.))


def loaded(limit=5., contact_revision=None):
    scene = coupon(paddle(limit), dict(id='probe', toolShape=sphere(.8)), prony=[[.3, .1]])
    w = native.World(scene, hands(right=('blade', [-.415, 12, 12]), left=('probe', [7, 12, 17])))
    w.contact.set_parameters(dict(autoRegion=False))
    if contact_revision is not None:
        w.set_contact_revision(contact_revision)
    w.soft.declare('block', [3, 12, 14], [7, 6, 8])
    move(w, 'right', [4.585, 12, 12], speed=5.)
    for _ in range(41):
        w.tick()
    goal(w, 'hold')
    return w


@pytest.mark.parametrize('contact_revision', [1, 4])
def test_loaded_retraction_idle_other_hand_exchange_restore_and_release(contact_revision):
    w = loaded(contact_revision=contact_revision)
    for _ in range(40):
        w.tick()
    initial, = w.grasp.placed()
    assert initial['position'][0] + .415 == pytest.approx(5., abs=.02)

    def check(assigned):
        p, = w.grasp.placed()
        assert p['id'] == initial['id'] and p['attached'] is assigned and not p['yielded']
        assert p['position'] == initial['position']
        assert w.soft.displacement_at('block', np.array([[.125, 12., 14.]]))[0, 0] > 4.
        assert p['reactionN'][0] < -.005
        return np.linalg.norm(p['reactionN'])

    forces = []
    for _ in range(20 * 40):
        w.tick()
        forces.append(check(True))
    spread = np.ptp(forces)/np.mean(forces)
    assert spread < .01
    goal(w, 'exchange', instrument='probe')
    after = check(False)
    snap = w.snapshot()
    w.tick()
    expected = w.digest()
    w.restore(snap)
    assert w.snapshot() == snap
    w.tick()
    assert w.digest() == expected
    move(w, 'left', [7, 12, 13.5], speed=5.)
    for _ in range(32):
        w.tick()
        beside = check(False)
    assert w.contact.hand('left')['soft']
    goal(w, 'exchange', instrument='blade')
    back = check(True)
    print(f'placed {np.mean(forces):.8f} N range {spread:.6%}, exchanged {after:.8f} N, '
          f'beside {beside:.8f} N, back {back:.8f} N')
    place(w, 'left', [7, 12, 18])
    w.tick()
    goal(w, 'release')
    assert not w.grasp.placed()
    for _ in range(100):
        w.tick()
    assert w.soft.report('block')['maxDisplacementMm'] < .001


def test_arm_yields_along_reaction():
    w = loaded(.005)
    a, = w.grasp.placed()
    assert np.linalg.norm(a['reactionN']) > a['holdingForceN']
    w.tick()
    b, = w.grasp.placed()
    assert b['yielded']
    assert np.dot(np.subtract(b['position'], a['position']), a['reactionN']) > 0.


@pytest.mark.parametrize('kind', ['release', 'letGo'])
def test_a_held_blade_never_vanishes_from_loaded_tissue(kind):
    """Without ``handBack`` (every earlier recording) the blade is gone in the goal's tick and the tissue springs back at once. With it a release
    leaves the blade in the hand and a letGo on its arm: nothing moves in that tick, and the tissue follows the blade the hand draws away."""
    def reach(w):
        return float(w.soft.displacement_at('block', np.array([[7., 12., 12.]]))[0, 0])
    old, new = loaded(), loaded()
    before = reach(new)
    assert before > .3 and reach(old) == before
    goal(old, kind)
    assert before - reach(old) > .5 * before and not old.hands()[1]['inserted']
    result = goal(new, kind, parameters=dict(handBack=1.))
    assert abs(reach(new) - before) < .02 and result['holdEnds'][0]['hold'] == 'placed'
    if kind == 'letGo':
        assert new.hands()[1]['instrument'] == '' and not new.grasp.placed()[0]['attached']
        goal(new, 'exchange', instrument='probe')
        assert goal(new, 'release', parameters=dict(handBack=1.))['outcomes'][0]['reasonCode'] == 'ON_ITS_ARM'
        assert abs(reach(new) - before) < .03 and len(new.grasp.placed()) == 1
        return
    assert new.hands()[1]['inserted'] and not new.grasp.placed()
    assert goal(new, 'letGo', parameters=dict(handBack=1.))['outcomes'][0]['reasonCode'] == 'HOLDS_TISSUE_ASIDE'
    last, steps = reach(new), []
    new.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[-5., 0., 0.]))
    for _ in range(60):
        new.tick()
        steps.append(abs(last - reach(new)))
        last = reach(new)
    assert abs(last) < .05 and max(steps) < 5. / 40. + .02, 'the tissue comes back no faster than the blade'


def nozzle():
    from resectionlab import surgical_tool_profiles as profiles
    return dict(id='tube', toolShape=physics_world.tool_shape_input(profiles.PROFILE_INDEX['frazier_suction']),
                maxVacuumKPa=40., sealLeakFraction=.1)


def test_suction_pressure_times_exact_lumen_area():
    tool = nozzle()
    radius = tool['toolShape']['suctionMouth']['innerRadius']
    w = block(coupon(tool), tool='tube')
    goal(w, 'activate', parameters={'aspiration': .02})
    g = grasp(w)
    assert g['kind'] == 'suction' and g['leakFraction'] <= .1
    expected = .02 * .04 * np.pi * radius**2
    assert g['vacuumLimitN'] == pytest.approx(expected)
    assert g['flatPunchNPerMm'] == pytest.approx(2 * radius * .001 / (1 - .45**2))
    assert g['flatPunchRatio'] == pytest.approx(np.pi * (1 - .45**2)/2)
    move(w, 'right', CENTRE + [0, 0, 3.], speed=1.)
    for i in range(120):
        result = w.tick()
        g = grasp(w)
        if not g['holding']:
            break
        assert np.linalg.norm(g['reactionN']) <= expected
        if i == 20:
            assert w.soft.displacement_at('block', CENTRE[None])[0, 2] > .1
    measured = np.linalg.norm(g['reactionN'])
    print(f'seal predicted {expected:.8f} N measured {measured:.8f} N stiffness ratio {g["flatPunchRatio"]:.5f}')
    assert result['holdEnds'][0]['reason'] == 'SEAL_BROKEN'
    assert g['reason'] == result['outcomes'][0]['reasonCode'] == 'SEAL_BROKEN'
    assert measured == pytest.approx(expected, rel=.05)
    w.tick()
    assert not grasp(w)['holding']


@pytest.mark.parametrize('p,q', [([.25, 12., 15.875], DOWN), (CENTRE, [np.cos(.3), 0., 0., np.sin(.3)])])
def test_unsealed_mouth(p, q):
    scene = coupon(nozzle())
    w = block(scene, tool='tube', p=p, q=q)
    w.soft.declare('block', p, [6., 6., 8.])
    goal(w, 'activate', parameters={'aspiration': .5})
    assert not grasp(w)['holding'] and grasp(w)['leakFraction'] > .1
    assert grasp(w)['reason'] == 'MOUTH_UNSEALED'


def prepared():
    engine, scene = _start('prepared')
    w = _world(engine, scene)
    point, outward = _site()
    side = np.cross(outward, [0., 0., 1.])
    return w, point, outward, side/np.linalg.norm(side), w.hands()[1]['quaternion']


def test_pointer_selected_cortical_grasp():
    w, point, outward, side, q = prepared()
    # Pick a surface sample near a pointer offset, independent of the prepared grip sites.
    cell, sub, _ = w.grid.nearest(point + 4*side + outward, 5., ['soft_tissue'])
    target = np.asarray(w.grid.sample_centre(cell, sub))
    assert np.linalg.norm(target - point) > 3.
    goal(w, 'exchange', instrument='tumor_forceps')
    # 0.30 mm above the sample (0.32 before S4: the settled brain then rebounded about 0.04 mm toward the jaws on its
    # first dynamic step; the settle is now the dynamic law's quiescent state and the surface stays where it settled).
    place(w, 'right', target + .30*outward, q)
    w.tick()
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    move(w, 'right', target + outward, q=q, speed=2.)
    for _ in range(4):
        w.tick()
    g = grasp(w)
    load = np.linalg.norm(g['reactionN'])
    print('cortical grasp', target, g['samples'], load, 'N', w.soft.report('brain')['unconvergedTicks'], 'unconverged')
    assert g['holding'] and g['material'] == 'soft_tissue' and load > 0.
    assert len(w.soft.report('brain')['holds']) == g['samples']


def real_hold():
    from scipy.spatial.transform import Rotation
    w, point, outward, side, q = prepared()
    roll = (Rotation.from_quat(q) * Rotation.from_euler('z', 135, degrees=True)).as_quat()
    goal(w, 'exchange', 'left', instrument='brain_retractor')
    place(w, 'right', point + 6*side + 2*outward, q)
    place(w, 'left', point + 1.5*outward, roll)
    w.tick()
    move(w, 'left', point - 1.5*outward, q=roll, speed=5.)
    for _ in range(26):
        w.tick()
    goal(w, 'hold', 'left')
    return w, point + 6*side - 2*outward, q


@pytest.mark.parametrize('wait', [10, pytest.param(0, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason='Pressing beside the 0.25 mN blade draws tissue off it at ticks 26–27 and 29–31'))])
def test_real_loaded_retraction_beside_inactive_tube(wait):
    w, target, q = real_hold()
    initial, = w.grasp.placed()
    assert np.linalg.norm(initial['reactionN']) > 0.
    repeats = 3 if os.getenv('RESECTIONLAB_GRASP_PERF') == '1' else 1
    snap = w.snapshot()
    rows = []
    for _ in range(repeats):
        w.restore(snap)
        for phase in ('idle', 'press'):
            if phase == 'press':
                move(w, 'right', target, q=q, speed=5.)
            times = []
            for _ in range(32):
                start = time.perf_counter()
                w.tick()
                times.append(1000*(time.perf_counter()-start))
                p, = w.grasp.placed()
                assert p['id'] == initial['id'] and p['position'] == initial['position']
                # The pressing tube draws the tissue off the still blade for a few ticks (viscosity, failure revision 7).
                assert (wait and phase == 'press') or np.linalg.norm(p['reactionN']) > 0.
            report = w.soft.report('brain')
            rows.append(np.percentile(times, [50, 95]))
            print(phase, rows[-1], 'ms p50/p95, load', os.getloadavg()[0], report['elements'], 'elements',
                  report['unconvergedTicks'], 'unconverged, arm', np.linalg.norm(p['reactionN']),
                  'N, tube', np.linalg.norm(w.contact.hand('right')['softForceN']), 'N')
        assert w.contact.hand('right')['soft']
        if wait:
            for _ in range(wait):
                w.tick()
            p, = w.grasp.placed()
            assert np.linalg.norm(p['reactionN']) > .4*np.linalg.norm(initial['reactionN'])
            assert w.contact.hand('right')['soft']
    print('median idle/press', np.median(np.reshape(rows, (-1, 2, 2)), axis=0), 'ms load', os.getloadavg()[0])


@pytest.mark.parametrize('kind', ['rigid', 'soft'])
def test_between_ticks_extract_only_after_full_exit(kind):
    p = np.array([12.5, 12.5, 18.5])
    w = block(coupon(jaws(), loose=kind), p=p)
    cell = int(np.ravel_multi_index((14, 14, 20), (28, 28, 24)))
    if kind == 'rigid':
        w.rigid.make_body_from_cells(4, [cell], {2: 1100.})
    goal(w, 'grasp')
    assert grasp(w)['holding']
    assert goal(w, 'extract')['outcomes'][0]['reasonCode'] == 'INSIDE_EXTERIOR'
    assert w.grid.mask(cell) and grasp(w)['holding']
    move(w, 'right', p + [0, 0, 3.])
    for _ in range(10):
        w.tick()
    assert grasp(w)['holding']
    w.set_goal(dict(kind='extract', slot='right'), 8)
    assert w.grid.mask(cell) == 0 and w.grid.owner(cell) == 0
    result = w.tick()
    o = result['outcomes'][0]
    assert o['inputSeq'] == 8 and o['effect'] == 'extract' and o['status'] == 'accepted'
    assert (o['removedSubSamples'], o['removedCells'], o['removedByLabel']) == (64, 1, {2 if kind == 'rigid' else 1: 64})
    assert w.grasp.extracted == {(2 if kind == 'rigid' else 1): 64}
    assert not grasp(w)['holding']
    snap = w.snapshot()
    w.restore(snap)
    assert w.snapshot() == snap


def test_attached_refuses_extraction():
    w = block(coupon(jaws()))
    goal(w, 'grasp')
    result = goal(w, 'extract')
    assert result['outcomes'][0]['reasonCode'] == 'STILL_ATTACHED'
    assert grasp(w)['holding'] and w.grasp.extracted == {}


def runner_inputs():
    scene = coupon(jaws(), paddle(5.), dict(id='probe', toolShape=sphere(.8)))
    initial = hands(right=('pair', CENTRE + [0, 0, .25]), left=('blade', [6, 12, 15.7]))
    w = block(scene, p=CENTRE + [0, 0, .25], left=('blade', [6, 12, 15.7]))
    return scene, initial, w.snapshot()


def test_runner_pause_exchange_frames_pose_bits_replay_and_reset():
    from types import SimpleNamespace
    from resectionlab.physics_episode import _Publication
    from resectionlab import surgical_state_stream as stream

    scene, initial, baseline = runner_inputs()
    r = native.Runner(scene, initial, 40., False, baseline)

    def post(kind, slot, **fields):
        return r.post(dict(command='setGoal', goal=dict(kind=kind, slot=slot, **fields)))

    post('hold', 'left')
    post('grasp', 'right')
    r.step(1)
    frame = r.frame()
    left, right = frame['hands']
    assert left['holding'] == 'placed' and right['holding'] == 'jaw' and right['heldMaterial'] == 'coupon'
    assert np.linalg.norm(left['reactionN']) > 0 and np.linalg.norm(right['reactionN']) > 0
    packets, events = [], []
    owner = SimpleNamespace(episode_id='native-grip', _measure_latency=False, _lock=threading.Lock(),
                            _pending_cancels={}, _seqmap={})
    pub = _Publication.__new__(_Publication)
    pub.__dict__.update(owner=owner, rate=40., emit_binary=lambda kind, packet: packets.append(packet),
                        emit=events.append, stats=dict(poseBytes=0, poses=0), window=dict(bytes=0),
                        sampled=set(), goal_ends=[])
    pub._pose(frame, 2, 0)
    pub._report(frame)
    packet, = packets
    slots = stream.decode_pose(packet[stream.parse_header(packet)[1]:])['slots']
    assert slots['left']['held'] and slots['right']['grip'] and slots['right']['held']
    effects = next(e['effects'] for e in events if e['kind'] == 'inputEffects')
    assert [e['holding'] for e in effects] == ['placed', 'jaw']
    assert all(e['toolStateChanged'] for e in effects)
    post('exchange', 'left', instrument='probe')
    r.step(2)
    parked, = r.frame()['placed']
    assert not parked['attached'] and parked['id'] == left['placedId'] and parked['capsules'].shape == (4, 7)
    assert r.frame()['hands'][1]['holding'] == 'jaw'
    r.post(dict(command='pause'))
    assert r.step(2) == 0
    frozen = r.snapshot()
    assert r.step(10) == 0 and r.snapshot() == frozen
    r.post(dict(command='resume'))
    r.step(2)
    post('exchange', 'left', instrument='blade')
    r.step(2)
    assert r.frame()['placed'][0]['attached']
    assert r.frame()['hands'][1]['holding'] == 'jaw'
    post('exchange', 'right', instrument='probe')
    r.step(3)
    pub._report(r.frame())
    ended, = [e for e in events if e['kind'] == 'holdEnded']
    assert ended['slot'] == 'right' and ended['version'] == 1 and ended['reason'] == 'INSTRUMENT_CHANGED'
    replay = native.Runner(scene, initial, 40., False, baseline)
    for revision, seq, command in r.command_log():
        replay.step(revision - replay.revision)
        assert replay.post(command) == seq
    replay.step(r.revision - replay.revision)
    assert replay.digest() == r.digest()
    r.post(dict(command='pause'))
    r.post(dict(command='reset'))
    r.step(1)
    # Reset restores the runner's retained baseline: the given snapshot primed (S4 START-UP: regions around inserted
    # tools activated and settled before the first tick).
    assert r.snapshot() == r.baseline() and not r.frame()['placed']
    assert not any(h['holding'] for h in r.frame()['hands'])


def test_no_python_on_paced_grip_thread():
    scene, initial, baseline = runner_inputs()
    calls = []
    main = threading.get_ident()

    def hook(frame, event, arg):
        if threading.get_ident() != main:
            calls.append(event)

    threading.setprofile_all_threads(hook)
    try:
        with native.Runner(scene, initial, 40., True, baseline) as r:
            r.post(dict(command='setGoal', goal=dict(kind='grasp', slot='right', pose=pose(CENTRE - [0, 0, .5]))))
            r.post(dict(command='setGoal', goal=dict(kind='hold', slot='left')))
            frame = r.wait_frame(10, 3.)
            assert frame['placed'] and frame['hands'][1]['holding'] == 'jaw'
            assert r.tick_thread_id not in {t.native_id for t in threading.enumerate()}
            assert r.stats()['pythonEntries'] == 0
    finally:
        threading.setprofile_all_threads(None)
        sys.setprofile(None)
    assert not calls


def test_closure_needs_jaw_parts_and_release_needs_an_attachment():
    w = block(coupon(jaws(), dict(id='probe', toolShape=sphere(.5))))
    assert goal(w, 'release')['outcomes'][0]['reasonCode'] == 'NOT_HOLDING'
    assert goal(w, 'grasp', parameters={'jawOpeningMm': 4.})['outcomes'][0]['reasonCode'] == 'JAWS_NOT_CLOSING'
    goal(w, 'exchange', instrument='probe')
    assert goal(w, 'grasp')['outcomes'][0]['reasonCode'] == 'UNSUPPORTED_OPERATION_FOR_TOOL'


def test_stroke_places_at_target_and_exchange_before_snapshot_is_persistent():
    w = block(coupon(paddle(5.), jaws()), tool='blade', p=CENTRE + [0, 0, 1.5])
    target = CENTRE - [0, 0, .5]
    goal(w, 'hold', pose=pose(target))
    assert not w.grasp.placed()
    for _ in range(5):
        result = w.tick()
    assert result['goalEvents'][0]['status'] == 'done'
    assert grasp(w)['kind'] == 'placed'
    initial, = w.grasp.placed()
    assert np.linalg.norm(np.subtract(target, initial['position'])) < .03
    w.set_goal(dict(kind='exchange', slot='right', instrument='pair'))
    snap = w.snapshot()
    assert not w.grasp.placed()[0]['attached']
    assert w.tick()['holdEnds'] == [dict(slot='right', hold='placed', instrument='blade',
                                         reason='INSTRUMENT_CHANGED')]
    expected = w.digest()
    w.restore(snap)
    assert not w.tick()['holdEnds']
    assert w.digest() == expected
    assert np.linalg.norm(w.grasp.placed()[0]['reactionN']) > 0
    goal(w, 'release')
    assert not w.grasp.placed()


@pytest.mark.parametrize('stroke', [False, True])
@pytest.mark.parametrize('depth', [.2, pytest.param(1.5, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason='Sliding past the other handle tears the four-sample grip at tick 40 of the 1.5 mm push'))])
def test_forceps_grasp_survives_the_other_tool_moving_away_to_a_second_site(stroke, depth):
    """The A -> B -> A rule on the prepared start: a loaded forceps grasp at A is kept while the other hand's CUSA
    leaves A for a site B 9 mm away, unless a declared physical release is published. Aperture revision 1: the jaws are
    closed 0.3 mm above the tissue and pushed to 0.2 or 1.5 mm depth. Under revision 2 closed jaws meet the tissue as one solid and hold
    nothing (physical); its own test below closes them where the open forceps has been pushed, as G does."""
    if os.environ.get('RESECTIONLAB_NATIVE_APERTURE') == '2':
        pytest.skip('aperture revision 2: closed jaws pushed into tissue hold nothing; see the open-then-close test')
    _forceps_a_to_b(stroke, close_first=True, depth=depth)


@pytest.mark.parametrize('stroke', [False, True])
def test_forceps_closed_where_the_open_jaws_were_pushed_survives_the_other_tool_moving_away(stroke):
    """The same A -> B -> A rule in the control's order (O1): the open forceps is pushed 1.5 mm into the tissue, then G
    closes it there. Holds under both aperture revisions."""
    _forceps_a_to_b(stroke, close_first=False)


def _forceps_a_to_b(stroke, close_first, depth=1.5):
    w, point, outward, side, q = prepared()
    cell, sub, _ = w.grid.nearest(point + 4*side + outward, 5., ['soft_tissue'])
    target = np.asarray(w.grid.sample_centre(cell, sub))
    goal(w, 'exchange', 'left', instrument='tumor_forceps')
    place(w, 'left', target + .30*outward, q)
    w.tick()
    if close_first:
        goal(w, 'grasp', 'left', parameters={'jawOpeningMm': 0.})
    # Four sub-samples in closed jaws tear when pushed 1.5 mm. (Before contact projection 3 the closed forceps did not move at
    # all: its handle overlaps the CUSA's here, and a tool stood against the other one instead of sliding along it.)
    move(w, 'left', target - depth*outward, speed=2., q=q)
    for _ in range(80):
        w.tick()
    if not close_first:
        goal(w, 'grasp', 'left', parameters={'jawOpeningMm': 0.})
        for _ in range(20):
            w.tick()
    held = w.grasp.hand('left')
    assert held['holding'] and held['kind'] == 'jaw' and held['samples'] > 0
    samples = held['samples']
    # B lies 9 mm from A on the side away from the forceps (180 degrees); the right CUSA walks there from A.
    cell_b, sub_b, _ = w.grid.nearest(point - 9.*side + outward, 6., ['soft_tissue'])
    b = np.asarray(w.grid.sample_centre(cell_b, sub_b))
    move(w, 'right', b + .3*outward, speed=15., q=q)
    last = np.array(w.hands()[0]['position'])
    for tick in range(400):
        if stroke and tick == 200:
            w.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=(-4.*outward).tolist(), apply=True))
        report = w.tick()
        position = np.array(w.hands()[0]['position'])
        assert np.linalg.norm(position - last) <= .05 + 1e-8
        last = position
        now = w.grasp.hand('left')
        assert now['holding'] and now['samples'] == samples, (tick, now['reason'], report['holdEnds'])


def test_place_cannot_teleport_a_hold_and_exchange_reports_its_end():
    w = block(coupon(jaws(), paddle(1.)))
    goal(w, 'grasp')
    assert grasp(w)['holding']
    result = goal(w, 'place', pose=pose(CENTRE + [10, 0, 0]))
    assert result['outcomes'][0]['reasonCode'] == 'MOVE_HELD_TOOL'
    assert grasp(w)['holding']
    result = goal(w, 'exchange', instrument='blade')
    assert result['holdEnds'] == [dict(slot='right', hold='jaw', instrument='pair', reason='INSTRUMENT_CHANGED')]
    assert not w.tick()['holdEnds']


# --- elastic stays (physics/stay.hpp) ---------------------------------------------------------------------------------

ROOT, TOP = 15., 3.    # mm: where the strip leaves the layer, and the upper face of both


def line_tool(**numbers):
    return dict(id='line', toolShape=sphere(.3), **{**dict(
        stayStiffnessN=50., stayPullN=1., stayStrengthN=5.9, stayBiteRadiusMm=1.), **numbers})


def tongues(strips=1, young=70e6, purchase=20., gravity=G, bed=None, smooth=None, failure=None, **numbers):
    """``strips`` tongues of 14 x 4 x 1 mm on a 0.5 mm grid (two elements through), cut free on three sides and still
    joined to a layer that is tied to hard material (label 2). Nothing lies under or beside a tongue, unless ``bed`` names
    the peel law (Gc in N/mm) of the hard material under it. From x = ``smooth`` on, the sheet is a label that holds no bite."""
    h = .5
    labels = np.zeros((62, 4 + 12 * strips, 24), np.uint16)
    labels[2:32, 2:-2, 2:6] = 2
    labels[2:32, 2:-2, 6:8] = 1
    if bed:
        labels[2:60, 2:-2, 2:6] = 2
    for n in range(strips):
        labels[32:60, 4 + 12 * n:12 + 12 * n, 6:8] = 1
    if smooth:
        labels[int(round((smooth + .75) / h)):60, :, 6:8][labels[int(round((smooth + .75) / h)):60, :, 6:8] == 1] = 3
    affine = np.diag([h, h, h, 1.])
    affine[:3, 3] = [-.75, -.75, -.75]     # the layer's outer corner at the origin, TOP at z = 3
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                    piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8),
                    startEmptied=np.zeros(0, np.int64), startCells=np.zeros(0, np.int64),
                    startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    regions = [dict(id=1, material='sheet', densityKgPerM3=1040., stayPurchaseN=purchase),
               dict(id=2, material='support', densityKgPerM3=1920.), dict(id=3, material='smooth', densityKgPerM3=1040.)]
    soft = dict(regions=[dict(name='sheet', labels=[1, 3], youngPa=[young, young], poissonRatio=.45, cellsPerElement=1,
                              tiedLabels=[2], **(dict(peelRevision=2, peelEnergyNPerMm=bed, peelStiffnessNPerMm3=2. * bed)
                                                 if bed else {}))], **(dict(failureRevision=failure) if failure else {}))
    scene = native.Scene(labels, affine, regions, [line_tool(**numbers), paddle(1.) | {'id': 'other'}, dict(
        id='edge', toolShape=dict(profileId='edge', distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0., parts=[
            dict(a0=[0, 0, -20], a1=[0, 0, 0], b0=[0, 0, 0], b1=[0, 0, 0], radius=.3, role='working', form='blade-point')]))],
        material, soft, list(gravity))
    return native.World(scene, hands(right=('line', [40., 5., 30.])))


def reach(w, p, slot='right', speed=15., ticks=600):
    """The hand goes there; returns the last tick's result."""
    move(w, slot, p, speed)
    for _ in range(ticks):
        result = w.tick()
        if result['goalEvents']:
            return result
    raise AssertionError((p, w.hands()))


def tongue(w, y=3.):
    """The chord of the tongue's middle surface from its root: angle (deg) above the layer's plane, and its tip."""
    p = np.asarray(w.soft.deformed('sheet', np.array([[ROOT, y, TOP - .5], [ROOT + 13.4, y, TOP - .5]])))
    d = p[1] - p[0]
    return np.rad2deg(np.arctan2(d[2], d[0])) % 360, p[1]


def off_place(w, y=3.):
    """How far the tongue's end is from where it was before anything pulled it (mm)."""
    return np.linalg.norm(w.soft.displacement_at('sheet', np.array([[ROOT + 13.4, y, TOP - .5]])))


def bite(w, x=ROOT + 13.4, y=3., **parameters):
    reach(w, [x, y, TOP + 4.])
    reach(w, [x, y, TOP + .1])
    return goal(w, 'apply', parameters=parameters)['outcomes'][0]


def park(w, instrument='other'):
    """The self-retaining arm takes the instrument where it is, and the hand goes off with another one."""
    assert not goal(w, 'hold')['outcomes'][0]['reasonCode']
    assert w.stays()[-1]['hand'] is None and w.stays()[-1]['placedId']
    goal(w, 'exchange', instrument=instrument)
    x, y, _ = w.stays()[-1]['end']
    goal(w, 'place', pose=pose([x, y, 30.]))


def reflect(w, y=3., anchor=5., **parameters):
    """What a hand does with the instrument: bite the free end, carry it over the root, leave it on the arm behind it."""
    assert bite(w, y=y, **parameters)['effect'] == 'stay'
    w.tick()
    for a in np.deg2rad([20, 40, 60, 80, 100, 120, 140]):
        reach(w, [ROOT + 13.4 * np.cos(a), y, TOP + .5 + 13.4 * np.sin(a)])
    reach(w, [anchor, y, TOP + 5.])
    reach(w, [anchor, y, TOP + 1.])
    park(w)


def take_back(w, line=0):
    """The hand chooses the instrument again, goes to it and takes it off its arm, with the line still drawn."""
    end = np.asarray(w.stays()[line]['end'])
    goal(w, 'exchange', instrument='line')
    goal(w, 'place', pose=pose(end))
    result = goal(w, 'release', parameters=dict(handBack=1.))
    assert w.stays()[line]['hand'] == 'right', result


def balance(rigidity, length, off, stiffness, slack, anchor, start):
    """The rest of an inextensible strip clamped at the origin, with an elastic line from a point ``off`` above its free
    end to ``anchor``: least bending plus line energy, the strip's weight left out. Returns the chord angle in degrees."""
    from scipy.optimize import minimize
    n = 60
    ds = length / n

    def energy(theta):
        bend = np.diff(np.r_[0., theta]) / ds
        bend[0] *= 2.                      # the clamp is half a segment from the first middle
        x, z = ds * np.cos(theta).sum(), ds * np.sin(theta).sum()
        out = np.hypot(x - off * np.sin(theta[-1]) - anchor[0], z + off * np.cos(theta[-1]) - anchor[1])
        stretch = max(0., out - slack)
        return .5 * rigidity * ds * ((bend[1:] ** 2).sum() + .5 * bend[0] ** 2) + .5 * stiffness / slack * stretch ** 2
    theta = minimize(energy, np.deg2rad(start) * np.linspace(.2, 1.6, n), method='L-BFGS-B',
                     options=dict(maxiter=20000, maxfun=2000000, ftol=1e-14, gtol=1e-9)).x
    return np.rad2deg(np.arctan2(np.sin(theta).sum(), np.cos(theta).sum())) % 360


@pytest.mark.parametrize('x', [ROOT + 13.4, ROOT + 12.7])
def test_taking_a_bite_sets_the_rest_length_before_the_hand_pulls(x):
    def start(**parameters):
        w = tongues(stayTransferRevision=2., stayBiteRevision=2., gravity=[0., 0., 0.])
        assert bite(w, x=x, **parameters)['effect'] == 'stay'
        return w

    old, w = start(), start(stayRestRevision=2.)
    original, fresh = old.stays()[0], w.stays()[0]
    assert original['tensionN'] > 0. and fresh['tensionN'] == 0.
    assert fresh['slackMm'] == pytest.approx(np.linalg.norm(np.subtract(fresh['bite'], fresh['end'])))
    assert (fresh['points'], fresh['holdsN']) == (original['points'], original['holdsN'])
    state = w.snapshot()
    for _ in range(2):
        w.restore(state)
        for _ in range(6):
            w.tick()
        assert w.stays()[0]['tensionN'] < 1e-4
        reach(w, [x, 3., TOP + 1.])
        assert w.stays()[0]['tensionN'] > 0.
        assert off_place(w) > .01
        goal(w, 'release', parameters={'handBack': 1.})
        assert not w.stays()


def test_a_stay_holds_a_strip_with_both_hands_elsewhere_and_lets_it_spring_back():
    w = tongues()
    reflect(w)
    speed = []                             # of the tongue's end, mm/s, the most in each second: nothing feeds the motion
    for _ in range(5):
        second = []
        for _ in range(40):
            w.tick()
            second.append(np.linalg.norm(w.soft.velocity_at('sheet', np.array([[ROOT + 13.4, 3., TOP - .5]]))))
        speed.append(max(second))
    assert max(speed[1:]) <= speed[0] and speed[-1] == 0., speed
    saved, (angle, tip) = w.snapshot(), tongue(w)
    tension = w.stays()[0]['tensionN']
    for _ in range(2400):                  # a minute with no hand near it
        result = w.tick()
        assert not result['holdEnds'] and w.soft.report('sheet')['converged']
    assert w.soft.report('sheet')['rounds'] == 0         # it rests: held tissue costs no solve
    (after, there), line = tongue(w), w.stays()[0]
    print('held at', angle, after, 'tension', tension, line, 'elements', w.soft.report('sheet')['elements'])
    assert angle > 60. and abs(after - angle) < .1 and np.linalg.norm(there - tip) < .02
    assert line['tensionN'] == pytest.approx(tension, rel=.01) and w.grid.removed_sub_samples == 0
    # the tissue and the arm bear the line's tension
    assert np.linalg.norm(line['forceN']) == pytest.approx(line['tensionN'], rel=.01)
    assert w.grasp.placed()[0]['reactionN'] == pytest.approx(-np.asarray(line['forceN']), abs=.01)

    # the angle at which the bent strip and the stretched line balance
    a = np.asarray(line['bite'])
    hook = np.linalg.norm(a - there)
    predicted = balance(70. * 4. / 12., 13.4, hook, 50., line['slackMm'],
                        (line['end'][0] - ROOT, line['end'][2] - (TOP - .5)), angle)
    print('predicted', predicted, 'hook above the middle surface', hook)
    assert after == pytest.approx(predicted, abs=6.)

    # a snapshot taken while it is held goes on exactly
    end = w.digest()
    w.restore(saved)
    for _ in range(2400):
        w.tick()
    assert w.digest() == end

    # taken off its arm the hand still draws it; let go, it springs back by itself and nothing pulls it any more
    take_back(w)
    for _ in range(40):
        w.tick()
    before = tongue(w)[0]
    assert before > 60.
    goal(w, 'release', parameters=dict(handBack=1.))
    assert w.stays() == []
    for _ in range(80):
        w.tick()
    print('before', before, 'after release', off_place(w))
    assert off_place(w) < .1 and not w.soft.report('sheet')['holds']
    assert w.grid.removed_sub_samples == 0


def test_a_small_pull_bends_a_free_strip_as_a_beam():
    """The springs that stand for the tissue beyond the moving cover do not hold what is free to move."""
    w = tongues()
    bite(w, stayPullN=.1)
    reach(w, [ROOT + 13.4, 3., TOP + 12.])
    for _ in range(120):
        w.tick()
    lift = w.soft.displacement_at('sheet', np.array([[ROOT + 13.4, 3., TOP - .5]]))[0][2]
    assert w.stays()[0]['tensionN'] == pytest.approx(.1)
    assert lift == pytest.approx(.1 * 13.4 ** 3 / (3. * 70. * 4. / 12.), rel=.2)


def test_a_sharp_edge_across_the_line_cuts_it():
    w = tongues()
    reflect(w)
    line = w.stays()[0]
    middle = .5 * (np.asarray(line['bite']) + line['end'])
    goal(w, 'exchange', instrument='edge')
    reach(w, middle + [0., 6., 0.])
    assert len(w.stays()) == 1
    move(w, 'right', middle - [0., 6., 0.])
    ends = [e for _ in range(80) for e in w.tick()['holdEnds']]
    assert ends == [dict(slot='right', hold='stay', instrument='line', reason='LINE_CUT')] and w.stays() == []
    for _ in range(80):
        w.tick()
    assert off_place(w) < .1 and not w.soft.report('sheet')['holds'] and w.grid.removed_sub_samples == 0


def test_a_bite_holds_up_to_its_strength_and_no_further():
    """A ladder of strengths either side of the 1 N pull: no rung below it holds and none above it lets go."""
    w = tongues(purchase=1.)
    bite(w)
    share = w.stays()[0]['holdsN']         # of the purchase of a whole bite: this one gathers less than half a ball
    assert .5 < share < 1.
    held = []
    for strength in (.3, .8, .97, 1.03, 1.2, 5.):
        w = tongues(purchase=strength / share)
        assert bite(w)['effect'] == 'stay' and w.stays()[0]['holdsN'] == pytest.approx(strength)
        move(w, 'right', [ROOT + 5., 3., TOP + 25.])
        ends, most = [], 0.
        for _ in range(120):
            ends += w.tick()['holdEnds']
            most = max([most] + [np.linalg.norm(s['forceN']) for s in w.stays()])
        held.append(not ends)
        assert [e['reason'] for e in ends] == ['BITE_PULLED_OUT'] * (not held[-1]) and len(w.stays()) == held[-1]
        assert most <= strength * 1.000001, (strength, most)      # what it bore while it held
        print('strength', strength, 'held', held[-1], 'bore at most', most)
    assert held == [False, False, False, True, True, True]
    assert bite(tongues(purchase=0.))['reasonCode'] == 'NO_PURCHASE'


def test_every_tissue_in_a_bite_gives_its_own_strength():
    whole = tongues()
    bite(whole)
    near = tongues(smooth=ROOT + 13.)        # the nearest cells hold nothing, those beside them do
    assert bite(near)['effect'] == 'stay'
    assert 0. < near.stays()[0]['holdsN'] < whole.stays()[0]['holdsN'] and near.stays()[0]['points'] < whole.stays()[0]['points']
    assert bite(tongues(smooth=ROOT + 11.))['reasonCode'] == 'NO_PURCHASE'


def test_a_bite_on_rough_tissue_holds_what_it_holds_on_smooth():
    """The tip rests a fraction of a millimetre higher on a bump of the scan. Under bite revision 1 it then gathers less and
    holds less; under 2 it takes the same amount of the nearest tissue. Tissue that is not there is not made up."""
    def holds(height, x=ROOT + 9., **numbers):
        w = tongues(**numbers)
        reach(w, [x, 3., TOP + 4.])
        reach(w, [x, 3., TOP + height])
        assert goal(w, 'apply')['outcomes'][0]['effect'] == 'stay'
        return w.stays()[0]['holdsN']

    heights = (.35, .5, .65)
    before = [holds(z) for z in heights]
    after = [holds(z, stayBiteRevision=2.) for z in heights]
    print('revision 1', before, 'revision 2', after)
    assert max(before) > 1.4 * min(before)
    assert after == pytest.approx([20.] * 3, rel=.02)
    end = holds(.35, x=ROOT + 13.8, stayBiteRevision=2., stayBiteRadiusMm=2.)     # half of that ball lies past the free end
    assert end < 14.


def test_the_arm_gives_way_to_a_pull_above_its_own_limit():
    w = tongues(holdingForceN=.6)
    reflect(w)
    start = np.asarray(w.stays()[0]['end'])
    for tick in range(800):
        w.tick()
        if not w.grasp.placed()[0]['yielded'] and w.soft.report('sheet')['rounds'] == 0:
            break
    line = w.stays()[0]
    print('arm stood after', tick, 'moved', np.linalg.norm(line['end'] - start), 'pull', line['tensionN'], 'angle', tongue(w)[0])
    assert .6 * .9 < line['tensionN'] <= .6 and not w.grasp.placed()[0]['yielded'] and tongue(w)[0] > 60.


def test_a_strip_cut_off_beside_its_hook_leaves_its_root_free():
    w = tongues()
    reflect(w)
    for _ in range(120):
        w.tick()
    pull = w.stays()[0]['tensionN']
    w.grid.clear_solid(dict(kind='box', centre=[ROOT + 7., 3., TOP - .5], axes=np.eye(3).tolist(), half=[.3, 4., 1.]), ['sheet'])
    for _ in range(200):
        w.tick()
    root = np.linalg.norm(w.soft.displacement_at('sheet', np.array([[ROOT + 6., 3., TOP - .5]])))
    left = [np.linalg.norm(s['forceN']) for s in w.stays()]
    print('pull', pull, 'after the cut', left, 'the root is off its place by', root)
    assert pull > .3 and root < .1 and max(left, default=0.) <= .01 * pull


def test_what_a_line_peels_off_stays_off_while_the_cover_moves():
    w = tongues(bed=.05)
    cells = np.arange(62 * 16 * 24).reshape(62, 16, 24)[32:60, 4:12, 6].ravel()
    bite(w, stayPullN=2.5)
    counts = []
    for a in np.deg2rad([40, 70, 100, 70, 40, 90, 120]):      # back and forth, so that covers are prepared all the time
        move(w, 'right', [ROOT + 13.4 * np.cos(a), 3., TOP + .5 + 13.4 * np.sin(a)])
        for _ in range(40):
            w.tick()
            counts.append(sum(w.soft.tie_released('sheet', int(c)) for c in cells))
    print('released', counts[::20], 'of', len(cells), 'angle', tongue(w)[0])
    assert counts == sorted(counts) and counts[-1] > .8 * len(cells)
    assert w.grid.removed_sub_samples == 0


@pytest.mark.parametrize('revision', [1, 2])
def test_a_line_goes_from_its_arm_to_the_hand_and_back_with_its_pull(revision):
    numbers = dict(stayPullN=2.5, stayStrengthN=20., **(dict(stayTransferRevision=2.) if revision == 2 else {}))
    w = tongues(bed=.1, failure=8, **numbers)
    reflect(w, anchor=ROOT - 4.)
    for _ in range(400):
        w.tick()
    (angle, tip), line = tongue(w), w.stays()[0]
    if revision == 1:                      # the flap has come after the line, which pulls less than the hand did
        assert line['tensionN'] < 1.5
    goal(w, 'exchange', instrument='line')
    if revision == 2:                      # not from afar: the line would swing over to wherever the hand is
        assert goal(w, 'release')['outcomes'][0]['reasonCode'] == 'ON_ITS_ARM'
        assert w.stays()[0]['tensionN'] == pytest.approx(line['tensionN'], rel=1e-6)
    goal(w, 'place', pose=pose(np.asarray(line['end'])))
    goal(w, 'release', parameters=dict(handBack=1.))
    first = w.stays()[0]
    assert first['hand'] == 'right'
    speed = 0.
    for _ in range(120):                   # the hand stands still
        w.tick()
        speed = max(speed, np.linalg.norm(w.soft.velocity_at('sheet', np.array([[ROOT + 13.4, 3., TOP - .5]]))))
    moved = np.linalg.norm(tongue(w)[1] - tip)
    print('revision', revision, 'tension', line['tensionN'], first['tensionN'], w.stays()[0]['tensionN'], 'moved mm', moved, 'mm/s', speed)
    if revision == 1:
        assert first['tensionN'] > 1.05 * line['tensionN'] and moved > .1 and speed > 1.
        return
    assert first['tensionN'] == pytest.approx(line['tensionN'], rel=1e-3) and moved < .01 and speed < .5
    # The pull follows the hand, up to what a hand draws with, and does not start again on the arm.
    end, pulls = np.asarray(line['end']), []
    along = (end - line['bite']) / np.linalg.norm(end - line['bite'])
    for step in range(1, 7):
        reach(w, end + .1 * step * along)
        pulls.append(w.stays()[0]['tensionN'])
    assert all(b >= a - 1e-9 for a, b in zip(pulls, pulls[1:])) and pulls[0] > first['tensionN'] and max(pulls) <= 2.5 + 1e-9, pulls
    print('drawn', pulls)
    reach(w, end)
    for _ in range(800):
        w.tick()
    (_, tip), before = tongue(w), w.stays()[0]['tensionN']
    for _ in range(120):
        w.tick()
    print('in the hand', before, w.stays()[0]['tensionN'], np.linalg.norm(tongue(w)[1] - tip))
    (_, tip), before = tongue(w), w.stays()[0]['tensionN']
    copy = tongues(bed=.1, failure=8, **numbers)
    copy.restore(w.snapshot())             # a line in the hand keeps its length in the archive
    assert copy.digest() == w.digest()
    park(w)
    for _ in range(120):
        w.tick()
    print('parked again', before, w.stays()[0]['tensionN'], np.linalg.norm(tongue(w)[1] - tip))
    assert w.stays()[0]['tensionN'] == pytest.approx(before, rel=.01) and np.linalg.norm(tongue(w)[1] - tip) < .01


def test_refusals_of_a_stay():
    w = tongues()
    assert goal(w, 'apply')['outcomes'][0]['reasonCode'] == 'NO_TISSUE_AT_TIP'
    w.tick()
    assert goal(w, 'release')['outcomes'][0]['reasonCode'] == 'NOT_HOLDING'
    bite(w)
    w.tick()
    assert goal(w, 'apply')['outcomes'][0]['effect'] == 'stay' and w.stays() == []     # the same press lets go
    w.tick()
    bite(w)
    assert len(w.stays()) == 1 and w.stays()[0]['hand'] == 'right'
    result = goal(w, 'exchange', instrument='other')
    ends = result['holdEnds'] + w.tick()['holdEnds']
    assert [e['reason'] for e in ends] == ['LINE_DROPPED'] and w.stays() == []


def test_a_held_flap_is_still_held_when_a_reopened_world_begins_with_another_instrument():
    """The first tick of a reopened world asked which tissue is off its place before it had put the pieces back."""
    w = tongues()
    reflect(w)
    for _ in range(200):
        w.tick()
    angle, tension = tongue(w)[0], w.stays()[0]['tensionN']
    again = tongues()
    again.restore(w.snapshot())
    for world in (w, again):
        result = goal(world, 'exchange', instrument='edge')
        assert not result['holdEnds'] and len(world.stays()) == 1
        for _ in range(20):
            assert not world.tick()['holdEnds']
        assert tongue(world)[0] == pytest.approx(angle, abs=.1) and world.stays()[0]['tensionN'] == pytest.approx(tension, rel=.01)


@pytest.mark.parametrize('bed', [None, .02])
def test_a_flap_peeled_off_a_bed_and_left_on_its_line_comes_to_rest(bed):
    """The tissue in the crease of a peeled flap keeps changing the corner of the bed it bears on; the flap rests all the same."""
    w = tongues(bed=bed, failure=8, stayPullN=2.5, stayStrengthN=20.)
    reflect(w)
    awake = 0
    for _ in range(400):
        assert not w.tick()['holdEnds']
        awake += w.soft.report('sheet')['rounds'] > 0
    angle, there = tongue(w)
    print('awake', awake, 'angle', angle, 'elements', w.soft.report('sheet')['elements'])
    assert w.soft.report('sheet')['rounds'] == 0 and awake < 200 and angle > 45.


def test_odd_samples_in_the_crease_do_not_keep_a_held_flap_awake():
    """A cut leaves odd samples under a flap. In the crease they change what they bear on every tick for ever, by more than the
    tissue moves; the flap rests once its tissue as a whole stands still. Pulled again it moves."""
    w = tongues(bed=.1, failure=8, stayPullN=2.5, stayStrengthN=20.)
    rng = np.random.default_rng(0)
    for i in range(30, 40):
        for j in range(4, 12):
            bits = sum(1 << s for s in range(64) if s & 3 < 2 and rng.random() > .1)
            w.grid.clear(int(np.ravel_multi_index((i, j, 6), (62, 16, 24))), bits)
    reflect(w)
    awake = 0
    for _ in range(200):
        assert not w.tick()['holdEnds']
        awake += w.soft.report('sheet')['rounds'] > 0
    angle, there = tongue(w)
    print('awake', awake, 'angle', angle)
    assert awake < 60 and w.soft.report('sheet')['rounds'] == 0 and angle > 45.
    take_back(w)
    end = np.asarray(w.stays()[0]['end'])
    move(w, 'right', end + [0., 0., 4.], 15.)
    for _ in range(40):
        w.tick()
    assert np.linalg.norm(tongue(w)[1] - there) > .2


def test_a_soft_flap_let_go_on_a_rough_bed_comes_to_rest_and_still_answers():
    """Let go, a soft flap lies down again on what the cut left of its bed. A few samples go on changing what they bear on,
    by hundredths of a millimetre, and up to failure revision 9 kept the whole flap in the solve for ever. Under revision 10
    it rests where revision 9 leaves it, and it moves again when it is pulled."""
    # In the whole upper row: the elements of the rough row below also hold chips, which go their own way.
    places = np.array([[ROOT + x, y, TOP - z] for x in np.linspace(.2, 13.2, 27) for y in (2., 3., 4.) for z in (.1, .3)])
    left = {}
    for revision in (9, 10):
        w = tongues(bed=.1, failure=revision, young=.2e6, stayPullN=2.5, stayStrengthN=20.)
        rng = np.random.default_rng(0)
        for i in range(30, 56):
            for j in range(4, 12):
                for k in (5, 6):       # the bed's top row and the tongue's bottom row
                    bits = sum(1 << s for s in range(64) if (s & 3 < 2) == (k == 6) and rng.random() > .3)
                    w.grid.clear(int(np.ravel_multi_index((i, j, k), (62, 16, 24))), bits)
        reflect(w)
        for _ in range(60):
            w.tick()
        assert tongue(w)[0] > 150.
        take_back(w)
        goal(w, 'release')
        assert not len(w.stays())
        goal(w, 'exchange', instrument='other')
        goal(w, 'place', pose=pose([5., 3., 30.]))
        for _ in range(200):
            w.tick()
        awake = 0
        for _ in range(60):
            w.tick()
            awake += w.soft.report('sheet')['rounds'] > 0
        assert awake == (60 if revision == 9 else 0), (revision, awake)
        left[revision] = np.asarray(w.soft.deformed('sheet', places))
    assert np.abs(left[10] - left[9]).max() < .05
    still, tip, middle = w.snapshot(), np.array([ROOT + 13.4, 3., TOP]), np.array([ROOT + 9., 3., TOP])

    def lifted():
        goal(w, 'exchange', instrument='line')
        assert bite(w)['effect'] == 'stay'
        reach(w, tip + [0., 0., 4.])
        return 1.

    def pulled():
        goal(w, 'exchange', instrument='line')
        assert bite(w)['effect'] == 'stay'
        reach(w, tip + [-6., 0., 1.])
        return .2

    def pushed():
        reach(w, middle + [0., 0., 4.])
        move(w, 'right', middle - [0., 0., .4])
        return .05

    def pushed_aside():
        reach(w, tip + [4., 0., 4.])
        reach(w, tip + [4., 0., -.2])
        move(w, 'right', tip + [-1., 0., -.2])
        return .05

    def cut():
        w.grid.clear_solid({'kind': 'capsule', 'a': (middle - [0., 4., 0.]).tolist(), 'b': (middle + [0., 4., 0.]).tolist(), 'radius': .6}, None)
        return None                 # the points themselves may be gone

    for touch in (lifted, pulled, pushed, pushed_aside, cut):
        w.restore(still)
        w.tick()
        assert w.soft.report('sheet')['rounds'] == 0
        least, awake, moved = touch(), 0, 0.
        for _ in range(20):
            awake += w.soft.report('sheet')['rounds'] > 0
            moved = max(moved, np.linalg.norm(np.asarray(w.soft.deformed('sheet', places)) - left[10], axis=1).max())
            w.tick()
        print(touch.__name__, 'awake', awake, 'of 20, moved', round(moved, 3))
        assert awake and (least is None or moved > least), touch.__name__


@pytest.mark.parametrize('height', [0., 6.])
def test_tissue_is_found_where_it_is_as_by_the_wide_search(monkeypatch, height):
    """The search of the displaced elements finds the samples the rest-space search finds, in the same order."""
    digests = []
    for paths in ('', 'grasp-rest-search'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = tongues()
        bite(w)
        w.tick()
        if height:
            reach(w, [ROOT + 11., 3., TOP + height])
        tip = np.asarray(w.stays()[0]['bite'])
        goal(w, 'hold')
        goal(w, 'exchange', instrument='other')
        goal(w, 'place', pose=pose(tip + [0., 0., 8.]))
        goal(w, 'exchange', instrument='line')
        reach(w, tip - [2., 0., 0.])       # a second bite, in tissue that the first one lifts
        goal(w, 'apply')
        w.tick()
        digests.append(([s['points'] for s in w.stays()], [s['holdsN'] for s in w.stays()], w.digest()))
        goal(w, 'release', parameters=dict(handBack=1.))
        assert [s['hand'] for s in w.stays()] == [None]       # the hand lets go of its own line, not of the parked one
        for _ in range(20):                # and what it had lifted off the parked line falls back into that one
            w.tick()
        assert len(w.stays()) == 1 and w.stays()[0]['tensionN'] < 1.
    assert digests[0] == digests[1] and len(digests[0][0]) == 2 and min(digests[0][0]) > 3


def test_a_tool_nearby_leaves_held_tissue_at_rest_and_four_stays_do_not_disturb_each_other():
    w = tongues(strips=4)
    ys = [3. + 6. * n for n in range(4)]
    for y in ys:
        goal(w, 'exchange', instrument='line')
        reflect(w, y, 8.)
    reach(w, [0., -4., 20.])

    def ticks(n):
        solved, ms = 0, []
        for _ in range(n):
            start = time.perf_counter()
            w.tick()
            ms.append((time.perf_counter() - start) * 1e3)
            solved += w.soft.report('sheet')['rounds'] > 0
        return solved, ms
    ticks(200)
    assert w.soft.report('sheet')['rounds'] == 0
    held = [tongue(w, y)[0] for y in ys]
    print('held', held, [s['tensionN'] for s in w.stays()])
    assert len(w.stays()) == 4 and max(held) - min(held) < 1. and min(held) > 100.
    near = 0                                              # the tool comes over the layer's far edge and goes, touching nothing
    for z in (TOP + 5., 20., TOP + 5., 20.):
        move(w, 'right', [0., -4., z])
        near += ticks(40)[0]
    solved, ms = 0, []
    for z in (TOP + .4, 20., TOP + .4, 20.):              # and now it touches the layer
        move(w, 'right', [0., -4., z])
        some = ticks(40)
        solved, ms = solved + some[0], ms + some[1]
    after = [tongue(w, y)[0] for y in ys]
    print('ticks solved: near', near, 'touching', solved, 'of 160 each; ms p50 p95', np.percentile(ms, [50, 95]))
    assert np.abs(np.subtract(after, held)).max() < .2 and len(w.stays()) == 4 and w.grid.removed_sub_samples == 0
    assert near < 32
    ticks(200)
    assert w.soft.report('sheet')['rounds'] == 0          # left alone, it comes to rest again
