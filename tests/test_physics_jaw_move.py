"""An aperture command is independent of translational and angular motion."""
import pytest
from test_physics_grasp import block, coupon, jaws, CENTRE

@pytest.mark.parametrize('declared', [False, True])
def test_stationary_jaw_motion_without_a_powered_stroke(declared):
    world = block(coupon(jaws()), p=CENTRE + [0, 0, 5])
    h = world.hands()[1]
    assert h['jawOpeningMm'] == 2.
    request = dict(kind='move', slot='right', pose={k: h[k] for k in ('position', 'quaternion')},
                   speedMmPerSecond=5., parameters=dict(jawOpeningMm=1.5))
    if declared:
        request['parameters']['jawMotionRevision'] = 1.
    world.set_goal(request, 7)
    checkpoint = world.snapshot()

    def tick():
        first = world.tick()['outcomes'][0]
        assert first['inputSeq'] == 7
        after = world.hands()[1]
        assert after['position'] == h['position'] and after['quaternion'] == h['quaternion']
        assert not after['active'] and after['removedSubSamples'] == 0 and after['holding'] is None
        assert after['jawOpeningMm'] == (1.5 if declared else 2.)
        assert first['reasonCode'] == (None if declared else 'TARGET_ALREADY_REACHED')
        world.tick()
        assert not world.hands()[1]['goal']
        return world.digest()

    digest = tick()
    world.restore(checkpoint)
    assert tick() == digest


def jaw_move(world, opening):
    h = world.hands()[1]
    world.set_goal(dict(kind='move', slot='right',
                        pose=dict(position=h['commandPosition'], quaternion=h['commandQuaternion']),
                        parameters=dict(jawMotionRevision=1., jawOpeningMm=opening)))
    return world.tick()


def test_no_jaws():
    from test_physics_contact import bone_world
    world, _ = bone_world()
    before = world.hands()[1]
    out = jaw_move(world, 1.)['outcomes'][0]
    assert out['status'] == 'refused' and out['reasonCode'] == 'TOOL_HAS_NO_JAWS'
    after = world.hands()[1]
    assert after['position'] == before['position'] and not after['active']
    assert 'jawOpeningMm' not in after['parameters']


def test_loaded_jaws_press_then_let_go():
    from test_physics_grasp import ridge, close, grasp
    from test_physics_contact import move
    world = ridge(2., clamp=1.)
    world.grasp.set_grip_revision(3)
    close(world)
    p = world.hands()[1]['position']
    move(world, 'right', [*p[:2], p[2]+.3], 5.)
    for _ in range(4):
        world.tick()
    assert grasp(world)['holding'] and any(grasp(world)['reactionN'])
    jaw_move(world, 0.)
    assert grasp(world)['holding'] and world.hands()[1]['jawOpeningMm'] > 0.
    released = jaw_move(world, 6.)
    assert not grasp(world)['holding']
    assert any(e['reason'] == 'JAWS_OPENED' for e in released['holdEnds'])


def finger(world, opening, seq=8, speed=20.):
    h = world.hands()[1]
    world.set_goal(dict(kind='move', slot='right',
                        pose=dict(position=h['commandPosition'], quaternion=h['commandQuaternion']),
                        parameters=dict(jawMotionRevision=2., jawOpeningMm=opening, jawSpeedMmPerSecond=speed)), seq)


def test_a_finger_target_is_rate_limited_reversible_and_resumes_mid_sweep():
    world = block(coupon(jaws()), p=CENTRE + [0, 0, 5])
    finger(world, 6., speed=4.)
    world.tick()
    after = world.hands()[1]
    assert after['jawOpeningMm'] == pytest.approx(2.1)
    checkpoint = world.snapshot()
    for i in range(2):
        if i:
            world.restore(checkpoint)
        world.tick()
        assert world.hands()[1]['jawOpeningMm'] == pytest.approx(2.2)
        finger(world, 1., 9, speed=4.)
        for n in range(1, 13):
            world.tick()
            assert world.hands()[1]['jawOpeningMm'] == pytest.approx(2.2 - n * .1)
        world.tick()
        assert not world.hands()[1]['goal']
        if i:
            assert world.digest() == digest
        digest = world.digest()


