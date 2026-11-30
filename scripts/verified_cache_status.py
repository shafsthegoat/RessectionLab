#!/usr/bin/env python3
"""Say whether opening a saved package would be warm, and why, without replaying it.

  verified_cache_status.py PACKAGE.ressectionlab --cache DIR [--json]

DIR is the cache root given to the bridge (``surgical_cache_root``, for example
``rehearse_host_glioma.py --cache``); its ``verified`` subdirectory is read. The
answer uses this checkout's implementation fingerprint, the package's selected
branch record and the signed entry summaries: hit (exact or as a prefix of a
longer published history), or miss with its reason (no entry; implementation
differs, naming the modules and whether code changed or a module-level container
changed at runtime; scene differs). Current entries, sizes and the budget follow.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src')]


def status(package, cache_root):
    from resectionlab.imaging import read_case_artifacts
    from resectionlab.surgical_verified_cache import VerifiedSurgicalCache
    toolbox = read_case_artifacts(Path(package))['surgical_toolbox']
    record = toolbox['branches'][toolbox['branchId']]
    cache = VerifiedSurgicalCache(Path(cache_root) / 'verified')
    answer = cache.diagnose(record['sceneId'], record)
    statistics = cache.statistics
    return {'package': str(package), 'branchId': toolbox['branchId'], 'positions': len(record['actions']),
            **answer, 'diskBytes': statistics['diskBytes'], 'maxDiskBytes': statistics['maxDiskBytes'],
            'entries': cache.entries()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('package', type=Path)
    parser.add_argument('--cache', type=Path, required=True, help='Bridge cache root (its verified/ subdirectory is read)')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    result = status(args.package, args.cache)
    if args.json:
        print(json.dumps(result, indent=1, default=str))
        return 0 if result['status'] == 'hit' else 1
    print(f"{result['status'].upper()}: {args.package.name} ({result['positions']} actions)")
    for key in ('match', 'entry', 'position', 'reason', 'codeChanged', 'runtimeContainerMutated', 'detail'):
        if result.get(key) not in (None, []):
            print(f'  {key}: {result[key]}')
    print(f"  cache: {result['diskBytes'] / 2**20:.1f} of {result['maxDiskBytes'] / 2**20:.0f} MiB, "
          f"{len(result['entries'])} entries")
    for row in result['entries']:
        print(f"    {row['entry'][:22]}  {row['bytes'] / 2**20:7.1f} MiB  positions {row['positions']}  "
              f"{(row.get('provenance') or {}).get('provenance', row.get('unreadable') or '')}")
    return 0 if result['status'] == 'hit' else 1


if __name__ == '__main__':
    raise SystemExit(main())
