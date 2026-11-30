"""Opt-in closure readiness: the engine justifies each field-covering closure action from recorded evidence.

A driver opts in by submitting one ``assessClosure`` action carrying
``closureReadiness: {'revision': 1, ...}``. Episodes that never submit one keep
their state and identities unchanged: nothing here runs and no closure action
is checked.

The record gates closure on observable criteria only:

(a) ``stopDecision``: a recorded stop decision (the latest ``assessResection``
    with decision ``stop``), its reason and category, and the operator's
    residual estimate or UNKNOWN;
(b) ``footprintCoversCavity``: the operator's declared window footprint covers
    every column of the current resection cavity seen along the declared axial
    view. The cavity is the engine's vacancy left by removed intracranial
    tissue, at its current (shifted) position. The record fails, and does not
    shrink the cavity, when a column is outside the footprint;
(c) ``fieldVisible``: two consecutive matched axial windows (same aim and
    footprint, each at least ``WINDOW_SECONDS``) are the two actions before the
    record, and at all four window ends at least ``MIN_ASSESSABLE_FRACTION`` of
    the footprint columns, and of the cavity columns, are seen: a column hidden
    by an instrument, a placed object or pooled liquid counts against it;
(d) ``visibleReturn``: per-column signed liquid change in each window over
    every column whose liquid the view can attribute (losses and gains both
    reported). The gross gain and the largest column gain stay below
    ``RETURN_THRESHOLD_MM3``, and liquid leaving the attributed columns (net
    loss, which drains into volume the view cannot see) stays below
    ``DRAIN_TOLERANCE_MM3``. Tumour-bed and parenchymal ooze that reaches the
    seen cavity appears here; ooze that collects out of view does not;
(e) ``retainedHaemostats``: each retained haemostat with the bed beneath it UNKNOWN;
(f) ``itemsCounted``: every removable field item counted out, none carried.

The engine ledger (open vessel wounds, blocked reservoirs, active ooze sites at
the time of the record) is stored beside the criteria as ``engineLedger``. It
never gates closure and never reaches the operator view. A missing bleeding
model makes it UNKNOWN. When closure proceeds over bleeding the ledger still
holds, that is recorded as a consequence (``unseenBleedingAtClosure``).

Each record is bound to the state it assessed: a digest of the removed cells
and the vessel wound identifiers, valid for ``VALIDITY_SECONDS`` of simulated
time. In guarded mode every closure transition taken while the dural opening
is still uncovered is refused unless the latest record passed, its binding is
unchanged and it is still valid. Unguarded, closure proceeds and each check
states whether haemostasis was resolved by recorded criteria.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

import numpy as np

PROPERTY = 'closureReadinessV1'
REVISION = 1
OPERATION = 'assessClosure'
# assumed-research: the matched axial observation window used by the host
# rehearsal operator before closure.
WINDOW_SECONDS = 20.
# assumed-research: one 1 mm working-grid voxel-equivalent of visible liquid per
# 20 s window, the operator's existing reporting threshold. Implied rate below
# which return is not resolved: 1 mm3 / 20 s = 0.05 mm3/s.
RETURN_THRESHOLD_MM3 = 1.
IMPLIED_RATE_MM3_PER_S = RETURN_THRESHOLD_MM3 / WINDOW_SECONDS
# assumed-research: at least this fraction of footprint columns, and of cavity
# columns, must be seen (not hidden by hardware or pooled liquid) at every window end.
MIN_ASSESSABLE_FRACTION = .9
# assumed-research: net liquid leaving the attributed columns in one window
# (mm3) above which the field is draining into volume the view cannot see.
DRAIN_TOLERANCE_MM3 = .1
# assumed-research: simulated seconds a passing record justifies field-covering closure actions.
VALIDITY_SECONDS = 120.
STOP_REASONS = {
    'functional-risk': 'functional boundary', 'vascular-risk': 'vascular boundary',
    'uncontrolled-bleeding': 'uncontrolled bleeding', 'goal-reached': 'planned extent reached',
    'planned-accessible-tissue': 'planned extent reached', 'uncertain-margin': 'uncertain margin',
    'limited-exposure': 'limited exposure (instrument access)', 'field-visibility': 'field visibility',
    'declared-budget-spent': 'operator time budget', 'other': 'other',
}
_KEYS = {'revision', 'guarded', 'residualEstimateMm3', 'note'}
_intracranial_memo = {}


def validate(engine, action):
    if not engine._operative:
        raise ValueError('CLOSURE_READINESS_REQUIRES_OPERATIVE_SCENE')
    if (set(action) != {'slot', 'operation', 'duration', 'closureReadiness'} or action['operation'] != OPERATION
            or type(action['duration']) not in (int, float) or action['duration'] != 0):
        raise ValueError('CLOSURE_READINESS_REQUIRES_STATIONARY_ZERO_TIME_ACTION')
    request = action['closureReadiness']
    if (type(request) is not dict or set(request) - _KEYS or type(request.get('revision')) is not int
            or request['revision'] != REVISION or type(request.get('guarded')) is not bool):
        raise ValueError('INVALID_CLOSURE_READINESS_REQUEST')
    residual = request.get('residualEstimateMm3', 'UNKNOWN')
    if residual != 'UNKNOWN' and (type(residual) not in (int, float) or not math.isfinite(residual) or residual < 0):
        raise ValueError('INVALID_CLOSURE_READINESS_RESIDUAL_ESTIMATE')
    note = request.get('note')
    if note is not None and (type(note) is not str or not note.strip() or len(note) > 320 or not note.isprintable()):
        raise ValueError('INVALID_CLOSURE_READINESS_NOTE')
    state = engine.state.get(PROPERTY)
    if state is not None and state['guarded'] and not request['guarded']:
        raise ValueError('CLOSURE_READINESS_GUARD_CANNOT_BE_RELAXED')
    if state is not None and state.get('closureBegan') is not None:
        raise ValueError('CLOSURE_READINESS_AFTER_CLOSURE_BEGAN')


def _intracranial(scene):
    key = scene.identity
    if key not in _intracranial_memo:
        from .surgical_brain_shift import intracranial_region_ids
        try:
            ids = intracranial_region_ids(scene)
        except ValueError:
            ids = [r['id'] for r in scene.regions if r['material'] in ('soft_tissue', 'tumor', 'vessel')]
        _intracranial_memo.clear()
        _intracranial_memo[key] = np.asarray(ids, dtype=np.int64)
    return _intracranial_memo[key]


def cavity_columns(engine):
    """(i, j) columns of the current resection cavity: removed intracranial tissue at its current position."""
    scene = engine.scene
    removed = np.asarray(engine.state['removed'], dtype=np.int64)
    if not len(removed):
        return set()
    removed = removed[np.isin(scene.labels.ravel()[removed], _intracranial(scene))]
    bodies = engine._operative_body_for_cell
    removed = np.asarray([c for c in removed.tolist() if c not in bodies], dtype=np.int64)
    if not len(removed):
        return set()
    from .surgical_brain_shift import current_cells
    i, j, _ = np.unravel_index(current_cells(engine, removed), scene.shape)
    return set(zip(i.tolist(), j.tolist()))


def _windows(engine):
    """The two most recent axial inspections, if they are the two most recent actions."""
    rows = [(index, row) for index, row in enumerate(engine.state['observations'])
            if row.get('kind') == 'surface-fluid-inspection']
    if len(rows) < 2:
        return None, 'Two recorded axial observation windows are required.'
    (i, first), (j, second) = rows[-2:]
    count = len(engine.actions)
    if second['actionNumber'] != count or first['actionNumber'] != count - 1:
        return None, 'The two windows must be the two actions immediately before this assessment.'
    return (i, first, j, second), None


def _column_changes(before, after):
    """Signed liquid change per attributed column; columns that emptied report their loss."""
    old = {tuple(p['ij']): p['mixedFluidMm3'] for p in before['pools']}
    new = {tuple(p['ij']): p['mixedFluidMm3'] for p in after['pools']}
    return {ij: new.get(ij, 0.) - old.get(ij, 0.) for ij in sorted(old.keys() | new.keys())}


def _field_criteria(engine):
    """Criteria (b), (c) and (d) from the two recorded windows."""
    from .surgical_resection_assessment import _field_columns
    found, problem = _windows(engine)
    if found is None:
        failed = {'passed': False, 'reason': problem}
        return dict(failed), dict(failed), dict(failed)
    i, first, j, second = found
    samples = [first['before'], first['after'], second['before'], second['after']]
    durations = [first['after']['elapsedSeconds'] - first['before']['elapsedSeconds'],
                 second['after']['elapsedSeconds'] - second['before']['elapsedSeconds']]
    footprints = [sample.get('assessableColumns') for sample in samples]
    evidence = {'observationIndices': [i, j], 'actionNumbers': [first['actionNumber'], second['actionNumber']],
                'aimRasMm': first['aimRasMm'], 'radiusMm': first['radiusMm'], 'windowSeconds': durations}
    problem = None
    if first.get('fieldOpticsRevision') != 2 or second.get('fieldOpticsRevision') != 2:
        problem = 'Both windows need the hardware-aware field optics.'
    elif first['aimRasMm'] != second['aimRasMm'] or first['radiusMm'] != second['radiusMm']:
        problem = 'The two windows do not share one aim and footprint.'
    elif min(durations) < WINDOW_SECONDS - 1e-6:
        problem = f'Each window must last at least {WINDOW_SECONDS:g} s.'
    elif abs(second['before']['elapsedSeconds'] - first['after']['elapsedSeconds']) > 1e-6:
        problem = 'The windows are not consecutive in time.'
    elif any(f is None for f in footprints):
        problem = 'The windows did not record their column footprint (declare fieldRadiusMm).'
    elif any([tuple(c[:2]) for c in f] != [tuple(c[:2]) for c in footprints[0]] for f in footprints):
        problem = 'The assessable footprint changed between samples.'
    if problem is not None:
        failed = {'passed': False, 'reason': problem, **evidence}
        return dict(failed), dict(failed), dict(failed)
    # (b) The declared footprint against the current cavity.
    columns, _ = _field_columns(engine.scene, first['aimRasMm'], radius=first['radiusMm'])
    ii, jj, _ = np.unravel_index(columns[:, 0], engine.scene.shape)
    footprint = set(zip(ii.tolist(), jj.tolist()))
    cavity = cavity_columns(engine)
    outside = sorted(cavity - footprint)
    coverage = {'passed': not outside, 'footprintColumns': len(footprint),
                'cavityColumns': len(cavity), 'cavityColumnsOutsideFootprint': len(outside),
                'aimRasMm': first['aimRasMm'], 'radiusMm': first['radiusMm'],
                'definition': 'Columns of removed intracranial tissue at its current position, along the '
                              'declared axial view; the footprint must contain all of them.',
                'reason': (None if not outside else
                           f'{len(outside)} cavity columns lie outside the declared footprint; widen or re-aim it.')}
    # (c) Seen fraction of the footprint and of the cavity at every window end.
    footprint_fraction, cavity_fraction = [], []
    hidden_liquid, hidden_hardware = [], []
    for sample, listed in zip(samples, footprints):
        total = len(footprint)
        seen = {(a, b) for a, b, k in listed if k is not None}
        hidden_liquid.append(sum(1 for c in listed if c[2] is None))
        hidden_hardware.append(sample.get('hardwareOccludedColumns'))
        footprint_fraction.append(len(seen & footprint) / total if total else 0.)
        cavity_fraction.append(len(seen & cavity) / len(cavity) if cavity else 1.)
    worst = min(footprint_fraction + cavity_fraction)
    seen_ok = worst >= MIN_ASSESSABLE_FRACTION - 1e-12
    visibility = {'passed': bool(seen_ok), **evidence,
                  'minimumAssessableFraction': MIN_ASSESSABLE_FRACTION,
                  'footprintSeenFraction': footprint_fraction, 'cavitySeenFraction': cavity_fraction,
                  'columnsHiddenByLiquid': hidden_liquid, 'columnsHiddenByHardware': hidden_hardware,
                  'liningCoveredColumns': [sample.get('liningCoveredColumns', 0) for sample in samples],
                  'reason': (None if seen_ok else
                             f'Only {worst:.2f} of the columns were seen at a window end; hardware or pooled '
                             'liquid hid the rest. Clear the field and observe again.')}
    # (d) Signed per-column change over every attributed column; a net loss left the view.
    windows = []
    for before, after in ((first['before'], first['after']), (second['before'], second['after'])):
        changes = _column_changes(before, after)
        gain = math.fsum(max(0., v) for v in changes.values())
        loss = math.fsum(max(0., -v) for v in changes.values())
        windows.append({'grossGainMm3': gain, 'grossLossMm3': loss, 'netMm3': gain - loss,
                        'drainedOutOfViewMm3': max(0., loss - gain),
                        'largestColumnGainMm3': max([0., *changes.values()]),
                        'largestColumnLossMm3': max([0., *(-v for v in changes.values())]),
                        'attributedColumns': len(changes)})
    quiet = all(w['grossGainMm3'] < RETURN_THRESHOLD_MM3 and w['largestColumnGainMm3'] < RETURN_THRESHOLD_MM3
                for w in windows)
    retained = all(w['drainedOutOfViewMm3'] < DRAIN_TOLERANCE_MM3 for w in windows)
    passed = bool(quiet and retained)
    return_record = {
        'passed': passed, 'windows': windows, 'thresholdMm3PerWindow': RETURN_THRESHOLD_MM3,
        'impliedRateMm3PerSecond': IMPLIED_RATE_MM3_PER_S, 'drainToleranceMm3PerWindow': DRAIN_TOLERANCE_MM3,
        'thresholdProvenance': 'assumed-research: one voxel-equivalent per 20 s window',
        'method': 'Signed change per column whose liquid the view attributes; gross gain, gross loss and the net '
                  'loss that left the attributed columns are all reported.',
        'reason': (None if passed else 'Visible return reached the threshold.' if not quiet else
                   'Liquid drained from the seen columns into volume the view cannot see.')}
    return coverage, visibility, return_record


def _ledger(engine):
    """Engine-ledger bleeding state. Never gates closure and never reaches the operator."""
    state = engine.state.get('vesselBleedingV1')
    if state is None:
        return {'status': 'UNKNOWN', 'reason': 'No bleeding model is declared for this episode.',
                'evidenceClass': 'engine-ledger'}
    open_wounds = sorted(k for k, w in state['wounds'].items() if w['sealFraction'] < 1)
    active = [e for e in state.get('oozeCells', {}).values() if not e[3] and e[1] > 0]
    graph_ports = sorted(k for k, port in engine.state.get('vascularGraphV1', {}).get('ports', {}).items()
                         if isinstance(port, dict) and port.get('status', 'open') == 'open'
                         and not port.get('sealed', False))
    reservoir = math.fsum(state['reservoirMm3'].values())
    bleeding = bool(open_wounds or active or graph_ports or reservoir > 0.)
    return {'status': 'bleeding' if bleeding else 'none-modeled', 'openVesselWounds': open_wounds,
            'openGraphPorts': graph_ports, 'blockedReservoirMm3': reservoir,
            'activeOozeSites': len(active), 'activeOozeAreaMm2': math.fsum(e[1] for e in active),
            'rateMm3PerSecond': state.get('rateMm3PerSecond'), 'bloodLossMm3': state.get('bloodLossMm3'),
            'evidenceClass': 'engine-ledger',
            'meaning': 'Hidden model state, kept for the debrief. It does not decide closure.'}


def _objects(engine):
    objects = engine.state.get('operativeExposureV1', {}).get('objects', [])
    retained, outstanding, counted = [], [], []
    for obj in objects:
        if obj.get('body') != 'field':
            continue
        if obj['status'] == 'intended-retained':
            row = {'id': obj['id'], 'kind': obj['kind'], 'revision': obj.get('fieldDressingRevision'),
                   'bedBeneath': 'UNKNOWN'}
            if 'coveredCells' in obj:
                row['coveredSourceCells'] = len(obj['coveredCells'])
                row['coveredAreaMm2'] = obj.get('coveredAreaMm2')
            retained.append(row)
        elif obj['status'] == 'retrieved':
            counted.append(obj['id'])
        else:
            outstanding.append({'id': obj['id'], 'kind': obj['kind'], 'status': obj['status']})
    return ({'passed': True, 'retainedHaemostats': retained,
             'meaning': 'Each retained haemostat covers a bed whose state beneath it is UNKNOWN.'},
            {'passed': not outstanding, 'countedOut': counted, 'outstanding': outstanding,
             'exposureStays': sum(o['kind'] == 'retaining-stay' and o['status'] == 'placed' for o in objects),
             'meaning': 'Removable field items must be retrieved. Exposure stays are removed during closure.'})


def binding(engine):
    """Digest of the removed cells and vessel wound identifiers the record assessed."""
    wounds = sorted((engine.state.get('vesselBleedingV1') or {}).get('wounds', {}))
    payload = json.dumps({'removed': sorted(int(c) for c in engine.state['removed']), 'wounds': wounds},
                         separators=(',', ':'))
    return 'sha256:' + hashlib.sha256(payload.encode()).hexdigest()


def record(engine, action):
    request = action['closureReadiness']
    stop = engine.state.get('resectionAssessmentV1')
    stopped = stop is not None and stop['decision'] == 'stop'
    decision = {'passed': stopped, 'actionNumber': stop['actionNumber'] if stop else None,
                'reason': stop['reason'] if stop else None,
                'category': STOP_REASONS.get(stop['reason']) if stop else None,
                'note': stop.get('note') if stop else None,
                'residualEstimateMm3': request.get('residualEstimateMm3', 'UNKNOWN')}
    if not stopped:
        decision['problem'] = 'No recorded stop decision precedes this assessment.'
    coverage, visibility, liquid = _field_criteria(engine)
    haemostats, items = _objects(engine)
    criteria = {'stopDecision': decision, 'footprintCoversCavity': coverage, 'fieldVisible': visibility,
                'visibleReturn': liquid, 'retainedHaemostats': haemostats, 'itemsCounted': items}
    passed = all(row['passed'] for row in criteria.values())
    elapsed = engine.state['elapsedSeconds']
    entry = {'revision': REVISION, 'provenance': 'engine-assessment-of-recorded-evidence',
             'actionNumber': len(engine.actions) + 1, 'elapsedSeconds': elapsed,
             'guarded': request['guarded'], 'passed': passed, 'criteria': criteria,
             'bindingDigest': binding(engine), 'validUntilElapsedSeconds': elapsed + VALIDITY_SECONDS,
             'engineLedger': _ledger(engine),
             'functionalMargin': 'UNKNOWN', 'patientOutcome': 'UNKNOWN'}
    if 'note' in request:
        entry['note'] = request['note']
    state = engine.state.setdefault(PROPERTY, {'revision': REVISION, 'guarded': False, 'records': [],
                                               'closureBegan': None})
    state['guarded'] = state['guarded'] or request['guarded']
    state['records'].append(entry)
    # Closure transitions are checked by the reference step only.
    engine.__dict__['_native_disabled'] = 'closure-readiness-v1'
    failed = sorted(name for name, row in criteria.items() if not row['passed'])
    return {'status': 'accepted', 'reason': None, 'completedFraction': 1.,
            'events': [{'kind': 'closure_readiness_assessed', 'passed': passed, 'guarded': state['guarded'],
                        'failedCriteria': failed, 'actionNumber': entry['actionNumber']}]}


def _layer_closing(before, after):
    """Whether this transition starts returning the dura, bone or scalp, or places a closure fixture."""
    old = before.state['operativeExposureV1']
    new = after.state['operativeExposureV1']
    for name in ('dura', 'scalp'):
        if new['bodies'][name]['angleRad'] < old['bodies'][name]['angleRad'] - 1e-9:
            return name + ' returned'
    if old['bodies']['bone']['status'] == 'parked' and new['bodies']['bone']['status'] != 'parked':
        return 'bone flap lifted from its rest'
    states = {o['id']: o['status'] for o in old['objects']}
    for obj in new['objects']:
        if obj['kind'] in ('suture', 'bone-anchor') and obj['id'] not in states:
            return 'closure fixture placed'
        if (obj['kind'] == 'retaining-stay' and obj['body'] == 'dura' and states.get(obj['id']) == 'placed'
                and obj['status'] != 'placed'):
            return 'dural stay removed'
    return None


def _field_uncovered(engine):
    return engine.state['operativeExposureV1']['bodies']['dura']['angleRad'] > 1e-6


def check_transition(before, after, action):
    """Refuse or annotate each closure transition while the field is uncovered (opt-in state only)."""
    state = after.state.get(PROPERTY)
    if state is None or action.get('operation') == OPERATION:
        return
    if state.get('closureBegan') is not None and not _field_uncovered(before):
        return
    reason = _layer_closing(before, after)
    if reason is None:
        return
    latest = state['records'][-1]
    unchanged = binding(before) == latest['bindingDigest']
    valid = before.state['elapsedSeconds'] <= latest['validUntilElapsedSeconds'] + 1e-9
    current = latest['passed'] and unchanged and valid
    if state['guarded'] and not current:
        why = ('did not pass' if not latest['passed'] else
               'was taken on different tissue or vessel state' if not unchanged else 'has expired')
        raise ValueError(f'CLOSURE_READINESS_REQUIRED: the most recent closure readiness record {why}')
    check = {'actionNumber': len(before.actions) + 1, 'trigger': reason,
             'readinessActionNumber': latest['actionNumber'],
             'haemostasis': 'resolved-by-recorded-criteria' if current else 'unresolved'}
    if state.get('closureBegan') is None:
        ledger = _ledger(before)
        check['unseenBleedingAtClosure'] = (
            ledger if ledger['status'] != 'none-modeled' else {'status': 'none-modeled'})
        if ledger['status'] == 'bleeding':
            check['unseenBleedingAtClosure']['consequence'] = (
                'Closure began over modeled bleeding the windows did not show: a postoperative haematoma risk. '
                'Clinical significance UNKNOWN.')
        state['closureBegan'] = check
        state['closureChecks'] = []
    state['closureChecks'].append({k: v for k, v in check.items() if k != 'unseenBleedingAtClosure'})


def view(engine):
    state = engine.state.get(PROPERTY)
    return None if state is None else copy.deepcopy(state)


def operator_view(engine):
    """The operator sees the observable record; the engine ledger and unseen bleeding stay hidden."""
    state = view(engine)
    if state is None:
        return None
    for entry in state['records']:
        entry.pop('engineLedger', None)
    if state.get('closureBegan'):
        state['closureBegan'].pop('unseenBleedingAtClosure', None)
    return state
