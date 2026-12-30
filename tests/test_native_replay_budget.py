import gzip
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import native_replay_budget as budget
from scripts import native_tick_trace as trace


def tick(number, ms, situation='none/still', *, edited=False, installed=False):
    return {
        'tick': number, 'situation': situation,
        'ms': {'tickMs': ms, 'soft': ms / 2, 'contact': ms / 8,
               'cutting': ms / 8, 'publish': ms / 8},
        'soft': [{
            'installed': installed, 'topologyChanged': edited,
            'rounds': 3, 'iterations': 20, 'trialIterations': 2,
            'ms': {'setup': ms / 8, 'cg': ms / 4, 'project': 0, 'topology': 0,
                   'step': ms / 2, 'fringe': ms / 2, 'prepare': ms / 2},
        }],
    }


def report(recording, ticks):
    return {
        'schema': budget.SCHEMA, 'repeat': 1, 'workers': 4, 'permute': False,
        'restoreAt': None, 'build': 'native-build', 'recording': recording,
        'expectedSource': 'recorded', 'recordedDigest': 'digest',
        'expectedDigest': 'digest', 'digests': ['digest'], 'exactDigest': True,
        'matches': True, 'differingSections': [], 'extraSections': [], 'perTick': ticks,
    }


def contact_report(build, durations):
    rows = []
    for i, ms in enumerate(durations, 1):
        row = tick(i, ms, 'hold/indent')
        row['removed'] = 0
        row['hands'] = [{'instrument': 'bipolar_forceps', 'rows': 2}]
        # Two overlapping solves would double count wall time if added.
        region = dict(row['soft'][0], solved=True, converged=True, fallback=False, nodes=120,
                      roundIterations=[3, 3, 14], initialResidual=.4, residual=1e-9, activeContacts=4,
                      historyUsed=0, elements=40, levels=2, attempts=1, settlePasses=1,
                      materialLaw='linear', trialRounds=1, invalidTrials=0, backtracks=0,
                      contactRows=17, anatomyRows=6, anatomyActive=2, maxDisplacementMm=.2, anatomyPenetrationMm=.01)
        row['soft'] = [dict(region, region=name) for name in ('brain', 'dura')]
        rows.append(row)
    return dict(report('held', rows), build=build)


def test_release_clock_carries_backlog_and_preserves_all_ticks(monkeypatch):
    waits = []
    now = iter([10., 10.05, 10.055, 10.060])
    monkeypatch.setattr(trace.time, 'perf_counter', lambda: next(now))
    monkeypatch.setattr(trace.time, 'sleep', waits.append)
    for revision in range(4):
        trace.wait_for_tick(10., revision, 40.)
    assert waits == pytest.approx([.015])


def test_compare_measures_real_completions_over_entire_paced_run(tmp_path):
    example = contact_report('base', [10.] * 802)
    example['paced'] = True
    for i, row in enumerate(example['perTick']):
        row['completedMs'] = 25. * i + 10.
    baseline = write(tmp_path / 'before.json.gz', example)
    # A two-tick stall crosses the 10 s boundary, followed by a catch-up burst.
    for j in (399, 400):
        example['perTick'][j]['completedMs'] = 10010. + j - 399
    candidate = write(tmp_path / 'after.json.gz', dict(example, build='new'))
    output = budget.compare(baseline, candidate, (1, 10))
    assert output['baseline']['observedFullReplay10s'] == {'elapsedMs': 20035., 'minHz': 40., 'maxHz': 40.}
    assert output['candidate']['observedFullReplay10s'] == {'elapsedMs': 20035., 'minHz': 39.9, 'maxHz': 40.1}
    assert output['candidate']['modeledWorstAny10sTicksPerSecond'] is None
    with pytest.raises(ValueError, match='different pacing'):
        budget.compare(baseline, write(tmp_path / 'unpaced.json', contact_report('new', [5.])))
    with pytest.raises(ValueError, match='paced receipts'):
        budget.analyze([candidate])
    with pytest.raises(ValueError, match='completion times'):
        budget.observed_windows([{'completedMs': 15.}, {'completedMs': 20.}])


