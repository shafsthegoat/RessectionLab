"""Staged host continuation: plan geometry, resume points and operator estimates (no bridge, no owner drive)."""
from __future__ import annotations

import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts')]

import host_staged_operation as op  # noqa: E402


@pytest.fixture(scope='module')
def table():
    from resectionlab import surgical_host_rehearsal as host
    from host_rehearsal_frame import TableFrame, TableScene
    from tests.test_surgical_host_rehearsal import sphere_host
    _, scene, _ = host.build_host_rehearsal(sphere_host())
    frame = TableFrame(scene)
    return SimpleNamespace(scene=TableScene(scene, frame), frame=frame, rows=[])


def test_plan_fan_stays_in_the_inset_extent_or_the_corridor_cone(table):
    from host_resection_plan import PreoperativeAnatomy
    anatomy = PreoperativeAnatomy(table.scene)
    centre = np.rint(table.scene.inverse[:3, :3] @ anatomy.centroid + table.scene.inverse[:3, 3]).astype(int)
    i, j = centre[:2]
    top = anatomy.cerebral_top[i, j]
    surface = np.array([table.scene.affine[0, 3] + i * table.scene.spacing[0],
                        table.scene.affine[1, 3] + j * table.scene.spacing[1], top + .75])
    plan = op.StagedPlan(table, surface, 0.)
    assert plan.extent_cells == int(anatomy.target.sum())  # No tract or vessel estimate excludes tissue here.
    assert plan.roof_z < surface[2] and plan.roof_z < plan.pivot[2] < surface[2]
    rows = plan.fan(0.) + plan.fan(14.)
    assert rows
    for row in rows:
        d = np.asarray(row['direction'])
        assert math.degrees(math.acos(-d[2])) == pytest.approx(row['tiltDeg'], abs=1e-6)
        for s in np.arange(0., row['endS'] + 1e-9, .5):
            assert plan.admissible(plan.pivot + s * d)
    necks = plan.neck_lines()
    assert len(necks) == 6 and all(row['direction'] == [0., 0., -1.] for row in necks)
    assert all(math.hypot(*(np.asarray(row['origin'][:2]) - plan.pivot[:2])) == pytest.approx(op.NECK_OFFSET_MM)
               for row in necks)
    closed = plan.fan(14., closed=[0.])
    assert all(abs((row['azimuthRad'] + math.pi) % (2 * math.pi) - math.pi) > op.SECTOR_HALF_WIDTH_RAD for row in closed)
    assert plan.summary()['stopBandMm'] == op.STOP_BAND_MM


def test_plan_reports_the_intratumoural_tract_it_removes_without_changing_the_extent(table):
    import copy
    from host_resection_plan import PreoperativeAnatomy
    from resectionlab.surgical_vessel_bleeding import _runs
    anatomy = PreoperativeAnatomy(table.scene)
    centre = np.rint(table.scene.inverse[:3, :3] @ anatomy.centroid + table.scene.inverse[:3, 3]).astype(int)
    surface = np.array([table.scene.affine[0, 3] + centre[0] * table.scene.spacing[0],
                        table.scene.affine[1, 3] + centre[1] * table.scene.spacing[1],
                        anatomy.cerebral_top[centre[0], centre[1]] + .75])
    plain = op.StagedPlan(table, surface, 0.)
    assert plain.summary()['plannedIntratumouralTractRemovalMm3'] == {}
    # A tract estimate wholly inside the lesion: the plan still treats it as lesion.
    scene = copy.copy(table.scene)
    scene.properties = {**table.scene.properties, 'hostTractMembershipV1': {
        'frame': 'source-working-grid', 'regions': {'Arcuates (tract)': _runs(np.flatnonzero(anatomy.target))}}}
    plan = op.StagedPlan(SimpleNamespace(scene=scene, frame=table.frame, rows=[]), surface, 0.)
    assert np.array_equal(plan.extent, plain.extent)
    assert plan.summary()['plannedIntratumouralTractRemovalMm3'] == {
        'Arcuates (tract)': float(plain.extent.sum()) * float(scene.voxel_mm3)}


