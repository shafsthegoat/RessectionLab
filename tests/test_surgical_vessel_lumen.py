from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab import surgical_vascular_graph as graph, surgical_vessel_bleeding as bleeding
from resectionlab import surgical_vessel_lumen as lumen
from resectionlab import surgical_injury as injury, surgical_material_section as section
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_rl_protection import GuardConfig, ProtectionAnnotation, ProtectionSet
from resectionlab.surgical_scene import SurgicalScene
from scripts.prepare_host_vessel_lumens import EQUAL_PRESSURE, RESEARCH_GRADIENT, assumed_hydraulics


@pytest.mark.parametrize(('option', 'message'), [
    ('require_instrument_purchase', 'revision 3 operative assembly'),
    ('track_field_composition', 'declared bleeding model'),
])
def test_binding_reports_missing_declarations_before_loading_assets(monkeypatch, option, message):
    from scripts import prepare_host_vessel_lumens as prepare

    case = SimpleNamespace(metadata={'surgical_properties': {'hostRehearsalV1': {}, 'operativeExposureV1': {}}})
    monkeypatch.setattr(prepare, 'load_case', lambda _: case)
    monkeypatch.setattr(prepare, 'read_case_artifacts', lambda _: {
        'surgical_toolbox': {'position': 0, 'branches': {}, 'mapping': {}},
    })
    monkeypatch.setattr(prepare, 'from_case', lambda *_: None)
    with pytest.raises(ValueError, match=message):
        prepare.bind_vessel_lumens(None, None, None, None, **{option: True})


def fixture(*, hydraulic=True, scenario=RESEARCH_GRADIENT, protection_mode=None, local_support=False, local_ends=False):
    labels = np.zeros((15, 11, 11), dtype=np.uint16)
    labels[2:13, 5, 5] = 1  # The coarse host labels a share of these voxels as cortex.
    labels[6, 5, 5] = 2    # A conflicting nonvascular solid retains authority.
    labels[2:13, 6, 5] = 3
    regions = [{'id': 1, 'name': 'cortex', 'material': 'soft_tissue'},
               {'id': 2, 'name': 'bone', 'material': 'bone'},
               {'id': 3, 'name': 'source vessel', 'material': 'vessel'}]

    def cell(x, y=6, z=5):
        return int(np.ravel_multi_index((x, y, z), labels.shape))

    def path(index, points, wall):
        return {'id': f'path-{index}', 'sourcePathIndex': index, 'pointsRasMm': points,
                'lumenRadiiMm': [.4]*len(points), 'wallThicknessMm': .15, 'kind': 'unknown',
                'wallOwnerCells': [cell(x) for x in wall], 'sourceCells': [cell(x) for x in wall[::2]],
                'flowEdgeId': None, 'hydraulicArcMm': None}

    first = path(0, [[2., 5., 5.], [4., 5., 5.], [7., 5., 5.]], list(range(2, 8)))
    second = path(1, [[7., 5., 5.], [9., 5., 5.], [12., 5., 5.]], list(range(8, 13)))
    properties = {'tissuePhysicsV2': default_profile()}
    properties[bleeding.PROPERTY] = bleeding.declare(labels, regions, np.eye(4))
    scene = SurgicalScene(labels, np.eye(4), regions, {'caseId': 'generated-lumen-control'}, properties)
    face = [cell(4), cell(5)]
    if hydraulic:
        properties[graph.PROPERTY] = assumed_hydraulics(scene, first, face, [1., 4.5], scenario)
    properties[lumen.PROPERTY] = {'schema': lumen.SCHEMA,
        'source': {'assetSha256': '1'*64, 'centrelineSha256': '2'*64,
                   'calibreBasis': 'Generated round conduit', 'wallBasis': 'Generated wall test thickness'},
        'coverage': {'sourcePaths': 2, 'boundPaths': 2, 'excludedPaths': 0}, 'segments': [first, second]}
    if local_support:
        properties[lumen.PROPERTY][lumen.LOCAL_SUPPORT_REVISION] = 1
    if local_ends:
        properties[lumen.PROPERTY][lumen.LOCAL_END_REVISION] = 1
    if protection_mode:
        properties[injury.PROPERTY] = {**injury.default_profile(), 'mode': protection_mode}
    scene = SurgicalScene(labels, np.eye(4), regions, scene.source, properties)
    options = {}
    if protection_mode:
        mask = np.zeros(scene.shape, dtype=bool)
        mask.flat[cell(4)] = True
        mark = ProtectionAnnotation.from_mask(scene, 'protected-vessel-wall', mask, provenance='generated control')
        options = {'protection': ProtectionSet(scene, [mark], clearance_mm=0., required=()),
                   'guard_config': GuardConfig(require_critical_coverage=False)}
    engine = SurgicalEngine(scene, **options)
    return engine, face, cell


