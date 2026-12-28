#!/usr/bin/env python3
"""Run expensive development jobs one at a time and record what they cost.

  dev_job.py run --name NAME --kind replay|capture|test [--wait] [--log FILE] -- CMD ...
  dev_job.py status [--last N]
  dev_job.py lease [--extend MINUTES --holder NAME | --clear]
  dev_job.py watchdog [--grace-minutes M] [--stop-pattern REGEX ...] [--checkpoint DIR]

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
writes its hand-back. A job that is running when the lease expires is
terminated (its whole process group) and ends with exit 75. Without the file
nothing changes.

On Windows the same commands and locks apply. A job object stands in for the
process group and counts the CPU time of the whole tree. Windows does not give
the tree's peak resident memory there: ``peakRssMb`` is null and
``peakCommitMb`` is the largest committed memory of any one process.

``watchdog`` is the part that does not depend on anyone's cooperation: a
detached process that waits for the lease to expire, saves a checkpoint of the
working tree (status, diff, untracked source files), waits a grace period for
agents to stop by themselves, and then terminates every process whose command
line matches a ``--stop-pattern`` (the agents' host process). It exits when the
lease is cleared.
"""
from __future__ import annotations

import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time

if os.name == 'nt':
    import ctypes
    from ctypes import wintypes
    import msvcrt
else:
    import fcntl
    import resource

ROOT = Path(__file__).resolve().parents[1]
STATUS_DIR = ROOT / 'testcases' / 'outputs' / 'dev-jobs'
EXPENSIVE = ('replay', 'capture')
# Output of a job may hold anything; a Windows code page must not end the run over one character.
TEXT = {'encoding': 'utf-8', 'errors': 'replace'} if os.name == 'nt' else {}


def _lock(stream, *, wait=False):
    """Take the exclusive lock of an open file; closing the file releases it. False: held, and not waiting."""
    if os.name == 'nt':
        while True:
            # A Windows byte lock also bars reading those bytes, so it sits far past the holder's text.
            os.lseek(stream.fileno(), 1 << 30, os.SEEK_SET)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                return True
            except OSError:
                if not wait:
                    return False
                time.sleep(.01)
    try:
        fcntl.flock(stream, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


if os.name == 'nt':
    _kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    for _name, _result, _arguments in (
            ('OpenProcess', wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)),
            ('WaitForSingleObject', wintypes.DWORD, (wintypes.HANDLE, wintypes.DWORD)),
            ('CloseHandle', wintypes.BOOL, (wintypes.HANDLE,)),
            ('CreateJobObjectW', wintypes.HANDLE, (ctypes.c_void_p, wintypes.LPCWSTR)),
            ('AssignProcessToJobObject', wintypes.BOOL, (wintypes.HANDLE, wintypes.HANDLE)),
            ('TerminateJobObject', wintypes.BOOL, (wintypes.HANDLE, wintypes.UINT)),
            ('QueryInformationJobObject', wintypes.BOOL, (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                          wintypes.DWORD, ctypes.c_void_p))):
        getattr(_kernel, _name).restype = _result
        getattr(_kernel, _name).argtypes = _arguments

    class _Accounting(ctypes.Structure):    # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION, times in 100 ns
        _fields_ = [('user', ctypes.c_int64), ('system', ctypes.c_int64), ('periodUser', ctypes.c_int64),
                    ('periodSystem', ctypes.c_int64), ('faults', wintypes.DWORD), ('processes', wintypes.DWORD),
                    ('active', wintypes.DWORD), ('terminated', wintypes.DWORD)]

    class _Limits(ctypes.Structure):        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [('processTime', ctypes.c_int64), ('jobTime', ctypes.c_int64), ('flags', wintypes.DWORD),
                    ('minimumSet', ctypes.c_size_t), ('maximumSet', ctypes.c_size_t), ('activeLimit', wintypes.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD),
                    ('io', ctypes.c_uint64 * 6), ('processMemory', ctypes.c_size_t), ('jobMemory', ctypes.c_size_t),
                    ('peakProcessMemory', ctypes.c_size_t), ('peakJobMemory', ctypes.c_size_t)]

    def _job_of(process):
        """A job object holding ``process`` and every process it starts from now on."""
        job = _kernel.CreateJobObjectW(None, None)
        if not job or not _kernel.AssignProcessToJobObject(job, int(process._handle)):
            error = ctypes.WinError(ctypes.get_last_error())
            if process.poll() is None:      # it cannot be stopped or counted as a tree: do not run it
                process.kill()
                raise error
        return job

    def _job_usage(job):
        accounting, limits = _Accounting(), _Limits()
        usage = {'peakRssMb': None, 'peakCommitMb': None, 'userCpuSeconds': None, 'systemCpuSeconds': None}
        if not _kernel.QueryInformationJobObject(job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None) \
                or not accounting.processes:        # the job never held the process: nothing was measured
            return usage
        usage['userCpuSeconds'] = round(accounting.user / 1e7, 1)
        usage['systemCpuSeconds'] = round(accounting.system / 1e7, 1)
        if _kernel.QueryInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits), None):
            usage['peakCommitMb'] = round(limits.peakProcessMemory / 2**20, 1)
        return usage


