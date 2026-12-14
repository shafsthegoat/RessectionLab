"""Focused material regressions for the generated three-layer operative scene."""

import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.generated_glioma_walkthrough_case import build_glioma_case
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab import surgical_operative_exposure as exposure


@pytest.fixture(scope='module')
def scene():
    return build_glioma_case()[1]


def test_reflected_and_removed_material_identities_match_numpy(scene, monkeypatch):
    from resectionlab import native_backend
    from resectionlab.surgical_exposure_geometry import moved

    engine = SurgicalEngine(scene)
    bodies = engine.state[exposure.PROPERTY]['bodies']
    bodies['scalp']['angleRad'] = math.radians(100)
    bodies['dura']['angleRad'] = math.radians(95)
    bodies['bone']['translationMm'] = [0., 0., 1.5]
    with monkeypatch.context() as patch:
        patch.setattr(native_backend, 'exposure_moved_pairs', lambda *args: None)
        before = moved(engine)
        # Erased identities must stay absent even when another source moves to the same cell.
        engine.state['removed'] = [src for src, _ in before[::7]]
        expected = moved(engine)
    assert expected and len(expected) < len(before)
    removed = set(engine.state['removed'])
    for name, body in exposure.summary(engine)['bodies'].items():
        sources = set(scene.properties[exposure.PROPERTY]['bodies'][name]['cells'])
        assert set(body.get('removedCells', [])) == sources & removed
        assert set(body['cells']) == sources - removed
        assert len(body['cells']) == len(body['centersMm'])
    admitted = native_backend.backend_identity()['counters']['exposureMovedPairAdmissions']
    assert moved(engine) == expected
    native = native_backend.implementation_identity()[1]
    if native is not None and hasattr(native, 'exposure_moved_pairs'):
        assert native_backend.backend_identity()['counters']['exposureMovedPairAdmissions'] == admitted + 3


def test_native_moved_pairs_preserve_folds_and_decline_unsupported_inputs():
    from resectionlab import native_backend

    native = native_backend.implementation_identity()[1]
    if native is None or not hasattr(native, 'exposure_moved_pairs'):
        pytest.skip('Exposure moved-pair native kernel is unavailable')
    pairs = native_backend.exposure_moved_pairs
    coords = np.array([[1, 0, 0], [1, 0, 0], [0, 0, 0], [0, 1, 0]], dtype=np.int64)
    assert pairs([0, 1, 2, 3], coords, (2, 3, 2), {3}) == [(0, 6), (1, 6), (2, 0)]
    assert pairs([6, 6, 0, 2], coords, (2, 3, 2), set()) == []
    coords[0, 0] = 2
    assert pairs([0, 1, 2, 3], coords, (2, 3, 2), {0}) is None
    coords[0, 0] = 0
    assert pairs([np.int64(0), 1, 2, 3], coords, (2, 3, 2), set()) is None
    assert pairs([0, 1, 2, 3], coords, (2, 3, 2), {np.int64(3)}) is None


def test_sheet_curvature_keeps_attached_edge_and_whole_sweep_clear(scene):
    engine = SurgicalEngine(scene)
    name = 'scalp'
    cfg = scene.properties[exposure.PROPERTY]['bodies'][name]
    state = engine.state[exposure.PROPERTY]['bodies'][name]
    ids, rest, lookup, *_ = exposure.rest(engine, name)
    distal = lookup[cfg['gripCell']]
    hinge = [lookup[c] for c, _ in cfg['hingeEdges']]
    hand = engine.state['slots']['left']
    hand.update(
        instrument='membrane_forceps',
        position=exposure.grip_trajectory(scene, name, 0.0),
        quaternion=[1.0, 0.0, 0.0, 0.0],
        parameters={'jawOpeningMm': 0.0},
    )
    state['status'] = 'incised'
    exposure._grasp(
        engine, 'left', name, np.asarray(hand['position']), np.asarray(hand['quaternion']), [cfg['gripCell']]
    )
    for angle in np.linspace(0.0, math.radians(100), 101)[1:]:
        next_state = dict(state, angleRad=float(angle))
        grip = np.asarray(exposure.grip_trajectory(scene, name, angle))
        exposure._clear_body(engine, name, 'left', state, next_state, grip, np.array([1.0, 0.0, 0.0, 0.0]))
        state.update(next_state)
        hand['position'] = grip.tolist()
    positions = exposure.centers(engine, name)
    assert np.max(np.linalg.norm(positions[hinge] - rest[hinge], axis=1)) < 1e-9
    assert np.linalg.norm(positions[distal] - rest[distal]) > 20.0
    assert exposure.geometry_key(engine)[0][0] == pytest.approx(math.radians(100))
    assert engine.occupancy().material_ids([dict(exposure.moved(engine))[int(ids[distal])]]) == [
        int(ids[distal])
    ]
    with pytest.raises(ValueError, match='HINGE_LIMIT'):
        exposure.solve_angle(engine, name, grip + [8.0, 0.0, 0.0])


