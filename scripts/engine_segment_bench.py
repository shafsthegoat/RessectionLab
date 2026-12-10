#!/usr/bin/env python3
"""Time recorded engine actions on a saved package and prove every state id is unchanged.

  engine_segment_bench.py PACKAGE --start N --count K [--from source|checkpoint|cache]
                          [--checkpoint PACKAGE] [--cache ROOT] [--profile OUT.prof]
                          [--json OUT.json] [--top 40]

PACKAGE is a saved .ressectionlab whose selected branch holds the recorded
actions; the expected state id after each action comes from its receipt
(PACKAGE with .json, rows ``index``/``stateAfter``) and from the branch record's
endpoint. The engine is placed at position N in one of three ways:

  source      replay actions 1..N from the intact scene (untimed, every id checked);
  checkpoint  take the full saved state of another package on the same branch whose
              checkpoint position is N (``--checkpoint``; its actions must be a prefix);
  cache       read position N from a verified-cache entry (``--cache`` ROOT, the
              directory holding ``verified/``), admitted provisionally when the
              implementation has changed since the entry was sealed.

Then actions N+1..N+K are re-executed with ``SurgicalEngine.step``, each timed,
and each resulting ``state_id`` is compared with the recorded one. Any mismatch
or refusal exits with status 1 after printing the first differing position. The
id equality is the correctness oracle for engine optimisations. ``--profile``
runs the timed segment under cProfile and prints the top functions.
"""
from __future__ import annotations

import argparse
import cProfile
import io
import json
from pathlib import Path
import pstats
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]


def expected_ids(package, record):
    """Recorded state id after each position: receipt rows, the parent, and the record's endpoint."""
    ids = {len(record['actions']): record['stateId']}
    receipt = Path(package).with_suffix('.json')
    if receipt.exists():
        data = json.loads(receipt.read_text())
        parent = data.get('parent') or {}
        if 'position' in parent and 'stateId' in parent:
            ids[parent['position']] = parent['stateId']
        for row in data.get('actions', []):
            ids[row['index']] = row['stateAfter']
    return ids


def load_package(package):
    from resectionlab.imaging import read_case_artifacts
    from resectionlab.surgical_environment import load_environment
    toolbox = read_case_artifacts(Path(package))['surgical_toolbox']
    branch = toolbox['branchId']
    record = toolbox['branches'][branch]
    scene = load_environment(Path(package), branch_id=branch)
    return scene, record, branch


def _engine_options(scene, record):
    options = {}
    if 'protectionContract' in record:
        from resectionlab.surgical_rl_protection import restore_protection_contract
        protection, config = restore_protection_contract(scene, record['protectionContract'])
        options = {'protection': protection, 'guard_config': config}
    if 'cranialStagesContract' in record:
        options['cranial_stages'] = record['cranialStagesContract']
    return options


class Mismatch(Exception):
    pass


def _check(engine, position, expected):
    want = expected.get(position)
    if want is not None and engine.state_id != want:
        raise Mismatch(f'state id differs at position {position}: {engine.state_id} != {want}')
    return want is not None


def _step(engine, action, historical, index, legacy, *, record=None):
    engine._restoring_legacy_guard_partial = historical or index in legacy
    try:
        if record is not None and engine._configures_tissue_v4(action):
            return engine._step_recorded(action, stored_surface_green=engine._recorded_surface_green(record))
        return engine.step(action)
    finally:
        engine.__dict__.pop('_restoring_legacy_guard_partial', None)


def start_from_source(scene, record, start, expected, progress=None):
    from resectionlab.surgical_engine import SurgicalEngine
    engine = SurgicalEngine(scene, **_engine_options(scene, record))
    _check(engine, 0, expected)
    legacy, historical = set(record.get('legacyGuardPartialActions', [])), 'hardConstraintPolicy' not in record
    for index, action in enumerate(record['actions'][:start]):
        outcome = _step(engine, action, historical, index, legacy, record=record)
        if outcome['status'] == 'rejected':
            raise Mismatch(f'recorded action {index + 1} was refused: {outcome.get("reason")}')
        _check(engine, index + 1, expected)
        if progress is not None:
            progress(index + 1)
    return engine


