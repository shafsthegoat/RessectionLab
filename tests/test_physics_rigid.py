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
