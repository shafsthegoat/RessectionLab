"""Opening by declared rule (scripts/plan_opening_by_rule.py) on the generated layered head (no patient data)."""
from __future__ import annotations

import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'scripts')]

import plan_opening_by_rule as rule  # noqa: E402
from resectionlab import surgical_host_rehearsal as host  # noqa: E402
from tests.test_surgical_host_rehearsal import sphere_host  # noqa: E402


@pytest.fixture(scope='module')
def case():
    study = sphere_host()
    return study, host.host_roles(study)[0]


def test_the_first_axis_is_over_the_nearest_convexity_cortex(case):
    study, roles = case
    axis = rule.corridor_axes(study, roles)[0]
    normal = rule.calvarial_normal(study, roles, axis)
    assert axis[2] > .9 and normal[2] > .9


def test_a_second_corridor_keeps_the_declared_separation_and_is_ordered_by_length(case):
    study, roles = case
    first = rule.corridor_axes(study, roles)[0]
    axes = rule.corridor_axes(study, roles, first, 30.)
    assert len(axes) > 10
    assert all(math.degrees(math.acos(min(1., float(np.dot(a, first))))) >= 30. - 1e-9 for a in axes)
    assert all(a[2] >= rule.MINIMUM_SUPERIOR for a in axes)


def test_radius_is_the_projected_lesion_extent_plus_the_margin(case):
    study, roles = case
    axis = np.array([0., 0., 1.])
    extent = rule.projected_radius(study, roles, axis)
    assert 8. < extent < 11.                             # 90th percentile of an 11 mm lesion's in-plane distances


def test_tilts_are_exact_angles_about_the_axis():
    axis = rule.unit([.2, -.3, .9])
    for tilt in (3., 6., 9.):
        for bearing in range(0, 360, 45):
            tilted = rule.tilted(axis, tilt, bearing)
            assert math.degrees(math.acos(float(np.dot(tilted, axis)))) == pytest.approx(tilt)


def test_the_radius_ladder_starts_at_the_projected_extent_and_steps_to_the_floor():
    assert rule.radius_ladder(24.31, 5., 18., 30., 2.) == [29.3, 27.3, 25.3, 23.3, 21.3, 19.3, 18.]
    assert rule.radius_ladder(40., 5., 18., 30., 2.)[0] == 30.
    assert rule.radius_ladder(5., 5., 18., 30., 2.) == [18.]
    assert rule.radius_ladder(24.31, 5., 18., 30., 0.) == [29.3]


def test_working_rules_read_physical_dimensions_and_source_frame(case):
    study, roles = case
    affine = np.asarray(study.affine).copy()
    affine[0] *= 1.3
    affine[2] *= .9
    ellipsoid = replace(study, affine=affine)
    axis = np.array([0., 0., 1.])
    assert rule.projected_radius(ellipsoid, roles, axis) > rule.projected_radius(study, roles, axis)
    normal = rule.calvarial_normal(ellipsoid, roles, axis)
    lps = replace(ellipsoid, affine=np.diag([-1., -1., 1., 1.]) @ affine, frame='LPS+')
    assert np.allclose(normal, rule.calvarial_normal(lps, roles, axis))
    ports = rule.pilot_bearings(ellipsoid, roles, normal, radius=20.)
    assert ports and all(thickness > 0. for _, thickness, _ in ports)


def test_a_generated_head_builds_anatomy_checked_opening(case):
    study, roles = case
    axis = rule.corridor_axes(study, roles)[0]
    radius = rule.radius_ladder(rule.projected_radius(study, roles, axis), 5., 18., 30., 2.)[0]
    failures = []
    for _, _, pilot in rule.pilot_bearings(study, roles, axis, radius):
        try:
            (_, scene, marks), count = rule.evaluate(study, axis, radius, pilot)
            break
        except ValueError as error:
            failures.append(str(error))
    else:
        pytest.fail(f'No feasible generated opening: {failures}')
    assert marks['boneRadiusMm'] == radius and count > 100
    assert scene.properties['operativeExposureV1']['bodies']['bone']['portCells']


def test_pilot_independent_refusal_skips_redundant_pilot_bearings(case, tmp_path, monkeypatch):
    study, _ = case
    host_path = tmp_path / 'host.ressectionlab'
    from resectionlab.imaging import save_case
    save_case(study, host_path)

    assert rule.is_pilot_independent_refusal('EXPOSURE_HINGE_OR_SEAM_MISSING_dura')
    assert rule.is_pilot_independent_refusal('HOST_REHEARSAL_GRIP_WITHOUT_TISSUE')
    assert not rule.is_pilot_independent_refusal('OPENING_BY_RULE_NO_AUTHORED_KERF_COURSE: foo')
    assert not rule.is_pilot_independent_refusal('HOST_REHEARSAL_PILOT_WITHOUT_BONE')

    calls = []

    def fake_evaluate(host_arg, axis, radius, pilot):
        calls.append((radius, pilot))
        if len(calls) == 1:
            raise ValueError('EXPOSURE_HINGE_OR_SEAM_MISSING_dura')
        raise ValueError('OPENING_BY_RULE_NO_AUTHORED_KERF_COURSE: test')

    monkeypatch.setattr(rule, 'evaluate', fake_evaluate)
    monkeypatch.setattr(rule, 'radius_ladder', lambda *a, **kw: [30.])
    monkeypatch.setattr(sys, 'argv', [
        'plan_opening_by_rule.py', str(host_path), str(tmp_path / 'out'),
        '--tilts', '3', '--bearings', '1', '--corridors', '1',
    ])
    with pytest.raises(SystemExit, match='OPENING_BY_RULE_NO_FEASIBLE_KERF'):
        rule.main()
    # First axis failed with EXPOSURE_* -> tried once instead of 8 times; normal and tilt=3 failed with kerf -> tried 8 each.
    assert len(calls) == 1 + 8 + 8


def test_nearby_axes_includes_calvarial_normal_beyond_default_tilt():
    nominal = rule.unit([0., 0., 1.])
    normal = rule.tilted(nominal, 21., 0.)
    axes = list(rule.nearby_axes(nominal, normal, (3., 6., 9.), 8))
    assert np.allclose(axes[0][0], nominal)
    assert np.allclose(axes[1][0], normal)
    assert axes[1][1] == pytest.approx(21.)
