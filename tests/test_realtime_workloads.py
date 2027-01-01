"""Clock and reproducibility checks need no camera or patient assets."""
import pytest

from scripts.realtime_report import costs, input_counts, prepared_operation
from scripts.realtime_workloads import launch


def test_heat_contributes_once_and_late_reads_are_charged():
    t = dict(tickMs=32, revision=1, cutting=15, thermalMs=4, fluid=2, soft=9, contact=3, hands=.5,
             publish=1.5, readLateMs=1, admissionBlocked=0, behindTicks=2)
    report = costs([t, t])
    assert report['meanMs']['thermal'] == 4
    assert report['meanMs']['cutting'] == 11
    assert sum(report['sharesPct'].values()) == pytest.approx(100, abs=.01)
    assert costs([])['meanMs'] == {}
    with pytest.raises(ValueError, match='cover tick'):
        costs([dict(t, tickMs=35)])


def test_first_effect_expiry_is_separate_from_a_refusal():
    commands = [dict(seq=i, slot='right', inputAt=i, kind='move', first=dict(status=status, noEffectReason=reason))
                for i, (status, reason) in enumerate([('accepted', None), ('refused', 'SIMULATION_BEHIND'),
                                                     ('cancelled', 'POSE_SAMPLE_EXPIRED')])]
    result = input_counts({'latency': {'episodes': [dict(episodeId='id', commands=commands)]}})
    assert result['counts'] == dict(accepted=1, refused=1, expired=1)
    assert [r['reason'] for r in result['refusals']] == ['SIMULATION_BEHIND']


def test_p1_partial_retraction_is_not_a_complete_workload_even_when_the_clocks_finish():
    steps = {key: dict(okCount=n, ok=True) for key, n in dict(a=1, b=1, c=5, r=5).items()}
    session = dict(steps=steps, completed=True, compared=True, retractor='upright', resting=5)
    assert prepared_operation(session)['complete']
    assert prepared_operation({})['holds'] is None
    assert not prepared_operation(dict(session, compared=False))['complete']
    steps['c'].update(okCount=4, ok=False, failCount=1, reasons=['no load'])
    assert prepared_operation(session) == dict(complete=False, holds=4, releases=5, failures={'c': ['no load']})


def test_p1_counts_the_holds_it_was_asked_for():
    steps = {key: dict(okCount=n, ok=True) for key, n in dict(a=1, b=1, c=10, r=10).items()}
    session = dict(steps=steps, completed=True, compared=True, retractor='upright', resting=10)
    assert prepared_operation(session)['complete']
    assert not prepared_operation(dict(session, resting=5))['complete']
    assert not prepared_operation(dict(session, resting=0))['complete']


def test_p1_wont_replace_the_original_geometric_start(tmp_path):
    other = tmp_path / 'wrong.ressectionlab'
    other.write_bytes(b'not the recorded start')
    with pytest.raises(ValueError, match='corridor-1'):
        launch('P1', other, tmp_path / 'out', '1050x720')
    assert not (tmp_path / 'out').exists()


def test_h1_requires_intact_start_and_budget_matches_the_winning_frame(tmp_path):
    from scripts.realtime_report import linked_stages

    other = tmp_path / 'other.ressectionlab'
    other.write_bytes(b'other case')
    with pytest.raises(ValueError, match='intact v3d'):
        launch('H1', other, tmp_path / 'out', '1050x720')
    trace = {'latency': {'episodes': [dict(episodeId='id', commands=[dict(seq=1, kind='place')])]}}
    row = dict(episode='id', seq=1, effectTick=8, frameSerial=3, ms={'priorCredit': 11})
    motion = dict(row, linked=True, inputAt=0, kind='tool', effect='move', ms=120,
                  tickStartAt=5, tickEndAt=10, effectAt=25, frameStartedAt=60, submittedAt=75, fenceAt=120)
    physical = dict(motion, kind='physical', effect='removal', frameSerial=4, fenceAt=130, ms=130)
    groups = linked_stages(dict(firstDelivery=dict(rows=[row]), responseLinks=[motion, physical]), trace)
    assert groups['tool: exchange or placement']['slowStages']['priorCredit']['meanMs'] == 11
    assert groups['physical: removal']['slowStages']['travel']['meanMs'] == 15
    assert 'priorCredit' not in groups['physical']['slowStages']
    assert groups['physical']['p95'] == 130


