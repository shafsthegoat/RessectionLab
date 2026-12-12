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


def test_an_expired_supervision_lease_refuses_every_job_and_no_lease_changes_nothing(tmp_path):
    assert dev_job.lease(tmp_path) == (True, 'no supervision lease')
    valid, message = dev_job.lease(tmp_path, extend_minutes=30, holder='lead', now=1000.0)
    assert valid and 'lead' in message and '30 more min' in message
    assert dev_job.lease(tmp_path, now=1000.0 + 29 * 60)[0]
    valid, message = dev_job.lease(tmp_path, now=1000.0 + 31 * 60)
    assert not valid and message.startswith('EXPIRED')
    # The file's time has long passed on the real clock: a test job is refused too, before it starts.
    with pytest.raises(SystemExit, match='EXPIRED'):
        dev_job.run('unit', 'test', [sys.executable, '-c', 'pass'], directory=tmp_path)
    assert not (tmp_path / 'status.jsonl').exists()
    assert dev_job.lease(tmp_path, extend_minutes=5, holder='lead')[0]
    assert dev_job.run('unit', 'test', [sys.executable, '-c', 'pass'], directory=tmp_path) == 0
    assert dev_job.lease(tmp_path, clear=True) == (True, 'no supervision lease')
    assert dev_job.main(['lease']) in (0, dev_job.LEASE_EXPIRED)


def test_waiting_expensive_jobs_are_served_in_the_order_they_asked(tmp_path):
    import threading, time
    held = dev_job.acquire('first', directory=tmp_path)
    order = []

    def waiter(tag):
        lock = dev_job.acquire(tag, wait=True, directory=tmp_path, poll_seconds=.01)
        order.append(tag)
        time.sleep(.03)
        lock.close()

    threads = []
    for tag in ('second', 'third', 'fourth'):
        thread = threading.Thread(target=waiter, args=(tag,))
        thread.start()
        threads.append(thread)
        while len(list((tmp_path / 'queue').iterdir())) < len(threads): time.sleep(.005)
    # A job that does not wait is refused while others queue, and a dead process's ticket is dropped.
    (tmp_path / 'queue' / '00000000000000000001-999999999').write_text('ghost')
    with pytest.raises(SystemExit, match='first pid'):
        dev_job.acquire('impatient', directory=tmp_path)
    held.close()
    for thread in threads: thread.join(10)
    assert order == ['second', 'third', 'fourth'] and not list((tmp_path / 'queue').iterdir())
