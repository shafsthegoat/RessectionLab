#!/usr/bin/env python3
"""Time warm opens of a saved package through the desktop bridge, each in a fresh process.

  bridge_warm_open.py PACKAGE --cache ROOT [--repeat 3] [--json OUT.json]

Each repetition starts a new Python process that creates a ``BridgeSession``
with ``surgical_cache_root = ROOT`` and ``surgical_require_warm_open = True``
(a cache miss raises CACHE_MISS instead of replaying), runs ``loadCase`` and the
``surgicalRehearsal`` ``inspect`` command, and checks that the opened state id
is the package's. Reported: the open time inside the process (loadCase +
inspect), the whole process wall time (with imports), peak RSS and the cache
hit. Exit 1 on any miss or differing state. A warm open is light, but it opens
a real package; run it through ``dev_job.py`` when another heavy job may run.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]


def _one(package, cache_root):
    import resource
    from tempfile import TemporaryDirectory
    from resectionlab.desktop_bridge import BridgeSession, _Request
    from resectionlab.imaging import read_case_artifacts
    toolbox = read_case_artifacts(package)['surgical_toolbox']
    expected = toolbox['branches'][toolbox['branchId']]['stateId']
    with TemporaryDirectory() as scratch:
        session = BridgeSession(Path(scratch))
        session.surgical_cache_root = cache_root
        session.surgical_require_warm_open = True
        try:
            began = time.perf_counter()
            loaded = session.execute('loadCase', {'path': str(package)}, _Request('warm'), lambda *unused: None)
            middle = time.perf_counter()
            shown = session.execute('surgicalRehearsal', {'caseHash': loaded['caseHash'], 'command': 'inspect',
                                                          'practiceHistory': 'selected'},
                                    _Request('warm'), lambda *unused: None)
            ended = time.perf_counter()
        finally:
            session.close()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {'openSeconds': round(ended - began, 2), 'loadCaseSeconds': round(middle - began, 2),
            'inspectSeconds': round(ended - middle, 2), 'position': shown.get('position'),
            'stateIdMatches': shown['view']['stateId'] == expected, 'hit': (shown.get('verifiedCache') or {}).get('hit'),
            'peakRssMb': round(peak / 2**20 if sys.platform == 'darwin' else peak / 1024, 1)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('package', type=Path)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.child:
        print(json.dumps(_one(args.package.resolve(), args.cache.resolve())), flush=True)
        return 0
    rows = []
    for _ in range(args.repeat):
        began = time.perf_counter()
        done = subprocess.run([sys.executable, __file__, str(args.package), '--cache', str(args.cache), '--child'],
                              capture_output=True, text=True)
        wall = time.perf_counter() - began
        if done.returncode:
            print(done.stdout[-2000:], done.stderr[-4000:], flush=True)
            return 1
        row = json.loads(done.stdout.strip().splitlines()[-1])
        row['processWallSeconds'] = round(wall, 2)
        rows.append(row)
        print(json.dumps(row), flush=True)
    summary = {'package': str(args.package), 'repeat': len(rows),
               'medianOpenSeconds': statistics.median(r['openSeconds'] for r in rows),
               'medianProcessWallSeconds': statistics.median(r['processWallSeconds'] for r in rows),
               'allWarm': all(r['hit'] for r in rows), 'allStateIdsMatch': all(r['stateIdMatches'] for r in rows),
               'rows': rows}
    print(json.dumps({k: v for k, v in summary.items() if k != 'rows'}), flush=True)
    if args.json:
        args.json.write_text(json.dumps(summary, indent=1) + '\n')
    return 0 if summary['allWarm'] and summary['allStateIdsMatch'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
