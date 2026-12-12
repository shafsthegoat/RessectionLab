"""Access-planning regressions without a private case or a live engine."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from host_rehearsal_actions import _fit_footplate_heights, _seat_guarded_cutter  # noqa: E402
from plan_host_access import opening_parameters, qualify  # noqa: E402
from resectionlab.surgical_access_strategy import Anatomy, SCHEMA, SHAFT_RADIUS_MM, SLACK_MM, reach, write_table  # noqa: E402
from resectionlab import surgical_host_rehearsal as host  # noqa: E402


def test_piecewise_linear_fit_keeps_clearance_at_the_motion_samples():
    travel = np.array([0., 1., 2.])
    fine = np.linspace(0., 2., 9)
    ideal = np.interp(fine, travel, [-6., -9., -8.])
    windows = np.column_stack([ideal - .15, ideal + .1])
    assert windows[:5, 0].max() > windows[:5, 1].min()
    fit = np.interp(fine, travel, _fit_footplate_heights(travel, fine, windows))
    assert np.all((windows[:, 0] < fit) & (fit < windows[:, 1]))
    windows[1] = [0., -1.]
    with pytest.raises(ValueError, match='No interpolated footplate course'):
        _fit_footplate_heights(travel, fine, windows)


def test_only_a_source_bound_executable_candidate_can_build_an_opening():
    source = 'sha256:' + '1' * 64
    table = {'schema': SCHEMA, 'sourceCaseHash': source,
             'candidates': [{'id': 'C01', 'executableOpening': True, 'axisRas': [0., 0., 1.],
                             'spec': {'boneRadiusMm': 26., 'duralMarginMm': 4.}}]}
    _, axis, radius, margin = opening_parameters(table, 'C01', source)
    assert axis.tolist() == [0., 0., 1.]
    assert (radius, margin) == (26., 4.)
    with pytest.raises(ValueError, match='does not bind'):
        opening_parameters(table, 'C01', 'different source')
    table['candidates'][0]['executableOpening'] = False
    with pytest.raises(ValueError, match='supported by the staged operator'):
        opening_parameters(table, 'C01', source)


@pytest.mark.parametrize('absent', ('cerebellum', 'brainstem', None))
def test_frozen_qualification_requires_both_infratentorial_estimates(monkeypatch, absent):
    def cell(point):
        mask = np.zeros((4, 4, 4), dtype=bool)
        mask[point] = True
        return mask

    roles = {'tumour_rim': cell((2, 2, 2)), 'white': cell((2, 2, 2)), 'cortical_bone': cell((2, 2, 3)),
             'artery': cell((2, 1, 2)), 'cerebellum': cell((0, 0, 0)), 'brainstem': cell((0, 0, 1))}
    if absent == 'cerebellum':
        del roles[absent]
    elif absent:
        roles[absent][:] = False
    monkeypatch.setattr(host, 'host_roles', lambda *_a, **_kw: (roles, {'tract': cell((2, 3, 2))}, {}))
    eligible, receipt = qualify(SimpleNamespace(affine=np.eye(4)))
    if absent:
        assert not eligible
        assert receipt['infratentorialFraction'] is None
        assert receipt['unknownEvidence'] == [absent]
    else:
        assert eligible
        assert receipt['infratentorialFraction'] == 0.


@pytest.mark.parametrize('absent,error', [
    ('vessel', 'ACCESS_PLANNING_MISSING_VESSEL_ESTIMATE'),
    ('tract', 'ACCESS_PLANNING_MISSING_TRACT_ESTIMATE_MEMBERSHIP'),
    (None, None),
])
def test_direct_scene_cannot_rank_without_represented_vessel_and_tract_evidence(absent, error):
    labels = np.zeros((8, 8, 8), dtype=np.uint16)
    labels[4, 4, 4] = 1
    if absent != 'vessel':
        labels[7, 7, 7] = 2
    regions = [{'id': 1, 'name': 'Tumour rim', 'material': 'tumor'},
               {'id': 2, 'name': 'Vein', 'material': 'vessel'}]
    properties = {'hostRehearsalV1': {'hostCaseHash': 'geometry-fixture', 'entry': {'targetRasMm': [4., 4., 4.]},
                                      'layers': [{'name': 'Tumour rim', 'role': 'tumour_rim'},
                                                 {'name': 'Vein', 'role': 'vein'}]},
                  'hostTractMembershipV1': {'regions': {'tract': [] if absent == 'tract' else [(0, 1)]}}}
    scene = SimpleNamespace(labels=labels, regions=regions, properties=properties, spacing=np.ones(3), inverse=np.eye(4))
    if error:
        with pytest.raises(ValueError, match=error):
            Anatomy(scene)
    else:
        anatomy = Anatomy(scene)
        assert anatomy.extent_mm3 == 1.
        assert anatomy.d_vessel[4, 4, 4] == pytest.approx(np.sqrt(27))


def test_empty_candidate_wall_and_pool_are_unobserved_in_the_table():
    row = {'id': 'C01', 'spec': {'axisName': 'shortest', 'boneRadiusMm': 22., 'duralMarginMm': 7.,
                                'corticotomy': 'cone', 'entryName': 'axis'}, 'wall': {'wallCells': 0},
           'liquid': [{'position': 'axis-up'}], 'corticotomy': {'cortexMm3': 0., 'whiteMatterMm3': 0.},
           'tractMembershipInReachableExtentMm3': {}, 'reachableExtentMm3': 0., 'reachableExtentFraction': 0.,
           'nearestVesselEstimateToCavityMm': None, 'pareto': False}
    result = {'case': 'example', 'plannedExtentMm3': 10., 'tumourMm3': 15., 'provenance': 'estimated',
              'candidates': [row], 'refined': [], 'skipped': [], 'unknown': ['function']}
    assert '| 0 | – | – | – | – |' in write_table(result)


def test_reach_checks_samples_between_prefilter_samples_and_keeps_best_shaft_margin():
    field = np.full((12, 12, 16), 10., dtype=np.float32)
    rigid = field.copy()
    rigid[0, 0, 6] = 0.  # Between the 4 mm prefilter samples.
    rigid[1, 1, 9] = 4.
    fields = SimpleNamespace(shape=field.shape, d_tissue=field, d_rigid=rigid, d_exterior=field, d_vessel=field)
    tips = np.array([[0., 0., 5.], [1., 1., 5.]])
    flags, margins = reach(None, fields, tips, [[0., 0., 1.]])
    assert flags.tolist() == [False, True]
    assert margins.tolist() == pytest.approx([-np.inf, 4. - SHAFT_RADIUS_MM - SLACK_MM])


def test_guarded_cutter_only_submits_a_seating_path_accepted_by_preview():
    attempts, submitted = [], []

    def preview(command, *, action):
        assert command == 'preview'
        attempts.append(action)
        return ({'status': 'partial', 'reasonCode': 'SHAFT_COLLISION'} if len(attempts) < 3
                else {'status': 'accepted'})

    def apply(label, op, duration, *, path):
        submitted.append({'slot': 'right', 'operation': op, 'duration': duration, 'path': path})

    hand = SimpleNamespace(side='right', slot={'position': [25., 0., 15.]}, action=apply)
    _seat_guarded_cutter(SimpleNamespace(command=preview), hand, [25., 0., -25.], [1., 0., 0., 0.])
    assert submitted == [attempts[-1]]
    assert submitted[0]['path'][-1] == {'position': [25., 0., -25.], 'quaternion': [1., 0., 0., 0.]}


def test_stock_screen_checks_working_contact_and_remembers_progressive_cut(monkeypatch):
    import host_kerf_preflight as preflight

    shape = (4, 4, 4)
    labels = np.zeros(shape, dtype=np.uint16)
    bore, first_cut, second_cut, outside = (0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 3, 3)
    missed_edge = (2, 1, 0)
    for cell in (bore, first_cut, second_cut, outside, missed_edge):
        labels[cell] = 1

    def flat(cell):
        return int(np.ravel_multi_index(cell, shape))

    kerf = [flat(cell) for cell in (first_cut, second_cut, missed_edge)]
    bone = {'portCells': [flat(bore)], 'bladeCorridorCells': kerf, 'cells': [],
            'seamEdges': [(flat(bore), outer) for outer in kerf]}
    scene = SimpleNamespace(shape=shape, labels=labels, affine=np.eye(4), regions=[{'id': 1, 'material': 'bone'}],
                            properties={'operativeExposureV1': {'bodies': {'scalp': {'cells': []}, 'bone': bone}}})
    monkeypatch.setattr(preflight, '_pilot_bounds', lambda _s: (np.zeros(3), 1., 0.))
    monkeypatch.setattr(preflight, '_sweep_steps', lambda *_: [(None, None)])
    monkeypatch.setattr(preflight, 'capsule_voxel_indices', lambda *_: np.array([bore]))
    monkeypatch.setattr(preflight, 'swept_envelopes', lambda *_: [(0, 0, 0, 'shaft'), (0, 0, 0, 'working')])
    covers = iter((([], [first_cut]), ([first_cut], [second_cut]), ([second_cut], [outside])))
    monkeypatch.setattr(preflight, 'capsule_voxel_indices_batch',
                        lambda *_: [np.array(c, np.int64).reshape(-1, 3) for c in next(covers)])
    result = preflight.screen_guarded_course(scene, [[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]])
    assert result['idealKerfClearedCells'] == 2
    assert result['uncoveredBoneSeamEdges'] == 1
    assert result['phases']['kerf']['blockedShaftCells'] == 0
    assert result['phases']['kerf']['workingBoneOutsideDeclaredCells'] == 1
    assert result['phases']['kerf']['workingSamplesWithoutAuthoredContactCells'] == 1
    assert not result['screenPass']
