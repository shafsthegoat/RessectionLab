"""The shifted body memo keeps all source owners and publishes isolated overlays."""
import numpy as np
import pytest

from resectionlab import reference_paths, surgical_brain_shift as shift
from resectionlab import surgical_operative_exposure as exposure
from resectionlab import surgical_removal_field as removal
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_occupancy import add_operative_destinations, reuse_operative_destinations
from resectionlab.surgical_rollback_journal import Journal
from resectionlab.surgical_scene import SurgicalScene


class TestShift:
    __test__ = False
    members = {23: [8, 9, 11]}
    member_locations = np.array([23])

    def base(self, cells, labels):
        values = np.where(labels[cells] != 0, cells + 1, 0)
        values[cells == 23] = 9
        return values


@pytest.fixture
def layered(monkeypatch):
    labels = np.zeros((4, 4, 4), np.uint16)
    labels.ravel()[[4, 5, 11, 21]] = 1
    labels.ravel()[[6, 8, 10, 62]] = 2
    labels.ravel()[9] = 3
    regions = [{'id': 1, 'name': 'bone', 'material': 'bone'},
               {'id': 2, 'name': 'tissue', 'material': 'soft_tissue'},
               {'id': 3, 'name': 'target', 'material': 'tumor'}]
    engine = SurgicalEngine(SurgicalScene(labels, np.eye(4), regions, {}, {}))
    engine.state.update(worldClockV2={}, removed=[11], operativeTestPairs=[[4, 20], [5, 20]], softTestPairs=[[10, 23]])
    engine._operative_body_for_cell = {4: 'scalp', 5: 'scalp', 21: 'bone'}
    base = TestShift()
    monkeypatch.setattr(shift, 'active_map', lambda _: base)
    monkeypatch.setattr(shift, 'shifted_raster', lambda e, **_: e.state['softTestPairs'])
    monkeypatch.setattr(exposure, 'moved', lambda e: e.state['operativeTestPairs'])
    return engine


def reference(engine, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'REFERENCE_PATHS', reference_paths.REFERENCE_PATHS | {'shifted-body-overlay'})
        return shift.occupancy(engine)


def same(owner, expected):
    assert owner.moved == expected.moved
    assert list(owner.moved) == list(expected.moved)
    assert owner.memberships == expected.memberships
    assert list(owner.memberships) == list(expected.memberships)
    assert owner.cleared == expected.cleared
    ids = np.arange(len(owner.labels), dtype=np.int64)
    np.testing.assert_array_equal(np.asarray(owner), np.asarray(expected))
    np.testing.assert_array_equal(owner.values_many(ids), expected.values_many(ids))
    np.testing.assert_array_equal(owner.values_many(ids.reshape((8, 8))), expected.values_many(ids.reshape((8, 8))))
    assert owner.material_ids(ids) == expected.material_ids(ids)
    assert removal._cell_owners(owner, ids.tolist(), owner.values_many(ids).tolist()) == removal._cell_owners(expected, ids.tolist(), expected.values_many(ids).tolist())


def test_shifted_overlay_keeps_nonrepresentatives_and_allows_remote_cut_restore(layered, monkeypatch):
    old = shift.occupancy(layered)
    memo = layered._shifted_body_overlay
    assert old.memberships[20] == [4, 5]
    assert old.memberships[23] == [8, 9, 10]
    layered.state['removed'].append(62)
    remote = shift.occupancy(layered)
    assert layered._shifted_body_overlay is memo and remote is not old
    same(remote, reference(layered, monkeypatch))
    assert remote[62] == 0
    layered.state['removed'].pop()
    same(shift.occupancy(layered), reference(layered, monkeypatch))
    assert layered._shifted_body_overlay is memo
    # The base's representative remains source 8. Discarding source 9 must
    # still change the overlay representative and the full membership list.
    layered.state['removed'].append(9)
    there = shift.occupancy(layered)
    assert layered._shifted_body_overlay is not memo and there[23] == 11
    assert there.memberships[23] == [8, 10]
    same(there, reference(layered, monkeypatch))
    layered.state['removed'].pop()
    same(shift.occupancy(layered), old)


