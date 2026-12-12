"""Access planning v2 and operator v2 on small fixtures (no private case, no engine)."""
from __future__ import annotations

import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import host_staged_operation as op  # noqa: E402
from plan_host_access import plan_v2  # noqa: E402
from resectionlab import surgical_access_planning_v2 as v2  # noqa: E402


# --- Planner v2 -------------------------------------------------------------------------------------------------

def _sphere_scene(n=48):
    """A round head on a 1 mm grid: scalp, bone, dura, cortex, white matter, a lesion, a vessel and two tracts."""
    c = (n - 1) / 2.
    r = np.linalg.norm(np.indices((n, n, n)) - c, axis=0)
    labels = np.zeros((n, n, n), dtype=np.uint16)
    labels[r <= 22.] = 1   # scalp
    labels[r <= 20.] = 2   # bone
    labels[r <= 18.] = 3   # dura
    labels[r <= 17.] = 4   # cortex
    labels[r <= 14.] = 5   # white matter
    lesion = np.linalg.norm(np.indices((n, n, n)) - np.array([c, c, c + 4.])[:, None, None, None], axis=0) <= 6.
    labels[lesion] = 6
    labels[int(c) - 10, int(c), int(c)] = 7  # vessel estimate far from the lesion
    regions = [{'id': i, 'name': name, 'material': m} for i, name, m in (
        (1, 'Scalp skin', 'soft_tissue'), (2, 'Skull cortical bone', 'bone'), (3, 'Dura (assumed)', 'membrane'),
        (4, 'Cerebral cortex', 'soft_tissue'), (5, 'Cerebral white matter', 'soft_tissue'),
        (6, 'Tumour rim', 'tumor'), (7, 'Vein', 'vessel'))]
    roles = [{'name': 'Scalp skin', 'role': 'skin'}, {'name': 'Cerebral cortex', 'role': 'cortex'},
             {'name': 'Cerebral white matter', 'role': 'white'}, {'name': 'Tumour rim', 'role': 'tumour_rim'},
             {'name': 'Vein', 'role': 'vein'}]
    flat = np.arange(labels.size).reshape(labels.shape)
    tract_a = flat[int(c) + 8: int(c) + 10, int(c) - 2: int(c) + 2, int(c): int(c) + 6].ravel()
    tract_b = flat[int(c) + 9: int(c) + 11, int(c) - 2: int(c) + 2, int(c): int(c) + 6].ravel()  # overlaps tract_a
    runs = {name: [(int(i), 1) for i in cells] for name, cells in (('Arcuates (tract)', tract_a),
                                                                   ('IFOFs (tract)', tract_b))}
    properties = {'hostRehearsalV1': {'hostCaseHash': 'fixture', 'entry': {'targetRasMm': [c, c, c + 4.]},
                                      'layers': roles},
                  'hostTractMembershipV1': {'regions': runs}}
    return SimpleNamespace(labels=labels, regions=regions, properties=properties, spacing=np.ones(3),
                           affine=np.eye(4), inverse=np.eye(4), identity='fixture', shape=labels.shape)


@pytest.fixture(scope='module')
def head():
    return v2.Anatomy(_sphere_scene())


def test_axes_are_not_cut_off_at_50_degrees_and_say_what_opening_them_needs(head):
    axes, record = v2.candidate_axes(head)
    assert axes[0]['name'] == 'recorded-normal' and axes[0]['openable'] == 'recorded-grid'
    wide = [a for a in axes if a['angleFromGridKDeg'] > 50.]
    assert wide, 'v1 skipped every axis beyond 50 degrees; v2 keeps them'
    assert all(a['openable'] == 'rebuild' and a['requires'] for a in wide)
    low = [a for a in axes if a['rasSuperior'] < v2.BUILDER_MIN_SUPERIOR]
    assert all(any('plan_entry' in need for need in a['requires']) for a in low)
    assert all(a['rasSuperior'] >= v2.MIN_RAS_SUPERIOR for a in axes)
    assert record['rejectedDirections']['below the declared skull-base limit'] > 0
    for a, b in zip(axes, axes[1:]):
        assert math.degrees(math.acos(np.clip(a['axis'] @ b['axis'], -1, 1))) >= v2.AXIS_SEPARATION_DEG - 1e-6


