"""Opt-in stimulation-mapping estimate and structure-aware harm (``functionalMappingV1``).

A scene that declares ``functionalMappingV1`` names its tract regions (tract
bundles fitted from a published baseline tract, so ESTIMATES of where a tract
lies, never patient function). A probe then reports a labelled MODEL ESTIMATE
of whether a motor response would be evoked, from the distance between the tip
and the nearest retained cell of each declared tract and a declared
distance-current relation. Missing tract evidence, a tip outside tract coverage
or a family that needs an awake patient stays ``unknown``: no response is never
reported as safety. Nothing here is a deficit probability, and ischaemic
territory is not simulated (it is reported UNKNOWN, never zero).

Scenes without the property never reach this module and keep identical state.
"""
from __future__ import annotations

import copy
import math
import re

import numpy as np
from scipy.spatial import cKDTree

from .core import semantic_digest

PROPERTY = 'functionalMappingV1'
SCHEMA = 'resectionlab.functional-mapping.v1'
FAMILIES = ('motor', 'language', 'vision', 'other')
VESSEL_KINDS = ('artery', 'vein', 'unclassified')
_PROPERTY_KEYS = {'tracts', 'awakeScenario', 'maxSearchMm', 'ischaemicTerritory', 'note', 'stimulationReference',
                  'responseMode'}

# Literature context for the anatomical-only profile. This association is never used
# to classify a response. The operative tools record neither polarity nor measured MEPs.
MOTOR_STUDY = {
    'source': 'Shiban et al., DGNC 2012 meeting abstract, doi:10.3205/12dgnc093',
    'url': 'https://www.egms.de/static/de/meetings/dgnc2012/12dgnc093.shtml',
    'population': '19 patients with motor-eloquent lesions',
    'technique': 'monopolar subcortical stimulation with motor evoked potential monitoring',
    'endpoint': 'distance between a clip marking the minimum-response site and the postoperative DTI CST',
    'fitPulseWidthUs': 300, 'frequencyHz': None,
    'fit': 'distance_mm = 1.42 + 0.81 * current_mA', 'rSquared': .72,
    'observedDistanceMm': [2.6, 21.9], 'observedAnodalCurrentMa': [3, 20], 'observedCathodalCurrentMa': [3, 17],
    'rangeScope': 'cohort ranges; the abstract does not give separate ranges for the 300 µs fit',
}

# Function family by whole-word tract-name token (plural 's' dropped). Tract
# anatomy is not function: the family says which mapping task could test it.
_FAMILY_TOKENS = (
    ('motor', {'cst', 'corticospinal', 'pyramidal'}),
    ('language', {'arcuate', 'af', 'ifof', 'ifo', 'aslant', 'fat', 'uncinate', 'uf'}),
    ('vision', {'optic', 'or'}),
    ('other', {'cingulum', 'cg'}),
)

# Owner-supplied relation, source to be confirmed. Stimulation is assumed to
# follow it at the declared reference setting below (assumed-research).
RESPONSE_LAW = {
    'id': 'motor-distance-current-linear-v1',
    'relation': 'distance_mm = 1.42 + 0.81 * current_mA',
    'interceptMm': 1.42, 'slopeMmPerMa': 0.81,
    'appliesTo': 'motor (corticospinal) response to monopolar stimulation at the declared reference setting',
    'provenance': 'owner-supplied',
    'source': "Supplied by the project owner as one published series' fit; the source is to be confirmed. No citation is bound here.",
    'secondaryReference': {
        'relation': 'distance_mm = 1.0 * current_mA', 'interceptMm': 0., 'slopeMmPerMa': 1.,
        'provenance': 'assumed-research',
        'source': 'Commonly taught rule of roughly 1 mm per mA; no citation is bound here.'},
    'decision': 'The owner-supplied relation decides the result; the secondary reference only widens the stated uncertainty.',
}
# The reference stimulation setting is a declared field of the property
# (``stimulationReference``), one of two named presets. Both are
# assumed-research summaries of common practice, not a cited protocol.
STIMULATION_PRESETS = {
    'high-frequency-monopolar-train': {
        'technique': 'monopolar (cathodal) short high-frequency train, the usual subcortical motor-mapping setting',
        'referenceFrequencyHz': 400., 'referencePulseWidthUs': 500., 'trainPulses': 5,
        'typicalRange': 'trains of about 4-5 pulses at 250-500 Hz with 0.5 ms pulses',
        'provenance': 'assumed-research'},
    'low-frequency-bipolar': {
        'technique': 'bipolar low-frequency (Penfield) stimulation at 50-60 Hz',
        'referenceFrequencyHz': 60., 'referencePulseWidthUs': 500., 'trainPulses': None,
        'typicalRange': '50-60 Hz biphasic trains, about 0.5 ms per phase',
        'provenance': 'assumed-research'},
}
# The response law below is stated for monopolar stimulation, so its preset is the default.
DEFAULT_STIMULATION_REFERENCE = 'high-frequency-monopolar-train'
# assumed-research: effective current through charge per phase (Weiss/Lapicque
# strength-duration form, threshold charge = rheobase * (pulse width + chronaxie))
# and a bounded temporal-summation factor for the train frequency, both relative
# to the declared reference preset. Monotone and bounded above by 1: a setting
# stronger than the reference never extends reach beyond what the response law
# gives at that reference. Neither constant is calibrated against patient stimulation.
CHARGE_SCALING = {
    'referenceSetting': 'the declared stimulationReference preset (default ' + DEFAULT_STIMULATION_REFERENCE + ')',
    'chronaxieUs': 200.,
    'pulseWidthFactorBounds': [.25, 1.], 'frequencyExponent': .1, 'frequencyFactorBounds': [.8, 1.],
    'pulseWidthFactor': '(1 + chronaxie/referencePulseWidth) / (1 + chronaxie/pulseWidth), clipped to its bounds',
    'frequencyFactor': '(frequency/referenceFrequency) ** frequencyExponent, clipped to its bounds',
    'effectiveCurrent': 'amplitude * pulseWidthFactor * frequencyFactor',
    'noExtrapolation': 'Both factors are capped at 1: reach is never extrapolated beyond the declared reference.',
    'provenance': 'assumed-research',
}
DEFAULT_MAX_SEARCH_MM = 20.  # assumed-research: tract coverage around the tip.
ISCHAEMIC_TERRITORY = {'status': 'unknown', 'value': None,
                       'reason': 'Ischaemic territory of a sacrificed or injured vessel is not simulated; it is unknown, not zero.'}
