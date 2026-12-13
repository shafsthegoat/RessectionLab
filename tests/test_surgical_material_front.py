"""pia-clipped-v2: the carve front as a quantised signed distance (generated coupon oracles only).

A flat CUSA tip plunges into a flat and a tilted registered pia. The cut wall
{phi_uncut_lin = 0, phi_pia_lin > 0} must follow the analytic carved solids
(cylinder r <= Ro, front plane at the depth each substep reached), the pial
surface the analytic plane, the retained bits the sign of phi_uncut, and the
integer ledger must stay exact. Engineering geometry, not tissue validation.
"""
import json

import numpy as np
import pytest

from resectionlab import surgical_cusa_flat_tip as flat
from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine

from registered_cortex_coupon import registered_cortex

Q = [1., 0., 0., 0.]  # tool +Z points down (-z RAS)
AXIS = flat.axis_of(Q)


def plunge(scene, law, steps, *, amplitude=1., top):
    engine = SurgicalEngine(scene)
    declaration = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': law}
    for action in ({'operation': 'configure', 'removalField': declaration}, {'operation': 'exchange', 'instrument': 'cusa'},
                   {'operation': 'place', 'pose': {'position': [-8., 60., 86.4], 'quaternion': Q}},
                   {'operation': 'activate'}):
        assert engine.step({'slot': 'right', 'duration': .22, **action})['status'] == 'accepted'
    fronts = []
    record = boundary.record_front

    def recorded(engine_, sweep, rows, columns, reached):
        fronts.append((np.asarray(sweep.start, float).copy(), sweep.front['radius'], reached))
        return record(engine_, sweep, rows, columns, reached)
    boundary.record_front = recorded
    try:
        position = np.array([-8., 60., top + .6])
        for _ in range(steps):
            position, _ = flat.contact_limited_pose(engine, position, position + .05 * AXIS, Q)
            v4.apply(engine, [], .025, {'amplitude': amplitude, 'aspiration': .5, 'irrigation': 0.},
                     position=position, key='right', quaternion=Q)
    finally:
        boundary.record_front = record
    return engine, fronts


def union_distance(points, fronts):
    best = np.full(len(points), np.inf)
    for position, radius, reached in fronts:
        d = points - position
        z = d @ AXIS
        r = np.linalg.norm(d - z[:, None] * AXIS, axis=1)
        signed = (np.sqrt(np.maximum(r - radius, 0.) ** 2 + np.maximum(z - reached, 0.) ** 2)
                  + np.minimum(np.maximum(r - radius, z - reached), 0.))
        best = np.minimum(best, signed)
    return best


@pytest.mark.parametrize('top, slope', [(84.2, 0.), (83.9, .15)])
def test_wall_and_pia_follow_the_analytic_surfaces(top, slope):
    scene, label = registered_cortex(top, slope=slope)
    engine, fronts = plunge(scene, boundary.LAW_2, 30, top=top)
    field = rf.state(engine)
    assert field['removedSubSamples'] > 200 and fronts
    totals = rf.check_conservation(engine)  # exact ledger and the sign invariant
    assert totals['frontCells'] > 0 and set(totals['byLabel']) == {str(label)}
    surfaces = boundary.material_surfaces(engine)
    wall = np.abs(union_distance(surfaces['wall']['verticesRas'], fronts))
    assert np.percentile(wall, 95) <= .03 and wall.max() <= .05
    pia = surfaces['pia']['verticesRas']
    distance = np.abs(pia[:, 2] - top - slope * (pia[:, 0] + 8.)) / np.hypot(1., slope)
    near = (np.abs(pia[:, 0] + 8.) < 2.8) & (np.abs(pia[:, 1] - 60.) < 2.8) & (distance < .5)
    assert near.any() and np.percentile(distance[near], 95) <= .005
    # The snapshot encodes the front (these substeps bypass the action log), and
    # the view carries phi_uncut beside phi_pia.
    checkpoint = engine.snapshot()['checkpoint']['state']
    words = checkpoint['cusaV4'][rf.PROPERTY][boundary.UNCUT]
    assert json.loads(json.dumps(words)) == field[boundary.UNCUT]
    view = engine.view()['materialBoundaryV1']
    assert view['schema'] == boundary.VIEW_SCHEMA_2 and view['materialBoundary'] == boundary.LAW_2
    stored = {row[0]: row[4] for row in view['rows'] if row[4] is not None}
    assert set(map(int, field[boundary.UNCUT])) <= set(stored)


def test_budget_limited_fronts_keep_the_sign_invariant():
    scene, _ = registered_cortex(84.2)
    engine, fronts = plunge(scene, boundary.LAW_2, 12, amplitude=.2, top=84.2)
    assert any(reached < .6 for _, _, reached in fronts)  # partial layers occurred
    assert boundary.check_front(engine) > 0
    # Tamper: a retained material sub-sample with a non-positive phi_uncut is refused.
    field = rf.state(engine)
    name = next(iter(field['cells']))
    frame = rf._frame(engine, 4)
    retained = np.flatnonzero(rf._masks(frame, field['cells'], [int(name)])[0]
                              & boundary.initial_masks(engine, [int(name)])[0])
    values = boundary.uncut_values(field, [int(name)], frame.count)[0].copy()
    values[retained[0]] = 0
    field[boundary.UNCUT][name] = boundary._uncut_words(values)
    with pytest.raises(AssertionError, match='FRONT_SIGN'):
        boundary.check_front(engine)


def test_v1_declarations_are_unchanged():
    scene, _ = registered_cortex(84.2)
    engine, fronts = plunge(scene, boundary.LAW, 6, top=84.2)
    assert not fronts and boundary.UNCUT not in rf.state(engine)
    view = engine.view()['materialBoundaryV1']
    assert view['schema'] == boundary.VIEW_SCHEMA and all(len(row) == 4 for row in view['rows'])
    assert boundary.table(engine).clamp == boundary.table(engine).h / 2.


def test_recorded_v2_cut_restores_exactly():
    scene, _ = registered_cortex(84.2)
    engine, _ = plunge(scene, boundary.LAW_2, 0, top=84.2)
    result = engine.step({'slot': 'right', 'operation': 'apply', 'duration': .1,
                          'pose': {'position': [-8., 60., 82.], 'quaternion': Q},
                          'parameters': {'amplitude': 1., 'aspiration': .5, 'irrigation': 4.}})
    assert result['status'] in ('accepted', 'partial') and rf.state(engine)[boundary.UNCUT]
    saved = json.loads(json.dumps(engine.snapshot()))
    assert SurgicalEngine.restore(scene, saved).state_id == engine.state_id