def test_tract_membership_is_a_union_not_a_sum_of_overlapping_tracts(head):
    cavity = np.zeros(head.shape, dtype=bool)
    c = int((head.shape[0] - 1) / 2.)
    cavity[c + 8: c + 11, c - 2: c + 2, c: c + 6] = True
    union = v2.tract_union(head, cavity)
    summed = sum(np.count_nonzero(cavity.ravel()[cells]) for cells in head.tract_cells.values())
    assert summed > union['unionMm3'] == np.count_nonzero(
        cavity.ravel()[np.unique(np.concatenate(list(head.tract_cells.values())))])
    assert set(union['byFamily']) == {'Arcuates', 'IFOFs'}
    assert union['provenance'].endswith('function UNKNOWN')


def test_the_cavity_is_swept_along_each_admitted_line_not_only_at_its_tip(head):
    allowed = np.ones(head.shape, dtype=bool)
    tips = np.array([[24, 24, 20]])
    dirs = np.array([[0., 0., 1.]])
    cavity = v2.swept_lines(head, allowed, tips, dirs, np.array([0]), stride=1)
    assert cavity[24, 24, 20] and cavity[24, 24, 35] and cavity[25, 24, 30]
    assert not cavity[24, 24, 17] and not cavity[28, 24, 30]
    assert not v2.swept_lines(head, allowed, tips, dirs, np.array([-1]), stride=1).any()


def test_a_frazier_passes_the_aspirators_swept_channel_that_a_tip_ball_cavity_closes(head):
    """The v1 tip-ball cavity left a 4 mm channel unswept: a 1.5 mm Frazier could not reach the low point."""
    n = head.shape[0]
    opened = (np.zeros(head.shape, bool),) * 3
    up = np.array([0., 0., 1.])
    column = np.zeros(head.shape, dtype=bool)
    column[20:29, 20:29, 8:n] = True       # A channel to the exterior...
    balls = column.copy()
    balls[20:29, 20:29, 16:20] = False      # ...that the tip-ball cavity leaves closed half-way.
    low = v2.pool(head, column, up, v2.frazier_reach(head, column, opened, up, stride=1))
    closed = v2.pool(head, balls, up, v2.frazier_reach(head, balls, opened, up, stride=1))
    assert low['poolReachedFraction'] > .9 and closed['poolReachedFraction'] == 0.


def test_head_position_turns_both_gravity_and_the_tool_cone():
    rows = dict(v2.head_positions(np.array([0., 0., 1.]), np.array([0., 1., 0.])))
    assert np.allclose(rows['axis-up'], [0., 0., 1.])
    for name, up in rows.items():
        if name != 'axis-up':
            assert math.degrees(math.acos(up[2])) == pytest.approx(v2.HEAD_TILT_DEG)
    rotation = v2._rotation([0., 0., 1.], rows['tilt+hinge'])
    assert np.allclose(rotation @ [0., 0., 1.], rows['tilt+hinge'])


def test_build_plan_v2_binds_recorded_projection_and_refuses_an_axis_it_cannot_open():
    landmarks = {'sceneId': 'sha256:scene', 'caseHash': 'case'}
    row = {'id': 'R2', 'axisRas': [0., 0., 1.], 'reach': {'independentLines45Mm3': 10.},
           'spec': {'axis': [0., 0., 1.], 'boneRadiusMm': 22., 'duralMarginMm': 7., 'openingModel': 'recorded',
                    'corticotomy': 'projection', 'entryName': 'over-lesion', 'openable': 'recorded', 'requires': []}}
    table = {'schema': v2.SCHEMA, 'sceneId': 'sha256:scene', 'sourceCaseHash': 'source', 'candidates': [],
             'recordedOpening': [row]}
    plan = plan_v2(table, 'R2', landmarks)['accessStrategyV2']
    assert plan['corticotomy'] == 'projection' and plan['operator'] == op.STRATEGY_V2
    lateral = dict(row, id='V007', spec=dict(row['spec'], openingModel='synthetic', openable='rebuild',
                                             requires=['plan_entry accepts outward directions with RAS superior >= 0.15']))
    table['candidates'] = [lateral]
    with pytest.raises(ValueError, match='NOT_OPENABLE_ON_THIS_SCENE: plan_entry'):
        plan_v2(table, 'V007', landmarks)
    with pytest.raises(ValueError, match='different scenes'):
        plan_v2(table, 'R2', {'sceneId': 'other'})


# --- Operator v2 ------------------------------------------------------------------------------------------------