PATIENT_OUTCOME = {'status': 'unknown', 'deficitProbability': None,
                   'reason': 'no_validated_clinical_outcome_model: tract distance and removal are not deficit probabilities.'}
LIMITS = ('Tractography is not function: a tract region is an estimate fitted from a published baseline tract.',
          'Every response is a model estimate from a declared distance-current relation, never an observed stimulation.',
          'Distances use current cell centres: under an active brainShiftV1 scenario each tract, vessel and cavity '
          'cell is measured at its shifted destination voxel; local tract deformation is not modelled.',
          'No response does not establish absence of function. Language and vision need an awake patient performing tasks.',
          'No deficit probability is produced, and ischaemic territory is not simulated (unknown).')

_model_cache = {}
_CACHE_LIMIT = 8


def declaration(tracts=None, *, awake=False, max_search_mm=DEFAULT_MAX_SEARCH_MM,
                stimulation_reference=DEFAULT_STIMULATION_REFERENCE, anatomy_only=False):
    """The property value a caller adds to a scene to opt in."""
    result = {'ischaemicTerritory': 'unknown', 'awakeScenario': bool(awake), 'maxSearchMm': float(max_search_mm)}
    if anatomy_only:
        result['responseMode'] = 'anatomy-only'
    else:
        result['stimulationReference'] = stimulation_reference
    if tracts is not None:
        result['tracts'] = copy.deepcopy(list(tracts))
    return result


def family_for(name):
    tokens = {token[:-1] if len(token) > 3 and token.endswith('s') else token
              for token in re.split(r'[^a-z0-9]+', str(name).lower()) if token}
    for family, names in _FAMILY_TOKENS:
        if tokens & names:
            return family
    return 'unclassified'


def vessel_kind(region):
    kind = region.get('vesselKind')
    if kind in VESSEL_KINDS:
        return kind
    name = str(region.get('name', '')).lower()
    if 'arter' in name:
        return 'artery'
    if 'vein' in name or 'venous' in name or 'sinus' in name:
        return 'vein'
    return 'unclassified'


def _strip(name):
    return re.sub(r'\s*\(tract\)\s*$', '', str(name)).strip() or str(name)


def _validate(scene):
    value = scene.properties.get(PROPERTY)
    if not isinstance(value, dict) or set(value) - _PROPERTY_KEYS:
        raise ValueError('FUNCTIONAL_MAPPING_PROPERTY_INVALID: allowed keys are ' + ', '.join(sorted(_PROPERTY_KEYS)))
    if value.get('ischaemicTerritory') != 'unknown':
        raise ValueError("FUNCTIONAL_MAPPING_ISCHAEMIC_TERRITORY: declare ischaemicTerritory: 'unknown'; it is not simulated")
    if type(value.get('awakeScenario', False)) is not bool:
        raise ValueError('FUNCTIONAL_MAPPING_AWAKE_SCENARIO_MUST_BE_BOOLEAN')
    search = value.get('maxSearchMm', DEFAULT_MAX_SEARCH_MM)
    if type(search) not in (int, float) or not math.isfinite(search) or search <= 0:
        raise ValueError('FUNCTIONAL_MAPPING_MAX_SEARCH_MM_MUST_BE_POSITIVE')
    if value.get('stimulationReference', DEFAULT_STIMULATION_REFERENCE) not in STIMULATION_PRESETS:
        raise ValueError('FUNCTIONAL_MAPPING_STIMULATION_REFERENCE: one of ' + ', '.join(sorted(STIMULATION_PRESETS)))
    if 'responseMode' in value and (value['responseMode'] != 'anatomy-only' or 'stimulationReference' in value):
        raise ValueError('FUNCTIONAL_MAPPING_RESPONSE_MODE: anatomy-only has no stimulation reference preset')
    return value


def stimulation_reference(value):
    """The declared reference preset row; ``declared`` is False when the default was assumed."""
    name = value.get('stimulationReference', DEFAULT_STIMULATION_REFERENCE)
    return {'preset': name, 'declared': 'stimulationReference' in value, **copy.deepcopy(STIMULATION_PRESETS[name])}


def _tract_rows(scene, value):
    by_id = {region['id']: region for region in scene.regions}
    by_name = {region['name']: region for region in scene.regions}
    supplied = value.get('tracts')
    if supplied is None:
        supplied = [region['name'] for region in scene.regions if str(region['name']).rstrip().endswith('(tract)')]
    if not isinstance(supplied, list):
        raise ValueError('FUNCTIONAL_MAPPING_TRACTS_MUST_BE_A_LIST')
    rows, seen = [], set()
    for entry in supplied:
        spec = entry if isinstance(entry, dict) else {'region': entry}
        key = spec.get('region')
        region = by_id.get(key) if type(key) is int else by_name.get(key)
        if region is None:
            raise ValueError('FUNCTIONAL_MAPPING_TRACT_REGION_UNKNOWN: ' + str(key))
        if region['material'] == 'vessel':
            raise ValueError('FUNCTIONAL_MAPPING_TRACT_IS_A_VESSEL: ' + str(region['name']))
        identity = str(spec.get('id', _strip(region['name'])))
        family = spec.get('family', family_for(region['name']))
        if family not in FAMILIES + ('unclassified',):
            raise ValueError('FUNCTIONAL_MAPPING_FAMILY_UNKNOWN: ' + str(family))
        if identity in seen or not identity or ':' in identity:
            raise ValueError('FUNCTIONAL_MAPPING_TRACT_ID_INVALID: ' + identity)
        seen.add(identity)
        rows.append({'id': identity, 'regionId': region['id'], 'regionName': region['name'], 'family': family,
                     'provenance': spec.get('provenance', 'estimated'),
                     'evidence': 'ESTIMATE: tract region fitted from a published baseline tract; not patient function'})
    return rows


