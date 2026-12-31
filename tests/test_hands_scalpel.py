"""A direct Hands stroke through the native mailbox on synthetic intact scalp over bone."""
from types import SimpleNamespace

import pytest

from resectionlab import physics_world, surgical_tool_profiles
from resectionlab.physics_episode import NativeEpisodeRunner

pytestmark = pytest.mark.skipif(not physics_world.available(), reason='native physics world not built')


@pytest.mark.parametrize('apply', [False, True], ids=['move', 'apply'])
@pytest.mark.parametrize('fast', [False, True], ids=['default', 'steering-2'])
def test_tracked_scalpel_cuts_under_load_with_either_pedal_state(apply, fast):
    from test_physics_cutting import coupon_scene, hands, native, occupancy, params, pose, scalpel_pose

    # Use the operative profile and its actual coupling instead of the fixture's stiff driver.
    profile = dict(operativeToolProfileV1=surgical_tool_profiles.PROFILE_INDEX['scalpel'], jawOpeningMm=0.)
    engine = SimpleNamespace(_operative=True, parameters=lambda query: profile)
    tool = physics_world._instrument_input(engine, 'scalpel', {'effect': 'incise'})
    scene = coupon_scene(params('scalp'), support=params('bone'), tools=[tool])
    q = scalpel_pose(45.)
    start = hands(right=('scalpel', (2., 5., 3.), q))
    owner = NativeEpisodeRunner('hands-scalpel', real_time=False)
    runner = owner._runner = native.Runner(scene, start, 40., real_time=False)
    runner.step()

    # RAS mm. First draw in air, then press through the z=2 surface and draw 10 mm
    # in the blade plane. Only translation changed since the preceding sample.
    air = [(2. + .25 * i, 3.) for i in range(1, 9)]
    press = [(4., 3. - .25 * i) for i in range(1, 11)]
    draw = [(4. + .25 * i, .5) for i in range(1, 41)]
    sample = dict(poseSampleRevision=2, poseSampleAxes=1, poseSampleMaxAgeMs=120., releasePush=0.)
    if fast:
        sample['steeringRevision'] = 2
    removed = 0
    for seq, (x, z) in enumerate(air + press + draw, 1):
        goal = dict(kind='move', slot='right', pose=pose((x, 5., z), q), apply=apply,
                    speedMmPerSecond=60. if fast else 15., angularDegPerSecond=240. if fast else 30.,
                    parameters=dict(sample, poseSampleSeq=seq))
        sent = owner.post('setGoal', goal=goal)
        runner.step()
        frame = runner.frame()
        outcome, = frame['outcomes']
        assert outcome['inputSeq'] == sent and outcome['status'] == 'accepted'
        assert outcome['operation'] == ('apply' if apply else 'move')
        hand = frame['hands'][1]
        if seq <= len(air):
            assert not hand['contact'] and not hand['removedSubSamples']
        if hand['removedSubSamples']:
            assert hand['cutLaw'] == 'sharpEdge'
            assert outcome['removedByLabel'] == {1: hand['removedSubSamples']}
            removed += hand['removedSubSamples']

    # Read back the material itself. A puncture at the press point cannot pass
    # this check for a continuous opening from x=5 to x=12 mm along the draw.
    world = native.World(scene, start, 40.)
    world.restore(runner.snapshot())
    assert removed > 0 and world.grid.removed_by_label() == {1: removed}
    # Three margin cells, two support cells and two scalp cells in coupon_scene.
    scalp = occupancy(world, scene.shape, (8, 3, 5), (15, 13, 7))
    assert (~scalp[:, :, -1]).any(axis=1).all()