def _box_plan():
    """A StagedPlan on a 30 mm grid: surface z=10, extent box below z=-1, tract estimate beyond y=+12."""
    shape = (30, 30, 30)
    affine = np.eye(4)
    affine[:3, 3] = -15.
    scene = SimpleNamespace(shape=shape, spacing=np.ones(3), affine=affine, inverse=np.linalg.inv(affine),
                            voxel_mm3=1.)
    plan = object.__new__(op.StagedPlan)
    extent = np.zeros(shape, dtype=bool)
    extent[5:25, 5:25, 3:15] = True
    tract = np.zeros(shape, dtype=bool)
    tract[:, 28:, :] = True
    plan.scene, plan.sag_cells = scene, 0
    plan.extent = plan.extent_now = plan.tumour_now = extent
    plan.inset = ndimage.distance_transform_edt(extent)
    plan.d_tract = plan.d_tract_now = ndimage.distance_transform_edt(~tract)
    plan.vessel_gap = np.full(shape, 50.)
    plan.rigid = np.zeros(shape, dtype=bool)
    plan.surface = np.array([0., 0., 10.])
    plan.roof_z = -1.
    plan.pivot = np.array([0., 0., 4.5])
    plan.projection_columns = extent.any(axis=2)
    plan.projection_roof_z = np.full(shape[:2], -1.)
    tissue = np.zeros(shape, dtype=bool)
    tissue[:, :, :26] = True
    aspirator = SimpleNamespace(swept=np.zeros(shape, dtype=bool), tissue=tissue,
                                clearance=SimpleNamespace(clear=lambda *a, **k: True))
    aspirator.h_point = lambda d, origin=None: np.asarray(origin) + (13. - np.asarray(origin)[2]) / d[2] * np.asarray(d)
    return plan, aspirator


def test_projection_corticotomy_admits_corridor_over_the_extent_only_inside_the_entry_zone():
    plan, _ = _box_plan()
    assert plan.admissible([8., 8., 5.])          # Over the extent, above its roof.
    assert not plan.admissible([12., 0., 5.])     # Beyond the extent's columns.
    plan.projection_columns = plan.projection_columns.copy()
    plan.projection_columns[23, 15] = False       # Outside the entry zone.
    assert not plan.admissible([8., 0., 5.])


def test_a_reading_closes_a_local_patch_and_leaves_the_same_azimuth_open_at_other_depths():
    plan, aspirator = _box_plan()
    patch = np.array([0., 8., -2.])
    state = {'closedPatches': [{'pointMm': patch.tolist(), 'radiusMm': op.CLOSED_PATCH_RADIUS_MM}]}
    rows, refused, counts = op.candidate_lines_v2(plan, aspirator, state)
    ends = np.array([r['end'] for r, _ in rows])
    assert counts['targetInClosedPatch'] > 0
    # Nothing admitted ends inside the closed patch ...
    assert np.min(np.linalg.norm(ends - patch, axis=1)) > op.CLOSED_PATCH_RADIUS_MM
    # ... but the wall at the same azimuth (toward +y) and a different depth is still worked: no wedge.
    same_azimuth = [r for r, _ in rows if r['end'][1] > 4. and abs(r['end'][0]) < 2. and r['end'][2] < -9.]
    assert same_azimuth
    # Lines whose new path passes the patch are refused and recorded with the patch.
    assert all(item['reason'] in ('closed-patch', 'shaft-clearance') for item in refused)
    assert any(item['reason'] == 'closed-patch' for item in refused)


def test_tract_adjacent_lines_need_their_own_reading_and_stop_short_of_the_zone():
    plan, aspirator = _box_plan()
    rows, _, _ = op.candidate_lines_v2(plan, aspirator, {'closedPatches': []})
    near = [r for r, _ in rows if r['needsProbe']]
    far = [r for r, _ in rows if not r['needsProbe']]
    assert near and far
    for row in near:
        assert row['endTractEstimateMm'] <= op.TRACT_ADJACENT_MM
        stop = np.asarray(row['origin']) + row['probeFromS'] * np.asarray(row['direction'])
        assert op._tract_distance(plan, stop) > op.TRACT_ADJACENT_MM or row['probeFromS'] == 0.
    cleared = {'closedPatches': [], 'clearedPatches': [{'pointMm': near[0]['end']}]}
    again = {tuple(r['end']): r['needsProbe'] for r, _ in op.candidate_lines_v2(plan, aspirator, cleared)[0]}
    assert again[tuple(near[0]['end'])] is False


@pytest.mark.parametrize('reading,decision,advanced', [(2.0, 'closed', False), (6.0, 'advanced', True),
                                                       (None, 'refused', False)])
