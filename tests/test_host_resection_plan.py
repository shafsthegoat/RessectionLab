"""Observation and structure constraints of the scripted host rehearsal operator."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from host_resection_plan import exposed_surface_z, plan_corridor, PreoperativeAnatomy, TIP_MM


def host():
    grid = np.indices((41, 41, 51))
    x, y, z = grid[0] - 20, grid[1] - 20, grid[2] - 40
    labels = np.zeros(x.shape, dtype=np.uint16)
    labels[z <= -4] = 2
    labels[(z <= -4) & (z >= -7)] = 1
    labels[x ** 2 + y ** 2 + (z + 20) ** 2 <= 12 ** 2] = 3
    labels[(x == 8) & (z <= -15)] = 4
    labels[(x == -10) & (z <= -12)] = 5
    specs = [('Cortex', 'cortex', 'soft_tissue'), ('White', 'white', 'soft_tissue'),
             ('Tumour rim', 'tumour_rim', 'tumor'), ('Arcuates (tract)', 'Arcuates', 'soft_tissue'),
             ('Vein', 'vein', 'vessel')]
    affine = np.eye(4)
    affine[:3, 3] = [-20, -20, -40]
    return SimpleNamespace(
        labels=labels, shape=labels.shape, affine=affine, inverse=np.linalg.inv(affine),
        spacing=np.ones(3), voxel_mm3=1.,
        regions=[{'id': i, 'name': n, 'material': m, 'target': m == 'tumor'}
                 for i, (n, _, m) in enumerate(specs, 1)],
        properties={'hostRehearsalV1': {'layers': [{'name': n, 'role': r, 'provenance':
                                                    'simulated' if r == 'tumour_rim' else 'estimated'}
                                                   for n, r, _ in specs]}},
        points=lambda cells: np.column_stack(np.unravel_index(cells, labels.shape)) + affine[:3, 3])


def plan(scene, occupancy, **kwargs):
    surface = exposed_surface_z(scene, occupancy)
    return plan_corridor(scene, surface, opening=lambda x, y: np.hypot(x, y) <= 4., **kwargs)


def test_private_residual_cannot_change_treatment_or_stop():
    scene = host()
    occupied = scene.labels != 0
    removed = occupied.copy()
    removed[scene.labels == 3] = False
    before = plan(scene, occupied)
    after = plan(scene, removed)
    assert np.array_equal(exposed_surface_z(scene, occupied), exposed_surface_z(scene, removed))
    assert before[2] == after[2]
    assert json.loads(json.dumps(after[2], allow_nan=False)) == after[2]
    strokes = before[1]
    assert 3 <= len(strokes) <= 11
    assert strokes[0]['kind'] == 'corticotomy' and strokes[-1]['kind'] == 'margin'
    assert strokes[-1]['power'] < strokes[1]['power'] and 'debulk' in {s['kind'] for s in strokes}
    assert before[2]['targetEvidence'] == {'Tumour rim': 'simulated'}
    assert 'unknown' in before[2]['functionalEvidence']
    assert before[2]['expectedDepthLandmarks'][0]['expectedLayer'] == 'Cortex'
    assert before[2]['expectedDepthLandmarks'][-1]['nearbyTract']['name'] == 'Arcuates (tract)'
    for first, second in zip(strokes, after[1], strict=True):
        assert np.allclose(first['poses'], second['poses'])
        assert np.allclose(first['exit'], second['exit'])


def test_every_working_sweep_avoids_source_vessels_and_tracts_and_leaves_deep_pole():
    from resectionlab.geometry import GeometryScene, capsule_voxel_indices
    scene = host()
    _, strokes, assessment = plan(scene, scene.labels != 0)
    grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)
    assert strokes and assessment['minimumEstimatedToolClearanceMm'] >= assessment['navigationAllowanceMm']
    for stroke in strokes:
        start = stroke['approach']
        for end, _ in stroke['poses'][1:]:
            cells = capsule_voxel_indices(grid, start, end, TIP_MM + assessment['navigationAllowanceMm'])
            assert not np.isin(scene.labels[tuple(cells.T)], [4, 5]).any()
            start = end
        assert stroke['poses'][-1][0][2] > -24.  # estimated deep pole is -32 mm


def test_overlapping_preoperative_bundle_vetoes_a_route_even_inside_tumour_material():
    scene = host()
    occupied = scene.labels != 0
    assert plan(scene, occupied)[1]
    protected = np.flatnonzero(scene.labels.ravel() == 3)
    runs = np.split(protected, np.flatnonzero(np.diff(protected) > 1) + 1)
    scene.properties['hostTractMembershipV1'] = {
        'frame': 'source-working-grid', 'regions': {'Arcuates (tract)': [[int(run[0]), len(run)] for run in runs]}}
    pivot, strokes, assessment = plan(scene, occupied)
    assert pivot is None and strokes == []
    assert 'overlaps' in assessment['tractCoverage'] and 'No exposed corridor' in assessment['stopReason']


def test_opening_diagnostic_reports_the_structure_at_the_guarded_boundary():
    scene = host()
    surface, axis = np.array([0., 0., -3.5]), np.array([0., 0., -1.])
    compartments = PreoperativeAnatomy(scene)
    refusals = {}
    assert compartments.working_line(surface, axis, 2., core_depth=16., refusals=refusals) is not None
    assert not refusals
    scene.labels[20, 20, 35] = 5
    compartments = PreoperativeAnatomy(scene)
    assert compartments.working_line(surface, axis, 2., core_depth=16., refusals=refusals) is None
    assert refusals == {'structureBeforeLesion: Vein': 1}


def test_no_visible_access_or_uncertainty_larger_than_the_lesion_abstains():
    scene = host()
    occupied = scene.labels != 0
    occupied[:, :, -1] = True
    assert not plan(scene, occupied)[1]
    assert not plan(scene, scene.labels != 0, navigation_allowance_mm=30.)[1]
    with pytest.raises(ValueError, match='finite and nonnegative'):
        plan(scene, scene.labels != 0, navigation_allowance_mm=np.nan)


def test_obstruction_over_a_neighbouring_column_blocks_the_tip_envelope():
    scene = host()
    occupied = scene.labels != 0
    occupied[:, :, -1] = True
    occupied[20, 20, -1] = False
    assert not plan(scene, occupied)[1]


def test_superficial_route_stops_before_overlapping_bundle_and_declines_deep_treatment():
    from resectionlab.geometry import GeometryScene, capsule_voxel_indices
    scene = host()
    x, y, z = np.indices(scene.shape) - np.array([20, 20, 40])[:, None, None, None]
    scene.labels[np.isin(scene.labels, [3, 4, 5])] = 2
    scene.labels[(z >= -32) & (z <= -12) & (x*x + y*y <= 11**2)] = 3
    bundle = (z == -21) & (x*x + y*y <= 18**2)
    scene.properties['hostTractMembershipV1'] = {
        'frame': 'source-working-grid',
        'regions': {'test bundle': [[int(i), 1] for i in np.flatnonzero(bundle)]}}
    _, strokes, report = plan(scene, scene.labels != 0)
    assert report['strategy'] == 'superficial-rim-decompression'
    assert 'No assessed central route' in report['declinedAlternative']
    assert report['nearestNamedStructure'] == 'test bundle'
    grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)
    for stroke in strokes:
        end = stroke['poses'][-1][0]
        protected = capsule_voxel_indices(grid, stroke['approach'], end, TIP_MM + report['navigationAllowanceMm'])
        assert not bundle[tuple(protected.T)].any()
        if stroke['kind'] == 'margin':
            tip = capsule_voxel_indices(grid, end, end, TIP_MM)
            assert np.all(scene.labels[tuple(tip.T)] == 3)
