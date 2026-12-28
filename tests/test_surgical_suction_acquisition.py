"""Engine transactions and finite-volume geometry for revised suction purchase."""

import json

import numpy as np
import pytest
from scipy.spatial.transform import Rotation, Slerp

from resectionlab import surgical_cusa_v4 as cusa, surgical_suction_traction as suction
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_injury import default_profile as injury_profile
from resectionlab.surgical_operator_observation import _suction_grips, project
from resectionlab.surgical_physics_v2 import default_profile as physical_profile
from resectionlab.surgical_rl_protection import GuardConfig, ProtectionAnnotation, ProtectionSet
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_suction_acquisition import _capsule_covers_bore, _open_disk, classify, contacts, current_solids
from resectionlab.surgical_tool_profiles import frazier_suction_mouth


POSE = (0., 0., 0.)
Q = (0., 0., 0., 1.)
MOUTH = frazier_suction_mouth()
SEATED = [14., 14., 7.5]
STANDOFF = [14., 14., 6.6]


def scene(*, revised=True, injury_mode='guarded'):
    labels = np.zeros((20, 20, 16), np.uint16)
    labels[:, :, 8:] = 1
    properties = {
        'tissuePhysicsV2': physical_profile(),
        'surgicalInjuryV1': {**injury_profile(), 'mode': injury_mode},
        suction.PROPERTY: {'schema': suction.SCHEMA, **({'acquisitionRevision': 1} if revised else {})},
    }
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'Cortex', 'material': 'soft_tissue'}], {}, properties)


def command(engine, operation, *, duration=.1, **arguments):
    return engine.step({'slot': 'left', 'operation': operation, 'duration': duration, **arguments})


def accepted(engine, operation, **arguments):
    result = command(engine, operation, **arguments)
    assert result['status'] == 'accepted', result
    return result


def setup(engine, position, level=.2, **extra):
    accepted(engine, 'exchange', instrument=suction.INSTRUMENT)
    accepted(engine, 'place', pose={'position': [14., 14., 3.], 'quaternion': list(Q)})
    accepted(engine, 'activate', parameters={'aspiration': level, 'forceN': .1, **extra})
    return accepted(engine, 'move', duration=.5, pose={'position': position, 'quaternion': list(Q)})


def kinds(result):
    return [event['kind'] for event in result['events']]


@pytest.mark.parametrize('level', [.2, .05])
def test_declared_seating_holds_normally_and_preserves_withdrawal_guard(level):
    engine = SurgicalEngine(scene(injury_mode='injury'))
    result = setup(engine, SEATED, level)
    grip, = [event for event in result['events'] if event['kind'] == 'suction_hold_created']
    assert grip['holdForceN'] == pytest.approx(suction.hold_force_n(engine, level))
    assert grip['cells'] == len(engine.state['holds']['left']['cells']) == 9
    public = engine.view(include_history=False)
    descriptor = public['slots']['left']['suctionMouthGeometry']
    assert descriptor['innerRadiusMm'] == MOUTH.inner_radius_mm
    assert descriptor['outerRadiusMm'] == MOUTH.outer_radius_mm
    assert descriptor['endMm'] == list(MOUTH.end)
    assert _suction_grips(engine, engine.state_id)['left'] == {'engaged': True}

    loaded = accepted(engine, 'move', pose={'position': [14., 14., 7.49], 'quaternion': list(Q)})
    assert 'suction_hold_released' not in kinds(loaded)
    assert 0. < np.linalg.norm(suction.hold_load(engine, 'left')) < grip['holdForceN']

    before = engine.state_id
    blocked = command(engine, 'withdraw')
    assert blocked['status'] == 'rejected' and blocked['reasonCode'] == 'RELEASE_BEFORE_WITHDRAWAL'
    assert engine.state_id == before
    released = accepted(engine, 'apply', parameters={'aspiration': 0.})
    assert [event['reason'] for event in released['events'] if event['kind'] == 'suction_hold_released'] == ['vacuum-off']
    assert not engine.state['holds']
    assert _suction_grips(engine, engine.state_id)['left']['release']['reason'] == 'vacuum-off'
    accepted(engine, 'deactivate')
    accepted(engine, 'withdraw')
    assert not engine.state['removed'] and not engine.state['injuryV1']['contused']
    assert not engine.state['injuryV1']['lacerated']
    saved = json.loads(json.dumps(engine.snapshot()))
    assert SurgicalEngine.restore(engine.scene, saved).snapshot() == engine.snapshot()