@pytest.mark.parametrize("kind", ["move", "steer", "apply", "grasp"])
def test_a_still_hand_and_a_key_cap_the_same_opening_change(kind):
    world = block(coupon(jaws()), p=CENTRE + [0, 0, 5])
    world.grasp.set_grip_revision(3)
    h = world.hands()[1]
    goal = dict(kind=kind, slot="right", parameters=dict(jawMotionRevision=2., jawOpeningMm=0.))
    if kind == "move":
        goal['pose'] = {k: h[k] for k in ('position', 'quaternion')}
    if kind == "steer":
        goal['velocityMmPerSecond'] = [0., 0., 0.]
    world.set_goal(goal)
    world.tick()
    assert world.hands()[1]['jawOpeningMm'] == pytest.approx(1.5)


@pytest.mark.parametrize('speed', [4., 20.])
def test_finger_closure_captures_the_ridge_without_a_jump_or_tear(speed):
    from test_physics_grasp import ridge, grasp
    world = ridge(2., clamp=.005, tear=.34)
    world.grasp.set_grip_revision(3)
    finger(world, 0., speed=speed)
    last = 6.
    for _ in range(64):
        result = world.tick()
        h = world.hands()[1]
        assert last - h['jawOpeningMm'] <= speed / world.rate_hz + 1.e-8
        assert not world.attach.report()['parted'] and not h['removedSubSamples']
        assert not result['holdEnds'] and not world.cutting.ledger()['lacerated']
        last = h['jawOpeningMm']
    assert grasp(world)['holding'] and last > 0. and not h['goal']
    finger(world, 6., 9, speed=speed)
    for _ in range(64):
        world.tick()
    assert not grasp(world)['holding'] and world.hands()[1]['jawOpeningMm'] == pytest.approx(6.)


def slit(width, solver, contact_rounds=24, *, ridge=False):
    """Half-mm cells, cortex slit 7 mm deep, instrument and region as in the prepared exposure."""
    import numpy as np
    from resectionlab import physics_world
    from test_physics_grasp import native, device, hands, DOWN
    labels = np.zeros((40, 36, 28), np.uint16)
    labels[2:-2, 2:-2, 2:-2] = 7
    if ridge:
        labels[:20-width, :, 18:] = 0
        labels[20+width:, :, 18:] = 0
    else:
        labels[20-width:20+width, :, 12:] = 0
    affine = np.diag([.5, .5, .5, 1.])
    affine[:3, 3] = [-9.75, -8.75, -12.75]
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none',
                    declarationJson='{}', piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8),
                    startEmptied=np.zeros(0, np.int64), startCells=np.zeros(0, np.int64),
                    startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    region = dict(name='brain', labels=[7], youngPa=[866.], poissonRatio=.495, prony=[[1., .3], [.5, 20.]],
                  robinCoefficient=1.5, slidingPenaltyRatio=100., slidingLabels=[], cellsPerElement=2,
                  contusionStrain=.21, contusionDoseStrainSeconds=.05, tensileTearStrain=.34,
                  immersionDensityKgPerM3=1000.59, provenanceJson='{}')
    tissue = [dict(id=7, name='cortex', material='soft_tissue')]
    if solver == 6:
        region = physics_world.ogden_brain(region, tissue, brain_law='ogden-elastic-1')
    scene = native.Scene(labels, affine, tissue, [device('tumor_forceps')], material,
                         dict(regions=[region], solverRevision=solver))
    initial = hands(right=('tumor_forceps', [0., 0., 1.], DOWN))
    initial['right']['parameters'] = {'jawOpeningMm': 6. if ridge else 0.}
    world = native.World(scene, initial, 40.)
    world.soft.set_parameters(dict(workers=2, contactRounds=contact_rounds))
    world.grasp.set_grip_revision(3)
    world.contact.set_parameters(dict(autoRegion=False))
    world.soft.declare('brain', [0., 0., -2.5], [6., 5., 5.])
    world.set_goal(dict(kind='move', slot='right', pose=dict(position=[0., 0., -2.25 if ridge else -4.], quaternion=DOWN),
                        speedMmPerSecond=10.))
    for _ in range(26):
        world.tick()
    return world