def _preoperative_tract_regions(scene):
    membership = scene.properties.get('hostTractMembershipV1')
    if membership is None:
        return None
    if (not isinstance(membership, dict) or membership.get('frame') != 'source-working-grid'
            or not isinstance(membership.get('regions'), dict)):
        raise ValueError('Invalid preoperative tract membership declaration')
    for runs in membership['regions'].values():
        end = 0
        if not isinstance(runs, list):
            raise ValueError('Invalid preoperative tract membership runs')
        for run in runs:
            if not isinstance(run, (list, tuple)) or len(run) != 2:
                raise ValueError('Invalid preoperative tract membership run')
            start, count = run
            if (type(start) is not int or type(count) is not int or start < end
                    or count < 1 or start + count > scene.labels.size):
                raise ValueError('Invalid preoperative tract membership run')
            end = start + count
    return membership['regions']


class _Model:
    """Static per-scene tract and vessel geometry, built once and kept off the scene."""

    def __init__(self, scene, value):
        labels = scene.labels.ravel()
        self.value = value
        self.max_search = float(value.get('maxSearchMm', DEFAULT_MAX_SEARCH_MM))
        self.awake = value.get('awakeScenario', False)
        self.anatomy_only = value.get('responseMode') == 'anatomy-only'
        self.reference = None if self.anatomy_only else stimulation_reference(value)
        # k-d trees of current (shifted) positions, one set per brain-shift level.
        self._shifted = {}
        from .surgical_rl_protection import cell_radius
        self.grid_mm = cell_radius(scene.affine)
        self.voxel = scene.voxel_mm3
        self.tracts = _tract_rows(scene, value)
        self.label_class = {}
        membership = _preoperative_tract_regions(scene) if self.anatomy_only else None
        for row in self.tracts:
            cells = np.flatnonzero(labels == row['regionId']).astype(np.int64)
            row['cellCount'] = int(len(cells)); row['volumeMm3'] = len(cells) * self.voxel
            row['_cells'] = cells
            row['_tree'] = cKDTree(scene.points(cells)) if len(cells) else None
            self.label_class[row['regionId']] = ('tract', row['family'], row['id'])
            if self.anatomy_only:
                if membership is None:
                    row.update(_imageTree=row['_tree'], imageCellCount=len(cells),
                               imageMembership='categorical material owners; overlaps unknown')
                elif row['regionName'] not in membership:
                    row.update(_imageTree=None, imageCellCount=None, imageMembership='unknown: no source mask')
                else:
                    from .surgical_vessel_bleeding import cells_from_runs
                    image_cells = cells_from_runs(membership[row['regionName']])
                    tree = cKDTree(scene.points(image_cells)) if len(image_cells) else None
                    row.update(_imageTree=tree, imageCellCount=len(image_cells),
                               imageMembership='source working-grid mask including overlaps')
        self.vessels = {}
        for region in scene.regions:
            if region['material'] == 'vessel':
                kind = vessel_kind(region)
                self.label_class[region['id']] = ('vessel', kind, kind)
                self.vessels.setdefault(kind, []).append(region['id'])
        for kind, ids in self.vessels.items():
            cells = np.flatnonzero(np.isin(labels, ids)).astype(np.int64)
            self.vessels[kind] = {'regionIds': sorted(ids), '_cells': cells,
                                  '_tree': cKDTree(scene.points(cells)) if len(cells) else None}

    def public(self):
        descriptor = {'schema': SCHEMA, 'property': PROPERTY, 'evidenceClass': 'model-estimate',
                'tracts': [{k: v for k, v in row.items() if not k.startswith('_')} for row in self.tracts],
                'familiesWithoutTracts': [f for f in FAMILIES if not any(t['family'] == f for t in self.tracts)],
                'vessels': {kind: {'regionIds': row['regionIds'], 'cellCount': int(len(row['_cells']))}
                            for kind, row in sorted(self.vessels.items())},
                'awakeScenario': self.awake, 'maxSearchMm': self.max_search, 'gridUncertaintyMm': self.grid_mm,
                'responseLaw': copy.deepcopy(RESPONSE_LAW), 'chargeScaling': copy.deepcopy(CHARGE_SCALING),
                'stimulationReference': copy.deepcopy(self.reference),
                'stimulationPresets': copy.deepcopy(STIMULATION_PRESETS),
                'ischaemicTerritory': dict(ISCHAEMIC_TERRITORY), 'patientOutcome': dict(PATIENT_OUTCOME),
                'limits': list(LIMITS)}
        if self.anatomy_only:
            descriptor.update(responseMode='anatomy-only', responseLaw=None, chargeScaling=None, stimulationPresets={},
                              motorStudy=copy.deepcopy(MOTOR_STUDY), limits=[
                                  'Probe distances use each declared preoperative tract mask. Categorical fallback omits overlaps.',
                                  'Registration, tract reconstruction and intraoperative shift errors are unknown.',
                                  'Patient functional responses require observed stimulation evidence.'])
        return descriptor

    def tree(self, engine, row):
        """k-d tree of ``row['_cells']`` at their current positions (the static tree without a shift)."""
        from .surgical_brain_shift import active_map, current_points
        shift = active_map(engine)
        if shift is None or row['_tree'] is None:
            return row['_tree']
        key = (id(row), float(shift.scale), tuple(shift.direction.tolist()))
        tree = self._shifted.get(key)
        if tree is None:
            if len(self._shifted) >= 64:
                self._shifted.pop(next(iter(self._shifted)))
            tree = self._shifted[key] = cKDTree(current_points(engine, row['_cells']))
        return tree


