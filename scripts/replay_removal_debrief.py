#!/usr/bin/env python3
"""Re-execute recorded actions from a checkpoint, check every state id, and debrief the removal field.

  replay_removal_debrief.py PACKAGE --checkpoint CHECKPOINT --json OUT.json

The engine starts from CHECKPOINT's embedded state (``engine_segment_bench.start_from_checkpoint``;
its actions must be a prefix of PACKAGE's branch) and re-executes every later recorded action of
PACKAGE with the bench's own step and id check, so it is the same replay proof as
``engine_segment_bench.py --from checkpoint``. In addition ``removal_debrief.RemovalDebrief``
(analysis only; it reads state) records per action the tissue swept and removed under the sub-cell
removal field once the recording has declared it. Exit status 1 on the first differing id or refusal.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]


def main(argv=None):
    from engine_segment_bench import Mismatch, _check, _step, expected_ids, load_package, start_from_checkpoint
    from resectionlab import surgical_removal_field as removal_field
    from removal_debrief import RemovalDebrief
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--json', type=Path, required=True)
    args = parser.parse_args(argv)
    begin = perf_counter()
    scene, record, branch = load_package(args.package)
    expected = expected_ids(args.package, record)
    engine, start = start_from_checkpoint(scene, record, args.checkpoint, expected)
    loaded = perf_counter() - begin
    legacy, historical = set(record.get('legacyGuardPartialActions', [])), 'hardConstraintPolicy' not in record
    debrief, rows, checked, failure = None, [], 0, None
    try:
        from dev_job import progress
    except ImportError:
        progress = None
    began = perf_counter()
    try:
        for index in range(start, len(record['actions'])):
            if debrief is None and removal_field.enabled(engine):
                debrief = RemovalDebrief(engine)
            if debrief is not None:
                debrief.begin_action()
            t = perf_counter()
            try:
                outcome = _step(engine, record['actions'][index], historical, index, legacy, record=record)
            finally:
                row = debrief.end_action() if debrief is not None else None
            position = index + 1
            if outcome['status'] == 'rejected':
                raise Mismatch(f'recorded action {position} was refused: {outcome.get("reason")}')
            checked += int(_check(engine, position, expected))
            rows.append({'position': position, 'wallSeconds': round(perf_counter() - t, 4),
                         **({'removal': {k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()}}
                            if row and (row['activeSubsteps'] or row['sweptMm3']) else {})})
            if progress is not None and position % 25 == 0:
                progress({'action': position, 'total': len(record['actions'])})
    except Mismatch as error:
        failure = str(error)
    summary = {'package': str(args.package), 'checkpoint': str(args.checkpoint), 'branch': branch, 'start': start,
               'end': start + len(rows), 'actions': len(rows), 'idsChecked': checked, 'failure': failure,
               'loadSeconds': round(loaded, 2), 'wallSeconds': round(perf_counter() - began, 1),
               'removalTotals': debrief.totals if debrief is not None else None, 'rows': rows}
    args.json.write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != 'rows'}))
    if failure:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