def owner_erasure_fixture(*, revised=True, remote=False):
    labels = np.zeros((15, 11, 11), np.uint16)
    labels[2:13, 5, 5] = 1
    labels[4, 6, 5] = 3
    wall = int(np.ravel_multi_index((4, 6, 5), labels.shape))
    regions = [{'id': 1, 'name': 'cortex', 'material': 'soft_tissue'},
               {'id': 3, 'name': 'source vessel', 'material': 'vessel'}]
    points = [[2., 5., 5.], [7., 5., 5.]] if not remote else [[float(x), 5., 5.] for x in range(2, 9)]
    samples = [wall, wall] if not remote else [wall, wall, wall, None, None, None, None]
    profile = {'schema': lumen.SCHEMA,
        'source': {'assetSha256': '1'*64, 'centrelineSha256': '2'*64, 'calibreBasis': 'Generated tube',
                   'wallBasis': 'Generated tube wall'},
        'coverage': {'sourcePaths': 1, 'boundPaths': 1, 'excludedPaths': 0},
        'segments': [{'id': 'path-0', 'sourcePathIndex': 0, 'pointsRasMm': points, 'lumenRadiiMm': [.4]*len(points),
                      'wallThicknessMm': .15, 'kind': 'unknown', 'wallOwnerCells': [wall], 'sourceCells': samples,
                      'flowEdgeId': None, 'hydraulicArcMm': None}]}
    if revised:
        profile[lumen.LOCAL_SUPPORT_REVISION] = 1
    props = {'tissuePhysicsV2': default_profile(), injury.PROPERTY: injury.default_profile(), lumen.PROPERTY: profile}
    return SurgicalEngine(SurgicalScene(labels, np.eye(4), regions, {'caseId': 'generated-wall-owner-control'}, props)), wall


def checked_owner_erasure():
    engine, wall = owner_erasure_fixture()
    sample = [4., 5., 5.]
    plane = {'origin': [3.9375, 4.9375, 5.], 'across': [1., 0., 0.], 'down': [0., 1., 0.],
             'width': 1, 'height': 1, 'stepMm': .125}
    assert engine.touched(sample, sample, .01) == []
    assert section._sample(engine, plane, lambda: None)[0].tolist() == [[0]]
    before = engine.view()
    assert engine.step({'slot': 'right', 'operation': 'exchange', 'duration': .3, 'instrument': 'scalpel'})['status'] == 'accepted'
    outcome = engine.step({'slot': 'right', 'operation': 'apply', 'duration': .3,
                           'pose': {'position': [4., 6., 5.], 'quaternion': [0., 0., 0., 1.]},
                           'parameters': {'radiusMm': .12}})
    assert outcome['status'] == 'accepted' and engine.state['removed'] == [wall]
    assert engine.touched(sample, sample, .01) == [int(np.ravel_multi_index((4, 5, 5), engine.scene.shape))]
    assert section._sample(engine, plane, lambda: None)[0].tolist() == [[1]]
    after = engine.view()
    physical = after[lumen.PROPERTY]['segments'][0]
    assert physical['continuity'] == 'source-wall-support-removed' and physical['unsupportedSpans'] == [0]
    assert physical['sourceCells'] == [None, None] and physical['signedFlowMm3PerSecond'] is None
    assert not physical['openPorts'] and SurgicalEngine.restore(engine.scene, engine.snapshot()).state_id == engine.state_id
    archived, _ = owner_erasure_fixture(revised=False)
    for action in engine.actions:
        assert archived.step(action)['status'] == 'accepted'
    assert archived.touched(sample, sample, .01) == []
    assert lumen.view(archived)['segments'][0]['continuity'] == 'intact-modeled-lumen'
    return {'before': {'view': before}, 'after': {'view': after}, 'acceptedAction': outcome, 'removedOwner': wall}


def test_public_destruction_revokes_only_versioned_physical_wall_support():
    checked_owner_erasure()


def test_unanchored_terminal_cannot_transfer_contact_to_remote_owner():
    revised, wall = owner_erasure_fixture(remote=True)
    legacy, _ = owner_erasure_fixture(revised=False, remote=True)
    remote = [7.5, 5.47, 5.]
    historic_contacts = set(legacy.touched(remote, remote, .01))
    current_contacts = set(revised.touched(remote, remote, .01))
    assert historic_contacts-current_contacts == {wall} and current_contacts == historic_contacts-{wall}
    assert wall in revised.touched([4., 5.47, 5.], [4., 5.47, 5.], .01)
    assert lumen.view(revised)['segments'][0]['unresolvedSourceSpans'] == [3, 4, 5]


