#!/usr/bin/env python3
"""Run a complete operative rehearsal on a host head through the desktop's public actions.

The source is a case written by build_host_glioma_rehearsal.py. Every motion is
a checked engine action submitted through the same bridge the desktop uses. The
operator works in the operating-table frame (see host_rehearsal_frame.py); the
engine receives and records patient RAS millimetres. Each named checkpoint is
saved as an editable workspace with its accepted action receipt.

  rehearse_host_glioma.py run SOURCE --landmarks LANDMARKS.json --output DIRECTORY [--through STAGE]
  rehearse_host_glioma.py run CHECKPOINT --resume --landmarks LANDMARKS.json --output NEW_DIRECTORY [--through STAGE]
  rehearse_host_glioma.py run CHECKPOINT --resume --direct --landmarks LANDMARKS.json --output DIRECTORY [--through STAGE]
  rehearse_host_glioma.py audit DIRECTORY/complete.ressectionlab [--require-complete]

``--direct`` resumes a saved checkpoint package from its embedded engine state
(a few seconds, no replay of the prefix) and submits each new action to that
engine with ``SurgicalEngine.step``, the same step the bridge's practice branch
takes. Packages are written in the bridge's format on the same branch, so
``engine_segment_bench.py --from checkpoint`` re-executes the new actions and
checks every recorded state id. With ``--direct`` the output directory may
already exist (staged runs resume into it); a package is never overwritten.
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


def perform(live, landmarks, through, stop_after=None):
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
        if name == stop_after:
            return


class DirectEpisode:
    """A resumed checkpoint driven in process: the DesktopEpisode surface over a SurgicalEngine.

    The engine starts from the package's embedded checkpoint state; its
    history is seeded from the receipt rows so the operator observation reads
    the same receipts a bridge session holds. Each accepted action is appended
    to the receipt in the desktop format.
    """

    def __init__(self, source, output, landmarks):
        from time import perf_counter
        from engine_segment_bench import expected_ids, load_package, start_from_checkpoint
        from resectionlab.imaging import load_case, read_case_artifacts
        from rehearse_glioma_walkthrough import file_hash
        begin = perf_counter()
        self.output = output
        self.scene, record, self.branch = load_package(source)
        witness = json.loads(source.with_suffix('.json').read_text())
        if witness['sha256'] != file_hash(source) or witness['branchId'] != self.branch:
            raise ValueError('The checkpoint receipt does not match its package')
        self.engine, position = start_from_checkpoint(self.scene, record, source, expected_ids(source, record))
        if position != witness['position'] or self.engine.state_id != witness['finalId']:
            raise ValueError('The checkpoint state is not the receipt endpoint')
        self.rows = witness['actions']
        if [row['index'] for row in self.rows] != list(range(1, position + 1)):
            raise ValueError('The receipt does not hold one row per recorded action')
        previous = 0.
        history = []
        for row, action in zip(self.rows, self.engine.actions):
            history.append({'action': action, 'stateBefore': row['stateBefore'], 'stateAfter': row['stateAfter'],
                            'status': row['status'], 'reason': row.get('reason'),
                            'reasonCode': (row['reason'].split(':')[0] if row.get('reason') else None),
                            'completedFraction': row['completedFraction'], 'events': row['events'],
                            'elapsedSeconds': row['elapsedSeconds'] - previous})
            previous = row['elapsedSeconds']
        self.engine.history = history
        self.attempts = list(self.rows)
        self.parent, self.phase = witness['parent'], witness['stage']
        self.case_hash, self.episode = witness['caseHash'], self.branch
        self.resume = source.stem
        self.case = load_case(source)
        self.artifacts = read_case_artifacts(source)
        self._view = None
        self.loadSeconds = perf_counter() - begin
        print(f'direct resume {source.name} at {position} in {self.loadSeconds:.1f} s', flush=True)

    @property
    def view(self):
        if self._view is None:
            self._view = self.engine.view(include_history=False)
        return self._view

    @property
    def last(self):
        return {'position': len(self.engine.actions), 'view': self.view}

    def step(self, label, action, *, allowed_partial=()):
        from time import perf_counter
        before = self.engine.state_id
        start = perf_counter()
        outcome = self.engine.step(action)
        latency = (perf_counter() - start) * 1000
        self._view = None
        view = self.view
        row = {'index': len(self.engine.actions), 'phase': self.phase, 'label': label, 'action': action,
               'status': outcome['status'], 'reason': outcome.get('reason'), 'stateBefore': before,
               'stateAfter': view['stateId'], 'instrument': view['slots'][action['slot']]['instrument'],
               'acceptedPose': {k: view['slots'][action['slot']][k] for k in ('position', 'quaternion')},
               'operativeBodies': {k: {f: b[f] for f in ('status', 'angleRad', 'cutCount', 'heldBy')}
                                   for k, b in view['operativeExposureV1']['bodies'].items()},
               'completedFraction': outcome['completedFraction'], 'wallMs': latency,
               'elapsedSeconds': view['metrics']['elapsedSeconds'], 'events': outcome['events'],
               'metrics': {k: view['metrics'].get(k) for k in (
                   'targetRemovedMm3', 'nonTargetRemovedMm3', 'debrisMm3', 'debrisRemovedMm3',
                   'fluidAddedMm3', 'fluidPresentMm3', 'fluidEscapedMm3', 'fluidRemovedMm3')}}
        self.attempts.append(row)
        if outcome['status'] == 'rejected':
            raise ValueError(f"{label}: {outcome['reason']}")
        if self.engine.actions[-1] != action:
            row['requestedAction'], row['action'] = action, self.engine.actions[-1]
        self.rows.append(row)
        print(f"{row['index']:4d}  {self.phase}  {label}  {row['status']}  {latency / 1000:.1f}s", flush=True)
        if row['index'] % 20 == 0:
            try:
                from dev_job import progress
                progress({'action': row['index'], 'total': None, 'label': label[:60],
                          'simulatedSeconds': row['elapsedSeconds']})
            except ImportError:
                pass
        if outcome['status'] == 'partial' and (outcome.get('reasonCode') or outcome['reason']) not in allowed_partial:
            raise ValueError(f"{label}: unexpected partial: {outcome['reason']}")
        return outcome

    def command(self, name, **arguments):
        if name != 'preview':
            raise ValueError('Only preview is available in a direct episode')
        return self.engine.preview(arguments['action'], include_view=False)

    def save(self, name):
        import copy
        from resectionlab.imaging import save_case
        from rehearse_glioma_walkthrough import dump, file_hash
        if name == 'last-accepted':
            name = f'last-accepted-{len(self.engine.actions)}'
        path = self.output / (name + '.ressectionlab')
        if path.exists():
            # A witness saved again by a later staged run (for example first-bipolar) keeps its position.
            name = f'{name}-{len(self.engine.actions)}'
            path = self.output / (name + '.ressectionlab')
        if path.exists():
            raise ValueError(f'{path.name} exists; a staged run never overwrites a package')
        artifacts = copy.copy(self.artifacts)
        toolbox = dict(artifacts['surgical_toolbox'])
        toolbox['branches'] = {**toolbox['branches'], self.branch: self.engine.snapshot()}
        toolbox['position'] = len(self.engine.actions)
        artifacts['surgical_toolbox'] = toolbox
        pending = path.with_suffix('.partial.ressectionlab')
        save_case(self.case, pending, artifacts=artifacts)
        pending.replace(path)
        result = {'schema': 'resectionlab.glioma-walkthrough-history.v1', 'caseHash': self.case_hash,
                  'branchId': self.episode, 'parent': self.parent, 'stage': self.phase, 'file': path.name,
                  'sha256': file_hash(path), 'position': len(self.engine.actions),
                  'finalId': self.engine.state_id, 'actions': self.rows, 'attempts': len(self.attempts),
                  'driver': 'direct in-process engine resumed from an embedded checkpoint state'}
        bounds = {}
        for item in self.rows:
            phase = bounds.setdefault(item['phase'], {'first': item['index'], 'last': item['index']})
            phase['last'] = item['index']
        result['phaseBoundaries'] = bounds
        if self.attempts and self.attempts[-1]['status'] == 'rejected':
            result['lastRefusal'] = self.attempts[-1]
        dump(self.output / (name + '.json'), result)
        print(f"{name}   {result['position']}   {result['finalId']}   {path}", flush=True)
        try:
            from dev_job import progress
            progress({'action': result['position'], 'total': None, 'checkpoint': name,
                      'stateId': result['finalId']})
        except ImportError:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run')
    run.add_argument('source', type=Path)
    run.add_argument('--landmarks', type=Path, required=True)
    run.add_argument('--output', type=Path, required=True)
    run.add_argument('--through', choices=STAGES, default='closure')
    run.add_argument('--resume', action='store_true', help='Continue a named checkpoint on its own practice branch')
    run.add_argument('--stop-after', help='Continuation checkpoint name after which the run stops (staged runs)')
    run.add_argument('--wall-budget-seconds', type=float,
                     help='Stop at the next stage checkpoint once this much wall time is spent (direct runs)')
    run.add_argument('--direct', action='store_true',
                     help='With --resume: start from the embedded checkpoint state in process (no prefix replay)')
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
    from host_rehearsal_frame import TableEpisode
    landmarks = json.loads(args.landmarks.read_text())
    if args.direct:
        if not args.resume or args.cache is not None:
            parser.error('--direct resumes a checkpoint package and uses no bridge cache')
        output.mkdir(parents=True, exist_ok=True)
        live = TableEpisode(DirectEpisode(args.source.absolute(), output, landmarks))
        if args.wall_budget_seconds is not None:
            from time import perf_counter
            live.live.wall_deadline = perf_counter() + args.wall_budget_seconds
        from host_staged_operation import ClosureRefused, WallBudgetSpent
        try:
            perform(live, landmarks, args.through, args.stop_after)
        except WallBudgetSpent as spent:
            print('WALL_BUDGET_SPENT:', spent, flush=True)
            raise SystemExit(3)
        except ClosureRefused as refused:
            # An honest refusal: the recorded readiness state is saved and closure is not attempted.
            live.save('closure-refused')
            print('CLOSURE_REFUSED:', refused, flush=True)
            raise SystemExit(4)
        except Exception:
            live.save('last-accepted')
            raise
        if args.stop_after is not None:
            return
        live.save('complete' if args.through == 'closure' else 'early-' + args.through)
        return
    output.mkdir(parents=True, exist_ok=False)
    from resectionlab.desktop_bridge import BridgeSession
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
