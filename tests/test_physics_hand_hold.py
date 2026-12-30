"""Hand tracking under load, independent of the finger and the retained material."""
import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(physics_world.unavailable_reason(), allow_module_level=True)

from test_physics_contact import hands, native, scene_of
from test_physics_grasp import block, coupon, device, goal, grasp, jaws, nozzle


def test_hand_hold_is_an_opt_in_scene_declaration_for_the_whole_catalogue(monkeypatch):
    from types import SimpleNamespace
    from resectionlab.surgical_tools import (NAVIGATION_POINTER, OPERATIVE_TOOLS, navigation_pointer_parameters,
                                            operative_tool_parameters)

    def catalogue():
        def parameters(slot):
            p = {'jawOpeningMm': 2.}
            if slot['instrument'] == 'navigation_pointer':
                return navigation_pointer_parameters(p, 3)
            return operative_tool_parameters(slot['instrument'], p, 3)

        engine = SimpleNamespace(_operative=True, parameters=parameters)
        tools = dict(OPERATIVE_TOOLS, navigation_pointer=NAVIGATION_POINTER)
        return [physics_world._instrument_input(engine, name, tool) for name, tool in tools.items()] + [
            physics_world.bone_punch_input()]

    monkeypatch.delenv('RESECTIONLAB_NATIVE_HAND_HOLD', raising=False)
    old = catalogue()
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', '1')
    assert catalogue() == old
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', '2')
    for before, now in zip(old, catalogue(), strict=True):
        assert now == dict(before, handHoldRevision=2, couplingStiffnessNPerMm=56.,
                           couplingForceCapN=10., interfaceStiffnessNPerMm=2.)
    blade = dict(couplingStiffnessNPerMm=4., couplingForceCapN=20.)
    assert physics_world._hand_hold(blade) == dict(handHoldRevision=2, couplingStiffnessNPerMm=56.,
                                                  interfaceStiffnessNPerMm=4., couplingForceCapN=20.)
    # The blade-only tracking option predates whole-hand tracking. Applying
    # both must not turn the rigid interface into a 56 N/mm contact spring.
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE', '3')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE_HOLD', '1')
    general = catalogue()
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE_HOLD', '2')
    assert catalogue() == general
    blades = [tool for tool in general if 'bladeRevision' in tool]
    assert blades and all(tool['interfaceStiffnessNPerMm'] == 4. for tool in blades)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', '1')
    for tool in catalogue():
        if 'bladeRevision' in tool:
            assert tool['couplingStiffnessNPerMm'] == 56.
            assert 'interfaceStiffnessNPerMm' not in tool
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', '3')
    with pytest.raises(ValueError, match='HAND_HOLD'):
        catalogue()


@pytest.mark.parametrize('revision, suction', [(2, False), (3, False), (3, True)])
def test_hand_tracking_does_not_stiffen_the_grip_on_a_rigid_chip(monkeypatch, revision, suction):
    def pick(hold):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', hold)
        tool = dict(nozzle(), aspirationCapacityMm3PerSecond=1.) if suction else jaws()
        world = block(coupon(physics_world._hand_hold(tool), loose=True),
                      tool=tool['id'], p=[12.5, 12.5, 19. if suction else 18.5])
        world.grasp.set_grip_revision(revision)
        world.attach.set_parameters(dict(separationRevision=2, farSamples=20000))
        cell = int(np.ravel_multi_index((14, 14, 20), (28, 28, 24)))
        world.rigid.make_body_from_cells(7, [cell], {2: 1200.})
        if suction:
            goal(world, 'activate', parameters={'aspiration': .1})
        else:
            goal(world, 'grasp', parameters={'jawOpeningMm': 0.})
        report = grasp(world)
        assert report['holding'] and report['body'] == 7
        return report['stiffnessNPerMm']

    assert pick('1') == pick('2') == (2. if suction else 4.)


def push_against_bone(name):
    def bone(labels, m):
        labels[labels == 1] = 2

    tool = device(name)
    world = native.World(scene_of((24, 24, 12), shape_labels=bone, tools=[tool]),
                         hands(right=(name, (12., 12., 15.))), 40.)
    world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=[0., 0., -5.]))
    for _ in range(80):
        world.tick()
    world.cancel_goal('right', 2)
    for _ in range(20):
        world.tick()
    return world


