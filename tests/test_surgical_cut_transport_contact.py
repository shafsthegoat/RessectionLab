"""Source-identified cut contact on generated, subvoxel motion."""
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from fractions import Fraction

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_cusa_v4 as cusa
from resectionlab import surgical_removal_field as removal
from resectionlab import surgical_tissue_mechanics_v3 as mechanics
from resectionlab import surgical_world_clock as clock
from resectionlab import surgical_world_state as world
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_rollback_journal import Journal
from resectionlab.surgical_scene import SurgicalScene


@pytest.fixture
def coupon(monkeypatch):
    labels = np.zeros((10, 10, 10), dtype=np.uint16)
    labels[4, 4, 4] = 1
    source = 444
    scene = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'Tumour', 'material': 'tumor', 'target': True}],
                          {}, {cusa.PROPERTY: {'schema': cusa.SCHEMA}, removal.PROPERTY: removal.default_declaration()})
    engine = SurgicalEngine(scene)
    field = removal.state(engine)
    field['cells'][str(source)] = [0, 1 << 31]
    field['removedSubSamples'] = 63
    field['removedByLabel'] = {'1': 63}
    # Use a deterministic evaluator to isolate the capsule/ledger behavior
    # from the mechanics solver and the phase of the world clock.
    engine.state[mechanics.FIELD] = {'declaration': {'cutBoundaryRevision': 1}}
    engine.state['testCutOffsetMm'] = .35

    class Evaluator:
        owner_ids = np.array([source])

        def __init__(self, offset, known, folded):
            self.offset = offset
            self.known = known
            self.folded = folded
            self.motion_bound_mm = abs(offset) + float(folded)

        def points_ras(self, owners, points_index):
            points = points_index + [self.offset, 0., 0.]
            if self.folded:
                points[:, 0] = 8. - points_index[:, 0]
            return points, np.full(len(owners), self.known)

    monkeypatch.setattr(mechanics, 'cut_transport', lambda e: Evaluator(
        e.state['testCutOffsetMm'], not e.state.get('testCutUnknown'), e.state.get('testCutFolded', False)))
    return engine, source


def test_capsule_finds_material_outside_its_raster_and_clears_the_old_probe(coupon):
    engine, source = coupon
    old = np.array([4.375, 4.375, 4.375])
    into_motion = old + [.35, 0., 0.]
    radius = .04
    assert source not in engine.occupancy().material_ids(engine.cells(into_motion, into_motion, radius))
    assert engine.touched(old, old, radius) == []
    assert engine.touched(into_motion, into_motion, radius) == [source]
    assert engine.touched(into_motion - [0., 0., 1.], into_motion + [0., 0., 1.], radius) == [source]
    assert engine.touched_many([(old, old, radius), (into_motion, into_motion, radius)]) == ([], [source])
    engine.state[mechanics.FIELD]['declaration'].clear()
    assert source in engine.touched(old, old, radius)
    assert engine.touched(into_motion, into_motion, radius) == []


def test_unknown_owner_and_protected_source_keep_raster_guard(coupon):
    engine, source = coupon
    old = np.array([4.375, 4.375, 4.375])
    engine.state['testCutUnknown'] = True
    assert engine.touched(old, old, .04) == [source]
    assert engine.touched(old + [.35, 0., 0.], old + [.35, 0., 0.], .04) == []
    engine.state['testCutUnknown'] = False
    engine._protected_ids = frozenset({source})
    assert engine.touched(old, old, .04) == [source]


def test_recut_uses_moved_support_and_rollback_restores_the_old_bit(coupon):
    engine, source = coupon
    tip = np.array([6.53, 4.375, 4.375])
    field = removal.state(engine)
    frame = removal._frame(engine, 4)
    transport = mechanics.cut_transport(engine)
    owners, box_owners, _, bits = next(removal._retained_boxes(
        transport, frame, field, np.array([source]), with_sample_ids=True))
    assert owners.tolist() == box_owners.tolist() == [source]
    assert bits.tolist() == [63]
    branch = engine.fork()
    checkpoint = Journal(branch)
    checkpoint.before()
    sweep = removal.plan(branch, tip, tip)
    assert sweep.cells == {source}
    emptied, *_ = removal.carve(branch, sweep, Fraction(1), unlimited=True)
    assert emptied == [source]
    assert removal.state(branch)['removedSubSamples'] == 64
    np.testing.assert_allclose(branch._removal_field_last['points'], [[4.725, 4.375, 4.375]], atol=1e-12, rtol=0)
    checkpoint.rollback()
    assert branch.state_id == engine.state_id
    assert removal.state(branch)['cells'][str(source)] == [0, 1 << 31]
    branch.state['testCutOffsetMm'] = 0.
    assert not removal.plan(branch, tip, tip).cells
    assert removal.plan(engine, tip, tip).cells == {source}