def test_tract_estimate_uses_the_registered_point_and_ignores_unregistered_readings():
    plan = SimpleNamespace(scene=SimpleNamespace(inverse=np.eye(4), shape=(4, 4, 4)),
                           d_tract=np.arange(64, dtype=float).reshape(4, 4, 4))
    reading = {'imageAssociation': 'registered-preoperative', 'position': [1., 2., 3.],
               'tracts': [{'estimatedDistanceMm': 0., 'regionName': 'Arcuates (tract)'},
                          {'estimatedDistanceMm': None, 'regionName': 'CSTs (tract)'}]}
    distance, nearest = op.tract_estimate(plan, reading)
    assert distance == plan.d_tract[1, 2, 3] and nearest == (0., 'Arcuates (tract)')
    assert op.tract_estimate(plan, {**reading, 'imageAssociation': 'unregistered'}) == (None, None)
    assert op.tract_estimate(plan, None) == (None, None)


def test_cavity_wall_area_counts_faces_between_swept_and_unswept_tissue():
    tissue = np.ones((5, 5, 5), dtype=bool)
    swept = np.zeros_like(tissue)
    swept[2, 2, 2] = True
    aspirator = SimpleNamespace(tissue=tissue, swept=swept)
    assert op.cavity_wall_area(aspirator) == 6.
    swept[2, 2, 3] = True
    assert op.cavity_wall_area(aspirator) == 10.


def test_resume_index_follows_pause_named_stage_and_internal_stage_checkpoints():
    checkpoints = [(name, 'treatment', None) for name in ('field-reassessed', 're-registered', 'corridor-opened',
                                                            'resected', 'haemostasis')]
    pause = {'action': {'operation': 'assessResection', 'assessment': {'decision': 'pause'}}}
    live = SimpleNamespace(resume='last-accepted', rows=[pause])
    assert op.resume_index(live, checkpoints) == 0
    live.resume = 're-registered'
    assert op.resume_index(live, checkpoints) == 2
    live.resume = 'resection-stage-3'
    assert op.resume_index(live, checkpoints) == 3
    for name in ('stage-5-wet', 'stage-5-controlled'):
        live.resume = name
        assert op.resume_index(live, checkpoints) == 3
    live.resume = 'last-accepted'
    live.rows = [{'action': {'operation': 'inspect'}}]
    with pytest.raises(ValueError):
        op.resume_index(live, checkpoints)


def test_septum_and_cavity_shape_report_thin_retained_walls():
    extent = np.zeros((9, 5, 5), dtype=bool)
    extent[1:8, 1:4, 1:4] = True
    plan = SimpleNamespace(extent_now=extent, tumour_now=extent, scene=SimpleNamespace(labels=extent.astype(int)))
    swept = np.zeros_like(extent)
    swept[1:4, 1:4, 1:4] = True
    swept[5:8, 1:4, 1:4] = True  # Two slots with a one-cell septum at i = 4.
    thin = op.septum_cells(plan, swept)
    assert thin[4, 1:4, 1:4].all() and thin.sum() == 9
    shape = op.cavity_shape(plan, swept)
    assert shape['connectedComponents'] == 2 and shape['thinnestRetainedWallCells'] == 1
    swept[4, 1:4, 1:4] = True
    shape = op.cavity_shape(plan, swept)
    assert shape['connectedComponents'] == 1 and shape['septumCellsUnder3'] == 0