@pytest.mark.parametrize('level', [.2, .05])
def test_standoff_keeps_fluid_uptake_but_no_synthetic_grip_or_load(level):
    engine = SurgicalEngine(scene())
    result = setup(engine, STANDOFF, level)
    assert 'suction_hold_created' not in kinds(result)
    fluid = int(np.ravel_multi_index((14, 14, 7), engine.scene.shape))
    engine.state['fluid'][str(fluid)] = .1  # Declared engineering fluid bolus.
    result = accepted(engine, 'apply', parameters={'aspiration': level})
    assert engine.state['fluidRemovedMm3'] == pytest.approx(.1)
    assert _suction_grips(engine, engine.state_id)['left'] == {'engaged': False}
    assert not engine.state['holds'] and suction.metrics(engine)['suctionPeakLoadN'] == 0.
    assert not engine.state['injuryV1']['contused'] and not engine.state['removed']


def _bimanual_coupon(*, residual=False, action_opt_in=False):
    labels = np.zeros((20, 20, 16), np.uint16)
    labels[15, 15, 8] = 1
    if residual:
        labels[13, 13, 8] = 1
    properties = {'tissuePhysicsV2': physical_profile(), 'surgicalInjuryV1': injury_profile(shared_clock=True),
                  suction.PROPERTY: {'schema': suction.SCHEMA, 'holdFrameRevision': 1,
                                    **({} if action_opt_in else {'acquisitionRevision': 1})},
                  cusa.PROPERTY: cusa.default_profile()}
    regions = [{'id': 1, 'name': 'Generated tumour coupon', 'material': 'tumor', 'target': True}]
    engine = SurgicalEngine(SurgicalScene(labels, np.eye(4), regions, {}, properties))
    accepted(engine, 'configure', clockRevision=1)
    accepted(engine, 'exchange', instrument=suction.INSTRUMENT)
    accepted(engine, 'place', pose={'position': [13.86, 13.86, 3.], 'quaternion': list(Q)})
    revision = {suction.ACQUISITION_REVISION_PARAMETER: 1} if action_opt_in else {}
    accepted(engine, 'activate', parameters={'aspiration': .2, 'forceN': .1, **revision})
    seated = [13.86, 13.86, 7.5]
    assert 'suction_hold_created' in kinds(accepted(engine, 'move', duration=.5,
                                          pose={'position': seated, 'quaternion': list(Q)}))
    # Approach obliquely from the opposite side of the coupon. Both stock tool
    # collision envelopes remain clear, while the CUSA reaches one corner.
    direction = np.array([.98, .98, .46])
    quaternion = Rotation.align_vectors([-direction / np.linalg.norm(direction)], [[0., 0., 1.]])[0].as_quat().tolist()
    for action in ({'operation': 'exchange', 'instrument': 'cusa'},
                   {'operation': 'place', 'pose': {'position': [18.1, 18.1, 9.45], 'quaternion': quaternion}}):
        result = engine.step({'slot': 'right', 'duration': .1, **action})
        assert result['status'] == 'accepted', result
    treatment = {'slot': 'right', 'operation': 'apply', 'duration': .8,
                 'pose': {'position': [15.98, 15.98, 8.46], 'quaternion': quaternion},
                 'parameters': {'amplitude': 1., 'irrigation': 4.}}
    return engine, treatment