def test_first_cut_uses_the_same_source_frame(coupon):
    engine, source = coupon
    field = removal.state(engine)
    field['cells'].clear()
    field['removedSubSamples'] = 0
    field['removedByLabel'].clear()
    tip = np.array([6.53, 4.375, 4.375])
    swing = removal.plan(engine, tip, tip)
    assert swing.cells == {source}
    assert swing.eligible[0, -1]
    engine.state[mechanics.FIELD]['declaration'].clear()
    assert removal.plan(engine, tip, tip).cells == set()


def test_recut_preserves_guard_from_the_old_carrier(coupon):
    engine, source = coupon
    engine.state['testCutOffsetMm'] = -.35
    engine._protected_ids = frozenset({source})
    tip = np.array([6.2, 4.375, 4.375])
    swing = removal.plan(engine, tip, tip)
    assert swing.cells == set()
    assert swing.raster_protected == {source}
    before = engine.state_id
    with pytest.raises(ValueError, match='PROTECTED_STRUCTURE'):
        cusa.apply(engine, [], .1, {'amplitude': 1., 'aspiration': .5, 'irrigation': 4., 'duty': 1.},
                   position=tip)
    assert engine.state_id == before


def test_inverted_owner_cannot_carve_and_keeps_an_unresolved_contact(coupon):
    engine, source = coupon
    engine.state['testCutFolded'] = True
    old = np.array([4.375, 4.375, 4.375])
    assert engine.touched(old, old, .04) == [source]
    assert removal.plan(engine, old, old).cells == set()
    field = removal.state(engine)
    batches = removal._retained_boxes(mechanics.cut_transport(engine), removal._frame(engine, 4),
                                      field, np.array([source]), with_invalid_ids=True)
    admitted, owners, boxes, invalid = next(batches)
    assert not (admitted.size or owners.size or boxes.size)
    assert invalid.tolist() == [source]


def test_retained_box_orientation_uses_source_affine_handedness():
    rest = (removal._CORNERS + 1) * .125
    reflected = rest * [-1., 1., 1.]
    collapsed = rest * [0., 1., 1.]
    det = .25 ** 3
    assert removal._valid_box_orientation(np.array([rest, reflected, collapsed]), det).tolist() == [True, False, False]
    assert removal._valid_box_orientation(np.array([rest, reflected, collapsed]), -det).tolist() == [False, True, False]


def test_tetrahedra_keep_interior_contacts_and_exclude_empty_corners():
    tetrahedra = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]])
    inside = np.array([.2, .2, .2])
    assert removal._tetrahedron_contact(inside, inside, tetrahedra, 0.).tolist() == [True]
    outside = np.array([.8, .8, .8])
    assert removal._tetrahedron_contact(outside, outside, tetrahedra, .01).tolist() == [False]
    assert removal._tetrahedron_contact(outside, inside, tetrahedra, 0.).tolist() == [True]


def test_cut_owner_patch_follows_read_only_scopes(coupon, monkeypatch):
    engine, source = coupon
    engine.state[clock.FIELD] = {}
    old = np.array([4.375, 4.375, 4.375])
    moved = old + [.35, 0., 0.]
    queries = [(old, old, .04), (moved, moved, .04)]
    calls = []
    lookup = mechanics.cut_transport

    def counted(e):
        calls.append(e.state)
        return lookup(e)

    monkeypatch.setattr(mechanics, 'cut_transport', counted)
    with world.unchanged_world(engine):
        assert engine.touched_many(queries) == ([], [source])
        assert len(calls) == 1
        fork = engine.fork()
        fork.state['testCutOffsetMm'] = 0.
        with world.unchanged_world(fork):
            assert fork.touched_many(queries) == ([source], [])
        assert len(calls) == 2
        assert engine.touched_many(queries) == ([], [source])
        assert len(calls) == 2
        world.release(engine)
        engine.state['testCutOffsetMm'] = 0.
        assert engine.touched_many(queries) == ([source], [])
        assert len(calls) == 4
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'cut-owner-patch'}))
    with world.unchanged_world(engine):
        assert engine.touched_many(queries) == ([source], [])
        assert len(calls) == 6


