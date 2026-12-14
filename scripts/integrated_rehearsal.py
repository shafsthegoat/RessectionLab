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

``point OUT``   brings the checkpoint to its declaration state by rule and writes
``declaration-state.json`` (the withdrawals used and the state id).

Declaration state (``setup_blockers``, the CTRL_1277 precedent): after the dural
opening, both tools withdrawn with no holds and the lattice quiescent. A tool
inserted at the checkpoint leaves along its slot's last recorded withdrawal.

The sandbox set (``opening_declarations`` and ``patch_declarations``) reads the
values the desktop declares from ``desktop/src/integrated-configuration.json``.
Its patch centre is the case's cortical-contact landmark, else the centre of the
dural opening (``patch_centre``), never a tool pose. With no uncut lumen inside
the declared reach, embedded vessels are reported not applicable at that site
with the nearest lumen distance, and membranes follow.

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
    # The dura-open, CUSA stand-off fork at action 275 used by the material-boundary evidence. The declaration
    # state is found by rule (declaration_state), not by an action index.
    'ctrl1277': {'package': DRIVE / 'fluid-local-transport-v3/cusa-standoff.ressectionlab',
                 'history': DRIVE / 'fluid-local-transport-v3/cusa-standoff.json',
                 'vessels': ['path-494'], 'vesselMarginMm': 6.},
}
# The sandbox's integrated configuration: the one file the desktop (practice-input.ts) also reads.
CONFIGURATION = Path(__file__).resolve().parents[1] / 'desktop' / 'src' / 'integrated-configuration.json'


def sandbox_configuration(path=CONFIGURATION):
    configuration = json.loads(Path(path).read_text())
    if configuration.get('schema') != 'resectionlab.integrated-configuration.v1':
        raise ValueError('INTEGRATED_CONFIGURATION_SCHEMA')
    return configuration


def opening_declarations(configuration=None):
    """The sandbox set's intact part, recorded after the patient position: stepping, removal field 2, fluid law 4.

    Fluid law 4 needs the position (FLUID_LAW_2_REQUIRES_PATIENT_POSITION) and the removal field (its container
    is the open space of the material field). The patch items wait for ``declaration_state``.
    """
    c = configuration or sandbox_configuration()
    return [{'slot': 'left', 'operation': 'configure', **c['stepping']},
            {'slot': 'left', 'operation': 'configure', 'removalField': dict(c['removalField'])},
            {'slot': 'left', 'operation': 'configure', 'fluidLawRevision': c['fluidLawRevision']}]


def patch_centre(engine, landmarks=None):
    """The patch centre by rule (``resectionlab.surgical_patch_centre``): the cortical-contact landmark, else the
    centre of the exposed field (cortex under the dural opening). Never a tool pose; (None, None) when UNKNOWN."""
    from resectionlab.surgical_patch_centre import patch_centre as rule
    return rule(engine.scene, landmarks)


def vessel_reach(engine, centre, configuration=None, *, all_candidates=False):
    """Lumen paths the embedded-vessel declaration can take at this patch, as the desktop selects them.

    Mirrors practice-input.ts integratedVesselPaths: uncut, unbreached paths with a point inside the patch
    half-width plus margin (in source cells per axis) whose clipped span holds two rod nodes, nearest first, at
    most the engine limit. Prepared starts request the ranked list before the cap and assess each rod against
    the configured element box. Also returns the nearest uncut lumen point (mm) for a not-applicable note.
    """
    from resectionlab import surgical_vessel_lumen as lumen
    patch = (configuration or sandbox_configuration())['patch']
    half, margin, node = patch['halfWidthMm'], patch['vesselMarginMm'], patch['vesselNodeSpacingMm']
    state = engine.state.get(lumen.PROPERTY) or {}
    cut = set(state.get('cuts', {})) | set(state.get('lateralBreaches', {}))
    inverse = np.linalg.inv(engine.scene.affine)
    spacing = np.linalg.norm(engine.scene.affine[:3, :3], axis=0)
    c = np.asarray(centre, float)
    index_centre = (inverse @ np.r_[c, 1.])[:3]
    reach = (half + margin) / spacing
    rows, nearest = [], None
    for section in getattr(engine.scene, '_vessel_lumen_sections', ()) or ():
        name = section.row['id']
        if name in cut:
            continue
        points = np.asarray(lumen._positions(engine, section), float)
        if not len(points):
            continue
        distance = float(np.linalg.norm(points - c, axis=1).min())
        nearest = distance if nearest is None else min(nearest, distance)
        stations = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
        inside = np.all(np.abs(points @ inverse[:3, :3].T + inverse[:3, 3] - index_centre) <= reach, axis=1)
        if not inside.any():
            continue
        first, last = stations[inside].min(), stations[inside].max()
        if min(stations[-1], last + margin) - max(0., first - margin) >= 2 * node:
            rows.append((float(np.linalg.norm(points[inside] - c, axis=1).min()), name))
    paths = list(dict.fromkeys(name for _, name in sorted(rows)))
    if not all_candidates:
        paths = paths[:patch['maxVesselPaths']]
    return {'paths': paths, 'nearestLumenMm': nearest, 'reachMm': half + margin}


