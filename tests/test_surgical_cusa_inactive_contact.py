"""Passive CUSA on a declared synthetic registered cortex coupon."""
from copy import deepcopy

import numpy as np
import pytest

from resectionlab import surgical_cusa_inactive_contact as passive
from resectionlab import surgical_cusa_v4 as cusa, surgical_host_rehearsal as host
from resectionlab import surgical_injury as injury, surgical_pial_boundary as pial
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_rl_protection import GuardConfig, ProtectionAnnotation, ProtectionSet, grid_binding
from resectionlab.surgical_scene import SurgicalScene
from scripts.generated_glioma_walkthrough_case import build_glioma_case


@pytest.fixture(scope='module')
def registered_coupon():
    _, generated, _ = build_glioma_case()
    labels = generated.labels.copy()
    core = {'id': max(r['id'] for r in generated.regions) + 1, 'name': 'Cortical coupon', 'material': 'soft_tissue'}
    regions = [*generated.regions, core]
    origin = np.asarray(generated.affine[:3, 3], dtype=int)
    lo, hi = np.array([-11, 57, 80]), np.array([-5, 63, 84])
    slices = tuple(slice(a, b + 1) for a, b in zip(lo - origin, hi - origin, strict=True))
    assert not labels[slices].any()
    labels[slices] = core['id']
    properties = {'operativeExposureV1': deepcopy(generated.properties['operativeExposureV1']),
                  'tissuePhysicsV2': deepcopy(generated.properties['tissuePhysicsV2']),
                  cusa.PROPERTY: cusa.default_profile(), injury.PROPERTY: injury.default_profile()}
    properties['operativeExposureV1']['instrumentGeometryRevision'] = 3
    source = dict(generated.source, caseHash='sha256:' + 'a' * 64,
                  sourcePialBoundaryBaseCaseHash='sha256:' + 'a' * 64)
    host_hash = 'sha256:' + 'b' * 64
    properties[host.PROPERTY] = {
        'schema': host.SCHEMA, 'sourceClass': 'generated', 'role': None, 'scope': 'cortical coupon',
        'hostCaseId': 'generated-cortical-coupon', 'hostCaseHash': host_hash, 'hostRevision': 1,
        'workingGrid': {'shape': list(labels.shape), 'affine': generated.affine.tolist()}, 'entry': {},
        'layers': [{'name': r['name'], 'role': 'cortex' if r['id'] == core['id'] else 'fixture'} for r in regions],
        'assumedLayers': [core['name']], 'freeSpaceMemberships': {}, 'overlayMemberships': {}, 'unknown': ['calibration']}
    legacy = SurgicalScene(labels, generated.affine, regions, source, properties)
    xy = [(lo[0] - .5, lo[1] - .5), (hi[0] + .5, lo[1] - .5),
          (hi[0] + .5, hi[1] + .5), (lo[0] - .5, hi[1] + .5)]
    points = np.array([(*point, z) for z in (79.5, 84.4) for point in xy], dtype='<f4')
    faces = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
                      [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
                      [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]], dtype='<u4')
    cells = np.array([(*point, z) for z in (lo[2], hi[2])
                      for point in [(lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])]])
    owners = np.ravel_multi_index((cells - origin).T, labels.shape).astype('<i4')
    arrays = {'positions': points, 'triangles': faces, 'ownerCells': owners}
    header = {'operativeCaseHash': source['caseHash'], 'hostCaseHash': host_hash,
              'workingGrid': {'shape': list(labels.shape), 'affine': generated.affine.tolist()},
              'surfaces': [{'name': 'pial', 'workingGridRegistration': {}, 'vertices': len(points), 'triangles': len(faces),
                            'arrays': {name: name for name in arrays},
                            'provenance': {'origin': 'estimated', 'sha256': 'c' * 64}}]}
    properties[pial.PROPERTY] = pial.declaration({'header': header, 'arrays': arrays}, legacy)
    return SurgicalScene(labels, generated.affine, regions, source, properties)


def operation(name, z=None, **extra):
    action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
    if z is not None:
        action['pose'] = {'position': [-8., 60., z], 'quaternion': [1., 0., 0., 0.]}
    return action


def configured(engine, requested):
    if requested:
        config = operation('configure', cusaPassiveContactRevision=1)
        assert engine.step(config)['status'] == 'accepted'


def at_standoff(engine):
    for action in (operation('exchange', instrument='cusa'), operation('place', 86.4)):
        received = engine.step(action)
        assert received['status'] == 'accepted', received['reason']


