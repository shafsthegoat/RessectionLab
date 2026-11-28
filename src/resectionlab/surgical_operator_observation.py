"""Surgeon-facing observation at the displayed boundary. The full view supports separate debrief and geometry."""

import copy

from .surgical_resection_assessment import opening_survey, reading_indices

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
    return [_fields(row, ('ij', 'topRasMm', 'mixedFluidMm3')) for row in rows]


def _field(row):
    result = _fields(row, ('kind', 'actionNumber', 'aimRasMm', 'radiusMm', 'sampleColumns'))
    result['fieldOpticsRevision'] = row.get('fieldOpticsRevision', 1)
    for phase in ('before', 'after'):
        sample = row[phase]
        result[phase] = {**_fields(sample, ('elapsedSeconds', 'surfaceRasMm', 'mixedFluidMm3', 'visibleColumns',
                                           'obscuredColumns', 'centerObscured', 'hardwareOccludedColumns',
                                           'centerHardwareOccluded')), 'pools': _pools(sample['pools'])}
    return result


def _evidence(readings, indices):
    def at(index, project):
        return None if index is None else {**project(readings[index]), 'observationIndex': index}
    return {'navigation': at(indices['navigationObservationIndex'], _navigation),
            'mapping': {probe: at(index, _mapping) for probe, index in indices['mappingObservationIndices'].items()},
            'fieldInspection': at(indices['fieldObservationIndex'], _field)}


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
    return {'schema': 'resectionlab.operator-observation.v1', 'stateId': identity,
            'elapsedSeconds': engine.state['elapsedSeconds'],
            'frames': {'toolAndField': 'physical-RAS-mm', 'navigationAndRegisteredMapping': 'preoperative-image-RAS-mm',
                       'rigidRegistrationErrorBlinded': False},
            'slots': {hand: {**_fields(slot, ('instrument', 'position', 'quaternion', 'active', 'inserted')),
                             'parameters': _fields(engine.parameters(slot), SETTINGS)}
                      for hand, slot in engine.state['slots'].items()},
            **_evidence(readings, selected), 'surfaceSurvey': survey,
            'decisionEvidence': _evidence(readings, decision) if decision else None,
            'residualEstimateMm3': None, 'functionalMargin': 'UNKNOWN', 'patientOutcome': 'UNKNOWN'}
