#!/usr/bin/env python3
"""Debrief a replayed host operation from its authenticated state history.

  host_operation_debrief.py PACKAGE.ressectionlab OUTPUT.json

Reads PACKAGE.json (the accepted receipt) and PACKAGE.states.jsonl.gz (written
by ``rehearse_host_glioma.py audit``). The hidden engine ledger (removed cells,
ooze cells and rates, wounds, injury) is used here only to score what the
operator decided; it never fed the operator. Missing evidence stays UNKNOWN.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]


def _states(path, wanted):
    found = {}
    with gzip.open(path, 'rt') as stream:
        for line in stream:
            row = json.loads(line)
            if row['position'] in wanted:
                found[row['position']] = row['state']
                if len(found) == len(wanted):
                    break
    return found


def _ooze(state):
    s = state.get('vesselBleedingV1')
    if s is None:
        return {'status': 'UNKNOWN', 'reason': 'No bleeding model is declared for this episode.'}
    active = [e for e in s.get('oozeCells', {}).values() if not e[3] and e[1] > 0]
    stopped = {}
    for e in s.get('oozeCells', {}).values():
        if e[3]:
            stopped[str(e[3])] = stopped.get(str(e[3]), 0) + 1
    return {'activeOozeFaces': len(active), 'activeAreaMm2': float(sum(e[1] for e in active)),
            'rateMm3PerSecond': s.get('rateMm3PerSecond'), 'bloodLossMm3': s.get('bloodLossMm3'),
            'tumourOozeMm3': s.get('tumourOozeMm3'), 'stoppedByMechanism': stopped,
            'openVesselWounds': sorted(k for k, w in s.get('wounds', {}).items() if w['sealFraction'] < 1),
            'blockedReservoirMm3': float(sum(s.get('reservoirMm3', {}).values()))}


def _cavity_and_extent(scene, labels, removed_mask, lesion, envelope):
    """Engine cavity components, retained septa inside the planned extent and the extent left behind."""
    from scipy import ndimage
    shape = scene.shape
    materials = {r['id']: r['material'] for r in scene.regions}
    soft = np.isin(labels, [i for i, m in materials.items() if m in ('soft_tissue', 'tumor', 'vessel')])
    cavity = (removed_mask & soft).reshape(shape)
    _, components = ndimage.label(cavity, structure=np.ones((3, 3, 3), bool))
    outside = np.zeros(labels.size, bool)
    for runs in scene.properties.get('hostTractMembershipV1', {}).get('regions', {}).values():
        cells = np.concatenate([np.arange(a, a + n) for a, n in runs])
        outside[cells[~envelope[cells]]] = True
    d_tract = ndimage.distance_transform_edt(~outside.reshape(shape), sampling=scene.spacing)
    vessel = np.isin(labels, [i for i, m in materials.items() if m == 'vessel']).reshape(shape)
    extent = lesion.reshape(shape) & (d_tract > 3.) & ~vessel
    retained = extent & ~cavity
    thin = {}
    for gap in (1, 2):
        mask = np.zeros(shape, bool)
        for axis in range(3):
            low = np.roll(cavity, gap, axis)
            high = np.roll(cavity, -1, axis) if gap == 1 else np.roll(cavity, -1, axis) | np.roll(cavity, -2, axis)
            mask |= retained & low & high
        thin[gap] = int(mask.sum())
    left = np.argwhere(retained)
    centres = left @ scene.affine[:3, :3].T + scene.affine[:3, 3] if len(left) else np.zeros((0, 3))
    voxel = float(scene.voxel_mm3)
    return {'connectedComponents': int(components),
            'retainedSeptumCells': {'oneCellThick': thin[1], 'upToTwoCellsThick': thin[2]},
            'thinnestRetainedWallInsideExtentCells': 1 if thin[1] else (2 if thin[2] else '3 or more'),
            'plannedExtentMm3': float(extent.sum()) * voxel, 'plannedExtentRemovedMm3': float((extent & cavity).sum()) * voxel,
            'plannedExtentLeftMm3': float(retained.sum()) * voxel,
            'plannedExtentLeftCentroidRasMm': centres.mean(axis=0).tolist() if len(centres) else None,
            'plannedExtentLeftBoundsRasMm': [centres.min(axis=0).tolist(), centres.max(axis=0).tolist()] if len(centres) else None,
            'definition': 'Planned extent: generated lesion less cells within 3 mm of a tract estimate outside the '
                          'lesion and vessel cells (preoperative, unshifted source grid).'}


def debrief(package, output):
    from resectionlab.surgical_environment import load_environment
    from resectionlab.imaging import read_case_artifacts
    receipt = json.loads(package.with_suffix('.json').read_text())
    toolbox = read_case_artifacts(package)['surgical_toolbox']
    scene = load_environment(package, branch_id=toolbox['branchId'])
    actions = receipt['actions']
    readiness = [row['index'] for row in actions if row['action'].get('operation') == 'assessClosure']
    final = receipt['position']
    states = _states(package.with_suffix('.states.jsonl.gz'), set(readiness) | {final})
    end = states[final]
    labels = scene.labels.ravel()
    removed = np.asarray(end['removed'], dtype=np.int64)
    removed_mask = np.zeros(labels.size, dtype=bool)
    removed_mask[removed] = True
    regions = {r['id']: r for r in scene.regions}
    voxel = float(scene.voxel_mm3)
    by_region = {}
    for rid in np.unique(labels[removed]):
        by_region[regions[int(rid)]['name']] = float(np.count_nonzero(labels[removed] == rid)) * voxel
    tumour_ids = [r['id'] for r in scene.regions if r['material'] == 'tumor']
    lesion = np.isin(labels, tumour_ids)
    core = labels == next((r['id'] for r in scene.regions if r['name'] == 'Tumour core'), -1)
    rim = labels == next((r['id'] for r in scene.regions if r['name'] == 'Tumour rim'), -1)
    from scipy import ndimage
    envelope = ndimage.binary_fill_holes(lesion.reshape(scene.shape)).ravel()
    tracts = {}
    for name, runs in scene.properties.get('hostTractMembershipV1', {}).get('regions', {}).items():
        cells = np.concatenate([np.arange(s, s + n) for s, n in runs])
        gone = removed_mask[cells]
        tracts[name] = {'removedMm3': float(gone.sum()) * voxel,
                        'insideLesionMm3': float((gone & envelope[cells]).sum()) * voxel,
                        'outsideLesionMm3': float((gone & ~envelope[cells]).sum()) * voxel}
    brain = [r['id'] for r in scene.regions if r['material'] == 'soft_tissue'
             and r['name'] not in ('Scalp skin', 'Subcutaneous tissue and galea', 'Other head tissue')]
    nontarget_brain = float(np.count_nonzero(np.isin(labels[removed], brain))) * voxel
    result = {
        'schema': 'resectionlab.host-operation-debrief.v1', 'package': package.name, 'finalStateId': receipt['finalId'],
        'actions': final, 'simulatedSeconds': actions[-1]['elapsedSeconds'] if actions else None,
        'scope': 'Scores the recorded decisions with the hidden engine ledger after the operation. '
                 'Synthetic lesion on estimated healthy anatomy; patient function and outcome UNKNOWN.',
        'tumour': {'totalMm3': float(lesion.sum()) * voxel, 'removedMm3': float((lesion & removed_mask).sum()) * voxel,
                   'coreTotalMm3': float(core.sum()) * voxel, 'coreRemovedMm3': float((core & removed_mask).sum()) * voxel,
                   'rimTotalMm3': float(rim.sum()) * voxel, 'rimRemovedMm3': float((rim & removed_mask).sum()) * voxel},
        'removedByRegionMm3': by_region, 'nonTargetBrainRemovedMm3': nontarget_brain,
        'tractEstimatesRemoved': tracts,
        'injury': {k: end.get('injuryV1', {}).get(k) for k in ('totalsMm3', 'byRegionMm3')},
        'bleedingAtClosure': _ooze(end),
        'readinessRecords': [{'actionNumber': n, 'record': (end.get('closureReadinessV1') or {}).get('records', [{}])[i]
                              if i < len((end.get('closureReadinessV1') or {}).get('records', [])) else None,
                              'hiddenLedgerAtRecord': _ooze(states[n])} for i, n in enumerate(readiness)],
        'closureBegan': (end.get('closureReadinessV1') or {}).get('closureBegan'),
        'closureChecks': (end.get('closureReadinessV1') or {}).get('closureChecks'),
        'phaseBoundaries': receipt.get('phaseBoundaries'),
        'decisions': [{'actionNumber': row['index'], 'elapsedSeconds': row['elapsedSeconds'],
                       **row['action']['assessment']} for row in actions
                      if row['action'].get('operation') == 'assessResection'],
        'partialActions': sum(row['status'] == 'partial' for row in actions),
        'wallSecondsInBridgeSteps': sum(row.get('wallMs', 0.) for row in actions) / 1000.,
    }
    result['cavity'] = _cavity_and_extent(scene, labels, removed_mask, lesion, envelope)
    work = [row for row in actions if row['label'].startswith(('Open the corridor', 'Debulk'))]
    if work:
        minutes = (work[-1]['elapsedSeconds'] - work[0]['elapsedSeconds']) / 60.
        result['debulkRate'] = {
            'simulatedMinutes': minutes,
            'tumourMm3PerMinute': result['tumour']['removedMm3'] / minutes if minutes > 0 else None,
            'reference': 'No published CUSA debulking rate is bound here; the 40 mm3/s profile capacity is assumed-research.'}
    operator = next((row['resectionState'] for row in reversed(actions) if 'resectionState' in row), {})
    result['handsCrossedReentries'] = operator.get('handsCrossedReentries', [])
    result['skippedWork'] = operator.get('skippedWork', [])
    cavity = result['cavity']
    stop = next((row['action']['assessment'] for row in reversed(actions)
                 if row['action'].get('operation') == 'assessResection'
                 and row['action']['assessment']['decision'] == 'stop'), None)
    result['stopRule'] = None if stop is None else {
        'reason': stop['reason'], 'note': stop.get('note'),
        'plannedExtentMm3': cavity['plannedExtentMm3'], 'plannedExtentRemovedMm3': cavity['plannedExtentRemovedMm3'],
        'plannedExtentLeftMm3': cavity['plannedExtentLeftMm3'],
        'plannedExtentRemovedFraction': (cavity['plannedExtentRemovedMm3'] / cavity['plannedExtentMm3']
                                         if cavity['plannedExtentMm3'] else None),
        'tumourRemovedMm3': result['tumour']['removedMm3'],
        'tumourLeftMm3': result['tumour']['totalMm3'] - result['tumour']['removedMm3']}
    began = result['closureBegan'] or {}
    unseen = began.get('unseenBleedingAtClosure')
    result['postoperativeHaematomaRisk'] = (
        'UNKNOWN' if unseen is None or unseen.get('status') == 'UNKNOWN' else
        {'modeledBleedingAtClosure': unseen.get('status'), 'rateMm3PerSecond': unseen.get('rateMm3PerSecond'),
         'activeOozeAreaMm2': unseen.get('activeOozeAreaMm2'), 'openVesselWounds': unseen.get('openVesselWounds'),
         'blockedReservoirMm3': unseen.get('blockedReservoirMm3'), 'bloodLossToClosureMm3': unseen.get('bloodLossMm3'),
         'meaning': 'Modeled bleeding the windows did not show when the field was covered; clinical '
                    'significance UNKNOWN.'})
    t = result['tumour']
    t['removedFraction'] = t['removedMm3'] / t['totalMm3'] if t['totalMm3'] else None
    t['coreRemovedFraction'] = t['coreRemovedMm3'] / t['coreTotalMm3'] if t['coreTotalMm3'] else None
    t['rimRemovedFraction'] = t['rimRemovedMm3'] / t['rimTotalMm3'] if t['rimTotalMm3'] else None
    output.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    return result


if __name__ == '__main__':
    print(json.dumps(debrief(Path(sys.argv[1]), Path(sys.argv[2])), indent=1)[:4000])
