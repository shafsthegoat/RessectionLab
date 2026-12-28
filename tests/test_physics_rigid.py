"""R1, resident rigid bodies. Group C is frozen, including its decimal rounding and time-step sweeps."""
import json
import os
import re
import time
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
    scene = SimpleNamespace(properties={}, labels=np.ones((1, 1, 1), np.uint16), affine=np.eye(4),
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
        spin = np.dot(b['omega'], b['angularMomentumKgM2S'])
        spin0 = np.dot(initial['omega'], initial['angularMomentumKgM2S'])
        assert abs(spin/spin0-1) <= 1e-6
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
    w.rigid.add(2, 1., np.eye(3), [box([0, 2, 2])], motion='static')
    w.tick()
    assert w.rigid.state(1)['position'][0] == pytest.approx(-.1-(5000/w.rate_hz-2.))


def test_kinematic_driver_hits_dynamic_sphere():
    w = world()
    sphere(w, 1, motion='kinematic', position=[-4., 0., 0.])
    sphere(w, 2, restitution=1.)
    w.rigid.target(1, dict(position=[4., 0., 0.], quaternion=[0., 0., 0., 1.]))
    w.tick()
    assert w.rigid.state(2)['velocity'][0] == pytest.approx(16*w.rate_hz)
    assert w.rigid.state(2)['position'][0] == pytest.approx(12.)
    assert w.rigid.contacts()['impulses'][0]['external']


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


def block_scene(shape=(10, 20, 10), height=65):
    x, y, z = shape
    labels = np.zeros((x+4, y+4, height+z), np.uint16)
    labels[:, :, 0] = 1
    labels[2:-2, 2:-2, height:] = 2
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=.001, law='pia-clipped-v1',
                    piaCells=[], piaValues=np.empty((0, 64), np.int8), startEmptied=[], startCells=[], startMasks=[])
    return native.Scene(labels, np.eye(4), [dict(id=i, material='bone') for i in (1, 2)], [],
                        material, gravityRasMPerS2=[0, 0, -G])


def test_voxel_block_mass_inertia_fall_rest_and_support_removal():
    size = np.array([10, 20, 10])
    scene = block_scene(size)
    w = native.World(scene)
    cells = np.flatnonzero(scene.labels == 2)
    rho = 1800.
    w.rigid.make_body_from_cells(1, cells[::-1], {2: rho}, friction=.4)
    assert all(w.grid.owner(cell) == 1 for cell in cells)
    b = w.rigid.state(1)
    assert b['sourceCells'] == len(cells) and b['parts'] == 1
    mass = rho*1e-9*np.prod(size)
    inertia = mass/12*np.diag(np.sum(size**2)-size**2)
    mass_error = percent(b['mass'], mass)
    tensor_error = percent(b['inertia'], inertia)
    assert max(mass_error, tensor_error) < .1
    z0 = b['position'][2]
    for point in C1['reference']['points']:
        if point['s_mm'] >= z0-size[2]/2-.5:
            break
        while w.sim_seconds < point['t_s']:
            w.tick()
        b = w.rigid.state(1)
        assert percent(z0-b['position'][2], point['s_mm']) <= C1['tolerance']['s_percent_max']
        assert percent(-.001*b['velocity'][2], point['v_m_per_s']) <= C1['tolerance']['v_percent_max']
    copy = native.World(scene)
    copy.restore(w.snapshot())
    depth = 0.
    asleep_at = None
    for _ in range(10):
        w.tick()
        copy.tick()
        assert w.snapshot() == copy.snapshot()
        b = w.rigid.state(1)
        if b['asleep'] and asleep_at is None:
            asleep_at = w.sim_seconds
        depth = max(depth, w.rigid.contacts()['deepestMm'], .5+size[2]/2-b['position'][2])
    print(f'block  mass {mass_error:.3g}%  inertia {tensor_error:.3g}%  depth {depth:.3g} mm  sleep {asleep_at} s')
    assert depth <= C4['tolerance']['penetration_mm_max']
    assert b['asleep'] and not b['kineticJ']
    assert b['position'][2] == pytest.approx(.5+size[2]/2, abs=1e-8)
    floor = np.flatnonzero(scene.labels == 1)
    w.grid.clear_cells(floor, np.full(len(floor), np.iinfo(np.uint64).max, np.uint64))
    w.tick()
    assert w.rigid.state(1)['velocity'][2] < 0
    w.rigid.remove(1)
    assert all(w.grid.owner(cell) == 0 for cell in cells)


def test_partial_masks_and_mixed_density():
    scene = block_scene((1, 1, 1), height=3)
    w = native.World(scene)
    cell, = np.flatnonzero(scene.labels == 2)
    bottom = cell-3
    w.grid.clear(cell, (1 << 32)-1)   # positive-i half remains
    with pytest.raises(ValueError, match='density'):
        w.rigid.make_body_from_cells(1, [cell, bottom], {1: 1000.})
    assert w.grid.owner(cell) == w.grid.owner(bottom) == 0
    w.rigid.make_body_from_cells(1, [cell, bottom], {1: 1000., 2: 2000.})
    b = w.rigid.state(1)
    assert b['mass'] == pytest.approx(2e-6)
    np.testing.assert_allclose(b['position'], [2.125, 2., 1.5])
    with pytest.raises(ValueError, match='owned'):
        w.rigid.make_body_from_cells(2, [bottom], {1: 1000.})


