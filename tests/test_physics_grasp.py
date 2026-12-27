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


def coupon(*tools, friction=.5, tear=0., prony=(), fold=False, loose=False, gravity=None):
    labels = np.zeros((28, 28, 24), np.uint16)
    labels[2:26, 2:26, 2:18] = 1
    if fold:
        labels[13:15, 11:17, 18:19] = 1
    if loose:
        labels[14, 14, 20] = 1 if loose == 'soft' else 2
        labels[2, 2, 21] = 2  # the exterior extends past the free fragment
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    regions = [dict(id=1, material='coupon', gripFriction=friction), dict(id=2, material='chip')]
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


def strip(strips=1, young=70e6, purchase=20., gravity=G, bed=None, smooth=None, **numbers):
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
                                                 if bed else {}))])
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


def test_a_stay_holds_a_strip_with_both_hands_elsewhere_and_lets_it_spring_back():
    w = strip()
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
    w = strip()
    bite(w, stayPullN=.1)
    reach(w, [ROOT + 13.4, 3., TOP + 12.])
    for _ in range(120):
        w.tick()
    lift = w.soft.displacement_at('sheet', np.array([[ROOT + 13.4, 3., TOP - .5]]))[0][2]
    assert w.stays()[0]['tensionN'] == pytest.approx(.1)
    assert lift == pytest.approx(.1 * 13.4 ** 3 / (3. * 70. * 4. / 12.), rel=.2)


def test_a_sharp_edge_across_the_line_cuts_it():
    w = strip()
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
    w = strip(purchase=1.)
    bite(w)
    share = w.stays()[0]['holdsN']         # of the purchase of a whole bite: this one gathers less than half a ball
    assert .5 < share < 1.
    held = []
    for strength in (.3, .8, .97, 1.03, 1.2, 5.):
        w = strip(purchase=strength / share)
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
    assert bite(strip(purchase=0.))['reasonCode'] == 'NO_PURCHASE'


def test_every_tissue_in_a_bite_gives_its_own_strength():
    whole = strip()
    bite(whole)
    near = strip(smooth=ROOT + 13.)        # the nearest cells hold nothing, those beside them do
    assert bite(near)['effect'] == 'stay'
    assert 0. < near.stays()[0]['holdsN'] < whole.stays()[0]['holdsN'] and near.stays()[0]['points'] < whole.stays()[0]['points']
    assert bite(strip(smooth=ROOT + 11.))['reasonCode'] == 'NO_PURCHASE'


def test_the_arm_gives_way_to_a_pull_above_its_own_limit():
    w = strip(holdingForceN=.6)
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
    w = strip()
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
    w = strip(bed=.05)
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


def test_refusals_of_a_stay():
    w = strip()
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


@pytest.mark.parametrize('height', [0., 6.])
def test_tissue_is_found_where_it_is_as_by_the_wide_search(monkeypatch, height):
    """The search of the displaced elements finds the samples the rest-space search finds, in the same order."""
    digests = []
    for paths in ('', 'grasp-rest-search'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = strip()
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
    w = strip(strips=4)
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
