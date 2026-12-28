"""Conforming haemostatic lining (revision 3), pressed cottonoid patty (revision 5, superseded walk 4) and the strip (revision 2)."""
import json
import math

import numpy as np
import pytest

from scripts.generated_glioma_walkthrough_case import build_glioma_case
from resectionlab import (surgical_cavity_lining as lining, surgical_operative_exposure as exposure,
                          surgical_topical_sheet as sheet, surgical_vessel_bleeding as bleeding)
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships

DOWN = [1., 0., 0., 0.]
RIM = [34., 30., 57.]  # Flat exposed generated tumour beside the reflected dural flap.


class OpenCoupon(SurgicalEngine):
    """An opened coupon with resected pits at the rim site, so covers line vacated tissue.

    ``pits`` lists (di, dj, half-width in i, half-width in j, depth in cells);
    the default is one 5 x 5 x 2 pit.
    """
    pits = ((0, 0, 2, 2, 2),)

    def __init__(self, scene, **kwargs):
        super().__init__(scene, **kwargs)
        bodies = self.state[exposure.PROPERTY]['bodies']
        bone = scene.properties[exposure.PROPERTY]['bodies']['bone']
        for name in ('scalp', 'dura'):
            bodies[name].update(angleRad=math.pi / 2, status='supported')
        bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
        i, j, _ = np.rint(scene.inverse[:3, :3] @ RIM + scene.inverse[:3, 3]).astype(int)
        pit = []
        for ci, cj, wi, wj, depth in self.pits:
            for di in range(ci - wi, ci + wi + 1):
                for dj in range(cj - wj, cj + wj + 1):
                    ids = np.ravel_multi_index((np.full(scene.shape[2], i + di), np.full(scene.shape[2], j + dj),
                                                np.arange(scene.shape[2])), scene.shape)
                    column = np.flatnonzero(np.asarray(self.occupancy()[ids]) != 0)  # The visible, opened face.
                    pit.extend(int(ids[k]) for k in column[-depth:])
        self.state['removed'] = sorted(set(pit))
        self._occupancy_cache = None


class TwoTunnels(OpenCoupon):
    """Two 3-cell-deep tunnels in i separated by a 2-cell septum of retained tissue."""
    pits = ((-3, 0, 1, 1, 3), (2, 0, 1, 1, 3))


@pytest.fixture(scope='module')
def scene():
    _, source, _ = build_glioma_case()
    declarations = {**source.properties, bleeding.PROPERTY: bleeding.declare(source.labels, source.regions, source.affine)}
    return propagate_original_target_memberships(source, SurgicalScene(
        source.labels, source.affine, source.regions, source.source, declarations))


def step(engine, **action):
    response = engine.step({'slot': 'right', 'duration': .1, **action})
    assert response['status'] == 'accepted', response.get('reason')
    return response


def cover_action(engine, revision, area, aim=RIM):
    step(engine, operation='inspect', bedSiteRasMm=aim, fieldOpticsRevision=2)
    site = engine.view()['operatorObservationV1']['dressingSite']
    if site is None:  # A retained cover already exists: read the same face from the latest look.
        from resectionlab.surgical_field_dressing import site as observed
        site = observed(engine, allow_outstanding=True)
    if engine.state['slots']['right']['instrument'] != 'dressing_forceps':
        step(engine, operation='exchange', instrument='dressing_forceps')
        step(engine, operation='place', pose={'position': engine.state['slots']['right']['position'], 'quaternion': DOWN},
             parameters={'jawOpeningMm': 0.})
    step(engine, operation='move', pose=site['approachPose'])
    return {'slot': 'right', 'operation': 'apply', 'duration': 1.6, 'fieldDressingRevision': revision,
            'fieldObservationIndex': site['observationIndex'], 'sheetAreaMm2': area,
            'pose': {'position': site['faceRasMm'], 'quaternion': DOWN}}


def lift(engine, action):
    step(engine, operation='withdraw', pose={'position': [*action['pose']['position'][:2], 85.], 'quaternion': DOWN})