def _model(scene):
    value = _validate(scene)
    key = (scene.identity, semantic_digest(value))
    model = _model_cache.get(key)
    if model is None:
        model = _Model(scene, value)
        if len(_model_cache) >= _CACHE_LIMIT:
            _model_cache.pop(next(iter(_model_cache)))
        _model_cache[key] = model
    return model


def declare(scene):
    """List the scene's declared tracts, families, response law and stated unknowns."""
    return _model(scene).public()


def _nearest_retained(tree, cells, point, removed, upper):
    """Distance to the nearest retained cell within ``upper`` mm, else None."""
    if tree is None:
        return None
    n, k = len(cells), 16
    while True:
        distance, index = tree.query(point, k=min(k, n), distance_upper_bound=upper)
        for d, i in zip(np.atleast_1d(distance), np.atleast_1d(index)):
            if not math.isfinite(d):
                return None
            if int(cells[i]) not in removed:
                return float(d)
        if k >= n:
            return None
        k *= 4


def effective_current(amplitude, pulse_width_us, frequency_hz, reference=DEFAULT_STIMULATION_REFERENCE):
    """Amplitude scaled to the declared reference preset; never above the amplitude itself."""
    s = CHARGE_SCALING
    preset = STIMULATION_PRESETS[reference]
    pw = (1 + s['chronaxieUs'] / preset['referencePulseWidthUs']) / (1 + s['chronaxieUs'] / pulse_width_us)
    pw = min(max(pw, s['pulseWidthFactorBounds'][0]), s['pulseWidthFactorBounds'][1])
    f = (frequency_hz / preset['referenceFrequencyHz']) ** s['frequencyExponent']
    f = min(max(f, s['frequencyFactorBounds'][0]), s['frequencyFactorBounds'][1])
    return amplitude * pw * f, pw, f


def reach_mm(current_ma):
    """Primary (owner-supplied) and secondary (assumed) distances implied by the current."""
    secondary = RESPONSE_LAW['secondaryReference']
    return (RESPONSE_LAW['interceptMm'] + RESPONSE_LAW['slopeMmPerMa'] * current_ma,
            secondary['interceptMm'] + secondary['slopeMmPerMa'] * current_ma)


