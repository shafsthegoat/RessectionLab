"""Record an operator decision at an operative boundary, using evidence available then."""

import math

import numpy as np

PROPERTY = 'resectionAssessmentV1'
DECISIONS = ('stop', 'pause', 'redirect', 'continue')
REASONS = ('uncertain-margin', 'functional-risk', 'vascular-risk', 'limited-exposure',
           'field-visibility', 'planned-accessible-tissue', 'other',
           # Stop reasons used by the closure readiness record (new episodes only).
           'uncontrolled-bleeding', 'goal-reached', 'declared-budget-spent')
# Assumed-research display footprint for an outward axial look at a small field patch.
FIELD_RADIUS_MM = 3.
# assumed-research: an opted-in look may cover the whole working cavity, up to
# this radius (a 40 mm microscope field). Without ``fieldRadiusMm`` every look
# keeps the 3 mm footprint.
MAX_FIELD_RADIUS_MM = 20.
FIELD_OPTICS_REVISION = 2


def validate(engine, action):
    if not engine._operative:
        raise ValueError('RESECTION_ASSESSMENT_REQUIRES_OPERATIVE_SCENE')
    if (set(action) != {'operation', 'slot', 'duration', 'assessment'}
            or type(action['duration']) not in (int, float) or action['duration'] != 0):
        raise ValueError('RESECTION_ASSESSMENT_REQUIRES_STATIONARY_ZERO_TIME_ACTION')
    choice = action['assessment']
    if (type(choice) is not dict or set(choice) - {'decision', 'reason', 'note'}
            or choice.get('decision') not in DECISIONS or choice.get('reason') not in REASONS):
        raise ValueError('INVALID_RESECTION_ASSESSMENT')
    if 'note' in choice:
        note = choice['note']
        if type(note) is not str or not note.strip() or len(note) > 320 or not note.isprintable():
            raise ValueError('INVALID_RESECTION_ASSESSMENT_NOTE')
    if choice['reason'] == 'other' and 'note' not in choice:
        raise ValueError('RESECTION_ASSESSMENT_REASON_REQUIRED')


def reading_indices(readings):
    navigation = None
    field = None
    mapping = {}
    for index, reading in enumerate(readings):
        if reading['kind'] == 'navigation':
            navigation = index
        elif reading['kind'] == 'surface-fluid-inspection':
            field = index
        elif reading['kind'] == 'mapping' or reading.get('category') == 'mapping':
            mapping[reading['probe']] = index
    return {'navigationObservationIndex': navigation, 'fieldObservationIndex': field, 'mappingObservationIndices': mapping}


def _stable_exposure(reading, history):
    if 'operativeBedOpen' in reading:
        return reading['operativeBedOpen']
    # Historical releases recorded grasp/release receipts. Carrying a flap
    # between those receipts need not generate a separate movement event.
    required = {'scalp': 'supported', 'bone': 'parked', 'dura': 'supported'}
    for action in reversed(history[:reading['actionNumber']]):
        for event in reversed(action['events']):
            body = event.get('body')
            if body not in required or event.get('kind') not in ('exposure_body_grasped', 'exposure_body_released'):
                continue
            if event.get('status') != required.pop(body):
                return False
            if not required:
                return True
    return False


def compare_axial_surfaces(scene, readings, index, history=()):
    """Compare first visible surfaces on one physical sightline in this branch."""
    current = readings[index]
    sample = current['after']
    if (current.get('fieldOpticsRevision') != FIELD_OPTICS_REVISION or not _stable_exposure(current, history)
            or sample['centerObscured'] or sample['surfaceRasMm'] is None):
        return None
    inverse = scene.inverse

    def column(reading):
        return np.rint(inverse[:2, :3] @ reading['aimRasMm'] + inverse[:2, 3]).astype(int)

    sightline = column(current)
    for prior_index in range(index - 1, -1, -1):
        earlier = readings[prior_index]
        if earlier['kind'] != 'surface-fluid-inspection' or not np.array_equal(column(earlier), sightline):
            continue
        previous = earlier['after']
        if (earlier.get('fieldOpticsRevision') != FIELD_OPTICS_REVISION or not _stable_exposure(earlier, history)
                or previous['centerObscured'] or previous['surfaceRasMm'] is None):
            return None
        # A moving scalp, bone or dural flap may put an entirely different
        # operative layer in front of this ray. Historical readings retain
        # their signed event history even when the microscope has moved on.
        if any(event.get('body') in ('scalp', 'bone', 'dura')
               for action in history[earlier['actionNumber']:current['actionNumber']]
               for event in action['events']):
            return None
        outward = scene.affine[:3, 2] / scene.spacing[2]
        depth_change = np.subtract(previous['surfaceRasMm'], sample['surfaceRasMm']) @ outward
        return {'priorActionNumber': earlier['actionNumber'], 'deeperMm': float(depth_change)}
    return None