def test_lining_conforms_to_declared_area_counts_as_retained_and_replays(scene):
    engine = OpenCoupon(scene)
    action = cover_action(engine, lining.LINING, 24.)
    preview = engine.preview(action)
    assert preview['status'] == 'accepted', preview.get('reason')
    result = step(engine, **action)
    assert result['stateId'] == preview['stateId']
    obj = engine.state[exposure.PROPERTY]['objects'][-1]
    assert obj['kind'] == 'hemostat' and obj['status'] == 'intended-retained' and obj['fieldDressingRevision'] == 3
    assert obj['coveredAreaMm2'] >= 24. and obj['sourceCell'] in obj['coveredCells']
    assert len(obj['coveredCells']) <= 24 and obj['coverReachMm'] == lining.COVER_REACH_MM
    event = next(e for e in result['events'] if e['kind'] == 'field_cover_conformed')
    assert event['coveredSourceCells'] == len(obj['coveredCells'])
    # Every covered cell is retained soft tissue or tumour with an open face.
    removed = set(engine.state['removed'])
    for cell in obj['coveredCells']:
        assert engine.by_label[int(scene.labels.flat[cell])]['material'] in ('soft_tissue', 'tumor')
        assert lining._wall(engine, cell, removed) > 0  # A resection-cavity wall cell.
    view = engine.view()['operativeExposureV1']['objects'][-1]
    assert len(view['coveredCellsRasMm']) == len(obj['coveredCells'])
    lift(engine, action)
    restored = OpenCoupon.restore(scene, json.loads(json.dumps(engine.snapshot())), use_cache=False, force_verify=True)
    assert restored.state_id == engine.state_id and restored.history == engine.history


def test_lining_rejects_missing_area_short_press_and_inserted_other_hand(scene):
    engine = OpenCoupon(scene)
    action = cover_action(engine, lining.LINING, 24.)
    before = engine.state_id
    for invalid in ({k: v for k, v in action.items() if k != 'sheetAreaMm2'}, {**action, 'sheetAreaMm2': 2.},
                    {**action, 'sheetAreaMm2': 4000.}, {**action, 'duration': .5}, {**action, 'sheetAreaMm2': True}):
        assert engine.step(invalid)['status'] == 'rejected' and engine.state_id == before
    other = engine.clone()
    other.state['slots']['left']['inserted'] = True
    assert other.step(action)['reasonCode'] == 'FIELD_COVER_REQUIRES_OTHER_HAND_WITHDRAWN'


def test_ooze_under_lining_decays_and_stops_while_uncovered_ooze_continues(scene):
    engine = OpenCoupon(scene)
    action = cover_action(engine, lining.LINING, 24.)
    dry = engine.clone()
    step(dry, **action)
    covered = dry.state[exposure.PROPERTY]['objects'][-1]['coveredCells']
    support = covered[0]
    remote = support - 6
    assert remote not in covered
    state = engine.state[bleeding.PROPERTY]
    for source in (support, remote):
        state['oozeCells'][str(source)] = [1 << 4, 1., source, 0, 0., 0.]
    step(engine, **action)
    lift(engine, action)
    ooze = engine.state[bleeding.PROPERTY]['oozeCells']
    assert 0. < ooze[str(support)][1] < ooze[str(remote)][1] and ooze[str(support)][3] == 0
    seconds = -lining.LINING_DECAY_SECONDS * math.log(lining.STOP_FRACTION) + 5.
    for _ in range(math.ceil(seconds / 30.)):
        step(engine, operation='inspect', bedSiteRasMm=RIM, duration=30.)
    ooze = engine.state[bleeding.PROPERTY]['oozeCells']
    assert ooze[str(support)][3] == 2 and ooze[str(support)][1] == 0.
    assert ooze[str(remote)][3] == 0 and ooze[str(remote)][1] > .5


