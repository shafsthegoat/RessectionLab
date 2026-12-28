"""An aperture command is independent of translational and angular motion."""
import pytest
from test_physics_grasp import block, coupon, jaws, CENTRE

@pytest.mark.parametrize('declared', [False, True])
def test_stationary_jaw_motion_without_a_powered_stroke(declared):
    world = block(coupon(jaws()), p=CENTRE + [0, 0, 5])
    h = world.hands()[1]
    assert h['jawOpeningMm'] == 2.
    request = dict(kind='move', slot='right', pose={k: h[k] for k in ('position', 'quaternion')},
                   speedMmPerSecond=5., parameters=dict(jawOpeningMm=1.5))
    if declared:
        request['parameters']['jawMotionRevision'] = 1.
    world.set_goal(request, 7)
    checkpoint = world.snapshot()

    def tick():
        first = world.tick()['outcomes'][0]
        assert first['inputSeq'] == 7
        after = world.hands()[1]
        assert after['position'] == h['position'] and after['quaternion'] == h['quaternion']
        assert not after['active'] and after['removedSubSamples'] == 0 and after['holding'] is None
        assert after['jawOpeningMm'] == (1.5 if declared else 2.)
        assert first['reasonCode'] == (None if declared else 'TARGET_ALREADY_REACHED')
        world.tick()
        assert not world.hands()[1]['goal']
        return world.digest()

    digest = tick()
    world.restore(checkpoint)
    assert tick() == digest


def jaw_move(world, opening):
    h = world.hands()[1]
    world.set_goal(dict(kind='move', slot='right',
                        pose=dict(position=h['commandPosition'], quaternion=h['commandQuaternion']),
                        parameters=dict(jawMotionRevision=1., jawOpeningMm=opening)))
    return world.tick()


def test_no_jaws():
    from test_physics_contact import bone_world
    world, _ = bone_world()
    before = world.hands()[1]
    out = jaw_move(world, 1.)['outcomes'][0]
    assert out['status'] == 'refused' and out['reasonCode'] == 'TOOL_HAS_NO_JAWS'
    after = world.hands()[1]
    assert after['position'] == before['position'] and not after['active']
    assert 'jawOpeningMm' not in after['parameters']


def test_loaded_jaws_press_then_let_go():
    from test_physics_grasp import ridge, close, grasp
    from test_physics_contact import move
    world = ridge(2., clamp=1.)
    world.grasp.set_grip_revision(3)
    close(world)
    p = world.hands()[1]['position']
    move(world, 'right', [*p[:2], p[2]+.3], 5.)
    for _ in range(4):
        world.tick()
    assert grasp(world)['holding'] and any(grasp(world)['reactionN'])
    jaw_move(world, 0.)
    assert grasp(world)['holding'] and world.hands()[1]['jawOpeningMm'] > 0.
    released = jaw_move(world, 6.)
    assert not grasp(world)['holding']
    assert any(e['reason'] == 'JAWS_OPENED' for e in released['holdEnds'])
