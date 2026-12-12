"""Patch-centre rule of resectionlab.surgical_patch_centre on a generated host scene (no patient data)."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import surgical_patch_centre as rule


@pytest.fixture(scope='module')
def host():
    from resectionlab import surgical_host_rehearsal as rehearsal
    from tests.test_surgical_host_rehearsal import sphere_host
    _, scene, landmarks = rehearsal.build_host_rehearsal(sphere_host())
    return SimpleNamespace(scene=scene, landmarks=landmarks)


def test_the_landmark_comes_first(host):
    centre, source = rule.patch_centre(host.scene, host.landmarks)
    assert centre == [float(v) for v in host.landmarks['corticalContactRasMm']] and source == rule.LANDMARK


def test_without_the_landmark_the_centre_is_the_first_brain_cell_under_the_dura_flap(host):
    centre, source = rule.patch_centre(host.scene, {'corticalContactRasMm': None})
    assert source == rule.EXPOSED_FIELD
    flap = np.asarray(rule.flap_centre(host.scene))
    outward = np.asarray(host.scene.properties['hostRehearsalV1']['entry']['outwardRasUnit'])
    offset = flap - np.asarray(centre)
    depth = float(np.dot(offset, outward))
    assert np.allclose(offset, depth * outward, atol=1e-9) and 0. <= depth <= rule.REACH_MM
    assert abs(depth / rule.STEP_MM - round(depth / rule.STEP_MM)) < 1e-9
    index = np.rint(np.linalg.solve(host.scene.affine, np.r_[centre, 1.])[:3]).astype(int)
    assert int(host.scene.labels[tuple(index)]) in rule.brain_region_ids(host.scene)
    # On a curved cap the flap centroid can already lie in brain (depth 0); otherwise the step before is not brain.
    if depth > 0.:
        before = np.asarray(centre) + rule.STEP_MM * outward
        index = np.rint(np.linalg.solve(host.scene.affine, np.r_[before, 1.])[:3]).astype(int)
        assert int(host.scene.labels[tuple(index)]) not in rule.brain_region_ids(host.scene)
    # Started outside the brain (8 mm out along the axis, as a flap centroid over a flatter surface), the walk stops
    # at the first brain cell, no deeper.
    start = np.asarray(centre) + 8. * outward
    walked = np.asarray(rule.exposed_cortex(host.scene, start))
    step_back = walked + rule.STEP_MM * outward
    index = np.rint(np.linalg.solve(host.scene.affine, np.r_[step_back, 1.])[:3]).astype(int)
    assert int(host.scene.labels[tuple(index)]) not in rule.brain_region_ids(host.scene)
    assert 0. < float(np.dot(start - walked, outward)) <= 8.
    # The landmark and the exposed field agree to within a few cells on the generated head.
    assert np.linalg.norm(np.asarray(centre) - host.landmarks['corticalContactRasMm']) < 5.


def test_no_flap_or_no_axis_is_unknown_never_a_tool_pose(host):
    properties = dict(host.scene.properties)
    properties.pop('operativeExposureV1')
    assert rule.patch_centre(SimpleNamespace(properties=properties), None) == (None, None)
    assert rule.publication(SimpleNamespace(properties=properties))['status'] == 'UNKNOWN'
    host_record = dict(properties.get('hostRehearsalV1') or {}, entry={})
    no_axis = SimpleNamespace(properties={**host.scene.properties, 'hostRehearsalV1': host_record},
                              points=host.scene.points)
    assert rule.patch_centre(no_axis, {}) == (None, None)
    assert rule.publication(host.scene, host.landmarks) == {
        'status': 'declared-by-rule', 'centreRasMm': [float(v) for v in host.landmarks['corticalContactRasMm']],
        'source': rule.LANDMARK}


def test_static_lattice_is_needed_only_for_a_legacy_lattice_at_rest(host):
    from resectionlab.surgical_engine import SurgicalEngine
    engine = SurgicalEngine(host.scene)
    assert not rule.static_lattice_needed(engine)                       # untouched lattice: the option is not sent
    resting = engine.clone()
    resting.state['deformation'] = {'7': [0., 0., .1]}
    resting.state['deformationModel']['velocities'] = {'7': [0., 0., 0.], '8': [0., 0., 0.]}
    assert rule.static_lattice_needed(resting)
    moving = resting.clone()
    moving.state['deformationModel']['velocities']['8'] = [0., 1e-9, 0.]
    assert not rule.static_lattice_needed(moving)                       # moving: refused as before, never carried
    held = resting.clone()
    held.state['holds'] = {'left': {'cells': [7]}}
    assert not rule.static_lattice_needed(held)
    published = rule.publication(host.scene, host.landmarks, engine=resting)
    assert published['staticLattice'] == 'needed' and published['source'] == rule.LANDMARK
    assert rule.publication(host.scene, host.landmarks, engine=engine)['staticLattice'] == 'not-needed'


def test_registered_site_uses_the_outer_supported_surface_and_reports_unknown_without_pia(host):
    lower = np.array([[-2., -1., -.4], [2., -1., -.4], [0., 2., -.4]])
    upper = lower + [0., 0., 1.6]
    triangles = np.array([lower, upper])
    outward = np.array([0., 0., 1.])
    assert rule._ray_surface(np.zeros(3), outward, triangles, [True, False]) is None
    site, normal = rule._ray_surface(np.zeros(3), outward, triangles, [True, True])
    assert site == pytest.approx([0., 0., 1.2])
    assert normal == pytest.approx(outward)
    marks = {**host.landmarks, 'patchSiteRule': 'registered-pia-v1'}
    assert rule.publication(host.scene, marks)['status'] == 'UNKNOWN'
