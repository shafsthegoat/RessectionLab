"""Opening by declared rule (scripts/plan_opening_by_rule.py) on the generated layered head (no patient data)."""
from __future__ import annotations

import math
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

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
            (_, scene, marks), count, _ = rule.evaluate(study, axis, radius, pilot)
            break
        except ValueError as error:
            failures.append(str(error))
    else:
        pytest.fail(f'No feasible generated opening: {failures}')
    assert marks['boneRadiusMm'] == radius and count > 100
    assert scene.properties['operativeExposureV1']['bodies']['bone']['portCells']


def test_assumed_opening_checks_cancellation_between_refused_folds(case, monkeypatch):
    from resectionlab import surgical_operative_exposure

    study, roles = case
    axis = rule.corridor_axes(study, roles)[0]
    attempts = []
    monkeypatch.setattr(surgical_operative_exposure, 'prepared_corridor_blocker',
                        lambda *args, **kwargs: 'OUTSIDE_DURAL_FOOTPRINT')

    def cancel():
        if attempts:
            raise InterruptedError('cancelled')

    with pytest.raises(InterruptedError, match='cancelled'):
        rule.evaluate_prepared(study, axis, 22., dural_margin_mm=7.,
                               rule_meta={}, attempts=attempts, check=cancel)
    assert len(attempts) == 1 and attempts[0]['status'] == 'refused'


def test_a_refused_extended_fold_retries_the_same_bone_and_dural_window(monkeypatch):
    calls = []
    accepted = object()

    def build(*args, bone_radius_mm, dural_margin_mm, prepared_exposure, prepared_validator, **kwargs):
        calls.append((bone_radius_mm, dural_margin_mm, prepared_exposure, prepared_validator))
        if prepared_exposure.get('workingField'):
            raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: scalp overlaps stationary scalp')
        return accepted

    monkeypatch.setattr(host, 'build_host_rehearsal', build)
    result = rule.evaluate_prepared(None, np.array([0., 0., 1.]), 22., dural_margin_mm=7.,
                                    rule_meta={}, working_field=True)
    assert result is accepted
    assert [row[:2] for row in calls] == [(22., 7.), (22., 7.)]
    assert all(row[2]['requireClearCorridor'] for row in calls)
    assert calls[0][3] is calls[1][3]


def test_an_extended_fold_outside_the_grid_gets_more_room_without_changing_the_window(monkeypatch):
    calls = []
    accepted = object()

    def build(*_, half_width_mm, bone_radius_mm, dural_margin_mm, prepared_exposure, **_options):
        calls.append((half_width_mm, bone_radius_mm, dural_margin_mm))
        assert prepared_exposure['workingField'] and prepared_exposure['requireClearCorridor']
        if len(calls) == 1:
            raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: moved scalp outside grid')
        return accepted

    monkeypatch.setattr(host, 'build_host_rehearsal', build)
    result = rule.evaluate_prepared(None, np.array([0., 0., 1.]), 22., dural_margin_mm=7.,
                                    rule_meta={}, working_field=True)
    assert result is accepted
    assert calls == [(75., 22., 7.), (86., 22., 7.)]


def test_the_smaller_proposal_retains_the_refused_requested_size(case, tmp_path, monkeypatch):
    from argparse import Namespace
    from resectionlab import imaging

    study, _ = case
    monkeypatch.setattr(imaging, 'load_case', lambda _: study)
    monkeypatch.setattr(rule, 'write_opening', lambda *_: None)
    radii = []

    def assess(_, _axis, row, **options):
        radii.append(row['boneRadiusMm'])
        if options.get('working_field'):
            row.update(status='refused', reason='PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE')
            return None
        row['status'] = 'feasible'
        return object()

    monkeypatch.setattr(rule, 'assess_prepared_candidate', assess)
    args = Namespace(host=tmp_path/'host.ressectionlab', directory=tmp_path/'opening', margin_mm=5.,
                     radius_range=(18., 30.), separation_deg=0., first=None, tilts=(3.,),
                     bearings=1, radius_step=2., corridors=1, budget_seconds=900.,
                     prepared_exposure=True, dural_margin_mm=7., candidate_rule=None)
    candidate = {'hostCaseHash': study.semantic_hash, 'chosen': {
        'outwardRasUnit': [0., 0., 1.], 'boneRadiusMm': 24., 'projectedExtentMm': 26.,
    }}
    result = rule.plan_opening(args, candidate=candidate, working_field=True, log=lambda *_: None)
    assert radii == [30., 24.]
    assert result['chosen']['requestedBoneRadiusMm'] == 30.


