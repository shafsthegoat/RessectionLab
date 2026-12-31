"""Hands tool placement through the native Sandbox mailbox on a generated scalp coupon."""
from types import SimpleNamespace

import pytest

from resectionlab import physics_world
from resectionlab.physics_episode import NativeEpisodeRunner, _Publication

pytestmark = pytest.mark.skipif(not physics_world.available(), reason='native physics world not built')


@pytest.mark.parametrize('mounted', [None, 'blade', 'scalpel'])
def test_hands_equips_and_repositions_an_inactive_instrument_in_free_space(mounted):
    from test_physics_cutting import blade, coupon_scene, hands, params, pose, scalpel_entry

    scene = coupon_scene(params('scalp'), tools=[blade(), scalpel_entry()])
    geometry = SimpleNamespace(shape=scene.shape, labels=scene.labels, affine=scene.affine,
                               regions=[{'id': 1, 'name': 'scalp'}, {'id': 2, 'name': 'bone'}])
    start = hands(left=('blade', (-12., 5., 6.)), right=(mounted, (10., 5., 6.)) if mounted else None)
    # Step the native clock directly. Keep the production goal validation, snapshot
    # clearance check and mailbox without starting a sidecar or loading a case.
    owner = NativeEpisodeRunner('hands-placement', real_time=False)
    runner = owner._runner = physics_world.module().Runner(scene, start, 40., real_time=False)
    owner._publication = _Publication(owner, SimpleNamespace(scene=geometry), runner, None, None, None,
                                      None, 0, 40., scene, start)
    runner.step()

    def send(kind, **fields):
        owner.post('setGoal', goal=dict(kind=kind, slot='right', **fields))
        assert not owner._pymail
        for _ in range(3):
            runner.step()
            frame = runner.frame()
            left, right = frame['hands']
            assert left['position'] == start['left']['position'] and left['instrument'] == 'blade' and left['inserted']
            assert not right['active'] and not right['contact'] and not right['removedSubSamples']
            if frame['goalEvents']:
                event, = frame['goalEvents']
                assert event['kind'] == kind and event['status'] == 'done'
                return right
        pytest.fail(f'{kind} did not finish')

    right = runner.frame()['hands'][1]
    for destination in (pose((8., 5., 6.)), pose((12., 5., 6.))):
        if right['inserted']:
            before = right['position']
            right = send('withdraw', distanceMm=0.)
            assert not right['inserted'] and right['position'] == before
        if right['instrument'] != 'scalpel':
            right = send('exchange', instrument='scalpel')
            assert right['instrument'] == 'scalpel' and not right['inserted']
        right = send('place', pose=destination)
        assert right['inserted'] and right['instrument'] == 'scalpel'
        assert right['position'] == destination['position'] and right['quaternion'] == destination['quaternion']

    send('withdraw', distanceMm=0.)
    for point, obstacle in [((12., 5., 1.), 'scalp'), (start['left']['position'], 'left instrument')]:
        seq = owner.post('setGoal', goal=dict(kind='place', slot='right', pose=pose(point)))
        number, status, refusal, _ = owner._pymail.popleft()
        assert (number, status) == (seq, 'refuse')
        assert refusal['reason'].startswith('PLACE_OCCUPIED: ') and obstacle in refusal['reason']
        runner.step()
        assert not runner.frame()['hands'][1]['inserted']
