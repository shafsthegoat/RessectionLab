"""Sub-cell CUSA removal field (removalFieldV1) on small generated grids.

Synthetic engineering geometry only. The checks are oracles for the declared
research law (conservation, determinism, selectivity, reach, contact bounds,
the whole-cell transition and opt-in isolation), not tissue validation.
"""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene

Q = [0., 0., 0., 1.]
R = v4.TIP_RADIUS_MM
SETTINGS = {'radiusMm': 1.5, 'amplitude': 1., 'aspiration': .5, 'irrigation': 4., 'duty': 1.}


def declaration(**values):
    return {'schema': rf.SCHEMA, 'revision': rf.REVISION, **values}


def block(*, field=None, kinds=(('Tumour core', 'tumor'),), split=None, shape=(24, 24, 24), floor=12, extra=None):
    """Tissue fills z >= floor; with ``split`` the second kind fills x >= split."""
    labels = np.zeros(shape, np.uint16)
    labels[:, :, floor:] = 1
    if split is not None:
        labels[split:, :, floor:] = 2
    regions = [{'id': index, 'name': name, 'material': material, 'target': material == 'tumor'}
               for index, (name, material) in enumerate(kinds, 1)]
    properties = {v4.PROPERTY: {'schema': v4.SCHEMA}, **(extra or {})}
    if field is not None:
        properties[rf.PROPERTY] = field
    scene = SurgicalScene(labels, np.eye(4), regions, {'kind': 'generated removal-field coupon; no acquired anatomy'},
                          properties)
    return SurgicalEngine(scene)


def stroke(engine, start, end, seconds, substeps, **settings):
    """Mimic the engine substep: contact-limited pose, then the effect with the previous pose in the slot."""
    slot = engine.state['slots']['left']
    slot['position'] = [float(v) for v in start]
    events = []
    for index in range(1, substeps + 1):
        target = np.asarray(start, float) + (np.asarray(end, float) - np.asarray(start, float)) * index / substeps
        previous = np.asarray(slot['position'])
        p, _ = v4.contact_limited_pose(engine, previous, target)
        cells = engine.touched(p, p, R)
        events.extend(v4.apply(engine, cells, seconds / substeps, {**SETTINGS, **settings}, position=p, key='left'))
        slot['position'] = p.tolist()
    return events


def remaining_masks(engine):
    field = rf.state(engine)
    count = field['declaration']['subSamplesPerAxis'] ** 3
    return {int(name): rf._unpack(words, count) for name, words in field['cells'].items()}


def carved_points(engine, before, after_removed):
    """Scaled centres of every sub-sample taken since ``before`` (masks and removed list)."""
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    now = remaining_masks(engine)
    points = []
    for cell in set(before) | set(now) | set(after_removed):
        old = before.get(cell, np.ones(frame.count, bool))
        new = now.get(cell, np.zeros(frame.count, bool) if cell in after_removed else np.ones(frame.count, bool))
        taken = old & ~new
        if taken.any():
            points.append(frame.samples([cell])[0][taken])
    return np.concatenate(points) if points else np.empty((0, 3))


def ledger(engine):
    state = engine.state[v4.PROPERTY]
    field = rf.state(engine)
    assert state['inputCapacityMm3'] == pytest.approx(
        state['fragmentedSolidMm3'] + state['selectivityCapacityMm3'] + state['unusedCapacityMm3'] +
        state['discardedCapacityMm3'] + field['carryMm3'], abs=1e-9)
    assert state['fragmentedSolidMm3'] + state['sparedFailedMm3'] == pytest.approx(
        state['aspiratedSolidMm3'] + state['debrisLeftMm3'], abs=1e-9)
    assert not state['progressMm3']
    return rf.check_conservation(engine)