def tissue_declaration(engine, centre, configuration=None):
    """The sandbox set's Hex8 revision-4 declaration at ``centre``; with ``staticLatticeRevision`` only when the
    state holds a legacy lattice at rest (``surgical_patch_centre.static_lattice_needed``)."""
    from resectionlab.surgical_patch_centre import static_lattice_needed
    c = configuration or sandbox_configuration()
    patch = c['patch']
    held = engine.state.get('tissueMechanicsV3')
    elements = (held or {}).get('declaration', {}).get('cellsPerElement', patch['cellsPerElement'])
    declaration = {**c['tissueMechanics'], 'centerRasMm': [float(v) for v in centre],
                   'halfWidthMm': float(patch['halfWidthMm']), 'cellsPerElement': elements}
    if static_lattice_needed(engine):
        declaration['staticLatticeRevision'] = c['staticLatticeRevision']
    return declaration


def patch_declarations(engine, centre, configuration=None, slot='left', *, all_vessel_candidates=False):
    """The sandbox set's patch part at ``centre``: Hex8 revision 4, inactive CUSA contact, embedded vessels, membranes.

    Returns (actions, notes). With no qualifying lumen inside the declared reach, embedded vessels are not
    applicable at this site: a note with the nearest lumen distance, and the sequence continues.
    With all_vessel_candidates, the caller admits and caps the proposed paths before stepping that action.
    """
    c = configuration or sandbox_configuration()
    patch, centre = c['patch'], [float(v) for v in centre]
    actions = [{'slot': slot, 'operation': 'configure', 'tissueMechanics': tissue_declaration(engine, centre, c)},
               {'slot': slot, 'operation': 'configure', 'cusaPassiveContactRevision': c['cusaPassiveContactRevision']}]
    notes = []
    vessels = vessel_reach(engine, centre, c, all_candidates=all_vessel_candidates)
    if vessels['paths']:
        actions.append({'slot': slot, 'operation': 'configure',
                        'embeddedVessels': {'revision': c['embeddedVesselsRevision'], 'paths': vessels['paths'],
                                            'marginMm': float(patch['vesselMarginMm'])}})
    else:
        notes.append({'item': 'embeddedVessels', 'status': 'not-applicable',
                      'reason': ('no uncut vessel lumen within the declared reach of the patch'
                                 if vessels['nearestLumenMm'] is not None else 'the case declares no uncut vessel lumen'),
                      'nearestLumenMm': vessels['nearestLumenMm'], 'reachMm': vessels['reachMm']})
    actions.append({'slot': slot, 'operation': 'configure',
                    'membranes': {'revision': c['membranesRevision'],
                                  'arachnoid': {'centerRasMm': centre, 'radiusMm': float(patch['arachnoidRadiusMm'])}}})
    return actions, notes


