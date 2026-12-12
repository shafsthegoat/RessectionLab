"""Persistence revision 1 of the revision-4 Hex8 patch (opt-in ``persistenceRevision: 1``).

Generated scene only (tests.test_surgical_suction_traction.scene). Region A is the tissue under the
suction grip at (14, 14); the dissector carries the load centroid to x = 3 and back, so a moving box
leaves A and returns. The fixed box (``recentre: false``) is the control.
"""
import json

import numpy as np
import pytest
from scipy.linalg import expm

from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_suction_traction import engage, pose, pull, scene
from tests.test_surgical_tissue_mechanics_v4 import _run, declare4

Q = [0., 0., 0., 1.]
LAW = hex4._LAW


def move(x, y=14.):
    return {'slot': 'right', 'operation': 'move', 'duration': .05,
            'pose': {'position': [float(x), float(y), 6.], 'quaternion': Q}}


def region_a(engine):
    shape = engine.scene.shape
    return np.array([np.linalg.norm(engine.state['deformation'].get(
        str(int(np.ravel_multi_index((i, j, k), shape))), [0., 0., 0.]))
        for i in range(12, 17) for j in range(12, 17) for k in range(8, 12)])


def released_then_carried(recentre=True, hold_seconds=4., **options):
    """Grip, pull and hold A, release and withdraw, then a dissector from x = 11 to 3 (one tick each)."""
    engine = SurgicalEngine(scene())
    assert declare4(engine, half_width=4., recentre=recentre, **options)['status'] == 'accepted'
    _run(engine, engage())
    _run(engine, [pull(6.1, .2), {'slot': 'left', 'operation': 'inspect', 'duration': hold_seconds}])
    _run(engine, [{'slot': 'left', 'operation': 'deactivate', 'duration': .1},
                  {'slot': 'left', 'operation': 'withdraw', 'duration': .1, 'pose': pose([14, 14, 1])},
                  {'slot': 'right', 'operation': 'exchange', 'instrument': 'dissector', 'duration': .1},
                  {'slot': 'right', 'operation': 'place', 'duration': .1,
                   'pose': {'position': [11., 14., 3.], 'quaternion': Q}},
                  {'slot': 'right', 'operation': 'move', 'duration': .2,
                   'pose': {'position': [11., 14., 6.], 'quaternion': Q}}])
    _run(engine, [move(x) for x in np.arange(10., 2.9, -1.)])
    return engine


def carried_back(engine):
    _run(engine, [move(x) for x in np.arange(4., 11.1, 1.)])
    return engine


# --------------------------------------------------------------------------- declaration


def test_persistence_is_opt_in_and_validated():
    engine = SurgicalEngine(scene())
    before = engine.state_id
    for value in (2, True, 1.):
        result = declare4(engine, persistenceRevision=value)
        assert result['reasonCode'] == 'INVALID_TISSUE_PERSISTENCE_REVISION' and engine.state_id == before
    assert declare4(engine)['status'] == 'accepted'
    assert 'persistence' not in engine.state[hex4.FIELD]
    engine = SurgicalEngine(scene())
    assert declare4(engine, persistenceRevision=1)['status'] == 'accepted'
    store = engine.state[hex4.FIELD]['persistence']
    assert store['revision'] == 1 and store['floorMm'] == 1e-6 and not store['buckets']
    # Free-recovery retardation rates of the two declared branches (1/s): about 0.5 s and 30 s.
    fast, slow = store['freeRecoveryRatesPerSecond']
    assert -2.1 < fast < -1.9 and -.04 < slow < -.03


# Captured at 1bc76835 (before persistence and fracture revisions existed).
RECORDED_IDS = {
    'leave-return': 'sha256:d851f7d7885637a34168bc99493fa5c7636362d41417c0afee44ddab7cd14c49',
    'whole-cell-division': 'sha256:b6a75643993f3daeb7bab021158edd927bfdae89df3cdbf1b97378c9a330862d',
}


