import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import native_replay_budget as budget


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