def test_field_pool_view_reports_gravity_and_free_surface(monkeypatch):
    from resectionlab import surgical_field_pools as pools
    import resectionlab.surgical_position as position
    monkeypatch.setattr(position, 'describe_position', lambda _: {'gravityRasMPerS2': [0., 0., -9.8]})
    scene = SimpleNamespace(shape=(4, 4, 4), voxel_mm3=1., affine=np.eye(4),
                            points=lambda ids: np.column_stack(np.unravel_index(np.asarray(ids), (4, 4, 4))).astype(float))
    cells = {int(np.ravel_multi_index(c, (4, 4, 4))): v for c, v in (((1, 1, 0), 1.), ((1, 1, 1), .5), ((3, 3, 3), .2))}
    scene.identity = 'test-scene'
    engine = SimpleNamespace(state={'patientPosition': {}, 'fluid': {str(k): v for k, v in cells.items()}}, scene=scene)
    view = pools.view(engine, 'state-a')['displayFieldPoolsV1']
    assert view['gravityRasUnit'] == [0., 0., -1.] and view['audience'] == 'display-only'
    assert [p['cells'] for p in view['pools']] == [2, 1]
    assert view['pools'][0]['freeSurfaceHeightMm'] == pytest.approx(1.)  # Half-filled top cell centred at z = 1.


def test_a_turn_that_meets_the_parked_left_hand_backs_out_and_re_enters():
    calls = []

    class Hand:
        side = 'right'
        clearance = 26.
        parking = [70., -20., 26.]
        slot = {'position': [0., 0., 5.], 'quaternion': [1., 0., 0., 0.], 'instrument': 'cusa'}

        def action(self, label, operation, duration=.1, **kwargs):
            calls.append(label)
            if label.startswith('Turn the aspirator') and sum(c.startswith('Turn') for c in calls) == 1:
                return {'status': 'partial', 'reasonCode': 'TOOL_COLLISION', 'reason': 'TOOL_COLLISION:left', 'events': []}
            return {'status': 'accepted', 'events': []}

    rows = [{'index': 41}]
    live = SimpleNamespace(rows=rows, view={'slots': {'right': {'active': False, 'inserted': True}}})
    plan = SimpleNamespace(pivot=np.array([0., 0., -10.]), surface=np.array([0., 0., -5.]))
    aspirator = op.Aspirator.__new__(op.Aspirator)
    aspirator.live, aspirator.hand, aspirator.plan = live, Hand(), plan
    aspirator.mounted, aspirator.mounted_origin, aspirator.crossings = [0., 0., -1.], None, []
    parked = []
    aspirator.assistant = 'left'
    aspirator.clearance = SimpleNamespace(clear=lambda *a, **k: True)
    original = op.park_assistant_far
    op.park_assistant_far = lambda live, hand, **kwargs: parked.append(hand)
    try:
        mounted = []
        aspirator.mount = lambda d, o=None: mounted.append(list(d))
        direction = [math.sin(.1), 0., -math.cos(.1)]
        aspirator.reorient(direction)
    finally:
        op.park_assistant_far = original
    assert aspirator.crossings and aspirator.crossings[0]['where'] == 'turn above the cortex'
    assert any('Back the aspirator out' in c for c in calls) and parked == ['left']
    assert mounted == [direction]


def test_stage_progress_is_inferred_from_the_saved_state():
    state = {'lines': [{'stage': 4}, {'stage': 5}], 'fieldControl': [{'stage': 4}], 'completedStages': [3, 4]}
    assert op.stage_progress(state, 5) == 'lines-worked'
    assert op.stage_progress(state, 6) == 'not-started'
    state['fieldControl'].append({'stage': 5})
    assert op.stage_progress(state, 5) == 'field-controlled'
    state['completedStages'].append(5)
    assert op.stage_progress(state, 5) == 'completed'


def test_preoperative_index_converts_the_applied_sag_in_millimetres_and_checks_bounds():
    scene = SimpleNamespace(inverse=np.diag([.5, .5, .5, 1.]), shape=(8, 8, 8), spacing=np.array([2., 2., 2.]))
    plan = SimpleNamespace(scene=scene, sag_cells=1)
    assert op.preoperative_index(plan, [2., 2., 2.]) == (1, 1, 2)  # 2 mm of sag lifts the point one 2 mm cell.
    assert op.preoperative_index(plan, [2., 2., 14.]) is None