def _append(row, directory=None):
    directory = Path(directory or STATUS_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / 'status.jsonl', 'a') as stream:
        _lock(stream, wait=True)
        stream.write(json.dumps(row, separators=(',', ':')) + '\n')
        stream.flush()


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
        # The Windows wall clock steps in 16 ms, within which two tickets of one process would share a name.
        stamp = time.perf_counter_ns() if os.name == 'nt' else time.time_ns()
        ticket = directory / 'queue' / f'{stamp:020d}-{os.getpid()}'
        ticket.write_text(name)
    try:
        while True:
            queue = _queue(directory)
            first = not queue or queue[0] == ticket
            if first and _lock(stream):
                break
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


def _stop_group(pid, grace_seconds=10., job=None):
    """Terminate a process group: SIGTERM, then SIGKILL for what is left after ``grace_seconds``.
    Windows has no signal to ask with: the job object ends its whole tree at once."""
    if job is not None:
        _kernel.TerminateJobObject(job, 1)
        return
    for sign in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pid, sign)
        except OSError:
            return
        deadline = time.time() + grace_seconds
        while time.time() < deadline:
            try:
                os.killpg(pid, 0)
            except OSError:
                return
            time.sleep(.1)


def run(name, kind, command, *, wait=False, log=None, directory=None, lease_poll_seconds=15.):
    valid, message = lease(directory)
    if not valid:
        raise SystemExit(f'dev_job: {message}')
    lock = acquire(name, wait=wait, directory=directory) if kind in EXPENSIVE else None
    valid, message = lease(directory)       # the lease may have ended while this job waited its turn
    if not valid:
        if lock is not None:
            lock.close()
        raise SystemExit(f'dev_job: {message}')
    log_path = Path(log) if log else Path(directory or STATUS_DIR) / f'{name}.log'
    log_path.parent.mkdir(parents=True, exist_ok=True)
    progress_path = Path(directory or STATUS_DIR) / f'{name}.progress.jsonl'
    start = time.time()
    tail = deque(maxlen=3)
    stopped = threading.Event()
    done = threading.Event()
    with open(log_path, 'a', **TEXT) as out:
        environment = {**os.environ, 'DEV_JOB_PROGRESS': str(progress_path), 'PYTHONUNBUFFERED': '1'}
        # Its own process group, so that an expired lease stops the job and everything it started.
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                   env=environment, start_new_session=True, **TEXT)
        job = _job_of(process) if os.name == 'nt' else None
        _append({'event': 'start', 'name': name, 'kind': kind, 'pid': process.pid, 'start': start,
                 'command': command, 'log': str(log_path), 'progress': str(progress_path)}, directory)

        def watch():
            while not done.wait(lease_poll_seconds):
                if not lease(directory)[0]:
                    stopped.set()
                    _stop_group(process.pid, job=job)
                    return

        threading.Thread(target=watch, daemon=True).start()
        for line in process.stdout:
            out.write(line)
            out.flush()
            if line.strip():
                tail.append(line.rstrip()[:200])
        code = process.wait()
        done.set()
        if stopped.is_set():
            code = LEASE_EXPIRED
            out.write('dev_job: stopped, the supervision lease expired\n')
            tail.append('dev_job: stopped, the supervision lease expired')
    if os.name != 'nt':
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        # ru_maxrss is bytes on macOS and kilobytes on Linux.
        peak = usage.ru_maxrss if sys.platform == 'darwin' else usage.ru_maxrss * 1024
        cost = {'peakRssMb': round(peak / 2**20, 1),
                'userCpuSeconds': round(usage.ru_utime, 1), 'systemCpuSeconds': round(usage.ru_stime, 1)}
    else:
        cost = _job_usage(job)
        _kernel.CloseHandle(job)
    end = time.time()
    _append({'event': 'end', 'name': name, 'kind': kind, 'pid': process.pid, 'start': start, 'end': end,
             'exit': code, 'wallSeconds': round(end - start, 1), **cost,
             'lastLines': list(tail), 'lastProgress': _latest_progress(progress_path),
             **({'stoppedByLease': True} if stopped.is_set() else {})}, directory)
    if lock is not None:
        lock.close()
    return code


