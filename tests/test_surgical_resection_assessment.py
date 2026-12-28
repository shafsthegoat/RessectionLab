import copy
import json
import zlib

import numpy as np
import pytest

from scripts.generated_glioma_walkthrough_case import build_glioma_case
from resectionlab import surgical_functional_mapping, surgical_navigation
from resectionlab import surgical_brain_shift as shift, surgical_vessel_bleeding as bleeding
from resectionlab import surgical_suction_traction as traction
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_frame_replay import SurgicalFrameCache, _ObservedFrames
from resectionlab.surgical_operator_observation import project
from resectionlab.surgical_replay_cache import SurgicalReplayCache
from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships


@pytest.fixture(scope='module')
def scene():
    _, base, _ = build_glioma_case()
    props = {**base.properties, 'navigationV1': surgical_navigation.default_property(seed=9),
             'functionalMappingV1': surgical_functional_mapping.declaration()}
    return propagate_original_target_memberships(base, SurgicalScene(
        base.labels, base.affine, base.regions, base.source, props))


def assess(decision='stop', reason='uncertain-margin', **choice):
    return {'slot': 'right', 'operation': 'assessResection', 'duration': 0,
            'assessment': {'decision': decision, 'reason': reason, **choice}}


def step(engine, action):
    result = engine.step(action)
    assert result['status'] == 'accepted', result.get('reason')
    return result


def inspect_field():
    return {'slot': 'left', 'operation': 'inspect', 'duration': .2, 'bedSiteRasMm': [32., 32., 57.]}


def test_public_depth_compares_visible_surfaces_along_the_same_physical_sightline():
    from types import SimpleNamespace
    from resectionlab.surgical_resection_assessment import compare_axial_surfaces

    # The inward axis points along world -X and a depth step is 1.5 mm.
    affine = np.array([[0., 0., 1.5, 10.], [2., 0., 0., -20.], [0., 3., 0., 30.], [0., 0., 0., 1.]])
    grid = SimpleNamespace(affine=affine, inverse=np.linalg.inv(affine), spacing=[2., 3., 1.5])

    def reading(n, i, j, level, *, blocked=False, revision=2):
        def ras(x, y, z):
            return (affine @ [x, y, z, 1.])[:3].tolist()
        return {'kind': 'surface-fluid-inspection', 'actionNumber': n, 'fieldOpticsRevision': revision,
                'aimRasMm': ras(i + .1, j - .2, level + 1.), 'operativeBedOpen': True,
                'after': {'centerObscured': blocked, 'surfaceRasMm': None if blocked else ras(i, j, level)}}

    rows = [reading(4, 2, 3, 9), reading(6, 3, 3, 12), {'kind': 'navigation'}, reading(10, 2, 3, 3)]
    assert compare_axial_surfaces(grid, rows, 1) is None
    assert compare_axial_surfaces(grid, rows, 3) == {'priorActionNumber': 4, 'deeperMm': 9.}
    higher = [*rows, reading(11, 2, 3, 5)]
    assert compare_axial_surfaces(grid, higher, 4) == {'priorActionNumber': 10, 'deeperMm': -3.}
    history = [{'events': []} for _ in range(11)]
    history[6]['events'].append({'kind': 'body_returned', 'body': 'bone'})
    assert compare_axial_surfaces(grid, rows, 3, history) is None
    assert compare_axial_surfaces(grid, higher, 4, history) == {'priorActionNumber': 10, 'deeperMm': -3.}
    closed = {**rows[-1], 'operativeBedOpen': False}
    assert compare_axial_surfaces(grid, [rows[0], closed], 1) is None
    assert compare_axial_surfaces(grid, [closed, higher[-1]], 1) is None
    historical = [{k: v for k, v in row.items() if k != 'operativeBedOpen'} for row in rows]
    receipts = [{'events': []} for _ in range(11)]
    for n, (body, status) in enumerate((('dura', 'supported'), ('scalp', 'supported'), ('bone', 'parked'))):
        receipts[n]['events'].append({'body': body, 'kind': 'exposure_body_released', 'status': status})
    assert compare_axial_surfaces(grid, historical, 3, receipts)['deeperMm'] == 9.
    receipts[3]['events'].append({'body': 'dura', 'kind': 'exposure_body_grasped'})
    assert compare_axial_surfaces(grid, historical, 3, receipts) is None
    for unavailable in (reading(7, 2, 3, 3, blocked=True), reading(7, 2, 3, 3, revision=1)):
        assert compare_axial_surfaces(grid, [rows[0], unavailable], 1) is None
        assert compare_axial_surfaces(grid, [rows[0], unavailable, rows[3]], 2) is None


