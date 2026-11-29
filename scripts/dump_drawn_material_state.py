"""Dump one saved rehearsal state for the drawn-surface versus engine-material audit.

Read-only. Restores a state without replay (a position of ``<case>.states.jsonl.gz`` or the
branch checkpoint inside the package), then writes beside each other in ``--out``:

- ``view.json``: the engine view with the desktop display fields (what the renderer receives);
- ``labels.u16``: rest owner labels, ``occupancy.i32``: current occupancy (source cell + 1, 0 empty);
- ``asset/``: the case's operative source-surface arrays as raw little-endian files and a
  descriptor the desktop loader reads (written once per asset).

The node audit (``desktop/scripts/drawn-material-audit.mjs``) reads these. Display evidence only.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('package', type=Path)
    parser.add_argument('--position', type=int, help='state position in <case>.states.jsonl.gz (default: branch checkpoint)')
    parser.add_argument('--asset', type=Path, help='operative-source-surfaces.npz (default: beside the package)')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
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
