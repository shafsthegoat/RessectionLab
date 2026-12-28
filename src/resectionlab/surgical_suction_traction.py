"""Opt-in suction as the second hand (``suctionTractionV1``), a research surrogate.

A surgeon's suction does more than clear the field: its tip, resting on brain
or tumour with the vacuum on, holds a small patch so the other hand can work
against gentle traction or counter-traction. Through a cottonoid the same tip
only takes fluid and holds nothing.

* An active Frazier suction whose tip touches soft tissue or tumour, and is
  not over a placed cottonoid, grips the touched cells through the existing
  coupled hold of ``surgical_deformation_v2`` (the brain retractor's
  mechanism). Moving the active suction moves the hold target.
* Hold force = aspiration x maximum vacuum x tip lumen area. The vacuum
  coupling is the hold spring of the lattice: its load is the hold stiffness
  times the gap between where the tip asks the held cells to be and where
  they are, summed over the held cells. When that load exceeds the hold force,
  or the vacuum is switched off, the patch is released. In injury mode a pull
  that tears the patch off records a traction injury of the gripped cells.
* The second profile revision follows the current vacuum setting. At zero
  vacuum the tip releases before it moves and takes up no fluid or debris.
  A positive setting retains the ordinary flow budget.
* An explicit hold-frame revision anchors the spring in the world frame at
  grip. Later scenario sag composes with local tissue motion at the contact.
* An explicit acquisition revision requires supported material at the oriented
  stock Frazier aperture. Surviving owners retain traction within the existing
  force limit. Removing the last supported owner releases the grip.
* With this property declared, every coupled hold (retractor or suction)
  also reports a read-only tissue reaction estimate at the end of an action.
  Dynamics are unchanged by the estimate.

Every number is an assumed research value. No tissue aspiration by the
suction itself, no pial tearing threshold and no vacuum dynamics are modelled.
"""
from __future__ import annotations

import copy
import math

import numpy as np

PROPERTY = 'suctionTractionV1'
LEGACY_SCHEMA = 'resectionlab.suction-traction.v1'
SCHEMA = 'resectionlab.suction-traction.v2'
STATE_SCHEMA = 'resectionlab.suction-traction-state.v1'
INSTRUMENT = 'frazier_suction'
SHIFT_REVISION_PARAMETER = 'suctionTractionShiftRevision'
HOLD_FRAME_REVISION = 1
ACQUISITION_REVISION_PARAMETER = 'suctionTractionAcquisitionRevision'
ACQUISITION_REVISION = 1
SUPPORT_REMOVED = 'support-removed'
CAPPED_TARGETS_FIELD = 'cappedLocalTargetsMm'
ASSUMED = 'assumed-research'
# 1 mmHg = 133.322 Pa.
PA_PER_MMHG = 133.322
PARAMETERS = {
    # Neurosurgical wall suction is commonly run at a fraction of the wall
    # maximum; 200 mmHg at full aspiration is an assumption, not a device spec.
    'maxVacuumMmHg': (200., ASSUMED),
    # Lumen of a fine (about 10 French) Frazier tip; assumed.
    'tipLumenDiameterMm': (2., ASSUMED),
    'defaultAspiration': (.5, ASSUMED),
}
LIMITS = (
    'Hold force is vacuum pressure times lumen area; no seal quality, tissue porosity or tip angle.',
    'The suction never aspirates brain or tumour itself; tissue is only held.',
    'Release is a force threshold on the lattice hold load; no pial tearing mechanics.',
    'The reaction estimate is the lattice hold-spring load, an uncalibrated proxy, not a measured force.',
    'A cottonoid is detected by its recorded centre and radius; its absorbency is not modelled.',
)


def default_profile():
    return {'schema': SCHEMA, **{name: value for name, (value, _) in PARAMETERS.items()},
            'provenance': {'kind': ASSUMED, 'description':
                'Uncalibrated suction hold surrogate; vacuum and lumen are engineering assumptions.'}}


def parameter_sources():
    return {name: source for name, (_, source) in PARAMETERS.items()}