def test_hold_reports_real_contact_and_active_time_not_intended_duration():
    from scripts.realtime_report import pen_phases

    record = dict(phases=[dict(name='hold', at=0), dict(name='still', at=50)], actions=[dict(at=100)])
    tick = dict(rightReactionN=.2, tickMs=8, behindTicks=41, rightRemoved=0)
    result = pen_phases(record, [(0, tick), (25, tick), (50, dict(tick, rightReactionN=0)), (100, tick)])
    assert result['hold']['loadedSimS'] == .05
    assert result['hold']['loadedWorkMs'] == 16
    assert result['hold']['consecutiveLoadedTicks'] == 2
    assert result['hold']['elapsedMs'] == 50
    assert result['still']['loaded'] == 0 and result['still']['loadedP95Ms'] is None
    assert result['hold']['peakDebt'] == 41


def test_soft_solver_reports_count_regions_and_keep_nested_times_and_cumulative_counts_separate():
    from scripts.realtime_report import soft_activity

    t = dict(tickMs=30, revision=1, soft=20, contact=9, publish=1, admissionBlocked=0, behindTicks=1,
             softElements=100, softContacts=10, softRounds=2, softIterations=22, softTopologyMs=3,
             softSettleRejected=1, softRejectedSettles=42, softRebuilds=2, softColdRestarts=0, softFallbacks=0)
    result = soft_activity([t, dict(t, revision=2, softSettleRejected=0, softTopologyMs=0, softRebuilds=0)])
    assert result['all']['softSettleRejected'] == 1 and result['all']['softRebuilds'] == 2
    assert result['all']['totalMs'] == 60 and result['all']['softTopologyMeanMs'] == 1.5
    assert result['topologyChanged']['n'] == result['topologyUnchanged']['n'] == 1
    assert result['topologyChanged']['softIterations']['p95'] == 22
    assert soft_activity([t])['topologyUnchanged']['softRounds']['p95'] is None
    assert 'softRounds' in soft_activity([{}])['missing']


def test_scalp_limits_apply_to_both_ends_of_the_window_range_and_unknown_is_not_zero():
    from scripts.realtime_report import scalp_budget

    assert all(scalp_budget(dict(min=39.6, max=40.4), 25, dict(min=30), 4).values())
    assert not any(scalp_budget(dict(min=40, max=40.5), 25.1, dict(min=29.9), 5).values())
    assert not scalp_budget(dict(min=39.5, max=40), 20, dict(min=60), 0)['tickRate']
    assert set(scalp_budget(None, None, None, None).values()) == {None}


def test_recorded_expiry_before_any_control_does_not_forgive_a_missing_response():
    target = dict(position=[1, 2, 3], quaternion=[1, 0, 0, 0])
    response = dict(classification='unexplained', reason='missing effect row',
                    motion=dict(target=target, fencedInWindow=0))
    command = dict(kind='move', seq=268, slot='right', inputAt=4.2, responseEvidence=response,
                   outcome=dict(status='done', reason='SAMPLE_COMPLETE', revision=257))
    trace = dict(latency=dict(episodes=[dict(episodeId='one', commands=[command])]))
    submitted = [256, 44, dict(command='setGoal', goal=dict(pose=target, slot='right',
                                                          parameters=dict(steeringRevision=2)))]
    expired = [256, -45, dict(command='cancelGoal', slot='right', expiredInputSeq=44, reason='POSE_SAMPLE_EXPIRED')]
    result = input_counts(trace, {'one': [submitted, expired]})
    assert result['responseMisses'][0]['expiredBeforeControl'] == dict(tick=256, nativeSeq=44)
    assert result['rawUnexplained'][0]['reason'] == 'missing effect row'
    for wrong in ({'two': [submitted, expired]}, {'one': [submitted, [257, *expired[1:]]]},
                  {'one': [submitted, expired, submitted]}, {'one': [submitted]}):
        assert input_counts(trace, wrong)['responseMisses'][0]['expiredBeforeControl'] is None
    command['first'] = dict(status='accepted', acceptedHand=dict(position=[1, 2, 7]),
                            noRemovalReason='BLADE_FLAT_ACROSS_CUT')
    response['motion']['before'] = dict(position=[1, 2, 6])
    miss = input_counts(trace, {'one': [submitted, expired]})['responseMisses'][0]
    assert miss['expiredBeforeControl'] is None and miss['firstGainMm'] == -1
    assert miss['noRemoval'] == 'BLADE_FLAT_ACROSS_CUT'