def checkpoint(target, root=ROOT):
    """Save what an interrupted session leaves in the tree: status, the full diff, untracked source files."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)

    def git(*args):
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, check=False).stdout

    (target / 'head.txt').write_bytes(git('rev-parse', 'HEAD') + git('status', '--short', '--branch'))
    (target / 'tree.diff').write_bytes(git('diff', '--binary', 'HEAD'))
    others = [name for name in git('ls-files', '--others', '--exclude-standard', '-z').decode().split('\0') if name]
    (target / 'untracked.txt').write_text('\n'.join(others) + '\n')
    if others:
        subprocess.run(['tar', '-C', str(root), '-cf', str(target / 'untracked.tar'), *others], check=False)
    return target


def _matching(patterns):
    """(pid, command) of live processes whose command line matches one of ``patterns``; never this process."""
    listing = ['ps', '-axo', 'pid=,command=']
    if os.name == 'nt':
        listing = ['powershell', '-NoProfile', '-Command',
                   'Get-CimInstance Win32_Process | ForEach-Object { "$($_.ProcessId) $($_.CommandLine)" }']
    rows = subprocess.run(listing, capture_output=True, text=True, check=False, **TEXT).stdout
    # A Windows virtual environment's python.exe is a launcher: the parent with this command line is this process.
    own = {os.getpid()} if os.name != 'nt' else {os.getpid(), os.getppid()}
    found = []
    for row in rows.splitlines():
        pid, _, command = row.strip().partition(' ')
        mine = pid.isdigit() and int(pid) in own and (int(pid) == os.getpid() or 'watchdog' in command)
        if pid.isdigit() and not mine and any(re.search(p, command) for p in patterns):
            found.append((int(pid), command.strip()))
    return found


def watchdog(directory=None, *, grace_minutes=10., patterns=(), checkpoint_dir=None, poll_seconds=30., root=ROOT):
    """Wait for the lease to expire, checkpoint, wait the grace period, then stop the matching processes."""
    directory = Path(directory or STATUS_DIR)
    log = directory / 'watchdog.log'

    def note(text):
        with open(log, 'a') as stream:
            stream.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {text}\n')

    note(f'watching pid {os.getpid()} grace {grace_minutes} min patterns {list(patterns)}')
    expired_at = None
    while True:
        if not (directory / 'supervision-lease.json').exists():
            note('lease cleared: watchdog ends without stopping anything')
            return 'cleared'
        valid, message = lease(directory)
        if valid:
            if expired_at is not None:
                note('lease renewed during the grace period: nothing stopped')
            expired_at = None
        elif expired_at is None:
            expired_at = time.time()
            saved = checkpoint(Path(checkpoint_dir or directory / 'checkpoints') / time.strftime('%Y%m%d-%H%M%S'), root)
            note(f'{message} Checkpoint of the working tree: {saved}')
        elif time.time() - expired_at >= 60. * grace_minutes:
            stopped = _matching(patterns)
            for pid, command in stopped:
                note(f'stopping pid {pid}: {command[:160]}')
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError as error:
                    note(f'pid {pid}: {error}')
            saved = checkpoint(Path(checkpoint_dir or directory / 'checkpoints') / time.strftime('%Y%m%d-%H%M%S'), root)
            note(f'stopped {len(stopped)} process(es) after the grace period. Final checkpoint: {saved}. '
                 'Nothing resumes by itself.')
            return 'stopped'
        time.sleep(poll_seconds)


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
        peak = job.get('peakRssMb')
        lines.append(f"{job['name'][:24]:24} {job['kind']:8} {job['pid']:>7} {state:8} {wall:>9} "
                     f"{'' if peak is None else peak:>8} {str(job.get('exit', '')):>4} {done:>15} {eta!s:>7}  "
                     f"{(job.get('lastLines') or [''])[-1][:50]}")
    return '\n'.join(lines)


def _alive(pid):
    if os.name == 'nt':
        # os.kill(pid, 0) is Ctrl+C on Windows: ask the process itself whether it has ended.
        handle = _kernel.OpenProcess(0x00100000, False, pid)       # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() == 5                    # access denied: it exists
        try:
            return _kernel.WaitForSingleObject(handle, 0) == 0x102  # timeout: still running
        finally:
            _kernel.CloseHandle(handle)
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
    guard = commands.add_parser('watchdog')
    guard.add_argument('--grace-minutes', type=float, default=10.)
    guard.add_argument('--stop-pattern', action='append', default=[],
                       help='Regular expression of a process command line to terminate after the grace period')
    guard.add_argument('--checkpoint', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'watchdog':
        watchdog(grace_minutes=args.grace_minutes, patterns=args.stop_pattern, checkpoint_dir=args.checkpoint)
        return 0
    if args.command == 'lease':
        valid, message = lease(extend_minutes=args.extend, holder=args.holder, clear=args.clear)
        print(message)
        return 0 if valid else LEASE_EXPIRED
    if args.command == 'status':
        if os.name == 'nt':
            sys.stdout.reconfigure(errors='replace')
        print(status(args.last))
        return 0
    command = args.cmd[1:] if args.cmd[:1] == ['--'] else args.cmd
    if not command:
        parser.error('Give the command after --')
    return run(args.name, args.kind, command, wait=args.wait, log=args.log)


if __name__ == '__main__':
    raise SystemExit(main())
