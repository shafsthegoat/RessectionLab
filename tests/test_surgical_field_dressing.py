"""Contact, occlusion and replay of a retained field dressing on an opened research coupon."""
import json
import math

import numpy as np
import pytest

from scripts.generated_glioma_walkthrough_case import build_glioma_case
from resectionlab import surgical_operative_exposure as exposure, surgical_vessel_bleeding as bleeding
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships


class OpenCoupon(SurgicalEngine):
    """A reproducible open initial condition for the short action/reopen controls."""
    def __init__(self, scene, **kwargs):
        super().__init__(scene, **kwargs)
        bodies = self.state[exposure.PROPERTY]['bodies']
        bone = scene.properties[exposure.PROPERTY]['bodies']['bone']
        for name in ('scalp', 'dura'):
            bodies[name].update(angleRad=math.pi/2, status='supported')
        bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())


@pytest.fixture(scope='module')
def coupon():
    _, source, _ = build_glioma_case()
    declarations = {**source.properties, bleeding.PROPERTY: bleeding.declare(source.labels, source.regions, source.affine)}
    scene = propagate_original_target_memberships(source, SurgicalScene(
        source.labels, source.affine, source.regions, source.source, declarations))
    return scene, [30., 29., 57.]  # Flat retained cortex beside the reflected dural flap.


def step(engine, **action):
    response = engine.step({'slot':'right','duration':.1, **action})
    assert response['status'] == 'accepted', response.get('reason')
    return response


def prepare(engine, aim):
    step(engine, operation='inspect', bedSiteRasMm=aim, fieldOpticsRevision=2)
    public = engine.view()['operatorObservationV1']
    site = public['dressingSite']
    assert site and set(site) == {'faceRasMm','observationIndex','approachPose'}
    center = np.array(site['faceRasMm'])
    q = [1.,0.,0.,0.]
    step(engine, operation='exchange', instrument='dressing_forceps')
    step(engine, operation='place', pose={'position':engine.state['slots']['right']['position'], 'quaternion':q},
         parameters={'jawOpeningMm':0.})
    step(engine, operation='move', pose=site['approachPose'])
    return {'slot':'right','operation':'apply','duration':.5,'fieldDressingRevision':1,
            'fieldObservationIndex':site['observationIndex'],'pose':{'position':center.tolist(),'quaternion':q}}


def test_ordinary_placement_records_material_and_occlusion_and_reopens_without_a_wound(coupon):
    scene, aim = coupon
    engine = OpenCoupon(scene)
    action = prepare(engine, aim)
    old = engine.state_id
    preview = engine.preview(action)
    assert preview['status'] == 'accepted', preview.get('reason')
    assert engine.state_id == old
    result = step(engine, **action)
    assert result['stateId'] == preview['stateId']
    obj = engine.state[exposure.PROPERTY]['objects'][-1]
    assert obj['kind'] == 'hemostat' and obj['status'] == 'intended-retained'
    assert obj['fieldObservationIndex'] == action['fieldObservationIndex']
    assert not engine.state[bleeding.PROPERTY]['oozeCells'] and not engine.state[bleeding.PROPERTY]['wounds']
    assert not engine.view()['operatorObservationV1']['dressingSite']
    assert engine.view()['operatorObservationV1']['intendedRetainedHemostats'] == 1
    assert engine.step(action)['status'] == 'rejected'
    step(engine, operation='withdraw', pose={'position':[*action['pose']['position'][:2],85.],'quaternion':[1.,0.,0.,0.]})
    step(engine, operation='inspect', bedSiteRasMm=aim, fieldOpticsRevision=2)
    reading = engine.view()['operatorObservationV1']['fieldInspection']['after']
    assert reading['centerHardwareOccluded'] and reading['surfaceRasMm'] is None
    restored = OpenCoupon.restore(scene, json.loads(json.dumps(engine.snapshot())), use_cache=False, force_verify=True)
    assert restored.state_id == engine.state_id and restored.history == engine.history
    assert restored.view()['operativeExposureV1']['objects'] == engine.view()['operativeExposureV1']['objects']


def test_dressing_cannot_target_free_space_stale_or_obstructed_wall(coupon):
    engine = OpenCoupon(coupon[0])
    action = prepare(engine, coupon[1])
    for invalid in ({**action, 'fieldDressingRevision':True}, {**action, 'fieldObservationIndex':-1},
                    {**action, 'fieldDressingRevision':2}, {**action, 'woundId':'unsupplied'},
                    {**action,'pose':{**action['pose'], 'position':(np.array(action['pose']['position'])+[0,0,2.]).tolist()}}):
        before = engine.state_id
        assert engine.step(invalid)['status'] == 'rejected' and engine.state_id == before
    witness = engine.clone()
    step(witness, **action)
    gone = engine.clone()
    gone.state['removed'].append(witness.state[exposure.PROPERTY]['objects'][-1]['sourceCell'])
    before = gone.state_id
    assert gone.step(action)['reasonCode'] == 'FIELD_DRESSING_WALL_CHANGED_OR_OBSCURED'
    assert gone.state_id == before
    pad = np.array(action['pose']['position'])
    exposure._place_object(engine, 'field', 'cottonoid', pad+[0,0,3.])
    before = engine.state_id
    result = engine.step(action)
    assert result['status'] == 'rejected' and engine.state_id == before
    assert 'OBSCURED' in result['reason']