@pytest.mark.parametrize('action_opt_in', [False, True])
@pytest.mark.parametrize('residual', [False, True])
def test_shared_clock_cusa_owns_removal_while_revised_suction_reconciles_support(residual, action_opt_in):
    engine, treatment = _bimanual_coupon(residual=residual, action_opt_in=action_opt_in)
    removed = int(np.ravel_multi_index((15, 15, 8), engine.scene.shape))
    survivors = [int(np.ravel_multi_index((13, 13, 8), engine.scene.shape))] if residual else []
    assert engine.state['holds']['left']['cells'] == [*survivors, removed]
    left_pose = engine.state['slots']['left']['position'][:]
    result = engine.step(treatment)
    assert result['status'] == 'accepted'
    assert result['deltas']['removedCells'] == [removed]
    contact, = [event for event in result['events'] if event['kind'] == 'cusa_contact' and event['removedCells']]
    assert contact['removedCells'] == [removed] and contact['fragmentedSolidMm3'] == 1.
    assert not engine.state['injuryV1']['lacerated'] and not engine.state['injuryV1']['avulsions']
    assert engine.state['slots']['left']['position'] == left_pose
    assert engine.state['slots']['left']['active'] and engine.state['slots']['left']['parameters']['aspiration'] == .2
    state = engine.state[suction.PROPERTY]
    observation = project(engine, result['stateId'])
    assert observation['stateId'] == result['stateId']
    public = observation['suctionGrip']['left']
    if survivors:
        assert state['holds']['left']['cells'] == engine.state['holds']['left']['cells'] == survivors
        assert sorted(engine.state['holds']['left']['baseDisplacements']) == list(map(str, survivors))
        assert sorted(engine.state['holds']['left']['scenarioShiftAtGripMm']) == list(map(str, survivors))
        assert not state['releases'] and public == {'engaged': True}
    else:
        assert 'left' not in state['holds'] and 'left' not in engine.state['holds']
        index = result['events'].index(contact)
        assert result['events'][index + 1] == {'kind': 'suction_hold_released', 'slot': 'left',
            'reason': suction.SUPPORT_REMOVED, 'loadN': 0., 'holdForceN': suction.hold_force_n(engine, .2)}
        release, = state['releases']
        assert release['cells'] == 0 and release['timeSeconds'] < engine.state['elapsedSeconds']
        assert public == {'engaged': False, 'release': {'reason': suction.SUPPORT_REMOVED,
            'actionNumber': len(engine.actions), 'elapsedSeconds': release['timeSeconds']}}
        result = engine.step({'slot': 'right', 'operation': 'inspect', 'duration': .1})
        assert result['status'] == 'accepted' and 'suction_hold_created' not in kinds(result)
        assert project(engine, result['stateId'])['suctionGrip']['left'] == {'engaged': False}
        assert state['releases'] == engine.state[suction.PROPERTY]['releases']
    assert SurgicalEngine(engine.scene).replay(engine.actions).snapshot() == engine.snapshot()
    assert SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot()))).snapshot() == engine.snapshot()


def test_support_release_native_frame_and_later_guard_refusal_roll_back(monkeypatch):
    engine, treatment = _bimanual_coupon()
    original = SurgicalEngine._substep
    before = engine.snapshot()
    observations = []

    def refuse_after_cusa_removal(candidate, *args):
        events = original(candidate, *args)
        if any(event['kind'] == 'suction_hold_released' for event in events):
            observations.append(_suction_grips(candidate, candidate.state_id)['left'])
            # Inject a later same-substep hard guard after observing the genuine
            # tool effect, to exercise full candidate rollback.
            raise ValueError('PROTECTED_STRUCTURE: test refusal after the co-hand effect')
        return events

    monkeypatch.setattr(SurgicalEngine, '_substep', refuse_after_cusa_removal)
    result = engine.step(treatment)
    assert result['status'] == 'rejected' and result['reasonCode'] == 'PROTECTED_STRUCTURE'
    assert not result['events'] and engine.snapshot() == before
    frame, = observations
    assert not frame['engaged'] and frame['release']['reason'] == suction.SUPPORT_REMOVED
    assert frame['release']['actionNumber'] == len(engine.actions) + 1
    assert frame['release']['elapsedSeconds'] > engine.state['elapsedSeconds']
    assert _suction_grips(engine, engine.state_id)['left'] == {'engaged': True}


def test_support_reconciliation_checks_only_revised_holds_at_a_boundary():
    for revised in (False, True):
        engine = SurgicalEngine(scene(revised=revised, injury_mode='injury'))
        setup(engine, SEATED if revised else STANDOFF)
        grip = engine.state['holds']['left']['cells'][:]
        engine.state['removed'] = grip
        outcome = engine.step({'slot': 'right', 'operation': 'inspect', 'duration': .1})
        assert outcome['status'] == 'accepted'
        if revised:
            release, = [event for event in outcome['events'] if event['kind'] == 'suction_hold_released']
            assert release['reason'] == suction.SUPPORT_REMOVED
            assert not engine.state['holds'] and not engine.state[suction.PROPERTY]['holds']
        else:
            assert 'suction_hold_released' not in kinds(outcome)
            assert not engine.state['holds']['left']['cells']
            assert engine.state[suction.PROPERTY]['holds']['left']['cells'] == grip


def test_post_solver_removal_discards_the_now_unbound_continuum_reaction():
    engine = SurgicalEngine(scene(injury_mode='injury'))
    setup(engine, SEATED)
    grip = engine.state['holds']['left']['cells'][:]
    # Model injury after the ordinary tissue-solver update, while its last
    # reported continuum reaction still refers to the acquired owners.
    engine.state['brainContinuumV1'] = {'handleReactionsN': {'left': [0., 0., .001], 'right': [.002, 0., 0.]}}
    engine.state['removed'] = grip
    release, = suction.reconcile_late_removal(engine)
    assert release['reason'] == suction.SUPPORT_REMOVED and release['loadN'] == 0.
    assert engine.state['brainContinuumV1']['handleReactionsN'] == {'right': [.002, 0., 0.]}
    assert engine.state['slots']['left']['grip'] == []
    assert suction.reconcile_late_removal(engine) == []