def legacy_episode():
    """A V4 coupon episode without the field (its ids are captured from HEAD before removalFieldV1)."""
    labels = np.zeros((20, 20, 20), np.uint16)
    labels[:, :, 10:] = 1
    labels[12:, :, 10:] = 2
    labels[9, 9, 14] = 3
    regions = [{'id': 1, 'name': 'Tumour core', 'material': 'tumor', 'target': True},
               {'id': 2, 'name': 'White matter', 'material': 'soft_tissue', 'target': False},
               {'id': 3, 'name': 'Vein', 'material': 'vessel', 'target': False}]
    scene = SurgicalScene(labels, np.eye(4), regions, {'kind': 'generated'}, {v4.PROPERTY: {'schema': v4.SCHEMA}})
    engine = SurgicalEngine(scene)
    actions = [{'slot': 'left', 'operation': 'exchange', 'instrument': 'cusa', 'duration': .1},
               {'slot': 'left', 'operation': 'activate', 'duration': .1},
               {'slot': 'left', 'operation': 'apply', 'duration': 1., 'pose': {'position': [11., 9.5, 13.], 'quaternion': Q},
                'parameters': {'amplitude': 1., 'irrigation': 4.}},
               {'slot': 'left', 'operation': 'apply', 'duration': 2., 'pose': {'position': [11., 9.5, 13.], 'quaternion': Q}}]
    return [engine.step(action)['stateId'] for action in actions], engine


# Captured from HEAD 6ed42088 (before removalFieldV1) with that commit's source tree.
LEGACY_IDS = ['sha256:81de94c89a2064aca0bc0c9a0d43c3bde3725c2841d44c9e0226795409eb1edb',
              'sha256:ebe04b0e62c7a3ec42446f3c0bc8d1610c9819c9a48fb9d392041009d7a6107c',
              'sha256:dd3f92fe498c54066291384df94ae8903d2af8f1bdbbab1b4108d631a6abad12',
              'sha256:b874697a7c73b3f37aed25969428b00f5ef66d0670803e76c4e3b75873d1f89b']


def test_declaration_is_validated():
    assert rf.validate(declaration())['subSamplesPerAxis'] == 4
    for change in ({'schema': 'other'}, {'revision': 2}, {'unknown': 1}, {'subSamplesPerAxis': 3},
                   {'subSamplesPerAxis': 4.}, {'fragmentationMarginMm': .2}, {'fragmentationMarginMm': 2.5},
                   {'fragmentationMarginMm': float('nan')},
                   {'provenance': {'kind': 'calibrated', 'description': 'no'}}):
        with pytest.raises(ValueError):
            rf.validate({**declaration(), **change})
    # Two sub-samples per axis need a margin beyond the 0.43 mm half sub-cube diagonal.
    assert rf.validate(declaration(subSamplesPerAxis=2, fragmentationMarginMm=.45))
    with pytest.raises(ValueError, match='REQUIRES_CUSA_V4'):
        scene = SurgicalScene(np.ones((4, 4, 4), np.uint16), np.eye(4),
                              [{'id': 1, 'name': 'Tumour core', 'material': 'tumor'}], {'kind': 'generated'},
                              {rf.PROPERTY: declaration()})
        SurgicalEngine(scene)


def test_absent_declaration_keeps_legacy_ids_and_state():
    ids, engine = legacy_episode()
    assert rf.PROPERTY not in engine.state[v4.PROPERTY]
    assert not any(key.startswith('removalField') for key in engine.metrics())
    assert rf.PROPERTY not in v4.descriptor(engine)
    assert ids == LEGACY_IDS


def test_scene_declaration_enables_the_field_in_state():
    engine = block(field=declaration())
    field = rf.state(engine)
    assert field['declaration'] == rf.validate(declaration())
    assert field['cells'] == {} and field['removedSubSamples'] == 0
    exported = engine.snapshot()['checkpoint']['state']
    assert json.loads(json.dumps(exported)) == engine.state


