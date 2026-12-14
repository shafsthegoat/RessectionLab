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
        labels[14, 14, 20] = 2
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


def test_lift_fold_restore_release_and_relax():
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
    for _ in range(50):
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
    goal(w, 'activate', parameters={'jawOpeningMm': 4.})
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
    assert g['reason'] == result['outcomes'][0]['reasonCode'] == reason
    assert not g['holding'] and measured == pytest.approx(predicted, rel=.1)


def paddle(limit):
    return dict(id='blade', holdingForceN=limit, toolShape=dict(profileId='flat', parts=[
        dict(a0=[0, y, -5], b0=[0, y, 0], a1=[0, 0, 0], b1=[0, 0, 0],
             radius=.54, role='working', form='paddle-strip') for y in (-1.5, -.5, .5, 1.5)],
        distalCount=4, minAperture=0., maxAperture=0., defaultAperture=0.))


def loaded(limit=5.):
    scene = coupon(paddle(limit), dict(id='probe', toolShape=sphere(.8)), prony=[[.3, .1]])
    w = native.World(scene, hands(right=('blade', [-.415, 12, 12]), left=('probe', [7, 12, 17])))
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.declare('block', [3, 12, 14], [7, 6, 8])
    move(w, 'right', [4.585, 12, 12], speed=5.)
    for _ in range(41):
        w.tick()
    goal(w, 'hold')
    return w


def test_loaded_retraction_idle_other_hand_exchange_restore_and_release():
    w = loaded()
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