def test_guarded_seating_is_still_stopped_by_the_tool_envelope():
    engine = SurgicalEngine(scene())
    setup(engine, STANDOFF)
    result = command(engine, 'move', pose={'position': SEATED, 'quaternion': list(Q)})
    assert result['status'] == 'partial' and result['reasonCode'] == 'RETAINED_TISSUE_COLLISION'
    assert 'suction_hold_created' not in kinds(result) and not engine.state['holds']


def test_cottonoid_uptake_keeps_the_existing_route_with_revision():
    engine = SurgicalEngine(scene())
    engine.state['operativeExposureV1'] = {'objects': [{'id': 'fixture-pad', 'body': 'field',
        'kind': 'cottonoid', 'positionMm': SEATED, 'status': 'placed', 'heldBy': None, 'radiusMm': 1.45}]}
    result = setup(engine, STANDOFF)
    assert 'suction_through_cottonoid' in kinds(result) and 'suction_hold_created' not in kinds(result)


def test_dressing_blocks_only_acquisition_and_regrasp_works_after_retrieval():
    engine = SurgicalEngine(scene(injury_mode='injury'))
    assert 'suction_hold_created' in kinds(setup(engine, SEATED))
    accepted(engine, 'apply', parameters={'aspiration': 0.})
    assert contacts(engine, SEATED, Q)
    pad = {'id': 'fixture-dressing', 'body': 'field', 'kind': 'hemostat',
           'positionMm': [14.8, 14., 7.5], 'status': 'intended-retained', 'heldBy': None, 'radiusMm': .35}
    engine.state['operativeExposureV1'] = {'objects': [pad]}
    blocked = accepted(engine, 'apply', parameters={'aspiration': .2})
    assert 'suction_hold_created' not in kinds(blocked)
    assert not engine.state['holds'] and engine.state['slots']['left']['position'] == SEATED
    # Remove the declared fixture object at the same pose. A generic test
    # scene has no full operative exposure state to keep after removal.
    engine.state.pop('operativeExposureV1')
    reopened = accepted(engine, 'apply', parameters={'aspiration': .2})
    assert 'suction_hold_created' in kinds(reopened) and engine.state['holds']['left']['cells']
    assert engine.state['slots']['left']['position'] == SEATED
    assert not engine.state['removed'] and not engine.state['injuryV1']['contused']


def test_protected_patch_vetoes_coupling_at_a_fixed_seated_pose():
    source = scene()
    patch = np.zeros(source.shape, bool)
    patch[14, 14, 8] = True
    annotation = ProtectionAnnotation.from_mask(source, 'fixture-exclusion', patch, provenance='generated test patch')
    engine = SurgicalEngine(source, protection=ProtectionSet(source, [annotation], clearance_mm=0., required=()),
                            guard_config=GuardConfig(require_critical_coverage=False))
    # The fixture begins at this declared pose to isolate the footprint check
    # from the separate motion guard. No grip state is injected.
    slot = engine.state['slots']['left']
    slot.update(instrument=suction.INSTRUMENT, position=SEATED, quaternion=list(Q), inserted=True)
    footprint = classify(MOUTH, SEATED, Q, np.eye(3), current_solids(engine, SEATED, MOUTH.outer_radius_mm, np.eye(3)))
    assert footprint.bore and footprint.rim and footprint.blocked_bore
    assert not contacts(engine, SEATED, Q)
    result = command(engine, 'activate', parameters={'aspiration': .2})
    assert 'suction_hold_created' not in kinds(result) and not engine.state['holds']
    assert engine.state['slots']['left']['position'] == SEATED


def test_action_opt_in_replays_and_does_not_override_scene_revision():
    revision = {suction.ACQUISITION_REVISION_PARAMETER: 1}
    legacy = SurgicalEngine(scene(revised=False))
    assert 'suction_hold_created' in kinds(setup(legacy, STANDOFF))
    assert 'suctionMouthGeometry' not in legacy.observe()['slots']['left']
    result = command(legacy, 'apply', parameters=revision)
    assert result['reasonCode'] == 'SUCTION_TRACTION_ACQUISITION_REVISION_REQUIRES_NEW_HOLD'
    assert SurgicalEngine(legacy.scene).replay(legacy.actions).snapshot() == legacy.snapshot()

    revised = SurgicalEngine(legacy.scene)
    assert 'suction_hold_created' not in kinds(setup(revised, STANDOFF, **revision))
    assert 'suctionMouthGeometry' in revised.observe()['slots']['left']
    assert SurgicalEngine(revised.scene).replay(revised.actions).snapshot() == revised.snapshot()

    scene_opt_in = SurgicalEngine(scene())
    setup(scene_opt_in, STANDOFF)
    result = command(scene_opt_in, 'apply', parameters={suction.ACQUISITION_REVISION_PARAMETER: 0})
    assert result['reasonCode'] == 'INVALID_SUCTION_TRACTION_ACQUISITION_REVISION'
    assert 'suctionMouthGeometry' in scene_opt_in.observe()['slots']['left']