def test_a_restored_base_cell_exposure_or_carried_collision_uses_fresh_guard(layered, monkeypatch):
    current = shift.occupancy(layered)
    memo = layered._shifted_body_overlay
    layered.state['removed'].clear()
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        shift.occupancy(layered)
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        reference(layered, monkeypatch)
    layered.state['removed'] = [11]
    layered.state['operativeTestPairs'][0][1] = 21
    with pytest.raises(ValueError, match='^OPERATIVE_DISPLACEMENT_COLLISION$'):
        shift.occupancy(layered)
    with pytest.raises(ValueError, match='^OPERATIVE_DISPLACEMENT_COLLISION$'):
        reference(layered, monkeypatch)
    layered.state['operativeTestPairs'][0][1] = 20
    layered.state['holds']['left'] = {'cells': [6], 'offset': [1, 0, 1]}
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        shift.occupancy(layered)
    layered.state['holds'].clear()
    assert layered._shifted_body_overlay is memo
    same(shift.occupancy(layered), current)


def test_cached_overlay_isolates_forks_rollback_and_public_edits(layered, monkeypatch):
    owner = shift.occupancy(layered)
    memo = layered._shifted_body_overlay
    branch = layered.fork()
    owner.moved[20] = 2
    owner.memberships[20].append(62)
    owner._moved_keys.fill(0)
    owner._moved_owners.fill(0)
    branch.state['removed'].append(62)
    advanced = shift.occupancy(branch)
    assert branch._shifted_body_overlay is memo
    assert not np.shares_memory(advanced._moved_keys, owner._moved_keys)
    same(advanced, reference(branch, monkeypatch))
    checkpoint = Journal(branch)
    checkpoint.before()
    branch.state['softTestPairs'][0][1] = 24
    same(shift.occupancy(branch), reference(branch, monkeypatch))
    assert branch._shifted_body_overlay is not memo
    checkpoint.rollback()
    same(shift.occupancy(branch), advanced)
    # A failed or discarded candidate cannot change its parent or the memo.
    assert layered._shifted_body_overlay is memo
    back = shift.occupancy(layered)
    assert back[62] != 0 and back.memberships[20] == [4, 5]
    same(back, reference(layered, monkeypatch))
    layered._operative_body_for_cell = {4: 'scalp', 5: 'bone', 21: 'bone'}
    with pytest.raises(ValueError, match='^OPERATIVE_DISPLACEMENT_COLLISION$'):
        shift.occupancy(layered)
    layered._operative_body_for_cell[5] = 'scalp'
    layered.by_label = {key: dict(value) for key, value in layered.by_label.items()}
    layered.by_label[3]['material'] = 'bone'
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        shift.occupancy(layered)
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        reference(layered, monkeypatch)


def test_legacy_shifted_occupancy_never_creates_the_overlay_memo(layered, monkeypatch):
    layered.state.pop('worldClockV2')
    same(shift.occupancy(layered), reference(layered, monkeypatch))
    assert not hasattr(layered, '_shifted_body_overlay')


def test_soft_pair_deletion_rechecks_survivors_and_preserves_detached_memberships(layered, monkeypatch):
    layered.state['softTestPairs'].append([6, 24])
    first = shift.occupancy(layered)
    memo = layered._shifted_body_overlay
    branch = layered.fork()
    checkpoint = Journal(branch)
    checkpoint.before()
    branch.state['softTestPairs'].pop()
    branch.state['removed'].append(6)
    changed = shift.occupancy(branch)
    assert branch._shifted_body_overlay.base_sources is memo.base_sources
    same(changed, reference(branch, monkeypatch))
    assert changed.memberships[20] == [4, 5]
    changed.memberships[20].append(62)
    assert changed.material_ids([20]) == [4, 5, 62]
    assert shift.occupancy(branch).memberships[20] == [4, 5]
    assert first.memberships[20] == [4, 5]
    same(shift.occupancy(layered), reference(layered, monkeypatch))

    branch._shifted_body_overlay = memo
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'REFERENCE_PATHS', reference_paths.REFERENCE_PATHS | {'shifted-overlay-soft-removals'})
        rebuilt = shift.occupancy(branch)
        assert branch._shifted_body_overlay.base_sources is not memo.base_sources
    same(rebuilt, reference(branch, monkeypatch))
    checkpoint.rollback()
    same(shift.occupancy(branch), first)