def test_rate_law_maps_v4_capacity_onto_sub_samples_exactly():
    engine = block(field=declaration())
    contact = [12., 12., 10.]  # the sphere touches the z = 11.5 face
    eligible = int(rf.plan(engine, contact, contact).eligible.sum())
    stroke(engine, contact, contact, .02, 1)
    field = rf.state(engine)
    capacity = Fraction.from_float(40. * 1. * 1. * .02)
    cost = Fraction(1, 64)  # tumour core: one sub-sample of a 1 mm3 cell at relative rate 1
    assert eligible > capacity // cost  # capacity-limited: 0.8 mm3 of capacity pays 51 of 92
    assert field['removedSubSamples'] == capacity // cost
    assert Fraction(*field['carryExact']) == capacity - (capacity // cost) * cost
    # The carry pays first at the next substep; with no tissue in reach it becomes unused.
    stroke(engine, [12., 12., 2.], [12., 12., 2.], .05, 1)
    assert field['carryExact'] == [0, 1]
    ledger(engine)


def test_conservation_determinism_and_monotone_removal():
    def run():
        engine = block(field=declaration(), kinds=(('Tumour core', 'tumor'), ('White matter', 'soft_tissue')), split=12)
        history = []
        for start, end in (([12., 12., 4.], [12., 12., 16.]), ([10., 12., 9.], [15., 12., 13.]),
                           ([13., 10., 9.], [13., 14., 15.])):
            before, removed = remaining_masks(engine), set(engine.state['removed'])
            stroke(engine, start, end, 2., 20)
            after = remaining_masks(engine)
            for cell, mask in after.items():
                assert not (mask & ~before.get(cell, np.ones_like(mask))).any()  # only ever loses sub-samples
            assert removed <= set(engine.state['removed'])
            history.append(engine.state_id)
            ledger(engine)
        return engine, history
    first, ids = run()
    second, again = run()
    assert ids == again and first.state == second.state
    assert rf.state(first)['removedSubSamples'] > 64 and first.state['removed']
    by_label = rf.state(first)['removedByLabel']
    assert set(by_label) == {'1', '2'}


def test_state_ids_agree_across_processes():
    code = ('import sys; sys.path.insert(0, %r); import test_surgical_removal_field as t; '
            'e = t.block(field=t.declaration()); t.stroke(e, [12., 12., 4.], [12., 12., 15.], 2., 16); '
            'print(e.state_id)') % str(Path(__file__).parent)
    env = {**os.environ, 'PYTHONHASHSEED': '7'}
    outputs = {subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True,
                              env={**env, 'PYTHONHASHSEED': seed}).stdout.strip() for seed in ('1', '2')}
    engine = block(field=declaration())
    stroke(engine, [12., 12., 4.], [12., 12., 15.], 2., 16)
    assert outputs == {engine.state_id}