def test_model_counts_catch_up_after_a_slow_first_tick(tmp_path):
    baseline = write(tmp_path / 'before.json', contact_report('base', [238.] + [5.] * 800))
    candidate = write(tmp_path / 'after.json', contact_report('new', [80.] + [5.] * 800))
    pair = budget.compare(baseline, candidate)
    assert pair['baseline']['modeledWorstAny10sTicksPerSecond'] == 40.
    assert pair['baseline']['modeledFastestAny10sTicksPerSecond'] == 41.
    assert pair['candidate']['modeledFastestAny10sTicksPerSecond'] == 40.3


def test_native_target_needs_p95_and_both_observed_limits():
    def passes(p95, low, high):
        return budget.meets_40hz({'p95Ms': p95, 'observedFullReplay10s': {'minHz': low, 'maxHz': high}})

    assert passes(25., 39.6, 40.4)
    assert not passes(25.01, 40., 40.)
    assert not passes(10., 39.5, 40.)
    assert not passes(10., 40., 40.5)
    with pytest.raises(ValueError, match='ten seconds'):
        passes(10., None, None)
    with pytest.raises(ValueError, match='--pace'):
        budget.meets_40hz({'p95Ms': 10.})


def test_native_target_cli_fails_only_on_candidate_and_rejects_a_slice(tmp_path):
    def capture(name, first):
        durations = [first] + [5.] * 800
        data = dict(contact_report(name, durations), paced=True)
        for row, end in zip(data['perTick'], budget.paced_completions(durations)):
            row['completedMs'] = end
        return write(tmp_path / f'{name}.json.gz', data)

    def run(before, after, *extra):
        return subprocess.run([sys.executable, budget.__file__, '--against', before, after, '--require-40hz', *extra],
                              capture_output=True, text=True)

    slow, fast = capture('slow', 238.), capture('fast', 80.)
    passed = run(slow, fast)
    assert passed.returncode == 0
    assert json.loads(passed.stdout)['native40Hz'] == {'baseline': False, 'candidate': True}
    failed = run(fast, slow)
    assert failed.returncode == 1
    assert json.loads(failed.stdout)['native40Hz'] == {'baseline': True, 'candidate': False}
    assert run(slow, fast, '--ticks', '2', '800').returncode == 2


def test_state_audit_uses_archive_bytes_and_full_precision_reactions():
    hand = {k: (1., 0., 0.) for k in ('forceN', 'torqueNmm', 'softForceN', 'softTorqueNmm')}
    region = dict(contactForces=[.2, 0.], anatomyForceN=1., layerForceN=.1)
    world = SimpleNamespace(snapshot=lambda: b'world', contact=SimpleNamespace(hand=lambda slot: hand),
                            soft=SimpleNamespace(report=lambda name: region))
    original = trace.state_audit(world, ['brain'])
    region['contactForces'][1] = -0.
    assert trace.state_audit(world, ['brain'])['reactions'] != original['reactions']
    region['contactForces'][1] = 0.
    hand['softTorqueNmm'] = (1., 0., 1e-20)
    assert trace.state_audit(world, ['brain'])['reactions'] != original['reactions']
    world.snapshot = lambda: b'World'
    assert trace.state_audit(world, ['brain'])['archive'] != original['archive']


def test_compare_state_audits_checks_transient_changes_and_excludes_timings(tmp_path):
    data = dict(contact_report('base', [3., 4., 5.]), auditStates=[1, 2])
    for row in data['perTick'][:2]:
        row['stateAudit'] = {'archive': 'a' * 64, 'reactions': 'b' * 64}
    baseline = write(tmp_path / 'before.json', data)
    candidate = tmp_path / 'after.json'
    data['build'] = 'new'
    pair = budget.compare(baseline, write(candidate, data))
    assert pair['auditedTicks'] == 2 and pair['checkedTicks'] == 3
    assert 'speedup' not in pair
    with pytest.raises(ValueError, match='state audits'):
        budget.analyze([candidate])
    with pytest.raises(ValueError, match='state audits'):
        budget.compare(baseline, candidate, (2, 3))
    for key in ('archive', 'reactions'):
        audit = data['perTick'][0]['stateAudit']
        original, audit[key] = audit[key], 'c' * 64
        with pytest.raises(ValueError, match=f'tick 1: {key} digest differs'):
            budget.compare(baseline, write(candidate, data))
        audit[key] = original
    del data['perTick'][1]['stateAudit']
    with pytest.raises(ValueError, match='tick 2: missing'):
        budget.compare(baseline, write(candidate, data))