def record(engine, choice):
    # Later samples must never replace what was seen at the recorded boundary.
    assessment = {
        **choice, 'provenance': 'operator-decision', 'actionNumber': len(engine.actions) + 1,
        'elapsedSeconds': engine.state['elapsedSeconds'], **reading_indices(engine.state['observations']),
        'residualEstimateMm3': None, 'functionalMargin': 'UNKNOWN', 'patientOutcome': 'UNKNOWN',
    }
    engine.state[PROPERTY] = assessment
    return {'status': 'accepted', 'reason': None, 'completedFraction': 1.,
            'events': [{'kind': 'resection_assessed', 'decision': choice['decision'],
                        'reason': choice['reason'], 'actionNumber': assessment['actionNumber']}]}


def validate_field_inspection(engine, action):
    if (not engine._operative or action.get('operation') != 'inspect'
            or set(action) - {'operation', 'slot', 'duration', 'bedSiteRasMm', 'surveyDuralOpening', 'fieldOpticsRevision',
                              'fieldRadiusMm'}
            or 'duration' not in action
            or ('surveyDuralOpening' in action and type(action['surveyDuralOpening']) is not bool)):
        raise ValueError('FIELD_INSPECTION_REQUIRES_STATIONARY_OPERATIVE_INSPECTION')
    if ('fieldOpticsRevision' in action and
            (type(action['fieldOpticsRevision']) is not int or action['fieldOpticsRevision'] != FIELD_OPTICS_REVISION)):
        raise ValueError('UNSUPPORTED_FIELD_OPTICS_REVISION')
    if 'fieldRadiusMm' in action:
        radius = action['fieldRadiusMm']
        if ('fieldOpticsRevision' not in action or type(radius) not in (int, float) or not math.isfinite(radius)
                or not FIELD_RADIUS_MM <= radius <= MAX_FIELD_RADIUS_MM):
            raise ValueError('INVALID_FIELD_RADIUS')
    if any(slot['active'] for slot in engine.state['slots'].values()):
        raise ValueError('FIELD_INSPECTION_DEACTIVATE_BOTH_HANDS')
    point = action['bedSiteRasMm']
    if (type(point) is not list or len(point) != 3
            or any(type(n) not in (int, float) or not math.isfinite(n) for n in point)):
        raise ValueError('FIELD_INSPECTION_REQUIRES_RAS_POINT')