def test_cusa_pose_reuses_only_exact_retained_owner_covers(coupon, monkeypatch):
    engine, source = coupon
    engine.state[clock.FIELD] = {}
    start, end = np.array([2.5, 4.375, 4.375]), np.array([4., 4.375, 4.375])
    covers = []
    retained_boxes = removal._retained_boxes

    def record(transport, frame, field, sources, **options):
        covers.append(tuple(sources))
        return retained_boxes(transport, frame, field, sources, **options)

    monkeypatch.setattr(removal, '_retained_boxes', record)
    selector = 'cusa-prepared-pose'
    active = reference_paths.REFERENCE_PATHS - {selector, world.PIN, 'cusa-contacts', 'cut-owner-patch'}
    with monkeypatch.context() as reference:
        reference.setattr(reference_paths, 'REFERENCE_PATHS', active | {selector})
        expected_pose, expected_contacts = cusa.contact_limited_pose(engine.fork(), start, end)
    expected_covers = set(covers)
    assert len(covers) > 30
    covers.clear()
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)
    before = engine.state_id
    pose, contacts = cusa.contact_limited_pose(engine, start, end)
    assert pose.tobytes() == expected_pose.tobytes()
    assert contacts == expected_contacts == [source]
    assert set(covers) == expected_covers == {(source,)}
    assert len(covers) == 1
    assert engine.state_id == before

    # Custom contact hooks still see each separate query.
    covers.clear()
    touched = engine.touched
    monkeypatch.setattr(engine, 'touched', lambda *args: touched(*args))
    assert cusa.contact_limited_pose(engine, start, end)[0].tobytes() == expected_pose.tobytes()
    assert len(covers) > 30


def test_cusa_pose_boxes_are_local_to_one_pinned_state(coupon, monkeypatch):
    engine, _ = coupon
    engine.state[clock.FIELD] = {}
    selector = 'cusa-prepared-pose'
    active = reference_paths.REFERENCE_PATHS - {world.PIN, selector}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)
    assert removal._pose_boxes(engine) is None
    with removal.prepared_pose_query(engine):
        assert removal._pose_boxes(engine) == {}
        assert removal._pose_boxes(engine.fork()) is None
        with ThreadPoolExecutor(max_workers=1) as worker:
            assert worker.submit(removal._pose_boxes, engine).result() is None
        with monkeypatch.context() as reference:
            reference.setattr(reference_paths, 'REFERENCE_PATHS', active | {selector})
            assert removal._pose_boxes(engine) is None
        assert removal._pose_boxes(engine) == {}
        world.release(engine)
        assert removal._pose_boxes(engine) is None
    assert removal._pose_boxes(engine) is None
    with removal.prepared_pose_query(engine):
        assert removal._pose_boxes(engine) == {}
        engine.state = dict(engine.state)
        assert removal._pose_boxes(engine) is None


def test_prepared_boxes_keep_orientation_results_with_their_frame(coupon):
    engine, source = coupon
    frame = removal._frame(engine, 4)
    mirrored = copy(frame)
    mirrored.rest_tetra_det = -frame.rest_tetra_det
    transport = mechanics.cut_transport(engine)
    sources = np.array([source])
    field = removal.state(engine)
    tip = np.array([4.725, 4.375, 4.375])
    prepared = {}
    assert removal._transport_contacts(transport, frame, field, sources, tip, tip, .04,
                                       prepared=prepared) == ({source}, {source})
    assert removal._transport_contacts(transport, mirrored, field, sources, tip, tip, .04,
                                       prepared=prepared) == ({source}, set())
    assert len(prepared) == 2