def validate(scene):
    if PROPERTY not in scene.properties:
        return None
    value = scene.properties[PROPERTY]
    defaults = default_profile()
    if (not isinstance(value, dict) or set(value) - (set(defaults) | {'holdFrameRevision', 'acquisitionRevision'})
            or value.get('schema') not in (SCHEMA, LEGACY_SCHEMA)):
        raise ValueError('SUCTION_TRACTION_PROFILE_INVALID: schema and known fields required')
    if 'holdFrameRevision' in value and (value['schema'] != SCHEMA
            or type(value['holdFrameRevision']) is not int or value['holdFrameRevision'] != HOLD_FRAME_REVISION):
        raise ValueError('SUCTION_TRACTION_PROFILE_INVALID:holdFrameRevision')
    if 'acquisitionRevision' in value and (value['schema'] != SCHEMA
            or type(value['acquisitionRevision']) is not int or value['acquisitionRevision'] != ACQUISITION_REVISION):
        raise ValueError('SUCTION_TRACTION_PROFILE_INVALID:acquisitionRevision')
    result = {**defaults, **copy.deepcopy(value)}
    for name in PARAMETERS:
        number = result[name]
        if type(number) not in (int, float) or not math.isfinite(number) or number <= 0:
            raise ValueError('SUCTION_TRACTION_PROFILE_INVALID:' + name)
    if result['defaultAspiration'] > 1:
        raise ValueError('SUCTION_TRACTION_PROFILE_INVALID:defaultAspiration')
    provenance = result['provenance']
    if not isinstance(provenance, dict) or provenance.get('kind') != ASSUMED or not str(provenance.get('description', '')).strip():
        raise ValueError('SUCTION_TRACTION_PROFILE_INVALID:provenance')
    if not scene.properties.get('tissuePhysicsV2'):
        raise ValueError('SUCTION_TRACTION_REQUIRES_TISSUE_PHYSICS_V2')
    return result


def profile(engine):
    cached = engine.__dict__.get('_suction_traction_profile')
    if cached is not None and cached[0] is engine.scene.properties.get(PROPERTY):
        return cached[1]
    result = validate(engine.scene)
    engine.__dict__['_suction_traction_profile'] = (engine.scene.properties.get(PROPERTY), result)
    return result


def enabled(engine):
    return PROPERTY in engine.scene.properties


def validate_shift_control(engine, action):
    key = action['slot']
    control = action['parameters'][SHIFT_REVISION_PARAMETER]
    if (type(control) is not int or control != HOLD_FRAME_REVISION or not enabled(engine)
            or profile(engine)['schema'] != SCHEMA
            or engine.state['slots'][key]['instrument'] != INSTRUMENT
            or action['operation'] not in ('activate', 'apply')):
        raise ValueError('INVALID_SUCTION_TRACTION_SHIFT_REVISION')
    hold = engine.state['holds'].get(key)
    if hold is not None and 'scenarioShiftAtGripMm' not in hold:
        raise ValueError('SUCTION_TRACTION_SHIFT_REVISION_REQUIRES_NEW_HOLD')


def acquisition_enabled(engine, slot):
    if slot['instrument'] != INSTRUMENT or not enabled(engine):
        return False
    if 'tissueMechanicsV3' in engine.state:
        from .surgical_frazier_contact import exact_tube
        from .surgical_tissue_mechanics_v3 import cut_transport_enabled
        if exact_tube(engine, slot) or cut_transport_enabled(engine):
            return True
    return (engine.scene.properties[PROPERTY].get('acquisitionRevision') == ACQUISITION_REVISION
            or slot['parameters'].get(ACQUISITION_REVISION_PARAMETER) == ACQUISITION_REVISION)