def _field_columns(scene, point, whole_opening=False, radius=FIELD_RADIUS_MM):
    axes = scene.affine[:3, :3] / scene.spacing
    normal = scene.properties['operativeExposureV1'].get('exterior', {}).get('normalRas')
    if normal is None or not np.allclose(axes[:, 2], normal) or not np.allclose(axes.T @ axes, np.eye(3)):
        raise ValueError('FIELD_INSPECTION_REQUIRES_DECLARED_OUTWARD_GRID_DIRECTION')
    at = scene.inverse[:3, :3] @ point + scene.inverse[:3, 3]
    if np.any(at < -.5) or np.any(at >= np.asarray(scene.shape) - .5):
        raise ValueError('FIELD_INSPECTION_SITE_OUTSIDE_GRID')
    ij = np.rint(at[:2]).astype(int)
    dura = scene.properties['operativeExposureV1']['bodies']['dura']['cells']
    # XY ownership is unchanged when this reference flap is reflected.
    aperture = np.unique(np.asarray(dura, dtype=np.int64) // scene.shape[2])
    if ij[0] * scene.shape[1] + ij[1] not in aperture:
        raise ValueError('FIELD_INSPECTION_AIM_INSIDE_DECLARED_DURAL_FOOTPRINT')
    i, j = np.unravel_index(aperture, scene.shape[:2])
    columns = aperture if whole_opening else aperture[
        np.hypot((i - ij[0]) * scene.spacing[0], (j - ij[1]) * scene.spacing[1]) <= radius]
    center = int(np.flatnonzero(columns == ij[0] * scene.shape[1] + ij[1])[0])
    return columns[:, None] * scene.shape[2] + np.arange(scene.shape[2]), center


def _hardware_mask(engine, columns, k, ignored_hand=None):
    """Block a ray when an instrument or a placed object intersects it above the bed."""
    from .surgical_motion import envelopes
    from .surgical_operative_exposure import object_envelopes
    scene = engine.scene
    blocked = np.zeros(len(columns), dtype=bool)
    obstacles = []
    for obj in engine.state['operativeExposureV1']['objects']:
        if obj['status'] == 'retrieved':
            continue
        if obj.get('fieldDressingRevision') == 3:
            continue  # The lining hides the tissue beneath it, not liquid pooled on it.
        if obj.get('fieldDressingRevision') == 2 and obj['kind'] == 'hemostat':
            from .surgical_topical_sheet import blocked_columns
            origins = scene.points(columns[np.arange(len(columns)), k])
            blocked |= blocked_columns(engine, obj, origins, scene.affine[:3, 2] / scene.spacing[2])
        else:
            obstacles.extend(object_envelopes(engine, obj))
    for hand, slot in engine.state['slots'].items():
        if hand != ignored_hand and slot['inserted']:
            obstacles.extend(envelopes(engine.tools[slot['instrument']], engine.parameters(slot),
                                       slot['position'], slot['quaternion']))
    if not obstacles:
        return blocked
    i, j, _ = np.unravel_index(columns[:, 0], scene.shape)
    rays = np.column_stack((i, j, k)) * scene.spacing
    axes = scene.affine[:3, :3] / scene.spacing
    for a, b, radius, _ in obstacles:
        start = (a - scene.affine[:3, 3]) @ axes
        direction = (b - a) @ axes
        offsets = rays - start
        # Nearest points on the segment to the whole sightline and its
        # origin. The forward half-line intersects the capsule if either
        # nearest point is within radius and in front of the tissue.
        extent = direction @ direction
        along = np.clip(offsets @ direction / extent, 0., 1.) if extent > 0 else np.zeros(len(rays))
        delta = offsets - along[:, None] * direction
        radius2 = (radius + 1.e-9)**2
        blocked |= (delta * delta).sum(axis=1) <= radius2
        lateral = direction[:2] @ direction[:2]
        if lateral > 0:
            along = np.clip(offsets[:, :2] @ direction[:2] / lateral, 0., 1.)
        else:
            along = np.full(len(rays), 1. if direction[2] > 0 else 0.)
        delta = offsets - along[:, None] * direction
        blocked |= ((delta[:, :2] * delta[:, :2]).sum(axis=1) <= radius2) & (delta[:, 2] <= 0.)
    return blocked


def _visible_field(engine, columns, center, *, survey=False, hardware=False, ignored_hand=None, footprint_columns=False):
    # First occupied cell seen looking inward from +k. Opaque tissue hides all
    # fluid behind it, even if those cells are in the model's fluid inventory.
    occupied = engine.occupancy()[columns.ravel()].reshape(columns.shape) != 0
    covered = occupied.any(axis=1)
    k = columns.shape[1] - 1 - np.argmax(occupied[:, ::-1], axis=1)
    floor = k
    from .surgical_fluid_hydrostatic import container_law
    if container_law(engine.state):
        # Fluid law revision 4: a partly carved cell is see-through down to its liquid (surgical_fluid_container).
        from .surgical_fluid_container import column_sight
        k, floor = column_sight(engine, columns, occupied, k)
    blocked =(covered & _hardware_mask(engine, columns, k, ignored_hand)) if hardware else np.zeros(len(columns), dtype=bool)
    assessable = covered & ~blocked
    height = columns.shape[1]
    ordinals = {int(cell) // height: n for n, cell in enumerate(columns[:, 0])}
    totals, tops = {}, {}
    for cell, amount in engine.state['fluid'].items():
        column, level = divmod(int(cell), height)
        index = ordinals.get(column)
        if index is not None and assessable[index] and level > floor[index] and amount > 0.:
            totals.setdefault(index, []).append(amount)
            tops[index] = max(level, tops.get(index, -1))
    volumes = np.zeros(len(columns))
    pools = []
    # Fluid law revision 2 only: the blood share of the body whose liquid tops each column
    # (its visible tint; a modelled mixture, not a measurement).
    from .surgical_fluid_hydrostatic import share_of_cells
    top_cells = [int(columns[index, tops[index]]) for index in sorted(totals)]
    shares = share_of_cells(engine, top_cells)
    for n, index in enumerate(sorted(totals)):
        volumes[index] = math.fsum(totals[index])
        cell = columns[index, tops[index]]
        ijk = np.unravel_index(cell, engine.scene.shape)
        pools.append({'ij': list(map(int, ijk[:2])), 'topRasMm': engine.scene.points([cell])[0].tolist(),
                      'mixedFluidMm3': float(volumes[index]),
                      **({'bloodShare': float(shares[n])} if shares is not None else {})})
    # Assumed-research opacity of one voxel-equivalent of mixed fluid in the
    # line of sight. A pooled column still contributes fluid, but hides tissue.
    obscured = blocked | (assessable & (volumes >= engine.scene.voxel_mm3))
    clear = covered & ~obscured
    if survey:
        i, j, _ = np.unravel_index(columns[:, 0], engine.scene.shape)
        return {'elapsedSeconds': engine.state['elapsedSeconds'],
                'columns': [[int(a), int(b), int(c) if visible else None] for a,b,c,visible in zip(i,j,k,clear)],
                'pools': pools}
    footprint = {}
    from .surgical_cavity_lining import any_cover, lined_columns
    if hardware and any_cover(engine):
        footprint['liningCoveredColumns'] = int((lined_columns(engine, columns, k) & clear).sum())
    if hardware and ('fieldCompositionV1' in engine.state or footprint_columns):
        # This is the measured support of the regional liquid sum. A layer
        # obscured by pooled liquid still has a measured liquid column. Its
        # underlying tissue depth remains unknown. Hardware hides both.
        i, j, _ = np.unravel_index(columns[assessable, 0], engine.scene.shape)
        footprint['assessableColumns'] = [[int(a), int(b), int(c) if visible else None]
                                          for a, b, c, visible in zip(i, j, k[assessable], clear[assessable])]
    return {'elapsedSeconds': engine.state['elapsedSeconds'], 'visibleColumns': int(clear.sum()), 'pools': pools,
            'obscuredColumns': int(obscured.sum()), 'centerObscured': bool(obscured[center]),
            **footprint,
            **({'hardwareOccludedColumns': int(blocked.sum()), 'centerHardwareOccluded': bool(blocked[center])} if hardware else {}),
            'surfaceRasMm': engine.scene.points([columns[center, k[center]]])[0].tolist() if clear[center] else None,
            'mixedFluidMm3': math.fsum(volumes) if assessable.any() else None}


def inspect_field(engine, action, duration, check):
    from .surgical_engine import _checked_operation
    radius = action.get('fieldRadiusMm', FIELD_RADIUS_MM)
    columns, center = _field_columns(engine.scene, action['bedSiteRasMm'], radius=radius)
    hardware = 'fieldOpticsRevision' in action
    # An opted-in field radius also records the column footprint for matched windows.
    listed = 'fieldRadiusMm' in action
    before = _visible_field(engine, columns, center, hardware=hardware, footprint_columns=listed)
    closure = None
    if 'closureReadiness' in action:
        # An opted-in readiness window (surgical_closure_readiness revision 2 or 3). The engine's readiness
        # route passes no duration, so the validated window duration is read here.
        from . import surgical_closure_readiness as readiness
        duration = float(action['duration'])
        closure = readiness.window(engine, action)
        closure['before'] = readiness.window_sample(engine, action['bedSiteRasMm'], radius,
                                                    closure['viewDirectionRas'], closure['revision'])
    key = action['slot']
    slot = engine.state['slots'][key]
    p, q = np.asarray(slot['position']), np.asarray(slot['quaternion'])
    count = max(1, math.ceil(duration / .1))
    events = []
    for _ in range(count):
        if check is not None:
            _checked_operation(check)
        events.extend(engine._substep(key, 'inspect', p, q, False, duration / count))
    after = _visible_field(engine, columns, center, hardware=hardware, footprint_columns=listed)
    observation = {'kind': 'surface-fluid-inspection', 'evidenceClass': 'simulator-observation',
                   'actionNumber': len(engine.actions) + 1, 'aimRasMm': action['bedSiteRasMm'],
                   'radiusMm': radius, 'sampleColumns': len(columns), 'before': before, 'after': after}
    if closure is not None:
        closure['after'] = readiness.window_sample(engine, action['bedSiteRasMm'], radius, closure['viewDirectionRas'],
                                                   closure['revision'])
        observation['closureWindow'] = closure
    if hardware:
        observation['fieldOpticsRevision'] = FIELD_OPTICS_REVISION
        if 'fieldCompositionV1' in engine.state:
            from .surgical_operative_exposure import _access
            bodies = engine.state['operativeExposureV1']['bodies']
            observation['operativeBedOpen'] = (_access(engine) and bodies['scalp']['status'] == 'supported'
                                               and bodies['dura']['status'] == 'supported')
    if action.get('surveyDuralOpening'):
        observation['surveyDuralOpening'] = True
    observations = engine.state['observations']
    engine.state['lastSurfaceFluidInspection'] = len(observations)
    events.append({'kind': 'surface_fluid_inspected', 'observationIndex': len(observations)})
    observations.append(observation)
    return {'status': 'accepted', 'reason': None, 'completedFraction': 1., 'events': events}


def opening_survey(engine, field):
    """Reconstruct the large visible raster only for its exact inspection boundary."""
    opening, center = _field_columns(engine.scene, field['aimRasMm'], whole_opening=True)
    survey = _visible_field(engine, opening, center, survey=True, hardware='fieldOpticsRevision' in field)
    survey['actionNumber'] = field['actionNumber']
    return survey
