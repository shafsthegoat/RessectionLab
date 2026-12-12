#!/usr/bin/env python3
"""Run expensive development jobs one at a time and record what they cost.

  dev_job.py run --name NAME --kind replay|capture|test [--wait] [--log FILE] -- CMD ...
  dev_job.py status [--last N]
  dev_job.py lease [--extend MINUTES --holder NAME | --clear]

``replay`` and ``capture`` jobs take one machine-wide lock: a second expensive
job refuses with the holder's name and pid, or waits its turn with ``--wait``
(first come, first served). ``test``
jobs never take it. Each start and end appends one JSON line to
``testcases/outputs/dev-jobs/status.jsonl`` (name, kind, pid, start, end, exit,
wall s, peak RSS, user/sys CPU, last log lines); read ``status`` instead of
tailing logs. A job may report progress: it receives ``DEV_JOB_PROGRESS``, the
path of a JSON-lines file, and appends ``{"action", "total", ...}`` lines
(``progress()`` below); ``status`` shows the latest action/total and ETA.

Supervision lease: when delegated agents work unattended, their lead writes
``supervision-lease.json`` (``lease --extend``) and renews it while it is
supervising. Once that file exists and its time has passed, ``run`` refuses
every job (exit 75) and ``lease`` prints ``EXPIRED``: an agent then stops and
writes its hand-back. Without the file nothing changes.
"""
from __future__ import annotations

import argparse
from collections import deque
import fcntl
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
STATUS_DIR = ROOT / 'testcases' / 'outputs' / 'dev-jobs'
EXPENSIVE = ('replay', 'capture')


def _append(row, directory=None):
    directory = Path(directory or STATUS_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / 'status.jsonl', 'a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.write(json.dumps(row, separators=(',', ':')) + '\n')
        fcntl.flock(stream, fcntl.LOCK_UN)


def _queue(directory):
    """Live tickets of waiting expensive jobs, oldest first; tickets of dead processes are removed."""
    tickets = []
    for ticket in sorted((Path(directory) / 'queue').glob('*-*')):
        try:
            pid = int(ticket.name.rsplit('-', 1)[1])
        except ValueError:
            continue
        if _alive(pid):
            tickets.append(ticket)
        else:
            ticket.unlink(missing_ok=True)
    return tickets


def acquire(name, *, wait=False, directory=None, poll_seconds=.5):
    """The machine-wide expensive-job lock, held by the returned open file until it is closed.

    Waiting jobs are served in the order they asked: each leaves a ticket in ``queue/`` and only the
    oldest live ticket tries the lock, so a job submitted later cannot overtake one already waiting.
    """
    directory = Path(directory or STATUS_DIR)
    (directory / 'queue').mkdir(parents=True, exist_ok=True)
    stream = open(directory / 'expensive.lock', 'a+')
    ticket = None
    if wait:
        ticket = directory / 'queue' / f'{time.time_ns():020d}-{os.getpid()}'
        ticket.write_text(name)
    try:
        while True:
            queue = _queue(directory)
            first = not queue or queue[0] == ticket
            if first:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    pass
            if not wait:
                stream.seek(0)
                holder = stream.read().strip() or 'unknown holder'
                stream.close()
                waiting = '' if first else f', {len(queue)} waiting'
                raise SystemExit(f'dev_job: an expensive job is running ({holder}{waiting}); retry with --wait')
            time.sleep(poll_seconds)
    finally:
        if ticket is not None:
            ticket.unlink(missing_ok=True)
    stream.seek(0)
    stream.truncate()
    stream.write(f'{name} pid {os.getpid()}')
    stream.flush()
    return stream


def progress(row, path=None):
    """Append one progress line for the enclosing dev_job (no-op outside one). Opened, written and closed each time."""
    path = path or os.environ.get('DEV_JOB_PROGRESS')
    if path:
        with open(path, 'a') as stream:
            stream.write(json.dumps({**row, 'time': time.time()}, separators=(',', ':')) + '\n')


def _latest_progress(path):
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return None
    return json.loads(lines[-1]) if lines else None


LEASE_EXPIRED = 75


def lease(directory=None, *, extend_minutes=None, holder=None, clear=False, now=None):
    """Read, extend or clear the supervision lease; returns ``(valid, message)``. No file means no lease: valid."""
    path = Path(directory or STATUS_DIR) / 'supervision-lease.json'
    now = time.time() if now is None else now
    if clear:
        path.unlink(missing_ok=True)
        return True, 'no supervision lease'
    if extend_minutes is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {'validUntil': now + 60.0 * extend_minutes, 'holder': holder or 'unnamed', 'written': now}
        scratch = path.with_suffix('.json.partial')
        scratch.write_text(json.dumps(row))
        os.replace(scratch, path)
    if not path.exists():
        return True, 'no supervision lease'
    row = json.loads(path.read_text())
    left = (row['validUntil'] - now) / 60.0
    if left <= 0:
        return False, (f"EXPIRED: the supervision lease of {row.get('holder')} ended {-left:.0f} min ago. "
                       'Start no job, make no further edit, write your hand-back and stop.')
    return True, f"supervision lease of {row.get('holder')} valid for {left:.0f} more min"


def run(name, kind, command, *, wait=False, log=None, directory=None):
    valid, message = lease(directory)
    if not valid:
        raise SystemExit(f'dev_job: {message}')
    lock = acquire(name, wait=wait, directory=directory) if kind in EXPENSIVE else None
    log_path = Path(log) if log else Path(directory or STATUS_DIR) / f'{name}.log'
    log_path.parent.mkdir(parents=True, exist_ok=True)
    progress_path = Path(directory or STATUS_DIR) / f'{name}.progress.jsonl'
    start = time.time()
    tail = deque(maxlen=3)
    with open(log_path, 'a') as out:
        environment = {**os.environ, 'DEV_JOB_PROGRESS': str(progress_path), 'PYTHONUNBUFFERED': '1'}
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                   env=environment)
        _append({'event': 'start', 'name': name, 'kind': kind, 'pid': process.pid, 'start': start,
                 'command': command, 'log': str(log_path), 'progress': str(progress_path)}, directory)
        for line in process.stdout:
            out.write(line)
            out.flush()
            if line.strip():
                tail.append(line.rstrip()[:200])
        code = process.wait()
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    end = time.time()
    # ru_maxrss is bytes on macOS and kilobytes on Linux.
    peak = usage.ru_maxrss if sys.platform == 'darwin' else usage.ru_maxrss * 1024
    _append({'event': 'end', 'name': name, 'kind': kind, 'pid': process.pid, 'start': start, 'end': end,
             'exit': code, 'wallSeconds': round(end - start, 1), 'peakRssMb': round(peak / 2**20, 1),
             'userCpuSeconds': round(usage.ru_utime, 1), 'systemCpuSeconds': round(usage.ru_stime, 1),
             'lastLines': list(tail), 'lastProgress': _latest_progress(progress_path)}, directory)
    if lock is not None:
        lock.close()
    return code


