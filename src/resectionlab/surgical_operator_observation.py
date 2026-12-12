"""Surgeon-facing observation at the displayed boundary. The full view supports separate debrief and geometry."""

import copy
from math import fsum

from . import surgical_suction_traction as traction
from .surgical_field_dressing import site as dressing_site
from .surgical_resection_assessment import compare_axial_surfaces, opening_survey, reading_indices

SETTINGS = ('radiusMm', 'depthMm', 'flowMm3PerSecond', 'power', 'jawOpeningMm', 'amplitudeMa',
            'frequencyHz', 'pulseWidthUs', 'rpm', 'forceN', 'amplitude', 'aspiration', 'irrigation', 'duty')
SITE_FIELDS = ('task', 'modality', 'polarity', 'result', 'response', 'measuredResponse', 'value', 'units',
               'amplitudeMa', 'frequencyHz', 'pulseWidthUs', 'source', 'provenance', 'uncertainty')


def _fields(row, names):
    return {name: copy.deepcopy(row[name]) for name in names if name in row}


def _navigation(row):
    region = row.get('imageRegion')
    registration = row.get('registration')
    return {'kind': 'navigation', 'reportedImageRasMm': row['reportedImageRasMm'][:],
            'imageRegion': _fields(region, ('name', 'material')) if region is not None else None,
            'distanceToPlannedTumourMm': row.get('distanceToPlannedTumourMm'),
            'registration': _fields(registration, ('declaredTargetErrorRmsMm', 'evidenceClass')) if registration else None,
            'shiftCompensation': row['shiftCompensation']}


def _mapping(row):
    anatomical = row.get('responseMode') == 'anatomy-only'
    registered = anatomical and row.get('imageAssociation') == 'registered-preoperative'
    # Historical response-law estimates use latent retained tract distances.
    # Only registered preoperative anatomy can supply a tract distance here.
    tracts = [_fields(t, ('id', 'regionName', 'family', 'estimatedDistanceMm', 'provenance'))
              for t in row.get('tracts', [])] if registered else []
    supplied = row['kind'] == 'mapping' and row.get('result') == 'supplied_evidence'
    evidence = [{name: record[name] for name in SITE_FIELDS if type(record.get(name)) in (str, int, float, bool)}
                for record in row.get('evidence', [])] if supplied else []
    return {'kind': row['kind'], 'category': 'mapping', 'probe': row['probe'],
            'imageAssociation': row.get('imageAssociation', 'unregistered') if anatomical else 'unregistered',
            'position': copy.deepcopy(row.get('position')) if registered else None,
            'parameters': _fields(row['parameters'], ('amplitudeMa', 'frequencyHz', 'pulseWidthUs')),
            'contactDetected': row.get('contactDetected', bool(row['cells']) if 'cells' in row else None),
            'result': 'supplied_evidence' if supplied else 'unknown', 'tracts': tracts,
            'evidence': evidence,
            'unknownFamilies': list(row['unknownFamilies']) if anatomical else []}


def _pools(rows):
    # ``bloodShare`` exists only in readings taken under fluid law revision 2 (the pool's tint).
    return [_fields(row, ('ij', 'topRasMm', 'mixedFluidMm3', 'bloodShare')) for row in rows]


def _field(row):
    result = _fields(row, ('kind', 'actionNumber', 'aimRasMm', 'radiusMm', 'sampleColumns'))
    result['fieldOpticsRevision'] = row.get('fieldOpticsRevision', 1)
    for phase in ('before', 'after'):
        sample = row[phase]
        result[phase] = {**_fields(sample, ('elapsedSeconds', 'surfaceRasMm', 'mixedFluidMm3', 'visibleColumns',
                                           'obscuredColumns', 'centerObscured', 'hardwareOccludedColumns',
                                           'centerHardwareOccluded', 'assessableColumns', 'liningCoveredColumns')),
                         'pools': _pools(sample['pools'])}
    return result


def _evidence(engine, readings, indices):
    def at(index, project):
        return None if index is None else {**project(readings[index]), 'observationIndex': index}
    field_index = indices['fieldObservationIndex']
    field = at(field_index, _field)
    if field is not None:
        comparison = compare_axial_surfaces(engine.scene, readings, field_index, engine.history)
        if comparison is not None:
            field['sameSightlineDepth'] = comparison
    return {'navigation': at(indices['navigationObservationIndex'], _navigation),
            'mapping': {probe: at(index, _mapping) for probe, index in indices['mappingObservationIndices'].items()},
            'fieldInspection': field}