def return_bend_fixture(local_ends):
    labels = np.zeros((16, 16, 11), dtype=np.uint16)
    points = [[x, 5., 5.] for x in (3., 4.5, 5., 5.25, 5.7, 6.2, 7., 8.)]
    points += [[8., 6., 5.], [8., 7., 5.]] + [[x, 8., 5.] for x in (8., 7., 6., 5., 4., 3.)]
    samples = []
    for i, (x, y, _) in enumerate(points):
        if i in (2, 3):
            samples.append(None)
            continue
        a, b = round(x), round(y)
        labels[a, b, 6] = 3
        samples.append(int(np.ravel_multi_index((a, b, 6), labels.shape)))
    # The lower arm overlaps cortex and several retained noncompliant solids.
    labels[3:9, 8, 5] = [4, 1, 5, 2, 1, 6]
    region_materials = ('soft_tissue', 'bone', 'vessel', 'tumor', 'membrane', 'vessel')
    regions = [{'id': i, 'name': f'material-{i}', 'material': material}
               for i, material in enumerate(region_materials, 1)]
    profile = {'schema': lumen.SCHEMA, lumen.LOCAL_SUPPORT_REVISION: 1,
               'source': {'assetSha256': '1'*64, 'centrelineSha256': '2'*64,
                          'calibreBasis': 'Generated return bend', 'wallBasis': 'Generated ring'},
               'coverage': {'sourcePaths': 1, 'boundPaths': 1, 'excludedPaths': 0},
               'segments': [{'id': 'return', 'sourcePathIndex': 0, 'pointsRasMm': points,
                             'lumenRadiiMm': [.4]*len(points), 'wallThicknessMm': .15, 'kind': 'unknown',
                             'wallOwnerCells': sorted(set(samples)-{None}), 'sourceCells': samples,
                             'flowEdgeId': None, 'hydraulicArcMm': None}]}
    if local_ends:
        profile[lumen.LOCAL_END_REVISION] = 1
    scene = SurgicalScene(labels, np.eye(4), regions, {'caseId': 'generated-return-bend'},
                          {'tissuePhysicsV2': default_profile(), lumen.PROPERTY: profile})
    mask = np.zeros(labels.shape, dtype=bool)
    mask[7, 8, 5] = True
    mark = ProtectionAnnotation.from_mask(scene, 'preserved-return', mask, provenance='generated control')
    return SurgicalEngine(scene, protection=ProtectionSet(scene, [mark], clearance_mm=0., required=()),
                          guard_config=GuardConfig(require_critical_coverage=False))


def test_a_missing_span_caps_only_its_neighborhood_on_a_supported_return_bend():
    revised = return_bend_fixture(True)
    historic = return_bend_fixture(False)
    row = lumen.view(revised)
    assert row[lumen.LOCAL_END_REVISION] == 1 and lumen.LOCAL_END_REVISION not in lumen.view(historic)
    assert row['segments'][0]['unresolvedSourceSpans'] == [2]
    assert row['segments'][0]['flowStatus'] == 'unknown' and row['segments'][0]['openPorts'] == []
    assert SurgicalEngine.restore(revised.scene, revised.snapshot()).state_id == revised.state_id
    bore, wall, gap = [4., 8., 5.], [4., 8., 5.47], [5.125, 5., 5.]
    assert lumen.point_classification(historic, 'return', bore) == 'exterior'
    assert historic.touched(bore, bore, .01)
    assert lumen.point_classification(revised, 'return', bore) == 'lumen'
    assert lumen.point_classification(revised, 'return', wall) == 'wall'
    assert revised.touched([3.8, 8., 5.], [4.2, 8., 5.], .01) == []
    assert revised.touched([3.8, 8., 5.47], [4.2, 8., 5.47], .01)
    for point in (gap, [5.125, 5., 5.47]):
        assert lumen.point_classification(revised, 'return', point) == 'exterior'
        assert revised.touched(point, point, .01) == []
    # The collar and interior share the same bore where the local split is internal.
    assert revised.touched([5.31, 5., 5.], [7.5, 5., 5.], .01) == []
    for x in (3., 5., 6., 7., 8.):
        point = [x, 8., 5.]
        owner = np.ravel_multi_index((int(x), 8, 5), revised.scene.shape)
        assert owner in revised.touched(point, point, .01)
    plane = {'origin': [3.9375, 7.9375, 5.], 'across': [1., 0., 0.], 'down': [0., 1., 0.],
             'width': 1, 'height': 1, 'stepMm': .125}
    assert section._sample(historic, plane, lambda: None)[0].tolist() == [[1]]
    assert section._sample(revised, plane, lambda: None)[0].tolist() == [[0]]
    assert section._sample(revised, {**plane, 'origin': [3.9375, 7.9375, 5.47]}, lambda: None)[0].tolist() == [[3]]

    checks = 0
    accepted = revised.state_id

    def cancel_projection():
        nonlocal checks
        checks += 1
        if checks == 4:
            raise RuntimeError('cancel curved-run projection')

    with pytest.raises(RuntimeError, match='cancel curved-run projection'):
        section._sample(revised, plane, cancel_projection)
    assert revised.state_id == accepted


def test_end_clipping_revision_requires_signed_local_wall_support():
    with pytest.raises(ValueError, match='VESSEL_LUMEN_LOCAL_END_CLIPPING_REQUIRES_LOCAL_WALL_SUPPORT_REVISION'):
        fixture(local_ends=True)


def test_one_capsule_reaches_each_supported_wall_on_either_side_of_a_gap():
    import copy
    source, _ = owner_erasure_fixture()
    labels = np.zeros(source.scene.shape, np.uint16)
    labels[[2, 12], 6, 5] = 3
    owners = np.flatnonzero(labels.ravel()).tolist()
    properties = copy.deepcopy(source.scene.properties)
    properties[lumen.PROPERTY]['segments'][0].update(pointsRasMm=[[2., 5., 5.], [12., 5., 5.]],
        wallOwnerCells=owners, sourceCells=owners)
    engine = SurgicalEngine(SurgicalScene(labels, np.eye(4), source.scene.regions, source.scene.source, properties))
    start, end = [2., 5.5, 5.], [12., 5.5, 5.]
    assert engine.touched(start, start, .01) == owners[:1]
    assert engine.touched(end, end, .01) == owners[1:]
    assert engine.touched(start, end, .01) == owners