def test_probe_before_advance_records_the_reading_and_the_decision(monkeypatch, reading, decision, advanced):
    plan, aspirator = _box_plan()
    runs = []

    def run(row, label):
        runs.append(row['endS'])
        return {'status': 'worked', 'tipMm': row['end'], 'reachedPoses': 1, 'plannedPoses': 1}
    aspirator.run, aspirator.leave = run, lambda *a: None
    row = {'origin': [0., 6., 4.5], 'direction': [0., 0., -1.], 'end': [0., 6., -9.], 'endS': 13.5,
           'tiltDeg': 0., 'azimuthRad': 0., 'gainMm3': 40., 'nonTargetMm3': 0., 'corticotomyMm3': 0.,
           'septum': False, 'needsProbe': True, 'probeFromS': 8., 'endTractEstimateMm': 6.}
    position = [0., 6., -4.]
    monkeypatch.setattr(op, 'probe_on_line', lambda *a, **k: None if reading is None else
                        {'contactDetected': True, 'position': position})
    monkeypatch.setattr(op, 'tract_estimate', lambda plan_, r: (reading, ('Arcuates', 1.)) if r else (None, None))
    live = SimpleNamespace(rows=[{'index': 10}])
    state = {'lines': [], 'closedPatches': []}
    line = op.work_line_v2(live, None, plan, aspirator, state, row, 3, 'test')
    record = state['lineAdmission'][-1]
    assert record['decision'].startswith(decision) and record['needsProbe']
    assert runs[0] == 8.
    if advanced:
        assert runs[1] == pytest.approx(8.5 + op.PROBE_FOOTPRINT_MM)  # contact at 8.5 mm, then the footprint
        assert state['clearedPatches'][0]['pointMm'] == position
    else:
        assert len(runs) == 1
    if decision == 'closed':
        assert state['closedPatches'][0]['radiusMm'] == op.CLOSED_PATCH_RADIUS_MM
    assert line is not None and line['tipMm'] == pytest.approx(row['origin'][:2] + [4.5 - runs[-1]])


def test_resume_adopts_recorded_in_band_readings_as_patches_and_does_not_carry_wedges():
    state = {'closedSectors': [.5], 'reviews': [
        {'stage': 2, 'probe': {'estimatedDistanceOutsideLesionMm': 1.0, 'registeredPositionTableMm': [1., 2., 3.]}},
        {'stage': 3, 'probe': {'estimatedDistanceOutsideLesionMm': 5.0, 'registeredPositionTableMm': [4., 5., 6.]}}]}
    adopted = op.adopt_strategy(state, {'operator': op.STRATEGY_V2}, 401)
    assert adopted['closedPatches'] == [{'pointMm': [1., 2., 3.], 'radiusMm': op.CLOSED_PATCH_RADIUS_MM,
                                         'readingMm': 1.0, 'stage': 2,
                                         'source': 'recorded review reading adopted at resume'}]
    assert adopted['recordedClosedSectorsNotCarried'] == [.5] and 'strategy' not in state
    live = SimpleNamespace(rows=[{'index': 401, 'resectionState': state}], adopt_strategy={'operator': op.STRATEGY_V2})
    assert op._state(live)['strategy']['adoptedAtAction'] == 401 and 'strategy' not in state


def test_every_remaining_target_inside_closed_patches_is_a_functional_risk_stop():
    plan, aspirator = _box_plan()
    assert not op.all_remaining_in_closed_patches(plan, aspirator, [])
    aspirator.swept[:] = True
    aspirator.swept[14:17, 14:17, 8:11] = False
    centre = {'pointMm': [0.5, 0.5, -5.5]}
    assert op.all_remaining_in_closed_patches(plan, aspirator, [centre])
    assert not op.all_remaining_in_closed_patches(plan, aspirator, [{'pointMm': [9., 9., -12.]}])


def test_a_chunk_pauses_between_lines_with_the_unworked_lines_saved_for_the_next_chunk():
    saved, left = [], []
    live = SimpleNamespace(rows=[{'index': 812}], save=saved.append)
    aspirator = SimpleNamespace(leave=left.append, crossings=[], skipped=[], unreachable={}, swept_lines=set(),
                                lines=[])
    state = {'lines': []}
    remaining = [{'direction': np.array([0., 0., -1.]), 'origin': np.array([1., 2., 3.]), 'gainMm3': np.float64(40.)}]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(op, 'unreachable_registry', lambda a: {})
        patch.setattr(op, 'swept_line_registry', lambda a: set())
        with pytest.raises(op.WallBudgetSpent, match='between lines of extent stage 4 at action 812'):
            op.pause_between_lines(live, state, aspirator, 4, 2, remaining)
    assert left and saved == ['resection-stage-4-part-2']
    pending = live.rows[-1]['resectionState']['pendingLines']
    assert pending == {'stage': 4, 'part': 2,
                       'rows': [{'direction': [0., 0., -1.], 'origin': [1., 2., 3.], 'gainMm3': 40.}]}
    assert type(pending['rows'][0]['gainMm3']) is float