def test_patty_retrieval_rereads_its_position_retries_and_records_a_failure():
    objects = [{'id': 'cottonoid-9', 'kind': 'cottonoid', 'status': 'placed', 'positionMm': [0., 0., 1.], 'radiusMm': .5}]
    calls = []

    class Hand:
        side = 'right'
        clearance = 26.
        slot = {'instrument': 'dressing_forceps', 'position': [0., 0., 30.], 'quaternion': [1., 0., 0., 0.]}

        def prepare(self, *args, **kwargs):
            calls.append('prepare')

        def contact(self, label, point, **kwargs):
            calls.append(('grasp', list(point)))
            grasped = abs(point[2] - (objects[0]['positionMm'][2] + .65)) < 1e-9
            if grasped:
                objects[0]['status'] = 'carried'
            return {'events': [{'kind': 'exposure_object_grasped'}] if grasped else []}

        def action(self, label, operation, duration=.1, **kwargs):
            calls.append(label)
            if operation == 'release' and objects[0]['status'] == 'carried':
                objects[0]['status'] = 'retrieved'
                return {'events': [{'kind': 'exposure_object_retrieved'}]}
            return {'events': []}

        def withdraw(self, label):
            calls.append(label)
    live = SimpleNamespace(view={'operativeExposureV1': {'objects': objects}})
    objects[0]['positionMm'] = [0., 0., -1.]  # The patty settled with the bed during the hold.
    record = op.retrieve_patty(live, Hand(), 'cottonoid-9')
    assert record['retrieved'] and record['attempts'] == 1
    assert ('grasp', [0., 0., -.35]) in calls
    objects[0].update(status='placed')
    failing = Hand()
    failing.contact = lambda *a, **k: {'events': []}
    record = op.retrieve_patty(live, failing, 'cottonoid-9', attempts=2)
    assert not record['retrieved'] and record['attempts'] == 2 and record['reason']


def test_a_pool_one_pass_could_not_clear_is_recorded_and_not_chased_again(monkeypatch):
    surveys = iter([{'pools': [{'mixedFluidMm3': 2., 'ij': [4, 5], 'topRasMm': [0., 0., 0.]}]}] * 6)
    passes = []
    monkeypatch.setattr(op, 'aspirate_tunnels', lambda live, aspirator, pools: passes.append([p[1] for p in pools]) or [])
    import host_rehearsal_actions as actions
    monkeypatch.setattr(actions, '_return_assistant', lambda live, hand: None)
    monkeypatch.setattr(actions, '_survey', lambda *a, **k: next(surveys))

    class Access:
        def __init__(self, *a):
            pass

        def suction_tip(self, point):
            return None
    monkeypatch.setattr(actions, 'AxialFieldAccess', Access)
    frame = SimpleNamespace(point=lambda p: np.asarray(p, dtype=float))
    live = SimpleNamespace(view={'metrics': {'fluidRemovedMm3': 0.}}, frame=frame, scene=SimpleNamespace(spacing=[1., 1., 1.]),
                           rows=[{'index': 7}])
    aspirator = SimpleNamespace()
    for _ in range(2):
        _, unreachable = op.suction_field(live, None, np.zeros(3), radius=5., aspirator=aspirator)
        assert unreachable == [(4, 5)]
    assert passes == [[(4, 5)]]  # One pass only; the second call leaves the recorded pool.
    row = aspirator.unreachable[(4, 5)]
    assert row['volumeMm3'] == 2. and row['recordedAtAction'] == 7


def test_each_worked_line_is_swept_once_per_tail():
    line = {'tiltDeg': 7., 'azimuthRad': .5, 'origin': None, 'tipMm': [0., 0., -9.], 'direction': [0., 0., -1.]}
    aspirator = SimpleNamespace(lines=[line], swept_lines={op._line_key(line)})
    record = op.sweep_tunnels(SimpleNamespace(view={'metrics': {'fluidRemovedMm3': 0.}}), aspirator)
    assert record == {'lines': 0, 'swept': 0, 'fluidRemovedMm3': 0., 'alreadySwept': 1}
