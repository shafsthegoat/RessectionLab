"""Integrated rehearsal on registered anatomy: one declaration set, one continuous public-action sequence.

The integrated configuration (all opt-in, versioned declarations of the engine):

* stepping revision 2 at 40 Hz and fluid law revision 2 with local transport
  revision 3 (already in the dura-open checkpoint);
* removal field revision 2 (flat CUSA tip) with the material boundary;
* tissue mechanics revision 4 (replacing the checkpoint's revision 3 at rest)
  with cut-boundary transport, Frazier contact and passive contact;
* embedded vessel rods and the arachnoid record through the mechanics seam;
* the injury ledger (scene property) and closure readiness revision 3 windows.

Modes:

``matrix OUT``  declares every configurable item alone and every ordered pair on
fresh forks of the checkpoint, then the whole set followed by a short tick
smoke, and writes ``compatibility.json`` (status, refusal code, owner).

Run heavy modes through ``scripts/dev_job.py`` (one heavy job at a time).
"""
from __future__ import annotations

import argparse
import copy
import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine_segment_bench import load_package, start_from_state  # noqa: E402

DRIVE = Path('/Volumes/shafrir/old coding projects/RessectionLabData/qc/engine-continuation-20261203')
CASES = {
    # The dura-open, CUSA stand-off fork at action 275 used by the material-boundary evidence.
    'ctrl1277': {'package': DRIVE / 'fluid-local-transport-v3/cusa-standoff.ressectionlab',
                 'history': DRIVE / 'fluid-local-transport-v3/cusa-standoff.json',
                 'withdraw': 268, 'vessels': ['path-494'], 'vesselMarginMm': 6.},
}
OWNERS = {'removalField2': 'material-boundary / native-contact', 'tissueMechanics4': 'hex8 continuum',
          'cusaPassiveContact': 'contact', 'embeddedVessels': 'vessel/membrane', 'membranes': 'vessel/membrane',
          'clock': 'world clock', 'fluid': 'fluid'}


def load_case(name):
    case = CASES[name]
    scene, branch, _ = load_package(case['package'])
    history = json.loads(case['history'].read_text())['history'] if case.get('history') else None
    return scene, branch, history


def fork(scene, branch, history):
    point = branch['checkpoint']
    return start_from_state(scene, branch, point['position'], copy.deepcopy(point['state']),
                            {point['position']: point['stateId']}, history)


def declarations(engine, case):
    """Configure fragments of the integrated set, keyed by name, for this checkpoint."""
    from resectionlab import surgical_removal_field as rf
    centre = engine.state['tissueMechanicsV3']['declaration']['centerRasMm']
    return {
        'removalField2': {'removalField': {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1'}},
        'tissueMechanics4': {'tissueMechanics': {'revision': 4, 'centerRasMm': centre, 'halfWidthMm': 6.,
                                                 'cellsPerElement': 2, 'cutBoundaryRevision': 1,
                                                 'frazierContactRevision': 1, 'passiveContactRevision': 1}},
        'cusaPassiveContact': {'cusaPassiveContactRevision': 1},
        'embeddedVessels': {'embeddedVessels': {'revision': 1, 'paths': case['vessels'],
                                                'marginMm': case['vesselMarginMm']}},
        'membranes': {'membranes': {'revision': 1, 'arachnoid': {'centerRasMm': centre, 'radiusMm': 6.}}},
    }


def configure(engine, fragment):
    result = engine.step({'slot': 'right', 'operation': 'configure', **copy.deepcopy(fragment)})
    return {'status': result['status'], 'code': result.get('reasonCode') or result.get('reason'),
            'events': [e for e in result.get('events', []) if str(e.get('kind', '')).endswith('enabled')]}


def withdrawn(scene, branch, history, case):
    engine = fork(scene, branch, history)
    result = engine.step(copy.deepcopy(branch['actions'][case['withdraw']]))
    if result['status'] != 'accepted':
        raise RuntimeError(f"withdraw: {result.get('reason')}")
    return engine


def matrix(out, case_name):
    case = CASES[case_name]
    scene, branch, history = load_case(case_name)
    base = withdrawn(scene, branch, history, case)
    items = declarations(base, case)
    rows = []

    def record(order):
        engine = withdrawn(scene, branch, history, case)
        steps = []
        for name in order:
            row = configure(engine, items[name])
            steps.append({'item': name, **row})
            if row['status'] != 'accepted':
                break
        last = steps[-1]
        rows.append({'order': list(order), 'status': last['status'] if len(steps) == len(order) else 'blocked',
                     'refusal': next((s['code'] for s in steps if s['status'] != 'accepted'), None),
                     'refusedItem': next((s['item'] for s in steps if s['status'] != 'accepted'), None),
                     'owner': next((OWNERS[s['item']] for s in steps if s['status'] != 'accepted'), None),
                     'steps': steps})
        print(json.dumps(rows[-1], default=str)[:400], flush=True)
        return engine

    for name in items:
        record((name,))
    for a, b in itertools.permutations(items, 2):
        record((a, b))
    engine = record(tuple(items))
    smoke = []
    if rows[-1]['status'] == 'accepted':
        for label, action in (('rest 0.5 s', {'slot': 'right', 'operation': 'inspect', 'duration': .5}),
                              *[(f'recorded {i}', branch['actions'][i]) for i in (271, 272, 273, 274)]):
            start = time.perf_counter()
            result = engine.step(copy.deepcopy(action))
            smoke.append({'label': label, 'status': result['status'], 'code': result.get('reasonCode') or result.get('reason'),
                          'wallS': time.perf_counter() - start})
            print(json.dumps(smoke[-1]), flush=True)
    (out / 'compatibility.json').write_text(json.dumps({'case': case_name, 'rows': rows, 'smoke': smoke}, indent=1, default=str))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('matrix',))
    parser.add_argument('out', type=Path)
    parser.add_argument('--case', default='ctrl1277', choices=sorted(CASES))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.mode == 'matrix':
        matrix(args.out, args.case)


if __name__ == '__main__':
    main()