def test_bore_requires_positive_area_and_exposed_proximal_space():
    grid = np.eye(3)
    rim_only = [(1, (MOUTH.inner_radius_mm + .5, 0., .5), True)]
    shaft_only = [(1, (.82, 0., -1.2), True)]
    standoff = [(1, (.82, 0., 1.0), True)]
    for solids in (rim_only, shaft_only, standoff):
        assert not classify(MOUTH, POSE, Q, grid, solids).held

    slab = [(i, (x, y, .5), True) for i, (x, y) in enumerate(
        (x, y) for x in range(-1, 2) for y in range(-1, 2))]
    assert classify(MOUTH, POSE, Q, grid, slab).held
    reverse = Rotation.from_euler('x', 180., degrees=True).as_quat()
    buried = classify(MOUTH, POSE, reverse, grid, slab)
    assert buried.bore and buried.rim and not buried.proximal_open and not buried.held

    left = np.array([[-2., -2.], [.27, -2.], [.27, 2.], [-2., 2.]])
    right = np.array([[.27, -2.], [2., -2.], [2., 2.], [.27, 2.]])
    assert not _open_disk([left, right], MOUTH.inner_radius_mm, 1e-12)
    right[[0, 3], 0] += .001
    assert _open_disk([left, right], MOUTH.inner_radius_mm, 1e-12)


def test_mapped_section_sweep_reproduces_open_slivers_oblique_overlaps_and_closed_bore():
    from resectionlab.surgical_suction_acquisition import _mesh_open_disk

    # Tile an aperture with triangular sections, rotate the shared edges, then
    # remove a section and introduce overlaps. The old exact sweep is the oracle.
    polygons = []
    angle = .271
    rotate = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    for x in (-1., -.5, 0., .5):
        for y in (-1., -.5, 0., .5):
            square = np.array([[x, y], [x + .5, y], [x + .5, y + .5], [x, y + .5]]) @ rotate
            polygons.extend((square[[0, 1, 2]], square[[0, 2, 3]]))
    assert not _mesh_open_disk(polygons, .9, 1e-12)
    moved = polygons.copy()
    moved[10] = moved[10] + [.0001, 0.]
    for sections in (polygons, polygons[:10] + polygons[11:], moved, moved + polygons[8:14]):
        assert _mesh_open_disk(sections, .9, 1e-12) == _open_disk(sections, .9, 1e-12)


def test_registered_anisotropic_support_and_single_vertex_tangent():
    rotation = Rotation.from_euler('xyz', [31, 37, 96], degrees=True)
    pose = np.array([30., -4., 76.])
    axes = np.diag((.6, 1.3, .8))
    solid = (4, pose + rotation.apply([.82, 0., .4]), True)
    assert classify(MOUTH, pose, rotation.as_quat(), rotation.apply(axes), [solid]).held == (4,)
    extent = .5 * abs(rotation.as_matrix()[:, 2]).sum()
    vertex = (5, rotation.apply([.82, 0., extent]), True)
    assert not classify(MOUTH, POSE, rotation.as_quat(), np.eye(3), [vertex]).held


def test_capsule_obstruction_excludes_edge_tangency_and_checks_its_interior():
    radius = .3
    tangent = np.array([MOUTH.inner_radius_mm + radius, 0., 0.])
    assert not _capsule_covers_bore(tangent, tangent, radius, MOUTH.inner_radius_mm)
    assert _capsule_covers_bore(np.array([-2., 0., .2]), np.array([2., 0., .2]), radius, MOUTH.inner_radius_mm)


