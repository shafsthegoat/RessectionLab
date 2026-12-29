"""Hand control for the projection change, generated fixture only."""
import math

import pytest

from test_physics_contact import hands, native, scene_of, sphere


@pytest.mark.parametrize('projection', [4, 5])
@pytest.mark.parametrize('stiffness', [2., 56.])
def test_overloaded_resting_probe_keeps_the_recovery_bound(projection, stiffness):
    """With the hand still, excess tissue load allows passive recovery only."""
    tool = dict(id='probe', toolShape=sphere(1.), couplingForceCapN=10.,
                couplingStiffnessNPerMm=stiffness)
    scene = scene_of((8, 8, 8), tools=[tool], young=22.5e6)
    start = hands(right=('probe', [4., 4., 7.5]))
    w = native.World(scene, start, 80.)
    w.soft.set_parameters({'workers': 2})
    w.contact.set_parameters({'autoRegion': False, 'projectionRevision': projection})
    w.soft.declare('brain', (4., 4., 4.), (5., 5., 5.))
    w.soft.set_dirichlet('brain', 1, (4., 4., 4.), (5., 5., 5.), (0., 0., 0.))
    w.tick()
    assert math.hypot(*w.contact.hand('right')['softForceN']) > 10.
    state = w.snapshot()
    clone = native.World(scene, start, 80.)
    clone.restore(state)
    clone.soft.set_parameters({'workers': 2})
    assert clone.contact.parameters()['projectionRevision'] == projection
    for world in (w, clone):
        world.tick()
        h = world.contact.hand('right')
        assert 0. < h['movedMm'] <= world.contact.parameters()['recoveryMmPerS'] / 80. + 1e-9
        assert h['limited']
        assert math.hypot(*h['forceN']) <= 10. + 1e-9
        assert math.dist(world.hands()[1]['commandPosition'],
                         [x + dx for x, dx in zip(h['position'], h['offsetMm'])]) < 1e-9
    assert w.snapshot() == clone.snapshot()