def test_wholly_unresolved_fitted_path_retains_coarse_vessel_contact():
    import copy
    prior, owner = owner_erasure_fixture()
    props = copy.deepcopy(prior.scene.properties)
    props[lumen.PROPERTY]['segments'][0]['sourceCells'] = [owner, None]
    engine = SurgicalEngine(SurgicalScene(prior.scene.labels, prior.scene.affine, prior.scene.regions,
                                          prior.scene.source, props))
    centre = engine.scene.points([owner])[0]
    assert engine.touched(centre, centre, .01) == [owner]
    assert lumen.point_classification(engine, 'path-0', [4., 5., 5.]) == 'exterior'
    row = lumen.view(engine)['segments'][0]
    assert row['continuity'] == 'source-wall-support-unresolved'
    assert row['cutAuthority'] == 'unresolved-source-coverage' and row['unresolvedSourceSpans'] == [0]
    assert row['signedFlowMm3PerSecond'] is None


@pytest.mark.parametrize('local_ends', [False, True])
def test_local_source_support_preserves_checked_axis_and_side_controls(local_ends):
    axis, _, _ = fixture(local_support=True, local_ends=local_ends)
    intact = lumen.view(axis)['segments'][0]['signedFlowMm3PerSecond']
    assert intact > 0.
    public_cut(axis)
    segment = lumen.view(axis)['segments'][0]
    assert segment['signedFlowMm3PerSecond'] == 0.
    assert len(segment['openPorts']) == 2
    assert lumen.point_classification(axis, 'path-0', [4.2, 5., 5.]) == 'exterior'
    for port, upstream in zip(segment['openPorts'], [-1., 1.], strict=True):
        centre = np.array(port['outletRasMm'])
        assert lumen.point_classification(axis, 'path-0', centre + [.02 * upstream, 0., 0.]) == 'lumen'
        annulus = centre + [.02 * upstream, .47, 0.]
        assert lumen.point_classification(axis, 'path-0', annulus) == 'wall'
    side, _, _ = fixture(local_support=True, local_ends=local_ends)
    stroke, _ = public_side_stroke(side)
    assert side.step(stroke)['status'] == 'accepted'
    assert lumen.view(side)['segments'][0]['lateralBreach']['flowStatus'] == 'assumed-research'


@pytest.mark.parametrize('local_ends', [False, True])
def test_partial_owner_loss_leaves_local_pieces_but_revokes_the_unsupported_pressure_path(local_ends):
    import copy
    source, _, cell = fixture(local_support=True, local_ends=local_ends)
    props = copy.deepcopy(source.scene.properties)
    props[injury.PROPERTY] = injury.default_profile()
    row = props[lumen.PROPERTY]['segments'][0]
    row.update(pointsRasMm=[[float(x), 5., 5.] for x in range(2, 8)], lumenRadiiMm=[.4]*6,
               sourceCells=[cell(x) for x in range(2, 8)])
    engine = SurgicalEngine(SurgicalScene(source.scene.labels, source.scene.affine, source.scene.regions,
                                         source.scene.source, props))
    stroke, above = public_side_stroke(engine)
    assert engine.step(stroke)['status'] == 'accepted'
    assert lumen.view(engine)['segments'][0]['lateralBreach']['flowStatus'] == 'assumed-research'
    assert engine.step({'slot': 'right', 'operation': 'withdraw', 'duration': .3, 'pose': above})['status'] == 'accepted'
    assert engine.step({'slot': 'right', 'operation': 'exchange', 'duration': .3, 'instrument': 'scalpel'})['status'] == 'accepted'
    assert engine.step({'slot': 'right', 'operation': 'place', 'duration': .3,
        'pose': {'position': [4., 6., -1.], 'quaternion': [0., 0., 0., 1.]}})['status'] == 'accepted'
    assert engine.step({'slot': 'right', 'operation': 'apply', 'duration': .3,
        'pose': {'position': [4., 6., 5.], 'quaternion': [0., 0., 0., 1.]},
        'parameters': {'radiusMm': .12}})['status'] == 'accepted'
    assert cell(4) in engine.state['removed']
    segment = lumen.view(engine)['segments'][0]
    assert segment['continuity'] == 'source-wall-support-incomplete' and segment['unsupportedSpans'] == [0, 1, 2, 3]
    assert segment['signedFlowMm3PerSecond'] is None and 'lateralBreach' not in segment
    port, = segment['openPorts']
    assert port['modeledFlowMm3PerSecond'] is None and port['generatedMm3'] > 0.
    assert lumen.point_classification(engine, 'path-0', [4.2, 5., 5.]) == 'exterior'
    assert lumen.point_classification(engine, 'path-0', [6.7, 5., 5.]) == 'lumen'
    generated = graph.metrics(engine)['generatedMm3']
    assert engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .2})['status'] == 'accepted'
    assert graph.metrics(engine)['generatedMm3'] == generated
    assert graph.metrics(engine)['conservationResidualMm3'] == pytest.approx(0., abs=1e-9)