def test_static_grid_subsample_sweep():
    scene = block_scene((1, 1, 1), height=10)
    w = native.World(scene)
    floor = np.flatnonzero(scene.labels == 1)
    # Only the bottom quarter of each floor cell remains.
    w.grid.clear_cells(floor, np.full(len(floor), 0xEEEEEEEEEEEEEEEE, np.uint64))
    cell, = np.flatnonzero(scene.labels == 2)
    w.rigid.make_body_from_cells(1, [cell], {2: 1800.}, velocity=[0, 0, -5000])
    w.tick()
    assert w.rigid.state(1)['position'][2] == pytest.approx(.25, abs=1e-8)
    assert w.rigid.contacts()['deepestMm'] <= C4['tolerance']['penetration_mm_max']


def test_drop_on_prepared_anatomy():
    from sandbox_start import SANDBOX_START
    from test_physics_grid import _start
    from scipy.ndimage import maximum_filter, minimum_filter

    engine, scene, _ = _start(SANDBOX_START)
    w = native.World(scene)
    for owner, cells in physics_world.moved_body_cells(engine).items():
        for cell in cells:
            w.grid.set_owner(cell, owner)
    labels = scene.labels
    # The prepared start's +k points up. Find a flat, retained, static patch on the upper envelope.
    up = scene.affine[:3, 2]
    np.testing.assert_allclose(up, -np.array(scene.gravityRasMPerS2)/G, atol=1e-10)
    assert 'gravity' not in w.soft.parameters   # the soft family reads World::gravity(), it holds no copy
    top = labels.shape[2]-1-np.argmax(labels[:, :, ::-1] != 0, axis=2)
    flat = (maximum_filter(top, size=3) == minimum_filter(top, size=3)) & (top < labels.shape[2]-1)
    full = np.iinfo(np.uint64).max
    for i, j in np.argwhere(flat):
        k = top[i, j]
        patch = w.grid.cells_with_material([i-1, j-1, k], [i+1, j+1, k])
        if len(patch) == 9 and np.all(w.grid.mask(patch) == full) and not any(w.grid.owner(c) for c in patch):
            break
    else:
        pytest.fail('no retained static landing patch on the prepared start')
    bone = [r['label'] for r in scene.label_table if r['material'] == 'bone']
    candidates = np.flatnonzero(np.isin(labels, bone))
    cell = next(c for c in candidates if not w.grid.owner(c) and w.grid.mask([c])[0] == full and c not in patch)
    centre = (scene.affine @ [i, j, k, 1])[:3]
    w.rigid.make_body_from_cells(1000, [cell], {int(labels.flat[cell]): 1800.}, position=centre+21*up, friction=.4)
    depth = 0.
    for _ in range(40):
        w.tick()
        b = w.rigid.state(1000)
        height = np.dot(b['position']-centre, up)
        depth = max(depth, w.rigid.contacts()['deepestMm'], 1-height)
        if b['asleep']:
            break
    print(f'prepared start  depth {depth:.3g} mm  height {height:.9g} mm  sleep {w.sim_seconds:g} s')
    assert depth <= C4['tolerance']['penetration_mm_max'] and b['asleep'] and not b['kineticJ']
    assert height == pytest.approx(1., abs=1e-8)


def test_tick_cost():
    # Paired whole-world medians, including the binding, with the same scene and no bodies as control.
    def batch_us(w, batch):
        start = time.perf_counter_ns()
        for _ in range(batch):
            w.tick()
        return (time.perf_counter_ns()-start)/(1000*batch)

    for count in [1, 10, 50, 2000]:
        if count == 2000:
            scene = block_scene(height=1)
            empty, w = native.World(scene), native.World(scene)
            w.rigid.make_body_from_cells(1, np.flatnonzero(scene.labels == 2), {2: 1800.})
        else:
            empty, w = world(), world()
            for i in range(count):
                sphere(w, i+1, position=[i*10., 0., 0.], velocity=[0., i+1., 0.])
        for _ in range(4):
            w.tick()
        assert w.rigid.state(1)['asleep'] == (count == 2000)
        batch = 100 if count in (1, 2000) else 5
        samples = np.array([(batch_us(empty, batch), batch_us(w, batch)) for _ in range(101)])
        baseline, total = np.median(samples, axis=0)
        delta = np.median(samples[:, 1]-samples[:, 0])
        print(f'timing  {count}  world {total:.3f} us  empty {baseline:.3f} us  paired delta {delta:.3f} us  '
              f'load {os.getloadavg()[0]:.2f}')


# --- S4: bounded work for wedged and resting voxel bodies ------------------------------------------------------------

_MATERIAL = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
             'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
             'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
             'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
_BONE = [{'id': 2, 'material': 'bone', 'densityKgPerM3': 1920.}, {'id': 4, 'material': 'bone', 'densityKgPerM3': 1920.}]


def _timed(world, ticks, before=None):
    pub = native.Publication()
    rows = []
    for k in range(ticks):
        if before:
            before(k)
        _, ms = world.tick_timed(pub, k + 1, False)
        pub.take()
        c = world.rigid.contacts()
        rows.append((ms.get('rigid', 0.), c['stalls'], world.rigid.work()['passMax'], c['deepestMm']))
    return rows


