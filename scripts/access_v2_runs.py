#!/usr/bin/env python3
"""Access planning v2 (manifests/experiments/access-planning-v2.json): checkpoints and outcome evaluation.

  access_v2_runs.py checkpoint-at PACKAGE --position N --name NAME --output DIR
      Replay actions 1..N of PACKAGE's recorded branch from the intact scene, checking every recorded
      state id, and save the state at N as a checkpoint package with a receipt in the direct-driver format
      (rehearse_host_glioma.py run CHECKPOINT --resume --direct). Nothing is changed or re-planned.
  access_v2_runs.py evaluate PACKAGE --plan-landmarks LANDMARKS.json --output OUT.json [--seeds 1-8]
      Outcomes of one recorded arm: engine debrief ledgers (hidden truth, read afterwards), the static
      readiness-law wall visibility of the actual cavity, and the executed cavity scored under paired
      samples of the declared hidden-truth distribution (privileged, assumed-research).

The controller never reads anything this script computes; it is debrief and evidence only.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]


def checkpoint_at(package, position, name, output):
    from engine_segment_bench import expected_ids, load_package, start_from_source
    from rehearse_glioma_walkthrough import dump, file_hash
    from resectionlab.imaging import load_case, read_case_artifacts, save_case
    from plan_host_access import _output
    output = _output(output)
    output.mkdir(parents=True, exist_ok=True)
    path = output / f'{name}.ressectionlab'
    if path.exists():
        raise SystemExit(f'{path} exists')
    began = perf_counter()
    scene, record, branch = load_package(package)
    witness = json.loads(Path(package).with_suffix('.json').read_text())
    expected = expected_ids(package, record)
    if position not in expected:
        raise SystemExit(f'No recorded state id at position {position}')

    def report(i):
        if i % 20 == 0:
            from dev_job import progress
            progress({'action': i, 'total': position})
    engine = start_from_source(scene, record, position, expected, progress=report)
    replay_seconds = perf_counter() - began
    artifacts = copy.copy(read_case_artifacts(Path(package)))
    toolbox = dict(artifacts['surgical_toolbox'])
    toolbox['branches'] = {**toolbox['branches'], branch: engine.snapshot()}
    toolbox['position'] = position
    toolbox.pop('timeline', None)
    artifacts['surgical_toolbox'] = toolbox
    pending = path.with_suffix('.partial.ressectionlab')
    save_case(load_case(Path(package)), pending, artifacts=artifacts)
    pending.replace(path)
    rows = [row for row in witness['actions'] if row['index'] <= position]
    if [row['index'] for row in rows] != list(range(1, position + 1)) or rows[-1]['stateAfter'] != engine.state_id:
        raise SystemExit('The receipt rows do not end at the replayed state')
    phases = {}
    for row in rows:
        phases.setdefault(row['phase'], {'first': row['index'], 'last': row['index']})['last'] = row['index']
    result = {'schema': 'resectionlab.glioma-walkthrough-history.v1', 'caseHash': witness['caseHash'],
              'branchId': branch, 'parent': witness['parent'], 'stage': rows[-1]['phase'], 'file': path.name,
              'sha256': file_hash(path), 'position': position, 'finalId': engine.state_id, 'actions': rows,
              'attempts': position, 'phaseBoundaries': phases,
              'driver': 'checkpoint-at: replayed from the intact scene, every recorded state id checked',
              'replayVerified': {'fromPackage': str(Path(package).resolve()), 'fromSha256': witness['sha256'],
                                 'actionsReplayed': position, 'idsChecked': sum(1 for k in expected if k <= position),
                                 'replaySeconds': round(replay_seconds, 1)}}
    dump(output / f'{name}.json', result)
    print(json.dumps({k: result[k] for k in ('file', 'position', 'finalId', 'replayVerified')}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    at = commands.add_parser('checkpoint-at')
    at.add_argument('package', type=Path)
    at.add_argument('--position', type=int, required=True)
    at.add_argument('--name', required=True)
    at.add_argument('--output', required=True)
    args = parser.parse_args()
    if args.command == 'checkpoint-at':
        checkpoint_at(args.package, args.position, args.name, args.output)


if __name__ == '__main__':
    main()