def test_capture_slabs_block_intermediate_only_solids_and_objects():
    from resectionlab.surgical_suction_acquisition import _TETRA_EDGES

    tissue = [(1, (0., 0., .75), True)]
    # The eligible slab meets the 0.25 mm capture plane, across bore and rim.
    axes = np.diag([2., 2., 1.])
    reach = .25
    assert classify(MOUTH, POSE, Q, axes, tissue, capture_mm=reach).held == (1,)
    # This obstacle is wholly between the two end planes. It overlaps the
    # eligible tissue's lateral footprint without touching either cross-section.
    obstacle = np.array([[0., 0., .04], [.1, 0., .12], [0., .1, .12], [.08, .06, .16]])
    result = classify(MOUTH, POSE, Q, axes, tissue,
                      tetrahedra=[(2, obstacle, False, _TETRA_EDGES, 0)], capture_mm=reach)
    assert result.blocked_bore and not result.held
    eligible = classify(MOUTH, POSE, Q, axes, tissue,
                        tetrahedra=[(2, obstacle, True, _TETRA_EDGES, 0)], capture_mm=reach)
    assert eligible.held == (1,) and not eligible.blocked_bore
    clear = classify(MOUTH, POSE, Q, axes, tissue,
                     tetrahedra=[(2, obstacle + [1.2, 0., 0.], False, _TETRA_EDGES, 0)], capture_mm=reach)
    assert clear.held == (1,) and not clear.blocked_bore
    assert not classify(MOUTH, POSE, Q, axes, tissue,
                        tetrahedra=[(2, obstacle, False, _TETRA_EDGES, 0)]).blocked_bore
    a, b = np.array([-2., 0., .125]), np.array([2., 0., .125])
    assert not _capsule_covers_bore(a, b, .04, MOUTH.inner_radius_mm)
    assert _capsule_covers_bore(a, b, .04, MOUTH.inner_radius_mm, reach)

    # The same anisotropic source axes, mouth and obstacle occupy an oblique
    # RAS scene. Source labels and collar dimensions must stay scene-invariant.
    frame = Rotation.from_euler('xyz', [22., -61., 9.], degrees=True)
    translation = np.array([43.5, 39., 34.])
    scene_axes = frame.apply(axes)
    scene_tissue = [(1, frame.apply(tissue[0][1]) + translation, True)]
    rotated = classify(MOUTH, translation, frame.as_quat(), scene_axes, scene_tissue,
                       tetrahedra=[(2, obstacle, False, _TETRA_EDGES, 0)], capture_mm=reach)
    assert rotated == result


def test_finite_mouth_plane_conservatively_bounds_translated_half_turn():
    from resectionlab.surgical_frazier_contact import _front_sweep

    first_rotation = Rotation.from_euler('xyz', [32., -44., 15.], degrees=True)
    axis = np.array([.2, .9, -.3])
    axis /= np.linalg.norm(axis)
    last_rotation = first_rotation * Rotation.from_rotvec(axis * (np.pi - 1e-8))
    first = {'position': [18.9, 4.6, 38.8], 'quaternion': first_rotation.as_quat()}
    last = {'position': [19., 4.8, 39.], 'quaternion': -last_rotation.as_quat()}
    centre, normal, translation, turn = _front_sweep(first, last)
    points = centre + np.array([[.88, -.55, -1.25], [1.5, .16, -.05], [.3, .6, 1.45], [.02, -.05, .11]])
    relative = points - centre
    minimum = relative @ normal - translation - turn * np.linalg.norm(relative, axis=1)
    poses = Rotation.from_quat([first['quaternion'], last['quaternion']])
    for t in np.linspace(0., 1., 41):
        rotation = Slerp([0., 1.], poses)(t)
        pivot = (1. - t) * np.asarray(first['position']) + t * np.asarray(last['position'])
        expected = (points - pivot) @ rotation.apply([0., 0., 1.])
        assert np.all(expected >= minimum - 1e-12)
    same_pose = {**first, 'quaternion': -first['quaternion']}
    centre, normal, translation, turn = _front_sweep(first, same_pose)
    np.testing.assert_allclose(centre, first['position'], atol=1e-14)
    np.testing.assert_allclose(normal, first_rotation.apply([0., 0., 1.]), atol=1e-14)
    assert translation < 1e-14 and turn < 1e-14


def test_current_solids_compose_local_source_motion_and_exclude_held_owners(monkeypatch):
    engine = SurgicalEngine(scene())
    chosen = int(np.ravel_multi_index((15, 14, 8), engine.scene.shape))
    engine.state['deformation'][str(chosen)] = [0., 0., -.3]

    class ShiftWitness:
        def displacement_mm(self, ids):
            return np.asarray([[0., 0., -.2 if cell == chosen else 0.] for cell in ids])

    monkeypatch.setattr('resectionlab.surgical_suction_acquisition.active_map', lambda engine: ShiftWitness())
    position = [14., 14., 7.]
    solids = current_solids(engine, position, MOUTH.outer_radius_mm, np.eye(3))
    row, = (row for row in solids if row[0] == chosen)
    assert row[1].tolist() == [15., 14., 7.5]
    assert classify(MOUTH, position, Q, np.eye(3), solids).held == (chosen,)

    engine._protected_ids = frozenset({chosen})
    solids = current_solids(engine, position, MOUTH.outer_radius_mm, np.eye(3))
    assert not classify(MOUTH, position, Q, np.eye(3), solids).held


