"""Operative rehearsal on a host head: provenance, geometry, admission and instrument revision 3.

A small layered sphere stands in for a prepared host study, so these checks run
without the owner's drive.
"""
from __future__ import annotations

from dataclasses import replace
import math

import numpy as np
import pytest
from scipy import ndimage

from resectionlab.core import CaseData, SourceRef, semantic_digest, thaw_json
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab import surgical_host_rehearsal as host
from resectionlab.surgical_scene import from_case

LAYERS = {
    'skin': {'kind': 'context', 'label': 'Skin · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'subcutaneous': {'kind': 'context', 'label': 'Other-Tissues · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'cortical': {'kind': 'skull', 'label': 'Bone-Cortical · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'cancellous': {'kind': 'skull', 'label': 'Bone-Cancellous · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'csf': {'kind': 'context', 'label': 'CSF · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'cortex': {'kind': 'brain', 'label': 'Left-Cerebral-Cortex · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'white': {'kind': 'brain', 'label': 'Left-Cerebral-White-Matter · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'rim': {'kind': 'tumor', 'label': 'Synthetic Rim · GENERATED', 'provenance': 'simulated'},
    'core': {'kind': 'tumor', 'label': 'Synthetic Core · GENERATED', 'provenance': 'simulated'},
}


def sphere_host(*, synthetic=True, layers=LAYERS):
    """A layered head of 75 mm radius with a tumour under its vertex, on a 1.5 mm RAS grid."""
    spacing, size = 1.5, 112
    affine = np.diag([spacing, spacing, spacing, 1.])
    affine[:3, 3] = -spacing * (size - 1) / 2
    axis = np.arange(size) * spacing + affine[0, 3]
    x, y, z = np.meshgrid(axis, axis, axis, indexing='ij')
    r = np.sqrt(x * x + y * y + z * z)
    tumour = np.sqrt(x * x + y * y + (z - 44.) ** 2)
    masks = {
        'skin': (r <= 75.) & (r > 72.), 'subcutaneous': (r <= 72.) & (r > 68.),
        'cortical': ((r <= 68.) & (r > 65.)) | ((r <= 62.) & (r > 60.)), 'cancellous': (r <= 65.) & (r > 62.),
        'csf': (r <= 60.) & (r > 58.5), 'cortex': (r <= 58.5) & (r > 55.), 'white': r <= 55.,
        'rim': (tumour <= 11.) & (tumour > 6.), 'core': tumour <= 6.,
    }
    healthy = {name: masks[name].copy() for name in ('cortex', 'white')}
    for name in ('cortex', 'white'):
        masks[name] &= tumour > 11.
    masks = {name: mask for name, mask in masks.items() if name in layers}
    metadata = {'anatomy_layers': {name: dict(layers[name]) for name in masks},
                'is_synthetic': synthetic, 'display_label': 'layered sphere host'}
    if synthetic:
        metadata.update(split={'role': 'DEVELOPMENT'}, data_case={'classification': 'synthetic_scenario_on_test_host'})
    mri = np.zeros((size,) * 3, dtype=np.float32)
    for value, name in enumerate(masks, 1):
        mri[masks[name]] = value / 10.
    return CaseData(case_id='sphere-host', revision=1, affine=affine, mri=mri, compartments=masks,
                    source_refs=(SourceRef('layered-sphere', 'synthetic://test/layered-sphere', provenance='simulated'),),
                    metadata=metadata, source_compartments={**masks, **healthy})


@pytest.fixture(scope='module')
def built():
    case = sphere_host()
    derived, scene, landmarks = host.build_host_rehearsal(case)
    return case, derived, scene, landmarks


def test_layer_roles_follow_declared_kind_and_label():
    assert host.host_role('x', {'kind': 'tumor', 'label': 'Core'}) == 'tumour_core'
    assert host.host_role('x', {'kind': 'tumor', 'label': 'Rim'}) == 'tumour_rim'
    assert host.host_role('x', {'kind': 'skull', 'label': 'Bone-Cancellous'}) == 'cancellous_bone'
    assert host.host_role('x', {'kind': 'skull', 'label': 'Bone-Cortical'}) == 'cortical_bone'
    assert host.host_role('x', {'kind': 'context', 'label': 'Skin'}) == 'skin'
    assert host.host_role('x', {'kind': 'context', 'label': 'CSF'}) == 'csf'
    assert host.host_role('x', {'kind': 'brain', 'label': 'Left-Cerebral-Cortex'}) == 'cortex'
    assert host.host_role('x', {'kind': 'vessels', 'label': 'MRA vessels · vesselFM'}) == 'angiography_vessel'
    assert host.host_role('x', {'kind': 'tract', 'label': 'CSTs'}) == 'tract'
    assert host.host_role('brain', {'kind': 'brain', 'label': 'overview'}) is None
    roles, tracts, provenance = host.host_roles(sphere_host())
    assert {'skin', 'subcutaneous', 'cortical_bone', 'cancellous_bone', 'csf', 'cortex', 'white',
            'tumour_rim', 'tumour_core'} <= set(roles) and not tracts
    # Tumour provenance follows its source layer, not a hard-coded 'generated'.
    assert provenance['tumour_rim'] == 'simulated' and provenance['cortex'] == 'estimated'


@pytest.mark.parametrize('missing,named', [('skin', 'scalp or skin'), ('cortical', 'skull')])
def test_missing_scalp_or_skull_is_named_never_invented(missing, named):
    layers = {name: row for name, row in LAYERS.items() if name not in (missing, 'cancellous')}
    with pytest.raises(ValueError, match='HOST_REHEARSAL_MISSING_ANATOMY: .*' + named):
        host.host_roles(sphere_host(layers=layers))


def test_entry_is_the_short_convexity_corridor_and_the_frame_is_outward():
    case = sphere_host()
    roles, _, _ = host.host_roles(case)
    entry = host.plan_entry(case, roles)
    assert np.dot(entry['outwardRasUnit'], [0., 0., 1.]) > .97
    assert entry['depthMm'] == pytest.approx(75. - 44., abs=3.)
    shape, affine, centre = host.working_frame(entry)
    rotation = affine[:3, :3]
    assert np.allclose(rotation.T @ rotation, np.eye(3))
    assert np.allclose(rotation[:, 2], entry['outwardRasUnit'])
    assert np.allclose(rotation[:, :2].T @ rotation[:, 2], 0.)
    assert np.allclose(affine[:3, :3] @ centre + affine[:3, 3], entry['entryRasMm'])


def test_built_scene_declares_provenance_and_face_connected_bodies(built):
    case, derived, scene, landmarks = built
    value = host.declaration(scene)
    assert value['sourceClass'] == 'synthetic_scenario_on_test_host' and value['role'] == 'DEVELOPMENT'
    layers = {row['name']: row['provenance'] for row in value['layers']}
    assert layers['Dura (assumed)'] == 'assumed' and layers['Tumour rim'] == 'simulated'
    assert layers['Skull cortical bone'] == 'estimated'
    assert {'Epidural plane under the craniotomy (assumed)', 'Subgaleal plane under the scalp flap (assumed)'} \
        <= set(value['freeSpaceMemberships'])
    exposure = scene.properties['operativeExposureV1']
    assert exposure['instrumentGeometryRevision'] == 3
    assert scene.properties['cusaV3']['capacityMm3PerSecond'] == host.HOST_CUSA_MM3_PER_SECOND
    assert scene.properties['cusaV3']['provenance']['kind'] == 'assumed-research'
    for name in ('scalp', 'bone', 'dura'):
        mask = np.zeros(scene.shape, dtype=bool)
        mask.flat[exposure['bodies'][name]['cells']] = True
        assert ndimage.label(mask, structure=ndimage.generate_binary_structure(3, 1))[1] == 1, name
    # The dura lies under the bone flap, never outside the calvarium, stripped
    # from its inner table by the one-cell interior plane.
    dura = np.zeros(scene.shape, dtype=bool)
    dura.flat[exposure['bodies']['dura']['cells']] = True
    bone = np.zeros(scene.shape, dtype=bool)
    bone.flat[exposure['bodies']['bone']['cells']] = True
    gaps = [bone[i, j].nonzero()[0].min() - dura[i, j].nonzero()[0].max()
            for i, j in zip(*np.nonzero(dura.any(axis=2) & bone.any(axis=2)))]
    assert gaps and min(gaps) >= 1 + host.EPIDURAL_INTERIOR_MM


def test_bone_anchors_reach_bone_the_kerf_keeps(built):
    """Each bone anchor's first seam edge reaches flap-free bone beyond the kerf within 2-4 mm, as fixation requires."""
    _, _, scene, landmarks = built
    body = scene.properties['operativeExposureV1']['bodies']['bone']
    flap, port = set(body['cells']), set(body['portCells'])
    bone_ids = {r['id'] for r in scene.regions if r['material'] == 'bone'}
    inverse = np.asarray(scene.inverse)
    centre = inverse[:3, :3] @ landmarks['entryCenterRasMm'] + inverse[:3, 3]
    sides = set()
    for cell in body['anchorCells']:
        seam = next(edge for edge in body['seamEdges'] if edge[0] == cell)
        origin, stationary = scene.points(seam)
        found = []
        for distance in (2., 3., 4.):
            ijk = np.rint(inverse[:3, :3] @ (origin + (stationary - origin) * distance) + inverse[:3, 3]).astype(int)
            index = int(np.ravel_multi_index(ijk, scene.shape))
            radial = math.hypot(*(ijk[:2] - centre[:2])) * scene.spacing[0]
            found.append(index not in flap and index not in port and int(scene.labels.flat[index]) in bone_ids
                         and radial >= landmarks['boneRadiusMm'] + host.KERF_CLEAR_MM)
        assert any(found)
        sides.add(np.sign(np.unravel_index(cell, scene.shape)[0] - centre[0]))
    assert sides == {-1., 1.}


def test_declaration_is_validated(built):
    _, derived, scene, _ = built
    metadata = thaw_json(derived.metadata)
    metadata['surgical_properties']['hostRehearsalV1']['schema'] = 'other'
    tampered = from_case(replace(derived, metadata=metadata), scene.regions)
    with pytest.raises(ValueError, match='HOST_REHEARSAL_INVALID_DECLARATION'):
        host.declaration(tampered)
    metadata = thaw_json(derived.metadata)
    metadata['surgical_properties']['hostRehearsalV1']['layers'].pop()
    with pytest.raises(ValueError, match='HOST_REHEARSAL_LAYER_DECLARATION_MISMATCH'):
        host.declaration(from_case(replace(derived, metadata=metadata), scene.regions))


def _without_declaration(derived, scene):
    """The same operative scene as an acquired-class source with no provenance declaration."""
    metadata = thaw_json(derived.metadata)
    del metadata['surgical_properties']['hostRehearsalV1']
    metadata.update(is_synthetic=False, split=None, data_case={'source_subject': 'acquired-test-subject'})
    case = replace(derived, case_id='acquired-operative-test', metadata=metadata)
    return case, from_case(case, scene.regions)


def test_engine_admits_any_operative_reconstruction(built):
    _, derived, scene, _ = built
    engine = SurgicalEngine(scene)
    assert engine._operative_tool_revision == 3
    assert engine.state['operativeInstrumentCatalogHash'] == semantic_digest(
        __import__('resectionlab.surgical_tools', fromlist=['catalog']).catalog(operative=3))
    acquired_case, acquired = _without_declaration(derived, scene)
    assert host.declaration(acquired) is None
    engine = SurgicalEngine(acquired)
    outcome = engine.step({'slot': 'right', 'operation': 'inspect', 'duration': .1})
    assert outcome['status'] == 'accepted'


def test_practice_binds_the_scene_own_tumour_regions(built):
    from resectionlab.surgical_practice import source_binding
    _, derived, scene, _ = built
    for case, operative in [(derived, scene), _without_declaration(derived, scene)]:
        engine = SurgicalEngine(operative)
        snapshot = engine.snapshot()
        record = {'branchId': 'main', 'branches': {'main': snapshot}}
        binding = source_binding(engine, operative.source['caseHash'], snapshot, record)
        assert [row['name'] for row in binding['targetBinding']['regions']] == ['Tumour rim', 'Tumour core']


def test_table_frame_round_trip(built):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from host_rehearsal_frame import TableFrame
    from scipy.spatial.transform import Rotation
    _, _, scene, landmarks = built
    frame = TableFrame(scene)
    assert np.allclose(frame.point(landmarks['entryCenterRasMm']), 0., atol=1e-9)
    assert np.allclose(frame.vector(landmarks['outwardRasUnit']), [0., 0., 1.])
    point = [3., -7., 11.]
    assert np.allclose(frame.point(frame.ras_point(point)), point)
    q = Rotation.from_euler('xyz', [.3, -.2, 1.1]).as_quat()
    back = frame.quaternion(frame.ras_quaternion(q))
    assert Rotation.from_quat(back).approx_equal(Rotation.from_quat(q), atol=1e-9)


def test_operative_scenario_uses_source_anatomy_separately_from_assumed_laws(built):
    import sys
    from pathlib import Path
    from resectionlab import surgical_vessel_bleeding as bleeding
    from resectionlab.surgical_position import describe_position

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from host_rehearsal_actions import site_up_position
    original, _, historical, _ = built
    metadata = thaw_json(original.metadata)
    metadata['anatomy_layers'].update({
        'tract': {'kind': 'tract', 'label': 'CSTs', 'provenance': 'estimated'},
        'vessel': {'kind': 'vessels', 'label': 'MRA vessels', 'provenance': 'estimated'},
    })
    tract = np.zeros(original.mri.shape, bool)
    tract[55:57, 55:57, 76:94] = True
    vessel = np.zeros_like(tract)
    vessel[59, 60, 73:90] = True
    case = replace(original, compartments={**original.compartments, 'tract': tract & ~original.compartments['rim'],
                                           'vessel': vessel},
                   source_compartments={**original.source_compartments, 'tract': tract, 'vessel': vessel},
                   metadata=metadata)
    derived, scene, marks = host.build_host_rehearsal(case, operative_scenario=True)
    assert derived.case_id.endswith('-v3') and historical.source['caseId'].endswith('-v2')
    assert 'cusaV4' not in historical.properties and 'cusaV3' not in scene.properties
    for name in ('cusaV4', 'suctionTractionV1', 'surgicalInjuryV1', 'functionalMappingV1',
                 'brainShiftV1', 'navigationV1', 'vesselBleedingV1'):
        assert name in scene.properties
    segments = scene.properties['vesselBleedingV1']['segments']
    assert segments and {s['kind'] for s in segments} == {'uncertain'}
    cells = bleeding.cells_from_runs(scene.properties['hostTractMembershipV1']['regions']['CSTs (tract)'])
    tumour = [r['id'] for r in scene.regions if r['target']]
    assert np.isin(scene.labels.flat[cells], tumour).any()
    assert 'patient function' in host.declaration(scene)['unknown']
    engine = SurgicalEngine(scene)
    assert engine.metrics()['bloodLossMm3'] == 0.
    observations = engine.view()['operatorObservationV1']
    assert observations['stateId'] == engine.state_id
    assert observations['navigation'] is None and observations['mapping'] == {}
    assert observations['fieldInspection'] is None and observations['surfaceSurvey'] is None
    posture = site_up_position(marks['outwardRasUnit'])
    gravity = np.asarray(describe_position(posture)['gravityRasMPerS2'])
    assert np.dot(gravity / np.linalg.norm(gravity), marks['outwardRasUnit']) == pytest.approx(-1.)
    action = {'slot': 'right', 'operation': 'position', 'duration': .1, 'position': posture}
    result = engine.step(action)
    assert result['status'] == 'accepted' and any(e['kind'] == 'patient_position' for e in result['events'])
    restored = SurgicalEngine.restore(scene, engine.snapshot(), force_verify=True)
    assert restored.state_id == engine.state_id and restored.actions == engine.actions


def test_survey_supplies_only_observed_visible_surface_depths(built):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from host_rehearsal_actions import _observed_heights
    from host_rehearsal_frame import TableScene, TableFrame
    _, _, scene, _ = built
    table = TableScene(scene, TableFrame(scene))
    heights = _observed_heights(table, {'columns': [[20, 20, 3], [20, 21, None]]})
    assert heights[20, 20] == pytest.approx(table.affine[2, 3] + 3 * table.spacing[2])
    assert np.isfinite(heights).sum() == 1 and np.isnan(heights[20, 21])


def test_visible_preentry_comparison_needs_the_same_unobscured_columns(monkeypatch):
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    shape = (8, 8, 8)
    scene = SimpleNamespace(shape=shape, points=lambda cells: np.array(np.unravel_index(cells, shape)).T)
    frame = SimpleNamespace(ras_point=lambda p: [float(p[2]), float(p[0]), float(p[1])])
    live = SimpleNamespace(scene=scene, frame=frame)
    monkeypatch.setattr(actions, '_dural_opening', lambda _: lambda i, j: True)
    first = {'actionNumber': 10, 'elapsedSeconds': 1., 'columns': [[1, 1, 4], [1, 2, 4], [1, 3, 5], [3, 1, None]]}
    last = {'actionNumber': 19, 'elapsedSeconds': 7., 'columns': [[1, 1, 3], [1, 2, None], [1, 3, 5], [3, 1, 2]]}
    result = actions._surface_change(live, first, last, np.array([1., 1., 4.5]))
    assert result['intervalSeconds'] == 6.
    assert [row['column'] for row in result['exposedColumns']] == [[1, 1], [1, 3]]
    assert [row['changeRasMm'] for row in result['exposedColumns']] == [[-1., 0., 0.], [0., 0., 0.]]
    assert result['beforeAction'] == 10 and result['afterAction'] == 19


@pytest.mark.parametrize('unstable', [False, True])
def test_shifted_entry_is_replanned_and_remapped_before_cutting(monkeypatch, unstable):
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions
    import host_resection_plan as planner

    shape = (8, 8, 8)
    scene = SimpleNamespace(shape=shape, spacing=np.ones(3), affine=np.eye(4), inverse=np.eye(4),
                            properties={'navigationV1': {}}, points=lambda cells: np.array(np.unravel_index(cells, shape)).T)
    live = SimpleNamespace(scene=scene, rows=[], frame=SimpleNamespace(ras_point=lambda p: list(p)))
    decisions = []
    def step(label, action):
        live.rows.append({})
        decisions.append(action['assessment']['decision'])
    live.step = step
    right = SimpleNamespace(action=lambda *a: live.rows.append({}))
    surfaces = iter(([[2, 2, 4], [4, 2, 4]], [[2, 2, None], [4, 2, 4]],
                     [[2, 2, None], [4, 2, 3 if unstable else 4]]))
    def survey(*args, **kwargs):
        live.rows.append({})
        return {'columns': next(surfaces), 'elapsedSeconds': len(live.rows), 'actionNumber': len(live.rows)}
    monkeypatch.setattr(actions, '_survey', survey)
    monkeypatch.setattr(actions, '_dural_opening', lambda _: lambda x, y: True)
    monkeypatch.setattr(actions, '_corridor_note', lambda a: 'Compare the revised corridor.')
    obstacles = [object()]
    def plan(scene, heights, *, opening, obstacles, navigation_allowance_mm):
        assert len(obstacles) == 1 and opening(2., 2.) and navigation_allowance_mm == 2.
        x = 2 if np.isfinite(heights[2, 2]) else 4
        return [x, 2], [x], {'surfaceMm': [x, 2., heights[x, 2] + .5], 'strategy': 'central-decompression'}
    monkeypatch.setattr(planner, 'plan_corridor', plan)
    navigated, mapped = [], []
    monkeypatch.setattr(actions, '_navigation', lambda _, hand, site: navigated.append(site[0]))
    def map_site(_, hand, site):
        mapped.append(site[0])
        return {'result': 'unknown'}
    monkeypatch.setattr(actions, '_map_cortex', map_site)
    if unstable:
        with pytest.raises(ValueError, match='stable visible entry'):
            actions._plan_mapped_corridor(live, right, obstacles, 2.)
        assert decisions == ['redirect', 'pause']
    else:
        assert actions._plan_mapped_corridor(live, right, obstacles, 2.) == [4]
        assert decisions == ['redirect', 'continue']
    assert navigated == mapped == [2., 4.]


def test_margin_reason_depends_on_available_evidence():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from host_rehearsal_actions import _margin_decision
    nav = {'imageRegion': {'material': 'tumor'}, 'registration': {'declaredTargetErrorRmsMm': 2.}}
    unknown = {'result': 'unknown', 'tracts': []}
    assert _margin_decision(nav, unknown)[0] == 'uncertain-margin'
    assert _margin_decision({**nav, 'imageRegion': {'material': 'vessel'}}, unknown)[0] == 'vascular-risk'
    assert _margin_decision(nav, {**unknown, 'tracts': [{'estimatedDistanceMm': 1.}]})[0] == 'functional-risk'


@pytest.mark.parametrize('profile_version, shifted, continuum, revised', [
    (2, True, False, True),
    (1, True, False, False),
    (2, False, False, False),
    (2, True, True, False),
])
def test_new_frazier_grip_uses_the_same_policy_after_resuming(monkeypatch, profile_version, shifted, continuum, revised):
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock
    from resectionlab import surgical_suction_traction as traction

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions
    import host_resection_plan as planner

    properties = {'navigationV1': {'registration': {'targetRegistrationErrorRmsMm': .5}},
                  traction.PROPERTY: {'schema': traction.SCHEMA if profile_version == 2 else traction.LEGACY_SCHEMA}}
    if shifted:
        properties['brainShiftV1'] = {}
    if continuum:
        properties['brainContinuumV1'] = {}
    scene = SimpleNamespace(shape=(1, 1, 1), spacing=np.ones(3), properties=properties,
                            points=lambda _: np.array([[-4., 0., 0.]]))
    anatomy = SimpleNamespace(cerebral_top=np.zeros((1, 1)), risk_distance=np.full(scene.shape, 20.), cell_slack=.5)
    monkeypatch.setattr(planner, 'PreoperativeAnatomy', lambda _: anatomy)
    monkeypatch.setattr(actions, '_dural_opening', lambda _: lambda x, y: True)
    monkeypatch.setattr(actions, '_survey', lambda *_, **_kwargs: {'columns': [[0, 0, 0]]})
    centre = np.zeros(3)
    margin = {'poses': [(centre, np.array([0., 0., -1.]))]}
    expected = {'aspiration': .2, 'flowMm3PerSecond': 12.}
    if revised:
        expected[traction.SHIFT_REVISION_PARAMETER] = traction.HOLD_FRAME_REVISION
    for resume in (None, 'after-cusa'):
        hand = Mock()
        live = SimpleNamespace(scene=scene, resume=resume)
        assert actions._support_lip(live, hand, margin, centre)
        activation, = (call for call in hand.action.call_args_list if call.args[1] == 'activate')
        assert activation.kwargs['parameters'] == expected


@pytest.mark.parametrize('trial, operations, witness, supported', [
    ('gap', ['move', 'activate', 'apply', 'deactivate'], 'unseated', False),
    ('stale', ['move', 'activate', 'apply', 'deactivate'], 'unseated', False),
    ('receipt-only', ['move', 'activate', 'apply', 'deactivate'], 'unseated', False),
    ('released', ['move', 'activate', 'move', 'apply', 'deactivate'], 'support-lost', False),
    ('public-hold', ['move', 'activate', 'move'], 'engaged-after-move', True),
])
def test_checked_frazier_uses_the_accepted_public_grip(monkeypatch, trial, operations, witness, supported):
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock
    from resectionlab import surgical_suction_traction as traction

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions
    import host_resection_plan as planner

    properties = {'navigationV1': {'registration': {'targetRegistrationErrorRmsMm': .5}},
                  traction.PROPERTY: {'schema': traction.SCHEMA, 'acquisitionRevision': traction.ACQUISITION_REVISION}}
    scene = SimpleNamespace(shape=(1, 1, 1), spacing=np.ones(3), properties=properties,
                            points=lambda _: np.array([[-4., 0., 0.]]))
    anatomy = SimpleNamespace(cerebral_top=np.zeros((1, 1)), risk_distance=np.full(scene.shape, 20.), cell_slack=.5)
    monkeypatch.setattr(planner, 'PreoperativeAnatomy', lambda _: anatomy)
    monkeypatch.setattr(actions, '_dural_opening', lambda _: lambda x, y: True)
    monkeypatch.setattr(actions, '_survey', lambda *_, **_kwargs: {'columns': [[0, 0, 0]]})
    live = SimpleNamespace(scene=scene, rows=[])
    hand = Mock(side='left')
    seen = []

    def step(_label, operation, *_args, **_kwargs):
        seen.append(operation)
        events = []
        if operation == 'activate' and trial == 'receipt-only':
            events.append({'kind': 'suction_hold_created'})
        public_hold = ((operation == 'activate' and trial in ('stale', 'released', 'public-hold'))
                       or (operation == 'move' and len(seen) > 1 and trial == 'public-hold'))
        state = str(len(seen))
        live.view = {'stateId': state, 'operatorObservationV1': {
            'stateId': 'previous' if trial == 'stale' else state,
            'suctionGrip': {'left': {'engaged': public_hold}}}}
        live.rows.append({'events': events})
        return {'status': 'accepted', 'events': events}

    hand.action.side_effect = step
    centre = np.zeros(3)
    margin = {'poses': [(centre, np.array([0., 0., -1.]))]}
    assert actions._support_lip(live, hand, margin, centre) is supported
    assert seen == operations
    assert [row['suctionSupport']['status'] for row in live.rows if 'suctionSupport' in row][-1] == witness
    assert hand.withdraw.call_count == int(not supported)
    if 'apply' in operations:
        give_up, = (call for call in hand.action.call_args_list if call.args[1] == 'apply')
        assert give_up.kwargs['parameters'] == {'aspiration': 0.}


@pytest.mark.parametrize('observed_z, refreshed_z, material, proceed, reason', [
    (0., 0., 'tumor', True, 'uncertain-margin'),
    (None, 0., 'tumor', False, 'field-visibility'),
    (1., 0., 'tumor', False, 'uncertain-margin'),
    (0., 1., 'tumor', False, 'uncertain-margin'),
    (0., 0., 'vessel', False, 'vascular-risk'),
])
def test_unseated_suction_requires_a_fresh_stable_face(monkeypatch, observed_z, refreshed_z, material, proceed, reason):
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    observations = iter(None if z is None else np.array([0., 0., z]) for z in (observed_z, refreshed_z))
    monkeypatch.setattr(actions, '_inspect_wall', lambda *_: next(observations))
    monkeypatch.setattr(actions, '_navigation', lambda *_: {'imageRegion': {'material': material},
                                                            'registration': {'declaredTargetErrorRmsMm': 1.}})
    mapping = {'imageAssociation': 'registered-preoperative', 'result': 'unknown', 'tracts': []}
    monkeypatch.setattr(actions, '_probe_contact', lambda *_: mapping)
    live = SimpleNamespace(scene=SimpleNamespace(spacing=np.ones(3)))
    right = Mock()
    decision, observed, _ = actions._reassess_unassisted_wall(live, right, np.zeros(3), np.zeros(3))
    assert decision is proceed
    assert observed == reason
    assert right.prepare.called is (observed_z == 0. and material == 'tumor')


@pytest.mark.parametrize('wall_after_suction', [0., 1.])
def test_host_repass_clears_the_unseated_left_hand_before_any_right_pass(monkeypatch, wall_after_suction):
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock
    from resectionlab import surgical_suction_traction as traction

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    direction = np.array([0., 0., -1.])
    margin = {'poses': [(np.zeros(3), direction)], 'power': .3}
    props = {'navigationV1': {}, traction.PROPERTY: {'schema': traction.SCHEMA, 'acquisitionRevision': 1}}
    live = SimpleNamespace(scene=SimpleNamespace(properties=props, spacing=np.ones(3)),
                           rows=[{'proposedMarginStroke': margin, 'events': []}])
    left, right = Mock(side='left'), Mock(side='right')
    inspections = iter((0., wall_after_suction, wall_after_suction))
    ordered = []

    def inspect(*_):
        ordered.append('inspect-wall')
        return np.array([0., 0., next(inspections)])

    def navigate(*_):
        ordered.append('navigation')
        return {'imageRegion': {'material': 'tumor'}, 'registration': {'declaredTargetErrorRmsMm': 1.}}

    def stimulate(*_):
        ordered.append('probe')
        return {'imageAssociation': 'registered-preoperative', 'result': 'unknown'}

    def unseated(*_):
        ordered.append('suction-cleared')
        live.rows.append({'events': [], 'suctionSupport': {'status': 'unseated'}})
        return False

    def cusa(engine, hand, strokes, *, support_available):
        assert engine is live and hand is right and strokes == [margin]
        assert support_available is None
        ordered.append('bounded-cusa-pass')
        return {}

    monkeypatch.setattr(actions, '_return_assistant', lambda *_: None)
    monkeypatch.setattr(actions, '_cavity_centre', lambda _: np.zeros(3))
    monkeypatch.setattr(actions, '_inspect_wall', inspect)
    monkeypatch.setattr(actions, '_navigation', navigate)
    monkeypatch.setattr(actions, '_probe_contact', stimulate)
    monkeypatch.setattr(actions, '_support_lip', unseated)
    monkeypatch.setattr(actions, '_cusa_strokes', cusa)
    actions._repass(live, {}, left, right)
    assert ordered[:5] == ['inspect-wall', 'navigation', 'probe', 'suction-cleared', 'inspect-wall']
    expected = ['navigation', 'probe', 'inspect-wall', 'bounded-cusa-pass'] if wall_after_suction == 0. else []
    assert ordered[5:] == expected
    assert live.rows[-1]['marginDecision']['decision'] == 'stop'


def test_cusa_stops_at_the_first_action_boundary_after_support_loss(monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    tool = SimpleNamespace(slot={'position': [0., 0., 0.]})
    motions = []

    def perform(hand, _label, operation, _duration, *, path, parameters):
        assert operation == 'apply'
        motions.extend(path)
        hand.slot['position'] = path[-1]['position']
        return {'status': 'accepted', 'events': [{'kind': 'suction_hold_released', 'slot': 'left'}]}

    monkeypatch.setattr(actions, '_attempt', perform)
    points = [actions.pose([i, 0., 0.], actions.DOWN) for i in range(3)]
    counts = {}
    reached = actions._active(tool, 'Sample the wall', points, [0., 0., 0.], {'power': .3}, counts,
                              max_seconds=25., max_poses=1, support_available=lambda: not motions)
    assert reached == 2
    assert motions == [points[1]]
    assert counts['supportLost'] is True


def test_supported_cusa_splits_power_at_the_planned_speed(monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    tool = SimpleNamespace(slot=actions.pose([0., 0., 0.], actions.DOWN))
    sampled = []

    def perform(hand, _label, operation, duration, *, path, parameters):
        assert operation == 'apply' and len(path) == 1 and parameters == {'power': .3}
        hand.slot = path[-1]
        sampled.append((duration, hand.slot['position'][0]))
        return {'status': 'accepted', 'events': []}

    monkeypatch.setattr(actions, '_attempt', perform)
    points = [actions.pose([i, 0., 0.], actions.DOWN) for i in (0., 3.)]
    nominal = 5.
    work = (nominal - .15) * (actions.CUSA_RATE * .3) / 1.5
    assert actions._active(tool, 'Sample the wall', points, [0., work], {'power': .3}, {},
                           max_seconds=25., max_poses=150, support_available=lambda: True) == 2
    assert [duration for duration, _ in sampled] == pytest.approx([2., 2., 1.])
    assert [x for _, x in sampled] == pytest.approx([1.2, 2.4, 3.])


def test_axial_suction_refuses_a_visible_pool_in_a_narrow_slot():
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from host_rehearsal_actions import AxialFieldAccess

    scene = SimpleNamespace(shape=(17, 17, 24), spacing=np.ones(3), affine=np.eye(4), inverse=np.eye(4))
    frame = SimpleNamespace(point=lambda p: p)
    def grid(slot):
        columns = [[i, j, 4 if not slot or (i, j) == (8, 8) else 12] for i in range(17) for j in range(17)]
        return {'columns': columns, 'pools': [{'ij': [8, 8], 'topRasMm': [8., 8., 5.]}]}
    positive = AxialFieldAccess(scene, frame, grid(False))
    negative = AxialFieldAccess(scene, frame, grid(True))
    fluid = np.array([8., 8., 5.])
    assert positive.suction_tip(fluid)[2] > fluid[2]
    assert negative.suction_tip(fluid) is None
    # Closed dressing jaws may touch an adjacent coplanar visible surface.
    # The sphere and the insulated arms still require their own clear route.
    assert positive.admits('dressing_forceps', np.array([8., 8., 4.5]), working_contact=[8, 8, 4])
    # A thin electrode still has an insulated fork. Both its arms must clear
    # the surrounding walls; a single visible ray does not admit the hand.
    assert negative.admits('bipolar_forceps', np.array([8., 8., 4.2]), working_contact=[8, 8, 4]) is False


def test_quiet_visible_bed_is_assessed_without_manufacturing_bleeding(monkeypatch):
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions
    reading = {'kind': 'surface-fluid-inspection', 'actionNumber': 7, 'before': {'mixedFluidMm3': 0.},
               'after': {'mixedFluidMm3': 0., 'centerObscured': False}}
    live = SimpleNamespace(scene=SimpleNamespace(voxel_mm3=1.), rows=[{}], view={'observations': [reading]},
                           frame=SimpleNamespace(ras_point=lambda point: point.tolist()))
    monkeypatch.setattr(actions, '_cavity_centre', lambda _: np.zeros(3))
    monkeypatch.setattr(actions, '_survey', lambda *_, **kwargs: {})
    monkeypatch.setattr(actions, '_visible_pools', lambda *_: {})
    monkeypatch.setattr(actions, '_inspect_refill', lambda *_: (reading, {}, {}))
    actions._local_haemostasis(live, None, None)
    result = live.rows[-1]['haemostasisReview']
    assert result['bipolarSitesTreated'] == 0
    assert result['localInspections'][0]['inspection'] == 7


def test_redistributed_mixed_fluid_requires_focal_reinspection_before_quiet(monkeypatch):
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    centre, focus = np.zeros(3), np.array([-1., 0., 0.])
    live = SimpleNamespace(scene=SimpleNamespace(voxel_mm3=1.), rows=[{}],
                           frame=SimpleNamespace(ras_point=lambda point: point.tolist()))
    monkeypatch.setattr(actions, '_cavity_centre', lambda _: centre)
    monkeypatch.setattr(actions, '_survey', lambda *_, **kwargs: {})
    monkeypatch.setattr(actions, '_visible_pools', lambda *_: {})
    cleared = []
    def clear(_, aim):
        cleared.append(aim.tolist())
        return 1.
    monkeypatch.setattr(actions, '_clear_pool', clear)
    looked = []
    def inspect(_, hand, aim, *, interval=2.):
        looked.append((aim.tolist(), interval))
        sample = {'mixedFluidMm3': 1.2, 'centerObscured': False}
        reading = {'actionNumber': len(looked), 'before': sample, 'after': sample}
        if len(looked) == 1:
            # One column gains 1 while the adjacent column loses 1.
            return reading, {(1, 1): (1.1, focus), (1, 2): (.1, centre)}, {(1, 1): 1., (1, 2): 0.}
        return reading, {}, {}
    monkeypatch.setattr(actions, '_inspect_refill', inspect)
    actions._local_haemostasis(live, None, None)
    result = live.rows[-1]['haemostasisReview']
    assert cleared == [focus.tolist()]
    assert looked == [(centre.tolist(), 2.), (focus.tolist(), 20.)]
    assert result['bipolarSitesTreated'] == 0
    assert result['localInspections'][0]['localFluidGainMm3'] == 0.
    assert result['localInspections'][0]['largestColumnGainMm3'] == 1.


@pytest.mark.parametrize('extended_gain,can_close', [(.83, True), (1.10, False)])
def test_dressed_margin_reports_slow_return_in_comparable_windows(monkeypatch, extended_gain, can_close):
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    point = [0., 0., 0.]
    live = SimpleNamespace(scene=SimpleNamespace(voxel_mm3=1., properties={}),
                           frame=SimpleNamespace(point=lambda p: p, ras_point=lambda p: p.tolist()))
    def margins(live, hand, face, history, pools, gains):
        history.extend([{'siteRasMm': point, 'inspection': 7, 'localFluidGainMm3': .85, 'largestColumnGainMm3': .38},
                        {'siteRasMm': [3., 0., 0.], 'inspection': 8, 'localFluidGainMm3': 0., 'largestColumnGainMm3': 0.}])
        return True
    monkeypatch.setattr(actions, '_check_uncovered_field', margins)
    def observe(live, hand, site, *, interval=2.):
        gain = extended_gain if interval == 20. else .08
        return ({'actionNumber': 10 if interval == 20. else 9, 'before': {'mixedFluidMm3': 2.},
                 'after': {'mixedFluidMm3': 2. + gain, 'centerObscured': False}}, {}, {(1, 1): .38})
    monkeypatch.setattr(actions, '_inspect_refill', observe)
    monkeypatch.setattr(actions, '_refilling_focus', lambda *a: None)
    observations = []
    assert actions._dressed_field_response(live, None, np.array(point), {}, {}, observations, set(), set()) is can_close
    assert observations[-1]['comparedWithInspection'] == 7
    assert observations[-1]['summedObservedGainMm3'] == pytest.approx(.85 + extended_gain)


@pytest.mark.parametrize('regions, per_column, change, quiet, status', [
    ((.85, .83), (.38, .38), None, False, 'observed-return'),
    ((.20, .30), (.10, .10), None, True, 'below-sampling-resolution'),
    ((.20, .30), (.52, .54), None, False, 'observed-return'),
    ((1.10, -.80), (.20, .10), None, False, 'observed-return'),
    ((.85, .83), (.38, .38), 'opaque', False, 'observed-return'),
    ((.10, .10), (.05, .05), 'opaque', False, 'changed-or-obscured-footprint'),
    ((.85, .83), (.38, .38), 'different-columns', False, 'changed-or-obscured-footprint'),
    ((.85, .83), (.38, .38), 'moved-bed', False, 'changed-or-obscured-footprint'),
    ((.85, .83), (.38, .38), 'time-gap', False, 'changed-or-obscured-footprint'),
    ((.85, .83), (.38, .38), 'intervening-action', False, 'changed-or-obscured-footprint'),
])
def test_opted_in_return_uses_contiguous_same_coverage_and_cumulative_gain(
        monkeypatch, regions, per_column, change, quiet, status):
    from pathlib import Path
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    live = SimpleNamespace(scene=SimpleNamespace(voxel_mm3=1.), frame=SimpleNamespace(ras_point=lambda p: p.tolist()))
    look = 0

    def inspect(_live, _hand, aim, *, interval):
        nonlocal look
        assert interval == 20.
        start = 100. + 20 * look + (1. if change == 'time-gap' and look == 1 else 0.)
        earlier = 2. + (regions[0] if look else 0.)
        initial = [[1, 1, 10], [1, 2, 10]]
        final = initial
        if look == 1:
            final = {'opaque': [[1, 1, 10], [1, 2, None]],
                     'different-columns': [[1, 1, 10], [1, 3, 10]],
                     'moved-bed': [[1, 1, 10], [1, 2, 11]]}.get(change, initial)
        sample = {'surfaceRasMm': aim.tolist(), 'centerObscured': False, 'centerHardwareOccluded': False}
        action_number = look + 10 + (1 if look == 1 and change == 'intervening-action' else 0)
        reading = {'aimRasMm': aim.tolist(), 'radiusMm': 3., 'actionNumber': action_number,
                   'before': {**sample, 'elapsedSeconds': start, 'mixedFluidMm3': earlier, 'assessableColumns': initial},
                   'after': {**sample, 'elapsedSeconds': start + 20., 'mixedFluidMm3': earlier + regions[look],
                             'assessableColumns': final}}
        gains = {(1, 2): per_column[look]}
        look += 1
        return reading, {}, gains

    monkeypatch.setattr(actions, '_inspect_refill', inspect)
    observed = []
    pair = actions._field_return_pair(live, None, np.zeros(3), observed)
    assert pair['quiet'] is quiet
    assert observed[-1]['returnAssessment'] == status
    assert observed[-1]['summedObservedGainMm3'] == pytest.approx(sum(regions))
    assert observed[-1]['largestRecurringColumnGainMm3'] == pytest.approx(sum(per_column))
    assert observed[-1]['comparedWithInspection'] == 10
    assert observed[0]['startElapsedSeconds'] == 100.
    assert observed[0]['endElapsedSeconds'] == 120.
    assert observed[-1]['betweenWindowGapSeconds'] == (1. if change == 'time-gap' else 0.)
    assert observed[-1]['visibleAtAllSampleEndpoints'] is (change is None)


@pytest.mark.parametrize('electrodes_seated, coverage_change, reduced_focus, close', [
    (False, None, False, False),
    (True, 'different-columns', True, False),
    (True, 'newly-visible-bed', True, False),
    (True, 'newly-obscured-bed', True, False),
    (True, 'changed-bed-depth', True, False),
    (True, None, False, False),
    (True, None, True, True),
])
def test_opted_in_dressed_response_requires_contact_and_same_site_remeasurement(
        monkeypatch, electrodes_seated, coverage_change, reduced_focus, close):
    from pathlib import Path
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    aim = np.zeros(3)
    live = SimpleNamespace(scene=SimpleNamespace(spacing=np.ones(3),
                           properties={'operativeExposureV1': {'fieldCompositionRevision': 1}}))
    pairs = []

    def measure(_live, _hand, at, observed):
        np.testing.assert_array_equal(at, aim)
        after_treatment = bool(pairs)
        record = {'inspection': 12 + 2 * after_treatment, 'summedObservedGainMm3': .3 if after_treatment else 1.68}
        observed.append(record)
        coverage = {(1, 1): 4, (1, 2): 4}
        if after_treatment and coverage_change == 'different-columns':
            coverage = {(1, 1): 4, (1, 3): 4}
        if (after_treatment and coverage_change == 'newly-obscured-bed'
                or not after_treatment and coverage_change == 'newly-visible-bed'):
            coverage[(1, 2)] = None
        if after_treatment and coverage_change == 'changed-bed-depth':
            coverage[(1, 2)] = 5
        visible = None not in coverage.values()
        gains = [{(1, 1): .1}, {(1, 1): .1}] if after_treatment and reduced_focus else [{(1, 1): .3}, {(1, 1): .4}]
        pair = {'aim': at, 'quiet': after_treatment and visible, 'returned': not after_treatment, 'record': record,
                'footprint': {'columns': coverage, 'unobscured': visible}, 'pools': {}, 'gains': gains}
        pairs.append(pair)
        return pair

    monkeypatch.setattr(actions, '_uncovered_field_sites', lambda *_: [aim])
    monkeypatch.setattr(actions, '_field_return_pair', measure)
    monkeypatch.setattr(actions, '_refilling_focus', lambda *_: ((1, 1), aim))
    monkeypatch.setattr(actions, '_contact_bipolar', lambda *_: electrodes_seated)
    observed, visited = [], set()
    assert actions._dressed_field_response(live, None, aim, {}, {}, observed, visited, set()) is close
    assert len(pairs) == 1 + int(electrodes_seated)
    assert visited == ({(1, 1)} if electrodes_seated else set())
    if electrodes_seated:
        expected = 'coverage-changed' if coverage_change else 'same-exposed-footprint'
        assert observed[-1]['treatmentComparison'] == expected


@pytest.mark.parametrize('field, gains, can_close', [
    ('one-layer', (.20, .30), True),
    ('undressable', (.85, .83), False),
    ('dressed', (.85, .83), False),
    ('dressed', (.20, .30), True),
    ('unobservable', (), False),
])
def test_opted_in_haemostasis_requires_paired_exposed_observations_before_closure(monkeypatch, field, gains, can_close):
    from pathlib import Path
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import host_rehearsal_actions as actions

    centre = np.array([6., 6., 4.])
    face = centre + [0., 0., .5]
    shape = (13, 13, 22)
    scene = SimpleNamespace(shape=shape, spacing=np.ones(3), affine=np.eye(4), inverse=np.eye(4), voxel_mm3=1.,
                            properties={'operativeExposureV1': {'fieldCompositionRevision': 1}},
                            points=lambda cells: np.column_stack(np.unravel_index(cells, shape)).astype(float))
    floor = {(6, 6): 4}
    if field == 'dressed':
        floor.update({ij: 4 for ij in ((3, 6), (3, 7), (9, 5), (9, 6))})
    elif field == 'undressable':
        floor[(8, 6)] = 4
    elif field == 'unobservable':
        floor.clear()
    liquid = {ij: .08 if ij == (6, 6) else .03 for ij in floor}
    rows = [{'corridorAssessment': {'estimatedLesionEntryMm': centre.tolist()}}]
    public = {}
    requested = []
    placements = []
    elapsed = 0.
    long_inspections = {}

    def step(_label, action):
        nonlocal elapsed
        start = elapsed
        elapsed += action['duration']
        requested.append(action)
        rows.append({'index': len(requested)})
        if action['operation'] == 'assessResection':
            return
        assert action['operation'] == 'inspect'
        aim = action['bedSiteRasMm']
        xy = tuple(aim[:2])

        def pool_rows(keys):
            return [{'ij': list(ij), 'topRasMm': [*ij, 5.], 'mixedFluidMm3': liquid[ij]}
                    for ij in sorted(keys)]

        if action.get('surveyDuralOpening'):
            public['surfaceSurvey'] = {'columns': [[*ij, floor.get(ij)] for ij in sorted({(6, 6), *floor})],
                                       'pools': pool_rows(floor)}
            return
        keys = {ij for ij in floor if np.linalg.norm(np.subtract(ij, xy)) <= 3.}

        def sample(now):
            assert all(liquid[ij] < 1. for ij in keys)
            return {'elapsedSeconds': now, 'mixedFluidMm3': sum(liquid[ij] for ij in keys) if keys else None,
                    'centerObscured': False, 'centerHardwareOccluded': False,
                    'surfaceRasMm': [*xy, 4.] if xy in floor else None,
                    'assessableColumns': [[*ij, floor[ij]] for ij in sorted(keys)], 'pools': pool_rows(keys)}

        before = sample(start)
        if action['duration'] == 20.:
            window = long_inspections.get(xy, 0)
            long_inspections[xy] = window + 1
            for ij in keys:
                liquid[ij] += gains[window] / len(keys)
        else:
            assert action['duration'] in (2., 4.)
            for ij in keys:
                liquid[ij] += .01
        public['fieldInspection'] = {'actionNumber': len(requested), 'aimRasMm': aim, 'radiusMm': 3.,
                                     'before': before, 'after': sample(elapsed)}

    def place(_live, _hand, _aim, _pools, _gains):
        placements.append(field)
        if field == 'dressed':
            del floor[6, 6], liquid[6, 6]
            return face
        return None

    monkeypatch.setattr(actions, '_place_field_hemostat', place)
    live = SimpleNamespace(scene=scene, rows=rows, step=step, view={'operatorObservationV1': public},
                           frame=SimpleNamespace(point=np.asarray, ras_point=lambda p: p.tolist()))
    right = SimpleNamespace(side='right')
    if can_close:
        actions._local_haemostasis(live, None, right)
    else:
        with pytest.raises(ValueError, match='Pause for reassessment'):
            actions._local_haemostasis(live, None, right)
        assert requested[-1]['operation'] == 'assessResection'
        assert requested[-1]['assessment']['decision'] == 'pause'
    review = rows[-1]['haemostasisReview']
    assert review['bipolarSitesTreated'] == 0
    assert review['exposedBedAssessment'] == ('paired-below-sampling-resolution' if can_close else 'unresolved')
    pair_totals = [row['summedObservedGainMm3'] for row in review['localInspections'] if 'comparedWithInspection' in row]
    expected_pairs = {'one-layer': 1, 'undressable': 1, 'dressed': 2, 'unobservable': 0}[field]
    assert pair_totals == pytest.approx([sum(gains)] * expected_pairs)
    assert all(count == 2 for count in long_inspections.values())
    assert placements == ([field] if field in ('dressed', 'undressable') else [])
    assert review['retainedFieldDressingRasMm'] == (face.tolist() if field == 'dressed' else None)
    if field == 'dressed':
        assert review['dressingEffect'] == 'unknown'


def test_instrument_revision_three_leaves_revisions_one_and_two_unchanged():
    from resectionlab.surgical_tools import catalog, operative_tool_parameters
    from resectionlab.surgical_tool_profiles import PROFILE_IDS, assembly_segments
    # Replay data recorded before revision 3 existed.
    assert semantic_digest(catalog(operative=True)) == \
        'sha256:2c9633f8e584adc5ec77245f230c14345e2a7dc85f5cbf9615b34c9681dfb5a8'
    assert semantic_digest(catalog(operative=2)) == \
        'sha256:7277795a0c6fd04fdabe496c50ddb4ebd4bb997392d2c1ca97a064a21c1536f6'
    # Later profiles are appended, so the earlier ids keep their positions.
    assert PROFILE_IDS[20:25] == (
        'fixation_driver', 'scalpel_long_blade', 'craniotome_router', 'cusa_flat_tip', 'navigation_pointer',
    )
    two, three = catalog(operative=2), catalog(operative=3)
    changed = [b['id'] for a, b in zip(two, three) if a['physicalProfile']['geometryHash'] !=
               b['physicalProfile']['geometryHash']]
    assert changed == ['scalpel', 'craniotome']
    for name, reach in (('scalpel', 22.), ('craniotome', 14.)):
        params = operative_tool_parameters(name, {'jawOpeningMm': 0.}, 3)
        working = [part for part in assembly_segments(params['operativeToolProfileV1'], 0., 2) if part[3] == 'working']
        assert min(min(a[2], b[2]) for a, b, *_ in working) == pytest.approx(-reach)
        assert params['operativeToolAssemblyRevision'] == 2
    assert operative_tool_parameters('scalpel', {}, 2)['operativeToolProfileV1'] == 4
