"""Bounded process supervision and diagnostic collection for POC model attempts."""

import ctypes
import errno
from functools import cache
import json
import os
import selectors
import signal
import subprocess
import time
from typing import NamedTuple


MAX_LOG_BYTES = 8 * 1024**2
LOG_HEAD_BYTES = MAX_LOG_BYTES // 2
LOG_TAIL_BYTES = MAX_LOG_BYTES - LOG_HEAD_BYTES
TRUNCATION = b"\n[Worker log truncated: keeping the beginning and end.]\n"
MPS_PREFIX = b"RESECTIONLAB_MPS_MEMORY "
MEMORY_LIMIT_BYTES = 8 * 1024**3


class _AttemptLog:
    def __init__(self, stream):
        self.stream = stream
        self.head = 0
        self.tail = bytearray()
        self.bytes_seen = 0

    def append(self, chunk):
        self.bytes_seen += len(chunk)
        head = chunk[:LOG_HEAD_BYTES - self.head]
        self.stream.write(head)
        self.head += len(head)
        self.tail.extend(chunk[len(head):])
        if len(self.tail) > LOG_TAIL_BYTES:
            del self.tail[:-LOG_TAIL_BYTES]

    def finish(self):
        if self.bytes_seen > MAX_LOG_BYTES:
            self.stream.write(TRUNCATION)
            del self.tail[:len(TRUNCATION)]
        self.stream.write(self.tail)


class _PipeSelector(selectors.SelectSelector):
    """Windows' select takes only sockets, so its pipes are polled."""
    def select(self, timeout=None):
        import msvcrt
        deadline, waiting = time.monotonic() + timeout, ctypes.c_ulong()
        while True:  # a broken pipe is ready too: reading it returns the end of the log
            ready = [(key, key.events) for key in self.get_map().values()
                     if not ctypes.windll.kernel32.PeekNamedPipe(ctypes.c_void_p(msvcrt.get_osfhandle(key.fd)), None, 0,
                                                                 None, ctypes.byref(waiting), None) or waiting.value]
            if ready or time.monotonic() >= deadline:
                return ready
            time.sleep(0.02)


class WorkerResult(NamedTuple):
    exit_code: int
    failure: str | None
    peak_rss: int
    log_truncated: bool
    peak_footprint: int | None


class _DarwinRusageV0(ctypes.Structure):
    """Darwin sys/resource.h rusage_info_v0, in ABI field order."""
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [
        (name, ctypes.c_uint64) for name in (
            "user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins",
            "wired_size", "resident_size", "phys_footprint", "proc_start_abstime", "proc_exit_abstime",
        )
    ]


@cache
def _darwin_rusage():
    function = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True).proc_pid_rusage
    function.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(_DarwinRusageV0)]
    function.restype = ctypes.c_int
    return function


def _darwin_footprint(pid):
    usage = _DarwinRusageV0()
    if _darwin_rusage()(pid, 0, ctypes.byref(usage)) != 0:
        error = ctypes.get_errno()
        if error == errno.ESRCH:  # Process exited between the two samples.
            return 0
        raise OSError(error, os.strerror(error))
    return usage.phys_footprint


def _family_memory(worker_pid, measure_footprint):
    # Include child SynthStrip processes. Shared Metal allocations are separate.
    if os.name == "nt":
        import psutil
        try:
            worker = psutil.Process(worker_pid)
            return sum(process.memory_info().rss for process in [worker, *worker.children(recursive=True)]), None
        except psutil.NoSuchProcess:  # exited while it was sampled
            return 0, None
    listing = subprocess.run(["ps", "-axo", "pid=,ppid=,rss="], capture_output=True,
                             text=True, check=True, timeout=2)
    rows = [list(map(int, line.split())) for line in listing.stdout.splitlines() if line.strip()]
    family = {worker_pid}
    for _ in range(5):
        family |= {pid for pid, parent, _ in rows if parent in family}
    rss = sum(rss * 1024 for pid, _, rss in rows if pid in family)
    footprint = sum(_darwin_footprint(pid) for pid in family) if measure_footprint else None
    return rss, footprint


