"""Windows stand-in for the peak memory the engine reads through resource.getrusage (KiB, as on Linux)."""
from types import SimpleNamespace

import psutil

RUSAGE_SELF = 0


def getrusage(who):
    return SimpleNamespace(ru_maxrss=psutil.Process().memory_info().peak_wset // 1024)
