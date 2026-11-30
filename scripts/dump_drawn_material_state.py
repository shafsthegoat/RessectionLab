"""Dump one saved rehearsal state for the drawn-surface versus engine-material audit.

Read-only. Restores a state without replay (a position of ``<case>.states.jsonl.gz`` or the
branch checkpoint inside the package), then writes beside each other in ``--out``:

- ``view.json``: the engine view with the desktop display fields (what the renderer receives);
- ``labels.u16``: rest owner labels, ``occupancy.i32``: current occupancy (source cell + 1, 0 empty);
- ``asset/``: the case's operative source-surface arrays as raw little-endian files and a
  descriptor the desktop loader reads (written once per asset).

The node audit (``desktop/scripts/drawn-material-audit.mjs``) reads these. Display evidence only.

``write_frozen_display_state`` (and ``--frozen-state DIR``) instead writes a frozen recorded display state:
the bridge's own replies, verbatim, to the requests the desktop renderer makes when it opens a rehearsal
state, with transfer arrays by content hash. ``electron frozen-studio.cjs`` or the app's development flag
``--frozen-state DIR`` draws it in the production renderer with no engine and no replay. A frozen state is
not replay-verified: it can show a renderer change, never validate an engine or physics change.
"""
from __future__ import annotations

import argparse
import copy
import datetime
import gzip
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from resectionlab.imaging import load_case, read_case_artifacts  # noqa: E402
from resectionlab.surgical_bridge import _with_display_fields  # noqa: E402
from resectionlab.surgical_engine import SurgicalEngine  # noqa: E402
from resectionlab.surgical_scene import from_case  # noqa: E402
from resectionlab.surgical_source_surfaces import read_asset  # noqa: E402


def _restore(package, position):
    artifacts = read_case_artifacts(package)['surgical_toolbox']
    engine = SurgicalEngine(from_case(load_case(package), artifacts['mapping']))
    if position is None:
        branch = artifacts['branches'][artifacts['branchId']]
        engine.state = branch['checkpoint']['state']
        expected, position = branch['checkpoint']['stateId'], branch['checkpoint']['position']
    else:
        states = package.with_suffix('.states.jsonl.gz')
        with gzip.open(states, 'rt') as stream:
            row = next((r for r in map(json.loads, stream) if r['position'] == position), None)
        if row is None:
            raise SystemExit(f'position {position} is not in {states}')
        engine.state, expected = row['state'], row['stateId']
    if engine.state_id != expected:
        raise SystemExit('restored state id differs from the record')
    return engine, position


def _dump_asset(asset_path, out):
    digest = hashlib.sha256(asset_path.read_bytes()).hexdigest()
    descriptor_path = out / 'descriptor.json'
    if descriptor_path.exists() and json.loads(descriptor_path.read_text()).get('assetSha256') == digest:
        return
    out.mkdir(parents=True, exist_ok=True)
    loaded = read_asset(asset_path)
    arrays = {}
    for i, (name, data) in enumerate(sorted(loaded['arrays'].items())):
        path = out / f'{i}.bin'
        data = np.ascontiguousarray(data)
        data.astype(data.dtype.newbyteorder('<'), copy=False).tofile(path)
        arrays[name] = {'assetId': str(path), 'dtype': data.dtype.name, 'shape': list(data.shape), 'byteOrder': 'little',
                        'order': 'C', 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'byteLength': int(data.nbytes)}
    descriptor_path.write_text(json.dumps({'assetSha256': digest, 'assetName': asset_path.name,
                                           'header': loaded['header'], 'arrays': arrays}))


FROZEN_SCHEMA = 'resectionlab.frozen-display-state.v1'
FROZEN_LABEL = 'Frozen recorded state · not replay-verified'
# The renderer's own requests on opening a rehearsal state, recorded from live app traffic and templated
# ($caseHash, $casePath, $stateId, $position, $branchId); regenerated with desktop/scripts/frozen-request-template.mjs.
FROZEN_REQUESTS = Path(__file__).with_name('frozen_display_requests.json')


def _substitute(value, context):
    if isinstance(value, str) and value.startswith('$') and value[1:] in context:
        return context[value[1:]]
    if isinstance(value, list):
        return [_substitute(v, context) for v in value]
    if isinstance(value, dict):
        return {k: _substitute(v, context) for k, v in value.items()}
    return value