def _start_group(command, **options):
    """Start a worker so that _terminate_group also ends every helper it leaves behind."""
    if os.name != "nt":
        return subprocess.Popen(command, start_new_session=True, **options)
    import psutil
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    process = subprocess.Popen(command, creationflags=4, **options)  # suspended until it is in the job
    process.job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
    if not kernel.AssignProcessToJobObject(process.job, ctypes.c_void_p(int(process._handle))):
        process.kill()
        raise ctypes.WinError(ctypes.get_last_error())
    psutil.Process(process.pid).resume()
    return process


def _terminate_group(process):
    if os.name == "nt":
        ctypes.WinDLL("kernel32").TerminateJobObject(process.job, 1)
        process.wait(timeout=5)
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    # A descendant can ignore TERM after the group leader has already exited.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(timeout=5)


def _drain(selector, attempt_log, timeout):
    for event, _ in selector.select(timeout):
        data = os.read(event.fd, 64 * 1024)
        if data:
            attempt_log.append(data)
        else:
            selector.unregister(event.fd)


def _drain_for(selector, attempt_log, seconds):
    deadline = time.monotonic() + seconds
    while selector.get_map() and (remaining := deadline - time.monotonic()) > 0:
        _drain(selector, attempt_log, remaining)


def supervise_worker(command, environment, log_path, *, timeout, cancelled, measure_footprint=False):
    deadline = time.monotonic() + timeout
    next_sample = 0.0
    peak_rss = 0
    peak_footprint = None
    failure = None
    with log_path.open("wb") as stream:
        attempt_log = _AttemptLog(stream)
        process = _start_group(command, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            with process.stdout as pipe, (_PipeSelector if os.name == "nt" else selectors.DefaultSelector)() as log_ready:
                os.set_blocking(pipe.fileno(), False)
                log_ready.register(pipe, selectors.EVENT_READ)
                while process.poll() is None:
                    now = time.monotonic()
                    if now >= next_sample:
                        if cancelled():
                            failure = "cancelled"
                            break
                        try:
                            rss, footprint = _family_memory(process.pid, measure_footprint)
                        except OSError as error:
                            attempt_log.append(f"Could not measure model memory: {error}\n".encode())
                            failure = "memory_monitor_unavailable"
                            break
                        peak_rss = max(peak_rss, rss)
                        if footprint is not None:
                            peak_footprint = max(peak_footprint or 0, footprint)
                        if max(peak_rss, peak_footprint or 0) > MEMORY_LIMIT_BYTES:
                            failure = "memory_budget_exceeded"
                            break
                        next_sample = time.monotonic() + 0.5
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        failure = "time_budget_exceeded"
                        break
                    _drain(log_ready, attempt_log, max(0, min(remaining, next_sample - time.monotonic())))
                if not failure:
                    _drain_for(log_ready, attempt_log, 1)
                inherited_pipe = not failure and bool(log_ready.get_map())
                # The worker owns a session. Clean up even if helpers closed
                # stdout already, and drain any bytes buffered before exit.
                _terminate_group(process)
                _drain_for(log_ready, attempt_log, 1)
                if inherited_pipe:
                    attempt_log.append(b"\n[Worker exited with an inherited log pipe; cleaned up its process group.]\n")
                if log_ready.get_map():
                    attempt_log.append(b"[Log pipe still open after process-group cleanup; stopped draining.]\n")
        except BaseException as error:
            _terminate_group(process)
            if isinstance(error, subprocess.SubprocessError):
                raise RuntimeError(f"Could not monitor model worker; inspect {log_path}") from error
            raise
        finally:
            attempt_log.finish()
    return WorkerResult(process.returncode, failure, peak_rss, attempt_log.bytes_seen > MAX_LOG_BYTES, peak_footprint)


def mps_samples(log_path):
    """Read small complete diagnostic lines, even if an ordinary line is huge."""
    latest = None
    remaining = MAX_LOG_BYTES
    starts_line = True
    with log_path.open("rb") as log:
        while remaining and (chunk := log.readline(min(remaining, 4096))):
            remaining -= len(chunk)
            complete = chunk.endswith(b"\n")
            if starts_line and complete and chunk.startswith(MPS_PREFIX):
                try:
                    value = json.loads(chunk[len(MPS_PREFIX):])
                except (ValueError, RecursionError):
                    value = None
                if isinstance(value, dict) and set(value) == {
                    "tensor_bytes_max_sampled", "driver_bytes_max_sampled",
                } and all(type(count) is int and count >= 0 for count in value.values()):
                    latest = value
            starts_line = complete
    return latest
