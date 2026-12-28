import base64
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_material_section import _sample_details, inspect, remember_frame, sample
from resectionlab.surgical_occupancy import MaterialOccupancy
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene


def field():
    labels = np.array([0, 10, 10, 0, 21, 7, 0], dtype=np.uint16).reshape(7, 1, 1)
    affine = np.array([[0., -1., 0., 12.], [1., 0., 0., -5.], [0., 0., 1., 6.], [0., 0., 0., 1.]])
    scene = SimpleNamespace(identity='scene', inverse=np.linalg.inv(affine), labels=labels, shape=labels.shape,
        regions=[{'id': 10, 'material': 'bone'}, {'id': 21, 'material': 'soft_tissue'}, {'id': 7, 'material': 'vessel'}],
        properties={'hostRehearsalV1': {}}, require_cache_source=lambda: None)
    plane = {'origin': [12.5, -5.5, 6.], 'across': [0., 1., 0.], 'down': [-1., 0., 0.],
             'width': 7, 'height': 1, 'stepMm': 1.}
    return scene, plane


def values(encoded):
    return np.frombuffer(base64.b64decode(encoded), dtype='<u2').tolist()


def test_section_follows_affine_interior_edits_and_transport():
    scene, plane = field()
    initial = SimpleNamespace(scene=scene, occupancy=lambda: MaterialOccupancy(scene.labels, set(), {}))
    edited = SimpleNamespace(scene=scene, occupancy=lambda: MaterialOccupancy(scene.labels, {1, 2, 4}, {6: 3}))
    assert values(sample(initial, plane)) == [0, 10, 10, 0, 21, 0, 0]
    assert values(sample(edited, plane)) == [0, 0, 0, 0, 0, 0, 10]
    assert values(sample(initial, {**plane, 'stepMm': .5, 'width': 14, 'origin': [12.25, -5.5, 6.]})) == [
        0, 0, 10, 10, 10, 10, 0, 0, 21, 21, 0, 0, 0, 0,
    ]


def test_section_resolves_a_subcell_bore_without_erasing_adjacent_material():
    labels = np.zeros((8, 5, 5), dtype=np.uint16)
    labels[2:7, 2, 1:4] = 1
    labels[5, 2, 2] = 2
    labels[2:7, 3, 2] = 3
    wall_cells = [int(np.ravel_multi_index((x, 3, 2), labels.shape)) for x in range(2, 7)]
    profile = {'schema': 'resectionlab.vessel-lumen.v1',
               'coverage': {'sourcePaths': 1, 'boundPaths': 1, 'excludedPaths': 0},
               'source': {'assetSha256': 'a'*64, 'centrelineSha256': 'b'*64,
                          'calibreBasis': 'Generated test conduit', 'wallBasis': 'Generated test wall'},
               'segments': [{'id': 'test-bore', 'sourcePathIndex': 0, 'pointsRasMm': [[2., 2., 2.], [6., 2., 2.]],
                             'lumenRadiiMm': [.35, .35], 'wallThicknessMm': .15, 'wallOwnerCells': wall_cells,
                             'sourceCells': [wall_cells[0], wall_cells[-1]], 'kind': 'unknown',
                             'flowEdgeId': None, 'hydraulicArcMm': None}]}
    regions = [{'id': 1, 'name': 'Cortex', 'material': 'soft_tissue'},
               {'id': 2, 'name': 'Bone', 'material': 'bone'},
               {'id': 3, 'name': 'Vessel', 'material': 'vessel'}]
    engine = SurgicalEngine(SurgicalScene(labels, np.eye(4), regions, {},
        {'tissuePhysicsV2': default_profile(), 'vesselLumenV1': profile}))
    plan = {'origin': [3., 1.9375, 2.], 'across': [1., 0., 0.], 'down': [0., 1., 0.],
            'width': 24, 'height': 1, 'stepMm': .125}
    assert values(sample(engine, plan)) == [0]*12 + [2]*8 + [0]*4
    assert values(sample(engine, {**plan, 'origin': [3., 2.3875, 2.]})) == [3]*12 + [2]*8 + [3]*4
    transverse = {'origin': [4., 1.96875, 1.21875], 'across': [0., 0., 1.], 'down': [0., 1., 0.],
                  'width': 25, 'height': 1, 'stepMm': .0625}
    assert values(sample(engine, transverse)) == [1]*4 + [3]*3 + [0]*11 + [3]*3 + [1]*4
    breach_plane = {**plan, 'origin': [3.96875, 2.41875, 2.], 'width': 4, 'stepMm': .0625}
    assert values(sample(engine, breach_plane)) == [3, 3, 3, 3]
    engine.state['vesselLumenV1']['lateralBreaches'] = {'test-bore': {
        'station': {'segmentIndex': 0, 'fraction': .5}, 'tangentRasUnit': [1., 0., 0.],
        'rimOffsetsMm': [[0., .35, 0.], [0., .50, 0.]], 'openingRadiusMm': .08,
    }}
    assert values(sample(engine, breach_plane)) == [0, 0, 3, 3]