def test_pressed_patty_tamponade_is_retrievable_and_stops_pressing_when_removed(scene):
    engine = OpenCoupon(scene)
    action = cover_action(engine, lining.PATTY, 9.)
    probe = engine.clone()
    step(probe, **action)
    pressed = probe.state[exposure.PROPERTY]['objects'][-1]['coveredCells']
    cell = pressed[0]
    engine.state[bleeding.PROPERTY]['oozeCells'][str(cell)] = [1 << 4, 1., cell, 0, 0., 0.]
    step(engine, **action)
    obj = engine.state[exposure.PROPERTY]['objects'][-1]
    assert obj['kind'] == 'cottonoid' and obj['status'] == 'placed' and obj['tamponadeRevision'] == 1
    assert obj['fieldDressingRevision'] == lining.PATTY == 5
    assert engine.step({**action, 'fieldObservationIndex': action['fieldObservationIndex']})['status'] == 'rejected'
    lift(engine, action)
    step(engine, operation='inspect', bedSiteRasMm=[30., 29., 57.], duration=30.)
    entry = engine.state[bleeding.PROPERTY]['oozeCells'][str(cell)]
    expected = math.exp(-(30. + 1.) / lining.TAMPONADE_DECAY_SECONDS) * math.exp(-31. / bleeding.default_parameters()['tumourOozeDecaySeconds'])
    assert entry[1] == pytest.approx(expected, rel=.08)
    # Retrieve the patty: grasp at its centre, carry it out and release at the exterior count.
    centre = exposure._object_position(engine, obj)
    step(engine, operation='move', pose={'position': [*centre[:2], 85.], 'quaternion': DOWN})
    grasped = step(engine, operation='grasp', pose={'position': (centre + [0., 0., obj['radiusMm'] + .15]).tolist(), 'quaternion': DOWN})
    assert any(e['kind'] == 'exposure_object_grasped' for e in grasped['events'])
    step(engine, operation='move', pose={'position': [*centre[:2], 85.], 'quaternion': DOWN})
    released = step(engine, operation='release')
    assert any(e['kind'] == 'exposure_object_retrieved' for e in released['events'])
    area = engine.state[bleeding.PROPERTY]['oozeCells'][str(cell)][1]
    step(engine, operation='inspect', bedSiteRasMm=[30., 29., 57.], duration=30.)
    entry = engine.state[bleeding.PROPERTY]['oozeCells'][str(cell)]
    assert entry[1] == pytest.approx(area * math.exp(-30. / bleeding.default_parameters()['tumourOozeDecaySeconds']))


def test_liquid_on_a_lining_stays_visible_and_columns_are_reported(scene):
    engine = OpenCoupon(scene)
    action = cover_action(engine, lining.LINING, 24.)
    step(engine, **action)
    lift(engine, action)
    step(engine, operation='inspect', bedSiteRasMm=RIM, fieldOpticsRevision=2, fieldRadiusMm=4.)
    after = engine.view()['operatorObservationV1']['fieldInspection']['after']
    assert after['liningCoveredColumns'] > 0 and after['centerHardwareOccluded'] is False
    assert after['surfaceRasMm'] is not None and after['assessableColumns']
    top = np.rint(scene.inverse[:3, :3] @ after['surfaceRasMm'] + scene.inverse[:3, 3]).astype(int)
    above = int(np.ravel_multi_index(top + [0, 0, 1], scene.shape))
    control = engine.clone()
    engine.state['fluid'][str(above)] = engine.state['fluid'].get(str(above), 0.) + .4
    readings = []
    for arm in (control, engine):
        step(arm, operation='inspect', bedSiteRasMm=RIM, fieldOpticsRevision=2, fieldRadiusMm=4.)
        readings.append(arm.view()['operatorObservationV1']['fieldInspection']['before']['mixedFluidMm3'])
    assert readings[1] - readings[0] == pytest.approx(.4)


def test_field_radius_is_opt_in_and_bounded(scene):
    engine = OpenCoupon(scene)
    step(engine, operation='inspect', bedSiteRasMm=RIM, fieldOpticsRevision=2)
    narrow = engine.state['observations'][-1]
    assert narrow['radiusMm'] == 3. and 'assessableColumns' not in narrow['after']
    step(engine, operation='inspect', bedSiteRasMm=RIM, fieldOpticsRevision=2, fieldRadiusMm=6.)
    wide = engine.state['observations'][-1]
    assert wide['radiusMm'] == 6. and wide['sampleColumns'] > narrow['sampleColumns']
    assert len(wide['after']['assessableColumns']) <= wide['sampleColumns']
    before = engine.state_id
    for radius in (2., 21., float("nan")):
        assert engine.step({'slot': 'right', 'operation': 'inspect', 'duration': .1, 'bedSiteRasMm': RIM,
                            'fieldOpticsRevision': 2, 'fieldRadiusMm': radius})['status'] == 'rejected'
    assert engine.step({'slot': 'right', 'operation': 'inspect', 'duration': .1, 'bedSiteRasMm': RIM,
                        'fieldRadiusMm': 6.})['status'] == 'rejected'
    assert engine.state_id == before