def start_from_state(scene, record, position, state, expected, history=None):
    """An engine at ``position`` holding ``state``, built exactly as a verified-cache restore builds it."""
    from resectionlab.surgical_engine import SurgicalEngine
    engine = SurgicalEngine(scene, **_engine_options(scene, record))
    engine.state = state
    engine.actions = json.loads(json.dumps(record['actions'][:position], allow_nan=False))
    engine.history = list(history or [])
    if not _check(engine, position, expected):
        raise Mismatch(f'no recorded state id at start position {position}')
    return engine


def start_from_checkpoint(scene, record, checkpoint_package, expected):
    from resectionlab.imaging import read_case_artifacts
    toolbox = read_case_artifacts(Path(checkpoint_package))['surgical_toolbox']
    saved = toolbox['branches'][toolbox['branchId']]
    checkpoint = saved['checkpoint']
    position = checkpoint['position']
    if saved['actions'] != record['actions'][:position] or saved['sceneId'] != record['sceneId']:
        raise Mismatch('the checkpoint package is not on the recorded branch')
    if checkpoint['stateId'] != saved['stateId']:
        raise Mismatch('checkpoint state id differs from its record')
    expected = {**expected}
    expected.setdefault(position, checkpoint['stateId'])
    return start_from_state(scene, record, position, checkpoint['state'], expected), position


def start_from_cache(scene, record, start, cache_root, expected):
    from resectionlab.surgical_engine import SurgicalEngine
    from resectionlab.surgical_verified_cache import VerifiedSurgicalCache
    cache = VerifiedSurgicalCache(Path(cache_root) / 'verified')
    engine = cache.restore(SurgicalEngine, scene, record, position=start, provisional=True)
    if engine is None:
        raise Mismatch(f'cache miss: {cache.last_miss}')
    engine.__dict__.pop('_provisional', None)
    if not _check(engine, start, expected):
        raise Mismatch(f'no recorded state id at start position {start}')
    return engine, cache.last_hit


def run_segment(engine, record, start, count, expected, *, profiler=None, labels=None, echo=None):
    """Re-execute recorded actions start+1..start+count; return one timing row per action."""
    legacy, historical = set(record.get('legacyGuardPartialActions', [])), 'hardConstraintPolicy' not in record
    rows = []
    for index in range(start, min(start + count, len(record['actions']))):
        action = record['actions'][index]
        if profiler is not None:
            profiler.enable()
        begin = perf_counter()
        outcome = _step(engine, action, historical, index, legacy, record=record)
        wall = perf_counter() - begin
        if profiler is not None:
            profiler.disable()
        position = index + 1
        row = {'position': position, 'operation': action['operation'], 'slot': action['slot'],
               'label': (labels or {}).get(position), 'status': outcome['status'], 'wallSeconds': round(wall, 4),
               'simulatedSeconds': outcome.get('elapsedSeconds')}
        rows.append(row)
        if echo is not None:
            echo(row)
        if outcome['status'] == 'rejected':
            raise Mismatch(f'recorded action {position} was refused: {outcome.get("reason")}')
        if len(engine.actions) != position:
            raise Mismatch(f'engine position {len(engine.actions)} after recorded action {position}')
        row['idChecked'] = _check(engine, position, expected)
    return rows


