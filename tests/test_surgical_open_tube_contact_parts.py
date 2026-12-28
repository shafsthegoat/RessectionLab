"""The open CUSA tube (cusaTipRevision 3) collides with its metal wall in every contact consumer.

The profile's 'flat-annular-tip' part is a sphere that fills the open bore. The world clock's free-flight
check, the vessel lumen cut, the vessel rod work capsules and the embedded vessel contacts read
``surgical_cusa_flat_tip.contact_parts`` instead, which is the profile list unchanged except for the open
tube, whose working part is the ring of capsules along the metal wall. Generated scenes only.
"""
from types import SimpleNamespace

import numpy as np

from resectionlab import surgical_cusa_flat_tip as flat
from resectionlab import surgical_embedded_vessels as embedded
from resectionlab import surgical_vessel_rods as rods
from resectionlab import surgical_world_clock as world_clock
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_motion import envelopes

from test_surgical_cusa_tip_revision_3 import carve_groove, declaration

AXIS = (-8., 60.)


def tube_around_column(tip):
    """A CUSA held vertically with its face 0.8 mm below the registered pia; a groove 0.55 <= r <= 1.6 mm
    about the axis leaves a tissue column standing in the open bore."""
    from registered_cortex_coupon import registered_cortex
    scene, _ = registered_cortex(84.2)
    engine = SurgicalEngine(scene)

    def op(name, z=None, **extra):
        action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
        if z is not None:
            action['pose'] = {'position': [*AXIS, z], 'quaternion': [1., 0., 0., 0.]}
        return action
    assert engine.step(op('configure', removalField=declaration(tip, materialBoundary='pia-clipped-v1')))['status'] == 'accepted'
    for action in (op('exchange', instrument='cusa'), op('place', 86.4)):
        assert engine.step(action)['status'] == 'accepted'
    carve_groove(engine, AXIS, .55, 1.6, 82.)
    assert engine.step(op('move', 83.4))['status'] == 'accepted'
    slot = engine.state['slots']['right']
    assert slot['position'][2] == 83.4
    return engine, slot


def test_contact_parts_is_the_profile_list_for_every_slot_but_the_open_tube():
    for tip in (2, 3):
        engine, slot = tube_around_column(tip)
        params = engine.parameters(slot)
        profile = envelopes(engine.tools['cusa'], params, slot['position'], slot['quaternion'])
        parts = flat.contact_parts(engine, slot)
        if tip == 2:
            assert len(parts) == len(profile) and all(
                np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1]) and x[2:] == y[2:]
                for x, y in zip(parts, profile))
        else:
            assert [p[3] for p in parts if p[3] != 'working'] == [p[3] for p in profile if p[3] != 'working']
            assert sum(p[3] == 'working' for p in parts) == flat.RING_CAPSULES
            # No working capsule reaches the axis: the bore is open.
            face = np.asarray(slot['position'], float)
            for a, b, radius, _ in (p for p in parts if p[3] == 'working'):
                for point in (np.asarray(a), np.asarray(b)):
                    assert np.hypot(*(point - face)[:2]) - radius >= flat.inner_radius(engine) - .036


def test_tissue_in_the_open_bore_does_not_block_free_flight_but_the_wall_does():
    clear = {}
    for tip in (2, 3):
        engine, _ = tube_around_column(tip)
        clear[tip] = world_clock._others_clear(engine, 'left')
    assert clear == {2: False, 3: True}       # revision 2 keeps its closed-cylinder sphere
    engine, slot = tube_around_column(3)
    slot['position'] = [AXIS[0] + 1., AXIS[1], 83.4]        # posed 1 mm aside: the wall now in retained cortex
    assert not world_clock._others_clear(engine, 'left')


def _rod_rows(engine, x):
    geometry = SimpleNamespace(outer=np.full(len(x), .3))
    return embedded._contacts(engine, geometry, np.asarray(x, float))


def test_a_vessel_in_the_open_bore_registers_no_contact_while_the_wall_does():
    bore = [[*AXIS, 82.6], [*AXIS, 83.8]]                                  # on the axis, through the mouth
    for tip, expect_bore in ((2, True), (3, False)):
        engine, slot = tube_around_column(tip)
        assert bool(_rod_rows(engine, bore)) is expect_bore
        middle = .5 * (flat.inner_radius(engine) + flat.outer_radius(engine))
        wall = [[AXIS[0] + middle, AXIS[1] - 1., 84.], [AXIS[0] + middle, AXIS[1] + 1., 84.]]
        assert _rod_rows(engine, wall)                                    # crossing the metal annulus
        original = rods.allows_tip_contact
        rods.allows_tip_contact = lambda *_: True
        try:
            capsules = list(rods._work_capsules(engine))
        finally:
            rods.allows_tip_contact = original
        on_axis = np.array([*AXIS, 83.6])
        inside = [radius - np.linalg.norm(np.cross(on_axis - a, b - a)) / max(np.linalg.norm(b - a), 1e-12)
                  if np.linalg.norm(b - a) > 0 else radius - np.linalg.norm(on_axis - a)
                  for _, a, b, radius, _ in ((h, np.asarray(a), np.asarray(b), r, f) for h, a, b, r, f in capsules)]
        assert bool(max(inside) > 0) is expect_bore