def _freeze(value, store):
    """Replace each transfer descriptor's path by its content hash (the file is copied by ``store``)."""
    if isinstance(value, list):
        return [_freeze(v, store) for v in value]
    if isinstance(value, dict):
        if isinstance(value.get('path'), str) and 'dtype' in value and 'byteLength' in value:
            return {**{k: v for k, v in value.items() if k != 'path'}, 'path': {'$frozenAsset': store(value['path'])}}
        return {k: _freeze(v, store) for k, v in value.items()}
    return value


class _Recorder:
    """Runs requests through a bridge session the way its JSON-line runtime does and keeps the messages."""

    def __init__(self, out):
        self.out, self.replies = out, []
        (out / 'assets').mkdir(parents=True, exist_ok=True)

    def store(self, file):
        data = Path(file).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        target = self.out / 'assets' / sha
        if not target.exists():
            target.write_bytes(data)
        return sha

    def run(self, session, op, args):
        from resectionlab.desktop_bridge import BridgeRuntime, _Request
        if op == 'ping':
            # Answered by the JSON-line runtime itself, not a session: ask a short-lived runtime.
            emitted = []
            with tempfile.TemporaryDirectory(prefix='frozen-ping-') as scratch:
                runtime = BridgeRuntime(Path(scratch), lambda event, **_: emitted.append(event))
                try:
                    runtime.submit({'id': 'frozen-ping', 'op': 'ping', 'args': {}})
                finally:
                    runtime.close()
            reply = json.loads(json.dumps(emitted[-1], allow_nan=False))
            reply.pop('id', None)
            self.replies.append({'op': op, 'args': args, 'events': [reply]})
            return reply.get('result')
        # Replay progress is not part of a displayed state: only the outcome is kept.
        events = [{'event': 'started'}]
        result = session.execute(op, copy.deepcopy(args), _Request('frozen-' + op), lambda *_: None)
        # Exactly the wire form (the runtime emits json.dumps of the message), frozen before any pruning.
        wire = json.loads(json.dumps(result, allow_nan=False))
        events.append({'event': 'result', 'result': wire})
        self.replies.append({'op': op, 'args': args, 'events': _freeze(events, self.store)})
        return wire


def write_frozen_display_state(session, out_dir, position=None, *, case_path, requests=None, provenance=None, restore=True):
    """Write the frozen display state of ``session``'s open rehearsal at ``position`` (default: current).

    ``session`` is a ``BridgeSession`` whose rehearsal for ``case_path`` is already admitted (the caller's
    single replay). ``loadCase`` is answered by a separate short-lived session so the caller's admitted
    case is not reinstalled. The renderer's surgical requests run in ``session``: when ``position``
    differs from the current one the session seeks there first and, with ``restore``, seeks back after.
    Returns the manifest (without replies).
    """
    from resectionlab.desktop_bridge import BridgeSession
    from resectionlab.surgical_verified_cache import implementation_fingerprint
    out = Path(out_dir).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError(f'Choose an empty frozen state directory: {out}')
    recorder = _Recorder(out)
    case_path = Path(case_path).resolve()
    with tempfile.TemporaryDirectory(prefix='frozen-load-') as scratch:
        loader = BridgeSession(Path(scratch))
        try:
            loaded = recorder.run(loader, 'loadCase', {'path': str(case_path)})
        finally:
            loader.close()
    template = json.loads((Path(requests) if requests else FROZEN_REQUESTS).read_text())
    if template.get('schema') != 'resectionlab.frozen-display-requests.v1':
        raise ValueError('Unknown frozen request template')
    context = {'caseHash': loaded['caseHash'], 'casePath': str(case_path)}
    inspect_args = _substitute(template['inspect'], context)
    from resectionlab.desktop_bridge import _Request
    current = session.execute('surgicalRehearsal', copy.deepcopy(inspect_args), _Request('frozen-current'), lambda *_: None)
    start = {'position': current['position'], 'stateId': current['view']['stateId'], 'branchId': current['branchId']}
    moved = position is not None and position != start['position']
    if moved:
        session.execute('surgicalRehearsal', {**_substitute(template['seek'], {**context, **start}), 'position': position},
                        _Request('frozen-seek'), lambda *_: None)
    try:
        state = recorder.run(session, 'surgicalRehearsal', inspect_args)
        context.update(stateId=state['view']['stateId'], position=state['position'], branchId=state['branchId'])
        for request in template['requests']:
            recorder.run(session, request['op'], _substitute(request['args'], context))
    finally:
        if moved and restore:
            session.execute('surgicalRehearsal', {**_substitute(template['seek'], {**context, **start}), 'position': start['position'],
                                                  'expectedStateId': context.get('stateId', start['stateId'])},
                            _Request('frozen-restore'), lambda *_: None)
    identity = {'caseHash': loaded['caseHash'], 'stateId': context['stateId'], 'position': context['position'],
                'branchId': context['branchId'], 'sceneId': state['view'].get('scene', {}).get('sceneId'),
                'implementation': implementation_fingerprint(),
                'provenance': provenance or f'bridge replies written by write_frozen_display_state for {case_path} '
                                            f'at action {context["position"]} on {datetime.datetime.now(datetime.timezone.utc).isoformat()}'}
    manifest = {'schema': FROZEN_SCHEMA, 'label': FROZEN_LABEL, **identity, 'replies': recorder.replies}
    (out / 'manifest.json').write_text(json.dumps(manifest, allow_nan=False) + '\n')
    (out / 'case.ressectionlab').write_text('frozen display state stub; see manifest.json\n')
    return identity


