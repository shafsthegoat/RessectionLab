#!/usr/bin/env python3
"""Measure RL environment reset, fork and step throughput on the generated sequential-task grid.

Run through the machine-wide job lock, once per numerical backend:

  RESSECTIONLAB_NUMERICAL_BACKEND=reference .venv/bin/python scripts/dev_job.py run --name bench-rl-ref \\
      --kind replay --wait -- .venv/bin/python scripts/bench_rl_env.py --output testcases/outputs/bench-rl/ref.json

Reports milliseconds per reset, fork and checkpoint restore, primitive steps per
second for the RL adapter and for the bare engine (with and without the
procedure policy, which decides whether the resident C++ executor may run),
the resident-call counter that shows whether it ran, and peak RSS. Writes
nothing outside ``--output``.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def primitives(task):
    """Every declared skill's primitives in inventory order (place becomes move once posed)."""
    actions = []
    for skill in task.skills:
        if skill.kind == 'prepare' and skill.radius == 1.5:
            actions.extend(copy.deepcopy(a) for a in skill.actions)
    posed = False
    for skill in task.skills:
        if skill.kind != 'work':
            continue
        for action in skill.actions:
            action = copy.deepcopy(action)
            if action['operation'] == 'place' and posed:
                action['operation'] = 'move'
            posed = posed or action['operation'] == 'place'
            actions.append(action)
    return actions


def timed(function, repeat):
    samples = []
    for _ in range(repeat):
        started = time.perf_counter()
        function()
        samples.append((time.perf_counter() - started) * 1000.)
    return {'medianMs': statistics.median(samples), 'maxMs': max(samples), 'n': repeat}


def engine_rate(engine, actions):
    started = time.perf_counter(); statuses = []
    for action in actions:
        statuses.append(engine.step(copy.deepcopy(action))['status'])
    wall = time.perf_counter() - started
    return {'steps': len(actions), 'stepsPerSecond': len(actions) / wall, 'statuses': statuses}


def env_episode(parent):
    """Worker entry: one fresh adapter episode; returns steps and wall time."""
    from resectionlab.surgical_sequential_task import SequentialPrimitiveAdapter, generated_task
    task = generated_task(parent)
    env = SequentialPrimitiveAdapter(task.scene)
    env.reset(seed=0)
    started = time.perf_counter(); steps = 0
    for action in primitives(task):
        if env._done:
            break
        env.step_action(action); steps += 1
    return {'parent': parent, 'steps': steps, 'seconds': time.perf_counter() - started}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--parents', type=int, nargs='+', default=[100, 101, 102, 103])
    parser.add_argument('--processes', type=int, default=4)
    args = parser.parse_args()
    from resectionlab import native_backend
    from resectionlab.surgical_engine import SurgicalEngine
    from resectionlab.surgical_rl_batch import ForkBatch, peak_rss_bytes, run_in_processes
    from resectionlab.surgical_scene import SurgicalScene
    from resectionlab.surgical_sequential_task import SequentialPrimitiveAdapter, generated_task

    task = generated_task(args.parents[0])
    actions = primitives(task)
    started = time.perf_counter()
    env = SequentialPrimitiveAdapter(task.scene)
    construct_ms = (time.perf_counter() - started) * 1000.
    report = {'schema': 'resectionlab.rl-env-benchmark.v1',
              'backend': {'requested': os.environ.get('RESSECTIONLAB_NUMERICAL_BACKEND', 'auto'),
                          'cppEnabled': native_backend.cpp_enabled()},
              'grid': {'shape': list(task.scene.shape), 'voxelMm3': float(task.scene.voxel_mm3)},
              'primitivesPerEpisode': len(actions), 'constructMs': construct_ms,
              'resetMs': timed(lambda: env.reset(seed=0), 10)}
    env.reset(seed=0)
    started = time.perf_counter(); steps = 0
    for action in actions:
        if env._done:
            break
        env.step_action(action); steps += 1
    wall = time.perf_counter() - started
    report['adapterEpisode'] = {'steps': steps, 'stepsPerSecond': steps / wall,
                                'tumorRemovedMm3': env.measurements['tumor_removed_mm3'],
                                'terminationReason': env.termination_reason}
    # Fork and in-memory restore at mid-episode.
    env.reset(seed=0)
    for action in actions[:len(actions) // 2]:
        env.step_action(action)
    point = env.checkpoint()
    report['forkMs'] = timed(env.fork, 20)
    report['restoreCheckpointMs'] = timed(lambda: env.restore_checkpoint(point), 20)
    started = time.perf_counter(); env.branch(len(env.attempts))
    report['replayBranchMs'] = (time.perf_counter() - started) * 1000.
    batch = ForkBatch(env, 4)
    started = time.perf_counter(); batch_steps = 0
    for action in actions[len(actions) // 2:]:
        results = batch.step([action] * 4)
        batch_steps += sum(r is not None for r in results)
    wall = time.perf_counter() - started
    report['forkBatchInOneProcess'] = {'forks': 4, 'steps': batch_steps, 'stepsPerSecond': batch_steps / wall,
                                       'parallel': False}
    # Bare engine: with the procedure policy (resident executor excluded) and without it.
    native_backend.reset_counters()
    report['bareEngineProcedureScene'] = engine_rate(SurgicalEngine(task.scene), actions)
    report['bareEngineProcedureScene']['residentActionCalls'] = native_backend._counters.get('residentActionCalls', 0)
    plain_scene = SurgicalScene(task.scene.labels, task.scene.affine, task.scene.regions, task.scene.source, {})
    native_backend.reset_counters()
    report['bareEnginePlainScene'] = engine_rate(SurgicalEngine(plain_scene), actions)
    report['bareEnginePlainScene']['residentActionCalls'] = native_backend._counters.get('residentActionCalls', 0)
    report['peakRssBytesMainProcess'] = peak_rss_bytes()
    started = time.perf_counter()
    rows = run_in_processes(env_episode, [(p,) for p in args.parents], args.processes)
    wall = time.perf_counter() - started
    total = sum(r['result']['steps'] for r in rows)
    report['processBatch'] = {'processes': args.processes, 'episodes': len(rows), 'steps': total,
                              'wallSeconds': wall, 'aggregateStepsPerSecond': total / wall, 'parallel': True,
                              'includesProcessStartAndImport': True,
                              'perWorkerPeakRssBytes': [r['peakRssBytes'] for r in rows]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps({k: report[k] for k in ('backend', 'resetMs', 'forkMs', 'adapterEpisode', 'processBatch')}, indent=1))


if __name__ == '__main__':
    main()
