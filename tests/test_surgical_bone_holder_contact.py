"""Public stock-holder operations on a generated exposed plate."""

import math

import numpy as np
import pytest

from resectionlab.surgical_bone_holder_contact import REVISION, false_carried_raster_contacts, jaw_contacts
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_motion import envelopes
from resectionlab.surgical_operative_exposure import PROPERTY, source_position
from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships
from scripts.generated_glioma_walkthrough_case import build_glioma_case
from scripts.host_rehearsal_frame import validate_bone_holder_plan


@pytest.fixture(scope='module')
def prepared_scenes():
    _, original, _ = build_glioma_case()
    declared = {**original.properties[PROPERTY], REVISION: 1}
    versioned = SurgicalScene(original.labels, original.affine, original.regions,
                              original.source, {**original.properties, PROPERTY: declared})
    return original, propagate_original_target_memberships(original, versioned)


def exposed_plate(scene, height):
    engine = SurgicalEngine(scene)
    bodies = engine.state[PROPERTY]['bodies']
    bodies['scalp'].update(status='supported', angleRad=math.radians(100))
    config = scene.properties[PROPERTY]['bodies']['bone']
    bodies['bone'].update(status='free', cut=list(range(len(config['seamEdges']))))
    engine.state['removed'] = sorted(config['kerfCells'])
    grip = source_position(engine, 'bone', config['gripCell'])
    engine.state['slots']['left'].update(instrument='bone_flap_holder',
                                        position=(grip + [0, 0, height]).tolist(),
                                        quaternion=[1., 0., 0., 0.], inserted=True,
                                        parameters={'jawOpeningMm': 0.})
    return engine


@pytest.mark.parametrize('height', [.9, .83])
def test_bone_holder_opt_in_rejects_guard_only_and_same_face_capture(prepared_scenes, height):
    old_scene, strict_scene = prepared_scenes
    command = {'slot': 'left', 'operation': 'grasp', 'duration': .05}
    legacy = exposed_plate(old_scene, height)
    historical = legacy.step(command)
    assert historical['status'] == 'accepted'
    assert legacy.state[PROPERTY]['bodies']['bone']['heldBy'] == 'left'
    assert 'jawSourceCells' not in next(e for e in historical['events'] if e['kind'] == 'exposure_body_grasped')

    strict = exposed_plate(strict_scene, height)
    before = strict.state_id
    refused = strict.step(command)
    assert refused['status'] == 'rejected'
    assert refused['reason'] == 'BONE_FLAP_HOLDER_NO_BILATERAL_PURCHASE'
    assert strict.state_id == before
    assert strict.state[PROPERTY]['bodies']['bone']['heldBy'] is None