@pytest.mark.parametrize('exposure', ['closed', 'held', 'supported'])
def test_public_comparison_requires_stable_open_bed_in_revised_rehearsal(scene, exposure):
    from test_surgical_brain_shift import open_access, with_properties

    opted = with_properties(scene, operativeExposureV1={**scene.properties['operativeExposureV1'],
                           'fieldCompositionRevision': 1},
                           vesselBleedingV1=bleeding.declare(scene.labels, scene.regions, scene.affine))
    engine = SurgicalEngine(opted)
    if exposure != 'closed':
        open_access(engine)
    if exposure == 'held':
        engine.state['operativeExposureV1']['bodies']['dura'].update(status='held', heldBy='right')
    observation = {**inspect_field(), 'fieldOpticsRevision': 2}
    step(engine, observation)
    step(engine, observation)
    row = engine.view()['operatorObservationV1']['fieldInspection']
    assert not row['after']['centerObscured'] and row['after']['surfaceRasMm'] is not None
    assert all(item['operativeBedOpen'] is (exposure == 'supported') for item in engine.state['observations'])
    if exposure == 'supported':
        assert row['sameSightlineDepth'] == {'priorActionNumber': 1, 'deeperMm': 0.}
    else:
        assert 'sameSightlineDepth' not in row


def test_revised_suction_feedback_tracks_the_native_other_hand_release_and_only_its_boundary(scene):
    from test_surgical_brain_shift import open_access, with_properties

    engine = SurgicalEngine(with_properties(scene, suctionTractionV1={'schema': traction.SCHEMA},
        brainShiftV1=shift.default_property(scene, settlingSeconds=.8, settlingSteps=2)))
    step(engine, {'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'duration': .1})
    open_access(engine)
    survey = {'slot': 'right', 'operation': 'inspect', 'duration': .5}
    step(engine, survey)
    assert engine.state['brainShiftV1']['level'] == 1
    seated = [36., 36., 58.]
    engine.state['slots']['left'].update(instrument=traction.INSTRUMENT, position=seated,
                                         quaternion=[1., 0., 0., 0.], inserted=True)
    assert 'suctionGrip' not in project(engine, engine.state_id)
    step(engine, {'slot': 'left', 'operation': 'activate', 'duration': .05,
                  'parameters': {'aspiration': .2, traction.SHIFT_REVISION_PARAMETER: 1}})
    assert project(engine, engine.state_id)['suctionGrip'] == {'left': {'engaged': True}}
    off = engine.clone()
    step(off, {'slot': 'left', 'operation': 'apply', 'duration': .1, 'parameters': {'aspiration': 0.}})
    assert project(off, off.state_id)['suctionGrip'] == {'left': {'engaged': False, 'release': {
        'reason': 'vacuum-off', 'actionNumber': len(off.actions),
        'elapsedSeconds': off.state[traction.PROPERTY]['releases'][-1]['timeSeconds']}}}

    sampled = _ObservedFrames.from_engine(engine)
    sampled._frames = []
    sampled._next_frame_time = engine.state['elapsedSeconds']
    receipt = step(sampled, {**survey, 'duration': .65})
    assert any(event['kind'] == 'suction_hold_released' and event['slot'] == 'left' for event in receipt['events'])
    endpoint = sampled.snapshot()
    release, = sampled.state[traction.PROPERTY]['releases']
    expected = {'left': {'engaged': False, 'release': {
        'reason': 'hold-force-exceeded', 'actionNumber': len(sampled.actions), 'elapsedSeconds': release['timeSeconds']}}}
    assert project(sampled, sampled.state_id)['suctionGrip'] == expected
    assert sampled.snapshot() == endpoint

    for frame in sampled._frames:
        engine.state = json.loads(zlib.decompress(frame['state']))
        grips = project(engine, frame['stateId'])['suctionGrip']
        if engine.state[traction.PROPERTY]['releases']:
            assert grips == expected
            break
        assert grips == {'left': {'engaged': True}}
    else:
        pytest.fail('Expected a recorded native microstep containing the release')
    assert sampled.state['slots']['left']['position'] == seated
    step(sampled, {**survey, 'duration': .1})
    assert 'release' not in project(sampled, sampled.state_id)['suctionGrip']['left']
    sampled.state['slots']['left'].update(instrument='irrigation', inserted=False)
    assert 'suctionGrip' not in project(sampled, sampled.state_id)


def test_assessment_is_bound_to_observations_and_reconstructed_at_the_exact_boundary(scene, tmp_path):
    engine = SurgicalEngine(scene)
    assert 'operatorObservationV1' not in engine.view()
    for instrument in ('navigation_pointer', 'subcortical_probe'):
        step(engine, {'slot': 'right', 'operation': 'exchange', 'instrument': instrument, 'duration': .05})
        step(engine, {'slot': 'right', 'operation': 'inspect', 'duration': .05})
    step(engine, inspect_field())
    readings = engine.observe()['observations']
    assert [r['kind'] for r in readings] == ['navigation', 'model-estimate', 'surface-fluid-inspection']
    assert readings[-1]['after']['elapsedSeconds'] - readings[-1]['before']['elapsedSeconds'] == pytest.approx(.2)
    before = copy.deepcopy(engine.state)
    action = assess(note='Preoperative pointer only. Deep functional clearance remains unknown.')
    preview = engine.preview(action)
    assert preview['status'] == 'accepted' and engine.state == before
    result = step(engine, action)
    assert result['stateId'] == preview['stateId'] and result['elapsedSeconds'] == 0
    record = engine.state['resectionAssessmentV1']
    assert {k:v for k,v in engine.state.items() if k != 'resectionAssessmentV1'} == before
    assert record['decision'] == 'stop' and record['reason'] == 'uncertain-margin'
    assert record['actionNumber'] == 6 and record['navigationObservationIndex'] == 0
    assert record['mappingObservationIndices'] == {'subcortical': 1}
    assert record['residualEstimateMm3'] is None and record['patientOutcome'] == 'UNKNOWN'
    assert record['functionalMargin'] == 'UNKNOWN' and record['fieldObservationIndex'] == 2
    assert all(key not in json.dumps([record, readings]) for key in
               ('privilegedTruth', 'openWounds', 'wounds', 'oozingCells', 'trueDistanceToRemainingTumourMm', 'targetRemovedMm3'))
    # A subsequent observation must not silently replace the evidence seen at STOP.
    step(engine, {'slot': 'right', 'operation': 'inspect', 'duration': .05, 'parameters': {'amplitudeMa': 3.}})
    assert engine.view()['resectionAssessmentV1'] == record and len(engine.state['observations']) == 4
    snapshot = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine.restore(scene, snapshot, use_cache=False, force_verify=True)
    assert restored.state_id == engine.state_id and restored.history == engine.history
    assert restored.view()['resectionAssessmentV1'] == record
    public = restored.view()['operatorObservationV1']
    assert public['stateId'] == restored.state_id and public['decisionEvidence']['mapping']['subcortical']['observationIndex'] == 1
    assert public['mapping']['subcortical']['observationIndex'] == 3
    assert 'operatorObservationV1' not in restored.observe()
    frames = SurgicalFrameCache(directory=tmp_path)
    cache = SurgicalReplayCache()
    start, _, first_frame = frames.seek(restored, snapshot, 5, 0, cache)
    end, _, last_frame = frames.seek(restored, snapshot, 5, 1, cache)
    assert 'resectionAssessmentV1' not in start.view()
    assert end.view()['resectionAssessmentV1'] == record
    assert first_frame['observedTimeSeconds'] == last_frame['observedTimeSeconds']
    step(restored, assess('continue', 'planned-accessible-tissue'))
    assert restored.state['resectionAssessmentV1']['mappingObservationIndices'] == {'subcortical': 3}


def test_unknown_coverage_is_recordable_and_invalid_actions_are_atomic(scene):
    engine = SurgicalEngine(scene)
    before = engine.state_id
    empty = engine.preview(assess())['view']['resectionAssessmentV1']
    assert empty['navigationObservationIndex'] is None and empty['mappingObservationIndices'] == {}
    assert empty['fieldObservationIndex'] is None
    assert engine.state_id == before
    for bad in (assess(decision='cured'), assess(reason='safe'), assess(reason='other'),
                assess(note=' '), assess(note='x'*321), assess(note='two\nlines'),
                assess(residualEstimateMm3=0), {**assess(), 'duration': 1.},
                {**assess(), 'pose': {}}, {**assess(), 'parameters': {}},
                {**assess(), 'operation': 'inspect', 'duration': 1.},
                {**inspect_field(), 'operation': 'apply'}, {**inspect_field(), 'bedSiteRasMm': []},
                {**inspect_field(), 'bedSiteRasMm': [0., 0., -500.]}, {**inspect_field(), 'pose': {}},
                {**inspect_field(), 'fieldOpticsRevision': True}, {**inspect_field(), 'fieldOpticsRevision': 3},
                {'slot':'left','operation':'inspect','duration':.1,'fieldOpticsRevision':2}):
        result = engine.step(bad)
        assert result['status'] == 'rejected' and result['stateId'] == before and not engine.actions
    plain = SurgicalScene(np.ones((3,3,3), np.uint16), np.eye(4),
                          [{'id':1, 'name':'brain', 'material':'soft_tissue'}], {'caseId':'unbound'}, {})
    unsupported = SurgicalEngine(plain).step(assess())
    assert unsupported['reasonCode'] == 'RESECTION_ASSESSMENT_REQUIRES_OPERATIVE_SCENE'


def test_inspection_excludes_buried_and_remote_fluid_and_withholds_obscured_surface(scene):
    engine = SurgicalEngine(scene)
    action = inspect_field()
    ij = np.rint(scene.inverse[:3,:3] @ action['bedSiteRasMm'] + scene.inverse[:3,3]).astype(int)[:2]
    top = np.flatnonzero(scene.labels[ij[0], ij[1]])[-1]
    def cell(di, dk):
        return str(np.ravel_multi_index((ij[0] + di, ij[1], top + dk), scene.shape))
    # Above the first intercept, under it, and well beyond the sampled radius.
    engine.state['fluid'] = {cell(0, 2): 1.5, cell(0, -2): 20., cell(12, 2): 39.}
    engine.state['slots']['right']['active'] = True
    assert engine.step(action)['reasonCode'] == 'FIELD_INSPECTION_DEACTIVATE_BOTH_HANDS'
    engine.state['slots']['right']['active'] = False
    step(engine, {**action, 'surveyDuralOpening': True})
    field = engine.state['observations'][-1]
    assert field['before']['mixedFluidMm3'] == pytest.approx(1.5)
    assert field['before']['centerObscured'] and field['before']['surfaceRasMm'] is None
    assert field['before']['obscuredColumns'] == 1
    assert field['before']['visibleColumns'] + 1 == field['sampleColumns']
    pool = field['before']['pools'][0]
    assert pool == {'ij':list(ij), 'topRasMm':scene.points([int(cell(0, 2))])[0].tolist(), 'mixedFluidMm3':1.5}
    survey = engine.view()['operatorObservationV1']['surfaceSurvey']
    assert len(survey['columns']) > field['sampleColumns'] and survey['actionNumber'] == 1
    # The same aim sees the surface when the simulated fluid is subvoxel.
    engine.state['fluid'] = {cell(0, 2): .5}
    step(engine, action)
    before = engine.state['observations'][-1]['before']
    assert before['mixedFluidMm3'] == .5 and not before['centerObscured']
    assert before['surfaceRasMm'] == scene.points([int(cell(0, 0))])[0].tolist()
    assert engine.view()['operatorObservationV1']['surfaceSurvey'] is None


def test_hardware_aware_inspection_excludes_actual_fixture_and_inserted_instrument_capsules(scene):
    from resectionlab.surgical_operative_exposure import _place_object
    from resectionlab.surgical_resection_assessment import _field_columns, _visible_field
    engine = SurgicalEngine(scene)
    action = {**inspect_field(), 'fieldOpticsRevision': 2, 'surveyDuralOpening': True}
    columns, center = _field_columns(scene, action['bedSiteRasMm'])
    top = np.flatnonzero(engine.occupancy()[columns[center]])[-1]
    bed = scene.points([columns[center,top]])[0]
    outward = scene.affine[:3,2]
    fluid_cell = int(columns[center, top+1])
    engine.state['fluid'] = {str(fluid_cell): .5}
    _place_object(engine, 'field', 'cottonoid', bed + 2*outward)

    def field():
        return _visible_field(engine, columns, center, hardware=True)

    assert _visible_field(engine, columns, center)['mixedFluidMm3'] == .5
    blocked = field()
    assert blocked['centerHardwareOccluded'] and blocked['surfaceRasMm'] is None
    assert 0 < blocked['hardwareOccludedColumns'] < len(columns)
    assert blocked['mixedFluidMm3'] == 0. and blocked['pools'] == []
    # The same pad entirely buried behind the surface cannot obscure this ray.
    pad = engine.state['operativeExposureV1']['objects'][0]
    pad['positionMm'] = (bed - 4*outward).tolist()
    assert field()['mixedFluidMm3'] == .5 and field()['surfaceRasMm'] == bed.tolist()
    # A closed, inserted suction tip over the column blocks it until withdrawal.
    hand = engine.state['slots']['left']
    parked = copy.deepcopy(hand)
    hand.update(instrument='frazier_suction', position=(bed+2*outward).tolist(), inserted=True)
    assert field()['centerHardwareOccluded'] and field()['mixedFluidMm3'] == 0.
    hand['inserted'] = False
    assert not field()['centerHardwareOccluded'] and field()['mixedFluidMm3'] == .5
    # A patch entirely covered by pads has unknown fluid, including a real
    # pool at the center. A complete cover cannot be mistaken for a dry field.
    for xy in columns[:, top+2]:
        _place_object(engine, 'field', 'cottonoid', scene.points([xy])[0])
    hand.update(parked)
    step(engine, action)
    public = engine.view()['operatorObservationV1']
    for phase in ('before', 'after'):
        reading = public['fieldInspection'][phase]
        assert reading['hardwareOccludedColumns'] == len(columns) and reading['visibleColumns'] == 0
        assert reading['centerObscured'] and reading['mixedFluidMm3'] is None and not reading['pools']
    assert public['fieldInspection']['fieldOpticsRevision'] == 2
    ij = tuple(np.unravel_index(columns[center, 0], scene.shape)[:2])
    assert next(k for i,j,k in public['surfaceSurvey']['columns'] if (i,j) == ij) is None


def test_timed_visible_column_footprints_keep_occluded_tissue_unknown(scene):
    from resectionlab.surgical_field_composition import PROPERTY
    from resectionlab.surgical_operative_exposure import _place_object
    from resectionlab.surgical_resection_assessment import _field_columns, _visible_field
    from resectionlab.surgical_operator_observation import _field

    engine = SurgicalEngine(scene)
    action = {**inspect_field(), 'fieldOpticsRevision': 2}
    columns, center = _field_columns(scene, action['bedSiteRasMm'])
    top = int(np.flatnonzero(engine.occupancy()[columns[center]])[-1])
    i, j, _ = np.unravel_index(columns[center, top], scene.shape)
    coords = [int(i), int(j)]
    assert 'assessableColumns' not in _visible_field(engine, columns, center, hardware=True)
    engine.state[PROPERTY] = None
    assert 'assessableColumns' not in _visible_field(engine, columns, center)
    clear = _visible_field(engine, columns, center, hardware=True)
    assert [*coords, top] in clear['assessableColumns']
    assert clear['assessableColumns'] == sorted(clear['assessableColumns'])
    engine.state['fluid'] = {str(int(columns[center, top+1])): 1.5 * scene.voxel_mm3}
    wet = _visible_field(engine, columns, center, hardware=True)
    assert wet['centerObscured'] and [*coords, None] in wet['assessableColumns']
    assert len(wet['assessableColumns']) == len(clear['assessableColumns'])

    _place_object(engine, 'field', 'cottonoid', scene.points([columns[center, top+2]])[0])
    blocked = _visible_field(engine, columns, center, hardware=True)
    assert blocked['centerHardwareOccluded'] and not any(col[:2] == coords for col in blocked['assessableColumns'])
    assert blocked['mixedFluidMm3'] == 0 and not blocked['pools']
    row = {'kind': 'surface-fluid-inspection', 'fieldOpticsRevision': 2, 'before': wet, 'after': blocked}
    public = _field(row)
    assert public['before']['assessableColumns'] == wet['assessableColumns']
    public['before']['assessableColumns'].clear()
    assert wet['assessableColumns']


def test_projection_retains_declared_site_measurement_and_identifies_coordinate_frames(scene):
    from resectionlab.surgical_operator_observation import _mapping
    engine = SurgicalEngine(scene)
    step(engine, {'slot':'right','operation':'exchange','duration':.1,'instrument':'navigation_pointer'})
    step(engine, {'slot':'right','operation':'inspect','duration':.1})
    step(engine, assess())
    public = engine.view()['operatorObservationV1']
    actual = np.array(public['slots']['right']['position'])
    reported = np.array(public['navigation']['reportedImageRasMm'])
    assert public['frames'] == {'toolAndField':'physical-RAS-mm','navigationAndRegisteredMapping':'preoperative-image-RAS-mm',
                                'rigidRegistrationErrorBlinded': False}
    assert np.linalg.norm(actual - reported) > 0.
    assert np.allclose(surgical_navigation.registration(engine).to_image(actual), reported)
    for record, expected in (({'result':'no response','task':'speech arrest','value':0,'units':'count',
                               'source':'supplied site','uncertainty':'synthetic test','cell':120,
                               'hidden':912,'provenance':{'private':1}},
                              {'result':'no response','task':'speech arrest','value':0,'units':'count',
                               'source':'supplied site','uncertainty':'synthetic test'}),
                             ({'cell':120,'id':'uninterpreted'}, {})):
        row = _mapping({'kind':'mapping','probe':'cortical','parameters':{},'result':'supplied_evidence',
                        'evidence':[record],'cells':[120]})
        assert row['evidence'] == [expected] and row['tracts'] == [] and row['position'] is None


def test_operator_projection_excludes_changed_hidden_residual_wounds_and_shift(scene):
    props = {**scene.properties, shift.PROPERTY: shift.default_property(scene, settlingSeconds=.1),
             bleeding.PROPERTY: bleeding.declare(scene.labels, scene.regions, scene.affine)}
    scene = propagate_original_target_memberships(scene, SurgicalScene(
        scene.labels, scene.affine, scene.regions, scene.source, props))
    engine = SurgicalEngine(scene)
    for instrument in ('navigation_pointer', 'subcortical_probe'):
        step(engine, {'slot':'right', 'operation':'exchange', 'duration':.1, 'instrument':instrument})
        step(engine, {'slot':'right', 'operation':'inspect', 'duration':.1})
    step(engine, inspect_field())
    original = engine.view()['operatorObservationV1']
    altered = engine.clone()
    lesion = next(r['id'] for r in scene.regions if r.get('target'))
    vessel = next(r['id'] for r in scene.regions if r['material'] == 'vessel')
    altered.state['removed'] = sorted(int(np.flatnonzero(scene.labels == region)[0]) for region in (lesion, vessel))
    bodies = altered.state['operativeExposureV1']['bodies']
    bone = scene.properties['operativeExposureV1']['bodies']['bone']
    bodies['scalp'].update(angleRad=np.pi/2, status='supported')
    bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
    bodies['dura'].update(angleRad=np.pi/2, status='supported')
    shift.advance(altered)
    altered.state[shift.PROPERTY]['onsetSeconds'] = 0.
    shift.advance(altered)
    bleeding.tick(altered, .1)
    altered.state['navigationV1']['readings'][0]['trueDistanceToRemainingTumourMm'] = 4747.
    altered.state['observations'][0]['secret'] = 'latent navigation error'
    altered.state['observations'][1].update(estimatedReachMm=4242., result='model_estimate_response',
                                           tracts=[{'estimatedDistanceMm':4567., 'id':'latent-vessel'}])
    evaluated = altered.view()
    assert evaluated['brainShiftV1']['currentPeakMm'] > 0 and evaluated['vesselBleedingV1']['wounds']
    assert evaluated['metrics']['targetRemovedMm3'] > engine.view()['metrics']['targetRemovedMm3']
    changed = evaluated['operatorObservationV1']
    assert changed['stateId'] != original['stateId']
    assert changed == {**original, 'stateId':altered.state_id}
    assert original['mapping']['subcortical']['result'] == 'unknown'
    assert original['mapping']['subcortical']['tracts'] == []
    assert original['residualEstimateMm3'] is None
    assert original['slots']['right']['position'] == engine.state['slots']['right']['position']
    before = engine.state_id
    original['slots']['right']['position'][0] += 1.
    original['fieldInspection']['after']['surfaceRasMm'][0] += 1.
    assert engine.state_id == before and project(engine, engine.state_id)['slots'] != original['slots']


@pytest.mark.parametrize('revision', [1, 2])
def test_normal_bridge_publishes_operator_evidence_from_the_verified_reopen(tmp_path, revision):
    from resectionlab.desktop_bridge import BridgeSession, _Request
    from resectionlab.imaging import save_case
    case, source, _ = build_glioma_case()
    engine = SurgicalEngine(source)
    revision_field = {'fieldOpticsRevision': revision} if revision == 2 else {}
    step(engine, {**inspect_field(), 'surveyDuralOpening': True, **revision_field})
    area = engine.view()['operatorObservationV1']['surfaceSurvey']
    assert all(len(row) == 3 for row in area['columns'])
    step(engine, assess())
    record = {'mapping': source.regions,
              'branchId': 'assessment', 'position': 2, 'parents': {'assessment': None},
              'branches': {'assessment': engine.snapshot()}}
    path = tmp_path/'assessment.ressectionlab'
    save_case(case, path, artifacts={'surgical_toolbox': record})
    session = BridgeSession(tmp_path/'cache')
    def run(operation, **args):
        return session.execute(operation, args, _Request('assessment-bridge'), lambda *unused: None)
    try:
        run('loadCase', path=str(path))
        opened = run('surgicalRehearsal', caseHash=case.semantic_hash, command='inspect')
        public = opened['view']['operatorObservationV1']
        assert public == engine.view()['operatorObservationV1']
        assert public['decisionEvidence']['fieldInspection']['actionNumber'] == 1
        assert public['decisionEvidence']['fieldInspection']['fieldOpticsRevision'] == revision
        assert public['surfaceSurvey'] is None
        prior = run('surgicalRehearsal', caseHash=case.semantic_hash, command='seek', branchId='assessment',
                    position=1, expectedStateId=opened['view']['stateId'])
        assert prior['view']['operatorObservationV1']['surfaceSurvey'] == area
        assert prior['view']['operatorObservationV1']['decisionEvidence'] is None
    finally:
        session.close()
