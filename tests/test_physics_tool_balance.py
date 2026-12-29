"""A tool on soft tissue stands where the hand's spring and the tissue's reaction cancel (contact ``projectionRevision`` 5).

Up to revision 4 the tool was placed along the last tick's reaction only. Across it the tool returned to the command as if
the tissue had no stiffness there, so a small tip in a groove jumped from tick to tick for ever and kept the region awake.
Revision 5 solves the tool's three translations with the tissue, held by the hand's declared spring and its force cap.
Generated coupons only. Skipped when the extension is not built (``python -m resectionlab.build_physics_native``).
"""
from __future__ import annotations

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from test_physics_contact import hands, move, native, place, sphere  # noqa: E402
from test_physics_gravity import MATERIAL, RHO  # noqa: E402

BALANCED = 5
E = 3e6            # Pa, as stiff as skin at the live rate
CAP = 10.          # N
FLOOR = 4          # mm of bone under the tissue in ``bone=True``; its outermost samples lie .125 deeper, and .1 mm is allowed


def coupon(k, *, revision=BALANCED, radius=.5, slope=1., bone=False, cap=CAP, young=E, beside=None):
    """A 24 mm block with a V groove along y at x = 12, its bottom at z = 7, and a round tip above it.

    ``beside``: the half beyond x = 12 is a tissue of its own with this modulus."""
    margin = 2
    labels = np.zeros((28, 28, 16), np.uint16)
    labels[2:-2, 2:-2, 2:-2] = 1
    z = np.arange(16) - margin
    for i in range(28):
        labels[i, :, z > min(11, 7 + slope * abs(i - margin - 11.5))] = 0
    if bone:
        labels[:, :, (z >= 0) & (z < FLOOR)] *= 2
    if beside:
        labels[14:][labels[14:] == 1] = 3
    affine = np.eye(4)
    affine[:3, 3] = .5 - margin
    tool = dict(id='probe', toolShape=sphere(radius), couplingStiffnessNPerMm=k, couplingForceCapN=cap)
    region = {'name': 'brain', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': .45, 'prony': [],
              'cellsPerElement': 2, 'slidingLabels': [2], 'tensileTearStrain': 0.}
    soft = {'regions': [region]}
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO}, {'id': 2, 'material': 'bone', 'densityKgPerM3': 1800.}]
    if bone:
        soft['failureRevision'] = 9   # as the sessions: tissue pressed on bone keeps both faces it stands on, else it changes them every tick
    if beside:
        soft['regions'].append({**region, 'name': 'beside', 'labels': [3], 'youngPa': [float(beside)]})
        regions.append({'id': 3, 'material': 'soft_tissue', 'densityKgPerM3': RHO})
    scene = native.Scene(labels, affine, regions, [tool], MATERIAL, soft, [0., 0., -9.80665])   # weight: only a weighed region rests
    world = native.World(scene, hands(right=('probe', [12.3, 12., 16.])), 40.)
    world.contact.set_parameters({'regionHalfMm': (8., 8., 6.), 'projectionRevision': revision})
    place(world, 'right', [12.3, 12., 14.])
    world.tick()
    return world


def run(world, ticks):
    """Positions, tissue forces on the tool, commands and solver rounds of the next ticks."""
    out = []
    for _ in range(ticks):
        world.tick()
        hand = world.contact.hand('right')
        out.append((hand['position'], hand['softForceN'], world.hands()[1]['commandPosition'],
                    [world.soft.report('brain')['rounds']] * 3))
    return [np.array(v) for v in zip(*out)]


def uneven(x):
    return np.linalg.norm(np.diff(x, 2, axis=0), axis=1)


def missing(k, x, force, command, cap=CAP):
    """What the hand's capped spring and the tissue leave out of balance, N."""
    pull = k * (command - x)
    size = np.linalg.norm(pull, axis=1, keepdims=True)
    return np.linalg.norm(pull * np.minimum(1., cap / np.maximum(size, 1e-12)) + force, axis=1)


def pressed(k, **options):
    world = coupon(k, **options)
    move(world, 'right', [12.3, 12., 8.], speed=5.)
    run(world, 60)
    move(world, 'right', [13.3, 13., 7.5], speed=5.)
    run(world, 60)
    return world


def test_the_old_rule_jumps_in_the_groove():
    """The coupon shows the fault it is made for; the old rule stays selectable."""
    x, force, command, _ = run(pressed(2., revision=4), 60)
    assert np.ptp(command, axis=0).max() == 0.
    assert np.median(uneven(x)) > .5 and np.ptp(np.linalg.norm(force, axis=1)) > 1.


@pytest.mark.parametrize('k', [2., 56.])
def test_a_tool_held_still_balances_and_the_tissue_rests(k):
    world = pressed(k)
    x, force, command, rounds = run(world, 60)
    assert missing(k, x, force, command).max() < 1e-3
    assert uneven(x)[-10:].max() < 1e-4
    assert (rounds[-10:] == 0).all()
    assert np.linalg.norm(force[-1]) > .1


@pytest.mark.parametrize('k', [2., 56.])
def test_a_resting_tool_wakes_the_tissue_when_it_is_pressed_or_lifted(k):
    world = pressed(k)
    run(world, 60)
    before = np.linalg.norm(world.contact.hand('right')['softForceN'])
    move(world, 'right', [13.3, 13., 7.3], speed=5.)
    _, force, _, rounds = run(world, 60)
    assert rounds[:3].max() > 0 and (rounds[-5:] == 0).all()
    assert np.linalg.norm(force[-1]) > before
    move(world, 'right', [12.3, 12., 14.], speed=15.)
    _, force, _, rounds = run(world, 60)
    assert rounds[:3].max() > 0 and not force[-1].any()