def test_contacted_dressing_covers_only_local_ooze_and_never_needs_a_wound_identifier(coupon):
    engine = OpenCoupon(coupon[0])
    action = prepare(engine, [34., 30., 57.])  # Flat exposed tumour at the synthetic rim.
    dry = engine.clone()
    step(dry, **action)
    support = dry.state[exposure.PROPERTY]['objects'][-1]['sourceCell']
    # Same geometry and operator command. Inject a mixed set of standardized
    # flux sources solely to verify the post-placement coverage law.
    remote = support - 4
    assert engine.scene.labels.flat[remote] == engine.scene.labels.flat[support]
    state = engine.state[bleeding.PROPERTY]
    for source in (support, remote):
        state['oozeCells'][str(source)] = [1, 1., source, 0, 0., 0.]
    step(engine, **action)
    assert engine.state[exposure.PROPERTY]['objects'] == dry.state[exposure.PROPERTY]['objects']
    step(engine, operation='withdraw', pose={'position':[*action['pose']['position'][:2],85.],'quaternion':[1.,0.,0.,0.]})
    ooze = engine.state[bleeding.PROPERTY]['oozeCells']
    assert ooze[str(support)][3] == 2 and ooze[str(remote)][3] == 0


def test_field_coverage_and_visible_ooze_geometry_follow_same_retained_raster(coupon):
    engine = OpenCoupon(coupon[0])
    action = prepare(engine, [34., 30., 57.])
    step(engine, **action)
    scene = engine.scene
    support = engine.state[exposure.PROPERTY]['objects'][-1]['sourceCell']
    stride = scene.shape[2]
    near, far = support, support + 2 * stride
    removed, inactive = support - 3, support - 4
    engine.state['removed'].append(removed)
    engine.state.setdefault('deformation', {}).update({str(c): (2 * scene.affine[:3, 1]).tolist() for c in (near, far)})
    ooze = engine.state[bleeding.PROPERTY]['oozeCells']
    for c in (near, far, removed, inactive):
        ooze[str(c)] = [1, 1., c, int(c == inactive), 0., 0.]
    assert bleeding._covered(engine, bleeding._dressing_cover(engine), [near, far, removed]).tolist() == [True, False, False]
    for c in (near, far):
        assert c in engine.occupancy().material_ids([c + 2 * stride])
    display = engine.view()[bleeding.PROPERTY]['oozeSourceRasMm']
    assert display == {str(c): scene.points([c + 2 * stride])[0].tolist() for c in (near, far)}
    assert 'oozeSourceRasMm' not in engine.snapshot()['checkpoint']['state'][bleeding.PROPERTY]
    assert 'oozeSourceRasMm' not in json.dumps(engine.view()['operatorObservationV1'])
    legacy = engine.clone()
    obj = legacy.state[exposure.PROPERTY]['objects'][-1]
    obj['positionMm'] = exposure._object_position(legacy, obj).tolist()
    del obj['fieldDressingRevision'], obj['sourceCell']
    assert bleeding._covered(legacy, bleeding._dressing_cover(legacy), [near, far]).tolist() == [False, True]


def test_dressing_refuses_protected_or_unsupported_wall_and_old_inspections(coupon):
    from resectionlab.surgical_rl_protection import GuardConfig, ProtectionAnnotation, ProtectionSet
    scene, aim = coupon
    mask = np.zeros(scene.shape, bool)
    ijk = np.rint(scene.inverse[:3,:3] @ aim + scene.inverse[:3,3]).astype(int)
    mask[tuple(ijk)] = True
    annotation = ProtectionAnnotation.from_mask(scene, 'brainstem', mask, provenance='engineering coupon')
    guarded = OpenCoupon(scene, protection=ProtectionSet(scene, [annotation], clearance_mm=0.), guard_config=GuardConfig())
    action = prepare(guarded, aim)
    before = guarded.state_id
    assert guarded.step(action)['status'] == 'rejected' and guarded.state_id == before
    engine = OpenCoupon(scene)
    # A genuine optical observation can include retained dura; it cannot serve as a deep soft-tissue support.
    action = prepare(engine, [29.,35.,56.])
    assert engine.step(action)['reasonCode'] == 'FIELD_DRESSING_UNSUPPORTED_WALL'
    step(engine, operation='inspect', bedSiteRasMm=aim)
    assert engine.view()['operatorObservationV1']['dressingSite'] is None
    assert engine.step(action)['reasonCode'] == 'FIELD_DRESSING_REQUIRES_AVAILABLE_MATERIAL_AND_INSPECTED_FACE'


def test_zero_power_bipolar_reports_actual_stationary_electrode_contact_only(coupon):
    scene, aim = coupon
    engine = OpenCoupon(scene)
    step(engine, operation='configure', mechanicsRevision=2)
    step(engine, operation='inspect', bedSiteRasMm=aim, fieldOpticsRevision=2)
    step(engine, operation='exchange', instrument='bipolar_forceps')
    tip = {'position':engine.state['slots']['right']['position'], 'quaternion':[1.,0.,0.,0.]}
    step(engine, operation='place', pose=tip, parameters={'power':0.,'jawOpeningMm':0.})
    step(engine, operation='apply')
    assert engine.view()['operatorObservationV1']['bipolarContact']['contactDetected'] is False
    step(engine, operation='move', pose={'position':[*aim[:2],85.], 'quaternion':tip['quaternion']})
    step(engine, operation='apply', pose={'position':aim, 'quaternion':tip['quaternion']})
    assert engine.view()['operatorObservationV1']['bipolarContact'] is None
    step(engine, operation='apply')
    assert engine.view()['operatorObservationV1']['bipolarContact'] == {
        'slot':'right','actionNumber':len(engine.actions),'contactDetected':True}
    step(engine, operation='apply', parameters={'jawOpeningMm':.4, 'power':0.})
    assert engine.view()['operatorObservationV1']['bipolarContact'] is None