ASSEMBLED_LABEL = ('Frozen display state assembled from an engine-state dump, not recorded bridge replies, '
                   'not replay-verified')


def assemble_frozen_display_state(package, out_dir, *, requests=None):
    """A frozen display state of a saved package's own checkpoint, with no replay.

    ``loadCase``, ``ping``, ``listRuns`` and ``operativeSourceSurfaces`` are the bridge's own replies from a
    short-lived session (none of them replays). The rehearsal ``inspect`` reply is ASSEMBLED: the view of
    the engine state restored from the package checkpoint, with the bridge's display fields, a practice
    timeline indexed from the package receipt (``<package>.json``), and the bridge's own fields
    (planning admission, practice episode, practice metrics). It is labelled as assembled throughout.
    """
    from resectionlab.desktop_bridge import BridgeSession, _Request
    from resectionlab.imaging import load_case, read_case_artifacts
    from resectionlab import surgical_practice as practice
    from resectionlab.surgical_bridge import _practice_timeline
    from resectionlab.surgical_planning_admission import planning_admission
    from resectionlab.surgical_verified_cache import implementation_fingerprint
    package = Path(package).resolve()
    out = Path(out_dir).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError(f'Choose an empty frozen state directory: {out}')
    recorder = _Recorder(out)
    template = json.loads((Path(requests) if requests else FROZEN_REQUESTS).read_text())
    with tempfile.TemporaryDirectory(prefix='frozen-assemble-') as scratch:
        session = BridgeSession(Path(scratch))
        try:
            loaded = recorder.run(session, 'loadCase', {'path': str(package)})
            context = {'caseHash': loaded['caseHash'], 'casePath': str(package)}
            for request in template['requests']:
                recorder.run(session, request['op'], _substitute(request['args'], context))
        finally:
            session.close()
    engine, position = _restore(package, None)
    record = read_case_artifacts(package)['surgical_toolbox']
    receipt = json.loads(package.with_suffix('.json').read_text())
    if receipt['finalId'] != engine.state_id or receipt['position'] != position:
        raise ValueError('The package receipt does not describe its checkpoint')
    history = [{k: row[k] for k in ('stateBefore', 'stateAfter', 'status', 'reason', 'completedFraction', 'elapsedSeconds',
                                    'action', 'events') if k in row} for row in receipt['actions']]
    timeline = _practice_timeline(history, position)
    view = _with_display_fields(engine, engine.view(include_history=False))
    view['history'] = timeline[:position]
    branch = record['branchId']
    result = {'caseHash': loaded['caseHash'], 'view': view, 'outcome': None,
              'planningAdmission': planning_admission(engine.scene, engine.protection), 'changed': False,
              'timeline': timeline, 'previousScenes': [], 'branchId': branch, 'position': position, 'fullCase': None,
              'branches': [{'id': k, 'steps': len(v['actions']), 'parent': record.get('parents', {}).get(k)}
                           for k, v in record['branches'].items()],
              'practiceAdmission': practice.refusal(ASSEMBLED_LABEL)}
    if branch in record.get('practiceEpisodes', {}):
        result['practiceEpisode'] = record['practiceEpisodes'][branch]
        result['practiceMetrics'] = practice.metrics(engine, load_case(package))
    wire = json.loads(json.dumps(result, allow_nan=False))
    inspect_args = _substitute(template['inspect'], {'caseHash': loaded['caseHash']})
    recorder.replies.append({'op': 'surgicalRehearsal', 'args': inspect_args, 'events': [{'event': 'started'}, {'event': 'result', 'result': wire}]})
    identity = {'caseHash': loaded['caseHash'], 'stateId': engine.state_id, 'position': position, 'branchId': branch,
                'sceneId': engine.scene.identity, 'implementation': implementation_fingerprint(), 'assembled': True,
                'provenance': f'{ASSEMBLED_LABEL}: checkpoint of {package} restored without replay on '
                              f'{datetime.datetime.now(datetime.timezone.utc).isoformat()}'}
    manifest = {'schema': FROZEN_SCHEMA, 'label': ASSEMBLED_LABEL, **identity, 'replies': recorder.replies}
    (out / 'manifest.json').write_text(json.dumps(manifest, allow_nan=False) + '\n')
    (out / 'case.ressectionlab').write_text('frozen display state stub; see manifest.json\n')
    return identity