def test_absent_keys_reproduce_the_recorded_revision4_state_ids():
    engine = SurgicalEngine(scene())
    declare4(engine, half_width=4.)
    _run(engine, engage())
    _run(engine, [pull(6.1, .2), {'slot': 'left', 'operation': 'inspect', 'duration': 1.}])
    _run(engine, [{'slot': 'left', 'operation': 'deactivate', 'duration': .1},
                  {'slot': 'left', 'operation': 'withdraw', 'duration': .1, 'pose': pose([14, 14, 1])},
                  {'slot': 'right', 'operation': 'exchange', 'instrument': 'dissector', 'duration': .1},
                  {'slot': 'right', 'operation': 'place', 'duration': .1,
                   'pose': {'position': [11., 14., 3.], 'quaternion': Q}},
                  {'slot': 'right', 'operation': 'move', 'duration': .2,
                   'pose': {'position': [11., 14., 6.], 'quaternion': Q}}])
    _run(engine, [move(x) for x in (8., 5., 3., 6., 9., 11.)])
    assert engine.state_id == RECORDED_IDS['leave-return']
    engine = SurgicalEngine(scene())
    declare4(engine, half_width=4.)
    shape = engine.scene.shape
    engine.state['removed'] = sorted(set(engine.state['removed']) | {
        int(np.ravel_multi_index((12, j, k), shape)) for j in range(20) for k in range(8, 16)})
    _run(engine, engage())
    _run(engine, [pull(6.1, .2)])
    assert engine.state_id == RECORDED_IDS['whole-cell-division']


# --------------------------------------------------------------------------- leave and return


def test_leave_and_return_keeps_region_a_relaxing_like_the_fixed_box():
    control = carried_back(released_then_carried(recentre=False))
    revision4 = released_then_carried()
    persistent = released_then_carried(persistenceRevision=1)
    # Away: revision 4 snapped A to rest; persistence keeps it deformed (A is wholly outside the box).
    assert region_a(revision4).max() == 0.
    away = persistent.state[hex4.FIELD]
    assert away['originIndex'][0] == 0 and away['persistence']['dormantElements'] > 0
    assert abs(region_a(persistent).max() / region_a(released_then_carried(recentre=False)).max() - 1.) < .15
    carried_back(revision4)
    carried_back(persistent)
    reference = region_a(control).max()
    assert region_a(revision4).max() < 1e-3 * reference           # the defect this revision removes
    assert abs(region_a(persistent).max() / reference - 1.) < .10
    # The branch memories (what the re-entered solve starts from) agree more closely.
    z = lambda e: max(np.abs(np.asarray(v[1:])).max() for v in e.state[hex4.FIELD]['history'].values())
    assert abs(z(persistent) / z(control) - 1.) < .05
    tick = persistent.state[hex4.FIELD]['lastTick']['persistence']
    assert tick['dormantElements'] == persistent.state[hex4.FIELD]['persistence']['dormantElements']
    assert sum(len(b) for b in persistent.state[hex4.FIELD]['persistence']['buckets'].values()) == tick['dormantElements']


def held_and_carried(recentre=True, **options):
    """Suction keeps holding A while the dissector travels along y = 18 from x = 17 to 3 and back."""
    engine = SurgicalEngine(scene())
    declare4(engine, half_width=4., recentre=recentre, **options)
    _run(engine, engage())
    _run(engine, [pull(6.1, .2), {'slot': 'left', 'operation': 'inspect', 'duration': 1.},
                  {'slot': 'right', 'operation': 'exchange', 'instrument': 'dissector', 'duration': .1},
                  {'slot': 'right', 'operation': 'place', 'duration': .1,
                   'pose': {'position': [17., 18., 3.], 'quaternion': Q}},
                  {'slot': 'right', 'operation': 'move', 'duration': .2,
                   'pose': {'position': [17., 18., 6.], 'quaternion': Q}}])
    away = []
    for x in np.arange(16., 2.9, -1.):
        _run(engine, [move(x, 18.)])
        away.append(engine.state[hex4.FIELD]['lastTick']['recentre'])
    _run(engine, [move(x, 18.) for x in np.arange(4., 17.1, 1.)])
    return engine, away