@pytest.mark.parametrize('k', [2., 56.])
def test_a_creeping_press_is_followed_and_never_slept_through(k):
    """0.01 mm/s: a quarter of a micrometre a tick."""
    world = pressed(k)
    run(world, 60)
    start = world.contact.hand('right')
    world.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[0., 0., -.01]))
    x, force, command, _ = run(world, 200)
    assert command[-1, 2] < command[0, 2] - .04
    assert missing(k, x, force, command).max() < 2e-3
    assert np.linalg.norm(force[-1]) > np.linalg.norm(start['softForceN'])


@pytest.mark.parametrize('k', [2., 56.])
def test_the_hand_never_pushes_harder_than_its_cap(k):
    world = coupon(k, young=1e7)
    move(world, 'right', [12.8, 12., 0.], speed=5.)
    x, force, command, _ = run(world, 200)
    assert k * np.linalg.norm(command[-1] - x[-1]) > CAP - 1e-6            # the coupon reaches the cap
    assert np.linalg.norm(force, axis=1).max() < CAP + 1e-3
    assert missing(k, x, force, command)[-20:].max() < 1e-3
    assert uneven(x)[-20:].max() < 1e-4


@pytest.mark.parametrize('speed', [5., 15.])
@pytest.mark.parametrize('k', [2., 56.])
def test_a_sliding_tool_balances_every_tick_and_does_not_hop(k, speed):
    """Along the groove. The force may follow the surface, so it is judged against a tool drawn with no spring."""
    world = pressed(k)
    run(world, 30)
    move(world, 'right', [13.3, 16., 7.5], speed=speed)
    ticks = int(3. / speed * 40.)
    x, force, command, _ = run(world, ticks)
    assert missing(k, x, force, command).max() < 1e-3
    steps = np.diff(x, axis=0)
    back = (steps[1:] * steps[:-1]).sum(1) < -.25 * np.linalg.norm(steps[1:], axis=1) * np.linalg.norm(steps[:-1], axis=1)
    assert not (back & (np.linalg.norm(steps[1:], axis=1) > .01)).any()
    drawn = pressed(k)
    run(drawn, 30)
    reference = []
    for p in x:                                    # the same line, placed: the tissue's own force
        place(drawn, 'right', p)
        drawn.tick()
        reference.append(drawn.contact.hand('right')['softForceN'])
    size, free = np.linalg.norm(force, axis=1), np.linalg.norm(reference, axis=1)
    assert np.ptp(size) <= np.ptp(free) + .05


@pytest.mark.parametrize('k', [2., 56.])
def test_a_tool_on_bone_and_tissue_stops_at_the_bone_and_stays_there(k):
    world = coupon(k, bone=True, slope=2., young=3e4)
    move(world, 'right', [12.3, 12., 2.], speed=5.)
    x, force, command, _ = run(world, 200)
    hand = world.contact.hand('right')
    assert hand['stiff'] and np.linalg.norm(force[-1]) > .01
    assert missing(k, x, force, command)[-1] > .1        # the bone carries the rest
    assert x[:, 2].min() > FLOOR - .225
    assert uneven(x)[-20:].max() < 1e-4
    move(world, 'right', [12.3, 14., 2.], speed=5.)
    x, *_ = run(world, 60)
    assert x[:, 2].min() > FLOOR - .225 and x[-1, 1] > 13.5


@pytest.mark.parametrize('k', [2., 56.])
def test_a_tool_that_squeezes_stiff_tissue_on_bone_stands_still(k):
    """What is left at 2 N/mm is the tissue's own bearing on the bone."""
    world = coupon(k, bone=True, slope=2., young=3e5)
    move(world, 'right', [12.3, 12., 2.], speed=5.)
    x, force, command, _ = run(world, 200)
    assert missing(k, x, force, command)[-20:].max() < 1e-3
    assert uneven(x)[-20:].max() < 1e-3


@pytest.mark.parametrize('other', [3e4, 3e6])
@pytest.mark.parametrize('k', [2., 56.])
def test_a_tool_in_two_tissues_stands_in_the_balance_of_both_every_tick(k, other):
    """Both are solved again until their forces and the spring's cancel; one after the other left up to 7.9 N."""
    world = coupon(k, beside=other)
    move(world, 'right', [12.3, 12., 8.], speed=5.)
    run(world, 60)
    both = 0
    for goal, speed in (([12.3, 12., 6.5], 15.), ([12.3, 14., 6.5], 5.)):
        move(world, 'right', goal, speed=speed)
        for _ in range(60):
            x, force, command, _ = run(world, 1)
            assert missing(k, x, force, command).max() < 2e-3
            passes = world.contact.timing()
            both += passes['heldPasses'] > 0
            assert passes['heldApart'] == passes['heldAside'] == 0
    assert both > 10
    x, force, command, _ = run(world, 20)
    assert uneven(x)[-10:].max() < 1e-4


def test_a_restored_state_continues_identically():
    world = pressed(2.)
    state = world.snapshot()
    run(world, 20)
    digest = world.digest()
    world.restore(state)
    run(world, 20)
    assert world.digest() == digest