def test_section_discloses_coarse_vessels_without_local_wall_authority():
    labels = np.zeros((12, 8, 5), dtype=np.uint16)
    known, unresolved, partial_gap = [(x, y, 2) for x, y in ((2, 3), (9, 6), (9, 3))]
    labels[known] = labels[unresolved] = labels[partial_gap] = 3

    def source_cell(location):
        return int(np.ravel_multi_index(location, labels.shape))

    def path(key, y, owners, samples):
        return {'id': f'path-{key}', 'sourcePathIndex': key, 'pointsRasMm': [[float(x), y, 2.] for x in (2, 3, 5, 7, 9)],
                'lumenRadiiMm': [.4]*5, 'wallThicknessMm': .15, 'kind': 'unknown',
                'wallOwnerCells': [source_cell(p) for p in owners],
                'sourceCells': [source_cell(p) if p is not None else None for p in samples],
                'flowEdgeId': None, 'hydraulicArcMm': None}

    profile = {'schema': 'resectionlab.vessel-lumen.v1', 'localWallSupportRevision': 1,
               'coverage': {'sourcePaths': 2, 'boundPaths': 2, 'excludedPaths': 0},
               'source': {'assetSha256': 'a'*64, 'centrelineSha256': 'b'*64,
                          'calibreBasis': 'Generated test conduit', 'wallBasis': 'Generated test wall'},
               'segments': [path(0, 2., [known, partial_gap], [known, known, None, None, None]),
                            path(1, 5., [unresolved], [None]*5)]}
    regions = [{'id': 3, 'name': 'Vessel', 'material': 'vessel'}]
    engine = SurgicalEngine(SurgicalScene(labels, np.eye(4), regions, {},
        {'tissuePhysicsV2': default_profile(), 'vesselLumenV1': profile}))
    plane = {'origin': [1.5, 2.5, 2.], 'across': [1., 0., 0.], 'down': [0., 1., 0.],
             'width': 8, 'height': 4, 'stepMm': 1.}
    pixels, coverage, mask = _sample_details(engine, plane, lambda: None)
    assert np.all(pixels == 0)
    assert coverage == {'annularWallSamples': 0, 'unboundVesselSamples': 2}
    assert mask == b'\x80\x00\x00\x80'

    wall = {**plane, 'origin': [2.4375, 2.4125, 2.], 'width': 1, 'height': 1, 'stepMm': .125}
    assert values(sample(engine, wall)) == [3]


@pytest.mark.parametrize('change', (
    {'width': 1000000}, {'width': 2.0}, {'height': 0}, {'stepMm': .05},
    {'width': 400, 'height': 500, 'stepMm': .3}, {'origin': [0., float('nan'), 0.]},
    {'across': [-1., 0., 0.]}, {'across': [0., 2., 0.]},
))
def test_rejects_nonphysical_or_unbounded_requests(change):
    scene, plane = field()
    with pytest.raises(ValueError):
        sample(SimpleNamespace(scene=scene), {**plane, **change})


def test_exact_inspection_limits_archive_state_branch_cursor_and_frame():
    scene, plane = field()
    accepted = SimpleNamespace(scene=scene, state_id='state',
                               occupancy=lambda: MaterialOccupancy(scene.labels, set(), {}))
    archive = object()
    entry = SimpleNamespace(artifacts=archive)
    session = SimpleNamespace(_get_case=lambda case: entry, surgical_sessions={
        'case': (None, accepted, {'branchId': 'branch', 'position': 19}, archive)})
    request = SimpleNamespace(check=lambda: None)
    args = {'caseHash': 'case', 'sceneId': 'scene', 'stateId': 'state', 'branchId': 'branch', 'position': 19, 'plane': plane}
    section = inspect(session, args, request)
    assert values(section['regionIdsU16LE']) == [0, 10, 10, 0, 21, 0, 0]
    assert section['vascularCoverage'] == {'annularWallSamples': 0, 'unboundVesselSamples': 1}
    assert base64.b64decode(section['unresolvedVesselMaskBitsLE']) == b'\x20'
    before_vessel={**plane,'width':5}
    before=inspect(session,{**args,'plane':before_vessel},request)
    assert 'unresolvedVesselMaskBitsLE' not in before
    for key, value in [('caseHash', 'wrong'), ('sceneId', 'wrong'), ('stateId', 'wrong'), ('branchId', 'wrong'),
                       ('position', 20), ('frameIndex', 0)]:
        assert inspect(session, {**args, key: value}, request) == {'status': 'unavailable'}
    remember_frame(session, ('case', 'scene', 'frame-state', 'branch', 18, 5), archive, accepted)
    remember_frame(session, ('case', 'scene', 'frame-prefetched', 'branch', 18, 6), archive, accepted)
    frame = {**args, 'stateId': 'frame-state', 'position': 18, 'frameIndex': 5}
    assert inspect(session, frame, request)['status'] == 'ready'
    assert inspect(session, {**frame, 'frameIndex': 4}, request) == {'status': 'unavailable'}
    remember_frame(session, ('case', 'scene', 'third-frame', 'branch', 18, 7), archive, accepted)
    assert inspect(session, frame, request) == {'status': 'unavailable'}
    entry.artifacts = object()
    assert inspect(session, {**frame, 'stateId': 'frame-prefetched', 'frameIndex': 6}, request) == {'status': 'unavailable'}
    assert inspect(session, args, request) == {'status': 'unavailable'}