def test_selectivity_follows_v4_kinds_and_spares_vessels():
    engine = block(field=declaration(), kinds=(('White matter', 'soft_tissue'), ('Vein', 'vessel')), split=12)
    stroke(engine, [12., 12., 10.], [12., 12., 10.], .05, 1, amplitude=.2)  # below the sparing amplitude
    field = rf.state(engine)
    labels = engine.scene.labels.ravel()
    assert field['removedByLabel'] and set(field['removedByLabel']) == {'1'}
    assert all(labels[int(cell)] == 1 for cell in field['cells'])
    # White matter: relative rate 0.3, so a sub-sample costs (1/64)/0.3 of the capacity.
    capacity = Fraction.from_float(40. * .2 * .05)
    cost = Fraction(1, 64) / Fraction.from_float(.3)
    assert field['removedSubSamples'] == int(capacity // cost)
    assert not engine.state[v4.PROPERTY]['sparedDoseExact']
    stroke(engine, [12., 12., 10.], [12., 12., 10.], .5, 5, amplitude=1.)
    assert engine.state[v4.PROPERTY]['sparedDoseExact']  # vessel contact takes the V4 dwell dose
    assert set(rf.state(engine)['removedByLabel']) == {'1'}
    ledger(engine)


def test_nothing_is_taken_outside_the_swept_tip_plus_margin():
    engine = block(field=declaration())
    margin = rf.state(engine)['declaration']['fragmentationMarginMm']
    frame = rf._frame(engine, 4)
    for start, end in (([12., 12., 5.], [12., 12., 14.]), ([8., 12., 11.], [16., 13., 12.])):
        before = remaining_masks(engine)
        slot = engine.state['slots']['left']
        slot['position'] = list(start)
        for index in range(1, 25):
            target = np.asarray(start) + (np.asarray(end) - np.asarray(start)) * index / 24
            previous = np.asarray(slot['position'])
            p, _ = v4.contact_limited_pose(engine, previous, target)
            masks, removed = remaining_masks(engine), set(engine.state['removed'])
            v4.apply(engine, engine.touched(p, p, R), 2. / 24, SETTINGS, position=p, key='left')
            taken = carved_points(engine, masks, set(engine.state['removed']) - removed)
            limit = (R + margin) ** 2
            a, b = frame.scaled_point(previous), frame.scaled_point(p)
            assert (rf.segment_distance_squared(taken, a, b) <= limit).all()
            slot['position'] = p.tolist()
        assert remaining_masks(engine) != before


def test_contact_stops_at_the_true_wall():
    engine = block(field=declaration())
    # Untouched tissue: the tip stops with its sphere on the cell-box face at z = 11.5.
    p, contacts = v4.contact_limited_pose(engine, np.array([12., 12., 3.]), np.array([12., 12., 14.]))
    assert contacts and abs((11.5 - p[2]) - R) < 1e-6
    # Carve a pocket, then approach along the axis: no gap, no penetration beyond half a sub-sample.
    stroke(engine, [12., 12., 3.], [12., 12., 16.], 3., 30)
    margin = rf.state(engine)['declaration']['fragmentationMarginMm']
    frame = rf._frame(engine, 4)
    for direction in ([0., 0., 1.], [1., 0., .3], [0., 1., .5], [-1., .4, .2]):
        d = np.asarray(direction) / np.linalg.norm(direction)
        start = np.asarray(engine.state['slots']['left']['position'])
        stop, contacts = v4.contact_limited_pose(engine, start, start + 8 * d)
        if not contacts:
            continue
        # Distance from the stopped centre to the remaining sub-cube union equals the radius.
        sources = [int(c) for c in contacts]
        nearest = math.inf
        for cell in sources:
            mask = remaining_masks(engine).get(cell, np.ones(64, bool))
            centres = frame.samples([cell])[0][mask]
            nearest = min(nearest, float(rf.box_distance_squared(centres, frame.scaled_point(stop), frame.half).min()))
        assert abs(math.sqrt(nearest) - R) < 1e-6
        # Against the analytic carved wall (tip-plus-margin capsules of the strokes) the error
        # is at most half a sub-cube diagonal.
        assert math.sqrt(nearest) >= R - 1e-6
    assert margin > .5 * math.sqrt(3) / 4


def test_a_cell_enters_removed_exactly_when_its_last_sub_sample_goes():
    labels = np.zeros((16, 16, 16), np.uint16)
    labels[8, 8, 8] = 1
    scene = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'Tumour core', 'material': 'tumor', 'target': True}],
                          {'kind': 'generated'}, {v4.PROPERTY: {'schema': v4.SCHEMA}, rf.PROPERTY: declaration()})
    engine = SurgicalEngine(scene)
    cell = int(np.ravel_multi_index((8, 8, 8), labels.shape))
    tip = [8., 8., 8. - .5 - R]
    seen = []
    for _ in range(400):
        stroke(engine, tip, tip, .002, 1, amplitude=.05)
        field = rf.state(engine)
        present = str(cell) in field['cells']
        seen.append(present)
        if cell in engine.state['removed']:
            break
        assert present or field['removedSubSamples'] == 0
        tip = np.asarray(engine.state['slots']['left']['position'])
        p, _ = v4.contact_limited_pose(engine, tip, np.array([8., 8., 8.]))
        tip = p.tolist()
    assert engine.state['removed'] == [cell]
    field = rf.state(engine)
    assert str(cell) not in field['cells'] and field['emptied'] == [cell] and field['removedSubSamples'] == 64
    assert any(seen)
    ledger(engine)