def test_cut_boundary_mouth_requires_retained_tissue_at_the_seating_plane(monkeypatch):
    from resectionlab import surgical_removal_field as removal, surgical_tissue_mechanics_v3 as mechanics
    from tests.test_surgical_removal_field import block

    engine = block(field=removal.default_declaration(), extra={'tissuePhysicsV2': physical_profile()})
    pose = [12., 12., 11.5]
    declaration = mechanics.default_declaration([12., 12., 12.], half_width_mm=3., cut_boundary_revision=1)
    accepted(engine, 'configure', clockRevision=1, steppingRevision=2, tissueMechanics=declaration)
    owner = int(np.ravel_multi_index((12, 12, 12), engine.scene.shape))
    assert owner in contacts(engine, pose, Q)
    bits = np.zeros((4, 4, 4), dtype=bool)
    bits[:, :, -1] = True
    field = removal.state(engine)
    field['cells'][str(owner)] = removal._pack(bits.ravel(), 2)
    # Only the distal quarter of this owner survives. Neighbors still
    # supply genuine bore and rim contact at the original seating plane.
    supported = contacts(engine, pose, Q)
    assert supported and owner not in supported
    legacy = block(field=removal.default_declaration(), extra={'tissuePhysicsV2': physical_profile()})
    removal.state(legacy)['cells'][str(owner)] = field['cells'][str(owner)]
    assert owner in contacts(legacy, pose, Q)
    bits[:, :, 0] = True
    field['cells'][str(owner)] = removal._pack(bits.ravel(), 2)
    assert owner in contacts(engine, pose, Q)
    # A folded owner inside the expanded mouth cover withholds purchase even
    # when independent, well-supported neighboring material touches the bore.
    boxes = removal._retained_boxes
    def unresolved(*args, **kwargs):
        for supported, owners, corners, ids, _ in boxes(*args, **kwargs):
            yield supported, owners, corners, ids, [owner]
    with monkeypatch.context() as patch:
        patch.setattr(removal, '_retained_boxes', unresolved)
        assert not contacts(engine, pose, Q)
    engine._protected_ids = frozenset({owner})
    assert not contacts(engine, pose, Q)


@pytest.mark.parametrize('lost', ['bore', 'rim'])
def test_cut_boundary_grip_loses_its_acquired_aperture_while_source_cells_remain(lost):
    from resectionlab import surgical_removal_field as removal, surgical_tissue_mechanics_v3 as mechanics
    from tests.test_surgical_removal_field import block

    engine = block(field=removal.default_declaration(), extra={'tissuePhysicsV2': physical_profile(),
        'surgicalInjuryV1': {**injury_profile(), 'mode': 'injury'}, suction.PROPERTY: {'schema': suction.SCHEMA}})
    accepted(engine, 'configure', clockRevision=1, steppingRevision=2,
             tissueMechanics=mechanics.default_declaration([12., 12., 12.], half_width_mm=3., cut_boundary_revision=1))
    accepted(engine, 'exchange', instrument=suction.INSTRUMENT)
    accepted(engine, 'place', pose={'position': [12., 12., 8.], 'quaternion': list(Q)})
    accepted(engine, 'activate', parameters={'aspiration': .2, 'forceN': .1})
    accepted(engine, 'move', duration=.5, pose={'position': [12., 12., 11.5], 'quaternion': list(Q)})
    recorded = engine.state[suction.PROPERTY]['holds']['left']['apertureSupportV1']
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state[suction.PROPERTY]['holds']['left']['apertureSupportV1'] == recorded
    assert _suction_grips(restored, restored.state_id)['left'] == {'engaged': True}
    # A generated erosion control varies only the bitmask after the checked
    # seating sequence. Every source owner still has surviving tissue.
    field = removal.state(restored)
    single = next(iter(recorded['bore']))
    keep = np.ones(64, dtype=bool)
    keep[recorded['bore'][single]] = False
    field['cells'][single] = removal._pack(keep, 2)
    assert not suction.reconcile_late_removal(restored)
    assert int(single) not in restored.state['holds']['left']['cells']
    assert restored.state['slots']['left']['grip'] == engine.state['slots']['left']['grip'] == []
    for source, bits in recorded[lost].items():
        keep = np.ones(64, dtype=bool)
        keep[bits] = False
        assert keep.any()
        field['cells'][source] = removal._pack(keep, 2)
    assert not restored.state['removed']
    release, = suction.reconcile_late_removal(restored)
    assert release['reason'] == suction.SUPPORT_REMOVED
    assert not restored.state['holds'] and not restored.state['slots']['left']['grip']