def validate_acquisition_control(engine, action):
    key = action['slot']
    slot = engine.state['slots'][key]
    revision = action['parameters'][ACQUISITION_REVISION_PARAMETER]
    if (type(revision) is not int or revision != ACQUISITION_REVISION or not enabled(engine)
            or profile(engine)['schema'] != SCHEMA or slot['instrument'] != INSTRUMENT
            or action['operation'] not in ('activate', 'apply')):
        raise ValueError('INVALID_SUCTION_TRACTION_ACQUISITION_REVISION')
    if key in engine.state['holds'] and not acquisition_enabled(engine, slot):
        raise ValueError('SUCTION_TRACTION_ACQUISITION_REVISION_REQUIRES_NEW_HOLD')


def mouth_descriptor():
    from .surgical_tool_profiles import frazier_suction_mouth

    mouth = frazier_suction_mouth()
    return {'startMm': list(mouth.start), 'endMm': list(mouth.end),
            'innerRadiusMm': mouth.inner_radius_mm, 'outerRadiusMm': mouth.outer_radius_mm}


def _scenario_displacements(engine, cells):
    from .surgical_brain_shift import active_map
    shift = active_map(engine)
    return np.zeros((len(cells), 3)) if shift is None else shift.displacement_mm(cells)


def hold_shift_compensation(engine, hold):
    """Translate a fixed world spring target into the current local tissue frame."""
    grip = hold.get('scenarioShiftAtGripMm')
    cells = hold['cells']
    if grip is None or not cells:
        return {}
    current = _scenario_displacements(engine, cells)
    return {c: offset for c, offset in zip(cells, np.array([grip[str(c)] for c in cells]) - current)
            if np.any(offset)}


def initialize(engine):
    if not enabled(engine):
        return
    profile(engine)
    engine.state.setdefault(PROPERTY, {'schema': STATE_SCHEMA, 'holds': {}, 'releases': [], 'regripBlocked': {},
                                       'throughCottonoidSeconds': 0., 'peakLoadN': 0.})


def hold_force_n(engine, aspiration):
    """Vacuum x lumen area: Pa x mm2 x 1e-6 = N."""
    p = profile(engine)
    area = math.pi * (p['tipLumenDiameterMm'] / 2.) ** 2
    return float(aspiration) * p['maxVacuumMmHg'] * PA_PER_MMHG * area * 1e-6


def aspiration(engine, params):
    value = params.get('aspiration', profile(engine)['defaultAspiration'])
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError('INVALID_SUCTION_ASPIRATION')
    return float(value)


def cottonoid_over(engine, position):
    """The placed cottonoid whose recorded patch covers the tip, or None (read-only)."""
    objects = engine.state.get('operativeExposureV1', {}).get('objects', [])
    margin = .5 * float(np.linalg.norm(engine.scene.spacing))
    for obj in objects:
        if obj.get('kind') != 'cottonoid' or obj.get('heldBy') is not None:
            continue
        if obj.get('status') not in ('placed', 'intended-retained'):
            continue
        centre = np.asarray(obj['positionMm'], float)
        if np.linalg.norm(np.asarray(position, float) - centre) <= float(obj['radiusMm']) + margin:
            return obj
    return None


def _soft_contacts(engine, position, radius):
    removed = set(engine.state['removed'])
    held = {c for hold in engine.state['holds'].values() for c in hold['cells']}
    protected = getattr(engine, '_protected_ids', frozenset())
    cells = []
    for cell in sorted(map(int, engine.touched(position, position, radius))):
        label = int(engine.scene.labels.flat[cell])
        if (label and cell not in removed and cell not in held and cell not in protected
                and engine.by_label[label]['material'] in ('soft_tissue', 'tumor')):
            cells.append(cell)
    return cells


