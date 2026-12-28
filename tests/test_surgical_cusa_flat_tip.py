"""Flat-faced CUSA tip law (removal field revision 2, cusaTipRevision 2) on generated coupons.

Synthetic engineering geometry only. The checks are oracles for the declared
research law (no removal without contact, a bounded zone ahead of the face, a
contact stop on the surface, exact conservation, determinism, snapshot and
opt-in isolation), not tissue or device validation.
"""
from copy import deepcopy
import json
import math

import numpy as np
import pytest

from resectionlab import surgical_cusa_flat_tip as flat
from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments

from test_surgical_removal_field import (Q, SETTINGS, block, carved_points, declaration, legacy_episode,
                                         LEGACY_IDS, remaining_masks)

H = .25


def revision_2(**values):
    return {**rf.default_declaration(rf.REVISION_2), **values}


def at(z):
    return np.array([12., 12., z])


def test_revision_2_declaration_is_validated_and_revision_1_is_unchanged():
    merged = rf.validate(revision_2())
    assert merged['revision'] == 2 and merged['cusaTipRevision'] == 2 and merged['fragmentationMarginMm'] == 0.
    assert rf.validate(declaration()) == {**rf.default_declaration(), 'provenance': rf.default_declaration()['provenance']}
    for change in ({'cusaTipRevision': 1}, {'tipOuterDiameterMm': 1.8}, {'tipInnerDiameterMm': 1.}, {'tipInnerDiameterMm': 2.},
                   {'tipStrokeMm': .4}, {'tipStrokeMm': 0.}, {'suctionDrawMm': .6}, {'materialBoundary': 'other'},
                   {'fragmentationMarginMm': .5}, {'unknown': 1}, {'subSamplesPerAxis': 3},
                   {'provenance': {'kind': 'calibrated', 'description': 'no'}}):
        with pytest.raises(ValueError):
            rf.validate(revision_2(**change))
    sources = rf.parameter_sources(rf.REVISION_2)
    assert sources['tipStrokeMm'].startswith('sourced') and sources['tipInnerDiameterMm'].startswith('sourced')
    assert sources['tipOuterDiameterMm'] == sources['suctionDrawMm'] == 'assumed-research'


def test_catalogue_profile_is_appended_and_lies_inside_the_flat_tube():
    assert PROFILE_INDEX['cusa'] == 2 and PROFILE_INDEX['cusa_flat_tip'] == 24
    stock = profile_segments(PROFILE_INDEX['cusa'], 0.)
    assert stock == (((0, 0, -40), (0, 0, 0), .5, 'shaft', 'shaft'), ((0, 0, 0), (0, 0, 0), 1.5, 'working', 'aspiration-lumen'))
    for a, b, radius, _, _ in profile_segments(PROFILE_INDEX['cusa_flat_tip'], 0.):
        # Every capsule point stays behind the face plane and inside the outer radius.
        assert radius <= 1. and max(a[2], b[2]) + radius <= 1e-12


def test_no_removal_without_contact_the_old_probe_removes_zero():
    # removalFieldV1 at 1.8 mm from the face: no raster contact, 16 sub-samples taken.
    old = block(field=declaration())
    probe = at(11.5 - 1.8)
    v4.apply(old, old.touched(probe, probe, 1.5), .1, SETTINGS, position=probe, key='left')
    assert rf.state(old)['removedSubSamples'] == 16
    for settings in (SETTINGS, {**SETTINGS, 'aspiration': 1.}):
        engine = block(field=revision_2())
        events = v4.apply(engine, [], .1, settings, position=probe, key='left', quaternion=Q)
        assert rf.state(engine)['removedSubSamples'] == 0
        assert events[0]['removalFieldV1']['candidateSubSamples'] == 0
    # Material beyond the stroke takes nothing, even inside the suction draw depth.
    engine = block(field=revision_2())
    s, d = flat.zone_depth(engine, 1., 1.)
    for gap in (s + d + 1e-6, s + .05):
        probe = at(11.5 - gap)
        v4.apply(engine, [], .1, {**SETTINGS, 'aspiration': 1.}, position=probe, key='left', quaternion=Q)
        assert rf.state(engine)['removedSubSamples'] == 0
    # Within the stroke it fragments, and suction draws the zone to s + d.
    before = remaining_masks(engine)
    probe = at(11.5 - (s - .05))
    v4.apply(engine, [], .1, {**SETTINGS, 'aspiration': 1.}, position=probe, key='left', quaternion=Q)
    depth = carved_points(engine, before, set(engine.state['removed']))[:, 2] - probe[2]
    assert depth.min() > s - .05 and depth.max() <= s + d + H / 2