def setup_blockers(engine, landmarks=None):
    """Why this state is not a declaration state; empty when it is.

    The rule (the CTRL_1277 precedent): after the dural opening (scalp and dura reflected, bone parked), both
    tools withdrawn with no holds, and the lattice quiescent as the Hex8 revision-4 declaration requires: no
    lattice velocity, and displacement only where a resting revision-3 patch owns it, or, for a legacy lattice
    at rest (every velocity exactly zero), carried unchanged by ``staticLatticeRevision: 1``, which
    ``surgical_tissue_mechanics_v4.static_lattice`` admits for the declaration at the patch centre by rule.
    """
    from resectionlab import surgical_operative_exposure as exposure
    from resectionlab import surgical_tissue_mechanics_v4 as v4
    from resectionlab.surgical_patch_centre import static_lattice_needed
    blockers = []
    # Under exposureGateRevision 1 the patch is mechanics of the brain and waits for no stage of the opening.
    if exposure.PROPERTY not in engine.state or not (exposure._access(engine) or exposure.free_operation(engine)):
        blockers.append('dura not open')
    if any(s['active'] or s['inserted'] for s in engine.state['slots'].values()) or engine.state['holds']:
        blockers.append('a tool is inserted or holding')
        return blockers
    velocities = engine.state['deformationModel']['velocities']
    if any(float(x) != 0. for v in velocities.values() for x in v):
        blockers.append('lattice moving')
    elif static_lattice_needed(engine):
        centre, _ = patch_centre(engine, landmarks)
        if centre is None:
            blockers.append('lattice displaced (static; patch centre unknown)')
        else:
            try:
                v4.static_lattice(engine, tissue_declaration(engine, centre))
            except ValueError as error:
                blockers.append(f'lattice displaced ({error})')
    elif engine.state.get('deformation') or velocities:
        try:
            if v4._revision3_upgrade(engine) is None:
                blockers.append('lattice displaced')
        except ValueError:
            blockers.append('lattice displaced')
    return blockers


def withdrawal(branch, slot):
    """The slot's own exit route: its last recorded withdraw in the branch (a pathless withdraw if none)."""
    for index in range(len(branch['actions']) - 1, -1, -1):
        action = branch['actions'][index]
        if action.get('slot') == slot and action.get('operation') == 'withdraw':
            return index, copy.deepcopy(action)
    return None, {'slot': slot, 'operation': 'withdraw', 'duration': .5}


def declaration_state(engine, branch):
    """Bring a dura-open checkpoint to its declaration state by rule; returns the withdrawals used.

    Each inserted tool leaves along its slot's last recorded withdrawal; the state must then pass
    ``setup_blockers`` (else ValueError with the reasons).
    """
    used = []
    for slot, row in sorted(engine.state['slots'].items()):
        if row['inserted'] or row['active']:
            index, action = withdrawal(branch, slot)
            result = engine.step(action)
            if result['status'] != 'accepted':
                raise ValueError(f"withdraw {slot}: {result.get('reason')}")
            used.append({'slot': slot, 'recordedIndex': index, 'stateId': engine.state_id})
    blockers = setup_blockers(engine)
    if blockers:
        raise ValueError('NOT_A_DECLARATION_STATE: ' + ', '.join(blockers))
    return used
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
    c = sandbox_configuration()
    centre = engine.state['tissueMechanicsV3']['declaration']['centerRasMm']
    return {
        'removalField2': {'removalField': {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1'}},
        'tissueMechanics4': {'tissueMechanics': {**c['tissueMechanics'], 'centerRasMm': centre, 'halfWidthMm': 6.,
                                                 'cellsPerElement': 2}},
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
    declaration_state(engine, branch)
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


def point(out, case_name):
    """Where the rule puts the declaration state on a case's checkpoint (withdrawals used, state id)."""
    scene, branch, history = load_case(case_name)
    engine = fork(scene, branch, history)
    before = setup_blockers(engine)
    used = declaration_state(engine, branch)
    row = {'case': case_name, 'checkpoint': branch['checkpoint']['position'], 'blockersAtCheckpoint': before,
           'withdrawals': used, 'stateId': engine.state_id}
    print(json.dumps(row), flush=True)
    (out / 'declaration-state.json').write_text(json.dumps(row, indent=1))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('matrix', 'point'))
    parser.add_argument('out', type=Path)
    parser.add_argument('--case', default='ctrl1277', choices=sorted(CASES))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.mode == 'matrix':
        matrix(args.out, args.case)
    elif args.mode == 'point':
        point(args.out, args.case)


if __name__ == '__main__':
    main()