def test_bone_holder_preserves_bilateral_owned_purchase_during_a_rigid_lift(prepared_scenes):
    engine = exposed_plate(prepared_scenes[1], -2.00)
    bone = engine.state[PROPERTY]['bodies']['bone']
    hand = engine.state['slots']['left']
    config = engine.scene.properties[PROPERTY]['bodies']['bone']
    tab = config['gripCell']
    centre = engine.scene.points([tab])[0]
    # Isolate a one-cell-wide tab in this generated fixture. The holder closes
    # around its sides. Neighboring face cells and the drive path are absent.
    hand['parameters']['jawOpeningMm'] = 1.5
    before = np.array(hand['position'])
    local_bone = [i for i, p in zip(config['cells'], engine.scene.points(config['cells']), strict=True)
                 if np.linalg.norm(p-centre) <= 4]
    approach = envelopes(engine.tools[hand['instrument']], engine.parameters(hand), before, hand['quaternion'], 1.)
    obstacles = {cell for a, b, r, _ in approach for cell in engine.touched(a, b, r)}
    engine.state['removed'] = sorted(set(engine.state['removed']).union(local_bone, obstacles) - {tab})
    assert not jaw_contacts(engine, 'left', bone, before, hand['quaternion'], [tab])
    command = {'slot': 'left', 'operation': 'grasp', 'duration': .1, 'parameters': {'jawOpeningMm': .2}}
    accepted = engine.step(command)
    assert accepted['status'] == 'accepted', accepted
    event = next(e for e in accepted['events'] if e['kind'] == 'exposure_body_grasped')
    assert event['jawSourceCells'] == [[tab], [tab]]
    assert set(event['sourceCells']) == {cell for jaw in event['jawSourceCells'] for cell in jaw}
    retained = set(config['cells']) - set(engine.state['removed'])
    distant = max(retained, key=lambda i: np.linalg.norm(engine.scene.points([i])[0]-centre))
    foreign = engine.scene.properties[PROPERTY]['bodies']['dura']['gripCell']
    installed = engine.state['slots']['left']
    stock = envelopes(engine.tools[installed['instrument']], engine.parameters(installed), before, hand['quaternion'])
    # Treat all three IDs as coarse candidates. The real tab intersection and
    # the foreign owner remain guarded. Only the separated carried owner drops.
    assert false_carried_raster_contacts(engine, 'left', before, hand['quaternion'], stock,
                                        {tab, distant, foreign}, set(), set()) == ({distant}, set())
    # Move one test shaft onto the true tab to establish a definite negative.
    # A prior grip contact never exempts this shaft from a real collision.
    shaft_index = next(i for i, item in enumerate(stock) if item[3]=='shaft')
    true_shaft = list(stock)
    true_shaft[shaft_index] = (centre-[0, 0, .9], centre+[0, 0, .9], stock[shaft_index][2], 'shaft')
    assert false_carried_raster_contacts(engine, 'left', before, hand['quaternion'], true_shaft,
                                        set(), {tab, distant, foreign}, {tab}) == (set(), {distant})
    lift = {'slot': 'left', 'operation': 'move', 'duration': .30,
            'pose': {'position': (before + [0, 0, .30]).tolist(), 'quaternion': hand['quaternion']}}
    result = engine.step(lift)
    assert result['status'] == 'accepted', result
    bone = engine.state[PROPERTY]['bodies']['bone']
    hand = engine.state['slots']['left']
    assert bone['heldBy'] == 'left'
    np.testing.assert_allclose(bone['translationMm'], [0, 0, .30], atol=1e-9)
    assert jaw_contacts(engine, 'left', bone, hand['position'], hand['quaternion'], event['sourceCells']) == event['jawSourceCells']
    reseat = engine.step({**lift, 'pose': {**lift['pose'], 'position': before.tolist()}})
    assert reseat['status'] == 'accepted', reseat
    released = engine.step({'slot': 'left', 'operation': 'release', 'duration': .1})
    assert released['status'] == 'accepted', released
    assert engine.state[PROPERTY]['bodies']['bone']['status'] == 'seated'
    assert engine.state[PROPERTY]['bodies']['bone']['heldBy'] is None
    regrasp = engine.step(command)
    assert regrasp['status'] == 'accepted', regrasp
    witnessed = next(e for e in regrasp['events'] if e['kind'] == 'exposure_body_grasped')
    assert witnessed['jawSourceCells'] == [[tab], [tab]]


def test_authored_route_rejects_unbound_or_malformed_records():
    case_hash, scene_id = 'sha256:' + 'a' * 64, 'sha256:' + 'b' * 64
    plan = {'schema': 'resectionlab.bone-holder-route.v1', 'origin': 'source-informed-simulator-plan',
            'caseHash': case_hash, 'sceneId': scene_id, 'sourceCell': 70, 'instrument': 'bone_flap_holder',
            'role': 'opposed-flap-cups', 'jawForms': ['gripping-cup', 'gripping-cup'],
            'positionRasMm': [4., 5., 6.], 'quaternion': [0., 0., 0., 1.],
            'initialJawOpeningMm': 1.5, 'terminalJawOpeningMm': .5}
    assert validate_bone_holder_plan(plan, case_hash, scene_id, [70]) is plan
    for invalid in (None, {'caseHash': scene_id}, {'sceneId': case_hash}, {'sourceCell': 71},
                    {'positionRasMm': [4., 5.]}, {'positionRasMm': [4., 5., float('nan')]},
                    {'quaternion': [0., 0., 0., 2.]}, {'terminalJawOpeningMm': True},
                    {'initialJawOpeningMm': 13.}, {'acceptedOpeningStateId': 'unbound'}):
        with pytest.raises(ValueError):
            validate_bone_holder_plan({**plan, **invalid} if invalid else invalid, case_hash, scene_id, [70])
