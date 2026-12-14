"""R1, resident rigid bodies. Group C is frozen, including its decimal rounding and time-step sweeps."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(physics_world.unavailable_reason(), allow_module_level=True)

native = physics_world.module()
ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / 'manifests/physics-reference-cases-v1.json').read_text())
C1, C2, C3, C4 = [case for case in MANIFEST['cases'] if case['group'] == 'C']
G = C1['loading']['g_m_per_s2']


def posture(rotation=None, camera=None):
    scene = SimpleNamespace(labels=np.ones((1, 1, 1), np.uint16), affine=np.eye(4),
                            regions=[{'id': 1, 'material': 'bone'}])
    state = {'camera': camera}
    if rotation is not None:
        state['patientPosition'] = {'preset': 'supine', 'headRotationRasDeg': rotation}
    return physics_world.scene_from_engine(SimpleNamespace(scene=scene, tools={}, state=state), material=False)


def test_gravity_is_patient_fixed_and_unknown_without_posture():
    unknown = posture()
    assert not unknown.gravityKnown and unknown.gravityRasMPerS2 == (0., 0., 0.)
    zero = native.Scene(unknown.labels, unknown.affine, [{'id': 1, 'material': 'bone'}], [],
                        gravityRasMPerS2=[0, 0, 0])
    assert zero.gravityKnown and unknown.digest != zero.digest
    a = posture([0, 0, 0])
    b = posture([0, 0, 90])
    assert a.gravityKnown and b.gravityKnown and a.digest != b.digest
    assert b.digest == posture([0, 0, 90], [37, 0, 45]).digest
    np.testing.assert_allclose(a.gravityRasMPerS2, [0, -G, 0])
    np.testing.assert_allclose(b.gravityRasMPerS2, [-G, 0, 0], atol=1e-14)
    assert np.linalg.norm(posture([13, 37, -41]).gravityRasMPerS2) == pytest.approx(G, abs=1e-14)


def world(gravity=(0, 0, 0)):
    return native.World(native.Scene(np.zeros((1, 1, 1), np.uint16), np.eye(4), [], [], gravityRasMPerS2=gravity))


def sphere(w, key=1, radius=1., mass=1., **kwargs):
    w.rigid.add(key, mass, np.eye(3)*(.4*mass*radius**2),
                [dict(kind='sphere', centre=[0, 0, 0], radius=radius)], **kwargs)


def percent(value, expected):
    return 100*np.linalg.norm(np.subtract(value, expected))/np.linalg.norm(expected)


@pytest.mark.parametrize('dt', C1['loading']['dtSweep_s'])
def test_free_fall(dt):
    radius, mass = map(float, re.findall(r'[\d.]+', C1['geometry']['body']))
    errors = []
    for angles in ([13, 37, -41], [-29, 74, 9]):
        scene = posture(angles)
        w = native.World(scene)
        w.rigid.set_substep(dt)
        sphere(w, radius=radius, mass=mass)
        down = np.array(scene.gravityRasMPerS2)/G
        for point in C1['reference']['points']:
            while w.ticks < round(point['t_s']*w.rate_hz):
                w.tick()
            b = w.rigid.state(1)
            errors.append([percent(b['position'], down*point['s_mm']),
                           percent(b['velocity'], down*point['v_m_per_s']*1000)])
    s, v = np.max(errors, axis=0)
    print(f'C1 {dt*1000:g} ms  position {s:.3g}%  speed {v:.3g}%')
    assert s <= C1['tolerance']['s_percent_max'] and v <= C1['tolerance']['v_percent_max']


def test_asymmetric_spin_and_flight_replay():
    def start():
        w = world()
        w.rigid.add(1, 1, np.diag([3., 4., 6.]), [], velocity=[41, 29, 30], omega=[5, -9, 12])
        return w

    w, other = start(), start()
    initial = w.rigid.state(1)
    for tick in range(round(w.rate_hz)):
        w.tick()
        other.tick()
        assert w.snapshot() == other.snapshot()
        if tick == 17:
            other = world()
            other.restore(w.snapshot())
            assert other.digest() == w.digest()
        b = w.rigid.state(1)
        assert b['angularMomentumKgM2S'] == initial['angularMomentumKgM2S']
        assert abs(b['kineticJ']/initial['kineticJ']-1) <= 1e-6
    assert b['omega'] != initial['omega']


def test_loads_kinematic_target_and_publication():
    w, pub = world(), native.Publication()
    with pytest.raises(ValueError):
        w.rigid.set_substep(.002)
    sphere(w, mass=2.)
    sphere(w, 2, motion='kinematic', position=[10, 0, 0])
    w.rigid.target(2, dict(position=[11., 0., 0.], quaternion=[1., 0., 0., 0.]))
    w.rigid.load(1, forceN=[.5, 0., 0.])
    w.rigid.load(1, forceN=[.5, 0., 0.], torqueNm=[.0001, 0., 0.])
    w.tick()
    assert w.rigid.state(1)['velocity'][0] == pytest.approx(500/w.rate_hz)
    assert w.rigid.state(1)['omega'][0] == pytest.approx(100/.8/w.rate_hz)
    assert w.rigid.state(2)['velocity'][0] == pytest.approx(w.rate_hz)
    assert w.rigid.state(2)['omega'][0] == pytest.approx(np.pi*w.rate_hz)
    w.publish(pub, 1, True)
    field, = pub.take()
    assert field['name'] == 'rigidBodies' and field['type'] == 'f64' and field['width'] == 13
    assert field['keys'].tolist() == [1, 2]
    w.tick()
    assert w.rigid.state(1)['velocity'][0] == pytest.approx(500/w.rate_hz)
    w.publish(pub, 2)
    pub.take()
    w.tick()
    w.publish(pub, 3)
    field, = pub.take()
    assert field['keys'].tolist() == [1]
    w.rigid.remove(2)
    w.publish(pub, 4)
    assert pub.take()[0]['deleted'].tolist() == [2]


def box(half, centre=(0., 0., 0.)):
    return dict(kind='box', centre=centre, half=half, axes=np.eye(3))


@pytest.mark.parametrize('dt', C3['loading']['dtSweep_s'])
def test_collision(dt):
    masses = list(map(float, re.findall(r'= ([\d.]+) kg', C3['geometry']['bodies'])))
    speed = float(re.search(r'\+([\d.]+) m/s', C3['loading']['initial'])[1])
    errors = []
    for p in C3['reference']['points']:
        w = world()
        w.rigid.set_substep(dt)
        sphere(w, 1, mass=masses[0], velocity=[speed*1000, 0., 0.], restitution=p['e'])
        sphere(w, 2, mass=masses[1], position=[9.37, 0., 0.], restitution=p['e'])
        w.tick()
        a, b = w.rigid.state(1), w.rigid.state(2)
        momentum = np.add(a['momentumKgMS'], b['momentumKgMS'])
        energy = a['kineticJ']+b['kineticJ']
        lost = p['KE_before_J']-energy
        errors.append([max(percent(a['velocity'][0]*.001, p['v1_after_m_per_s']),
                           percent(b['velocity'][0]*.001, p['v2_after_m_per_s'])),
                       percent(momentum, [p['momentum_after_kg_m_per_s'], 0., 0.]),
                       percent(energy, p['KE_after_J']), percent(lost, p['KE_lost_J']) if p['KE_lost_J'] else 0.])
    v, m, e, loss = np.max(errors, axis=0)
    print(f'C3 {dt*1000:g} ms  velocity {v:.3g}%  momentum {m:.3g}%  KE {e:.3g}%  loss {loss:.3g}%')
    tol = C3['tolerance']
    assert v <= tol['velocity_percent_max'] and m <= tol['momentum_percent_max']
    assert max(e, loss) <= tol['energy_percent_max']


@pytest.mark.parametrize('dt', C4['loading']['dtSweep_s'])
def test_thin_plate(dt):
    geometry = C4['geometry']
    radius, mass = map(float, re.findall(r'[\d.]+', geometry['projectile']))
    thick, width, height = map(float, re.findall(r'\d+', geometry['wall']))
    note = C4['metric']['gates'][-1]['applies_to']
    zero_limit = float(re.search(r'<= ([\de.-]+) m/s', note)[1])
    deepest = rebound = stopped = crossed = 0
    for thickness in (thick, 0.):
        for p in C4['reference']['points']:
            speed = p['speed_m_per_s']*1000
            w = world()
            w.rigid.set_substep(dt)
            sphere(w, 1, radius=radius, mass=mass, velocity=[speed, 0., 0.], restitution=p['e'],
                   position=[-radius-geometry['initialGap_mm'], 0., 0.])
            w.rigid.add(2, 1., np.eye(3), [box([thickness/2, width/2, height/2])],
                        position=[thickness/2, 0., 0.], motion='static')
            contact = False
            while w.sim_seconds <= geometry['initialGap_mm']/speed+1/w.rate_hz:
                w.tick()
                state = w.rigid.state(1)
                report = w.rigid.contacts()
                contact |= bool(report['impulses'])
                crossed += state['position'][0] > thickness
                deepest = max(deepest, report['deepestMm'], state['position'][0]+radius)
            assert contact
            speed_after = state['velocity'][0]*.001
            if p['e']:
                rebound = max(rebound, percent(speed_after, p['v_after_m_per_s']))
            else:
                stopped = max(stopped, abs(speed_after-p['v_after_m_per_s']))
    print(f'C4 {dt*1000:g} ms  crossing {crossed}  depth {deepest:.3g} mm  rebound {rebound:.3g}%  stop {stopped:g} m/s')
    tol = C4['tolerance']
    assert crossed == tol['tunnelling_events'] and deepest <= tol['penetration_mm_max']
    assert rebound <= tol['rebound_velocity_percent_max'] and stopped <= zero_limit


def test_substep_crossing_and_remainder():
    # The small capsule and zero-thickness wall are completely disjoint at both ends of a discrete step.
    w = world()
    w.rigid.add(1, 1., np.eye(3), [dict(kind='capsule', a=[0, -1, 0], b=[0, 1, 0], radius=.1)],
                position=[-2.1, 0., 0.], velocity=[5000, 0., 0.], restitution=1.)
    w.rigid.plane(2, [0, 0, 0], [-1, 0, 0])
    w.tick()
    assert w.rigid.state(1)['position'][0] == pytest.approx(-.1-(5000/w.rate_hz-2.))


def test_friction_off_axis_conserves_momentum():
    w = world()
    sphere(w, 1, position=[-4, .7, 0], velocity=[500, 0, 0], friction=.4)
    sphere(w, 2, friction=.4)

    def total():
        states = [w.rigid.state(i) for i in (1, 2)]
        return np.sum([np.r_[s['momentumKgMS'], np.add(s['angularMomentumKgM2S'],
                       .001*np.cross(s['position'], s['momentumKgMS']))] for s in states], axis=0)

    before = total()
    w.tick()
    np.testing.assert_allclose(total(), before, atol=1e-13)
    assert abs(w.rigid.state(1)['omega'][2]) > 0.


def test_box_rest_and_contact_replay():
    w = world([0, 0, -G])
    w.rigid.plane(2, [0, 0, 0], [0, 0, 1])
    w.rigid.add(1, 1., np.eye(3), [box([1, 1, 1])], position=[0, 0, 1])
    w.tick()
    copy = world([0, 0, -G])
    copy.restore(w.snapshot())
    assert copy.rigid.contacts() == w.rigid.contacts()
    for _ in range(40):
        copy.tick()
        w.tick()
        assert w.snapshot() == copy.snapshot()
        b = w.rigid.state(1)
        assert abs(b['position'][2]-1) < .01 and b['kineticJ'] == 0.
    assert b['asleep']


def test_elastic_box_bookkeeping():
    w = world()
    for axis in range(3):
        for sign in (-1, 1):
            n = np.eye(3)[axis]*sign
            w.rigid.plane(20+3*axis+sign, -20*n, n)
    rng = np.random.default_rng(20261214)
    for i in range(10):
        sphere(w, i+1, radius=2., position=[(i % 5-2)*7., (i//5-.5)*13., 0.],
               velocity=rng.uniform(-200., 200., 3), restitution=1.)

    def totals():
        states = [w.rigid.state(i+1) for i in range(10)]
        return sum(b['kineticJ'] for b in states), np.sum([b['momentumKgMS'] for b in states], axis=0)

    energy, momentum = totals()
    wall = np.zeros(3)
    internal = drift = residual = 0
    for _ in range(round(2*w.rate_hz)):
        w.tick()
        for j in w.rigid.contacts()['impulses']:
            if j['external']:
                wall += j['impulseNs']
            else:
                internal += 1
        e, m = totals()
        drift = max(drift, percent(e, energy))
        residual = max(residual, np.linalg.norm(m-momentum-wall))
    print(f'elastic box  {internal} internal impacts  peak KE drift {drift:.3g}%  peak residual {residual:.3g} N s')
    assert internal and drift < C3['tolerance']['energy_percent_max'] and residual < 1e-12


def plate(point, dt, **hinge):
    w = world([0, 0, -C2['loading']['g_m_per_s2']])
    w.rigid.set_substep(dt)
    mass, length, width = map(float, re.findall(r'[\d.]+', C2['geometry']['plate']))
    theta = np.deg2rad(point['theta_deg'])
    centre = C2['geometry']['centreOfMass_mm_from_hinge']*np.array([np.cos(theta), 0, -np.sin(theta)])
    inertia = mass/12*np.diag([width**2, length**2, width**2+length**2])
    w.rigid.add(1, mass, inertia, [box([length/2, width/2, 0])], position=centre,
                quaternion=[0, np.sin(theta/2), 0, np.cos(theta/2)])
    w.rigid.add_hinge(1, 1, [0, 0, 0], [0, 1, 0], **hinge)
    return w


@pytest.mark.parametrize('dt', C1['loading']['dtSweep_s'])
def test_hinged_plate(dt):
    tol = C2['tolerance']
    errors = []
    for point in C2['reference']['points']:
        held = plate(point, dt, lower=0., upper=0.)
        released = plate(point, dt)
        held.tick()
        released.tick()
        torque = -held.rigid.hinge(1)['torqueNm'][1]
        alpha = released.rigid.hinge(1)['initialAlpha']
        want_t = point['torque_Nm']
        want_a = point['alpha_rad_per_s2_released_from_rest']
        if abs(want_t) <= tol['torque_abs_max_Nm_at_zero_torque']:
            zero = abs(torque-want_t), abs(alpha-want_a)
            assert zero[0] <= tol['torque_abs_max_Nm_at_zero_torque']
            assert zero[1]*C2['material']['I_about_hinge_kg_m2'] <= tol['torque_abs_max_Nm_at_zero_torque']
        else:
            errors.append([percent(torque, want_t), percent(alpha, want_a)])
    t, a = np.max(errors, axis=0)
    print(f'C2 {dt*1000:g} ms  torque {t:.3g}%  acceleration {a:.3g}%  vertical {zero[0]:.3g} N m, {zero[1]:.3g} rad/s²')
    assert t <= tol['torque_percent_max'] and a <= tol['alpha_percent_max']


def test_hinge_limit_friction_release_and_restore():
    point = C2['reference']['points'][0]
    dt = C1['loading']['dtSweep_s'][0]
    held = plate(point, dt, frictionNm=2*point['torque_Nm'])
    held.tick()
    assert held.rigid.hinge(1)['angle'] == pytest.approx(0., abs=1e-14)
    w = plate(point, dt, upper=.2)
    w.tick()
    copy = plate(point, dt)
    copy.restore(w.snapshot())
    for _ in range(10):
        w.tick()
        copy.tick()
        assert w.snapshot() == copy.snapshot()
    assert w.rigid.hinge(1)['angle'] == pytest.approx(.2)
    assert np.linalg.norm(w.rigid.state(1)['position']) == pytest.approx(C2['geometry']['centreOfMass_mm_from_hinge'])
    w.rigid.remove_hinge(1)
    w.tick()
    assert w.rigid.state(1)['velocity'][2] == pytest.approx(-1000*G/w.rate_hz)


def test_two_body_hinge_shares_load():
    w = world()
    sphere(w, 1, position=[-2, 0, 0])
    sphere(w, 2, position=[2, 0, 0])
    w.rigid.add_hinge(1, 1, [0, 0, 0], [0, 1, 0], parent=2)
    w.rigid.load(1, forceN=[-1, 0, 0])
    w.tick()
    assert w.rigid.hinge(1)['forceN'][0] == pytest.approx(.5)
    for i in (1, 2):
        assert w.rigid.state(i)['velocity'][0] == pytest.approx(-500/w.rate_hz)
