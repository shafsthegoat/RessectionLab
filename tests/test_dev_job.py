"""dev_job.py: one expensive job at a time, one status line per start and end."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dev_job  # noqa: E402


def test_a_job_records_start_end_exit_and_its_last_lines(tmp_path):
    code = dev_job.run('probe', 'test', [sys.executable, '-c', 'print("one"); print("two"); raise SystemExit(3)'],
                       directory=tmp_path)
    rows = [json.loads(line) for line in (tmp_path / 'status.jsonl').read_text().splitlines()]
    assert code == 3 and [r['event'] for r in rows] == ['start', 'end']
    end = rows[1]
    assert end['exit'] == 3 and end['lastLines'] == ['one', 'two'] and end['wallSeconds'] >= 0
    assert {'peakRssMb', 'userCpuSeconds', 'systemCpuSeconds'} <= set(end)
    assert 'probe' in dev_job.status(directory=tmp_path) and 'ended' in dev_job.status(directory=tmp_path)
    assert (tmp_path / 'probe.log').read_text() == 'one\ntwo\n'


def test_a_second_expensive_job_refuses_with_the_holder(tmp_path):
    held = dev_job.acquire('replay-one', directory=tmp_path)
    try:
        with pytest.raises(SystemExit, match='replay-one pid'):
            dev_job.run('replay-two', 'replay', [sys.executable, '-c', 'pass'], directory=tmp_path)
        # Tests never take the expensive lock.
        assert dev_job.run('unit', 'test', [sys.executable, '-c', 'pass'], directory=tmp_path) == 0
    finally:
        held.close()
    assert dev_job.run('replay-two', 'replay', [sys.executable, '-c', 'pass'], directory=tmp_path) == 0


def test_a_job_reports_action_progress_and_status_shows_it(tmp_path):
    script = ("import os, json; p = os.environ['DEV_JOB_PROGRESS']; "
              "open(p, 'a').write(json.dumps({'action': 40, 'total': 100, 'etaSeconds': 12}) + '\\n')")
    assert dev_job.run('progressing', 'test', [sys.executable, '-c', script], directory=tmp_path) == 0
    end = [json.loads(line) for line in (tmp_path / 'status.jsonl').read_text().splitlines()][-1]
    assert end['lastProgress']['action'] == 40 and '40/100' in dev_job.status(directory=tmp_path)