def finite_cut(engine, face, point):
    point = np.asarray(point, float)
    sections = lumen.cut_from_faces(engine, [face], point, np.array([1., 0., 0.]),
                                    [(point, point, .07, 'working')])
    assert len(sections) == 1
    section, accepted = sections[0]
    ports = lumen.hydraulic_ports(engine, section, accepted)
    if ports is not None:
        graph.damage(engine, [face], lumen_ports=ports)
    return ports


def public_cut(engine):
    orientation = Rotation.from_matrix([[0, 1, 0], [1, 0, 0], [0, 0, -1]]).as_quat().tolist()
    moves = [{'operation': 'exchange', 'instrument': 'micro_scissors'},
             {'operation': 'place', 'pose': {'position': [4.2, 5., 11.], 'quaternion': orientation}},
             {'operation': 'apply', 'pose': {'position': [4.2, 5., 5.], 'quaternion': orientation},
              'parameters': {'jawOpeningMm': .4, 'radiusMm': .12}}]
    for move in moves:
        outcome = engine.step({'slot': 'right', 'duration': .3, **move})
        assert outcome['status'] == 'accepted'
    assert any(row['kind'] == 'vessel_lumen_transection' for row in outcome['events'])
    return orientation


def public_side_stroke(engine, y=5.37, *, moving_active=False, duration=.3):
    orientation = Rotation.from_matrix([[0, 1, 0], [1, 0, 0], [0, 0, -1]]).as_quat().tolist()
    above = {'position': [4.2, y, 11.], 'quaternion': orientation}
    tip = {**above, 'position': [4.2, y, 5.]}
    settings = {'jawOpeningMm': 0., 'radiusMm': .12}
    setup = [{'operation': 'exchange', 'instrument': 'micro_scissors'}, {'operation': 'place', 'pose': above}]
    if moving_active:
        setup.append({'operation': 'activate', 'parameters': settings})
    for action in setup:
        assert engine.step({'slot': 'right', 'duration': .3, **action})['status'] == 'accepted'
    action = {'slot': 'right', 'duration': duration, 'operation': 'move' if moving_active else 'apply',
              'pose': tip, 'parameters': settings}
    return action, above


def test_public_lateral_entry_keeps_intact_conservative_through_flow_and_old_replay():
    engine, _, cell = fixture()
    action, _ = public_side_stroke(engine, moving_active=True)
    saved_prefix = engine.snapshot()
    before = engine.state_id
    untouched = engine.preview(action)
    assert untouched['status'] == 'accepted' and engine.state_id == before
    result = engine.step(action)
    assert result['stateId'] == untouched['stateId']
    assert engine.actions[-1]['vesselLumenBreachRevision'] == 1 and 'vesselLumenBreachRevision' not in action
    assert [event['kind'] for event in result['events']] == ['move', 'vessel_lumen_lateral_breach']
    segment = lumen.view(engine)['segments'][0]
    opening = segment['lateralBreach']
    assert segment['cut'] is None and engine.state['transectedEdges'] == []
    assert opening['sourceCell'] == cell(4)
    center = .5*(np.array(opening['innerRasMm'])+opening['outerRasMm'])
    assert lumen.point_classification(engine, 'path-0', center) == 'exterior'
    assert lumen.point_classification(engine, 'path-0', center+[.16, 0., 0.]) == 'wall'
    port, = segment['openPorts']
    distal, proximal = segment['signedFlowMm3PerSecond'], segment['proximalSignedFlowMm3PerSecond']
    assert 0. < distal < proximal and proximal-distal == pytest.approx(port['modeledFlowMm3PerSecond'])
    metrics = graph.metrics(engine)
    assert 0. < metrics['generatedMm3'] == pytest.approx(metrics['emittedMm3'])
    assert metrics['conservationResidualMm3'] == pytest.approx(0., abs=1e-9)
    assert not engine.state[bleeding.PROPERTY]['wounds']
    assert engine.state['fluidAddedMm3'] == pytest.approx(metrics['emittedMm3'])
    assert SurgicalEngine.restore(engine.scene, engine.snapshot()).state_id == engine.state_id
    historical = engine.replay([*saved_prefix['actions'], action])
    assert 'lateralBreaches' not in historical.state[lumen.PROPERTY] and graph.metrics(historical)['generatedMm3'] == 0.


def test_lateral_entry_without_bound_pressure_and_mere_wall_contact():
    unknown, _, _ = fixture(hydraulic=False)
    action, _ = public_side_stroke(unknown)
    result = unknown.step(action)
    assert result['status'] == 'accepted'
    segment = lumen.view(unknown)['segments'][0]
    assert segment['lateralBreach']['flowStatus'] == 'unknown' and segment['signedFlowMm3PerSecond'] is None
    assert segment['openPorts'] == [] and unknown.state['sources'] == []
    assert not unknown.state[bleeding.PROPERTY]['wounds']
    touch, _, _ = fixture()
    action, _ = public_side_stroke(touch, y=5.53)
    assert touch.step(action)['status'] == 'accepted'
    assert 'lateralBreaches' not in touch.state[lumen.PROPERTY] and graph.metrics(touch)['woundPortCount'] == 0
    section = touch.scene._vessel_lumen_sections[0]
    # A short edge already wholly in the bore has no exterior wall entry.
    assert lumen._crossing_blade(touch, section,
            [(np.array([4., 5.25, 5.]), np.array([4.2, 5.25, 5.]), .04, 'working')],
            np.array([4.2, 5.25, 5.]), [0., 0., 0., 1.],
            {'position': [4.1, 5.25, 5.], 'quaternion': [0., 0., 0., 1.]}) is None