def test_strip_geometry_helpers_block_rays_and_bound_jaw_indentation():
    axes = np.eye(3)
    flat = sheet.sections(np.zeros(3), axes, 0.)
    assert len(flat) == 1 and flat[0][0] == 'flat'
    pleated = sheet.sections(np.zeros(3), axes, sheet.INITIAL_ANGLE)
    assert [row[0] for row in pleated].count('slope') == 2 and len(pleated) == 5

    class Fake:
        pass
    obj = {'status': 'carried', 'positionMm': [0., 0., 0.], 'pleatAngleRad': 0.}
    engine = Fake()
    engine.scene = Fake()
    engine.scene.affine = np.eye(4)
    engine.scene.spacing = np.ones(3)
    origins = np.array([[0., 0., -2.], [sheet.LENGTH_MM, 0., -2.], [0., sheet.WIDTH_MM, -2.], [0., 0., 1.]])
    blocked = sheet.blocked_columns(engine, obj, origins, [0., 0., 1.])
    assert blocked.tolist() == [True, False, False, False]
    box = (np.array([0., 0., .125]), axes, np.array([1., 1., .125]))
    clear = (np.array([0., 0., 1.]), np.array([0., 0., 3.]), .5, 'working')
    touching = (np.array([0., 0., .725]), np.array([0., 0., 3.]), .5, 'working')
    shaft = (np.array([0., 0., .725]), np.array([0., 0., 3.]), .5, 'shaft')
    assert sheet.capsule_gap(clear, box) == pytest.approx(.25)
    assert sheet.capsule_gap(touching, box) == pytest.approx(-.025)
    assert sheet.tool_boxes_clear([clear], [box])
    assert not sheet.tool_boxes_clear([touching], [box])
    assert sheet.tool_boxes_clear([touching], [box], allowable_working_indentation=.03)
    assert not sheet.tool_boxes_clear([shaft], [box], allowable_working_indentation=.03)
    assert sheet.retention_margin(.3, sheet.FRICTION, sheet.INITIAL_ANGLE, 0.) > 0.
    assert sheet.retention_margin(0., sheet.FRICTION, sheet.INITIAL_ANGLE, 0.) < 0.


def test_strip_application_is_atomic_and_its_cover_is_the_committed_dressing_footprint(scene):
    engine = OpenCoupon(scene)
    step(engine, operation='inspect', bedSiteRasMm=RIM, fieldOpticsRevision=2)
    site = engine.view()['operatorObservationV1']['dressingSite']
    step(engine, operation='exchange', instrument='dressing_forceps')
    step(engine, operation='place', pose={'position': engine.state['slots']['right']['position'], 'quaternion': DOWN},
         parameters={'jawOpeningMm': 0.})
    step(engine, operation='move', pose=site['approachPose'])
    action = {'slot': 'right', 'operation': 'apply', 'duration': 2., 'fieldDressingRevision': 2,
              'fieldObservationIndex': site['observationIndex'], 'pose': {'position': site['faceRasMm'], 'quaternion': DOWN}}
    before = engine.state_id
    result = engine.step(action)
    if result['status'] == 'rejected':
        # The strip refuses atomically when its finite purchase or path is not available. As committed
        # (da159f1e), the bleeding model's dressing cover also reads a radius the strip does not have, so
        # under vesselBleedingV1 a strip is refused as INVALID_ACTION ('radiusMm'); kept exactly, by request.
        assert engine.state_id == before
        assert result['reasonCode'].startswith(('FIELD_SHEET', 'FIELD_DRESSING', 'OPERATIVE')) or \
            (result['reasonCode'] == 'INVALID_ACTION' and 'radiusMm' in result['reason'])
        return
    obj = engine.state[exposure.PROPERTY]['objects'][-1]
    assert obj['status'] == 'intended-retained' and obj['fieldDressingRevision'] == 2
    cover = bleeding._dressing_cover(engine)
    # Revision 2 keeps the committed law: its base position and radius, as recorded before the lining.
    assert cover and cover[0][3] is True and cover[0][2] is None
    from resectionlab.surgical_field_dressing import position
    assert np.allclose(cover[0][0], position(engine, obj))


