"""Frazier aperture acquisition against the pia-clipped material (``suctionAcquisitionMaterial``).

Generated engineering geometry only: the registered cortical coupon whose pia
lies 0.5 mm inside the top layer of 1 mm cell boxes. The checks are oracles for
the declared research law (acquisition tests the same material as contact and
the drawn wall; opt-in isolation), not tissue validation.
"""
import numpy as np
import pytest

from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_suction_traction as suction
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_suction_acquisition import material_enabled, purchase

from registered_cortex_coupon import HI, registered_cortex

PIA = 84.  # the drawn wall; the cell-box top is HI + 0.5 = 84.5
DOWN = [1., 0., 0., 0.]  # tool +Z points down (-z RAS) onto the coupon top
XY = (-8., 60.)


@pytest.fixture(scope='module')
def coupon():
    scene, _ = registered_cortex(PIA)
    properties = {**scene.properties, suction.PROPERTY: {'schema': suction.SCHEMA, 'acquisitionRevision': 1}}
    return SurgicalScene(scene.labels, scene.affine, scene.regions, scene.source, properties)


def engine_with(scene, **declared):
    engine = SurgicalEngine(scene)
    declaration = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1', **declared}
    assert engine.step({'slot': 'right', 'operation': 'configure', 'duration': .1,
                        'removalField': declaration})['status'] == 'accepted'
    assert engine.step({'slot': 'right', 'operation': 'exchange', 'instrument': suction.INSTRUMENT,
                        'duration': .1})['status'] == 'accepted'
    return engine


def mouth_at(z):
    """Slot position whose stock Frazier aperture plane lies at RAS height z (tool +Z down)."""
    from resectionlab.surgical_tool_profiles import frazier_suction_mouth
    return [XY[0], XY[1], z + frazier_suction_mouth().end[2]]


def test_declaration_requires_the_material_boundary():
    with pytest.raises(ValueError, match='suctionAcquisitionMaterial'):
        rf.validate({**rf.default_declaration(rf.REVISION_2), 'suctionAcquisitionMaterial': 'material-boundary-v1'})
    with pytest.raises(ValueError):
        rf.validate({**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1',
                     'suctionAcquisitionMaterial': 'raw'})


def test_a_half_millimetre_gap_to_the_drawn_wall_creates_no_hold(coupon):
    original = engine_with(coupon)
    revised = engine_with(coupon, suctionAcquisitionMaterial='material-boundary-v1')
    assert not material_enabled(rf.state(original)) and material_enabled(rf.state(revised))
    gap = mouth_at(PIA + .5)  # the aperture rests on the old 1 mm cell-box top, 0.5 mm above the pia
    slot = revised.state['slots']['right']
    assert suction.acquisition_enabled(revised, slot)
    # The original law tests raw cell boxes: it grips across the gap (the defect).
    held, _ = purchase(original, gap, DOWN, slot=original.state['slots']['right'])
    assert held
    # The revised law tests the pia-clipped material: nothing within the aperture, no hold.
    assert purchase(revised, gap, DOWN, slot=slot) == ([], None)
    for clearance in (.05, .25, .5):
        assert not purchase(revised, mouth_at(PIA + clearance), DOWN, slot=slot)[0]


def test_seated_on_the_drawn_wall_the_revised_law_grips_with_a_sub_sample_footprint(coupon):
    revised = engine_with(coupon, suctionAcquisitionMaterial='material-boundary-v1')
    slot = revised.state['slots']['right']
    held, footprint = purchase(revised, mouth_at(PIA), DOWN, slot=slot)
    assert held and footprint['bore'] and footprint['rim']
    top = HI[2]
    # Every footprint bit is a material sub-sample (inside the pia) of a top-layer cell.
    from resectionlab import surgical_material_boundary as boundary
    for role in ('bore', 'rim'):
        for cell, bits in footprint[role].items():
            assert np.unravel_index(int(cell), coupon.shape)[2] + coupon.affine[2, 3] == top
            assert bits and boundary.initial_masks(revised, [int(cell)])[0][bits].all()


def test_suction_apply_creates_no_hold_across_the_gap(coupon):
    for declared, expected in (({}, True), ({'suctionAcquisitionMaterial': 'material-boundary-v1'}, False)):
        engine = engine_with(coupon, **declared)
        slot = engine.state['slots']['right']
        slot['position'], slot['quaternion'] = mouth_at(PIA + .5), DOWN
        slot['parameters'] = {**slot['parameters'], 'aspiration': .2}
        events = suction.apply(engine, 'right', 'apply', [], np.asarray(slot['position']), np.asarray(DOWN), .1)
        created = any(event['kind'] == 'suction_hold_created' for event in events)
        assert created is expected and ('right' in engine.state['holds']) is expected