def test_lateral_owner_protection_is_atomic_or_converts_to_named_injury():
    for mode in ('guarded', 'injury'):
        engine, _, _ = fixture(protection_mode=mode)
        # Approach the opposite side of the true wall from its offset coarse
        # source owner, outside its grid clearance. The exact owner still binds.
        action, _ = public_side_stroke(engine, y=4.63, duration=3.)
        before = engine.snapshot()
        outcome = engine.step(action)
        if mode == 'guarded':
            assert outcome['status'] == 'rejected' and outcome['reasonCode'] == 'PROTECTED_STRUCTURE'
            assert 'lateral vessel wall' in outcome['reason']
            assert engine.snapshot() == before
        else:
            assert outcome['status'] == 'accepted'
            assert any(e['kind'] == 'protected_structure_injury' and e['mechanism'] == 'lateral vessel wall injury'
                       and e['structures'] == ['protected-vessel-wall'] for e in outcome['events'])
            assert graph.metrics(engine)['generatedMm3'] > 0.


def checked_lateral_bipolar_pair():
    engine, _, _ = fixture()
    stroke, above = public_side_stroke(engine)
    assert engine.step(stroke)['status'] == 'accepted'
    assert engine.step({'slot': 'right', 'operation': 'withdraw', 'duration': .3, 'pose': above})['status'] == 'accepted'
    results = []
    for power in (0., 1.):
        arm = engine.clone()
        tip = {**above, 'position': [4.2, 5.37, 5.36]}
        settings = {'jawOpeningMm': .12, 'radiusMm': .12, 'power': power}
        steps = [{'operation': 'exchange', 'instrument': 'bipolar_forceps'}, {'operation': 'place', 'pose': above},
                 {'operation': 'apply', 'pose': tip, 'parameters': settings},
                 {'operation': 'apply', 'duration': 2.2, 'parameters': settings},
                 {'operation': 'withdraw', 'pose': above}]
        for step in steps:
            assert arm.step({'slot': 'right', 'duration': .3, **step})['status'] == 'accepted'
        before = graph.metrics(arm)['generatedMm3']
        assert arm.step({'slot': 'right', 'duration': .4, 'operation': 'inspect'})['status'] == 'accepted'
        metrics = graph.metrics(arm)
        row = lumen.view(arm)['segments'][0]
        port, = row['openPorts']
        assert row['cut'] is None and metrics['occludedEdgeCount'] == 0
        assert row['signedFlowMm3PerSecond'] > 0.
        assert metrics['conservationResidualMm3'] == pytest.approx(0., abs=1e-9)
        assert metrics['generatedMm3'] == pytest.approx(arm.state['fluidAddedMm3'])
        assert not arm.state[bleeding.PROPERTY]['wounds']
        assert port['sealFraction'] == (1. if power else 0.)
        if power:
            assert port['modeledFlowMm3PerSecond'] == 0. and metrics['generatedMm3'] == before
            assert row['signedFlowMm3PerSecond'] == pytest.approx(row['proximalSignedFlowMm3PerSecond'])
        else:
            assert port['modeledFlowMm3PerSecond'] > 0. and metrics['generatedMm3'] > before
        results.append({'power': power, 'stateId': arm.state_id, 'view': arm.view(),
                        'generatedDuringFinal04sMm3': metrics['generatedMm3']-before,
                        'conservation': metrics, 'actionCount': len(arm.actions)})
    return results


def test_lateral_bipolar_seals_only_the_lateral_port():
    checked_lateral_bipolar_pair()


@pytest.mark.parametrize('x,merged', [(4.2, True), (4.8, False)])
def test_lateral_port_and_later_cut_share_the_relevant_stump(x, merged):
    engine, face, _ = fixture()
    action, _ = public_side_stroke(engine)
    assert engine.step(action)['status'] == 'accepted'
    finite_cut(engine, face, [x, 5., 5.])
    assert engine.step({'slot': 'left', 'duration': .2, 'operation': 'inspect'})['status'] == 'accepted'
    row = lumen.view(engine)['segments'][0]
    assert row['cut'] is not None and row['signedFlowMm3PerSecond'] == 0.
    assert len(row['openPorts']) == 3
    lateral = next(w for w in row['openPorts'] if w.get('lumenLateral'))
    assert ('lateralBreach' not in row) == merged
    assert (lateral['modeledFlowMm3PerSecond'] == 0.) == merged
    assert graph.metrics(engine)['conservationResidualMm3'] == pytest.approx(0., abs=1e-9)


def test_subvoxel_centre_and_annular_wall_share_one_labeled_host_cell():
    engine, _, cell = fixture()
    inside, wall, exterior = [4.2, 5., 5.], [4.2, 5.46, 5.], [4.2, 5.8, 5.]
    assert lumen.point_classification(engine, 'path-0', inside) == 'lumen'
    assert lumen.point_classification(engine, 'path-0', wall) == 'wall'
    assert lumen.point_classification(engine, 'path-0', exterior) == 'exterior'
    assert engine.occupancy()[cell(4, 5)] == cell(4, 5)+1
    assert engine.touched(inside, inside, .05) == []
    assert cell(4) in engine.touched(wall, wall, .04)
    assert cell(6, 5) in engine.touched([6., 5., 5.], [6., 5., 5.], .05)
    assert lumen.points_in_lumen(engine, [inside, wall, [6., 5., 5.]],
                                [cell(4, 5), cell(4, 5), cell(6, 5)]).tolist() == [True, False, False]