def status(last=20, directory=None):
    path = Path(directory or STATUS_DIR) / 'status.jsonl'
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    jobs = {}
    for row in rows:
        jobs[(row['name'], row['pid'])] = {**jobs.get((row['name'], row['pid']), {}), **row}
    lines = [f"{'name':24} {'kind':8} {'pid':>7} {'state':8} {'wall s':>9} {'peak MB':>8} {'exit':>4} "
             f"{'progress':>15} {'ETA s':>7}  last line"]
    for job in list(jobs.values())[-last:]:
        state = 'ended' if job['event'] == 'end' else ('running' if _alive(job['pid']) else 'lost')
        wall = job.get('wallSeconds', round(time.time() - job['start'], 1))
        latest = job.get('lastProgress') if job['event'] == 'end' else _latest_progress(job.get('progress', ''))
        done = f"{latest['action']}/{latest['total']}" if latest and 'action' in latest else ''
        eta = latest.get('etaSeconds', '') if latest and state == 'running' else ''
        lines.append(f"{job['name'][:24]:24} {job['kind']:8} {job['pid']:>7} {state:8} {wall:>9} "
                     f"{job.get('peakRssMb', ''):>8} {str(job.get('exit', '')):>4} {done:>15} {eta!s:>7}  "
                     f"{(job.get('lastLines') or [''])[-1][:50]}")
    return '\n'.join(lines)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    start = commands.add_parser('run')
    start.add_argument('--name', required=True)
    start.add_argument('--kind', choices=('replay', 'capture', 'test'), required=True)
    start.add_argument('--wait', action='store_true', help='Wait for a running expensive job instead of refusing')
    start.add_argument('--log', type=Path)
    start.add_argument('cmd', nargs=argparse.REMAINDER)
    show = commands.add_parser('status')
    show.add_argument('--last', type=int, default=20)
    held = commands.add_parser('lease')
    held.add_argument('--extend', type=float, metavar='MINUTES')
    held.add_argument('--holder')
    held.add_argument('--clear', action='store_true')
    args = parser.parse_args(argv)
    if args.command == 'lease':
        valid, message = lease(extend_minutes=args.extend, holder=args.holder, clear=args.clear)
        print(message)
        return 0 if valid else LEASE_EXPIRED
    if args.command == 'status':
        print(status(args.last))
        return 0
    command = args.cmd[1:] if args.cmd[:1] == ['--'] else args.cmd
    if not command:
        parser.error('Give the command after --')
    return run(args.name, args.kind, command, wait=args.wait, log=args.log)


if __name__ == '__main__':
    raise SystemExit(main())