def test_reconcile_counts_sub_samples_of_cells_removed_whole_elsewhere():
    engine = block(field=declaration())
    stroke(engine, [12., 12., 4.], [12., 12., 12.], 1., 10)
    field = rf.state(engine)
    victim = int(sorted(field['cells'], key=int)[0])
    left = int(remaining_masks(engine)[victim].sum())
    engine.state['removed'] = sorted(set(engine.state['removed']) | {victim})
    engine._occupancy_cache = None
    v4.reconcile_removed(engine)
    assert field['reconciledSubSamples'] == left and field['reconciledCells'] == 1
    ledger(engine)


def test_refine_contacts_for_any_capsule_never_adds_contacts():
    engine = block(field=declaration())
    stroke(engine, [12., 12., 4.], [12., 12., 14.], 3., 30)
    field = rf.state(engine)
    assert field['cells']
    for a, b, radius in (([12., 12., 9.], [12., 12., 10.5], .5), ([12., 12., 6.], [12., 12., 11.], 1.),
                         ([10., 12., 10.], [14., 12., 10.], 1.5)):
        raw = engine.touched(np.asarray(a), np.asarray(b), radius)
        refined = rf.refine_contacts(engine, a, b, radius, raw)
        assert set(refined) <= set(raw)
        frame = rf._frame(engine, 4)
        for cell in set(raw) - set(refined):
            centres = frame.samples([cell])[0][remaining_masks(engine)[cell]]
            assert (rf.segment_box_distance_squared(centres, frame.scaled_point(a), frame.scaled_point(b),
                                                    frame.half) > radius * radius).all()
    # The shaft of radius 0.5 down the carved axis touches no partly taken cell.
    assert rf.refine_contacts(engine, [12., 12., 4.], [12., 12., 10.5], .5,
                              engine.touched(np.array([12., 12., 4.]), np.array([12., 12., 10.5]), .5)) == []


def episode_actions():
    pose = lambda z: {'position': [12., 12., float(z)], 'quaternion': Q}  # noqa: E731
    return [{'slot': 'left', 'operation': 'exchange', 'instrument': 'cusa', 'duration': .1},
            {'slot': 'left', 'operation': 'activate', 'duration': .1},
            {'slot': 'left', 'operation': 'apply', 'duration': 1., 'pose': pose(10.),
             'parameters': {'amplitude': 1., 'irrigation': 4.}},
            {'slot': 'left', 'operation': 'apply', 'duration': 1., 'pose': pose(10.)},
            {'slot': 'left', 'operation': 'apply', 'duration': .5, 'pose': pose(11.)}]


def test_snapshot_restore_clone_fork_and_replay():
    engine = block(field=declaration())
    ids = [engine.step(action)['stateId'] for action in episode_actions()]
    assert rf.state(engine)['removedSubSamples'] > 0
    record = engine.snapshot()
    restored = SurgicalEngine.restore(engine.scene, record)
    assert restored.state_id == engine.state_id and restored.state == engine.state
    replay = block(field=declaration())
    assert [replay.step(action)['stateId'] for action in episode_actions()] == ids
    twin = engine.clone()
    fork = engine.clone()
    extra = {'slot': 'left', 'operation': 'apply', 'duration': .5, 'pose': {'position': [12., 12., 11.], 'quaternion': Q}}
    assert twin.step(extra)['stateId'] == fork.step(extra)['stateId']
    assert engine.state_id == ids[-1] and fork.state_id != ids[-1]
    view = engine.view(include_history=False)
    assert view[v4.PROPERTY][rf.PROPERTY]['cells'] == rf.state(engine)['cells']