def test_shared_source_endpoint_preserves_bore_but_not_hydraulic_inference():
    engine, _, _ = fixture()
    assert engine.touched([6.85, 5., 5.], [7.15, 5., 5.], .03) == []
    r, s = lumen.view(engine)['segments']
    assert r['pointsRasMm'][-1] == s['pointsRasMm'][0]
    assert r['signedFlowMm3PerSecond'] > 0.
    assert s['signedFlowMm3PerSecond'] is None
    assert s['flowStatus'] == 'unknown'


def test_geometry_only_unknown_flow_differs_from_assumed_equal_pressure_zero():
    unknown, _, _ = fixture(hydraulic=False)
    zero, _, _ = fixture(scenario=EQUAL_PRESSURE)
    for engine in (unknown, zero):
        assert engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .3})['status'] == 'accepted'
        assert not engine.state['sources']
        assert lumen.view(engine)['segments'][0]['continuity'] == 'intact-modeled-lumen'
    assert lumen.view(unknown)['segments'][0]['signedFlowMm3PerSecond'] is None
    assert lumen.view(zero)['segments'][0]['signedFlowMm3PerSecond'] == pytest.approx(0., abs=1e-12)


def test_assumed_flow_cut_uses_new_rims_and_conserves_exterior_emission():
    engine, _, _ = fixture()
    assert engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .2})['status'] == 'accepted'
    assert graph.metrics(engine)['generatedMm3'] == 0.
    assert graph.consequence_evidence(engine)['segments']['path-0']['signedFlowMm3PerSecond'] > 0.
    assert SurgicalEngine.restore(engine.scene, engine.snapshot()).state_id == engine.state_id
    public_cut(engine)
    ports = list(engine.state[graph.PROPERTY]['ports'].values())
    assert [r['outletRasMm'][0] for r in ports] == pytest.approx([4.05, 4.35])
    assert len(engine.state['sources']) == 2
    assert lumen.point_classification(engine, 'path-0', [4.2, 5., 5.]) == 'exterior'
    assert engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .2})['status'] == 'accepted'
    metrics = graph.metrics(engine)
    assert graph.consequence_evidence(engine)['segments']['path-0']['signedFlowMm3PerSecond'] == 0.
    assert metrics['generatedMm3'] > 0.
    assert metrics['generatedMm3'] == pytest.approx(metrics['emittedMm3'])
    assert metrics['conservationResidualMm3'] == pytest.approx(0., abs=1e-9)
    assert engine.state['fluidAddedMm3'] == pytest.approx(metrics['emittedMm3'])
    assert SurgicalEngine.restore(engine.scene, engine.snapshot()).snapshot() == engine.snapshot()


def checked_bipolar_pair():
    engine, _, _ = fixture()
    orientation = public_cut(engine)
    assert engine.step({'slot': 'right', 'operation': 'withdraw', 'duration': .3,
                        'pose': {'position': [4.2, 5., 11.], 'quaternion': orientation}})['status'] == 'accepted'
    power_off = engine.clone()

    comparison = []
    for arm, power in ((engine, 1.), (power_off, 0.)):
        def step(operation, duration=.3, **parameters):
            witness = arm.step({'slot': 'right', 'operation': operation, 'duration': duration, **parameters})
            assert witness['status'] == 'accepted'

        step('exchange', instrument='bipolar_forceps')
        for x, y in ((4., 5.35), (4.8, 5.4)):
            above = {'position': [x, y, 11.], 'quaternion': [1., 0., 0., 0.]}
            tip = {**above, 'position': [x, y, 5.]}
            settings = {'jawOpeningMm': .12, 'radiusMm': .12, 'power': power}
            step('place', pose=above)
            step('apply', pose=tip, parameters=settings)
            step('apply', duration=2.2, parameters=settings)
            step('withdraw', pose=above)
        start = graph.metrics(arm)['generatedMm3']
        step('inspect', duration=.4)
        result = graph.metrics(arm)
        ports = graph.consequence_evidence(arm)['segments']['path-0']['wounds']
        assert result['cutEdgeCount'] == 1 and result['woundPortCount'] == 2
        assert arm.state[graph.PROPERTY]['edgeFlowMm3PerSecond']['path-0'] == 0.
        assert result['conservationResidualMm3'] == pytest.approx(0., abs=1e-9)
        assert arm.state[bleeding.PROPERTY]['wounds'] == {}
        assert arm.state['fluidAddedMm3'] == pytest.approx(result['emittedMm3']+arm.state[bleeding.PROPERTY]['bloodLossMm3'])
        assert result['emittedMm3']-result['blockedOutletReservoirMm3'] > 0.
        if power:
            assert result['generatedMm3'] == pytest.approx(start)
            assert [p['sealFraction'] for p in ports] == [1., 1.]
            assert [p['modeledFlowMm3PerSecond'] for p in ports] == [0., 0.]
        else:
            assert result['generatedMm3'] > start
            assert all(p['modeledFlowMm3PerSecond'] > 0. for p in ports)
        comparison.append({'power': power, 'position': len(arm.actions), 'stateId': arm.state_id,
                           'generatedDuringFinal04sMm3': result['generatedMm3']-start,
                           'fieldDepositedBloodMm3': result['emittedMm3']-result['blockedOutletReservoirMm3'],
                           'woundRatesMm3PerSecond': [p['modeledFlowMm3PerSecond'] for p in ports],
                           'woundSealFractions': [p['sealFraction'] for p in ports],
                           'cutPathFlowMm3PerSecond': arm.state[graph.PROPERTY]['edgeFlowMm3PerSecond']['path-0'],
                           'conservationResidualMm3': result['conservationResidualMm3'],
                           'legacyWounds': len(arm.state[bleeding.PROPERTY]['wounds'])})
    return comparison