def test_finite_cut_mouth_clears_only_the_forward_dome_and_captures_retained_support(monkeypatch):
    from resectionlab import surgical_frazier_contact as frazier, surgical_removal_field as removal
    from resectionlab import surgical_tissue_mechanics_v3 as mechanics
    from resectionlab.surgical_motion import envelopes
    from resectionlab.surgical_suction_acquisition import purchase
    from tests.test_surgical_removal_field import block

    engine = block(field=removal.default_declaration(), extra={'tissuePhysicsV2': physical_profile(),
        suction.PROPERTY: {'schema': suction.SCHEMA}})
    declaration = mechanics.default_declaration([12., 12., 12.], half_width_mm=3., cut_boundary_revision=1,
                                               frazier_contact_revision=1)
    invalid = command(engine, 'configure', clockRevision=1, steppingRevision=2, tissueMechanics=declaration)
    assert invalid['reasonCode'] == 'FRAZIER_CONTACT_REQUIRES_OPERATIVE_CUT_TRANSPORT_AND_SUCTION_V2'
    # Isolate local physical geometry from the unrelated operative access setup.
    engine._operative = True
    frazier.validate(engine, 1, 1)
    engine._operative = False
    accepted(engine, 'configure', clockRevision=1, steppingRevision=2,
             tissueMechanics={key: value for key, value in declaration.items() if key != 'frazierContactRevision'})
    engine.state[mechanics.FIELD]['declaration'] = declaration
    accepted(engine, 'exchange', instrument=suction.INSTRUMENT)
    slot = engine.state['slots']['left']
    tool, params = engine.tools[suction.INSTRUMENT], engine.parameters(slot)
    field = removal.state(engine)
    support = np.ones((4, 4, 4), dtype=bool)
    support[0, 0, -1] = False
    for i in range(11, 14):
        for j in range(11, 14):
            cell = np.ravel_multi_index((i, j, 12), engine.scene.shape)
            field['cells'][str(cell)] = removal._pack(support.ravel(), 2)

    near = {'position': [12., 12., 11.30], 'quaternion': Q}
    far = {**near, 'position': [12., 12., 11.20]}
    inserted = {**near, 'position': [12., 12., 11.60]}
    owner = int(np.ravel_multi_index((12, 12, 12), engine.scene.shape))
    working, = (segment for segment in envelopes(tool, params, near['position'], near['quaternion'])
                if segment[3] == 'working')
    assert owner in engine.touched(*working[:3])
    assert not frazier.stationary_working(engine, tool, params, near)
    contacts_, footprint = purchase(engine, near['position'], Q, slot=slot)
    assert owner in contacts_ and footprint['bore'][str(owner)] and footprint['rim']
    assert not purchase(engine, far['position'], Q, slot=slot)[0]
    assert owner in frazier.stationary_working(engine, tool, params, inserted)
    assert not purchase(engine, inserted['position'], Q, slot=slot)[0]
    rolled = {**near, 'quaternion': Rotation.from_euler('y', 20, degrees=True).as_quat()}
    assert frazier.stationary_working(engine, tool, params, rolled)

    # An independently verified pial hit cannot be cleared using cut geometry.
    from resectionlab import surgical_pial_boundary as pial
    with monkeypatch.context() as patch:
        patch.setitem(engine.state, 'sourcePialBoundaryV1', {})
        patch.setattr(frazier, 'evidence_overlaps', lambda engine: set())
        patch.setattr(pial, 'refine_contacts', lambda *args: [owner])
        assert owner in frazier.stationary_working(engine, tool, params, near)
        assert not purchase(engine, near['position'], Q, slot=slot)[0]

    transport = mechanics.cut_transport(engine)
    original = transport.points_ras
    with monkeypatch.context() as patch:
        def unresolved(owners, coords):
            points, support = original(owners, coords)
            return points, support & (owners != owner)

        patch.setattr(transport, 'points_ras', unresolved)
        assert owner in frazier.stationary_working(engine, tool, params, near)
        assert not purchase(engine, near['position'], Q, slot=slot)[0]

    engine._protected_ids = frozenset({owner})
    assert owner in frazier.stationary_working(engine, tool, params, near)
    assert not purchase(engine, near['position'], Q, slot=slot)[0]