def test_inactive_proximity_has_no_dose_and_true_hardware_still_injures(registered_coupon):
    old, revised = (SurgicalEngine(registered_coupon) for _ in range(2))
    assert old.view()['cusaPassiveContactModel'] == {'revision': 0}
    configured(revised, True)
    assert revised.view()['cusaPassiveContactModel'] == {'revision': 1}
    for engine in (old, revised):
        at_standoff(engine)
    initial = deepcopy(revised.state['injuryV1'])
    approach = operation('move', 85.5)
    old_move = old.step(approach)
    new_preview = revised.preview(approach, include_view=False)
    new_move = revised.step(approach)
    assert old_move['status'] == new_move['status'] == 'accepted'
    assert new_preview['stateId'] == new_move['stateId']
    assert revised.state['injuryV1'] == initial
    assert old.state['injuryV1']['contused']
    assert new_move['passiveContact'] == {'slot':'right', 'parts':[], 'cusaEffectProximity':True}
    assert {'kind':'inactive_cusa_effect_proximity', 'slot':'right'} in new_move['events']
    assert old_move['passiveContact']['parts'] == ['tip']
    sample = operation('move', 84.65)
    result = revised.step(sample)
    assert result['status'] == 'accepted'
    assert 'shaft' in result['passiveContact']['parts']
    assert revised.state['injuryV1']['contused']
    assert not revised.state['injuryV1']['lacerated']
    assert SurgicalEngine.restore(registered_coupon,revised.snapshot()).state_id == revised.state_id
    forced = revised.step(operation('move',83.1))
    assert forced['status'] == 'accepted'
    assert 'shaft' in forced['passiveContact']['parts']
    assert revised.state['injuryV1']['lacerated']


def test_invalid_configure_rolls_back_and_old_mode_replays(registered_coupon):
    old = SurgicalEngine(registered_coupon)
    before = old.state_id
    for action in (operation('move',85.5,cusaPassiveContactRevision=1),
                   operation('configure',cusaPassiveContactRevision=True)):
        assert old.step(action)['status'] == 'rejected'
        assert old.state_id == before
    at_standoff(old)
    assert old.step(operation('move', 86.2))['status'] == 'accepted'
    before = old.state_id
    out = old.step(operation('configure',cusaPassiveContactRevision=1))
    assert out['reasonCode'] == 'WITHDRAW_BOTH_TOOLS_BEFORE_SETUP'
    assert old.state_id == before
    assert passive.FIELD not in old.state
    assert SurgicalEngine.restore(registered_coupon,old.snapshot()).snapshot() == old.snapshot()


def test_raw_and_refined_covers_and_carrier_edits_keep_stock_contact(registered_coupon, monkeypatch):
    engine = SurgicalEngine(registered_coupon)
    configured(engine, True)
    at_standoff(engine)
    slot = engine.state['slots']['right']
    start, end = np.array([-8.,60.,85.8]), np.array([-8.,60.,85.5])
    owners = set(engine.touched(start,end,cusa.TIP_RADIUS_MM))
    assert owners
    params = engine.parameters(slot)
    assert passive.effect_only_receivers(engine,params,owners,set(),start,end) == owners
    owner = min(owners)
    native_touch = engine.touched
    with monkeypatch.context() as patch:
        patch.setattr(engine,'touched',lambda a,b,r: [owner] if r == .5 else native_touch(a,b,r))
        assert not passive.effect_only_receivers(engine,params,owners,set(),start,end)
    native_cover = engine.cells
    with monkeypatch.context() as patch:
        patch.setattr(engine,'cells',lambda a,b,r: [owner] if r == .5 else native_cover(a,b,r))
        assert not passive.effect_only_receivers(engine,params,owners,set(),start,end)
    engine.state['removed'] = [owner]
    assert not passive.effect_only_receivers(engine,params,owners,set(),start,end)


def test_protected_and_unknown_cortical_receivers_remain_stock_contact(registered_coupon):
    scene = registered_coupon
    index = scene.inverse[:3, :3] @ [-8., 60., 84.] + scene.inverse[:3, 3]
    owner = int(np.ravel_multi_index(np.rint(index).astype(int), scene.shape))
    annotation = ProtectionAnnotation('coupon-exclusion',(owner,),grid_binding(scene),'Generated control')
    protection = ProtectionSet(scene,[annotation],required=(),clearance_mm=0.)
    engine = SurgicalEngine(scene,protection=protection,guard_config=GuardConfig(require_critical_coverage=False))
    configured(engine, True)
    at_standoff(engine)
    result = engine.step(operation('move',85.5))
    assert result['status'] == 'accepted'
    assert any(event['kind']=='protected_clearance' for event in engine.state['injuryV1']['events'])
    assert engine.state['injuryV1']['contusionDoseNs'][str(owner)] > 0.

    other = SurgicalEngine(scene)
    configured(other, True)
    at_standoff(other)
    slot = other.state['slots']['right']
    start, end = np.array([-8.,60.,85.8]), np.array([-8.,60.,85.5])
    candidates = set(other.touched(start,end,cusa.TIP_RADIUS_MM))
    assert owner in candidates
    other.by_label = deepcopy(other.by_label)
    other.by_label[int(scene.labels.flat[owner])]['material'] = 'unknown'
    assert owner not in passive.effect_only_receivers(other,other.parameters(slot),candidates,set(),start,end)


def test_guarded_configuration_and_swept_contact_stay_conservative(registered_coupon):
    props = deepcopy(registered_coupon.properties)
    props[injury.PROPERTY]['mode'] = 'guarded'
    guarded = SurgicalScene(registered_coupon.labels, registered_coupon.affine,
                            registered_coupon.regions, registered_coupon.source, props)
    engine = SurgicalEngine(guarded)
    assert 'cusaPassiveContactModel' not in engine.view()
    result = engine.step(operation('configure',cusaPassiveContactRevision=1))
    assert result['status'] == 'rejected'
    at_standoff(engine)
    stop = engine.step(operation('move',85.5))
    assert stop['status'] in ('partial','rejected')
    assert stop['reasonCode'] == 'RETAINED_TISSUE_COLLISION'
    assert not engine.state['injuryV1']['contused']
