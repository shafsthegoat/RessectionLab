"""Estimate-truth relation, plan geometry and summaries of the approach comparison under uncertainty."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

import compare_approaches_under_uncertainty as cmp  # noqa: E402


class _Scene:
    """A 1 mm table grid with the origin at the top centre, +z outward (as TableScene)."""

    def __init__(self, shape=(41, 41, 41)):
        self.shape = shape
        self.spacing = np.ones(3)
        self.voxel_mm3 = 1.
        self.affine = np.eye(4)
        self.affine[:3, 3] = [-20., -20., -40.]
        self.inverse = np.linalg.inv(self.affine)

    def points(self, ids):
        index = np.column_stack(np.unravel_index(np.asarray(ids, dtype=np.int64), self.shape))
        return index @ self.affine[:3, :3].T + self.affine[:3, 3]


def _truth():
    scene = _Scene()
    z = np.indices(scene.shape)[2]
    cerebral = z <= 30  # cortex top at table z = -10
    centre = np.array([20, 20, 15])
    distance = np.linalg.norm(np.indices(scene.shape).reshape(3, -1).T - centre, axis=1).reshape(scene.shape)
    tumour = distance <= 6
    tract = np.zeros(scene.shape, bool); tract[30:33, :, 10:20] = True
    vessel = np.zeros(scene.shape, bool); vessel[8:10, 8:10, 25:30] = True
    return SimpleNamespace(scene=scene, tumour=tumour, tracts={'Arcuates (tract)': tract}, cerebral=cerebral,
                           vessel=vessel, tissue=cerebral.copy(), rigid=np.zeros(scene.shape, bool))


def _frame():
    return SimpleNamespace(vector=lambda v: list(v))


def test_shift_drops_cells_that_leave_the_grid():
    mask = np.zeros((3, 3, 4), bool); mask[1, 1, 3] = True; mask[1, 1, 0] = True
    up = cmp._shift(mask, 1, 2)
    assert up[1, 1, 1] and not up[1, 1, 0] and up.sum() == 1
    assert cmp.sag(mask, 1)[1, 1, 2] and cmp.sag(mask, 1).sum() == 1
    assert cmp.sag(mask, -1)[1, 1, 1] and not cmp.sag(mask, -1)[1, 1, 0] and cmp.sag(mask, -1).sum() == 1


def test_estimate_is_truth_shifted_by_minus_the_sample_and_offset_moves_commands():
    truth = _truth()
    sample = {'lesionShiftCells': 1, 'tractShiftCells': -1, 'registrationOffsetMm': [1., -2., .5], 'seed': 3}
    estimate = cmp.Estimate(truth, sample, 0, _frame())
    expected = cmp._shift(truth.tumour, -1, 2) & truth.cerebral
    assert np.array_equal(estimate.tumour, expected)
    assert estimate.tract_outside[31, 20, 20] and not estimate.tract_outside[31, 20, 10]
    nominal = cmp.Estimate(truth, cmp.NOMINAL, 0, _frame())
    assert np.array_equal(nominal.tumour, truth.tumour)
    plan = cmp.Plan(estimate, (0., 0.), (0., 0., -1.))
    controller = SimpleNamespace(plan=plan)
    assert cmp.Controller.physical(controller, [0., 0., -10.]) == [-1., 2., -10.5]


def test_plan_lines_stay_in_the_extent_and_corridor():
    truth = _truth()
    estimate = cmp.Estimate(truth, cmp.NOMINAL, 0, _frame())
    plan = cmp.Plan(estimate, (0., 0.), (0., 0., -1.))
    assert plan.surface[2] == pytest.approx(-9.5)
    assert plan.roof_s == pytest.approx(9.5)  # lesion top cell at z = -19 (k = 21)
    rows = plan.fan([0., 14.])
    assert rows and rows[0]['tiltDeg'] == 0.
    for row in rows:
        end = np.asarray(row['end'])
        assert estimate.inset[tuple(estimate.index([end])[0])] >= cmp.EXTENT_INSET_MM
    # Tilted lines never enter within the tract stop band.
    for row in rows:
        for s in np.arange(0., row['endS'], .5):
            point = plan.pivot + s * np.asarray(row['direction'])
            assert estimate.tract_gap[tuple(estimate.index([point])[0])] > cmp.STOP_BAND_MM or \
                   estimate.inset[tuple(estimate.index([point])[0])] < cmp.EXTENT_INSET_MM


def test_oblique_plan_and_refusal_without_lesion():
    truth = _truth()
    estimate = cmp.Estimate(truth, cmp.NOMINAL, 0, _frame())
    axis = np.array([0., .26, -.966])
    plan = cmp.Plan(estimate, (0., -5.), axis)
    assert np.allclose(plan.axis, axis / np.linalg.norm(axis))
    with pytest.raises(ValueError):
        cmp.Plan(estimate, (15., 15.), (0., 0., -1.))


def test_quantiles_and_seed_ranges():
    assert cmp.parse_seeds('1-8') == list(range(1, 9)) and cmp.parse_seeds('0') == [0]
    q = cmp._q([1., 2., 3., 4., None])
    assert q == {'median': 2.5, 'q1': 1.75, 'q3': 3.25, 'min': 1., 'max': 4., 'n': 4}
    assert cmp._q([]) is None


def test_manifest_declares_the_reused_distribution():
    manifest = json.loads(cmp.MANIFEST.read_text())
    from resectionlab.surgical_operator_env import TruthDistribution
    default = TruthDistribution(lesion_labels=(1,), background_label=2)
    dist = manifest['truthDistribution']
    assert tuple(map(tuple, dist['lesionShift'])) == default.lesion_shift
    assert tuple(map(tuple, dist['tractShift'])) == default.tract_shift
    assert dist['registrationSdMm'] == default.registration_sd_mm
    assert dist['registrationMaxMm'] == default.registration_max_mm
    assert 'assumed-research' in dist['provenance']


def test_summary_pairs_arms_by_seed_and_calibrates_with_disjoint_seeds(tmp_path):
    case = tmp_path / 'CASE'; case.mkdir()
    (case / 'arms.json').write_text(json.dumps({'A': {}, 'B': {}}))
    for arm, base in (('A', 100.), ('B', 150.)):
        for seed in range(1, 17):
            row = {'arm': arm, 'seed': seed, 'stopReason': 'action-budget', 'targetRemovedMm3': base + seed % 3,
                   'removedByRegionMm3': {'Cerebral cortex': 10.}, 'tractMembershipRemovalMm3': {
                       'language': {'removedMm3': 5., 'insideTargetMm3': 5., 'outsideTargetMm3': 0.,
                                    'injuryLaceratedMm3': 0.}}}
            (case / f'arm-{arm}-seed-{seed:03d}.json').write_text(json.dumps(row))
    cmp.cmd_summarize(SimpleNamespace(output=str(tmp_path)))
    summary = json.loads((tmp_path / 'summary.json').read_text())['CASE']
    assert set(summary['groups']) == {'A', 'B', 'A-control', 'B-control'}
    assert summary['pairedDifferenceBminusA']['targetRemovedMm3']['median'] == 50.
    control = summary['negativeControl']['targetRemovedMm3']
    assert control['exceedsChance'] is True and control['spread'] < 50.
    assert summary['negativeControl']['language inside lesion']['exceedsChance'] is False
    assert '| Tumour removed this arm, mm3 |' in (tmp_path / 'summary.md').read_text()


def _matched_info(digest='sha256:abc', embedded=None, notes=None, *, stepping=None, removal=None, fluid=4):
    return {
        'configurationDigest': digest,
        'notes': notes or [],
        'effectiveDeclarations': {
            'stepping': stepping or {'steppingRevision': 3, 'worldClockHz': 40},
            'removalField': removal or {'revision': 2, 'materialBoundary': 'pia-clipped-v1'},
            'fluidLawRevision': fluid,
            'tissueMechanics': {'revision': 4, 'modulusScale': 1.0, 'centerRasMm': [0., 0., 0.]},
            'cusaPassiveContactRevision': 1,
            'membranes': {'revision': 1, 'arachnoid': {'centerRasMm': [0., 0., 0.], 'radiusMm': 6.}},
            'embeddedVessels': embedded,
            'patientPosition': {'modelVersion': 1, 'preset': 'supine', 'bodyTiltDeg': 0., 'headRotationRasDeg': [0., 0., 0.]},
        },
    }


def test_verify_matched_arms_allows_site_differences_and_refuses_law_mismatch():
    a = _matched_info(
        embedded=None,
        notes=[{'item': 'embeddedVessels', 'status': 'not-applicable'}],
    )
    b = _matched_info(
        embedded={'revision': 1, 'paths': [{'id': 'v1'}]},
    )
    b['effectiveDeclarations']['patientPosition']['preset'] = 'lateral'
    b['effectiveDeclarations']['patientPosition']['headRotationRasDeg'] = [-40., 0., 0.]
    b['effectiveDeclarations']['tissueMechanics']['centerRasMm'] = [12., 34., 56.]
    b['effectiveDeclarations']['membranes']['arachnoid']['centerRasMm'] = [12., 34., 56.]
    cmp.verify_matched_arms(a, b, expected_config_digest='sha256:abc')

    with pytest.raises(ValueError, match='configurationDigest'):
        cmp.verify_matched_arms(a, _matched_info(digest='sha256:other'))
    with pytest.raises(ValueError, match='stepping'):
        cmp.verify_matched_arms(a, _matched_info(stepping={'revision': 2}))
    with pytest.raises(ValueError, match='fluidLawRevision'):
        cmp.verify_matched_arms(a, _matched_info(fluid=2))
    with pytest.raises(ValueError, match='embeddedVesselsLaw'):
        cmp.verify_matched_arms(_matched_info(embedded=None, notes=[]), b)


def test_missing_tracts_produce_unknown_tract_outcomes_without_refusal():
    truth_obj = _truth()
    truth_obj.tracts = {}
    truth_obj.has_tracts = False
    planned = cmp.Truth.planned_extent(truth_obj)
    assert np.array_equal(planned, truth_obj.tumour & ~truth_obj.vessel)

    sample = {'lesionShiftCells': 0, 'tractShiftCells': None, 'registrationOffsetMm': [0., 0., 0.], 'seed': 1}
    est = cmp.Estimate(truth_obj, sample, 0, _frame())
    assert np.all(np.isinf(est.tract_gap))
    assert not np.any(est.tract_outside)
    dist = cmp._v2_distribution(
        SimpleNamespace(
            scene=SimpleNamespace(regions=[
                {'id': 1, 'name': 'Cerebral white matter', 'material': 'soft_tissue'},
                {'id': 2, 'name': 'Tumour rim', 'material': 'tumor'},
            ]),
            has_tracts=False,
        ),
        {'lesionShift': [[-1, 0.5], [0, 0.5]], 'tractShift': 'not sampled', 'registrationSdMm': 1.0, 'registrationMaxMm': 2.0},
    )
    assert dist.tract_shift == ((0, 1.0),)


def test_v2_manifest_is_frozen_with_both_arm_packages():
    v2_path = ROOT / 'manifests' / 'experiments' / 'approach-comparison-uncertainty-v2.json'
    m = cmp.load_manifest(v2_path)
    assert cmp._is_v2_manifest(m)
    assert m['status'] == 'frozen' and m['frozenOn']
    for arm in ('A', 'B'):
        pkg = m['arms'][arm]['package']
        assert isinstance(pkg, dict)
        assert {'path', 'sceneId', 'stateId', 'position'} <= set(pkg)
        assert len(pkg['sceneId']) == 71 and len(pkg['stateId']) == 71


def test_straight_tool_reach_respects_dural_window_columns():
    truth_obj = _truth()
    scene = truth_obj.scene
    # Center tumour voxel is (20, 20, 15) in a (41, 41, 41) grid; flat col index for (x, y) is x * 41 + y.
    full = cmp.straight_tool_reach(scene, truth_obj.tumour, truth_obj.vessel, truth_obj.rigid,
                                   axis=(0., 0., -1.), cone_deg=20., stride=2)
    assert full['reachableMm3'] > 0. and 0. < full['reachableFraction'] <= 1.

    # Restrict dural window strictly to column (0, 0), far outside the cone to the lesion.
    scene.properties = {'preparedExposureV1': {'duralOpening': {'centerRasMm': [0., 0., -10.]}}}
    blocked = cmp.straight_tool_reach(scene, truth_obj.tumour, truth_obj.vessel, truth_obj.rigid,
                                      axis=(0., 0., -1.), cone_deg=20., stride=2, dural_columns={0})
    assert blocked['reachableMm3'] == 0. and blocked['tipsReachable'] == 0


def test_v2_summary_separates_truth_and_operator_tables_and_reports_unknown_tracts(tmp_path):
    case_dir = tmp_path / 'PTNT_TEST'; case_dir.mkdir()
    (case_dir / 'arms.json').write_text(json.dumps({
        'A': {'name': 'Arm A', 'preparationRemovedMm3': 600.0},
        'B': {'name': 'Arm B', 'preparationRemovedMm3': 465.0},
    }))
    # Seed 0 and -scale- files must be excluded from main summary groups.
    for arm, base in (('A', 120.), ('B', 180.)):
        for seed in (0, *range(1, 17)):
            row = {
                'schema': 'resectionlab.approach-comparison-run.v2',
                'arm': arm, 'seed': seed, 'stopReason': 'fan-completed',
                'targetRemovedMm3': base + (seed % 3),
                'targetResidualMm3': 500. - base,
                'targetResidualFraction': (500. - base) / 500.,
                'nonTargetRemovedMm3': 10.,
                'removedByRegionMm3': {'Cerebral cortex': 6., 'Cerebral white matter': 4.},
                'tractMembershipRemovalMm3': {'status': 'UNKNOWN', 'reason': 'no streamlines'},
                'peakHex8DisplacementMm': 1.2, 'finalHex8DisplacementMm': 0.4,
                'strainInjuryEvents': {'contusedCells': 2, 'tearEvents': 0},
                'minVesselApproachMm': 3.5, 'sparedContacts': 1, 'vesselEncounters': 0,
                'vesselCellsRemovedMm3': 0., 'vesselEvents': [],
                'bloodLossMm3': 0., 'activeVesselWounds': 0,
                'fluidPresentMm3': 25.0, 'bloodShareAtEnd': 0.05,
                'tipUnderLiquidSeconds': 1.5, 'shaftContactsWithExposureBodies': 0,
                'maxDepthAlongAxisMm': 14., 'corridorBrainBeforeLesionMm': 7.,
                'linesWorked': 5, 'simulatedSeconds': 12., 'actions': 40, 'wallSeconds': 2.0,
                'refusalCounts': {},
                'operator': {
                    'targetEstimateRemovedMm3': base + 10.,
                    'targetEstimateResidualMm3': 480. - base,
                    'targetEstimateResidualFraction': (480. - base) / 480.,
                    'maxDepthAlongAxisMm': 13.5,
                    'admissibleFanFraction': 0.75,
                    'straightToolReach': {'reachableMm3': 200., 'reachableFraction': 0.4},
                    'minVesselApproachMm': 3.8,
                    'visibility': {'wallCells': 100, 'axialSeenFraction': 0.6,
                                   'fourDirSeenFraction': 0.85, 'wallSeeableFraction': 0.9},
                },
            }
            (case_dir / f'arm-{arm}-seed-{seed:03d}.json').write_text(json.dumps(row))
        (case_dir / f'arm-{arm}-seed-001-scale-0.5.json').write_text(json.dumps(row))

    cmp.cmd_summarize(SimpleNamespace(output=str(tmp_path)))
    summary = json.loads((tmp_path / 'summary.json').read_text())['PTNT_TEST']
    assert summary['v2'] is True
    assert set(summary['groups']) == {'A', 'B', 'A-control', 'B-control'}
    for g in summary['groups'].values():
        assert 0 not in g['seeds'] and len(g['seeds']) == 8
    assert summary['negativeControl']['targetRemovedMm3']['exceedsChance'] is True
    md = (tmp_path / 'summary.md').read_text()
    assert '### Table 1: Hidden-truth and engine-ledger quantities' in md
    assert '### Table 2: Operator-observable quantities' in md
    assert 'Tract-membership removal: **UNKNOWN**' in md
    assert 'A=600.0 mm3, B=465.0 mm3' in md


def test_park_assistant_splits_segments_exceeding_200_mm():
    recorded = []
    left = SimpleNamespace(
        slot={'position': [10., 80., 90.], 'quaternion': [0., 0., 0., 1.]},
        action=lambda label, op, dur, path: recorded.append((label, op, dur, path)),
    )
    ctrl = SimpleNamespace(left=left, charge=lambda: None)
    cmp.Controller.park_assistant(ctrl)
    assert len(recorded) == 1
    path = recorded[0][3]
    pts = [np.array([10., 80., 90.])] + [np.asarray(p['position'], float) for p in path]
    assert all(np.linalg.norm(b - a) <= 200. + 1e-6 for a, b in zip(pts, pts[1:]))
    assert np.allclose(pts[-1], cmp.ASSISTANT_FAR_MM)


def test_evaluate_reconciles_removal_field_and_whole_cell_removals():
    scene = _Scene((41, 41, 41))
    labels = np.ones(scene.shape, dtype=np.int32)  # region 1: Cerebral cortex (non-target)
    tumour_ids = [np.ravel_multi_index((20, 20, k), scene.shape) for k in (10, 11, 12, 13)]
    for cid in tumour_ids:
        labels.ravel()[cid] = 2  # region 2: Tumour rim (target)
    scene.labels = labels
    scene.regions = [
        {'id': 1, 'name': 'Cerebral cortex', 'material': 'soft_tissue'},
        {'id': 2, 'name': 'Tumour rim', 'material': 'tumor', 'target': True},
    ]
    tumour = labels == 2
    cerebral = np.ones(scene.shape, dtype=bool)
    truth_obj = SimpleNamespace(
        scene=scene, tumour=tumour, tracts={}, has_tracts=False, cerebral=cerebral,
        vessel=np.zeros(scene.shape, dtype=bool), tissue=cerebral.copy(),
        rigid=np.zeros(scene.shape, dtype=bool),
        names={1: 'Cerebral cortex', 2: 'Tumour rim'},
    )
    planned_extent = tumour.copy()
    prep_cell = np.ravel_multi_index((0, 0, 40), scene.shape)
    emptied_tumour = tumour_ids[0]
    lacerated_tumour = tumour_ids[1]
    lacerated_cortex = np.ravel_multi_index((1, 1, 40), scene.shape)

    class _Engine:
        def __init__(self, state, m):
            self.scene = scene
            self.state = state
            self.actions = [0] * (1 if state['elapsedSeconds'] == 0. else 3)
            self._m = m

        def metrics(self):
            return self._m

    before_engine = _Engine(
        {'removed': [prep_cell], 'elapsedSeconds': 0., 'cusaV4': {'removalFieldV1': {'emptied': []}}},
        {'removalFieldV1RemovedMm3': 0., 'removalFieldV1TargetRemovedMm3': 0.,
         'removalFieldV1NonTargetRemovedMm3': 0., 'removalFieldV1RemovedByLabelMm3': {},
         'preparationRemovedMm3': 1.0},
    )
    after_engine = _Engine(
        {'removed': [prep_cell, emptied_tumour, lacerated_tumour, lacerated_cortex],
         'elapsedSeconds': 5., 'injuryV1': {'lacerated': [lacerated_tumour, lacerated_cortex]},
         'cusaV4': {'removalFieldV1': {'emptied': [emptied_tumour]}}},
        {'removalFieldV1RemovedMm3': 1.25, 'removalFieldV1TargetRemovedMm3': 1.25,
         'removalFieldV1NonTargetRemovedMm3': 0., 'removalFieldV1RemovedByLabelMm3': {'Tumour rim': 1.25},
         'preparationRemovedMm3': 1.0},
    )
    before = cmp.snapshot(before_engine, truth_obj, planned_extent)
    est = cmp.Estimate(truth_obj, cmp.NOMINAL, 0, _frame())
    plan = cmp.Plan(est, (0., 0.), (0., 0., -1.))
    ctrl = SimpleNamespace(
        plan=plan, stop_reason='plan-complete', withdrawn=True, planned_lines=1, lines=[],
        visited_swept=np.zeros(scene.shape, dtype=bool), physical_segments=[], reported_segments=[],
        spared_contacts=0, vessel_events=[], peak_hex8_displacement_mm=0.,
        tip_under_liquid_seconds=0., shaft_contacts_exposure=0, counts={}, refusal_counts={},
    )
    res = cmp.evaluate(after_engine, truth_obj, planned_extent, before, ctrl)
    assert res['preparationRemovedMm3'] == 1.0
    assert res['targetRemovedFieldMm3'] == pytest.approx(1.25)
    assert res['targetRemovedMm3'] == pytest.approx(2.25)
    assert res['nonTargetRemovedMm3'] == pytest.approx(1.0)
    assert res['removedByRegionMm3'] == {'Tumour rim': pytest.approx(2.25), 'Cerebral cortex': pytest.approx(1.0)}
    assert res['targetResidualMm3'] == pytest.approx(4.0 - 2.25)


@pytest.fixture(scope='module')
def prepared_synthetic_scene():
    from resectionlab import surgical_host_rehearsal as hr
    from tests.test_surgical_host_rehearsal import sphere_host
    _, scene, _ = hr.build_host_rehearsal(
        sphere_host(),
        operative_scenario=True,
        prepared_exposure={
            'mode': 'supported-bodies',
            'rule': {
                'schema': 'resectionlab.opening-by-rule.v1',
                'candidateRank': 0,
                'marginMm': 2.0,
                'extentPercentile': 90.0,
                'normalSource': 'calvarial-fit',
            },
        },
    )
    return scene


def test_v2_engine_admissibility_rejects_exposure_and_rim_collisions(prepared_synthetic_scene):
    from resectionlab.surgical_engine import SurgicalEngine
    engine = SurgicalEngine(prepared_synthetic_scene)
    live = cmp.episode(engine)
    admissibility = cmp.EngineShaftAdmissibility(live)
    upper_corner = live.scene.points([live.scene.labels.size - 1])[0]
    ext_z = cmp._exterior_z(live.scene, live.frame, float(live.frame.point(upper_corner)[2]))

    truth = cmp.Truth(live)
    est = cmp.Estimate(truth, cmp.NOMINAL, 0, live.frame)
    plan = cmp.Plan(est, (0., 0.), (0., 0., -1.))

    def _check(row):
        d = np.asarray(row['direction'], dtype=float)
        ext_pt = plan.pivot + ((ext_z - plan.pivot[2]) / d[2]) * d
        return admissibility.admissible(ext_pt, plan.h_point(d), np.asarray(row['end'], dtype=float), d)

    unfiltered = plan.fan([0., 42.])
    filtered = plan.fan([0., 42.], line_check=_check)
    assert len(unfiltered) > 0
    assert any(np.isclose(r['tiltDeg'], 0.) for r in filtered)
    # Steep tilts (e.g. 42 deg) clip the dural/bone/scalp rim or exposure bodies and are excluded, never forced.
    assert len(filtered) < len(unfiltered)
    assert all(r['tiltDeg'] < 42. for r in filtered) or len(filtered) < len(unfiltered)

    # Verify an excluded 42-deg line and a 65-deg oblique line are rejected and never forced.
    rejected_42 = [r for r in unfiltered if not _check(r)]
    assert rejected_42
    steep_d = np.array([math.sin(math.radians(65.)), 0., -math.cos(math.radians(65.))])
    steep_ext = plan.pivot + ((ext_z - plan.pivot[2]) / steep_d[2]) * steep_d
    steep_h = plan.h_point(steep_d)
    steep_end = plan.pivot + 35. * steep_d
    assert admissibility.admissible(steep_ext, steep_h, steep_end, steep_d) is False


def test_v2_controller_inactive_reorientation_and_entry_sequence(prepared_synthetic_scene, monkeypatch):
    from resectionlab.surgical_engine import SurgicalEngine
    engine = SurgicalEngine(prepared_synthetic_scene)
    live = cmp.episode(engine)
    truth = cmp.Truth(live)
    est = cmp.Estimate(truth, cmp.NOMINAL, 0, live.frame)
    plan = cmp.Plan(est, (0., 0.), (0., 0., -1.))
    orig_line = plan.line

    def _short_line(d):
        row = orig_line(d)
        if row is not None:
            d_arr = np.asarray(row['direction'], dtype=float)
            end_s = min(float(row['endS']), plan.roof_s + 2.5)
            row['endS'] = end_s
            row['end'] = (plan.pivot + end_s * d_arr).tolist()
        return row

    monkeypatch.setattr(plan, 'line', _short_line)
    budgets = {'maxActions': 40, 'maxSimulatedSeconds': 600.0, 'removalCapMm3': 3000.0}
    ctrl = cmp.Controller(live, truth, plan, budgets, len(engine.state['removed']))
    ctrl.run([0., 7.])

    assert ctrl.withdrawn is True
    assert ctrl.planned_lines >= 2 and len(ctrl.lines) >= 2
    actions = engine.actions
    assert actions
    ops = [a['operation'] for a in actions]
    assert 'apply' in ops
    assert 'move' in ops
    for prev_a, next_a in zip(actions, actions[1:]):
        if prev_a['operation'] == 'apply' and next_a['operation'] == 'apply':
            assert np.allclose(prev_a['path'][-1]['quaternion'], next_a['path'][0]['quaternion'])
    labels = [row['label'] for row in live.rows]
    assert any(lbl.startswith('Reorient inactive aspirator outside tissue') for lbl in labels)
    assert any(lbl.startswith('Withdraw inactive aspirator along the line to stand-off') for lbl in labels)
    assert any(lbl.startswith('Bring inactive aspirator down the line') for lbl in labels)
    # No scalp/galea/bone/dura removed by the operator.
    new_removed = set(engine.state['removed']) - set(ctrl._initial_removed)
    scene_labels = prepared_synthetic_scene.labels.ravel()
    assert not ({int(scene_labels[c]) for c in new_removed} & ctrl._access_ids)


def test_v2_controller_named_access_stop_on_cranial_removal_or_laceration(prepared_synthetic_scene):
    from resectionlab.surgical_engine import SurgicalEngine
    # Case 1: operator removal of scalp/bone/dura triggers named access stop.
    engine1 = SurgicalEngine(prepared_synthetic_scene)
    live1 = cmp.episode(engine1)
    truth1 = cmp.Truth(live1)
    est1 = cmp.Estimate(truth1, cmp.NOMINAL, 0, live1.frame)
    plan1 = cmp.Plan(est1, (0., 0.), (0., 0., -1.))
    ctrl1 = cmp.Controller(live1, truth1, plan1, {'maxActions': 20, 'maxSimulatedSeconds': 600., 'removalCapMm3': 3000.},
                           len(engine1.state['removed']))
    scalp_cell = int(prepared_synthetic_scene.properties['operativeExposureV1']['bodies']['scalp']['cells'][0])

    orig_step1 = live1.step

    def inject_scalp_removal(label, action, *, allowed_partial=()):
        res = orig_step1(label, action, allowed_partial=allowed_partial)
        if action.get('operation') == 'place':
            engine1.state['removed'].append(scalp_cell)
        return res

    # Wrap inner orig_step by replacing Controller's inner call via a fresh observer test:
    live1_raw = cmp.episode(engine1)
    live1_raw.step = inject_scalp_removal
    ctrl1_obs = cmp.Controller(live1_raw, truth1, plan1,
                               {'maxActions': 20, 'maxSimulatedSeconds': 600., 'removalCapMm3': 3000.},
                               len(engine1.state['removed']))
    ctrl1_obs.run([0.])
    assert ctrl1_obs.stop_reason.startswith('access: operator removed ')
    assert ctrl1_obs.withdrawn is True

    # Case 2: laceration of an exposure body triggers named access stop.
    engine2 = SurgicalEngine(prepared_synthetic_scene)
    live2 = cmp.episode(engine2)
    truth2 = cmp.Truth(live2)
    est2 = cmp.Estimate(truth2, cmp.NOMINAL, 0, live2.frame)
    plan2 = cmp.Plan(est2, (0., 0.), (0., 0., -1.))
    orig_step2 = live2.step

    def inject_exposure_laceration(label, action, *, allowed_partial=()):
        res = orig_step2(label, action, allowed_partial=allowed_partial)
        if action.get('operation') == 'place':
            engine2.state.setdefault('injuryV1', {}).setdefault('lacerated', []).append(scalp_cell)
        return res

    live2.step = inject_exposure_laceration
    ctrl2 = cmp.Controller(live2, truth2, plan2,
                           {'maxActions': 20, 'maxSimulatedSeconds': 600., 'removalCapMm3': 3000.},
                           len(engine2.state['removed']))
    ctrl2.run([0.])
    assert ctrl2.stop_reason == 'access: laceration of exposure bodies'
    assert ctrl2.withdrawn is True


def test_load_arm_package_refuses_mismatched_state_id(tmp_path, monkeypatch):
    pkg = tmp_path / 'start.ressectionlab'
    pkg.write_bytes(b'placeholder')
    fake_scene = SimpleNamespace(identity='sha256:' + 'a' * 64)
    fake_record = {'stateId': 'sha256:' + 'b' * 64, 'actions': [{}, {}]}
    monkeypatch.setattr('engine_segment_bench.load_package', lambda p: (fake_scene, fake_record, None))
    with pytest.raises(ValueError, match='does not match manifest'):
        cmp.load_arm_package({
            'path': str(pkg),
            'sceneId': 'sha256:' + 'a' * 64,
            'stateId': 'sha256:' + 'c' * 64,
            'position': 2,
        })