def stimulation_observation(engine, probe, position, cells, parameters):
    """One labelled model-estimate mapping row for a probe application."""
    model = _model(engine.scene)
    point = np.asarray(position, float)
    if model.anatomy_only:
        return _anatomical_observation(engine, model, probe, point, cells, parameters)
    removed = set(map(int, engine.state['removed']))
    tracts = []
    for row in model.tracts:
        distance = _nearest_retained(model.tree(engine, row), row['_cells'], point, removed, model.max_search)
        tracts.append({'id': row['id'], 'regionName': row['regionName'], 'family': row['family'],
                       'provenance': row['provenance'],
                       'estimatedDistanceMm': distance,
                       'coverage': 'within declared search' if distance is not None else
                                   f'no retained cell within {model.max_search:g} mm (outside coverage)'})
    reference = model.reference
    amplitude = parameters.get('amplitudeMa')
    pulse_width = parameters.get('pulseWidthUs', reference['referencePulseWidthUs'])
    frequency = parameters.get('frequencyHz', reference['referenceFrequencyHz'])
    assumed = [name for name in ('pulseWidthUs', 'frequencyHz') if name not in parameters]
    stimulus = None
    if amplitude is None:
        stimulus = 'No stimulation current was declared for this probe application.'
    elif amplitude <= 0 or pulse_width <= 0 or frequency <= 0:
        stimulus = 'A zero current, pulse width or frequency delivers no stimulation.'
    current = reach = secondary = None
    factors = {}
    if stimulus is None:
        current, pw_factor, f_factor = effective_current(float(amplitude), float(pulse_width), float(frequency),
                                                         reference['preset'])
        reach, secondary = reach_mm(current)
        factors = {'pulseWidthFactor': pw_factor, 'frequencyFactor': f_factor}
    disagreement = None if reach is None else abs(reach - secondary)
    uncertainty = model.grid_mm + (disagreement or 0.)
    families = {}
    for family in FAMILIES + ('unclassified',):
        members = [t for t in tracts if t['family'] == family]
        if not members:
            if family != 'unclassified':
                families[family] = {'result': 'unknown', 'reason': 'The scene declares no tract evidence for this function family.'}
            continue
        reason = None
        if stimulus is not None:
            reason = stimulus
        elif family == 'unclassified':
            reason = 'The tract has no declared function family.'
        elif family == 'other':
            reason = 'No stimulation response is modelled for this family.'
        elif family in ('language', 'vision') and not model.awake:
            reason = 'Mapping this family needs an awake patient performing tasks; the scene declares no awake scenario.'
        within = [t for t in members if t['estimatedDistanceMm'] is not None]
        if reason is None and not within:
            reason = f'The tip is outside declared tract coverage: no retained {family} tract within {model.max_search:g} mm.'
        if reason is not None:
            families[family] = {'result': 'unknown', 'reason': reason}
            continue
        nearest = min(within, key=lambda t: (t['estimatedDistanceMm'], t['id']))
        margin = reach - nearest['estimatedDistanceMm']
        response = margin >= -1e-9
        result = 'model_estimate_response' if response else 'model_estimate_no_response'
        families[family] = {
            'result': result, 'nearestTract': nearest['id'], 'estimatedDistanceMm': nearest['estimatedDistanceMm'],
            'marginMm': margin, 'decisionWithinUncertainty': abs(margin) <= uncertainty,
            **({'lawExtrapolated': 'The motor distance-current relation is applied to a non-motor tract.'}
               if family != 'motor' else {})}
        if probe == 'cortical' and not response:
            families[family] = {'result': 'unknown', 'estimatedDistanceMm': nearest['estimatedDistanceMm'],
                                'reason': 'Cortical function is not represented by tract evidence; '
                                          'a cortical probe without a tract-mediated response is not evidence.'}
    results = [row['result'] for row in families.values()]
    result = ('model_estimate_response' if 'model_estimate_response' in results else
              'model_estimate_no_response' if 'model_estimate_no_response' in results else 'unknown')
    if reach is None:
        band = None
    elif result == 'model_estimate_response':
        band = f'tract within ~{reach:.1f} mm (model estimate)'
    else:
        band = (f'no evaluated tract retained within ~{reach:.1f} mm (model estimate); '
                'absence of a response does not establish absence of function')
    unknown = sorted(f for f, row in families.items() if row['result'] == 'unknown')
    return {
        'kind': 'model-estimate', 'category': 'mapping', 'probe': probe,
        'position': point.tolist(), 'cells': sorted(map(int, cells)),
        'parameters': dict(parameters), 'parametersAssumedAtReference': assumed,
        'stimulationReference': {
            'preset': reference['preset'], 'declared': reference['declared'],
            'referenceFrequencyHz': reference['referenceFrequencyHz'],
            'referencePulseWidthUs': reference['referencePulseWidthUs'], 'provenance': reference['provenance'],
            'statement': (('Declared' if reference['declared'] else 'Assumed (not declared)') + ' reference preset '
                          + reference['preset'] + '; reach is not extrapolated beyond the law at this reference.'
                          + ('' if reference['preset'] == DEFAULT_STIMULATION_REFERENCE else
                             ' The response law was stated for monopolar stimulation; applying it at this '
                             'bipolar reference extrapolates the technique.'))},
        'coverage': (f'declared tract estimates within {model.max_search:g} mm of the tip'
                     if any(t['estimatedDistanceMm'] is not None for t in tracts) else 'unknown'),
        'evidence': [], 'result': result,
        'uncertainty': (f'±{uncertainty:.2f} mm (grid ±{model.grid_mm:.2f} mm' +
                        (f'; reference relations differ by {disagreement:.2f} mm' if disagreement is not None else '') +
                        '; fit residual not supplied)'),
        'uncertaintyMm': uncertainty, 'gridUncertaintyMm': model.grid_mm, 'referenceDisagreementMm': disagreement,
        'effectiveCurrentMa': current, **factors,
        'estimatedReachMm': reach, 'secondaryReferenceReachMm': secondary, 'distanceBand': band,
        'tracts': tracts, 'families': families, 'unknownFamilies': unknown,
        'responseLaw': RESPONSE_LAW['id'], 'chargeScaling': 'assumed-research',
        'provenance': {'tracts': 'estimated', 'responseLaw': RESPONSE_LAW['provenance'],
                       'lawSource': RESPONSE_LAW['source'], 'chargeScaling': CHARGE_SCALING['provenance']},
        'ischaemicTerritory': 'unknown', 'deficitProbability': None}


def _anatomical_observation(engine, model, probe, physical_point, cells, parameters):
    """Report image-space distances separately from the unknown physiological response."""
    from .surgical_navigation import registration
    point, association = None, 'unregistered'
    if engine._navigation is not None:
        reported = registration(engine).to_image(physical_point)
        voxel = np.rint(engine.scene.inverse[:3, :3] @ reported + engine.scene.inverse[:3, 3])
        if np.all((voxel >= 0) & (voxel < engine.scene.shape)):
            point, association = reported, 'registered-preoperative'
        else:
            association = 'outside-image'
    tracts = []
    for row in model.tracts:
        distance = None
        if point is not None and row['_imageTree'] is not None:
            nearest, _ = row['_imageTree'].query(point, distance_upper_bound=model.max_search)
            if math.isfinite(nearest):
                distance = float(nearest)
        tracts.append({k: row[k] for k in ('id', 'regionName', 'family', 'provenance', 'imageMembership')})
        tracts[-1].update(estimatedDistanceMm=distance, coverage='within declared search' if distance is not None else 'unknown')
    families = {}
    for family in sorted(set(FAMILIES) | {t['family'] for t in tracts}):
        within = [t for t in tracts if t['family'] == family and t['estimatedDistanceMm'] is not None]
        nearest = min(within, key=lambda t: (t['estimatedDistanceMm'], t['id']), default=None)
        families[family] = {
            'result': 'unknown', 'nearestTract': nearest['id'] if nearest else None,
            'estimatedDistanceMm': nearest['estimatedDistanceMm'] if nearest else None,
            'reason': 'No measured stimulation response for this site and task.',
        }
    return {
        'kind': 'model-estimate', 'category': 'mapping', 'responseMode': 'anatomy-only', 'probe': probe,
        'position': point.tolist() if point is not None else None, 'imageAssociation': association,
        'contactDetected': bool(len(cells)), 'parameters': dict(parameters),
        'parametersAssumedAtReference': [], 'stimulationReference': None, 'effectiveCurrentMa': None,
        'estimatedReachMm': None, 'distanceBand': None, 'responseLaw': None, 'chargeScaling': None,
        'evidence': [], 'result': 'unknown', 'families': families, 'unknownFamilies': sorted(families),
        'tracts': tracts, 'coverage': ('registered preoperative tract estimates; completeness unknown'
                                      if point is not None else 'unknown: no registered point in the preoperative image'),
        'uncertaintyMm': model.grid_mm, 'gridUncertaintyMm': model.grid_mm,
        'uncertainty': 'Grid sampling only. Registration, tract reconstruction and intraoperative shift errors are unknown.',
        'provenance': {'tracts': 'estimated', 'functionalResponse': 'unknown',
                       'registration': 'assumed-research' if association != 'unregistered' else 'unknown'},
        'ischaemicTerritory': 'unknown', 'deficitProbability': None,
    }


