"""Phase 5 scoring on synthetic native controls, material counts and observed hand poses."""
import json
from pathlib import Path
import pickle
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import hands_session_scores as scores
from resectionlab import physics_world


def test_tip_paths_use_actual_inserted_hand_and_post_tick_contact_only():
    def hands(x, force=1., tool='probe'):
        return [dict(slot='left', inserted=False, instrument='parked', position=[x, 0, 0],
                     contact=False, tissueReactionN=0.),
                dict(slot='right', inserted=True, instrument=tool, position=[x, 0, 0],
                     commandPosition=[100*x, 0, 0], reactionN=[100., 0, 0], contact=True, tissueReactionN=force)]

    stats = scores.HandScores(hands(0., 99.), 10., True)
    stats.sample(hands(.05, 2.))
    stats.sample(hands(1., 3.))
    stats.sample(hands(9., 1., 'other'))
    left, right = stats.report().values()
    assert left == dict(tipPathMm=0., idleSeconds=.3, peakReactionN=0., sumReactionN=0., reactionImpulseNs=0.)
    assert right == dict(tipPathMm=1., idleSeconds=.2, peakReactionN=3., sumReactionN=6., reactionImpulseNs=.6)
    stats.sample(hands(10., None))
    assert stats.report()['right']['sumReactionN'] is None
    assert stats.report()['right']['peakReactionN'] is None


def test_missing_families_leave_measurements_unknown():
    parked = [dict(slot=slot, inserted=False, contact=False, tissueReactionN=0.) for slot in scores.SLOTS]
    stats = scores.HandScores(parked, 40., False)
    stats.sample(parked)
    assert stats.report()['left']['sumReactionN'] is None
    absent = scores.removal(None, None, None, [], 1.)
    assert absent['tumourRemovedPercent'] is None and absent['unintendedRemovalProxyMm3'] is None


@pytest.mark.parametrize('name', ['reset', 'stop', 'unknown'])
def test_discontinuous_or_unknown_controls_are_not_silently_skipped(name):
    with pytest.raises(ValueError):
        scores.controls(None, [[0, 1, dict(command=name)]], 0, 1)


def test_blood_is_vessel_delta_and_missing_wounds_do_not_establish_zero():
    def blood(value, wounds=1):
        return dict(bledMm3=value, segments=2, wounds=wounds)

    assert scores.blood_loss(blood(3.), blood(8.))['modelledBloodLossMm3'] == 5.
    assert scores.blood_loss(blood(0.), blood(0.))['modelledBloodLossMm3'] == 0.
    assert scores.blood_loss(blood(None), blood(2.))['modelledBloodLossMm3'] is None
    closed = scores.blood_loss(blood(0., 0), blood(0., 0))
    assert closed['modelledBloodLossMm3'] is None and closed['vesselLedgerDeltaMm3'] == 0.


def test_inventory_subtracts_baseline_and_excludes_loose_material_still_inside():
    def checkpoint():
        return dict(rows=np.zeros((len(scores.material.STATES), 3), int),
                    clearedUnresolvedByLabel=np.zeros(3, int), issues=[])

    first, last = checkpoint(), checkpoint()
    first['rows'][scores.material.EXTRACTED, 2] = 2
    last['rows'][scores.material.EXTRACTED, 2] = 5
    last['rows'][scores.material.LOOSE, 2] = 3
    last['rows'][scores.material.ASPIRATED, 1] = 4
    last['clearedUnresolvedByLabel'][1] = 1
    labels = [dict(id=1, material='tumor'), dict(id=2, material='brain')]
    original = np.array([0, 20, 10])
    outcome = scores.removal(first, last, original, labels, .25)
    assert outcome['tumourRemovedPercent'] == 25.
    assert outcome['tumourRemovedMm3'] == 1.25
    assert outcome['unintendedRemovalProxyMm3'] == .75
    assert outcome['byLabel'][0]['clearedWithoutObservedExitMm3'] == .25
    labels[0]['material'] = 'bone'
    assert scores.removal(first, last, original, labels, .25)['tumourRemovedPercent'] is None
    last['issues'].append({'place': 'negative balance'})
    assert scores.removal(first, last, original, labels, .25)['unintendedRemovalProxyMm3'] is None


