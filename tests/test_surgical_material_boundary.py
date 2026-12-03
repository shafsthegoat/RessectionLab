"""Pia-clipped material boundary and the flat CUSA tip in an operative registered coupon.

Generated engineering geometry only: one cortical block whose registered pial
box lies inside the top layer of cell boxes. The checks are oracles for the
declared research laws (one material field for contact, removal and display;
exact conservation; snapshot and opt-in isolation), not tissue validation.
"""
from copy import deepcopy
import json

import numpy as np
import pytest

from resectionlab import surgical_cusa_flat_tip as flat
from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine

from registered_cortex_coupon import LO, HI, registered_cortex

Q = [1., 0., 0., 0.]  # tool +Z points down (-z RAS) onto the coupon top
TOP = 84.2  # pia 0.3 mm below the cell-box top at 84.5
H = .25


@pytest.fixture(scope='module')
def coupon():
    return registered_cortex(TOP)


def op(name, z=None, **extra):
    action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
    if z is not None:
        action['pose'] = {'position': [-8., 60., z], 'quaternion': Q}
    return action


def declared(scene, material=True):
    engine = SurgicalEngine(scene)
    declaration = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1' if material else None}
    result = engine.step(op('configure', removalField=declaration))
    assert result['status'] == 'accepted', result
    for action in (op('exchange', instrument='cusa'), op('place', 86.4)):
        assert engine.step(action)['status'] == 'accepted'
    return engine


def cortex_cells(scene, label):
    return [int(c) for c in np.flatnonzero(scene.labels.ravel() == label)]


def test_initial_material_is_clipped_to_the_rest_pia(coupon):
    scene, label = coupon
    engine = declared(scene)
    record = rf.state(engine)['materialBoundaryV1']
    assert record['law'] == 'pia-clipped-v1' and 'arrays' not in record
    counts = boundary.ledger(engine, cortex_cells(scene, label))
    # The top layer is a partial cell row: its top sub-sample layer (centres 84.375 > 84.2) is outside.
    top = [c for c in cortex_cells(scene, label) if np.unravel_index(c, scene.shape)[2] + scene.affine[2, 3] == HI[2]]
    assert counts['clipped'] >= len(top) and counts['exterior'] == 0
    status, masks, values = boundary.table(engine).info(top)
    assert np.all(masks.sum(axis=1) == 48)
    centres_z = HI[2] - .5 + (np.arange(4) + .5) * H
    # Bit k = (a*4 + b)*4 + c with c along the k (z) axis.
    assert np.array_equal(masks[0], np.tile(centres_z <= TOP, 16))
    # No material sub-sample centre lies outside the rest pia; contact balls end on it.
    q = boundary.table(engine).quantum
    radius = np.where(masks, np.minimum(H / 2, values * q), 0.)
    tops = np.where(masks, np.tile(centres_z, 16) + radius, -np.inf)
    assert tops.max() <= TOP + .05


def test_inactive_tube_clears_the_exterior_box_and_meets_the_pia(coupon):
    scene, _ = coupon
    clipped, unclipped = declared(scene), declared(scene, material=False)
    # 0.05 mm above the pia but 0.25 mm inside the old cell box.
    for engine, contact in ((clipped, False), (unclipped, True)):
        result = engine.step(op('move', TOP + .05))
        assert result['status'] == 'accepted'
        assert bool(result.get('passiveContact')) is contact
    result = clipped.step(op('move', TOP - .05))
    assert 'tip' in result['passiveContact']['parts']


def test_powered_tube_stops_on_the_pia_and_removes_only_ahead_of_its_face(coupon):
    scene, label = coupon
    engine = declared(scene)
    assert engine.view()['slots']['right']['contactGeometry'][0]['radiusMm'] == 1.
    assert engine.step(op('activate'))['status'] == 'accepted'
    settings = {'amplitude': 1., 'aspiration': .5, 'irrigation': 4.}
    result = engine.step({**op('apply', 82.), 'duration': .1, 'parameters': settings})
    face = engine.state['slots']['right']['position'][2]
    assert TOP - 1e-6 <= face <= TOP + .05  # the face stopped on the pia, not on the 84.5 box
    field = rf.state(engine)
    assert field['removedSubSamples'] > 0
    last = engine.__dict__['_removal_field_last']
    frame = last['frame']
    points = frame.to_ras(last['points'])
    depth = face - points[:, 2]
    s, d = flat.zone_depth(engine, 1., .5)
    assert depth.min() >= -1e-9 and depth.max() <= s + d + H
    assert np.hypot(points[:, 0] + 8., points[:, 1] - 60.).max() <= 1. + H / 2
    totals = rf.check_conservation(engine)
    assert set(totals['byLabel']) == {str(label)}
    # Snapshot and restore reproduce the state, including the lazily derived masks.
    saved = json.loads(json.dumps(engine.snapshot()))
    assert SurgicalEngine.restore(scene, saved).state_id == engine.state_id
    view = engine.view()['materialBoundaryV1']
    assert view['rows'] and view['subSamplesPerAxis'] == 4
    edited = {int(c) for c in field['cells']}
    rows = {row[0]: row for row in view['rows']}
    assert edited <= set(rows) and all(rows[c][2] is not None for c in edited)


def test_material_surface_has_one_zero_set_inside_the_pia(coupon):
    scene, _ = coupon
    engine = declared(scene)
    engine.step(op('activate'))
    engine.step({**op('apply', 82.), 'duration': .1, 'parameters': {'amplitude': 1., 'aspiration': .5}})
    surface = boundary.material_surface(engine)
    vertices = surface['verticesRas']
    near = (np.abs(vertices[:, 0] + 8.) < 2.5) & (np.abs(vertices[:, 1] - 60.) < 2.5)
    assert near.any()
    assert vertices[:, 2].max() <= TOP + .05


def test_revision_1_and_absent_declarations_are_unchanged(coupon):
    scene, _ = coupon
    old = SurgicalEngine(scene)
    for action in (op('exchange', instrument='cusa'), op('place', 86.4)):
        old.step(action)
    geometry = old.view()['slots']['right']['contactGeometry']
    assert geometry[1] == {'a': [0., 0., 0.], 'b': [0., 0., 0.], 'radiusMm': 1.5, 'part': 'working'}
    assert 'materialBoundaryV1' not in old.view() and 'cusaTip' not in old.view()['slots']['right']