def region_c(engine):
    shape = engine.scene.shape
    return np.array([np.linalg.norm(engine.state['deformation'].get(
        str(int(np.ravel_multi_index((i, j, k), shape))), [0., 0., 0.]))
        for i in (16, 17) for j in range(12, 17) for k in range(8, 12)])


def test_leave_and_return_with_a_retained_hold_in_a():
    control, _ = held_and_carried(recentre=False)
    persistent, away = held_and_carried(persistenceRevision=1)
    # The box moves toward the far tool only as far as the hold allows, then stops.
    assert 'recentred-toward-hold' in away and away[-1] == 'blocked-by-hold'
    assert 'left' in persistent.state['holds']
    state = persistent.state[hex4.FIELD]
    # Region C (x = 16-17) left the box and came back; it matches the fixed box on return.
    assert state['persistence']['left'] > 0 and state['persistence']['entered'] > 0
    ratio = region_c(persistent) / np.maximum(region_c(control), 1e-12)
    assert abs(region_c(persistent).max() / region_c(control).max() - 1.) < .10
    assert np.median(ratio) == pytest.approx(1., abs=.10)
    hold = state['lastTick']['holds']['left']['magnitudeN']
    assert hold == pytest.approx(control.state[hex4.FIELD]['lastTick']['holds']['left']['magnitudeN'], rel=.05)


# --------------------------------------------------------------------------- the dormant law


def _free_recovery_matrix(law):
    r = np.array([a for a, _ in law['prony']]); tau = np.array([t for _, t in law['prony']])
    return (np.outer(np.ones(len(r)), r) / (1. + r.sum()) - np.eye(len(r))) / tau[:, None]


def test_dormant_memories_follow_the_analytic_free_recovery_of_the_prony_solid():
    a = _free_recovery_matrix(LAW)
    rng = np.random.default_rng(3)
    u = rng.normal(size=(8, 3)) * 1e-2
    z = rng.normal(size=(2, 8, 3)) * 1e-2
    entry = [u.tolist(), *z.tolist()]
    record = {'sinceSeconds': 0., 'modes': hex4.displacement_modes(LAW, {'7': entry}),
              'entries': {'7': hex4.dormant_entry(entry)}, 'cells': [5], 'published': [1e-2, 0., 0.]}
    ratios = np.array([r for r, _ in LAW['prony']])
    e0 = np.tensordot(ratios, z, 1).ravel() / (1. + ratios.sum())
    for seconds in (.05, .3, 1., 5., 60.):
        entries, factor, _ = hex4.decayed_record(LAW, record, seconds)
        expected = np.einsum('ij,j...->i...', expm(a * seconds), z)
        np.testing.assert_allclose(np.asarray(entries['7'][1:]), expected, rtol=1e-10, atol=1e-16)
        et = np.tensordot(ratios, expected, 1).ravel() / (1. + ratios.sum())
        assert factor == pytest.approx(float(et @ e0) / float(e0 @ e0), rel=1e-10)
        np.testing.assert_allclose(entries['7'][0], factor * u, rtol=1e-12)
    # Zero elapsed time returns the stored record exactly (re-entry without a jump).
    entries, factor, _ = hex4.decayed_record(LAW, record, 0.)
    assert factor == 1. and entries == {'7': entry}
    # A 1-D SLS released after a long hold: the elastic strain decays on the two retardation times.
    q = np.array([1., 1. - np.exp(-4. / 20.)])
    eps = lambda q_: (ratios @ q_) / (1. + ratios.sum())
    for seconds in (.5, 2., 20.):
        assert eps(hex4.free_recovery(LAW, seconds) @ q) == pytest.approx(eps(expm(a * seconds) @ q), rel=1e-12)