@pytest.mark.parametrize('blocker,retry', [
    ('PREPARED_CORRIDOR_BLOCKED: REFLECTED_OR_PARKED:Scalp skin', True),
    ('PREPARED_CORRIDOR_BLOCKED: REFLECTED_OR_PARKED:Dura (assumed)', False),
])
def test_opening_retries_scalp_only_when_moved_scalp_blocks_the_corridor(monkeypatch, blocker, retry):
    from resectionlab.surgical_exposure_geometry import MAX_ANGLE

    calls = []
    result = object()

    def build(*args, prepared_exposure, prepared_attempts, prepared_validator, **kwargs):
        calls.append(prepared_exposure)
        assert prepared_exposure['requireClearCorridor'] and callable(prepared_validator)
        if len(calls) == 1:
            prepared_attempts.append({'status': 'refused', 'reason': blocker})
            raise ValueError(blocker)
        return result

    monkeypatch.setattr(host, 'build_host_rehearsal', build)
    args = (None, np.array([0., 0., 1.]), 22.)
    options = dict(dural_margin_mm=7., rule_meta={}, retry_scalp=True)
    if retry:
        assert rule.evaluate_prepared(*args, **options) is result
        assert calls == [calls[0], {**calls[0], 'scalpAngleRad': MAX_ANGLE}]
        assert 'scalpAngleRad' not in calls[0]
    else:
        with pytest.raises(ValueError, match='PREPARED_CORRIDOR_BLOCKED'):
            rule.evaluate_prepared(*args, **options)
        assert len(calls) == 1


def test_pilot_independent_refusal_skips_redundant_pilot_bearings(case, tmp_path, monkeypatch, capsys):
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
    with pytest.raises(SystemExit) as stopped:
        rule.main()
    assert stopped.value.code == 2
    assert 'OPENING_BY_RULE_NO_FEASIBLE_KERF' in capsys.readouterr().err
    # First axis failed with EXPOSURE_* -> tried once instead of 8 times; normal and tilt=3 failed with kerf -> tried 8 each.
    assert len(calls) == 1 + 8 + 8


def test_nearby_axes_includes_calvarial_normal_beyond_default_tilt():
    nominal = rule.unit([0., 0., 1.])
    normal = rule.tilted(nominal, 21., 0.)
    axes = list(rule.nearby_axes(nominal, normal, (3., 6., 9.), 8))
    assert np.allclose(axes[0][0], nominal)
    assert np.allclose(axes[1][0], normal)
    assert axes[1][1] == pytest.approx(21.)


def test_prepared_reach_uses_the_saved_footprint_and_working_site(monkeypatch):
    from resectionlab import imaging
    from resectionlab.surgical_operative_exposure import encode_runs

    volume = np.zeros((8, 8, 8), bool)
    volume[4, 4, 1] = volume[5, 5, 1] = volume[1, 1, 1] = True
    proposed = {'entry': [3., 3., 6.]}
    exposure = {'plannedOpening': {'entryRasMm': proposed['entry'], 'boneRadiusMm': 18., 'duralMarginMm': 7.},
                'duralOpening': {'centerRasMm': [4., 4., 5.], 'radiusMm': 11.,
                                 'columnRuns': encode_runs({i * 8 + j for i in range(3, 6) for j in range(3, 6)})}}
    source = SimpleNamespace(frame='RAS+', affine=np.eye(4), mri=volume,
                             metadata={'surgical_properties': {'preparedExposureV1': exposure}})
    monkeypatch.setattr(imaging, 'load_case', lambda _: source)
    monkeypatch.setattr(host, 'host_roles', lambda _: ({'tumour_rim': volume}, {}, {}))
    result = rule.prepared_corridor(
        source, 'prepared', {'standOff': {'posedPiaRasMm': [4., 4., 2.], 'cusaStandoffRasMm': [4., 4., 4.]}},
        {'tried': [{'status': 'refused', 'reason': 'PREPARED_CORRIDOR_BLOCKED: OUTSIDE_DURAL_FOOTPRINT'}],
         'chosen': {'requestedBoneRadiusMm': 24.}},
        proposed,
    )
    assert result['boneDiameterMm'] == 36 and result['duralDiameterMm'] == 22
    assert result['requestedWindow'] == {'boneDiameterMm': 48., 'duralDiameterMm': 34.}
    assert result['entry'] == [4., 4., 6.] and result['workingSite'] == [4., 4., 2.]
    assert result['depthMm'] == 5 and result['straightReachPercent'] == pytest.approx(100. / 3.)
    assert result['nearestVesselMm'] is None
    assert 'The instrument did not fit through the opening in the dura.' in result['reasons']
    blocked = rule.prepared_corridor(
        source, 'prepared', {'standOff': {'posedPiaRasMm': [4., 4., 2.], 'cusaStandoffRasMm': [4., 4., 4.],
                                          'cusaStandoffPlannedOnly': True},
                             'workingField': {'cusaAccess': 'view-only'}}, {}, proposed)
    assert blocked['workingField']['cusaAccess'] == 'view-only'
    assert blocked['straightReachPercent'] == result['straightReachPercent']
    assert 'Both hands remain withdrawn' in blocked['reasons'][0]
    assert not any('was positioned' in reason for reason in blocked['reasons'])