def _band_stats(points_tree, cells, removed_mask, cavity_tree, voxel, cap):
    """Removed volume, centre distance to the cavity and retained cells in 0-2 and 2-5 mm bands."""
    if not len(cells):
        return {'cellCount': 0, 'removedMm3': 0., 'minDistanceMm': None, 'minDistanceStatus': 'no declared cells',
                'band0To2Mm': {'cells': 0, 'mm3': 0.}, 'band2To5Mm': {'cells': 0, 'mm3': 0.}}
    gone = removed_mask[cells]
    removed = int(gone.sum())
    band = [0, 0]
    distance, status = None, 'no resection cavity'
    if removed:
        distance, status = 0., 'cells removed'
    if cavity_tree is not None:
        retained = points_tree.data[~gone]
        if len(retained):
            d, _ = cavity_tree.query(retained, k=1, distance_upper_bound=max(5., cap))
            finite = d[np.isfinite(d)]
            band = [int(np.count_nonzero(finite <= 2. + 1e-9)), int(np.count_nonzero((finite > 2. + 1e-9) & (finite <= 5. + 1e-9)))]
            if not removed:
                if finite.size:
                    distance, status = float(finite.min()), 'measured'
                else:
                    distance, status = None, f'farther than {cap:g} mm'
    return {'cellCount': int(len(cells)), 'removedMm3': removed * voxel, 'minDistanceMm': distance,
            'minDistanceStatus': status,
            'band0To2Mm': {'cells': band[0], 'mm3': band[0] * voxel},
            'band2To5Mm': {'cells': band[1], 'mm3': band[1] * voxel}}


def _cavity(engine):
    """Removed non-bone, non-membrane cells: the resection cavity, not the craniotomy."""
    scene = engine.scene
    removed = np.asarray(sorted(map(int, engine.state['removed'])), dtype=np.int64)
    if not len(removed):
        return removed
    keep = np.zeros(65536, bool)
    for region in scene.regions:
        keep[region['id']] = region['material'] not in ('bone', 'membrane')
    return removed[keep[scene.labels.ravel()[removed]]]


def structure_harm(engine):
    """Per declared tract and vessel kind: removal, distance to the cavity and band volumes."""
    model = _model(engine.scene)
    scene = engine.scene
    removed_mask = np.zeros(scene.labels.size, bool)
    removed_mask[np.asarray(engine.state['removed'], dtype=np.int64)] = True
    cavity = _cavity(engine)
    # Cavity, tract and vessel cells are all measured at their current (shifted) positions.
    from .surgical_brain_shift import current_points
    cavity_tree = cKDTree(current_points(engine, cavity)) if len(cavity) else None
    cap = model.max_search
    tracts = {}
    for row in model.tracts:
        stats = _band_stats(model.tree(engine, row), row['_cells'], removed_mask, cavity_tree, model.voxel, cap)
        tracts[row['id']] = {'family': row['family'], 'regionName': row['regionName'],
                             'provenance': row['provenance'], **stats}
    vessels = {kind: _band_stats(model.tree(engine, row), row['_cells'], removed_mask, cavity_tree, model.voxel, cap)
               for kind, row in sorted(model.vessels.items())}
    families = {}
    for family in FAMILIES:
        members = [row for row in tracts.values() if row['family'] == family]
        if not members:
            families[family] = {'status': 'unknown', 'reason': 'No declared tract evidence for this family.'}
            continue
        distances = [row['minDistanceMm'] for row in members if row['minDistanceMm'] is not None]
        families[family] = {'status': 'model_estimate', 'removedMm3': sum(r['removedMm3'] for r in members),
                            'minDistanceMm': min(distances) if distances else None,
                            'band0To2Mm3': sum(r['band0To2Mm']['mm3'] for r in members),
                            'band2To5Mm3': sum(r['band2To5Mm']['mm3'] for r in members)}
    return {'schema': SCHEMA + '/structure-harm', 'sceneId': scene.identity, 'evidenceClass': 'model-estimate',
            'distanceMeaning': 'Centre-to-centre distance between a resection-cavity cell and a declared cell, '
                               f'searched to {cap:g} mm; None beyond that or without a cavity.',
            'cavity': {'cells': int(len(cavity)), 'mm3': len(cavity) * model.voxel,
                       'definition': 'Removed cells outside bone and membrane regions.'},
            'tracts': tracts, 'vessels': vessels, 'families': families,
            'ischaemicTerritory': dict(ISCHAEMIC_TERRITORY), 'patientOutcome': dict(PATIENT_OUTCOME)}


MAPPING_DIMENSION_METRICS = {'removedMm3': ('mm3', 'min'), 'minDistanceMm': ('mm', 'max')}