def _bipolar_contact(engine):
    """One stationary, unpowered sampling substep can report simulated electrode contact."""
    if not engine.actions or not engine.history or engine.state.get('toolMechanicsRevision') not in (1, 2):
        return None
    action = engine.actions[-1]
    key = action['slot']
    hand = engine.state['slots'][key]
    if (action['operation'] != 'apply' or 'pose' in action or 'path' in action or action.get('duration', 1.) > .1
            or 'jawOpeningMm' in action.get('parameters', {})
            or hand['instrument'] != 'bipolar_forceps' or engine.parameters(hand)['power'] != 0.
            or engine.parameters(hand)['jawOpeningMm'] > .5 or engine.history[-1]['status'] != 'accepted'):
        return None
    if any(slot['instrument'] == 'bipolar_forceps' and slot['active'] for k,slot in engine.state['slots'].items() if k != key):
        return None
    events = engine.history[-1]['events']
    return {'slot': key, 'actionNumber': len(engine.actions),
            'contactDetected': any(event['kind'] == 'local_energy' for event in events)}


def _suction_grips(engine, identity):
    """Report the revised simulated grip at this exact display state."""
    state = engine.state.get(traction.PROPERTY)
    if state is None:
        return {}
    revision = engine.scene.properties[traction.PROPERTY].get('holdFrameRevision')
    count = len(engine.actions)
    boundary = engine.history[-1] if engine.history and engine.history[-1]['stateAfter'] == identity else None
    result = {}
    for hand, slot in engine.state['slots'].items():
        if slot['instrument'] != traction.INSTRUMENT or not slot['inserted']:
            continue
        revised = 'tissueMechanicsV3' in engine.state or traction.acquisition_enabled(engine, slot)
        if (not revised
                and revision != traction.HOLD_FRAME_REVISION
                and slot['parameters'].get(traction.SHIFT_REVISION_PARAMETER) != traction.HOLD_FRAME_REVISION):
            continue
        engaged = hand in state['holds'] and hand in engine.state['holds']
        if engaged and revised:
            engaged = bool(engine.state['holds'][hand]['cells'])
        result[hand] = {'engaged': engaged}
        if engaged:
            continue
        release = next((row for row in reversed(state['releases']) if row['slot'] == hand), None)
        if not release or release['reason'] not in ('hold-force-exceeded', 'vacuum-off', 'vacuum-reduced',
                                                    traction.SUPPORT_REMOVED):
            continue
        # Confirm an endpoint against its receipt. A force or support release happens
        # after a native tick and can appear before its action has a receipt.
        if boundary:
            if not any(event['kind'] == 'suction_hold_released' and event['slot'] == hand
                       and event['reason'] == release['reason'] for event in boundary['events']):
                continue
            number = count
        else:
            if release['reason'] not in ('hold-force-exceeded', traction.SUPPORT_REMOVED):
                continue
            durations = [row.get('elapsedSeconds') for row in engine.history]
            if (len(durations) != count or any(seconds is None for seconds in durations)
                    or release['timeSeconds'] <= fsum(durations) + 1e-9):
                continue
            number = count + 1
        result[hand]['release'] = {'reason': release['reason'], 'actionNumber': number,
                                   'elapsedSeconds': release['timeSeconds']}
    return result


def _closure_readiness(engine):
    from .surgical_closure_readiness import operator_view
    return operator_view(engine)


def project(engine, identity):
    """Build only from accepted instrument settings and explicitly reported readings."""
    readings = engine.state['observations']
    selected = reading_indices(readings)
    survey = None
    index = selected['fieldObservationIndex']
    if index is not None:
        field = readings[index]
        if (field['actionNumber'] == len(engine.actions) and field.get('surveyDuralOpening')
                and field['after']['elapsedSeconds'] == engine.state['elapsedSeconds']):
            survey = opening_survey(engine, field)
    decision = engine.state.get('resectionAssessmentV1')
    dressing_count = sum(obj['kind'] == 'hemostat' and obj['status'] == 'intended-retained'
                         for obj in engine.state.get('operativeExposureV1', {}).get('objects', ()))
    suction = _suction_grips(engine, identity)
    return {'schema': 'resectionlab.operator-observation.v1', 'stateId': identity,
            'elapsedSeconds': engine.state['elapsedSeconds'],
            'frames': {'toolAndField': 'physical-RAS-mm', 'navigationAndRegisteredMapping': 'preoperative-image-RAS-mm',
                       'rigidRegistrationErrorBlinded': False},
            'slots': {hand: {**_fields(slot, ('instrument', 'position', 'quaternion', 'active', 'inserted')),
                             'parameters': _fields(engine.parameters(slot), SETTINGS)}
                      for hand, slot in engine.state['slots'].items()},
            **_evidence(engine, readings, selected), 'surfaceSurvey': survey, 'dressingSite': dressing_site(engine),
            'intendedRetainedHemostats': dressing_count,
            'bipolarContact': _bipolar_contact(engine),
            **({'suctionGrip': suction} if suction else {}),
            **({'closureReadiness': _closure_readiness(engine)} if 'closureReadinessV1' in engine.state else {}),
            'decisionEvidence': _evidence(engine, readings, decision) if decision else None,
            'residualEstimateMm3': None, 'functionalMargin': 'UNKNOWN', 'patientOutcome': 'UNKNOWN'}