def apply(engine, key, op, cells, p, q, dt):
    """Active Frazier suction: grip tissue unless over a cottonoid, then the ordinary fluid uptake."""
    from .surgical_effects import apply_effect
    initialize(engine)
    state = engine.state[PROPERTY]
    slot = engine.state['slots'][key]
    params = engine.parameters(slot)
    level = aspiration(engine, params)
    if level == 0 and profile(engine)['schema'] == SCHEMA:
        return []
    events = []
    cover = cottonoid_over(engine, p)
    if cover is not None:
        state['throughCottonoidSeconds'] += float(dt)
        events.append({'kind': 'suction_through_cottonoid', 'objectId': cover['id']})
    elif key not in engine.state['holds'] and level > 0:
        from . import surgical_tissue_mechanics_v4 as hex4
        if hex4.fragments_enabled(engine):
            # Fracture revision 2: free fragments and debris within reach go up the suction first.
            events.extend(hex4.aspirate_fragments(engine, key, p, params['radiusMm']))
        from .surgical_frazier_contact import exact_tube

        footprint = None
        explain = exact_tube(engine, slot)
        blocked = state['regripBlocked'].get(key)
        if explain:
            from .surgical_suction_acquisition import purchase_with_reason

            if blocked is not None and blocked != len(engine.actions):
                del state['regripBlocked'][key]
                blocked = None
            contacts, footprint, reason_class, reason_code = purchase_with_reason(
                engine, p, q, hand=key, regrip_blocked=blocked is not None)
        elif acquisition_enabled(engine, slot):
            from .surgical_suction_acquisition import purchase

            contacts, footprint = purchase(engine, p, q, slot=slot)
        else:
            contacts = _soft_contacts(engine, p, params['radiusMm'])
        if not explain and blocked is not None and (not contacts or blocked != len(engine.actions)):
            # A torn-off patch is not re-gripped in the same action until the tip has lost contact.
            del state['regripBlocked'][key]
            blocked = None
        if contacts and blocked is None:
            from .surgical_deformation_v2 import begin_hold
            begin_hold(engine, key, contacts, p)
            hold = engine.state['holds'].get(key)
            if hold is not None:
                if (profile(engine).get('holdFrameRevision') == HOLD_FRAME_REVISION
                        or params.get(SHIFT_REVISION_PARAMETER) == HOLD_FRAME_REVISION):
                    held = hold['cells']
                    hold['scenarioShiftAtGripMm'] = {
                        str(cell): displacement.tolist() for cell, displacement in
                        zip(held, _scenario_displacements(engine, held), strict=True)}
                force = hold_force_n(engine, level)
                state['holds'][key] = {'cells': hold['cells'][:], 'holdForceN': force,
                                       'aspiration': level, 'peakLoadN': 0.}
                if footprint is not None:
                    state['holds'][key]['apertureSupportV1'] = footprint
                events.append({'kind': 'suction_hold_created', 'cells': len(hold['cells']), 'holdForceN': force})
        if explain and key not in engine.state['holds']:
            events.append({'kind': 'suction_no_purchase', 'slot': key, 'reasonClass': reason_class or 'bore-blocked',
                           'reasonCode': reason_code or 'HOLD_OUTSIDE_SUPPORTED_DOMAIN'})
    events.extend(apply_effect(engine, key, op, cells, p, q, dt))
    return events


def hold_load(engine, key):
    """Load (N, vector) of one coupled hold spring: stiffness x (asked - current displacement)."""
    from .surgical_deformation_v2 import _settings
    hold = engine.state['holds'][key]
    if 'tissueMechanicsV3' in engine.state:
        from .surgical_tissue_mechanics_v3 import hold_targets

        stiffness, targets = hold_targets(engine, hold)
        removed = set(engine.state['removed'])
        deformation = engine.state['deformation']
        return sum((spring * (target - deformation.get(str(c), [0., 0., 0.]))
                    for c, spring, target in zip(hold['cells'], stiffness, targets, strict=True) if c not in removed),
                   start=np.zeros(3))
    settings = _settings(engine)
    delta = np.subtract(hold.get('target', hold['origin']), hold['origin'])
    total = np.zeros(3)
    deformation = engine.state.get('deformation', {})
    removed = set(engine.state['removed'])
    cells = [cell for cell in hold['cells'] if cell not in removed]
    compensation = hold_shift_compensation(engine, hold)
    capped = hold.get(CAPPED_TARGETS_FIELD, {}) if 'scenarioShiftAtGripMm' in hold else {}
    stiffness = settings['holdStiffnessNPerMm']
    continuum = engine.scene.properties.get('brainContinuumV1')
    if cells and 'scenarioShiftAtGripMm' in hold and continuum is not None:
        stiffness = continuum['handleStiffnessNPerMm'] / len(cells)
    for cell in cells:
        cell_key = str(cell)
        if cell_key in capped:
            asked = np.asarray(capped[cell_key])
        else:
            asked = delta + np.asarray(hold.get('baseDisplacements', {}).get(cell_key, [0., 0., 0.]))
            if cell in compensation:
                asked += compensation[cell]
        total += stiffness * (asked - np.asarray(deformation.get(cell_key, [0., 0., 0.])))
    return total