def test_checked_bipolar_physical_stumps_stop_emission_without_reconnecting():
    checked_bipolar_pair()


def test_geometric_cut_outside_assumed_interval_leaves_graph_and_bleed_unknown():
    engine, face, cell = fixture()
    assert not lumen.cut_from_faces(engine, [face], [4.65, 5.35, 5.], [1., 0., 0.],
                                   [(np.array([4.65, 5.35, 5.]), np.array([4.65, 5.35, 5.]), .05, 'working')])
    assert finite_cut(engine, [cell(2), cell(3)], [2.8, 5., 5.]) is None
    row = lumen.view(engine)['segments'][0]
    assert row['continuity'] == 'severed' and row['cutFlowStatus'] == 'unknown'
    assert row['signedFlowMm3PerSecond'] > 0. and row['openPorts'] == []
    assert engine.state['sources'] == []


def test_broad_phase_and_cut_follow_moved_path_even_without_moved_coarse_stamp(monkeypatch):
    from resectionlab import surgical_brain_shift

    engine, face, _ = fixture()
    engine.state['brainShiftV1'] = {'level': 1, 'peakSagMm': 2.}
    # A known 2 mm displacement isolates the analytic broad phase from the
    # independent raster ownership sampler, including its older source stamp.
    moved = SimpleNamespace(sources=[], displacement_mm=lambda cells: np.tile([0., 2., 0.], (len(cells), 1)))
    monkeypatch.setattr(surgical_brain_shift, 'active_map', lambda _: moved)
    assert lumen.point_classification(engine, 'path-0', [4.2, 7., 5.]) == 'lumen'
    assert engine.touched([4.2, 7.5, 5.], [4.2, 7.5, 5.], .04)
    assert not lumen.cut_from_faces(engine, [face], [4.65, 5., 5.], [1., 0., 0.],
                                   [(np.array([4.65, 5., 5.]), np.array([4.65, 5., 5.]), .05, 'working')])
    assert finite_cut(engine, face, [4.65, 7., 5.])[0]['outletRasMm'][1] == pytest.approx(7.)


def test_accepted_scenario_shift_moves_section_contact_and_cut_in_ras():
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from test_surgical_brain_shift import open_access, with_properties
    from resectionlab import surgical_brain_shift as shift

    _, base, _ = build_glioma_case()
    cells = np.ravel_multi_index([np.full(4, 66), np.arange(48, 52), np.full(4, 72)], base.shape).tolist()
    original = base.points(cells)
    path = {'id': 'arterial-fixture', 'sourcePathIndex': 0, 'pointsRasMm': original.tolist(),
            'lumenRadiiMm': [.4]*len(cells), 'wallThicknessMm': .15, 'kind': 'unknown',
            'wallOwnerCells': cells, 'sourceCells': cells, 'flowEdgeId': None, 'hydraulicArcMm': None}
    profile = {'schema': lumen.SCHEMA, 'source': {'assetSha256': '1'*64, 'centrelineSha256': '2'*64,
                'calibreBasis': 'Generated path', 'wallBasis': 'Generated 0.15 mm wall'},
               'coverage': {'sourcePaths': 1, 'boundPaths': 1, 'excludedPaths': 0}, 'segments': [path]}
    engine = SurgicalEngine(with_properties(base, vesselLumenV1=profile,
        brainShiftV1=shift.default_property(base, settlingSeconds=.2, settlingSteps=2)))
    open_access(engine)
    assert engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .5})['status'] == 'accepted'
    observed = np.asarray(lumen.view(engine)['segments'][0]['pointsRasMm'])
    assert np.all(np.linalg.norm(observed-original, axis=1) > 1.)
    np.testing.assert_allclose(observed, original+shift.active_map(engine).displacement_mm(cells))
    midpoint = observed[1:3].mean(axis=0)
    wall = midpoint+[.46, 0., 0.]
    assert set(cells).intersection(engine.touched(wall, wall, .02))
    face = cells[1:3]
    old = original[1:3].mean(axis=0)
    assert not lumen.cut_from_faces(engine, [face], old, [0., 1., 0.], [(old, old, .08, 'working')])
    cut, = lumen.cut_from_faces(engine, [face], midpoint, [0., 1., 0.], [(midpoint, midpoint, .08, 'working')])
    assert cut[1] == tuple(face)