def test_a_voxel_bar_wedged_in_its_slot_costs_bounded_work_keeps_its_overlap_and_sleeps():
    """A 4 x 1 x 1 mm bone bar flush in a one-cell slot, twisted into both walls: position projections alternate
    between the walls (the case that took 36 to 48 s per tick after a detachment on the intact start). The work budget
    stops it where it stands: at most 128 re-scans per pass, no tick over 5 ms in the rigid family, the overlap no
    larger than the twist made it, and the bar sleeps."""
    labels = np.zeros((16, 16, 16), np.uint16)
    labels[:, :, :6] = 2
    labels[:, :7, 6:9] = 2
    labels[:, 8:, 6:9] = 2
    labels[6:10, 7, 6] = 4
    world = native.World(native.Scene(labels, np.eye(4), _BONE, [], _MATERIAL, None, [0., 0., -G]))
    cells = [int(np.ravel_multi_index((i, 7, 6), labels.shape)) for i in range(6, 10)]
    world.rigid.make_body_from_cells(7, cells, {4: 1920.}, None, [0., 0., 0.], 0., .5)
    start = time.perf_counter()
    rows = _timed(world, 40, lambda k: k < 2 and world.rigid.load(7, (0., 0., 0.), (1e-5, 0., 2e-5)))
    wall = time.perf_counter() - start
    ms = np.asarray([r[0] for r in rows])
    asleep = world.rigid.state(7)['asleep']
    print(f'[S4 wedge] rigid ms max {ms.max():.3f} p50 {np.median(ms):.3f}; stalls {[r[1] for r in rows[:4]]}; pass max '
          f'{max(r[2] for r in rows)}; deepest {max(r[3] for r in rows):.2e} mm; asleep {asleep}; wall {wall:.2f} s')
    assert sum(r[1] for r in rows) > 0           # the budget engaged: this is the wedged case
    assert max(r[2] for r in rows) <= 128 and ms.max() <= 5. and wall <= 10.
    assert max(r[3] for r in rows) <= 5e-3 and asleep