def test_working_plane_and_closed_jaw_are_required_for_local_seam(scene):
    engine = SurgicalEngine(scene)
    cfg = scene.properties[exposure.PROPERTY]['bodies']['dura']
    body = engine.state[exposure.PROPERTY]['bodies']['dura']
    engine.state[exposure.PROPERTY]['bodies']['bone']['status'] = 'parked'
    slot = engine.state['slots']['right']
    slot.update(instrument='dural_scissors', parameters={'jawOpeningMm': 1.0})
    edge = cfg['seamEdges'][len(cfg['seamEdges']) // 2]
    ends = scene.points(edge)
    pos = ends.mean(axis=0)
    forward = np.array([0.0, 0.0, -1.0])
    normal = ends[1] - ends[0]
    orientation = Rotation.from_matrix(np.column_stack((np.cross(normal, forward), normal, forward)))
    assert exposure.interact(engine, 'right', 'apply', pos, orientation.as_quat(), True, 0.1, edge) == []
    slot['parameters']['jawOpeningMm'] = 0.0
    rolled = orientation * Rotation.from_rotvec([0.0, 0.0, math.pi / 2])
    exposure.interact(engine, 'right', 'apply', pos, rolled.as_quat(), True, 0.1, edge)
    assert cfg['seamEdges'].index(edge) not in body['cut']
    exposure.interact(engine, 'right', 'apply', pos, orientation.as_quat(), True, 0.1, edge)
    assert cfg['seamEdges'].index(edge) in body['cut'] and len(body['cut']) < len(cfg['seamEdges'])
    assert sorted(edge) in engine.state['cutEdges']
    assert body['status'] == 'attached'


def test_portable_counts_and_real_closure_face(scene):
    engine = SurgicalEngine(scene)
    cfg = scene.properties[exposure.PROPERTY]['bodies']['dura']
    body = engine.state[exposure.PROPERTY]['bodies']['dura']
    body['status'] = 'seated'
    anchors = cfg['anchorCells']
    for i in anchors:
        point = scene.points([i])[0]
        assert exposure._anchors(engine, 'needle_driver', 'dura', 'right', point, {i})
    assert body['status'] == 'closed'
    for obj in exposure.summary(engine)['objects']:
        assert obj['kind'] == 'suture'
        assert obj['marginErrorMm'] == 0.0
        assert np.linalg.norm(np.subtract(*obj['endpointsMm'])) >= 1.0
        assert obj['positionMm'][2] == scene.points([obj['sourceCell']])[0, 2] + 0.5
    cargo = {
        'id': 'cottonoid-3',
        'body': 'field',
        'kind': 'cottonoid',
        'heldBy': 'left',
        'radiusMm': 1.0,
        'status': 'carried',
        'positionMm': [32.0, 32.0, 60.0],
        'offset': [0.0, 0.0, 0.0],
    }
    engine.state[exposure.PROPERTY]['objects'].append(cargo)
    assert exposure.holding(engine, 'left')
    with pytest.raises(ValueError, match='REQUIRES_EXTERIOR'):
        exposure.release(engine, 'left')
    cargo['positionMm'] = [32.0, 32.0, 75.0]
    exposure.release(engine, 'left')
    assert not exposure.holding(engine, 'left')
    assert exposure.summary(engine)['objects'][-1]['positionMm'] == [32.0, 32.0, 75.0]
    assert cargo['status'] == 'retrieved'


def test_registered_traction_material_response_and_timestep(scene):
    """Isolate the post-incision material response with identical prescribed motion."""
    measurements = []
    for count in (45, 90):
        engine = SurgicalEngine(scene)
        cfg = scene.properties[exposure.PROPERTY]['bodies']['scalp']
        body = engine.state[exposure.PROPERTY]['bodies']['scalp']
        body.update(status='incised', cut=list(range(len(cfg['seamEdges']))))
        hand = engine.state['slots']['left']
        orientation = np.array([1.0, 0.0, 0.0, 0.0])
        grip = np.asarray(exposure.grip_trajectory(scene, 'scalp', 0.0))
        start = grip + [0, 0, 0.65]
        hand.update(
            instrument='membrane_forceps',
            quaternion=orientation.tolist(),
            position=start.tolist(),
            parameters={'jawOpeningMm': 0.0, 'forceN': 1.2},
        )
        assert exposure.interact(engine, 'left', 'grasp', start, orientation, True, 0.05, [cfg['gripCell']])
        for angle in np.linspace(0.0, math.radians(100.0), count + 1)[1:]:
            point = np.asarray(exposure.grip_trajectory(scene, 'scalp', angle)) + [0, 0, 0.65]
            exposure.interact(engine, 'left', 'move', point, orientation, False, 3.0 / count, [])
            hand['position'] = point.tolist()
        measurements.append(
            [body['angleRad'], body['momentNmm'], *exposure.source_position(engine, 'scalp', cfg['gripCell'])]
        )
        hand['parameters']['jawOpeningMm'] = 1.0
        with pytest.raises(ValueError, match='BEFORE_OPENING_JAWS'):
            exposure.interact(engine, 'left', 'move', point, orientation, False, 0.05, [])
        hand['parameters']['jawOpeningMm'] = 0.0
        with pytest.raises(ValueError, match='REQUIRES_STAY'):
            exposure.release(engine, 'left')
        cell = cfg['anchorCells'][0]
        near = exposure.source_position(engine, 'scalp', cell)
        assert exposure._anchors(engine, 'raney_clip_applier', 'scalp', 'right', near, {cell})
        exposure.release(engine, 'left')
        assert body['status'] == 'supported'
        assert not exposure.holding(engine, 'left')
    assert np.allclose(measurements[0], measurements[1], rtol=0, atol=1e-5)
    assert measurements[0][1] == pytest.approx(
        1.8 * math.radians(100.0) + 0.15 * math.radians(100.0) / 3, abs=1e-5
    )


def test_scalp_clip_pressure_backing_sweep_and_exterior_count(scene, monkeypatch):
    from resectionlab.surgical_operative_clip import check_retrieval_sweep, segments

    engine = SurgicalEngine(scene)
    state = engine.state[exposure.PROPERTY]
    cell = next(
        e['sourceFace'][0] for e in scene.properties['vascularGraphV1']['edges'] if e['id'] == 'scalp'
    )
    point = scene.points([cell])[0]
    exposure._place_object(engine, 'scalp', 'raney-clip', point, cell=cell)
    obj = state['objects'][0]
    record = exposure.summary(engine)['objects'][0]
    backing = np.asarray(record['positionMm'])
    normal = np.asarray(scene.properties[exposure.PROPERTY]['exterior']['normalRas'])
    assert record['sourceContactMm'] == obj['positionMm'] == point.tolist()
    assert (backing - point) @ normal > 2.0
    assert record['clipSegments'][1]['aMm'] == point.tolist()
    assert len(exposure.object_envelopes(engine, obj)) == len(record['clipSegments']) == 4
    q = np.array([1.0, 0.0, 0.0, 0.0])
    slot = engine.state['slots']['right']
    slot.update(instrument='raney_clip_applier', quaternion=q.tolist(), parameters={'jawOpeningMm': 0.0})
    with pytest.raises(ValueError, match='NEEDS_OPEN_MARGIN'):
        exposure._pick(engine, 'right', slot['instrument'], backing, q)
    state['bodies']['scalp']['angleRad'] = math.radians(100)
    assert exposure._pick(engine, 'right', slot['instrument'], backing, q)

    def try_travel(start, end):
        # Public tool motion advances by at most one third of a source voxel.
        count = math.ceil(np.linalg.norm(end - start) / 0.2)
        previous = segments(engine, obj, start)
        for next_point in np.linspace(start, end, count + 1)[1:]:
            next_shape = segments(engine, obj, next_point)
            check_retrieval_sweep(engine, previous, next_shape)
            previous = next_shape

    incision = np.asarray(record['incisionDirectionRas'])
    with pytest.raises(ValueError, match='CARRIED_OBJECT_COLLISION'):
        check_retrieval_sweep(
            engine, segments(engine, obj, backing), segments(engine, obj, backing - 3 * incision)
        )
    inside = backing + 2.6 * incision
    try_travel(backing, inside)
    try_travel(inside, inside + 8 * normal)
    assert (
        len(
            check_retrieval_sweep(
                engine, segments(engine, obj, inside), segments(engine, obj, inside + 8 * normal)
            )
        )
        > 64
    )
    # The backing clears the exterior plane before the pressure jaw does.
    point_on_plane = np.asarray(scene.properties[exposure.PROPERTY]['exterior']['pointRasMm'])
    just_outside = inside + (obj['radiusMm'] + 0.1 - (inside - point_on_plane) @ normal) * normal
    obj['positionMm'] = just_outside.tolist()
    with pytest.raises(ValueError, match='REQUIRES_EXTERIOR'):
        exposure.release(engine, 'right')
    obj['positionMm'] = (just_outside + 4 * normal).tolist()
    assert exposure.release(engine, 'right')[0]['kind'] == 'exposure_object_retrieved'
    assert obj['sourceCell'] == cell

    # Simulate cancellation after the first full batch in an unobstructed sweep.
    touched_many = engine.touched_many
    batches = []

    def observed(queries):
        answer = touched_many(queries)
        batches.append(len(queries))
        return answer

    def check():
        if 64 in batches:
            raise TimeoutError('cancelled between geometry batches')

    monkeypatch.setattr(engine, 'touched_many', observed)
    monkeypatch.setattr(engine, '_transition_check', check, raising=False)
    with pytest.raises(TimeoutError, match='cancelled between geometry batches'):
        check_retrieval_sweep(
            engine, segments(engine, obj, inside), segments(engine, obj, inside + 8 * normal)
        )
    assert batches == [4, 64]


def test_cutting_work_requires_local_perforation_and_releases_only_complete_bone(scene):
    engine = SurgicalEngine(scene)
    cfg = scene.properties[exposure.PROPERTY]['bodies']['bone']
    body = engine.state[exposure.PROPERTY]['bodies']['bone']
    engine.state[exposure.PROPERTY]['bodies']['scalp']['angleRad'] = math.radians(100.0)
    params = {'forceN': 7.0, 'radiusMm': 0.75, 'duty': 0.8, 'rpm': 60000.0}
    kerf = set(cfg['kerfCells'])
    with pytest.raises(ValueError, match='PILOT_REQUIRED'):
        exposure._cut_bone(engine, 'craniotome', {min(kerf)}, 0.1, params)
    port = set(cfg['portCells'])
    params['radiusMm'] = 2.0
    exposure._cut_bone(engine, 'cranial_drill', port, 0.001, params)
    assert engine.state['removed'] == []
    assert engine.state['drillingV2']['cuttingWorkJ'] > 0.0
    exposure._cut_bone(engine, 'cranial_drill', port, 10.0, params)
    assert set(engine.state['removed']) == port and body['status'] == 'attached'
    # Feed successive real source contacts from the eroded perforation along
    # retained neighbors. This measures local work and connectivity, upstream
    # guard/footplate clearance is separately verified by the public episode.
    params['radiusMm'] = 0.75
    for _ in range(100):
        frontier = kerf - set(engine.state['removed'])
        if not frontier:
            break
        before = len(engine.state['removed'])
        exposure._cut_bone(engine, 'craniotome', frontier, 10.0, params)
        assert len(engine.state['removed']) > before
        attached = {j for _, j in cfg['seamEdges']} - set(engine.state['removed'])
        if attached:
            assert body['status'] == 'attached'
    assert body['status'] == 'free'
    assert len(body['cut']) == len(cfg['seamEdges'])
    assert not set(cfg['cells']) & set(engine.state['removed'])
    assert engine.state['debrisMm3'] == pytest.approx(len(port | kerf) * scene.voxel_mm3)


def test_unpowered_and_uncleared_kerf_stop_without_moving_source(scene):
    engine = SurgicalEngine(scene)
    config = scene.properties[exposure.PROPERTY]['bodies']['bone']
    engine.state[exposure.PROPERTY]['bodies']['scalp']['angleRad'] = math.radians(100)
    params = {'rpm': 0.0, 'forceN': 7.0, 'duty': 1.0, 'radiusMm': 0.75}
    with pytest.raises(ValueError, match='KERF_DRIVE_REQUIRED'):
        exposure._cut_bone(engine, 'craniotome', {config['kerfCells'][0]}, 0.1, params)
    assert engine.state['removed'] == []
    center = np.asarray(config['restCenterMm'])
    q = np.array([1.0, 0.0, 0.0, 0.0])
    hand = engine.state['slots']['right']
    hand.update(instrument='craniotome', position=(center + [0, 0, 12]).tolist(), quaternion=q.tolist())
    with pytest.raises(ValueError, match='KERF_FEED_REQUIRES_CUTTING_DWELL'):
        exposure.check_motion(engine, 'right', 'apply', center, q)
    assert engine.state[exposure.PROPERTY]['bodies']['bone']['status'] == 'attached'
    assert engine.state['removed'] == []


def test_access_footprint_revision_centres_the_closed_access_footprint_on_the_planned_craniotomy(scene):
    """``accessFootprintRevision: 1`` moves the closed-access footprint's axis only: same radius, same depth rule."""
    import copy
    from types import SimpleNamespace
    from resectionlab import surgical_world_clock as world

    engine = SurgicalEngine(scene)
    config = copy.deepcopy(scene.properties[exposure.PROPERTY])
    dura = config['bodies']['dura']
    n, centre = np.asarray(dura['outward'], float), np.asarray(dura['restCenterMm'], float)
    lateral = np.cross(n, [1., 0., 0.] if abs(n[0]) < .9 else [0., 1., 0.])
    lateral /= np.linalg.norm(lateral)
    craniotomy = centre + 5. * lateral
    stub = SimpleNamespace(scene=SimpleNamespace(properties={**scene.properties, exposure.PROPERTY: config}),
                           state=copy.deepcopy(engine.state))
    stub.state['slots']['right']['instrument'] = 'scalpel'
    config['accessDepthFootprintMm'] = 8.
    beside = centre - 6. * lateral - 3. * n      # 6 mm from the dura's centre, 11 mm from the craniotomy axis
    inside = craniotomy + 2. * lateral - 3. * n  # 7 mm from the dura's centre, 2 mm from the craniotomy axis
    shallow = craniotomy + .4 * n                # above the dural plane: never refused by depth

    def refused(point):
        outcomes = []
        for check in (lambda: exposure.closed_access_depth(stub, point), lambda: world._access_check(stub, 'right', point)):
            try:
                check()
                outcomes.append(False)
            except ValueError as error:
                assert str(error) == 'OPERATIVE_INTRACRANIAL_ACCESS_CLOSED'
                outcomes.append(True)
        assert outcomes[0] == outcomes[1]   # the world clock's access check is the same test
        return outcomes[0]
    assert [refused(p) for p in (beside, inside, shallow)] == [True, True, False]
    config.update(accessFootprintRevision=1, accessFootprintCenterMm=craniotomy.tolist())
    assert [refused(p) for p in (beside, inside, shallow)] == [False, True, False]
    # Open access lifts the test in both revisions.
    stub.state[exposure.PROPERTY]['bodies']['scalp']['angleRad'] = math.pi / 2
    stub.state[exposure.PROPERTY]['bodies']['dura']['angleRad'] = math.pi / 2
    stub.state[exposure.PROPERTY]['bodies']['bone']['status'] = 'parked'
    assert not refused(inside)


def test_exposure_gate_revision_lifts_procedural_gates_only(scene):
    """``exposureGateRevision: 1``: recorded in the state by a configure action; without it the gates are unchanged.
    With it bone is cut where the burr meets it under a covering scalp angle, a cutter needs removed bone beside it,
    and a reflected sheet is released without a stay; the drive law still refuses an unpowered cutter."""
    cfg = scene.properties[exposure.PROPERTY]['bodies']['bone']
    params = {'forceN': 7.0, 'radiusMm': 2.0, 'duty': 0.8, 'rpm': 60000.0}
    plain = SurgicalEngine(scene)
    with pytest.raises(ValueError, match='OPERATIVE_SKULL_COVERED'):
        exposure._cut_bone(plain, 'cranial_drill', set(cfg['cells'][:4]), 10.0, params)
    engine = SurgicalEngine(scene)
    outcome = engine.step({'slot': 'left', 'operation': 'configure', 'exposureGateRevision': 1})
    assert outcome['status'] == 'accepted' and engine.state['exposureGateRevision'] == 1
    assert engine.step({'slot': 'left', 'operation': 'move', 'exposureGateRevision': 1})['status'] == 'rejected'
    with pytest.raises(ValueError, match='OPERATIVE_PILOT_REQUIRED'):
        exposure._cut_bone(engine, 'craniotome', {cfg['kerfCells'][0]}, 0.1, dict(params, radiusMm=.75))
    inside = set(cfg['cells'][:4])   # flap bone, not the authored port
    exposure._cut_bone(engine, 'cranial_drill', inside, 10.0, params)
    assert inside <= set(engine.state['removed'])
    with pytest.raises(ValueError, match='KERF_DRIVE_REQUIRED'):
        exposure._cut_bone(engine, 'craniotome', {cfg['kerfCells'][0]}, 0.1, dict(params, rpm=0.))
    sheet = engine.state[exposure.PROPERTY]['bodies']['scalp']
    sheet.update(status='held', heldBy='right', angleRad=math.radians(100.), grip={'cells': []})
    exposure.release(engine, 'right')
    assert sheet['status'] == 'supported' and sheet['heldBy'] is None
