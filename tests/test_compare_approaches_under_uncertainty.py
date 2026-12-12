"""Estimate-truth relation, plan geometry and summaries of the approach comparison under uncertainty."""
from __future__ import annotations

import json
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