def update_vacuum(engine, hand):
    """Apply the current control to a coupled tip before moving it or advancing the lattice."""
    state = engine.state.get(PROPERTY)
    if not state or hand not in state['holds'] or profile(engine)['schema'] == LEGACY_SCHEMA:
        return []
    slot = engine.state['slots'][hand]
    level = aspiration(engine, engine.parameters(slot)) if slot['active'] else 0.
    row = state['holds'][hand]
    if level == row['aspiration']:
        return []
    row.update(aspiration=level, holdForceN=hold_force_n(engine, level))
    load = float(np.linalg.norm(hold_load(engine, hand)))
    if level > 0 and load <= row['holdForceN']:
        return []
    reason = 'vacuum-reduced' if level else 'vacuum-off'
    return [_release(engine, hand, reason, load)]


def _release(engine, hand, reason, load):
    state = engine.state[PROPERTY]
    row = state['holds'].pop(hand)
    hold = engine.state['holds'].pop(hand)
    engine.state['slots'][hand]['grip'] = []
    removed = set(engine.state['removed'])
    cells = [cell for cell in hold['cells'] if cell not in removed]
    event = {'slot': hand, 'reason': reason, 'loadN': load, 'holdForceN': row['holdForceN']}
    state['releases'].append({**event, 'cells': len(cells), 'timeSeconds': float(engine.state['elapsedSeconds'])})
    if reason != 'vacuum-off':
        state['regripBlocked'][hand] = len(engine.actions)
    if reason == SUPPORT_REMOVED:
        engine.state.get('brainContinuumV1', {}).get('handleReactionsN', {}).pop(hand, None)
    if reason == 'hold-force-exceeded':
        from . import surgical_injury as injury
        if injury.converting(engine):
            injury.tear(engine, 'SUCTION_HOLD_EXCEEDED: traction tore the suction patch free', hand,
                        cells, 'suction-patch:' + hand)
            from . import surgical_tissue_mechanics_v4 as hex4
            hex4.tear_boundary(engine, hand, cells, 'suction-over-force', load)   # fracture revision 2 only
    return {'kind': 'suction_hold_released', **event}