def test_metrics_report_fractional_volume_additively():
    engine = block(field=declaration())
    stroke(engine, [12., 12., 4.], [12., 12., 12.], 1., 10)
    metrics = engine.metrics()
    field = rf.state(engine)
    assert metrics['removalFieldV1RemovedMm3'] == field['removedSubSamples'] / 64
    assert metrics['removalFieldV1PartialRemovedMm3'] + len(field['emptied']) == pytest.approx(
        metrics['removalFieldV1RemovedMm3'])
    assert metrics['removedByLabelMm3'].get('Tumour core', 0.) == len(engine.state['removed'])


def test_wall_surface_matches_the_collision_field():
    engine = block(field=declaration())
    stroke(engine, [12., 12., 4.], [12., 12., 15.], 3., 30)
    stroke(engine, [9., 12., 9.], [15., 12., 13.], 3., 30)
    wall = rf.wall_surface(engine)
    distance = np.abs(wall['collisionSignedMm'])
    assert len(wall['faces']) > 100
    assert np.percentile(distance, 95) <= .1 and distance.max() <= .5 * math.sqrt(3) / 4 + 1e-9
    assert set(np.unique(wall['label']).tolist()) <= {1}
    exported = rf.export(engine)
    assert exported['subSamplesPerAxis'] == 4 and len(exported['cells']) == len(rf.state(engine)['cells'])
    assert all(row[1] == row[0] for row in exported['cells'])  # no displacement in this coupon


def test_any_instrument_capsule_meets_a_partly_taken_cell_only_at_its_remaining_tissue():
    """The engine hook: ``touched``/``touched_many`` (every instrument body, shaft and object capsule, not only
    the CUSA tip) see a partly taken cell through its remaining sub-cubes; the raster cell box would hit it."""
    engine = block(field=declaration())
    for action in episode_actions():
        engine.step(action)
    masks = remaining_masks(engine)
    frame = rf._frame(engine, rf.state(engine)['declaration']['subSamplesPerAxis'])
    cell, mask = next((c, m) for c, m in sorted(masks.items()) if 0 < m.sum() < m.size)
    centres = frame.samples([cell])[0]  # identity affine, unit spacing: scaled voxel coordinates are RAS
    taken, left = centres[np.flatnonzero(~mask)[0]], centres[np.flatnonzero(mask)[0]]
    radius = .05  # Well inside one sub-cube (half side 0.125 mm): only that sub-cube can be within reach.
    owner = engine.occupancy()
    assert cell in set(owner.material_ids(engine.cells(taken, taken, radius)))  # The whole-cell raster answer.
    assert cell not in set(engine.touched(taken, taken, radius))
    assert cell in set(engine.touched(left, left, radius))
    shaft = (taken - [0., 0., 6.], taken)  # A shaft reaching down into the carved space ends at the taken sub-cube.
    many = engine.touched_many([(shaft[0], shaft[1], radius), (left, left, radius)])
    assert cell not in set(many[0]) and cell in set(many[1])


def test_engine_hook_refines_every_capsule_and_configures_by_action():
    engine = block(field=declaration())
    for action in episode_actions():
        engine.step(action)
    advance = engine.step({'slot': 'left', 'operation': 'apply', 'duration': 1.,
                           'pose': {'position': [12., 12., 13.], 'quaternion': Q}})
    assert advance['status'] == 'accepted'
    plain = block()
    actions = [{'slot': 'left', 'operation': 'configure', 'removalField': declaration()}, *episode_actions()]
    ids = [plain.step(action)['stateId'] for action in actions]
    assert rf.enabled(plain) and rf.state(plain)['removedSubSamples'] > 0
    replay = block()
    assert [replay.step(action)['stateId'] for action in actions] == ids
    assert block().step({'slot': 'left', 'operation': 'apply', 'removalField': declaration(),
                         'duration': .1})['status'] == 'rejected'