@pytest.mark.parametrize('name', ['periosteal_elevator', 'dissector'])
def test_a_loaded_reversal_releases_the_lean_in_one_tick(monkeypatch, name):
    for hold, stiffness in [('1', 2.), ('2', 56.)]:
        monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', hold)
        world = push_against_bone(name)
        h = world.hands()[1]
        force = np.linalg.norm(h['contactForceN'])
        assert h['contact'] and 9.99 < force <= 10. + 1e-9
        assert np.linalg.norm(np.subtract(h['position'], h['commandPosition'])) == pytest.approx(force/stiffness)
        for _ in range(40):
            world.tick()
            if hold == '2':
                assert world.hands()[1]['position'] == pytest.approx(h['position'], abs=1e-5)
        h = world.hands()[1]
        start = world.snapshot()

        def reverse():
            goal(world, 'steer', velocityMmPerSecond=[0., 0., 5.], parameters={'releasePush': 1.})
            assert world.hands()[1]['position'][2] - h['position'][2] == pytest.approx(.125)
            return world.digest()

        digest = reverse()
        monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', '1')
        world.restore(start)
        assert reverse() == digest


@pytest.mark.parametrize('solver', [1, 6])
@pytest.mark.parametrize('hold', ['1', '2'])
def test_loaded_forceps_reverse_and_halt_with_the_same_grip(monkeypatch, solver, hold):
    from scripts.native_tick_trace import gauss_audit
    from test_physics_jaw_move import finger, slit

    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_HOLD', hold)
    world = slit(2, solver, ridge=True)
    finger(world, 0.)
    for _ in range(30):
        world.tick()
    assert grasp(world)['holding']
    travel, lag, load = [], [], []
    for tick in range(64):
        if tick in (0, 8):
            world.set_goal(dict(slot='right', kind='steer', velocityMmPerSecond=[0., 0., -5. if tick else 5.],
                                parameters={'releasePush': 1.}))
        if tick == 16:
            world.cancel_goal('right', 300)
        assert not world.tick()['holdEnds']
        h = world.hands()[1]
        report = world.soft.report('brain')
        assert report['converged'] and not report['fallback'] and report['rounds'] <= 24
        audit = gauss_audit(world.soft, 'brain')
        assert not audit['nonpositive'] and not audit['nonfinite']
        assert grasp(world)['holding'] and not world.attach.report()['parted']
        travel.append(h['position'][2])
        lag.append(np.linalg.norm(np.subtract(h['commandPosition'], h['position'])))
        load.append(np.linalg.norm(h['reactionN']))
    assert max(load) > .001
    assert np.diff(travel[:8]).min() > 0. and np.diff(travel[7:16]).max() < 0.
    assert np.ptp(travel[16:]) < .01
    if hold == '2':
        assert max(lag) < .001


def test_hand_roll_declaration_is_separate_from_translational_stiffness(monkeypatch):
    monkeypatch.delenv('RESECTIONLAB_NATIVE_HAND_HOLD', raising=False)
    monkeypatch.delenv('RESECTIONLAB_NATIVE_HAND_ROLL', raising=False)
    assert physics_world._hand_hold({}) == {}
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_ROLL', '1')
    assert physics_world._hand_hold({}) == {}
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_ROLL', '2')
    assert physics_world._hand_hold({}) == {'handRollRevision': 2}
    monkeypatch.setenv('RESECTIONLAB_NATIVE_HAND_ROLL', '3')
    with pytest.raises(ValueError, match='HAND_ROLL'):
        physics_world._hand_hold({})


@pytest.mark.parametrize('slot,sign', [('left', 1), ('right', -1)])
@pytest.mark.parametrize('stiffness', [2., 56.])
@pytest.mark.parametrize('single', [False, True])
def test_roll_off_bone_spends_the_first_tick_turning(slot, sign, stiffness, single):
    from math import atan2, cos, degrees, radians, sin
    from test_physics_contact import pose, sphere

    def drive(stop, revision):
        def labels(l, m):
            l[l == 1] = 0
            if stop:
                l[m:m+20, m:m+20, m:m+10] = 2
        tool = dict(id='probe', toolShape=sphere(1.), couplingForceCapN=20., couplingStiffnessNPerMm=stiffness)
        if revision:
            tool['handRollRevision'] = revision
        scene = scene_of((20, 20, 12), tools=[tool], shape_labels=labels)
        x = 5. if sign > 0 else 15.
        w = native.World(scene, hands(**{slot: ('probe', [x, 10., 10.2])}), 40.)
        result = []
        for i, target in enumerate([5., 10., 11.5, 12.25, 2.25, 1.5, .75, 0.], 1):
            a = radians(sign*target)/2
            params = dict(releasePush=1.)
            if single:
                params.update(poseSampleRevision=2., poseSampleSeq=i, poseSampleAxes=3.)
            w.set_goal(dict(kind='move', slot=slot, speedMmPerSecond=5., angularDegPerSecond=30.,
                            pose=pose([x, 10., 10.2-min(i, 8-i)*.375], [cos(a), -sin(a), 0., 0.]),
                            parameters=params), i)
            w.tick()
            h = w.hands()[int(sign < 0)]
            q = h['quaternion']
            result.append((sign*degrees(2*atan2(-q[1], q[0])), h['contact'], w.contact.hand(slot)['offsetRad']))
        return result

    assert drive(False, None) == drive(False, 2)
    old, new = drive(True, None), drive(True, 2)
    assert old[3][1] and new[3][1]
    assert new[3][2] < 1e-12
    assert new[3][0] - new[4][0] == pytest.approx(.75)
    assert new[-1][0] == pytest.approx(0., abs=1e-6)