def wall_load(world, width):
    import numpy as np
    probes = np.array([[s*(width/2+.0625), y, -3.9375] for s in (-1, 1) for y in (-.1875, -.0625, .0625, .1875)])
    u = (world.soft.deformed('brain', probes)-probes).reshape(2, 4, 3)[:, :, 0].mean(axis=1)
    rows = world.contact.row_sources(0)
    force = np.array(world.soft.report('brain')['contactForces'])
    side = np.where(np.unravel_index(rows['cell'], (40, 36, 28))[0] < 20, -1, 1)
    return width + u[1] - u[0], [s * (rows['normal'][:, 0] * force)[side == s].sum() for s in (-1, 1)]


def wall_side(hand, xyz):
    """Signed distance along opening to the near jaw axis at this station of the test pair."""
    import numpy as np
    x, y, z = (xyz - hand['position']).T
    assert np.allclose(hand['quaternion'], [1., 0., 0., 0.])
    along = np.clip(z, 0., 3.)
    under = y*y + (z-along)**2 < .35**2
    tip = hand['jawOpeningMm']/2.
    return np.abs(x) - tip - (.8 - tip/2.)*along/3., under


@pytest.mark.parametrize('solver,width,rounds', [(1, 3, 24), (6, 3, 24), (6, 3, 48), (1, 9, 24)])
@pytest.mark.parametrize('speed', [4., 20.])
def test_an_opening_pair_spreads_both_walls_without_folding_or_cutting(solver, width, rounds, speed):
    import numpy as np
    from scripts.native_tick_trace import gauss_audit
    world = slit(width, solver, rounds)
    # Retained sub-samples on the two exposed walls across the working jaws.
    probes = np.stack(np.meshgrid([-(width/2+.0625), width/2+.0625], np.arange(-.3125, .35, .125),
                                  np.arange(-4.3125, -.65, .125), indexing='ij'), -1).reshape(-1, 3)
    previous = world.soft.deformed('brain', probes)
    prior_hand = world.hands()[1]
    prior_force = [0., 0.]
    folds = []

    def tick(n):
        result = world.tick()
        audit = gauss_audit(world.soft, 'brain')
        assert not audit['nonfinite']
        if audit['nonpositive']:
            folds.append(n)
        report = world.soft.report('brain')
        assert report['converged'] and not report['fallback'], n
        assert not world.attach.report()['parted'] and not world.hands()[1]['removedSubSamples']
        return result

    n = 26
    for target in (2., 4., 6.):
        finger(world, target, speed=speed)
        for _ in range(20):
            n += 1
            tick(n)
            hand = world.hands()[1]
            current = world.soft.deformed('brain', probes)
            if hand['jawOpeningMm'] > prior_hand['jawOpeningMm']:
                before, was = wall_side(prior_hand, previous)
                after, now = wall_side(hand, current)
                crossed = was & now & (before >= 0.) & (after < 0.)
                outward = (current[:, 0] - previous[:, 0]) * np.sign(probes[:, 0])
                assert np.all(outward[crossed] > 0.), n
            previous, prior_hand = current, hand
        gap, forces = wall_load(world, width)
        assert world.hands()[1]['jawOpeningMm'] == pytest.approx(target)
        # Opening is centre-to-centre. The two .35 mm radii add .70 mm.
        # Allow a cell of compliance at these four paired wall probes.
        assert gap == pytest.approx(max(width, target + .7), abs=.5 if width == 3 else 1.e-6)
        if target > width:
            assert min(forces) > 0. and all(f > p for f, p in zip(forces, prior_force))
        prior_force = forces
    # After a dwell, the walls remain outside the jaws. Closing must
    # neither capture the far walls nor snap them through the opening.
    for n in range(87, 107):
        tick(n)
    finger(world, 0., 9, speed=speed)
    for n in range(107, 171):
        result = tick(n)
        h = world.hands()[1]
        assert not h['holding'] and not result['holdEnds'] and not world.attach.report()['parted']
    assert h['jawOpeningMm'] == pytest.approx(0., abs=1e-8)
    if solver == 1 and width == 3 and folds:
        pytest.xfail(f'Linear corotational cortex folded at ticks {folds}')
    assert not folds
