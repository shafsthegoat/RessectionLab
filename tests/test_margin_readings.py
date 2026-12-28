"""The native contact report reaches the same hand after a skipped publication."""
from types import SimpleNamespace

from resectionlab import surgical_state_stream as stream
from resectionlab.physics_episode import _Publication


def test_foot_and_angle_fields_preserve_grip_and_ids():
    slot = dict(position=[0.] * 3, quaternion=[0., 0., 0., 1.], inserted=True, softReactionN=.8, stopForceN=.2,
                stopBodies=[1, 0, 0, 0], stiffForceN=.125, jawOpeningMm=0.)
    engine = SimpleNamespace(state=dict(slots={
        'left': dict(slot, instrument='bone_punch', footAgainstBone=True, underEdgeMm=.25, softContactN=1.5,
                     footLoadN=1.125, grip=True, gripContents=1, gripReactionN=2.5),
        'right': dict(slot, instrument='cranial_drill', tableAngleDeg=0.)}, holds={}))
    raw = stream.pose_payload(engine, {'stateId': 'sha256:' + 'ab' * 32})
    assert len(raw) == 88 + 2 * 112
    slots = stream.decode_pose(raw)['slots']
    left = slots['left']
    assert left['instrument'] == 'bone_punch' and left['footAgainstBone']
    assert left['underEdgeMm'] == .25 and left['footLoadN'] == 1.125 and left['softContactN'] == 1.5
    assert left['gripReactionN'] == 2.5 and 'tableAngleDeg' not in left
    assert slots['right']['tableAngleDeg'] == 0 and 'footAgainstBone' not in slots['right']
    engine.state['slots']['left']['instrument'] = 'x' * 24
    raw = stream.pose_payload(engine, {'stateId': 'sha256:' + 'ab' * 32})
    left = stream.decode_pose(raw)['slots']['left']
    assert left['instrument'] == 'x' * 24 and 'footLoadN' not in left


def test_overload_event_survives_a_skipped_pose_and_is_not_repeated():
    sent = []
    lane = SimpleNamespace(emit=sent.append, reported_overloads={}, owner=SimpleNamespace(episode_id='test'))
    hand = dict(slot='left', instrument='suction', overloadCount=3, overloadTool='brain_retractor', overloadBody=2)
    for revision in (14, 16):
        _Publication._overloads(lane, {'hands': [hand, {'slot': 'right'}]}, revision)
    assert len(sent) == 1 and sent[0]['count'] == 3 and sent[0]['revision'] == 14
    assert (sent[0]['slot'], sent[0]['instrument'], sent[0]['body']) == ('left', 'brain_retractor', 'dura')
    hand['overloadCount'] += 1
    _Publication._overloads(lane, {'hands': [hand]}, 17)
    assert len(sent) == 2 and sent[-1]['count'] == 1


def test_drill_angle_requires_current_contact_on_a_supported_table(monkeypatch):
    import numpy as np
    import pytest
    from scipy.spatial.transform import Rotation
    import test_physics_bone as bone
    from test_physics_grasp import goal

    for angle in (0., 15., -15.):
        world, _, _ = bone._backed_table(monkeypatch, 'cranial_drill')
        q = (Rotation.from_rotvec([0., np.deg2rad(angle), 0.]) * Rotation.from_quat(bone.cut.DOWN)).as_quat()
        goal(world, 'place', pose=bone.cut.pose([17., 10., 18.], q))
        assert 'tableAngleDeg' not in world.hands()[1]
        bone.advance(world, [0., 0., -5.], 42)
        hand = world.hands()[1]
        assert hand['tableAngleDeg'] == pytest.approx(abs(angle), abs=1.)
        assert 'tableAngleDeg' not in world.hands()[0]
        assert 'underEdgeMm' not in hand and 'footAgainstBone' not in hand
    shoe = bone._shoe_above_table(monkeypatch).hands()[1]
    assert shoe['footAgainstBone'] and 'underEdgeMm' not in shoe and 'tableAngleDeg' not in shoe