@pytest.mark.parametrize('sampled', [False, True])
def test_tracked_retreat_cannot_drop_the_lean_past_a_nearby_target(sampled):
    from test_physics_contact import pose, pushed_and_held

    def release(distance, revision):
        world = pushed_and_held()
        start = world.contact.hand('right')['position'][2]
        params = dict(releasePush=1.)
        if revision:
            params['trackedReturnRevision'] = revision
        if sampled:
            params.update(poseSampleRevision=2., poseSampleAxes=1., poseSampleSeq=1.)
        world.set_goal(dict(kind='move', slot='right', pose=pose((10., 10., start + distance)),
                            speedMmPerSecond=5., parameters=params))
        world.tick()
        hand = world.hands()[1]
        return (hand['position'][2] - start, hand['commandPosition'][2] - start,
                np.linalg.norm(hand['contactForceN']))

    # A 5 mm lean drops instantly on a distant pull in either law.
    assert release(2., 2) == pytest.approx(release(2., None))
    assert release(2., 2)[0] == pytest.approx(.125)
    assert release(.025, None)[0] == pytest.approx(.125)
    assert release(.025, 2) == pytest.approx((.025, .025, 0.), abs=1e-8)
    # A target still .5 mm inside the wall unloads the spring only that
    # far. It must neither move the tip deeper nor retract past the wall.
    assert release(-.5, 2) == pytest.approx((0., -.5, 1.), abs=1e-7)


@pytest.mark.parametrize('sampled', [False, True])
@pytest.mark.parametrize('slot', ['left', 'right'])
@pytest.mark.parametrize('stiffness', [2., 56.])
def test_a_tracked_retreat_from_bone_never_goes_forward_again(slot, sampled, stiffness):
    """The hand asks for ever smaller reaches, as the mapper does under a late pose. One goal at a time, newest wins."""
    from test_physics_contact import pose, sphere

    def retreat(revision):
        def labels(l, m):
            l[l == 1] = 0
            l[m:m+20, m:m+20, m:m+10] = 2
        tool = dict(id='probe', toolShape=sphere(1.), couplingForceCapN=20., couplingStiffnessNPerMm=stiffness)
        x = 5. if slot == 'left' else 15.
        w = native.World(scene_of((20, 20, 12), tools=[tool], shape_labels=labels),
                         hands(**{slot: ('probe', [x, 10., 10.2])}), 40.)
        reach, load = [], []
        for i, asked in enumerate([.375, .75, 1.125, 1.5, .371, .33, .33, .29, .21, .12, .05, 0.], 1):
            params = dict(releasePush=1.)
            if revision:
                params['trackedReturnRevision'] = revision
            if sampled:
                params.update(poseSampleRevision=2., poseSampleSeq=i, poseSampleAxes=1.)
            w.set_goal(dict(kind='move', slot=slot, speedMmPerSecond=15., pose=pose([x, 10., 10.2 - asked]),
                            parameters=params), i)
            w.tick()
            hand = w.contact.hand(slot)
            reach.append(10.2 - hand['position'][2])
            load.append(np.linalg.norm(hand['forceN']))
        return np.array(reach[3:]), np.array(load[3:])

    reach, load = retreat(None)
    assert np.diff(reach).max() > .05               # the whole lean dropped: past the pose, then forward again
    reach, load = retreat(2.)
    assert load[0] > 1. and load[1] < load[0]       # it lets go from the first tick of the reversal
    assert np.diff(reach).max() <= 1e-6 and np.diff(load).max() <= 1e-6
    assert reach[-1] == pytest.approx(0., abs=1e-6) and load[-1] == 0.
