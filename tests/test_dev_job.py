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


def test_asking_whether_a_process_lives_does_not_signal_it():
    import subprocess
    child = subprocess.Popen([sys.executable, '-c', 'input()'], stdin=subprocess.PIPE)
    try:
        assert dev_job._alive(child.pid) and dev_job._alive(child.pid)
        # On Windows os.kill(pid, 0) sends Ctrl+C; the child still waits for its line and ends normally.
        child.communicate(b'\n', timeout=10)
        assert child.returncode == 0 and not dev_job._alive(child.pid)
    finally:
        child.kill()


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


def test_a_running_job_is_stopped_with_its_children_when_the_lease_expires(tmp_path):
    import time
    dev_job.lease(tmp_path, extend_minutes=1 / 60, holder='lead')        # one second
    marker = tmp_path / 'child-survived'
    child = 'import sys, time, pathlib; time.sleep(4); pathlib.Path(sys.argv[1]).touch()'
    script = ('import subprocess, sys, time; subprocess.Popen([sys.executable, "-c", sys.argv[1], sys.argv[2]]); '
              'print("started", flush=True); time.sleep(30)')
    began = time.time()
    code = dev_job.run('long', 'test', [sys.executable, '-c', script, child, str(marker)], directory=tmp_path,
                       lease_poll_seconds=.2)
    assert code == dev_job.LEASE_EXPIRED and time.time() - began < 15
    end = [json.loads(line) for line in (tmp_path / 'status.jsonl').read_text().splitlines()][-1]
    assert end['stoppedByLease'] and end['exit'] == dev_job.LEASE_EXPIRED
    time.sleep(4.5)
    assert not marker.exists()          # the job's own child was in its process group and died with it


def test_the_watchdog_checkpoints_then_stops_matching_processes_only_after_the_grace_period(tmp_path):
    import subprocess, time
    root = tmp_path / 'tree'
    root.mkdir()
    for args in (['init', '-q'], ['-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'x']):
        subprocess.run(['git', '-C', str(root), *args], check=True)
    (root / 'new.py').write_text('x = 1\n')
    token = f'watchdog-test-agent-{time.time_ns()}'
    agent = subprocess.Popen([sys.executable, '-c', f'import time; token = {token!r}; time.sleep(60)'])
    other = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    try:
        # No lease file: the watchdog ends at once and stops nothing.
        assert dev_job.watchdog(tmp_path, patterns=[token], root=root, poll_seconds=.05) == 'cleared'
        assert agent.poll() is None
        dev_job.lease(tmp_path, extend_minutes=1 / 120, holder='lead')   # half a second
        result = dev_job.watchdog(tmp_path, grace_minutes=1 / 60, patterns=[token], root=root, poll_seconds=.05)
        assert result == 'stopped' and agent.wait(5) is not None and other.poll() is None
        saved = sorted((tmp_path / 'checkpoints').iterdir())
        assert len(saved) == 2 and 'new.py' in (saved[0] / 'untracked.txt').read_text()
        assert (saved[0] / 'untracked.tar').exists() and (saved[0] / 'tree.diff').exists()
        log = (tmp_path / 'watchdog.log').read_text()
        assert 'EXPIRED' in log and 'stopping pid' in log and 'Nothing resumes by itself' in log
    finally:
        for process in (agent, other):
            process.kill()