def consequence_dimensions(engine, baseline):
    """``functional:<tract>:removedMm3`` and ``:minDistanceMm`` plus separate model-estimate fields."""
    now, before = structure_harm(engine), structure_harm(baseline)
    cap = _model(engine.scene).max_search
    dimensions = {}
    for tract, row in now['tracts'].items():
        previous = before['tracts'][tract]
        for metric, (unit, direction) in MAPPING_DIMENSION_METRICS.items():
            if metric == 'removedMm3':
                value, start = float(row['removedMm3']), float(previous['removedMm3'])
                aggregation, meaning = 'cumulative_volume', 'Added removed volume of the declared tract estimate since the comparison prefix.'
            else:
                value = cap if row['minDistanceMm'] is None else min(float(row['minDistanceMm']), cap)
                start = cap if previous['minDistanceMm'] is None else min(float(previous['minDistanceMm']), cap)
                aggregation = 'minimum_distance'
                meaning = (f'Change in the cavity-to-tract distance since the comparison prefix; values are capped at '
                           f'{cap:g} mm, which means at least that far (or no cavity yet).')
            dimensions[f'functional:{tract}:{metric}'] = {
                'unit': unit, 'direction': direction, 'status': 'modeled_unvalidated',
                'cumulative': value, 'incremental': value - start, 'baseline': start, 'reason': None,
                'subjectId': tract, 'mechanism': metric, 'aggregation': aggregation, 'evidenceClass': 'model_estimate',
                'incrementalMeaning': meaning,
                'scope': 'Declared tract region (an estimate from a published baseline tract), not patient function.',
                'source': {'sceneId': engine.scene.identity, 'model': SCHEMA, 'family': row['family'],
                           'regionName': row['regionName'], 'provenance': row['provenance']}}
    families = {family: row for family, row in now['families'].items()}
    estimate = {
        'evidenceClass': 'model_estimate',
        'motorTractRemovedMm3ModelEstimate': families['motor'].get('removedMm3'),
        'languageTractRemovedMm3ModelEstimate': families['language'].get('removedMm3'),
        'motorTractMinDistanceMmModelEstimate': families['motor'].get('minDistanceMm'),
        'languageTractMinDistanceMmModelEstimate': families['language'].get('minDistanceMm'),
        'families': copy.deepcopy(families),
        'meaning': 'Removal of, and distance to, declared tract estimates. motorEncounterMm3 and '
                   'languageEncounterMm3 stay unknown as patient outcomes.',
        'ischaemicTerritory': dict(ISCHAEMIC_TERRITORY), 'patientOutcome': dict(PATIENT_OUTCOME)}
    return dimensions, estimate


STRUCTURE_METRICS = tuple(
    [f'structure_tract_{family}_{part}' for family in FAMILIES + ('unclassified',)
     for part in ('removed_mm3', 'band_0_2mm_mm3', 'band_2_5mm_mm3')] +
    [f'structure_vessel_{kind}_removed_mm3' for kind in VESSEL_KINDS] + ['structure_other_healthy_removed_mm3'])


def label_classes(scene):
    """``{label: ('tract', family, id) | ('vessel', kind, kind)}`` for declared structures."""
    return dict(_model(scene).label_class)


def band_volumes(engine):
    """Retained declared-tract volume within 0-2 mm and 2-5 mm of the cavity, by family."""
    harm = structure_harm(engine)
    result = {}
    for family in FAMILIES + ('unclassified',):
        members = [row for row in harm['tracts'].values() if row['family'] == family]
        result[family] = (sum(r['band0To2Mm']['mm3'] for r in members), sum(r['band2To5Mm']['mm3'] for r in members))
    return result


MEMBERSHIP_SCHEMA = SCHEMA + '/structure-harm.v2'
MEMBERSHIP_REFUSAL = 'MEMBERSHIP_ACCOUNTING_REQUIRES_OVERLAP_MASK'
TARGET_DEFINITION = ('Cells whose categorical owner region is designated target: the cells that earn '
                     'treatment credit in the engine and reward ledgers.')
_COVERAGE = {'hostTractMembershipV1': 'declared source working-grid membership including overlaps',
             'surgicalProcedurePolicyV1': 'declared procedure source membership including overlaps',
             'categorical': 'categorical material owners only; overlaps with the target or other structures unknown'}


def _unknown(reason):
    return {'status': 'unknown', 'reason': reason}


def _membership(scene):
    """Per declared tract: its cells and where they come from, plus the target-credit mask (cached per scene).

    Sources in order: the host preoperative tract membership (``hostTractMembershipV1``),
    a procedure structure membership named by the tract id or region name, then the
    categorical owner cells, whose overlaps stay unknown.
    """
    model = _model(scene)
    cached = model.__dict__.get('_membership')
    if cached is not None:
        return cached
    from .surgical_vessel_bleeding import cells_from_runs
    host = _preoperative_tract_regions(scene)
    procedure = {}
    from .surgical_procedure_policy import PROPERTY as PROCEDURE_PROPERTY, _validated
    if PROCEDURE_PROPERTY in scene.properties:
        procedure = _validated(scene)['structureCells']
    rows = []
    for row in model.tracts:
        key = next((k for k in (row['id'], row['regionName']) if k in procedure), None)
        if host is not None and row['regionName'] in host:
            cells, source = cells_from_runs(host[row['regionName']]), 'hostTractMembershipV1'
        elif key is not None:
            cells, source = np.asarray(sorted(map(int, procedure[key])), np.int64), 'surgicalProcedurePolicyV1'
        else:
            cells, source = row['_cells'], 'categorical'
        rows.append({'id': row['id'], 'regionName': row['regionName'], 'family': row['family'],
                     'membershipSource': source, 'overlapsKnown': source != 'categorical',
                     'cells': np.asarray(cells, np.int64)})
    target = np.zeros(scene.labels.size, bool)
    target[np.isin(scene.labels.ravel(), [r['id'] for r in scene.regions if r.get('target')])] = True
    families = {}
    for family in FAMILIES + ('unclassified',):
        members = [r for r in rows if r['family'] == family]
        if members:
            families[family] = {'tracts': [r['id'] for r in members],
                                'cells': np.unique(np.concatenate([r['cells'] for r in members])),
                                'overlapsKnown': all(r['overlapsKnown'] for r in members)}
    cached = model._membership = (rows, families, target)
    return cached