def _frozen_cli(args):
    """One open of PACKAGE, then one frozen state per position (``--positions`` writes DIR/action-N)."""
    from resectionlab.desktop_bridge import BridgeSession, _Request
    positions = [int(p) for p in args.positions.split(',')] if args.positions else [args.position]
    with tempfile.TemporaryDirectory(prefix='frozen-cli-') as scratch:
        session = BridgeSession(Path(scratch))
        if args.cache_root:
            session.surgical_cache_root = args.cache_root.resolve()  # a warm verified entry avoids the replay
            if not args.allow_cold_replay:
                session.surgical_require_warm_open = True  # a miss raises CACHE_MISS instead of replaying
        try:
            loaded = session.execute('loadCase', {'path': str(args.package.resolve())}, _Request('frozen-open'), lambda *_: None)
            template = json.loads(FROZEN_REQUESTS.read_text())
            session.execute('surgicalRehearsal', _substitute(template['inspect'], {'caseHash': loaded['caseHash']}),
                            _Request('frozen-admit'), lambda *_: None)
            for position in positions:
                out = args.frozen_state / f'action-{position}' if args.positions else args.frozen_state
                print(json.dumps(write_frozen_display_state(session, out, position, case_path=args.package)), flush=True)
        finally:
            session.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('package', type=Path)
    parser.add_argument('--position', type=int, help='state position in <case>.states.jsonl.gz (default: branch checkpoint)')
    parser.add_argument('--asset', type=Path, help='operative-source-surfaces.npz (default: beside the package)')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--frozen-state', type=Path, help='write a frozen display state (bridge replies) here instead')
    parser.add_argument('--cache-root', type=Path, help='verified surgical cache root for --frozen-state (warm open)')
    parser.add_argument('--positions', help='comma-separated positions for --frozen-state (one open, DIR/action-N each)')
    parser.add_argument('--assemble', action='store_true', help='with --frozen-state: assemble the package checkpoint (no replay, labelled assembled)')
    parser.add_argument('--allow-cold-replay', action='store_true', help='with --cache-root: replay on a cache miss')
    args = parser.parse_args(argv)
    if args.frozen_state and args.assemble:
        print(json.dumps(assemble_frozen_display_state(args.package, args.frozen_state)))
        return
    if args.frozen_state:
        return _frozen_cli(args)
    if args.out is None:
        parser.error('--out or --frozen-state is required')
    package = args.package.resolve()
    engine, position = _restore(package, args.position)
    view = _with_display_fields(engine, engine.view(include_history=False, _include_operator=False))
    scene = engine.scene
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    np.asarray(scene.labels, dtype='<u2').ravel().tofile(out / 'labels.u16')
    np.asarray(engine.occupancy(), dtype='<i4').ravel().tofile(out / 'occupancy.i32')
    asset = (args.asset or package.with_name('operative-source-surfaces.npz')).resolve()
    _dump_asset(asset, out.parent / ('asset-' + asset.parent.name))
    meta = {'package': str(package), 'position': position, 'stateId': view['stateId'], 'shape': list(scene.shape),
            'affine': np.asarray(scene.affine).tolist(), 'regions': scene.regions,
            'asset': str(out.parent / ('asset-' + asset.parent.name) / 'descriptor.json')}
    (out / 'meta.json').write_text(json.dumps(meta, indent=1))
    (out / 'view.json').write_text(json.dumps(view))
    print(json.dumps({'out': str(out), 'position': position, 'removed': len(view['removed'])}))


if __name__ == '__main__':
    main()