def test_published_dormant_displacement_decays_by_the_record_law_and_is_pruned_at_the_floor():
    engine = released_then_carried(persistenceRevision=1)
    state = engine.state[hex4.FIELD]
    store = state['persistence']
    period = hex4._refresh_ticks(engine, store)
    records = {gid: record for bucket in store['buckets'].values() for gid, record in bucket.items()}
    gid, record = max(records.items(), key=lambda item: max(np.abs(item[1]['published']), default=0.))
    cell, d0 = record['cells'][0], np.asarray(record['published'][:3])
    _run(engine, [{'slot': 'right', 'operation': 'inspect', 'duration': 3.}])
    now = hex4._world_time(engine)
    factor = hex4._factor(state['material'], record, now - record['sinceSeconds'])
    published = np.asarray(engine.state['deformation'][str(cell)])
    # Published within one refresh period of the current time; never snapped to rest.
    later = hex4._factor(state['material'], record, now - record['sinceSeconds'] - store['refreshSeconds'])
    assert 0. < np.linalg.norm(published) < np.linalg.norm(d0)
    assert min(factor, later) - 1e-12 <= np.linalg.norm(published) / np.linalg.norm(d0) <= max(factor, later) + 1e-12
    assert hex4.dormant_record(engine.state[hex4.FIELD], int(gid), period) is not None
    # Pruning below the floor removes the record and its published cells; counters stay consistent.
    engine.state[hex4.FIELD]['persistence']['floorMm'] = 1.
    _run(engine, [{'slot': 'right', 'operation': 'inspect', 'duration': 1.1}])
    store = engine.state[hex4.FIELD]['persistence']
    assert store['dormantElements'] == 0 and not store['buckets'] and str(cell) not in engine.state['deformation']
    assert store['pruned'] == len(records)


def test_buckets_are_copy_on_write_so_unchanged_slices_keep_their_identity_and_bytes():
    """The contract a state digest or transition copy may rely on: a bound bucket is never edited."""
    from resectionlab import surgical_world_clock as clock

    engine = released_then_carried(persistenceRevision=1)
    state = engine.state[hex4.FIELD]
    store = state['persistence']
    before = {name: (bucket, json.dumps(bucket, sort_keys=True)) for name, bucket in store['buckets'].items()}
    records = {id(record) for bucket in store['buckets'].values() for record in bucket.values()}
    period = hex4._refresh_ticks(engine, store)
    store['floorMm'] = 1e-3                     # also exercise pruning
    for _ in range(2 * period):
        engine.state[clock.FIELD]['ticks'] += 1
        hex4.persistence_refresh(engine, state)
    for name, (bucket, text) in before.items():
        assert json.dumps(bucket, sort_keys=True) == text
    rebound = [name for name, (bucket, _) in before.items() if store['buckets'].get(name) is not bucket]
    kept = [name for name, (bucket, _) in before.items() if store['buckets'].get(name) is bucket]
    assert rebound and store['pruned'] > 0
    # Records move as the same objects; none is rebuilt.
    assert {id(r) for bucket in store['buckets'].values() for r in bucket.values()} <= records
    assert kept or len(rebound) == len(before)


# --------------------------------------------------------------------------- determinism


def test_snapshot_restore_preview_and_replay_reproduce_the_state_id_with_dormant_tissue():
    engine = released_then_carried(persistenceRevision=1)
    assert engine.state[hex4.FIELD]['persistence']['dormantElements'] > 0
    snapshot = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine.restore(engine.scene, snapshot)
    assert restored.state_id == engine.state_id
    replayed = SurgicalEngine.restore(engine.scene, {k: v for k, v in snapshot.items() if k != 'checkpoint'})
    assert replayed.state_id == engine.state_id
    action = move(5.)
    preview = engine.preview(action, include_view=False)
    applied = engine.step(action)
    assert preview['stateId'] == applied['stateId'] == restored.step(action)['stateId'] == replayed.step(action)['stateId']
    _run(engine, [move(x) for x in (7., 9., 11.)])
    assert engine.state[hex4.FIELD]['persistence']['entered'] > 0
    assert engine.replay(engine.actions).state_id == engine.state_id