def test_cached_membership_copy_reference_preserves_order_and_mutation(layered, monkeypatch):
    shift.occupancy(layered)
    lazy_owner = shift.occupancy(layered)
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'REFERENCE_PATHS', reference_paths.REFERENCE_PATHS | {'shifted-overlay-copy'})
        eager_owner = shift.occupancy(layered)
    assert type(lazy_owner._overrides[20]) is tuple
    assert type(eager_owner._overrides[20]) is list
    same(lazy_owner, eager_owner)
    lazy_owner.memberships[20].append(62)
    assert lazy_owner.material_ids([20]) == [4, 5, 62]
    assert eager_owner.material_ids([20]) == [4, 5]
    assert shift.occupancy(layered).material_ids([20]) == [4, 5]


def test_soft_pair_deletion_with_joint_target_falls_back(layered, monkeypatch):
    layered.state['softTestPairs'] = [[10, 20]]
    layered._operative_body_for_cell[10] = 'scalp'
    assert shift.occupancy(layered).memberships[20] == [10, 4, 5]
    memo = layered._shifted_body_overlay
    layered.state['softTestPairs'].clear()
    after = shift.occupancy(layered)
    assert layered._shifted_body_overlay.base_sources is not memo.base_sources
    same(after, reference(layered, monkeypatch))
    assert after.memberships[20] == [4, 5]


def test_soft_pair_deletion_rechecks_moved_body_and_occupied_targets(layered, monkeypatch):
    layered.state['softTestPairs'].append([6, 24])
    first = shift.occupancy(layered)
    memo = layered._shifted_body_overlay
    branch = layered.fork()
    branch.state['softTestPairs'].pop()
    branch.state['operativeTestPairs'][0][1] = 21
    with pytest.raises(ValueError, match='^OPERATIVE_DISPLACEMENT_COLLISION$'):
        shift.occupancy(branch)
    with pytest.raises(ValueError, match='^OPERATIVE_DISPLACEMENT_COLLISION$'):
        reference(branch, monkeypatch)
    assert branch._shifted_body_overlay is memo

    branch.state['operativeTestPairs'][0][1] = 19
    changed = shift.occupancy(branch)
    assert branch._shifted_body_overlay.base_sources is not memo.base_sources
    assert changed[19] == 5
    same(changed, reference(branch, monkeypatch))

    branch = layered.fork()
    branch.state['softTestPairs'].pop()
    branch.state['removed'].clear()
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        shift.occupancy(branch)
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        reference(branch, monkeypatch)

    branch = layered.fork()
    branch.state['softTestPairs'].pop()
    branch.by_label = {key: dict(value) for key, value in layered.by_label.items()}
    branch.by_label[3]['material'] = 'bone'
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        shift.occupancy(branch)
    with pytest.raises(ValueError, match='^DISPLACEMENT_COLLISION$'):
        reference(branch, monkeypatch)
    same(shift.occupancy(layered), first)