def _labels(package):
    receipt = Path(package).with_suffix('.json')
    if not receipt.exists():
        return {}
    return {row['index']: row['label'] for row in json.loads(receipt.read_text()).get('actions', [])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('package', type=Path)
    parser.add_argument('--start', type=int, help='Position to start from (default: the checkpoint position, else 0)')
    parser.add_argument('--count', type=int)
    parser.add_argument('--segments', help='With --from cache: several START:COUNT segments, comma separated, '
                                           'each restored from the cache in this one process')
    parser.add_argument('--from', dest='origin', choices=('source', 'checkpoint', 'cache'), default='source')
    parser.add_argument('--checkpoint', type=Path)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--profile', type=Path, help='Write cProfile stats of the timed segment here')
    parser.add_argument('--top', type=int, default=40)
    parser.add_argument('--json', type=Path, help='Write the timing rows and summary here')
    parser.add_argument('--quiet', action='store_true')
    args = parser.parse_args(argv)
    if args.segments:
        if args.origin != 'cache':
            parser.error('--segments needs --from cache')
        segments = [tuple(map(int, item.split(':'))) for item in args.segments.split(',')]
    else:
        if args.count is None:
            parser.error('give --count or --segments')
        segments = [(args.start, args.count)]
    begin = perf_counter()
    scene, record, branch = load_package(args.package)
    expected = expected_ids(args.package, record)
    labels = _labels(args.package)
    loaded = perf_counter() - begin
    profiler = cProfile.Profile() if args.profile else None
    echo = None if args.quiet else (lambda row: print(
        f"{row['position']:5d} {row['wallSeconds']:9.3f}s {row['status']:9} {row['operation']:9} "
        f"{(row['label'] or '')[:64]}", flush=True))
    rows, summaries = [], []
    for requested, count in segments:
        hit = None
        begin = perf_counter()
        try:
            if args.origin == 'checkpoint':
                if args.checkpoint is None:
                    parser.error('--from checkpoint needs --checkpoint PACKAGE')
                engine, start = start_from_checkpoint(scene, record, args.checkpoint, expected)
                if requested is not None and requested != start:
                    parser.error(f'the checkpoint is at position {start}')
            elif args.origin == 'cache':
                if args.cache is None or requested is None:
                    parser.error('--from cache needs --cache ROOT and --start N')
                start = requested
                engine, hit = start_from_cache(scene, record, start, args.cache, expected)
            else:
                start = requested or 0
                engine = start_from_source(scene, record, start, expected)
            placed = perf_counter() - begin
            segment = run_segment(engine, record, start, count, expected, profiler=profiler, labels=labels, echo=echo)
        except Mismatch as error:
            print('MISMATCH:', error, flush=True)
            return 1
        del engine
        rows.extend(segment)
        walls = sorted(row['wallSeconds'] for row in segment)
        summary = {'start': start, 'count': len(segment), 'placeSeconds': round(placed, 2),
                   'totalSeconds': round(sum(walls), 3), 'medianSeconds': walls[len(walls) // 2] if walls else None,
                   'idsChecked': sum(bool(row.get('idChecked')) for row in segment), 'allIdsEqual': True,
                   **({'cacheHit': hit} if hit else {})}
        summaries.append(summary)
        print(json.dumps(summary), flush=True)
    summary = {'package': str(args.package), 'branch': branch, 'origin': args.origin, 'loadSeconds': round(loaded, 2),
               'totalSeconds': round(sum(row['wallSeconds'] for row in rows), 3), 'actions': len(rows),
               'idsChecked': sum(bool(row.get('idChecked')) for row in rows), 'allIdsEqual': True,
               'segments': summaries}
    print(json.dumps({k: v for k, v in summary.items() if k != 'segments'}), flush=True)
    if profiler is not None:
        profiler.dump_stats(args.profile)
        for order in ('tottime', 'cumulative'):
            stream = io.StringIO()
            pstats.Stats(profiler, stream=stream).sort_stats(order).print_stats(args.top)
            text = stream.getvalue()
            args.profile.with_suffix(f'.{order}.txt').write_text(text)
    if args.json:
        args.json.write_text(json.dumps({'summary': summary, 'rows': rows}, indent=1) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