@pytest.fixture
def recording(tmp_path):
    native = physics_world.module()
    if native is None:
        pytest.skip(physics_world.unavailable_reason())
    from physics_reference import EMPTY_GRID
    labels = np.ones((4, 4, 4), np.uint16)
    labels[1:3, 1:3, 1:3] = 2
    table = [dict(id=1, material='brain'), dict(id=2, material='tumor')]
    inputs = (labels, np.diag([2., 1., .5, 1.]), table, [dict(id='probe')], EMPTY_GRID)
    scene = native.Scene(*inputs)
    hands = dict(right=dict(instrument='probe', inserted=True, position=[0., 0., 20.], quaternion=[0., 0., 0., 1.]))
    world = native.World(scene, hands, 40.)
    (tmp_path / 'scene.pkl').write_bytes(pickle.dumps(inputs))
    (tmp_path / 'baseline.bin').write_bytes(world.snapshot())
    goal = dict(kind='steer', slot='right', velocityMmPerSecond=[4., 0., 0.])
    log = [[0, 1, dict(command='setGoal', goal=goal)], [2, 2, dict(command='cancelGoal', slot='right')]]
    world.set_goal(goal, 1)
    world.tick()
    world.tick()
    world.cancel_goal('right', 2)
    (tmp_path / 'final.bin').write_bytes(world.snapshot())
    meta = dict(schema='resectionlab.native-recording.v1', episodeId='synthetic', rateHz=40., hands=hands,
                sceneDigest=scene.digest, revision=2, log=log, finalDigest=world.digest())
    (tmp_path / 'recording.json').write_text(json.dumps(meta))
    return tmp_path


def test_cli_reaches_final_digest_including_boundary_cancel(recording):
    out = recording / 'scores.json'
    scores.main([str(recording), '--out', str(out)])
    report = json.loads(out.read_text())
    assert report['digestMatches'] and report['finalBytesMatch']
    assert report['hands']['right']['tipPathMm'] == pytest.approx(.2)
    assert report['hands']['left']['idleSeconds'] == .05
    assert report['removal']['startingTumourMm3'] == 8.
    assert report['removal']['tumourRemovedPercent'] == 0.
    assert report['blood']['modelledBloodLossMm3'] is None


@pytest.mark.parametrize('key', ['sceneDigest', 'finalDigest'])
def test_reject_wrong_digest_before_writing_scores(recording, key):
    meta = recording / 'recording.json'
    data = json.loads(meta.read_text())
    data[key] = 'mismatch'
    meta.write_text(json.dumps(data))
    out = recording / 'bad.json'
    with pytest.raises(SystemExit) as exc:
        scores.main([str(recording), '--out', str(out)])
    assert exc.value.code == 1 and not out.exists()


def test_whole_recording_tick_times_skip_duplicates_and_refuse_ring_overflow():
    from resectionlab.physics_episode import _collect_tick_times
    times = _collect_tick_times([], dict(ticks=3, recentTickMs=[1., 2., 3.]))
    _collect_tick_times(times, dict(ticks=3, recentTickMs=[1., 2., 3.]))
    assert _collect_tick_times(times, dict(ticks=5, recentTickMs=[3., 4., 5.])) == [1., 2., 3., 4., 5.]
    assert _collect_tick_times(times, dict(ticks=10, recentTickMs=[9., 10.])) is None
    assert _collect_tick_times(None, dict(ticks=11, recentTickMs=[10., 11.])) is None


def test_thirty_minute_tick_trace_survives_native_ring_wrap():
    from resectionlab.physics_episode import _collect_tick_times
    samples = []
    for ticks in range(80, 72001, 80):
        samples = _collect_tick_times(samples, dict(ticks=ticks, recentTickMs=list(range(max(0, ticks-4096), ticks))))
    assert samples == list(range(72000))