def _membership_stats(cells, removed, target, lacerated, voxel, overlaps_known, reason):
    gone = removed[cells]
    stats = {'cellCount': int(len(cells)), 'removedMm3': float(np.count_nonzero(gone)) * voxel,
             'outsideTargetMm3': float(np.count_nonzero(gone & ~target[cells])) * voxel}
    stats['insideTargetMm3'] = (float(np.count_nonzero(gone & target[cells])) * voxel if overlaps_known
                                else _unknown(reason))
    stats['injuryLaceratedMm3'] = (_unknown('Injury mode (injuryV1) is not declared; laceration is not modelled.')
                                   if lacerated is None else float(np.count_nonzero(lacerated[cells])) * voxel)
    return stats


def membership_harm(engine):
    """Structure-harm v2: every membership of a removed cell, overlaps included (opt-in, read only).

    A removed cell that is both target and tract keeps its target credit in the
    existing ledgers and is ALSO reported here as removal of the tract estimate
    (``insideTargetMm3``). ``removedMm3 = insideTargetMm3 + outsideTargetMm3``;
    ``injuryLaceratedMm3`` is the part of the removal torn by injury. Without an
    overlap mask the categorical owner cells are counted and the intratarget part
    is unknown, never zero. ``structure_harm`` (v1) is unchanged.
    """
    scene = engine.scene
    rows, families, target = _membership(scene)
    voxel = float(scene.voxel_mm3)
    removed = np.zeros(scene.labels.size, bool)
    removed[np.asarray(engine.state['removed'], dtype=np.int64)] = True
    injury = engine.state.get('injuryV1')
    lacerated = None
    if injury is not None:
        lacerated = np.zeros(scene.labels.size, bool)
        lacerated[np.asarray(injury['lacerated'], dtype=np.int64)] = True
        lacerated &= removed
    tracts = {}
    for row in rows:
        reason = ('No overlap mask is declared for this tract; only categorical owner cells are counted, '
                  'so removal of tract estimate inside the target is unknown.')
        tracts[row['id']] = {'family': row['family'], 'regionName': row['regionName'], 'provenance': 'estimated',
                             'membershipSource': row['membershipSource'],
                             'coverage': _COVERAGE[row['membershipSource']],
                             **_membership_stats(row['cells'], removed, target, lacerated, voxel,
                                                 row['overlapsKnown'], reason)}
    summary = {}
    for family in FAMILIES + ('unclassified',):
        row = families.get(family)
        if row is None:
            if family != 'unclassified':
                summary[family] = {'status': 'unknown', 'reason': 'No declared tract evidence for this family.'}
            continue
        missing = [t for t in row['tracts'] if tracts[t]['membershipSource'] == 'categorical']
        reason = 'Tracts without an overlap mask: ' + ', '.join(missing) + '.'
        summary[family] = {'status': 'model_estimate', 'tracts': list(row['tracts']), 'provenance': 'estimated',
                           **_membership_stats(row['cells'], removed, target, lacerated, voxel,
                                               row['overlapsKnown'], reason)}
    return {'schema': MEMBERSHIP_SCHEMA, 'sceneId': scene.identity, 'evidenceClass': 'model-estimate',
            'targetDefinition': TARGET_DEFINITION,
            'meaning': 'Removal of declared tract estimates by membership, including cells that are also target. '
                       'A family counts each cell once across its tracts. Tract estimates are not patient function.',
            'tracts': tracts, 'families': summary,
            'ischaemicTerritory': dict(ISCHAEMIC_TERRITORY), 'patientOutcome': dict(PATIENT_OUTCOME)}


def membership_family_masks(scene):
    """Boolean tract-membership masks by family for revision-2 reward accounting.

    Refuses with ``MEMBERSHIP_ACCOUNTING_REQUIRES_OVERLAP_MASK`` when the scene
    declares no tract or any declared tract has only categorical owner cells.
    """
    if PROPERTY not in scene.properties:
        raise ValueError(MEMBERSHIP_REFUSAL + ': declare functionalMappingV1 with tract overlap masks')
    rows, families, _ = _membership(scene)
    if not rows:
        raise ValueError(MEMBERSHIP_REFUSAL + ': the scene declares no tract estimate')
    missing = [r['id'] for r in rows if not r['overlapsKnown']]
    if missing:
        raise ValueError(MEMBERSHIP_REFUSAL + ': no overlap mask for ' + ', '.join(missing))
    model = _model(scene)
    masks = model.__dict__.get('_membership_masks')
    if masks is None:
        masks = {}
        for family in FAMILIES + ('unclassified',):
            mask = np.zeros(scene.labels.size, bool)
            if family in families:
                mask[families[family]['cells']] = True
            mask.flags.writeable = False
            masks[family] = mask
        model._membership_masks = masks
    return masks


def missing_declaration_warning(scene):
    """Reported when a procedure-scale scene carries tract layers but no mapping declaration."""
    if PROPERTY in scene.properties:
        return None
    tracts = sorted(region['name'] for region in scene.regions if str(region['name']).rstrip().endswith('(tract)'))
    procedure = any(name in scene.properties for name in
                    ('operativeExposureV1', 'surgicalProcedurePolicyV1', 'hostRehearsalV1'))
    if not tracts or not procedure:
        return None
    return {'code': 'TRACT_LAYERS_WITHOUT_FUNCTIONAL_MAPPING',
            'tractRegions': tracts,
            'message': 'This scene carries tract layers but no functionalMappingV1 declaration; tract cells are '
                       'weighted as ordinary healthy tissue and probes return unknown.'}