def test_contact_stop_meets_the_surface_and_removal_stays_in_the_zone():
    engine = block(field=revision_2())
    with pytest.raises(ValueError, match='REQUIRES_ORIENTATION'):
        v4.contact_limited_pose(engine, at(5.), at(14.))
    pose, touching = flat.contact_limited_pose(engine, at(5.), at(14.), Q)
    assert touching
    # Annulus-to-surface gap sampled around the rim (the surface is the cell face z = 11.5).
    rim = [pose + [math.cos(t), math.sin(t), 0.] for t in np.linspace(0., 2 * math.pi, 64, endpoint=False)]
    assert all(-1e-6 <= 11.5 - point[2] <= .05 for point in rim)
    gap, _ = flat.face_gap(engine, pose, Q)
    assert -1e-6 <= gap <= .05
    before = remaining_masks(engine)
    events = v4.apply(engine, [], .1, SETTINGS, position=pose, key='left', quaternion=Q)
    zone = events[0]['cusaTip']
    points = carved_points(engine, before, set(engine.state['removed']))
    assert len(points)
    depth = points[:, 2] - pose[2]
    lateral = np.hypot(points[:, 0] - 12., points[:, 1] - 12.)
    assert depth.min() >= 0. and depth.max() <= zone['depthMm'] + H
    assert lateral.max() <= zone['radiusMm'] + H / 2
    assert zone['depthMm'] == pytest.approx(.355 * SETTINGS['amplitude'] + .5 * SETTINGS['aspiration'])
    rf.check_conservation(engine)


def run(engine, substeps=20, dt=.1, start=5., settings=SETTINGS):
    slot = engine.state['slots']['left']
    slot['position'] = at(start).tolist()
    for _ in range(substeps):
        previous = np.asarray(slot['position'])
        pose, _ = flat.contact_limited_pose(engine, previous, at(20.), Q)
        v4.apply(engine, [], dt, settings, position=pose, key='left', quaternion=Q)
        slot['position'] = pose.tolist()
    return np.asarray(slot['position'])


def test_tool_advances_only_into_taken_tissue_with_exact_conservation_and_determinism():
    first, second = block(field=revision_2()), block(field=revision_2())
    end = run(first)
    assert np.array_equal(end, run(second))
    assert first.state_id == second.state_id
    totals = rf.check_conservation(first)
    state = first.state[v4.PROPERTY]
    field = rf.state(first)
    assert totals['removedSubSamples'] == field['removedSubSamples'] > 0
    assert state['inputCapacityMm3'] == pytest.approx(
        state['fragmentedSolidMm3'] + state['selectivityCapacityMm3'] + state['unusedCapacityMm3']
        + state['discardedCapacityMm3'] + field['carryMm3'], abs=1e-9)
    # No retained material penetrates the metal at the final pose.
    gap, _ = flat.face_gap(first, end, Q)
    assert gap >= -1e-6
    # The face advanced beyond the original surface only through removed tissue.
    assert end[2] > 11.5 + 1.


def test_fork_and_json_state_round_trip_keep_the_revision_2_state():
    engine = block(field=revision_2())
    run(engine, substeps=6)
    field = rf.state(engine)
    assert all(type(v) is int for words in field['cells'].values() for v in words)
    copy = engine.fork()
    copy.state = json.loads(json.dumps(rf.state_for_export(engine.state)))
    assert copy.state_id == engine.state_id and rf.state(copy)['revision'] == 2
    run(copy, substeps=3, start=float(engine.state['slots']['left']['position'][2]))
    assert copy.state_id != engine.state_id and rf.state(engine) == field
    rf.check_conservation(copy)


def test_untouched_revision_1_field_may_be_upgraded_once_and_edited_fields_refuse():
    engine = block(field=declaration())
    event = rf.configure(engine, revision_2())
    assert event['replacedRevision1'] and rf.state(engine)['revision'] == 2
    assert rf.configure(engine, revision_2())['unchanged']
    with pytest.raises(ValueError, match='ALREADY_CONFIGURED'):
        rf.configure(engine, declaration())
    edited = block(field=declaration())
    probe = at(10.5)
    v4.apply(edited, edited.touched(probe, probe, 1.5), .1, SETTINGS, position=probe, key='left')
    with pytest.raises(ValueError, match='ALREADY_CONFIGURED'):
        rf.configure(edited, revision_2())


def test_legacy_ids_are_unchanged_without_the_declaration():
    ids, _ = legacy_episode()
    assert ids == LEGACY_IDS


def test_non_operative_engine_refuses_the_flat_tip_in_a_step():
    engine = block(field=revision_2())
    before = engine.state_id
    result = engine.step({'slot': 'left', 'operation': 'exchange', 'instrument': 'cusa', 'duration': .1})
    assert result['status'] == 'rejected' and 'REQUIRES_OPERATIVE_CATALOGUE' in result['reason']
    assert engine.state_id == before
