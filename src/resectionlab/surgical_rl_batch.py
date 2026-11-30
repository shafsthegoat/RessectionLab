"""Batched rollouts over independent environment forks.

``ForkBatch`` steps N forks of one episode in a Python loop. That is batching
for bookkeeping and shared setup, not parallel execution: the engine is Python
under the GIL, so N forks in one process cost about N times one fork.
``run_in_processes`` is the parallel path: each worker process builds its own
environment from a picklable factory (scene caches are per process), so
throughput scales with cores until memory or the shared machine limits it.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import resource
import sys
import time


class ForkBatch:
    """N independent forks of ``env``'s current episode, stepped sequentially in one process."""

    def __init__(self, env, n):
        if type(n) is not int or n < 1:
            raise ValueError('ForkBatch needs a positive fork count')
        self.envs = [env.fork() for _ in range(n)]

    def step(self, actions):
        """One primitive per live fork; finished forks return None and are left untouched."""
        if len(actions) != len(self.envs):
            raise ValueError('One action per fork required')
        return [None if env._done or action is None else env.step_action(action)
                for env, action in zip(self.envs, actions)]

    @property
    def done(self):
        return all(env._done for env in self.envs)


def peak_rss_bytes():
    """Peak resident set size of this process (macOS reports bytes, Linux KiB)."""
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == 'darwin' else value * 1024)


def _worker(job):
    factory, arguments = job
    started = time.perf_counter()
    result = factory(*arguments)
    return {'result': result, 'wallSeconds': time.perf_counter() - started, 'peakRssBytes': peak_rss_bytes()}


def run_in_processes(factory, argument_list, processes):
    """Run ``factory(*arguments)`` for each entry in fresh ``spawn`` worker processes.

    ``factory`` must be a module-level function that builds its own
    environment and returns a small JSON-serializable summary.
    """
    context = multiprocessing.get_context('spawn')
    with ProcessPoolExecutor(max_workers=processes, mp_context=context) as pool:
        return list(pool.map(_worker, [(factory, tuple(arguments)) for arguments in argument_list]))