def test_compare_overlapping_solves_uses_wall_time_and_inclusive_ticks(tmp_path):
    baseline = write(tmp_path / 'before.json.gz', contact_report('base', [1, 60, 20]))
    candidate = write(tmp_path / 'after.json', contact_report('new', [1, 25, 15]))
    result = subprocess.run([sys.executable, budget.__file__, candidate, '--against', baseline, '--ticks', '2', '3'],
                            text=True, capture_output=True, check=True)
    pair = json.loads(result.stdout)
    assert pair['checkedTicks'] == 3 and pair['speedup'] == 2.
    assert pair['baseline']['overBudgetTicks'] == 1 and pair['candidate']['overBudgetTicks'] == 0
    assert pair['candidate']['familyMeanMs']['soft'] == 10.
    assert pair['candidate']['modeledWorstAny10sTicksPerSecond'] is None
    with pytest.raises(ValueError, match='inclusive interval'):
        budget.compare(baseline, candidate, (0, 2))


@pytest.mark.parametrize('change', ['workers', 'recording', 'hands', 'roundIterations', 'activeContacts', 'contactTrace'])
def test_compare_checks_the_entire_solve_history_even_outside_the_range(tmp_path, change):
    baseline = write(tmp_path / 'before.json', contact_report('base', [1, 60]))
    candidate = contact_report('new', [1, 20])
    if change in ('workers', 'recording'):
        candidate[change] = 2 if change == 'workers' else 'different'
    elif change == 'hands':
        candidate['perTick'][0]['hands'][0]['rows'] += 1
    else:
        candidate['perTick'][0]['soft'][1][change] = [3, 4, 13] if change == 'roundIterations' else 5
    with pytest.raises(ValueError, match='different|tick 1|tracing'):
        budget.compare(baseline, write(tmp_path / 'after.json', candidate), (2, 2))


def write(path, contents):
    op = gzip.open if path.suffix == '.gz' else open
    with op(path, 'wt', encoding='utf-8') as stream:
        json.dump(contents, stream)
    return path


def test_cli_partitions_tick_budget_and_preserves_units(tmp_path):
    first = write(tmp_path / 'first.json', report('first', [
        tick(1, 40, 'hold/cut', edited=True),
        tick(2, 25, 'hold/cut'),
        tick(3, 30, 'hold/cut', edited=True, installed=True),
        tick(4, 12, 'hold/indent'),
    ]))
    second = write(tmp_path / 'second.json.gz', report('second', [tick(1, 28, 'none/cut')]))
    script = Path(budget.__file__)
    result = subprocess.run([sys.executable, script, first, second], text=True,
                            capture_output=True, check=True)
    data = json.loads(result.stdout)

    replay = data['episodes'][0]
    assert replay['timedTicksPerSecond'] == pytest.approx(4000 / 107)
    assert replay['tickP95Ms'] == pytest.approx(38.5)
    assert replay['tickMaxMs'] == 40
    assert replay['modeledWorstRolling10sTicksPerSecond'] is None
    assert data['isolatedHeatMs'] is None

    classes = data['classes']
    assert set(classes) == {'hold/cut edit', 'hold/cut stable', 'hold/indent', 'install', 'none/cut stable'}
    assert classes['hold/cut stable']['overBudgetTicks'] == 0
    assert classes['hold/cut edit']['excessMs'] == 15
    assert classes['install']['excessMs'] == 5

    total = data['total']
    assert sum(entry['ticks'] for entry in classes.values()) == total['ticks'] == 5
    assert sum(entry['excessMs'] for entry in classes.values()) == total['excessMs'] == 23
    assert total['overBudgetTicks'] == 3
    assert total['work']['contactRounds'] == {
        'total': 15, 'meanPerTick': 3, 'overBudgetTotal': 9, 'overBudgetMeanPerTick': 3,
    }
    assert total['work']['cgIterations']['total'] == 100
    assert total['work']['trialCgIterations']['total'] == 10
    for subset in ('allTicks', 'overBudgetTicks'):
        assert sum(stage[subset]['share'] for stage in total['stages'].values()) == pytest.approx(1)
        assert total['stages']['soft/cg'][subset]['share'] == .25
        assert total['stages']['soft/cg'][subset]['amdahlSpeedupLimit'] == pytest.approx(4 / 3)
        assert total['stages']['soft/setup'][subset]['share'] == .125


