"""R1, resident rigid bodies. Group C is frozen, including its decimal rounding and time-step sweeps."""
import json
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