def test_second_lining_extends_rather_than_repeats_the_first(scene):
    engine = OpenCoupon(scene)
    first = cover_action(engine, lining.LINING, 12.)
    step(engine, **first)
    lift(engine, first)
    second = cover_action(engine, lining.LINING, 12.)
    step(engine, **second)
    a, b = [o for o in engine.state[exposure.PROPERTY]['objects'] if o.get('fieldDressingRevision') == 3]
    assert a['coveredCells'] and b['coveredCells'] and not set(a['coveredCells']) & set(b['coveredCells'])
    assert b['coveredAreaMm2'] >= 12.


def tunnel_aim(scene, di):
    """RAS point over the centre of the tunnel offset ``di`` cells in i from the rim site."""
    ijk = scene.inverse[:3, :3] @ RIM + scene.inverse[:3, 3]
    return (scene.affine[:3, :3] @ (np.rint(ijk) + [di, 0, 0]) + scene.affine[:3, 3]).tolist()


def _tunnel_walls(engine):
    """Wall cells of each tunnel: retained cells face-adjacent to that tunnel's removed cells."""
    scene = engine.scene
    i0, _, _ = np.rint(scene.inverse[:3, :3] @ RIM + scene.inverse[:3, 3]).astype(int)
    removed = set(engine.state['removed'])
    walls = ({}, {})
    for cell in removed:
        ijk = np.asarray(np.unravel_index(cell, scene.shape))
        side = 0 if ijk[0] < i0 else 1
        for offset in lining._FACES:
            other = int(np.ravel_multi_index(ijk + offset, scene.shape))
            if other not in removed and lining._wall(engine, other, removed):
                walls[side][other] = ijk
    return set(walls[0]), set(walls[1])


def test_open_space_cover_stays_in_its_tunnel_and_the_far_tunnel_keeps_oozing(scene):
    engine = TwoTunnels(scene)
    near, far = _tunnel_walls(engine)
    assert near and far and not near & far  # A 2-cell septum: no wall cell borders both tunnels.
    action = cover_action(engine, lining.LINING, 400., aim=tunnel_aim(scene, -3))
    probe = engine.clone()
    step(probe, **action)
    covered = set(probe.state[exposure.PROPERTY]['objects'][-1]['coveredCells'])
    assert covered and covered <= near
    # The superseded walk (revision 4) crosses the septum from wall cell to wall cell.
    walk, _ = lining.conform(probe, next(iter(covered)), action['pose']['position'], 400.,
                             revision=lining.PATTY_WALK)
    assert set(walk) & far
    oozing = sorted(far)[0]
    pressed = sorted(covered)[0]
    state = engine.state[bleeding.PROPERTY]
    for source in (pressed, oozing):
        state['oozeCells'][str(source)] = [1 << 4, 1., source, 0, 0., 0.]
    step(engine, **action)
    lift(engine, action)
    seconds = -lining.LINING_DECAY_SECONDS * math.log(lining.STOP_FRACTION) + 5.
    for _ in range(math.ceil(seconds / 30.)):
        step(engine, operation='inspect', bedSiteRasMm=RIM, duration=30.)
    ooze = engine.state[bleeding.PROPERTY]['oozeCells']
    assert ooze[str(pressed)][3] == 2
    assert ooze[str(oozing)][3] == 0 and ooze[str(oozing)][1] > .5  # Only the open-space reach presses ooze.


def test_open_space_reach_is_declared_and_bounds_the_cover(scene, monkeypatch):
    engine = TwoTunnels(scene)
    action = cover_action(engine, lining.LINING, 400., aim=tunnel_aim(scene, -3))
    full = engine.clone()
    step(full, **action)
    monkeypatch.setattr(lining, 'COVER_REACH_MM', 1.)
    short = engine.clone()
    step(short, **action)
    a = full.state[exposure.PROPERTY]['objects'][-1]['coveredCells']
    b = short.state[exposure.PROPERTY]['objects'][-1]['coveredCells']
    assert set(b) < set(a) and short.state[exposure.PROPERTY]['objects'][-1]['coverReachMm'] == 1.


def test_orphan_sheet_area_is_rejected(scene):
    engine = OpenCoupon(scene)
    before = engine.state_id
    response = engine.step({'slot': 'right', 'operation': 'inspect', 'duration': .1, 'bedSiteRasMm': RIM,
                            'sheetAreaMm2': 24.})
    assert response['status'] == 'rejected' and response['reasonCode'] == 'SHEET_AREA_REQUIRES_FIELD_COVER_REVISION'
    assert engine.state_id == before