def _sync_support(engine, hand, row, hold):
    """Keep both revised hold records tied to their retained source owners."""
    cells = hold['cells']
    footprint = row.get('apertureSupportV1')
    if footprint is not None:
        from .surgical_frazier_contact import exact_tube
        from .surgical_removal_field import state as removal_state

        field = removal_state(engine)
        partial = {} if field is None and exact_tube(engine, engine.state['slots'][hand]) else field['cells']
        removed = set(engine.state['removed'])

        def survives(owner, bits):
            if int(owner) in removed:
                return False
            mask = partial.get(owner)
            if mask is None:
                return True
            # Outside the supported Hex8 domain only a whole-cell footprint
            # was known at acquisition. A partial cut invalidates that proof.
            return bits is not None and any(mask[bit // 32] & (1 << (bit % 32)) for bit in bits)

        cells = ([cell for cell in cells if survives(str(cell), footprint['bore'][str(cell)])]
                 if any(survives(owner, bits) for owner, bits in footprint['rim'].items()) else [])
        if cells != hold['cells']:
            hold['cells'] = cells
    if not cells:
        return _release(engine, hand, SUPPORT_REMOVED, 0.)
    if cells != row['cells']:
        row['cells'] = cells[:]
        keys = {str(cell) for cell in cells}
        for field in ('baseDisplacements', 'scenarioShiftAtGripMm', CAPPED_TARGETS_FIELD):
            if field in hold:
                hold[field] = {key: value for key, value in hold[field].items() if key in keys}
    return None


def reconcile_late_removal(engine):
    """Process any shaft-related tissue loss after the deformation step."""
    events = []
    state = engine.state.get(PROPERTY, {})
    removed = None
    for hand, row in sorted(state.get('holds', {}).items()):
        if 'tissueMechanicsV3' not in engine.state and not acquisition_enabled(engine, engine.state['slots'][hand]):
            continue
        hold = engine.state['holds'][hand]
        if removed is None:
            removed = set(engine.state['removed'])
        hold['cells'] = [cell for cell in hold['cells'] if cell not in removed]
        event = _sync_support(engine, hand, row, hold)
        if event is not None:
            events.append(event)
    return events


def after_tick(engine, key):
    """Check support, vacuum and load after the tissue solver updates ownership."""
    events = engine.__dict__.pop('_frazier_tensile_releases', [])
    state = engine.state.get(PROPERTY)
    if not state or not state['holds']:
        return events
    for hand in sorted(state['holds']):
        row = state['holds'][hand]
        hold = engine.state['holds'].get(hand)
        slot = engine.state['slots'][hand]
        if hold is None or 'target' not in hold or slot['instrument'] != INSTRUMENT:
            del state['holds'][hand]
            continue
        if 'tissueMechanicsV3' in engine.state or acquisition_enabled(engine, slot):
            release = _sync_support(engine, hand, row, hold)
            if release is not None:
                events.append(release)
                continue
        load = float(np.linalg.norm(hold_load(engine, hand)))
        row['peakLoadN'] = max(row['peakLoadN'], load)
        state['peakLoadN'] = max(state['peakLoadN'], load)
        reason = 'vacuum-off' if not slot['active'] else 'hold-force-exceeded' if load > row['holdForceN'] else None
        if reason is None:
            continue
        events.append(_release(engine, hand, reason, load))
    return events


def reaction_estimates(engine):
    """Read-only tissue reaction on each coupled hold (retractor or suction), in newtons."""
    rows = []
    for hand in sorted(engine.state['holds']):
        hold = engine.state['holds'][hand]
        if 'target' not in hold:
            continue
        load = hold_load(engine, hand)
        slot = engine.state['slots'][hand]
        continuum = ('tissueMechanicsV3' in engine.state
                     or 'scenarioShiftAtGripMm' in hold and 'brainContinuumV1' in engine.scene.properties)
        rows.append({'kind': 'tissue_reaction_estimate', 'slot': hand, 'instrument': slot['instrument'],
                     'reactionN': [float(v) for v in -load], 'magnitudeN': float(np.linalg.norm(load)),
                     **({'inputForceN': float(engine.parameters(slot)['forceN'])}
                        if 'forceN' in engine.parameters(slot) else {}),
                     'basis': 'continuum hold-spring load; uncalibrated proxy' if continuum else
                              'lattice hold-spring load; uncalibrated proxy'})
    return rows


def metrics(engine):
    state = engine.state.get(PROPERTY, {})
    return {'suctionHolds': len(state.get('holds', {})), 'suctionReleases': len(state.get('releases', [])),
            'suctionThroughCottonoidSeconds': state.get('throughCottonoidSeconds', 0.),
            'suctionPeakLoadN': state.get('peakLoadN', 0.)}


def descriptor(engine):
    result = {'enabled': enabled(engine), 'profile': copy.deepcopy(profile(engine)),
              'sources': parameter_sources(), 'holdForceAtFullAspirationN': hold_force_n(engine, 1.),
              'limits': list(LIMITS)}
    if any(acquisition_enabled(engine, slot) for slot in engine.state['slots'].values()):
        result['limits'][0] = ('The hold uses the existing assumed vacuum and pressure area. Acquisition checks '
                               'positive-area bore and rim contact with proximal openness; no pressure seal is inferred.')
    return result