def test_heat_is_a_subset_of_cutting_and_is_not_counted_twice(tmp_path):
    row = tick(1, 40)
    row['cutting'] = {'heatMs': 3, 'failureMs': 4, 'ms': 6}
    data = report('one', [row])
    result = budget.analyze([write(tmp_path / 'heat.json', data)])
    assert result['isolatedHeatMs'] == 3
    stages = result['total']['stages']
    assert stages['cutting/other']['allTicks']['ms'] == 2
    assert stages['cutting/heat']['overBudgetTicks']['ms'] == 3
    assert sum(s['allTicks']['ms'] for s in stages.values()) == 40
    data['perTick'].append(tick(2, 30))
    with pytest.raises(ValueError, match='mixed availability'):
        budget.analyze([write(tmp_path / 'mixed.json', data)])


def test_paced_model_keeps_backlog_and_uses_completion_aligned_windows():
    assert budget.worst_paced_rate([25] * 400) == 40
    assert budget.worst_paced_rate([24] * 400) is None
    assert budget.worst_paced_rate([50] * 200) == 20
    assert budget.worst_paced_rate([25] * 400 + [10_001] + [25] * 400) == .1
    assert budget.worst_sliding_rate([25] * 400 + [10_001] + [25] * 400) == 0
    assert budget.worst_sliding_rate([25] * 400) == 40
    assert budget.worst_sliding_rate([24] * 400) is None
    assert budget.worst_sliding_rate([50] * 250) == 20


@pytest.mark.parametrize(('field', 'value', 'error'), [
    ('matches', False, 'exact digest'),
    ('exactDigest', False, 'exact digest'),
    ('digests', ['other'], 'exact digest'),
    ('extraSections', ['soft'], 'exact digest'),
    ('repeat', 2, 'one timed run'),
    ('restoreAt', 100, 'restores'),
    ('lawOverride', 'solver-3', 'law overrides'),
    ('solverRevision', 3, 'revision 1'),
    ('rateHz', 60, '40 Hz'),
    ('expectedSource', 'rebaseline abc', 'original recorded'),
    ('recordedDigest', 'different', 'original recorded'),
])
def test_rejects_ineligible_receipts(tmp_path, field, value, error):
    content = report('first', [tick(1, 20)])
    content[field] = value
    path = write(tmp_path / 'receipt.json', content)
    with pytest.raises(ValueError, match=error):
        budget.analyze([path])


def test_rejects_duplicate_sessions_and_mixed_settings(tmp_path):
    first = write(tmp_path / 'first.json', report('sessions/first', [tick(1, 20)]))
    second = write(tmp_path / 'second.json', report('sessions/../sessions/first', [tick(1, 20)]))
    with pytest.raises(ValueError, match='duplicate recording'):
        budget.analyze([first, second])

    changed = report('second', [tick(1, 20)])
    changed['workers'] = 2
    write(second, changed)
    with pytest.raises(ValueError, match='mixed native builds, worker counts or task order'):
        budget.analyze([first, second])


@pytest.mark.parametrize(('field', 'value', 'error'), [
    ('tick', 2, 'contiguous'),
    ('temperaturePublicationMs', 1, 'audit'),
    ('ms', {'tickMs': 30, 'soft': 1, 'publish': 29}, 'enclosing wall time'),
])
def test_rejects_inconsistent_tick_rows(tmp_path, field, value, error):
    row = tick(1, 30)
    row[field] = value
    path = write(tmp_path / 'receipt.json', report('first', [row]))
    with pytest.raises(ValueError, match=error):
        budget.analyze([path])