def test_stock_operative_pair_key_preserves_order_relevant_removals_and_other_laws(monkeypatch):
    from scripts.generated_glioma_walkthrough_case import build_glioma_case

    engine = SurgicalEngine(build_glioma_case()[1])
    engine.state['worldClockV2'] = {}
    bodies = engine.state[exposure.PROPERTY]['bodies']
    bodies['scalp']['angleRad'] = 1.0
    bodies['dura']['angleRad'] = 0.9
    bodies['bone']['translationMm'] = [0., 0., 1.5]
    pairs, cleared = shift._operative_pairs(engine, exposure, set())
    assert cleared == {cell for cell, _ in pairs}
    assert pairs == tuple(exposure.moved(engine)) and pairs
    sources = engine._shifted_operative_pairs[2]
    remote = next(cell for cell in range(engine.scene.labels.size) if cell not in sources)
    engine.state['removed'].append(remote)
    assert shift._operative_pairs(engine, exposure, {remote})[0] is pairs
    branch = engine.fork()
    owner = pairs[0][0]
    branch.state['removed'].append(owner)
    after, cleared = shift._operative_pairs(branch, exposure, {remote, owner})
    assert owner not in cleared
    assert after == tuple(exposure.moved(branch)) and all(cell != owner for cell, _ in after)
    assert shift._operative_pairs(engine, exposure, {remote})[0] is pairs
    branch.state[exposure.PROPERTY]['bodies']['scalp']['angleRad'] = 1.1
    changed, _ = shift._operative_pairs(branch, exposure, {remote, owner})
    assert changed == tuple(exposure.moved(branch)) and changed is not after
    with monkeypatch.context() as patch:
        patch.setattr(exposure, 'moved', lambda _: [(1, 2)])
        assert shift._operative_pairs(engine, exposure, {remote})[0] == [(1, 2)]
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'REFERENCE_PATHS', reference_paths.REFERENCE_PATHS | {'shifted-operative-pairs'})
        assert shift._operative_pairs(engine, exposure, {remote})[0] == list(pairs)


def test_unshifted_overlay_keeps_order_and_isolates_forked_memberships(layered):
    base = layered.scene.labels.ravel()
    pairs = ((4, 20), (5, 20), (21, 22))
    cleared = {4, 5, 21}
    moved, members = {24: 11}, {24: [10]}
    expected_moved, expected_members = moved.copy(), {24: [10]}
    add_operative_destinations(base, cleared, pairs, layered._operative_body_for_cell,
                               expected_moved, expected_members)
    assert reuse_operative_destinations(layered, base, cleared, pairs, moved, members)
    assert list(moved.items()) == list(expected_moved.items())
    assert list(members.items()) == list(expected_members.items())
    assert members[20] == [4, 5]

    fork = layered.fork()
    memo = layered._unshifted_operative_destinations
    moved[20] = 9
    members[20].append(8)
    moved, members = {24: 11}, {24: [10]}
    assert reuse_operative_destinations(fork, base, cleared | {62}, pairs, moved, members)
    assert fork._unshifted_operative_destinations is memo
    assert list(moved.items()) == list(expected_moved.items())
    assert list(members.items()) == list(expected_members.items())


def test_unshifted_overlay_rechecks_cleared_targets_and_declines_shared_claims(layered):
    base = layered.scene.labels.ravel()
    pairs = ((4, 21), (5, 21))
    cleared = {4, 5, 21}
    assert reuse_operative_destinations(layered, base, cleared, pairs, {}, {})
    memo = layered._unshifted_operative_destinations
    fork = layered.fork()
    with pytest.raises(ValueError, match='^OPERATIVE_DISPLACEMENT_COLLISION$'):
        reuse_operative_destinations(fork, base, cleared - {21}, pairs, {}, {})
    assert fork._unshifted_operative_destinations is memo

    moved, members = {21: 22}, {21: [21]}
    assert not reuse_operative_destinations(fork, base, cleared, pairs, moved, members)
    assert moved == {21: 22} and members == {21: [21]}
    with pytest.raises(ValueError, match='^OPERATIVE_DISPLACEMENT_COLLISION$'):
        add_operative_destinations(base, cleared, pairs, fork._operative_body_for_cell, moved, members)
    assert reuse_operative_destinations(layered, base, cleared, pairs, {}, {})
    assert layered._unshifted_operative_destinations is memo


def test_unshifted_overlay_checks_operative_memberships_after_journal_rollback(layered):
    base = layered.scene.labels.ravel()
    pairs = ((4, 21), (5, 21))
    layered._operative_body_for_cell[21] = 'scalp'

    def compose(engine):
        cleared = {4, 5}.union(engine.state['removed'])
        moved, members = {}, {}
        assert reuse_operative_destinations(engine, base, cleared, pairs, moved, members)
        return members[21]

    assert compose(layered) == [21, 4, 5]
    fork = layered.fork()
    checkpoint = Journal(fork)
    checkpoint.before()
    fork.state['removed'].append(21)
    assert compose(fork) == [4, 5]
    checkpoint.rollback()
    assert compose(fork) == compose(layered) == [21, 4, 5]