def test_pressure_is_transient_and_follows_the_loading_hand():
    import test_physics_cutting as cut

    for slot in ('left', 'right'):
        block = cut.soft_block({'punctureStrengthMPa': 5.e-5, 'bluntRevision': 2.}, tools=[cut.probe()], tear=0.)
        world = cut.native.World(block, cut.hands(**{slot: ('probe', (8., 8., 10.6))}))
        world.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
        cut.steer(world, slot, (0., 0., -3.))
        for _ in range(60):
            world.tick()
        hands = {row['slot']: row for row in world.hands()}
        assert hands[slot]['overloadCount'] == len(world.cutting.ledger()['lacerated']) > 0
        assert hands[slot]['overloadTool'] == 'probe'
        assert 'overloadCount' not in hands['right' if slot == 'left' else 'left']
        snapshot, digest = world.snapshot(), world.digest()
        world.restore(snapshot)
        assert world.digest() == digest and world.cutting.ledger()['lacerated']
        assert all('overloadCount' not in h for h in world.hands())


def test_foot_reading_distinguishes_a_stopped_toe_from_a_projecting_one(monkeypatch):
    from test_physics_bone import _margin_pass

    reports = []
    for tool in ('craniotome', 'bone_punch'):
        for prep in ('intact', 'wide'):
            _margin_pass(monkeypatch, tool, prep, lambda w: reports.append(w.hands()))
    (other, intact), (_, wide), (_, abut), (_, under) = reports
    assert 'overloadCount' not in other and 'underEdgeMm' not in other
    assert intact['overloadTool'] == 'craniotome' and intact['overloadCount'] == 2
    assert stream.STOP_BODIES[intact['overloadBody']] == 'dura'
    assert intact['footLoadN'] > 3. and 0. < wide['footLoadN'] < .8
    assert 0. < wide['underEdgeMm'] <= .251 and 'overloadCount' not in wide
    assert abut['footAgainstBone'] and 'underEdgeMm' not in abut
    assert under['underEdgeMm'] > .5 and 'overloadCount' not in under


def _drill_scene(monkeypatch, *, scalp=False):
    import numpy as np
    import test_physics_bone as bone
    from test_physics_grasp import device
    from test_physics_gravity import MATERIAL

    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY', '3')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY_UNLOAD', '2')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY_CONTACT', '2')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY_PUNCTURE', '2')
    labels = np.zeros((30, 22, 26), np.uint16)
    labels[:, :, 10:14] = 1
    labels[:, :, 9] = 2
    regions = [dict(id=1, material='bone', densityKgPerM3=1920., **bone.cut.params('bone')),
               dict(id=2, material='dura', densityKgPerM3=1050., **bone.cut.params('dura', punctureStrengthMPa=1.e-6))]
    soft = dict(regions=bone.pw.layer_regions(SimpleNamespace(scene=SimpleNamespace(regions=regions))))
    if scalp:
        labels[:, :, 18:20] = 3
        regions.append(dict(id=3, material='scalp', densityKgPerM3=1050.))
    bit = device('cranial_drill')
    return bone.native.Scene(labels, np.eye(4), regions, [bit], MATERIAL, soft, [0., 0., 0.]), labels


def test_unpowered_angle_sees_past_cleared_cover_but_never_uses_a_cut_floor(monkeypatch):
    import numpy as np
    import pytest
    import test_physics_bone as bone
    from scipy.spatial.transform import Rotation
    from test_physics_grasp import goal

    for tilt, cut_layer in [(0., False), (15., False), (0., True)]:
        scene, labels = _drill_scene(monkeypatch, scalp=True)
        w = bone.native.World(scene)
        cells = np.flatnonzero(labels == 3)
        if cut_layer:
            top = np.arange(labels.size).reshape(labels.shape)[:, :, 13]
            cells = np.r_[cells, top.ravel()]
        w.grid.clear_cells(cells, np.full(len(cells), 2**64 - 1, np.uint64))
        goal(w, 'exchange', instrument='cranial_drill')
        q = (Rotation.from_rotvec([0., np.deg2rad(tilt), 0.]) * Rotation.from_quat(bone.cut.DOWN)).as_quat()
        goal(w, 'place', pose=bone.cut.pose([17., 10., 17.], q))
        bone.advance(w, [0., 0., -5.], 42)
        hand = w.hands()[1]
        assert not hand['active'] and hand['contact']
        assert 'rotaryLoss' not in hand
        if cut_layer:
            assert 'tableAngleDeg' not in hand
        else:
            assert hand['tableAngleDeg'] == pytest.approx(tilt, abs=1.)