def test_ten_resting_bodies_cost_under_a_millisecond_while_material_is_cut_elsewhere():
    """Ten one-cell fragments dropped on a floor rest and sleep; afterwards cuts elsewhere in the grid (every tick a
    new edit) do not wake them or rebuild their support (only an edit inside a body's anatomy box re-checks it): the
    rigid family's p95 is at most 1 ms."""
    labels = np.zeros((32, 32, 16), np.uint16)
    labels[:, :, :6] = 2
    spots = [(4 + 3 * (n % 5), 6 + 4 * (n // 5)) for n in range(10)]
    for i, j in spots:
        labels[i, j, 8] = 4
    world = native.World(native.Scene(labels, np.eye(4), _BONE, [], _MATERIAL, None, [0., 0., -G]))
    for n, (i, j) in enumerate(spots):
        world.rigid.make_body_from_cells(100 + n, [int(np.ravel_multi_index((i, j, 8), labels.shape))], {4: 1920.},
                                         None, [0., 0., 0.], 0., .5)
    settle = _timed(world, 20)
    assert all(world.rigid.state(100 + n)['asleep'] for n in range(10))
    cuts = lambda k: world.grid.clear_solid({'kind': 'box', 'centre': [28., 2. + .5 * k, 3.], 'axes': np.eye(3).tolist(),
                                             'half': [.5, .25, .5]}, None)
    rows = _timed(world, 40, cuts)
    ms = np.asarray([r[0] for r in rows])
    print(f'[S4 resting] settle rigid ms max {max(r[0] for r in settle):.3f}; ten asleep, cutting elsewhere: rigid ms '
          f'p50 {np.median(ms):.4f} p95 {np.percentile(ms, 95):.4f} max {ms.max():.4f}')
    assert all(world.rigid.state(100 + n)['asleep'] for n in range(10))
    assert np.percentile(ms, 95) <= 1. and max(r[0] for r in settle) <= 5.


# P3b. Freeze before enabling letGo. SI except for distances, poses and the body-frame tensor.
def _probe(length=8., radius=1., form='probe-tip'):
    part = dict(a0=[0, 0, -length], b0=[0, 0, 0], a1=[0]*3, b1=[0]*3, radius=radius, role='working', form=form)
    return dict(id='probe', toolShape=dict(parts=[part], distalCount=1, profileId='probe', minAperture=0.,
                                           maxAperture=0., defaultAperture=0.))


def _drop_world(position=(5., 5., 100.), gravity=(0., 0., 0.), *, tip=True, floor=False, tool=None, rate=40):
    from test_physics_contact import DOWN, hands
    from test_physics_grasp import jaws
    labels = np.zeros((12, 12, 4), np.uint16)
    if floor:
        labels[:, :, 0:2] = 2
    scene = native.Scene(labels, np.eye(4), _BONE, [tool or _probe(), jaws()], _MATERIAL, None, list(gravity))
    initial = hands(right=('probe', position, DOWN if tip else [0., 0., 0., 1.]))
    return native.World(scene, initial, rate), scene, initial


def _let_go(w):
    w.set_goal(dict(kind='letGo', slot='right'))
    key, = w.rigid.instruments()
    assert not w.hands()[1]['instrument'] and not w.hands()[1]['inserted']
    return key, w.rigid.state(key)


@pytest.mark.parametrize('form,rho', [('probe-tip', 8000.), ('ultrasonic-handpiece', 4430.)])
def test_p3b_mass(form, rho):
    """rho V kg. Cylinder plus hemispheres at L/2+3r/8, and box Ixx=m(b²+c²)/12, kg mm². COM in mm. rtol 1e-9."""
    w, _, _ = _drop_world(tool=_probe(form=form))
    _, s = _let_go(w)
    c, h = np.pi*8*rho*1e-9, 4*np.pi/3*rho*1e-9
    transverse = c*(3+64)/12 + h*(.4-(3/8)**2+(4+3/8)**2)
    expected = np.diag([transverse, transverse, .5*c+.4*h])
    assert abs(s['mass']/(c+h)-1) <= 1e-9
    np.testing.assert_allclose(s['position'], [5, 5, 104], rtol=1e-9)
    np.testing.assert_allclose(s['inertia'], expected, rtol=1e-9)
    mass, centre, tensor = native.solid_mass_properties([box([1, 2, 3], [2, 3, 4])], [rho])
    assert mass == pytest.approx(48*rho*1e-9, rel=1e-9, abs=0.)
    np.testing.assert_allclose(centre, [2, 3, 4], rtol=1e-9)
    np.testing.assert_allclose(tensor, mass*np.diag([52, 40, 20])/12, rtol=1e-9)


@pytest.mark.parametrize('moving', [False, True])
def test_p3b_throw(moving):
    """COM finite difference in mm/s and log(dQ)/dt rad/s within 1%. x=x0+vt+gt²/2, v=v0+gt and L at .1 s within 1%."""
    from scipy.spatial.transform import Rotation
    from test_physics_contact import move
    for posture_z in (0, 90):
        rows = []
        for camera in (None, [80., 50., -32.]):
            gravity = np.array(posture([0, 0, posture_z], camera).gravityRasMPerS2)
            w, _, _ = _drop_world(gravity=gravity)
            w.tick()
            start = w.contact.hand('right')
            if moving:
                move(w, 'right', [12., 5., 100.], speed=10., q=[.99, 0., .14106736, 0.])
            w.tick()
            end = w.contact.hand('right')
            rot = lambda h: Rotation.from_quat(h['quaternion'])
            com = lambda h: rot(h).apply([0, 0, -4.])+h['position']
            key, s = _let_go(w)
            v = (com(end)-com(start))*w.rate_hz
            omega = (rot(end)*rot(start).inv()).as_rotvec()*w.rate_hz
            if moving:
                assert np.linalg.norm(omega) > 0 and np.linalg.norm(v) > 0
            np.testing.assert_allclose(s['omega'], omega, rtol=.01, atol=1e-10)
            np.testing.assert_allclose(s['velocity'], v, rtol=.01, atol=1e-10)
            for _ in range(4):
                w.tick()
            b = w.rigid.state(key)
            assert percent(np.subtract(b['position'], com(end)), .1*v+5*gravity) < 1
            assert percent(b['velocity'], v+100*gravity) < 1
            np.testing.assert_allclose(b['angularMomentumKgM2S'], s['angularMomentumKgM2S'], rtol=.01, atol=1e-14)
            pub = native.Publication()
            w.publish(pub, 1, True)
            rows.append([repr(r) for r in pub.take() if r['name'] == 'rigidBodies'])
        assert rows[0] and rows[0] == rows[1]


@pytest.mark.parametrize('speed', [.1, 1., 5.])
@pytest.mark.parametrize('tip', [False, True])
def test_p3b_impact(speed, tip):
    """Drop v²/(2g) m onto plane, bone grid or 2 mm coupon. No crossing, depth <=.1 mm, |KE'/KE-e²|<=.01, sleep."""
    for floor in ('plane', 'box', 'anatomy'):
        height = 500*speed**2/G
        z = 2.5 + (0 if tip else 8) + height
        w, _, _ = _drop_world([5, 5, z], [0., 0., -G], tip=tip, floor=floor == 'anatomy', rate=1000)
        if floor == 'box':
            w.rigid.add(7, 1., np.eye(3), [box([6, 6, 1])], position=[5, 5, .5], motion='static')
        if floor == 'plane':
            w.rigid.plane(7, [0, 0, 1.5], [0, 0, 1])
        key, initial = _let_go(w)
        max_depth, bounce = 0., None
        for _ in range(800):
            w.tick()
            s, report = w.rigid.state(key), w.rigid.contacts()
            max_depth = max(max_depth, 6.5-s['position'][2], report['deepestMm'])
            if report['impulses'] and bounce is None:
                bounce = s['kineticJ']/(.5*initial['mass']*speed**2)
            if s['asleep']:
                break
        print('P3b impact', speed, tip, floor, max_depth, bounce)
        assert max_depth <= .1 and bounce is not None and abs(bounce-0.**2) <= .01 and s['asleep']


def test_p3b_momentum_and_strike():
    """Free bodies conserve Σmv in kg m/s to 1%. Inelastic moving hand gives v_tip, feels −Δp/dt N within 1%."""
    from test_physics_contact import move
    w, _, _ = _drop_world(tool=_probe(length=0))
    key, s = _let_go(w)
    sphere(w, 7, position=[2, 5, 100], velocity=[100., 0., 0.], mass=s['mass'])
    w.tick()
    assert w.rigid.state(key)['velocity'][0] > 0
    assert percent(np.add(w.rigid.state(key)['momentumKgMS'], w.rigid.state(7)['momentumKgMS']),
                   [.1*s['mass'], 0, 0]) < 1
    w, _, _ = _drop_world(tool=_probe(length=0))
    sphere(w, 7, position=[7.1, 5, 100], mass=.02)
    w.tick()
    move(w, 'right', [10, 5, 100], speed=10.)
    w.tick()
    s = w.rigid.state(7)
    hand = w.contact.hand('right')
    assert s['velocity'][0] == pytest.approx((hand['position'][0]-5)*w.rate_hz, rel=.01)
    assert hand['rigidReactionN'][0] == pytest.approx(-s['momentumKgMS'][0]*w.rate_hz, rel=.01)
    assert hand['forceN'][0] == pytest.approx(-hand['rigidReactionN'][0], rel=.01)
    print('P3b strike', s['velocity'], hand['rigidReactionN'])


def test_p3b_squeeze():
    """A sphere trapped against x=8.1 mm stops a 1 mm tip at x=5.1 (1e-5 mm). 2 N/mm saturates at 10 N."""
    from test_physics_contact import move
    w, _, _ = _drop_world(tool=_probe(length=0))
    sphere(w, 7, position=[7.1, 5, 100], mass=.02)
    w.rigid.plane(8, [8.1, 5, 100], [-1, 0, 0])
    w.tick()
    move(w, 'right', [20, 5, 100], speed=10.)
    for _ in range(32):
        w.tick()
        h = w.contact.hand('right')
        assert h['position'][0] <= 5.1+1e-5
        assert abs(w.rigid.state(7)['position'][0]-7.1) <= 1e-5
        assert np.linalg.norm(h['forceN']) <= 10.+1e-10
    print('P3b squeeze', h['position'], h['forceN'], h['offsetMm'])
    assert h['limited'] and h['forceN'][0] == pytest.approx(10.)
    prior = w.snapshot()
    w.tick()
    digest = w.digest()
    w.restore(prior)
    w.tick()
    assert w.digest() == digest


def test_p3b_persistence():
    """Two tray changes and a region excursion preserve the id. Restore, pause and reset require byte equality, zero drift."""
    from test_physics_grasp import coupon, jaws, block, goal, CENTRE
    scene = coupon(_probe(), jaws(), gravity=[0., 0., -G])
    w = block(scene, tool='probe', p=CENTRE+[0, 0, 800])
    key, _ = _let_go(w)
    for slot in ('left', 'right'):
        goal(w, 'exchange', slot, instrument='pair')
    for dx in (9, 0):
        w.soft.declare('block', CENTRE+[dx, 0, 0], [4, 4, 4])
        w.tick()
        assert key in w.rigid.instruments()
    snap = w.snapshot()
    w.tick()
    end = w.digest()
    w.restore(snap)
    w.tick()
    assert w.digest() == end
    _, scene, initial = _drop_world(gravity=[0., 0., -G])
    r = native.Runner(scene, initial, 40., False)
    r.post(dict(command='setGoal', goal=dict(kind='letGo', slot='right')))
    r.step(2)
    r.post(dict(command='pause'))
    r.step(1)
    frozen = r.snapshot()
    assert r.step(40) == 0 and r.snapshot() == frozen
    r.post(dict(command='resume'))
    assert r.step(1) == 1
    check = native.World(scene, initial)
    check.restore(frozen)
    check.tick()
    assert r.digest() == check.digest()
    r.post(dict(command='pause'))
    r.post(dict(command='reset'))
    r.step(1)
    assert r.snapshot() == r.baseline()


def test_pick_up_released_shank_and_restore_while_carrying_it():
    from test_physics_contact import place, move
    from test_physics_grasp import goal
    w, _, _ = _drop_world(tool=_probe(radius=.4))
    key, _ = _let_go(w)
    goal(w, 'exchange', 'left', instrument='pair')
    place(w, 'left', [5, 5, 104])
    w.tick()
    goal(w, 'grasp', 'left')
    assert w.grasp.hand('left')['body'] == key
    move(w, 'left', [5, 5, 108])
    saved = w.snapshot()
    for _ in range(12):
        w.tick()
    end = w.digest()
    assert w.rigid.state(key)['position'][2] == pytest.approx(108.)
    w.restore(saved)
    for _ in range(12):
        w.tick()
    assert w.digest() == end
    goal(w, 'release', 'left')
    assert key in w.rigid.instruments()


def test_released_tool_still_excludes_liquid():
    from test_physics_fluid import displacement_pool, lower_capsule, cell_of
    w = displacement_pool()
    lower_capsule(w, 6.)
    cell = cell_of((12, 12, 18), 5, 5, 8)
    capacity = w.fluid.capacity(w, cell)
    w.set_goal(dict(kind='letGo', slot='left'))
    w.tick()
    assert w.rigid.instruments() and w.fluid.ledger()['residualQuanta'] == 0
    assert w.fluid.capacity(w, cell) == capacity < 1.


def test_release_at_a_stop_uses_blocked_pose_and_empty_hand_can_rearm():
    from test_physics_contact import move, place
    from test_physics_grasp import goal
    w, _, _ = _drop_world([5, 5, 3], floor=True)
    w.tick()
    move(w, 'right', [5, 5, 0], speed=15.)
    for _ in range(5):
        w.tick()
    p = w.contact.hand('right')
    w.tick()
    assert w.contact.hand('right')['stiff'] and np.linalg.norm(p['offsetMm']) > 0
    key, s = _let_go(w)
    assert np.linalg.norm(s['velocity']) < 1e-6
    assert goal(w, 'letGo')['outcomes'][-1]['reasonCode'] == 'EMPTY_HAND'
    assert goal(w, 'exchange', instrument='probe')['outcomes'][0]['status'] == 'accepted'
    place(w, 'right', [5, 5, 80])
    w.tick()
    w.set_goal(dict(kind='letGo', slot='right'))
    ids = set(w.rigid.instruments())
    assert key in ids and len(ids) == 2
    assert not np.any(w.rigid.state(next(iter(ids-{key})))['velocity'])


def test_released_two_part_mass_uses_full_parallel_axis_tensor():
    tool = _probe()
    p, = tool['toolShape']['parts']
    tool['toolShape']['parts'].append(dict(p, a0=[2., 1., -7.], b0=[2., 1., 1.]))
    w, _, _ = _drop_world(tool=tool)
    _, body = _let_go(w)
    c, h = np.pi*8*8e-6, 4*np.pi/3*8e-6
    m = c+h
    d = np.array([1., .5, .5])
    I = c*(3+64)/12 + h*(.4-(3/8)**2+(4+3/8)**2)
    tensor = np.diag([I, I, .5*c+.4*h])+m*(d@d*np.eye(3)-np.outer(d, d))
    np.testing.assert_allclose(body['inertia'], 2*tensor, rtol=1e-9)
    np.testing.assert_allclose(body['position'], [6., 4.5, 103.5], rtol=1e-9)


def test_let_go_queued_with_the_pointer_move_samples_its_actual_step():
    from test_physics_contact import move
    w, _, _ = _drop_world()
    w.tick()
    move(w, 'right', [8., 5., 100.], speed=10.)
    w.set_goal(dict(kind='letGo', slot='right'))
    w.tick()
    saved = w.snapshot()
    w.tick()
    key, = w.rigid.instruments()
    assert w.rigid.state(key)['velocity'][0] == pytest.approx(10.)
    after = w.digest()
    w.restore(saved)
    w.tick()
    assert w.digest() == after


def test_released_instrument_metadata_and_each_moving_pose_reach_the_keyed_stream():
    """The tip offset belongs to the assembly. A new moving pose is published every tick, independently of the hand."""
    from resectionlab import surgical_state_stream as stream
    from resectionlab.physics_episode import NativeFields

    world, scene, _ = _drop_world(gravity=(0., 0., -G))
    key, _ = _let_go(world)
    pub, fields = native.Publication(), NativeFields()
    for tick in range(1, 5):
        world.tick()
        world.publish(pub, tick, tick == 1)
        updates = {fields.take(row) for row in pub.take()}
        assert stream.RIGID_BODIES in updates and (stream.RELEASED_INSTRUMENTS in updates) == (tick == 1)
        keys, rows = fields.rows[stream.RELEASED_INSTRUMENTS]
        assert keys.tolist() == [key]
        index, aperture, *offset = rows[0]
        assert scene.tool_shape(scene.instruments[int(index)]['id'])['instrument'] == 'probe'
        assert aperture == 0.
        np.testing.assert_allclose(offset, [0., 0., -4.])
        keys, rows = fields.rows[stream.RIGID_BODIES]
        assert keys.tolist() == [key]
        assert rows[0, 2] == pytest.approx(104. - 500.*G*(tick/world.rate_hz)**2)


def test_p3b_missing_rigid_section_restores_the_original_law_even_after_a_new_snapshot():
    """An old empty world omitted rigid. It must still omit it and later write revision 4 on detachment."""
    import struct
    w = world()
    current = w.snapshot()
    start = current.index(b'families') + len(b'families') + 4
    assert b'rigid' in current and struct.unpack_from('<Q', current, start + 8) == (1,)
    # The family table is the last section, with just a count in the original empty world.
    old = current[:start] + struct.pack('<QQ', 8, 0)
    for _ in range(2):
        w.restore(old)
        assert w.snapshot() == old
        sphere(w, 7, position=[0, 0, 8], velocity=[1, 0, 0], mass=.02)
        assert b'rigid'+struct.pack('<I', 4) in w.snapshot()
        w.restore(current)
        assert w.snapshot() == current
        sphere(w, 7, position=[0, 0, 8], velocity=[1, 0, 0], mass=.02)
        section = w.snapshot().index(b'rigid') + len(b'rigid')
        version, size, law = struct.unpack_from('<IQI', w.snapshot(), section)
        assert (version, law) == (8, 1) and size > 4


def test_body_soft_law_is_declared_once_and_follows_restore():
    """Restoring either law must replace the current one, including before the first release."""
    w = world()
    assert w.rigid.body_soft_revision == 1
    plain = w.snapshot()
    with pytest.raises(ValueError, match='bodySoftRevision'):
        w.rigid.set_body_soft_revision(0)
    w.rigid.set_body_soft_revision(2)
    coupled = w.snapshot()
    assert plain != coupled
    for data, value in ((plain, 1), (coupled, 2)):
        w.restore(data)
        assert w.rigid.body_soft_revision == value and w.snapshot() == data
        w.tick()
        with pytest.raises(ValueError, match='bodySoftRevision'):
            w.rigid.set_body_soft_revision(1)


def test_rigid_seven_is_still_coupled_and_keeps_its_exact_archive():
    """Old 7 has no law tag. Restore on top of a new one-way world and preserve its bytes."""
    import struct
    w = world()
    old = bytearray(w.snapshot())
    outer = old.index(b'families') + len(b'families') + 4
    section = old.index(b'rigid') + len(b'rigid')
    for offset in (outer, section+4):
        length, = struct.unpack_from('<Q', old, offset)
        struct.pack_into('<Q', old, offset, length-4)
    struct.pack_into('<I', old, section, 7)
    del old[section+12:section+16]
    w.restore(bytes(old))
    assert w.rigid.body_soft_revision == 2 and w.snapshot() == old


def test_blocked_tool_stops_before_soft_rows_are_made():
    """Two tips. A backed sphere stops one at x=-.95 mm, leaving the other clear of the block."""
    from test_physics_contact import scene_of, hands, move
    tool = _probe(length=0.)
    parts = tool['toolShape']['parts']
    parts.append(dict(parts[0], a0=[0., 9., 0.], b0=[0., 9., 0.]))
    tool['toolShape']['distalCount'] = 2
    scene = scene_of((12, 12, 12), tools=[tool])
    w = native.World(scene, hands(right=('probe', (-1., 6., 6.))))
    sphere(w, 7, position=[1.05, -3., 6.], mass=.02)
    w.rigid.plane(8, [2.05, -3., 6.], [-1., 0., 0.])
    w.tick()
    move(w, 'right', (4., 6., 6.))
    for _ in range(8):
        w.tick()
        h = w.contact.hand('right')
        assert h['position'][0] == pytest.approx(-.95, abs=1e-5)
        assert np.linalg.norm(h['softForceN']) < 1e-10
        assert w.soft.report('brain')['maxDisplacementMm'] < 1e-9


@pytest.mark.parametrize('revision', [5, 6, 7])
def test_p3b_transitional_omitted_rigid_section_uses_recorded_revision(revision):
    """Contact 7 identifies Rigid 7. Earlier omitted starts need the terminal section's version."""
    import struct
    from test_physics_contact import bone_world
    w = bone_world()[0] if revision == 7 else world()
    if revision == 7:
        w.contact.set_parameters({'projectionRevision': 1})
    raw = bytearray(w.snapshot())
    length_at = raw.index(b'families') + len(b'families') + 4
    size, count = struct.unpack_from('<QQ', raw, length_at)
    if revision == 7:
        # Contact 7 predates the explicit recovery speed. Remove that
        # field from Contact 9, retaining both rigid-reaction vectors.
        offset = raw.index(b'contact') + len(b'contact')
        version, n = struct.unpack_from('<IQ', raw, offset)
        assert version == 9
        speed = offset + struct.calcsize('<IQBII4dq?5d')
        assert struct.unpack_from('<d', raw, speed) == (2.,)
        del raw[speed:speed+8]
        struct.pack_into('<IQ', raw, offset, 7, n-8)
        size -= 8
    section = raw.index(b'rigid')-8
    removed = 8+len(b'rigid')+12+struct.unpack_from('<Q', raw, section+8+len(b'rigid')+4)[0]
    del raw[section:section+removed]
    struct.pack_into('<QQ', raw, length_at, size-removed, count-1)
    w.restore(bytes(raw), omitted_rigid=revision if revision != 7 else 0)
    assert w.rigid.body_soft_revision == (2 if revision >= 6 else 1)
    assert w.snapshot() == raw
    sphere(w, 21, position=[0., 0., 80.])
    assert b'rigid'+struct.pack('<I', revision) in w.snapshot()


def test_release_anatomy_neighbours_preserve_every_impact_and_restore(monkeypatch):
    """Exact archive equality to the full pair scan on every tick, cold cache at impact."""
    monkeypatch.setenv("RESECTIONLAB_REFERENCE_PATHS", "rigid-instrument-pairs")
    a, _, _ = _drop_world([5., 5., 100.], [0., 0., -G], floor=True)
    monkeypatch.setenv("RESECTIONLAB_REFERENCE_PATHS", "")
    b, _, _ = _drop_world([5., 5., 100.], [0., 0., -G], floor=True)
    for w in (a, b):
        _let_go(w)
    for tick in range(20):
        a.tick()
        if tick in (3, 4, 5):
            b.restore(b.snapshot())
        b.tick()
        assert a.snapshot() == b.snapshot(), tick


@pytest.mark.parametrize('reference', ['rigid-instrument-pairs', 'rigid-fresh-cavity', 'rigid-hand-parts'])
def test_a_piece_pushed_about_a_ragged_cavity_moves_as_under_the_full_pair_scan(monkeypatch, reference):
    """A loose L-shaped piece under a moving probe: the same archive as the full scan on every tick, and after a restore."""
    from test_physics_contact import DOWN, hands, move
    labels = np.where(np.random.default_rng(3).random((16, 16, 10)) < .6, 2, 0).astype(np.uint16)
    labels[:, :, :2] = 2
    labels[5:11, 5:11, 3:] = 0
    piece = [(6, 7, 3), (7, 7, 3), (8, 7, 3), (8, 8, 3), (8, 8, 4)]
    for cell in piece:
        labels[cell] = 4
    worlds = []
    for paths in (reference, ''):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = native.World(native.Scene(labels, np.eye(4), _BONE, [_probe()], _MATERIAL, None, [0., 0., -G]),
                         hands(right=('probe', (6., 7., 8.), DOWN)))
        w.rigid.make_body_from_cells(7, [int(np.ravel_multi_index(c, labels.shape)) for c in piece], {4: 1920.},
                                     None, [0., 0., 0.], 0., .5)
        worlds.append(w)
    full, near = worlds
    start = full.rigid.state(7)['position']
    goals = {0: (6., 7., 4.5), 20: (9., 8., 4.), 60: (7., 9., 4.)}
    for tick in range(100):
        for w in worlds:
            if tick in goals:
                move(w, 'right', goals[tick])
            w.tick()
        assert full.snapshot() == near.snapshot(), tick
        a, b = full.rigid.work(), near.rigid.work()
        assert a['pairTests'] + a['culled'] == b['pairTests'] + b['culled'] and b['pairTests'] <= a['pairTests']
        if tick in (30, 31, 70):
            near.restore(near.snapshot())
    assert np.linalg.norm(np.subtract(full.rigid.state(7)['position'], start)) > .5


def test_two_large_pieces_pushed_together_move_as_with_every_box_compared(monkeypatch):
    """Two loose ragged bars of 120 to 160 boxes: one is driven into the other in a ragged bed, the same archive on every tick."""
    from test_physics_contact import DOWN, hands, move
    rng = np.random.default_rng(5)
    shape = (30, 20, 12)
    labels = np.where(rng.random(shape) < .5, 2, 0).astype(np.uint16)
    labels[:, :, :2] = 2
    labels[3:27, 4:16, 3:] = 0
    bars = [[(i, j, k) for i in range(8, 22) for j in range(at, at + 4) for k in (3, 4, 5) if rng.random() < .85] for at in (5, 10)]
    for bar in bars:
        for cell in bar:
            labels[cell] = 4
    worlds = []
    for paths in ('rigid-every-box', ''):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = native.World(native.Scene(labels, np.eye(4), _BONE, [_probe()], _MATERIAL, None, [0., 0., -G]),
                         hands(right=('probe', (12., 4., 8.), DOWN)))
        for id, bar in zip((7, 8), bars):
            w.rigid.make_body_from_cells(id, [int(np.ravel_multi_index(c, shape)) for c in bar], {4: 1920.}, None, [0., 0., 0.], 0., .5)
        worlds.append(w)
    every, runs = worlds
    start = [every.rigid.state(id)['position'] for id in (7, 8)]
    goals = {0: (12., 4., 4.3), 20: (13., 8., 4.3), 60: (18., 9., 4.3)}
    met = False
    for tick in range(100):
        for w in worlds:
            if tick in goals:
                move(w, 'right', goals[tick])
            w.tick()
        assert every.snapshot() == runs.snapshot(), tick
        a, b = every.rigid.work(), runs.rigid.work()
        assert (a['pairTests'], a['culled']) == (b['pairTests'], b['culled']), tick
        met |= any({c['a'], c['b']} == {7, 8} for c in every.rigid.contacts()['impulses'])
        if tick in (30, 70):
            runs.restore(runs.snapshot())
    assert met and min(np.linalg.norm(np.subtract(every.rigid.state(id)['position'], x)) for id, x in zip((7, 8), start)) > .3


def test_backed_body_blocks_the_blade_before_any_irreversible_cut():
    """The same stroke that cuts the coupon must leave it whole behind a stop 0.875 mm above it."""
    from test_physics_cutting import blade, coupon_scene, hands, move
    scene = coupon_scene(dict(cuttingToughnessNPerMm=.1, wedgeResistanceMPa=0.), tools=[blade()])
    for backed in (False, True):
        w = native.World(scene, hands(right=('blade', (5., 5., 3.))))
        if backed:
            sphere(w, 7, radius=.25, position=[5., 5., 2.375], mass=.02)
            w.rigid.plane(8, [5., 5., 2.125], [0., 0., 1.])
        w.tick()
        move(w, 'right', (5., 5., 1.), speed=10.)
        removed = 0
        for _ in range(12):
            w.tick()
            removed += w.cutting.hand('right')['removedSubSamples']
            if backed:
                assert w.contact.hand('right')['position'][2] >= 2.875-1e-6
        assert (removed > 0) == (not backed)
