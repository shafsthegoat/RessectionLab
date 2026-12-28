#!/usr/bin/env python3
"""Verify a recorded operation under this checkout's code, in resumable parallel segments, and seal it.

  segmented_verify.py PACKAGE --cache ROOT [--workers N] [--allow-cold] [--snapshot-every K]
                      [--seal-every K] [--overlap W] [--states-file F ...] [--checkpoint PKG ...]
                      [--no-resume] [--max-disk-gb G] [--output PROOF.json]

ROOT is the bridge cache root (it holds ``verified/``; compact snapshots go to
``ROOT/snapshots``). Segment 0 starts from intact anatomy, or from the longest
sealed head of this implementation; segment i > 0 starts from a snapshot, a
saved checkpoint, a states file or an entry sealed under other code, whose state
must have the recorded id. See ``resectionlab.surgical_segmented_verification``
for the proof. Every segment writes a snapshot every K actions, so the next
verification of the same recording can be cut evenly. A run that would replay
from intact anatomy without a sealed head stops with the reason unless
``--allow-cold``; a source edit stops it at the next action, keeping the sealed
head. Exit status 0 only when the whole trajectory is sealed.

This is ONE heavy job; run it through ``dev_job.py run --kind replay`` (the
workers run under the parent's lock). Use at most 5 workers on a 16 GB machine.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('package', type=Path)
    parser.add_argument('--cache', type=Path, required=True, help='Cache root holding verified/ (bridge layout)')
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--allow-cold', action='store_true')
    parser.add_argument('--no-resume', action='store_true')
    parser.add_argument('--snapshots', type=Path, help='Snapshot directory (default ROOT/snapshots)')
    parser.add_argument('--snapshot-every', type=int, default=50,
                        help='Write periodic snapshots every K actions (0 disables writes and keeps existing seeds)')
    parser.add_argument('--seal-every', type=int, default=100)
    parser.add_argument('--overlap', type=int, default=1)
    parser.add_argument('--states-file', type=Path, action='append', default=[])
    parser.add_argument('--checkpoint', type=Path, action='append', default=[])
    parser.add_argument('--max-disk-gb', type=float, default=2.)
    parser.add_argument('--weights', type=Path, help='A proof receipt of this record from another cache: balance '
                                                     'segments on its measured replay seconds per action')
    parser.add_argument('--output', type=Path, help='Write the proof receipt here as well')
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= 5:
        parser.error('use 1..5 workers (each engine process peaks near 750 MB)')
    from resectionlab import surgical_segmented_verification as sv
    from dev_job import progress
    record, receipt = sv.load_record(args.package)  # Each worker builds the scene; the parent stays small.
    total = len(record['actions'])
    done = {}
    replayed = 0
    last = 0.
    began = time.perf_counter()

    def report(row):
        nonlocal replayed, last
        # Each callback is one replayed action. An absolute position in a
        # later segment includes every preceding segment in the recording.
        done[row['segment']] = row['position']
        replayed += 1
        now = time.perf_counter()
        if now - last >= 15:
            last = now
            progress({'action': replayed, 'total': total, 'unit': 'actions replayed this run',
                      'segments': dict(sorted(done.items())), 'elapsedSeconds': round(now - began)})
            print(json.dumps({'elapsedSeconds': round(now - began), 'replayedActions': replayed,
                              'segmentPositions': dict(sorted(done.items()))}),
                  flush=True)
    try:
        proof = sv.verify(record, receipt=receipt, scene={'package': str(args.package.resolve())},
                          cache_directory=args.cache / 'verified', workers=args.workers,
                          snapshot_directory=args.snapshots or args.cache / 'snapshots',
                          snapshot_every=args.snapshot_every, seal_every=args.seal_every, overlap=args.overlap,
                          states_files=args.states_file, checkpoints=args.checkpoint, allow_cold=args.allow_cold,
                          resume=not args.no_resume, max_disk_bytes=int(args.max_disk_gb * 1024**3),
                          progress=report, log=lambda line: print(line, flush=True),
                          weights_from=None if args.weights is None else {
                              int(p): v for s in json.loads(args.weights.read_text()).get('segments', [])
                              for p, v in (s.get('stepSeconds') or {}).items()})
    except sv.VerificationStopped as stopped:
        print('STOPPED:', json.dumps(stopped.evidence, indent=1, default=str), flush=True)
        return 2
    text = json.dumps(proof, indent=1, default=str)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + '\n')
    summary = {k: proof.get(k) for k in ('verified', 'entry', 'proof', 'sealedHead', 'problems', 'cuts',
                                         'peakTotalRssMb', 'replaySeconds', 'wallSeconds', 'alreadySealed')}
    summary['segments'] = [{k: s.get(k) for k in ('index', 'start', 'end', 'wallSeconds', 'loadSeconds', 'placeSeconds',
                                                  'idsChecked', 'peakRssMb', 'verified')}
                           for s in proof.get('segments', [])]
    print(json.dumps(summary, indent=1, default=str), flush=True)
    return 0 if proof.get('verified') else 1


if __name__ == '__main__':
    raise SystemExit(main())
