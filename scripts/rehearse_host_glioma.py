#!/usr/bin/env python3
"""Run a complete operative rehearsal on a host head through the desktop's public actions.

The source is a case written by build_host_glioma_rehearsal.py. Every motion is
a checked engine action submitted through the same bridge the desktop uses. The
operator works in the operating-table frame (see host_rehearsal_frame.py); the
engine receives and records patient RAS millimetres. Each named checkpoint is
saved as an editable workspace with its accepted action receipt.

  rehearse_host_glioma.py run SOURCE --landmarks LANDMARKS.json --output DIRECTORY [--through STAGE]
  rehearse_host_glioma.py run CHECKPOINT --resume --landmarks LANDMARKS.json --output NEW_DIRECTORY [--through STAGE]
  rehearse_host_glioma.py audit DIRECTORY/complete.ressectionlab [--require-complete]
  rehearse_host_glioma.py reopen CHECKPOINT --output NEW_DIRECTORY
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

STAGES = ('approach', 'scalp', 'bone', 'dura', 'treatment', 'closure')


def perform(live, landmarks, through):
    """Advance from the intact source, or from a named checkpoint, through the requested stage.

    A checkpoint that paused for reassessment, or one saved by the staged
    continuation, resumes with the continuation stages of host_staged_operation.
    """
    from host_rehearsal_actions import CHECKPOINTS, hands
    if live.scene.identity != landmarks['sceneId']:
        raise ValueError('Source geometry and landmarks differ')
    left, right = hands(live)
    checkpoints = CHECKPOINTS
    names = [name for name, *_ in CHECKPOINTS]
    if live.resume is not None and live.resume not in names:
        from host_staged_operation import continuation_checkpoints, resume_index
        checkpoints = continuation_checkpoints()
        first = resume_index(live, checkpoints)
    else:
        first = 0 if live.resume is None else names.index(live.resume) + 1
    for name, phase, work in checkpoints[first:]:
        if STAGES.index(phase) > STAGES.index(through):
            return
        live.phase = phase
        work(live, landmarks, left, right)
        live.save(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run')
    run.add_argument('source', type=Path)
    run.add_argument('--landmarks', type=Path, required=True)
    run.add_argument('--output', type=Path, required=True)
    run.add_argument('--through', choices=STAGES, default='closure')
    run.add_argument('--resume', action='store_true', help='Continue a named checkpoint on its own practice branch')
    run.add_argument('--cache', type=Path, help='Persistent verified-cache directory under testcases/outputs for resumed runs')
    run.add_argument('--allow-cold-replay', action='store_true',
                     help='Replay the checkpoint when the cache has no entry for it (default with --cache: refuse with CACHE_MISS)')
    run.add_argument('--provisional', action='store_true',
                     help='Development only: admit an entry verified under different code, labelled provisional')
    verify = commands.add_parser('audit')
    verify.add_argument('package', type=Path)
    verify.add_argument('--require-complete', action='store_true')
    reopen = commands.add_parser('reopen', help='Verify cold and warm desktop bridge reopening in two fresh processes')
    reopen.add_argument('package', type=Path)
    reopen.add_argument('--output', type=Path, required=True, help='New directory for the isolated cache and timing receipt')
    args = parser.parse_args()
    if args.command == 'reopen':
        from host_reopen_verifier import verify_reopening
        print(verify_reopening(args.package, args.output))
        return
    from rehearse_glioma_walkthrough import DesktopEpisode, audit
    if args.command == 'audit':
        audit(args.package, require_complete=args.require_complete)
        return
    output = args.output.absolute()
    if '..' in output.parts or not output.is_relative_to(ROOT / 'testcases' / 'outputs'):
        parser.error('Choose a new directory under testcases/outputs')
    output.mkdir(parents=True, exist_ok=False)
    from resectionlab.desktop_bridge import BridgeSession
    from host_rehearsal_frame import TableEpisode
    landmarks = json.loads(args.landmarks.read_text())
    with TemporaryDirectory() as scratch, closing(BridgeSession(Path(scratch))) as bridge:
        if args.cache is not None:
            cache = args.cache.absolute()
            if '..' in cache.parts or not cache.is_relative_to(ROOT / 'testcases' / 'outputs'):
                parser.error('Choose a cache directory under testcases/outputs')
            cache.mkdir(parents=True, exist_ok=True)
            bridge.surgical_cache_root = cache
            # A resumed run is warm or refuses with the cache's reason; a cold replay is an explicit choice.
            bridge.surgical_require_warm_open = args.resume and not args.allow_cold_replay
            bridge.surgical_allow_provisional = args.provisional
        live = TableEpisode(DesktopEpisode(bridge, args.source, output, landmarks, args.resume))
        try:
            perform(live, landmarks, args.through)
        except Exception:
            live.save('last-accepted')
            raise
        live.save('complete' if args.through == 'closure' else 'early-' + args.through)


if __name__ == '__main__':
    main()
