"""Generated cranial exposure. All edits are source-bound and driven by physical contact."""

from copy import deepcopy
import math

import numpy as np
from scipy.spatial.transform import Rotation

from . import surgical_bone_holder_contact as bone_holder
from .surgical_exposure_geometry import (
    BODIES,
    EXCLUSIVE_BODY_MOTION,
    PROPERTY,
    SCHEMA,
    centers,
    exposure_declaration,
    geometry_key,
    grip_trajectory,
    moved,
    rest,
    solve_angle,
    source_position,
)
from .surgical_motion import envelopes, pair_conflict, swept_envelopes

PREPARED_PROPERTY = 'preparedExposureV1'
# Opt-in revision of the closed-access depth footprint's centre (see ``closed_access_depth``).
ACCESS_FOOTPRINT_REVISION = 'accessFootprintRevision'
PREPARED_SCHEMA = 'resectionlab.prepared-exposure.v1'
PREPARED_MODE = 'supported-bodies'
PREPARED_PROVENANCE = 'assumed-research'
PREPARED_REFLECTION_RAD = math.radians(100.0)
PREPARED_SETTLE_SECONDS = 120


def _prepared_shift_overlap(engine):
    """Describe the conflicting body and occupant in a failed shifted raster."""
    from . import surgical_brain_shift as shift, surgical_vessel_rods as rods

    mapping = shift.active_map(engine)
    if mapping is None:
        return ''
    scene = engine.scene
    labels = scene.labels.ravel()
    pairs = moved(engine)
    local = {dst: src for src, dst in shift.shifted_raster(engine, include_rods=False, local_only=True)}
    cleared = set(engine.state['removed'])
    cleared.update(src for src, _ in pairs)
    cleared.update(local.values())
    if rods.enabled(engine):
        cleared.update(rods.definitions(engine).index)
    bodies = engine._operative_body_for_cell
    precedence = {region['id']: n for n, region in enumerate(scene.regions)}
    names = {region['id']: region['name'] for region in scene.regions}
    claimed = dict(local)
    for source, target in pairs:
        occupant = claimed.get(target)
        if occupant is None:
            owners = (cell for cell in mapping.sources_at(target, labels) if cell not in cleared)
            occupant = max(owners, key=lambda cell: (precedence[int(labels[cell])], cell), default=None)
        if occupant is not None and bodies.get(occupant) != bodies[source]:
            point = np.round(scene.points([target])[0], 3).tolist()
            return (f'{names[int(labels[source])]} cell {source} and '
                    f'{names[int(labels[occupant])]} cell {occupant} at RAS mm {point}')
        claimed[target] = source
    return ''


def _prepared_initial_overlap(engine):
    pairs = moved(engine)
    labels = engine.scene.labels.ravel()
    cleared = set(engine.state['removed'])
    cleared.update(source for source, _ in pairs)
    bodies = engine._operative_body_for_cell
    names = {row['id']: row['name'] for row in engine.scene.regions}
    destinations = {}
    for source, target in pairs:
        previous = destinations.get(target)
        if previous is None and labels[target] and target not in cleared:
            previous = target
        if previous is not None and bodies.get(previous) != bodies[source]:
            return f'{bodies[source]} overlaps {bodies.get(previous) or names[int(labels[previous])]}'
        destinations[target] = source
    return ''


def validate_prepared_passive_settle(engine):
    """Probe the declared idle world on a fork without changing the saved start."""
    from . import surgical_world_clock as world

    clock = engine.state[world.FIELD]
    if any(slot['active'] for slot in engine.state['slots'].values()):
        raise ValueError('PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE: active instrument at validation')
    initial_ticks = clock['ticks']
    probe = engine.fork()
    # Revision 2 has no idle action or rest law. A stationary, inactive motion
    # uses its existing world-clock path for the full bound.
    operation = 'advance' if world.revision_3(probe) else 'move'
    interval = 5
    action = {'slot': 'right', 'operation': operation, 'duration': interval}
    for _ in range(PREPARED_SETTLE_SECONDS // interval):
        outcome = probe.step(action)
        if outcome['status'] != 'accepted':
            reason = outcome['reason']
            pair = ''
            if reason == 'OPERATIVE_DISPLACEMENT_COLLISION' and operation == 'advance':
                # Repeat only the failed span on the disposable fork. The public
                # action rolled it back, so the occupants are gone from its state.
                try:
                    world.execute_advance(probe, action, interval, None)
                except ValueError as error:
                    if str(error) == reason:
                        pair = _prepared_shift_overlap(probe)
            when = (probe.state['elapsedSeconds'] - engine.state['elapsedSeconds'])
            detail = f' ({pair})' if pair else ''
            raise ValueError(f'PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE: {reason}{detail} after {when:.3f} s idle')
        clock = probe.state[world.FIELD]
        if clock.get('rest') is not None:
            break
    return {
        'seconds': (clock['ticks'] - initial_ticks) / clock['rateHz'],
        'atRest': clock.get('rest') is not None,
        'awake': clock.get('awake', []),
    }


def encode_runs(indices):
    """Encode sorted or unsorted non-negative integer indices into sorted [start, count] runs."""
    items = sorted({int(x) for x in indices})
    if not items:
        return []
    runs = []
    start = prev = items[0]
    for item in items[1:]:
        if item == prev + 1:
            prev = item
        else:
            runs.append([start, prev - start + 1])
            start = prev = item
    runs.append([start, prev - start + 1])
    return runs


def expand_runs(runs, *, max_index, label):
    """Validate sorted canonical [start, count] runs and return sorted integer indices."""
    if not isinstance(runs, list):
        raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: {label} runs must be a list')
    out = []
    prev_end = -1
    for entry in runs:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: invalid {label} run entry')
        start, count = entry
        if type(start) is not int or type(count) is not int or start < 0 or count <= 0:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: invalid {label} run bounds')
        if start <= prev_end:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: unsorted or overlapping {label} runs')
        end = start + count
        if end > max_index:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: {label} run exceeds domain')
        out.extend(range(start, end))
        prev_end = end
    return out


def prepared_declaration(scene):
    """Validate and return a copy of ``preparedExposureV1``, or None when absent."""
    if PREPARED_PROPERTY not in scene.properties:
        return None
    raw = scene.properties[PREPARED_PROPERTY]
    if PROPERTY not in scene.properties:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: operativeExposureV1 missing')
    expected_keys = {
        'schema', 'mode', 'provenance', 'openingActions', 'sourceHostCaseHash',
        'sourceHostRevision', 'rule', 'plannedOpening', 'duralOpening', 'initial',
        'carvedVolumesMm3', 'missingLayers', 'unknown',
    }
    if not isinstance(raw, dict) or set(raw) != expected_keys:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid preparedExposureV1 schema keys')
    if raw['schema'] != PREPARED_SCHEMA:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid preparedExposureV1 schema')
    if raw['mode'] != PREPARED_MODE:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: unsupported prepared exposure mode')
    if raw['provenance'] != PREPARED_PROVENANCE:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid prepared exposure provenance')
    if type(raw['openingActions']) is not int or raw['openingActions'] != 0:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: openingActions must be 0')
    if not isinstance(raw['sourceHostCaseHash'], str) or not raw['sourceHostCaseHash'].startswith('sha256:'):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid sourceHostCaseHash')
    if type(raw['sourceHostRevision']) is not int or raw['sourceHostRevision'] < 0:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid sourceHostRevision')
    rule = raw['rule']
    if (not isinstance(rule, dict)
            or set(rule) != {'schema', 'candidateRank', 'marginMm', 'extentPercentile', 'normalSource'}
            or not isinstance(rule['schema'], str) or not rule['schema']
            or type(rule['candidateRank']) is not int or rule['candidateRank'] < 0
            or type(rule['marginMm']) not in (int, float) or not math.isfinite(rule['marginMm']) or rule['marginMm'] < 0
            or type(rule['extentPercentile']) not in (int, float) or not (0. < rule['extentPercentile'] <= 100.)
            or rule['normalSource'] not in ('calvarial-fit', 'cortical-ray')):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid rule block')
    planned = raw['plannedOpening']
    if (not isinstance(planned, dict)
            or set(planned) != {'targetRasMm', 'entryRasMm', 'outwardRasUnit', 'boneRadiusMm', 'duralMarginMm'}):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid plannedOpening block')
    for k in ('targetRasMm', 'entryRasMm', 'outwardRasUnit'):
        vec = planned[k]
        if not isinstance(vec, (list, tuple)) or len(vec) != 3 or not all(
                type(x) in (int, float) and math.isfinite(x) for x in vec):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: invalid plannedOpening.{k}')
    if abs(float(np.linalg.norm(planned['outwardRasUnit'])) - 1.0) > 1e-4:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: outwardRasUnit must be unit length')
    if (type(planned['boneRadiusMm']) not in (int, float) or not math.isfinite(planned['boneRadiusMm'])
            or type(planned['duralMarginMm']) not in (int, float) or not (0. < planned['duralMarginMm'] < planned['boneRadiusMm'])):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid plannedOpening radii')
    dural = raw['duralOpening']
    if not isinstance(dural, dict) or set(dural) != {'centerRasMm', 'radiusMm', 'columnRuns'}:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid duralOpening block')
    if (not isinstance(dural['centerRasMm'], (list, tuple)) or len(dural['centerRasMm']) != 3
            or not all(type(x) in (int, float) and math.isfinite(x) for x in dural['centerRasMm'])):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid duralOpening.centerRasMm')
    expected_dural_r = float(planned['boneRadiusMm']) - float(planned['duralMarginMm'])
    if (type(dural['radiusMm']) not in (int, float) or not math.isfinite(dural['radiusMm'])
            or abs(float(dural['radiusMm']) - expected_dural_r) > 1e-5):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: duralOpening.radiusMm mismatch')
    bodies = scene.properties[PROPERTY].get('bodies')
    if not isinstance(bodies, dict) or set(bodies) != set(BODIES):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid operativeExposureV1 bodies')
    dura_cfg = bodies['dura']
    if not np.allclose(dural['centerRasMm'], dura_cfg['restCenterMm'], rtol=0., atol=1e-6):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: duralOpening.centerRasMm mismatch')
    col_indices = expand_runs(dural['columnRuns'], max_index=scene.shape[0] * scene.shape[1], label='duralOpening.column')
    expected_cols = sorted({int(c) // int(scene.shape[2]) for c in dura_cfg['cells']})
    if col_indices != expected_cols:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: duralOpening.columnRuns mismatch dura mask')
    initial = raw['initial']
    if not isinstance(initial, dict) or set(initial) != {'scalpAngleRad', 'duraAngleRad', 'kerfCellRuns'}:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid initial block')
    for body_name, angle_key in (('scalp', 'scalpAngleRad'), ('dura', 'duraAngleRad')):
        ang = initial[angle_key]
        max_ang = scene.properties[PROPERTY]['bodies'][body_name]['maxAngleRad']
        if type(ang) not in (int, float) or not math.isfinite(ang) or not (math.pi / 2 <= float(ang) <= max_ang):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: invalid {angle_key}')
    kerf_cells = expand_runs(initial['kerfCellRuns'], max_index=scene.labels.size, label='initial.kerfCell')
    bone_cfg = bodies['bone']
    if not kerf_cells or kerf_cells != sorted(set(map(int, bone_cfg['kerfCells']))):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: kerfCellRuns mismatch bone kerfCells')
    vol = raw['carvedVolumesMm3']
    if not isinstance(vol, dict) or set(vol) != {'kerfMm3', 'byLabelMm3'}:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid carvedVolumesMm3')
    expected_kerf_mm3 = len(kerf_cells) * scene.voxel_mm3
    if (type(vol['kerfMm3']) not in (int, float) or not math.isfinite(vol['kerfMm3'])
            or abs(float(vol['kerfMm3']) - expected_kerf_mm3) > 1e-3):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: carvedVolumesMm3.kerfMm3 mismatch')
    by_id = {r['id']: r for r in scene.regions}
    label_ids, counts = np.unique(scene.labels.ravel()[kerf_cells], return_counts=True)
    if any(int(label) not in by_id or by_id[int(label)]['material'] != 'bone' for label in label_ids):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: kerf contains non-bone cells')
    expected_by_label = {by_id[int(label)]['name']: int(count) * scene.voxel_mm3
                         for label, count in zip(label_ids, counts)}
    by_label = vol['byLabelMm3']
    if (not isinstance(by_label, dict) or set(by_label) != set(expected_by_label)
            or any(type(value) not in (int, float) or not math.isfinite(value)
                   or abs(value - expected_by_label[label]) > 1e-3 for label, value in by_label.items())):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: carvedVolumesMm3.byLabelMm3 mismatch')
    if (not raw['unknown'] or any(not isinstance(value, list) or any(not isinstance(s, str) or not s for s in value)
                                  for value in (raw['missingLayers'], raw['unknown']))):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid missingLayers or unknown')
    from .core import thaw_json
    return thaw_json(raw)


def prepared_removed_cells(scene):
    """Return the cached set of pre-rehearsal prepared kerf cell indices, or empty frozenset."""
    cached = getattr(scene, '_prepared_removed_cells', None)
    if cached is not None:
        return cached
    if PREPARED_PROPERTY not in scene.properties:
        return frozenset()
    raw = scene.properties[PREPARED_PROPERTY]
    cells = frozenset(expand_runs(raw['initial']['kerfCellRuns'], max_index=scene.labels.size, label='initial.kerfCell'))
    scene._prepared_removed_cells = cells
    return cells


def _prepared_cusa_profile(engine, site, exterior, axis):
    """Cover an axial insertion of the selected CUSA assembly at fixed orientation."""
    from . import surgical_cusa_flat_tip as flat_tip

    slot = engine.state['slots']['right']
    if slot['instrument'] != 'cusa':
        # An exchange clears the previous instrument's settings.
        slot = {'instrument': 'cusa', 'parameters': {}}
    params = engine.parameters(slot)
    quaternion = Rotation.align_vectors([-axis], [[0., 0., 1.]])[0].as_quat()
    parts = envelopes(engine.tools['cusa'], params, site, quaternion)
    # The CUSA profile is coaxial. Extending each capsule axially gives the
    # straight translation cover without inflating its radius by travel length.
    travel = exterior - site
    sweep = [(a, b + travel, radius, role) if (b - a) @ axis >= 0.
             else (b, a + travel, radius, role) for a, b, radius, role in parts]
    if flat_tip.enabled(engine):
        # The profile's working capsule is a display proxy inside the tube.
        # Use its full outer diameter, including the bore, to screen obstacles.
        sweep = [part for part in sweep if part[3] == 'shaft']
        sweep.append((site, exterior + flat_tip.exact_length(engine) * axis, flat_tip.outer_radius(engine), 'working'))
    return sweep


def prepared_corridor_blocker(engine, site, *, check_vessels, direction=None, full_profile=False):
    """Screen the footprint and posed obstacles, with the full CUSA for prepared starts."""
    from scipy.ndimage import binary_fill_holes
    from . import surgical_cusa_flat_tip as flat_tip
    from .surgical_tool_profiles import CUSA_FLAT_TIP_RADIUS_MM

    scene = engine.scene
    exposure = scene.properties[PROPERTY]
    config = exposure['bodies']
    outward = np.asarray(exposure['exterior']['normalRas'])
    axis = outward if direction is None else direction
    alignment = axis @ outward
    radius = CUSA_FLAT_TIP_RADIUS_MM
    if full_profile:
        if not _access(engine):
            return 'OPERATIVE_INTRACRANIAL_ACCESS_CLOSED'
        if flat_tip.enabled(engine):
            radius = flat_tip.outer_radius(engine)
        else:
            radius = engine.parameters({'instrument': 'cusa', 'parameters': {}})['radiusMm']
    aperture_radius = radius if direction is None else radius / alignment
    pitch = np.linalg.norm(scene.affine[:3, :2], axis=0)
    crossing = site
    if direction is not None:
        window = np.asarray(config['dura']['restCenterMm'])
        crossing = site + axis * ((window - site) @ outward / alignment)
    ij = scene.inverse[:2, :3] @ crossing + scene.inverse[:2, 3]
    field = np.zeros(scene.shape[:2], dtype=bool)
    field.flat[np.asarray(config['dura']['cells']) // scene.shape[2]] = True
    # Air or vessels may already occupy holes inside the source flap footprint.
    field = binary_fill_holes(field)
    low = np.ceil(ij - aperture_radius / pitch - .5).astype(int)
    high = np.floor(ij + aperture_radius / pitch + .5).astype(int)
    for i in range(low[0], high[0] + 1):
        for j in range(low[1], high[1] + 1):
            gap = np.maximum(np.abs(ij - [i, j]) - .5, 0.) * pitch
            if gap @ gap <= aperture_radius ** 2 and not (0 <= i < field.shape[0] and 0 <= j < field.shape[1] and field[i, j]):
                return 'OUTSIDE_DURAL_FOOTPRINT'
    exterior = scene.points([scene.labels.size - 1])[0] + radius * outward
    end = site + ((exterior - site) @ outward / alignment) * axis
    sweep = (_prepared_cusa_profile(engine, site, end, axis) if full_profile
             else [(site, end, radius, 'shaft')])
    for obj in engine.state[PROPERTY]['objects']:
        if pair_conflict(sweep, object_envelopes(engine, obj)):
            return 'RETAINING_STAY'
    from . import surgical_bone_rest
    try:
        surgical_bone_rest.check_tool(engine, sweep)
    except ValueError as exc:
        return str(exc)
    cranial_layers = {'Dura (assumed)', 'Scalp skin', 'Subcutaneous tissue and galea', 'Other head tissue'}
    layer_names = {r['id']: r['name'] for r in scene.regions
                   if r['material'] == 'bone' or r['name'] in cranial_layers
                   or (full_profile and r['material'] in ('membrane', 'metal'))
                   or (check_vessels and r['material'] == 'vessel')}
    occupancy = engine.occupancy()
    for a, b, width, role in sweep:
        for cell in occupancy.material_ids(engine.cells(a, b, width)):
            label = int(scene.labels.flat[cell])
            name = layer_names.get(label)
            if name is not None or (full_profile and cell in engine._operative_body_for_cell):
                prefix = 'REFLECTED_OR_PARKED:' if cell in engine._operative_body_for_cell else 'RETAINED:'
                return prefix + (name or engine.by_label[label]['name'])
            if full_profile and role == 'shaft':
                return 'SHAFT_COLLISION:' + engine.by_label[label]['name']
    if full_profile and engine._protected_ids:
        positions = engine._positions()
        if any(len(engine.protection.capsule_hits(a, b, width, positions=positions))
               for a, b, width, _ in sweep):
            return 'PROTECTED_STRUCTURE'
    return None


def prepared_visible_cortex(engine):
    """Centers of visible cortex columns through the dural footprint, viewed along the approach axis."""
    scene = engine.scene
    config = scene.properties[PROPERTY]['bodies']['dura']
    depth = scene.shape[2]
    columns = np.unique(np.asarray(config['cells']) // depth)
    rays = columns[:, None] * depth + np.arange(depth)
    occupied = engine.occupancy()[rays]
    labels = np.where(occupied, scene.labels.flat[np.maximum(occupied - 1, 0)], 0).astype(np.int32)
    blockers = [envelope for obj in engine.state[PROPERTY]['objects'] for envelope in object_envelopes(engine, obj)]
    blockers.extend(engine._bone_rest)
    for a, b, radius, _ in blockers:
        cells = engine.cells(a, b, radius)
        position = np.searchsorted(columns, cells // depth)
        valid = (position < len(columns)) & (columns[np.minimum(position, len(columns) - 1)] == cells // depth)
        labels[position[valid], cells[valid] % depth] = -1
    top = depth - 1 - np.argmax(labels[:, ::-1] != 0, axis=1)
    cortex = [row['id'] for row in scene.regions if row['name'] == 'Cerebral cortex']
    visible = np.isin(labels[np.arange(len(columns)), top], cortex)
    return scene.points(rays[visible, top[visible]])


PREPARED_MIN_CORTEX_MM2 = 100.
PREPARED_MIN_CONE_HALF_ANGLE_DEG = 6.


def prepared_working_cone(engine, site, *, check_vessels, full_profile=False,
                          angles=(3., 6., 9., 12., 15., 20., 25., 30.)):
    """Largest tested shaft angle clear through the window in every sampled bearing."""
    lattice = engine.scene.affine[:3, :3]
    basis = lattice / np.linalg.norm(lattice, axis=0)
    bearings = np.deg2rad(np.arange(0, 360, 30))
    lateral = np.cos(bearings)[:, None] * basis[:, 0] + np.sin(bearings)[:, None] * basis[:, 1]
    cone = 0.
    for angle in angles:
        phi = math.radians(angle)
        directions = math.cos(phi) * basis[:, 2] + math.sin(phi) * lateral
        if any(prepared_corridor_blocker(engine, site, check_vessels=check_vessels, direction=ray,
                                         full_profile=full_profile)
               for ray in directions):
            break
        cone = angle
    return cone


def prepared_field_metrics(engine, site, *, check_vessels, cusa_access):
    """Projected model area and working cone at the registered cortical site."""
    lattice = engine.scene.affine[:3, :3]
    area = len(prepared_visible_cortex(engine)) * np.linalg.norm(np.cross(lattice[:, 0], lattice[:, 1]))
    clear = cusa_access['cusaAccess'] == 'clear'
    cone = prepared_working_cone(engine, site, check_vessels=check_vessels, full_profile=True) if clear else 0.
    return {'visibleCorticalAreaMm2': float(area), 'workingConeHalfAngleDeg': cone,
            'minimumCorticalAreaMm2': PREPARED_MIN_CORTEX_MM2,
            'minimumConeHalfAngleDeg': PREPARED_MIN_CONE_HALF_ANGLE_DEG,
            'limited': bool(area < PREPARED_MIN_CORTEX_MM2 or cone < PREPARED_MIN_CONE_HALF_ANGLE_DEG),
            **cusa_access}


def _initialize_prepared(engine):
    prepared = prepared_declaration(engine.scene)
    config = engine.scene.properties[PROPERTY]
    initial = prepared['initial']
    materials = config['materials']
    bodies = {}
    objects = []
    for name in BODIES:
        cfg = config['bodies'][name]
        cut = list(range(len(cfg['seamEdges'])))
        if name == 'bone':
            translation = (np.asarray(cfg['parkCenterMm'], dtype=float)
                           - np.asarray(cfg['restCenterMm'], dtype=float)).tolist()
            bodies[name] = {
                'status': 'parked',
                'angleRad': 0.0,
                'translationMm': translation,
                'quaternion': [0.0, 0.0, 0.0, 1.0],
                'heldBy': None,
                'closedAnchors': [],
                'cut': cut,
                'grip': None,
                'momentNmm': 0.0,
            }
        else:
            angle = float(initial['scalpAngleRad' if name == 'scalp' else 'duraAngleRad'])
            stiffness = float(materials[name]['bendingStiffnessNmmPerRad'])
            moment = stiffness * angle
            bodies[name] = {
                'status': 'supported',
                'angleRad': angle,
                'translationMm': [0.0, 0.0, 0.0],
                'quaternion': [0.0, 0.0, 0.0, 1.0],
                'heldBy': None,
                'closedAnchors': [],
                'cut': cut,
                'grip': None,
                'momentNmm': moment,
            }
    engine.state[PROPERTY] = {'bodies': bodies, 'objects': objects}
    for name in ('scalp', 'dura'):
        cell = config['bodies'][name]['anchorCells'][0]
        _place_object(engine, name, 'retaining-stay', source_position(engine, name, cell), cell=cell)
        objects[-1]['reactionMomentNmm'] = -bodies[name]['momentNmm']
    bone_cfg = config['bodies']['bone']
    engine.state['removed'] = sorted(set(map(int, bone_cfg['kerfCells'])))
    from .surgical_effects import _record_edges
    _record_edges(
        engine,
        'cutEdges',
        [tuple(sorted(config['bodies'][bn]['seamEdges'][i]))
         for bn in ('scalp', 'dura')
         for i in range(len(config['bodies'][bn]['seamEdges']))],
    )
    if 'boneRest' in config:
        from . import surgical_bone_rest
        surgical_bone_rest.initialize(engine)
    if not hasattr(engine, '_operative_body_for_cell'):
        engine._operative_body_for_cell = {
            int(cell): body_name
            for body_name in BODIES
            for cell in config['bodies'][body_name]['cells']
        }
    validate_prepared_exposure(engine, park_hands=True)


def validate_prepared_exposure(engine, *, park_hands=False):
    """Validate that an initialized prepared-exposure state is physically and structurally consistent."""
    prepared = prepared_declaration(engine.scene)
    config = engine.scene.properties[PROPERTY]
    state = engine.state.get(PROPERTY)
    if not isinstance(state, dict) or set(state) != {'bodies', 'objects'}:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: missing exposure state')
    bodies = state['bodies']
    if set(bodies) != set(BODIES):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: missing body state')
    for name in BODIES:
        cfg = config['bodies'][name]
        body = bodies[name]
        if body['heldBy'] is not None or body['closedAnchors'] != [] or body['grip'] is not None:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: unexpected hold or closure on {name}')
        if body['cut'] != list(range(len(cfg['seamEdges']))):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: {name} seam indices incomplete')
        if name == 'bone':
            expected_tr = np.asarray(cfg['parkCenterMm'], dtype=float) - np.asarray(cfg['restCenterMm'], dtype=float)
            if (body['status'] != 'parked' or body['angleRad'] != 0.0
                    or body['quaternion'] != [0.0, 0.0, 0.0, 1.0]
                    or not np.allclose(body['translationMm'], expected_tr, rtol=0.0, atol=1e-6)
                    or body['momentNmm'] != 0.0):
                raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid parked bone transform')
        else:
            expected_ang = float(prepared['initial']['scalpAngleRad' if name == 'scalp' else 'duraAngleRad'])
            stiffness = float(config['materials'][name]['bendingStiffnessNmmPerRad'])
            if (body['status'] != 'supported'
                    or not math.isclose(body['angleRad'], expected_ang, rel_tol=0.0, abs_tol=1e-9)
                    or body['translationMm'] != [0.0, 0.0, 0.0]
                    or body['quaternion'] != [0.0, 0.0, 0.0, 1.0]
                    or not math.isclose(body['momentNmm'], stiffness * expected_ang, rel_tol=0.0, abs_tol=1e-6)):
                raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: invalid reflected sheet state for {name}')
    expected_cuts = sorted({tuple(sorted(map(int, edge)))
                            for bn in ('scalp', 'dura')
                            for edge in config['bodies'][bn]['seamEdges']})
    actual_cuts = [tuple(sorted(map(int, edge))) for edge in engine.state.get('cutEdges', [])]
    if sorted(actual_cuts) != expected_cuts or len(actual_cuts) != len(expected_cuts):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: global cutEdges mismatch scalp+dura seamEdges')
    kerf_expected = sorted(set(map(int, config['bodies']['bone']['kerfCells'])))
    if sorted(engine.state.get('removed', [])) != kerf_expected or len(engine.state.get('removed', [])) != len(kerf_expected):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: removed kerf mismatch')
    objects = state['objects']
    if len(objects) != 2 or [o.get('body') for o in objects] != ['scalp', 'dura']:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: retaining stays must be placed for scalp and dura')
    for ordinal, obj in enumerate(objects, 1):
        name = obj['body']
        cfg = config['bodies'][name]
        surface_offset = float(0.5 * np.abs(engine.scene.affine[:3, :3].T @ cfg['outward']).sum())
        if (obj.get('id') != f'retaining-stay-{ordinal}' or obj.get('kind') != 'retaining-stay'
                or obj.get('status') != 'placed' or obj.get('endpointsMm')
                or obj.get('heldBy') is not None or obj.get('radiusMm') != 0.9
                or obj.get('sourceCell') != int(cfg['anchorCells'][0])
                or not math.isclose(obj.get('surfaceOffsetMm', -1.0), surface_offset, rel_tol=0.0, abs_tol=1e-6)):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: invalid retaining stay metadata for {name}')
        expected_pos = _object_position(engine, obj)
        if (any(np.shape(obj.get(k)) != (3,) or not np.allclose(obj[k], expected_pos, rtol=0., atol=1e-6)
                for k in ('positionMm', 'fixedPositionMm'))
                or not math.isclose(obj.get('reactionMomentNmm', 0.0), -bodies[name]['momentNmm'], rel_tol=0.0, abs_tol=1e-6)):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: retaining stay position or reaction mismatch for {name}')
    if 'boneRest' not in config:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: boneRest missing for supported-bodies')
    if not hasattr(engine, '_bone_rest'):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: boneRest not initialized')
    from . import surgical_bone_rest
    if not surgical_bone_rest.supported(engine):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: parked bone not supported by boneRest')
    moved_positions = {}
    for name in BODIES:
        pos = centers(engine, name)
        ijk = np.rint(pos @ engine.scene.inverse[:3, :3].T + engine.scene.inverse[:3, 3]).astype(int)
        if np.any(ijk < 0) or np.any(ijk >= engine.scene.shape):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: moved {name} outside grid '
                             f'({ijk.min(axis=0).tolist()} to {ijk.max(axis=0).tolist()}, shape {engine.scene.shape})')
        moved_positions[name] = pos
    try:
        engine._occupancy_cache = None
        occupancy = engine.occupancy()
    except ValueError as exc:
        detail = _prepared_initial_overlap(engine) if str(exc) == 'OPERATIVE_DISPLACEMENT_COLLISION' else ''
        raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: occupancy conflict: {exc}'
                         + (f' ({detail})' if detail else '')) from exc
    if np.any(occupancy[kerf_expected]):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: prepared kerf is occupied')
    if getattr(engine, '_protected_ids', None):
        if set(kerf_expected) & engine._protected_ids:
            raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: protected cells overlap kerf')
        for name in BODIES:
            if set(config['bodies'][name]['cells']) & engine._protected_ids:
                raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: protected cells belong to {name}')
        from scipy.spatial import cKDTree
        from .surgical_rl_protection import cell_radius
        clearance_r = cell_radius(engine.scene.affine)
        protected = engine._positions()
        if len(protected):
            tree = cKDTree(protected)
            bound = clearance_r + engine.protection.clearance_mm + cell_radius(engine.scene.affine) + 0.05
            for name in BODIES:
                pos = moved_positions[name]
                dists, _ = tree.query(pos)
                for idx in np.flatnonzero(dists <= bound):
                    if len(engine.protection.capsule_hits(pos[idx], pos[idx], clearance_r, positions=protected)):
                        raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: moved {name} violates protected clearance')
    envelopes_by_obj = [object_envelopes(engine, obj) for obj in objects]
    if pair_conflict(envelopes_by_obj[0], envelopes_by_obj[1]):
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: retaining stays overlap each other')
    for obj, env in zip(objects, envelopes_by_obj):
        try:
            surgical_bone_rest.check_tool(engine, env)
        except ValueError as exc:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: stay violates boneRest clearance: {exc}') from exc
        for a, b, r, _ in env:
            if any(int(cell) not in engine._operative_body_for_cell for cell in engine.touched(a, b, r)):
                raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: stay for {obj["body"]} intersects stationary material')
        if getattr(engine, '_protected_ids', None):
            protected = engine._positions()
            for a, b, r, _ in env:
                if len(engine.protection.capsule_hits(a, b, r, positions=protected)):
                    raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: stay for {obj["body"]} violates protected clearance')
        for other_name in BODIES:
            if other_name == obj['body']:
                continue
            other_pos = moved_positions[other_name]
            for a, b, r, _ in env:
                if np.any(_distance(other_pos, a, b) < r + 0.25):
                    raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: stay for {obj["body"]} collides with moved {other_name}')
    for bn in ('scalp', 'dura'):
        try:
            surgical_bone_rest.check_body(engine, bn, moved_positions[bn])
        except ValueError as exc:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: {bn} collides with boneRest: {exc}') from exc
    bone_sources = set(config['bodies']['bone']['cells'])
    for a, b, r, _ in engine._bone_rest:
        if set(engine.touched(a, b, r)) - bone_sources:
            raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: boneRest intersects other material')
    if 'exterior' not in config:
        raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: exterior declaration required')
    from .surgical_exterior import plane, require_exterior
    _, exterior_normal = plane(engine.scene)
    hand_envelopes = []
    for key in ('left', 'right'):
        slot = engine.state['slots'][key]
        if slot.get('active') or slot.get('inserted') or slot.get('grip'):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: parked hand {key} not idle')
        offsets = (0., 15., 30., 45.) if park_hands else (0.,)
        for lift_mm in offsets:
            position = (np.asarray(slot['position']) + exterior_normal * lift_mm).tolist()
            try:
                require_exterior(engine, key, {'position': position, 'quaternion': slot['quaternion']})
                hand = envelopes(engine.tools[slot['instrument']], engine.parameters(slot), position, slot['quaternion'])
                surgical_bone_rest.check_tool(engine, hand)
                if any(pair_conflict(hand, fixture) for fixture in (*envelopes_by_obj, *hand_envelopes)):
                    raise ValueError('tool or retaining stay collision')
                if getattr(engine, '_protected_ids', None):
                    protected = engine._positions()
                    if any(len(engine.protection.capsule_hits(a, b, r, positions=protected)) for a, b, r, _ in hand):
                        raise ValueError('protected clearance')
            except ValueError as exc:
                refusal = str(exc)
                continue
            if park_hands:
                slot['position'] = position
            hand_envelopes.append(hand)
            break
        else:
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: parked hand {key} clearance failed: {refusal}')



def initialize(engine):
    config = engine.scene.properties[PROPERTY]
    prepared = PREPARED_PROPERTY in engine.scene.properties
    if config.get('schema') != SCHEMA or set(config.get('bodies', {})) != set(BODIES):
        raise ValueError('OPERATIVE_EXPOSURE_INVALID_DECLARATION')
    if 'bodyDisplacementModel' in config and config['bodyDisplacementModel'] != EXCLUSIVE_BODY_MOTION:
        raise ValueError('OPERATIVE_EXPOSURE_INVALID_BODY_DISPLACEMENT_MODEL')
    if bone_holder.REVISION in config and (type(config[bone_holder.REVISION]) is not int
                                           or config[bone_holder.REVISION] != 1
                                           or engine.grid._orthogonal_spacing is None):
        raise ValueError('OPERATIVE_EXPOSURE_INVALID_BONE_HOLDER_CONTACT')
    footprint = config.get('accessDepthFootprintMm')
    if footprint is not None and (type(footprint) not in (int, float) or not math.isfinite(footprint)
                                  or footprint <= 0):
        raise ValueError('OPERATIVE_EXPOSURE_INVALID_DECLARATION')
    if ACCESS_FOOTPRINT_REVISION in config:
        centre = config.get('accessFootprintCenterMm')
        if (type(config[ACCESS_FOOTPRINT_REVISION]) is not int or config[ACCESS_FOOTPRINT_REVISION] != 1
                or footprint is None or not isinstance(centre, (list, tuple)) or len(centre) != 3
                or not all(type(v) in (int, float) and math.isfinite(v) for v in centre)):
            raise ValueError('OPERATIVE_EXPOSURE_INVALID_ACCESS_FOOTPRINT')
    seen = set()
    bodies = {}
    for name in BODIES:
        declaration = config['bodies'][name]
        ids = declaration['cells']
        owned = set(ids)
        if (
            len(owned) != len(ids)
            or seen & owned
            or not owned
            or min(owned) < 0
            or max(owned) >= engine.scene.labels.size
        ):
            raise ValueError('OPERATIVE_EXPOSURE_INVALID_OWNERSHIP')
        seen.update(owned)
        if (
            not np.all(engine.scene.labels.ravel()[ids])
            or declaration['gripCell'] not in owned
            or not set(declaration['anchorCells']) <= owned
        ):
            raise ValueError('OPERATIVE_EXPOSURE_LANDMARK_WITHOUT_MATERIAL')
        expected = {'scalp': 'soft_tissue', 'bone': 'bone', 'dura': 'membrane'}[name]
        for label in np.unique(engine.scene.labels.ravel()[ids]):
            if engine.by_label[int(label)]['material'] != expected:
                raise ValueError('OPERATIVE_EXPOSURE_INCOMPATIBLE_MATERIAL')
        if (
            len(set(declaration['anchorCells'])) < 2
            or not declaration['seamEdges']
            or (name != 'bone' and not declaration['hingeEdges'])
        ):
            raise ValueError('OPERATIVE_EXPOSURE_INCOMPLETE_BOUNDARY')
        if name == 'bone' and (
            not {j for _, j in declaration['seamEdges']} <= set(declaration['kerfCells'])
            or owned.intersection(declaration['kerfCells'])
            or (not declaration['portCells'] and not prepared)
            or owned.intersection(declaration['portCells'])
        ):
            raise ValueError('OPERATIVE_EXPOSURE_INVALID_BONE_CUT')
        if name == 'bone':
            from scipy.spatial import cKDTree

            ring = {j for _, j in declaration['seamEdges']}
            corridor = set(declaration.get('bladeCorridorCells', declaration['kerfCells']))
            stock = corridor | set(declaration['portCells'])
            if (
                not ring <= corridor
                or stock & owned
                or min(stock) < 0
                or max(stock) >= engine.scene.labels.size
            ):
                raise ValueError('OPERATIVE_EXPOSURE_INVALID_BONE_CORRIDOR')
            for label in np.unique(engine.scene.labels.ravel()[sorted(stock)]):
                if int(label) not in engine.by_label or engine.by_label[int(label)]['material'] != 'bone':
                    raise ValueError('OPERATIVE_EXPOSURE_INVALID_BONE_CORRIDOR')
            distance = cKDTree(engine.scene.points(sorted(ring))).query(
                engine.scene.points(sorted(corridor))
            )[0]
            # A thick, curved skull can reach below a thin flap edge; such a
            # scene declares how far from the ring its cutter trough extends.
            reach = declaration.get('bladeCorridorReachMm', 2.55)
            if type(reach) not in (int, float) or not 0 < reach <= 5.0 or distance.max() > reach:
                raise ValueError('OPERATIVE_EXPOSURE_OFF_PATH_BONE_CORRIDOR')
        edges = declaration['seamEdges'] + declaration['hingeEdges']
        if prepared and len({tuple(edge) for edge in edges}) != len(edges):
            raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: duplicate {name} attachments')
        for left, right in edges:
            if (
                left not in owned
                or right in owned
                or not 0 <= right < engine.scene.labels.size
                or not engine.scene.labels.flat[right]
            ):
                raise ValueError('OPERATIVE_EXPOSURE_INVALID_ATTACHMENT')
            if prepared and engine.by_label[int(engine.scene.labels.flat[right])]['material'] != expected:
                raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: {name} attachment joins incompatible material')
            if (
                sum(
                    abs(a - b)
                    for a, b in zip(
                        np.unravel_index(left, engine.scene.shape),
                        np.unravel_index(right, engine.scene.shape),
                    )
                )
                != 1
            ):
                raise ValueError('OPERATIVE_EXPOSURE_NONLOCAL_ATTACHMENT')
        bodies[name] = {
            'status': 'attached',
            'angleRad': 0.0,
            'translationMm': [0.0, 0.0, 0.0],
            'quaternion': [0.0, 0.0, 0.0, 1.0],
            'heldBy': None,
            'closedAnchors': [],
            'cut': [],
            'grip': None,
            'momentNmm': 0.0,
        }
    if prepared:
        _initialize_prepared(engine)
        return
    engine.state[PROPERTY] = {'bodies': bodies, 'objects': []}


def _body(engine, name):
    return engine.state[PROPERTY]['bodies'][name]


def _source(engine, name):
    return engine.scene.properties[PROPERTY]['bodies'][name]


def _held(engine, key):
    return next((name for name in BODIES if _body(engine, name)['heldBy'] == key), None)


def holding(engine, key):
    return _held(engine, key) is not None or _portable(engine, key) is not None


def held_cells(engine, key):
    name = _held(engine, key)
    return set(_body(engine, name)['grip']['jawNeighborhood']) if name else set()


def _shape(engine, name):
    source = _source(engine, name)
    cache = getattr(engine.scene, '_operative_contact_geometry', None)
    if cache is None:
        cache = engine.scene._operative_contact_geometry = {}
    if name not in cache:
        edges = np.asarray(source['seamEdges'], dtype=int)
        lookup = {}
        for k, (i, j) in enumerate(edges):
            lookup.setdefault(int(i), []).append(k)
            lookup.setdefault(int(j), []).append(k)
        cache[name] = (set(source['cells']), lookup)
    return cache[name]


def permits_contact(engine, key, op, source_ids):
    tool = engine.state['slots'][key]['instrument']
    names = {
        'membrane_forceps': ('scalp', 'dura'),
        'raney_clip_applier': ('scalp', 'dura'),
        'needle_driver': ('scalp', 'dura'),
        'fixation_driver': ('bone',),
        'bone_flap_holder': ('bone',),
        'scalpel': ('scalp',),
        'dural_scissors': ('dura',),
    }
    result = set()
    if tool == 'scalpel' and op in ('apply', 'move'):
        bound = engine.scene.properties.get('gliomaMaterialsV1', {}).get('scalpSeamCell')
        if bound is not None:
            cfg = _source(engine, 'scalp')
            seam = _shape(engine, 'scalp')[1]
            local_edges = (cfg['seamEdges'][i] for i in seam.get(bound, ()))
            if any(source_ids.intersection(edge) for edge in local_edges):
                graph = engine.scene.properties.get('vascularGraphV1', {})
                face = next((e['sourceFace'] for e in graph.get('edges', []) if e['id'] == 'scalp'), ())
                result.update(source_ids.intersection(face))
    if tool == 'raney_clip_applier':
        stump = engine.state.get('vascularGraphV1', {}).get('ports', {}).get('vascular:scalp:0', {})
        if stump.get('cell') in source_ids:
            result.add(stump['cell'])
    for name in names.get(tool, ()):
        owned, seam = _shape(engine, name)
        result.update(i for i in source_ids if i in owned or i in seam)
    return result


def _available(engine, name, kind):
    return next(
        (
            o
            for o in engine.state[PROPERTY]['objects']
            if o['body'] == name and o['kind'] == kind and o['status'] not in ('retrieved', 'carried')
        ),
        None,
    )


def _outstanding(engine, kind):
    return any(o['kind'] == kind and o['status'] != 'retrieved' for o in engine.state[PROPERTY]['objects'])


def free_operation(engine):
    """``exposureGateRevision: 1`` (opt-in, recorded in the state by a configure action): the exposure's procedural
    gates are lifted and its physical ones kept. A cutting tool works where it physically meets its material, not only
    after an authored stage or at an authored port; a reflected sheet needs no stay; no closure order and no closed-
    access depth rule apply (intact bone, scalp and dura stop a tool by collision and material compatibility). Each
    tool's effect law, collision, carried-body law, injury booking and the blunt-contact law are unchanged."""
    return engine.state.get('exposureGateRevision') == 1


def _access(engine):
    return (
        _body(engine, 'scalp')['angleRad'] >= math.pi / 2
        and _body(engine, 'dura')['angleRad'] >= math.pi / 2
        and _body(engine, 'bone')['status'] == 'parked'
    )


def _event(kind, name, **data):
    return {'kind': kind, 'body': name, **data}


def _incise(engine, name, contacts, key, p, q):
    body = _body(engine, name)
    if body['status'] != 'attached' or not contacts:
        return []
    if name == 'dura' and _body(engine, 'bone')['status'] != 'parked' and not free_operation(engine):
        raise ValueError('OPERATIVE_DURA_COVERED')
    source = _source(engine, name)
    _, lookup = _shape(engine, name)
    new = {index for cell in contacts for index in lookup.get(cell, ())} - set(body['cut'])
    if new:
        from .surgical_tool_profiles import profile_segments

        params = engine.parameters(engine.state['slots'][key])
        if name == 'dura' and params['jawOpeningMm'] > 0.5:
            return []
        candidates = sorted(new)
        endpoints = np.array([source['seamEdges'][i] for i in candidates])
        orientation = Rotation.from_quat(q)
        coordinates = (engine.scene.points(endpoints.ravel()) - p) @ orientation.as_matrix()
        pairs = coordinates.reshape(-1, 2, 3)
        side = pairs[:, :, 1]
        spans = (side.min(1) <= 1e-8) & (side.max(1) >= -1e-8) & (np.ptp(side, axis=1) > 1e-8)
        ends = pairs[spans]
        if not len(ends):
            return []
        t = -ends[:, 0, 1] / (ends[:, 1, 1] - ends[:, 0, 1])
        crossing = ends[:, 0] + t[:, None] * (ends[:, 1] - ends[:, 0])
        cuts = np.zeros(len(ends), dtype=bool)
        for a, b, radius, role, form in profile_segments(
            params['operativeToolProfileV1'], params['jawOpeningMm']
        ):
            if role == 'working' and form != 'blunt-toe':
                cuts |= _distance(crossing, np.asarray(a), np.asarray(b)) <= radius
        new = set(np.array(candidates)[spans][cuts].tolist())
    if not new:
        return []
    from .surgical_effects import _record_edges

    _record_edges(engine, 'cutEdges', [tuple(sorted(source['seamEdges'][i])) for i in sorted(new)])
    body['cut'] = sorted(set(body['cut']) | new)
    if len(body['cut']) == len(source['seamEdges']):
        body['status'] = 'incised'
    return [
        _event(
            'exposure_seam_cut',
            name,
            cutEdges=len(new),
            remainingEdges=len(source['seamEdges']) - len(body['cut']),
        )
    ]


def _cut_bone(engine, tool, contacts, dt, params):
    if not contacts:
        return []
    source = _source(engine, 'bone')
    free = free_operation(engine)
    if _body(engine, 'scalp')['angleRad'] < math.pi / 2 and not free:
        raise ValueError('OPERATIVE_SKULL_COVERED')
    port = set(source['portCells'])
    kerf = set(source.get('bladeCorridorCells', source['kerfCells']))
    removed = set(engine.state['removed'])
    if free:
        # Any bone the burr or the side cutter meets; the cutter extends a trough only from bone already removed.
        bone = {cell for cell in contacts if engine.by_label[int(engine.scene.labels.flat[cell])]['material'] == 'bone'}
        work = bone - removed
        if tool == 'craniotome':
            if min(params['rpm'], params['forceN'], params['duty']) <= 0:
                raise ValueError('OPERATIVE_KERF_DRIVE_REQUIRED')
            opened = [cell for cell in removed
                      if engine.by_label[int(engine.scene.labels.flat[cell])]['material'] == 'bone']
            if work and opened:
                candidates = sorted(work)
                ijk = np.array(np.unravel_index(candidates, engine.scene.shape)).T
                prior = np.array(np.unravel_index(opened, engine.scene.shape)).T
                near = np.max(abs(ijk[:, None, :] - prior[None, :, :]), axis=2).min(axis=1) <= 1
                work = set(np.array(candidates)[near].tolist())
            elif work:
                raise ValueError('OPERATIVE_PILOT_REQUIRED')
        if not work:
            return []
    elif tool == 'cranial_drill':
        work = contacts & port
    else:
        if min(params['rpm'], params['forceN'], params['duty']) <= 0:
            raise ValueError('OPERATIVE_KERF_DRIVE_REQUIRED')
        # Only start in the true perforation, then extend a locally connected trough.
        columns = getattr(engine.scene, '_operative_port_columns', None)
        if columns is None:
            axis = np.asarray(source['outward'])
            port_ids = np.asarray(sorted(port))
            xyz = engine.scene.points(port_ids)
            lateral = np.round(xyz - np.outer(xyz @ axis, axis), 6)
            columns = [
                set(port_ids[np.all(lateral == point, axis=1)].tolist())
                for point in np.unique(lateral, axis=0)
            ]
            engine.scene._operative_port_columns = columns
        if not any(column <= removed for column in columns):
            raise ValueError('OPERATIVE_PILOT_REQUIRED')
        work = contacts & kerf
        if work:
            cut = removed & (port | kerf)
            candidates = sorted(work)
            ijk = np.array(np.unravel_index(candidates, engine.scene.shape)).T
            prior = np.array(np.unravel_index(list(cut), engine.scene.shape)).T
            near = np.max(abs(ijk[:, None, :] - prior[None, :, :]), axis=2).min(axis=1) <= 1
            work = set(np.array(candidates)[near].tolist())
    if not work:
        if contacts & (set(source['cells']) | kerf | port):
            return []
        raise ValueError('OPERATIVE_BONE_OUTSIDE_AUTHORED_CUT')
    from .surgical_drilling_v2 import apply

    events, _, _ = apply(engine, sorted(work), dt, params, cool=False)
    body = _body(engine, 'bone')
    now = set(engine.state['removed'])
    if now != removed:
        body['cut'] = [i for i, (_, right) in enumerate(source['seamEdges']) if right in now]
        if body['status'] in ('attached', 'free') and len(body['cut']) == len(source['seamEdges']):
            body['status'] = 'free'
            events.append(_event('exposure_bone_freed', 'bone', kerfCells=len(kerf)))
    return events


def _grasp(engine, key, name, p, q, contacts):
    cfg = _source(engine, name)
    body = _body(engine, name)
    grip = source_position(engine, name, cfg['gripCell'])
    ids, _, lookup, *_ = rest(engine, name)
    xyz = centers(engine, name)
    local = [i for i in contacts if i in lookup and np.linalg.norm(xyz[lookup[i]] - grip) <= 2.5]
    if not local:
        return []
    purchase = bone_holder.jaw_contacts(engine, key, body, p, q, local) if name == 'bone' and bone_holder.enabled(engine) else None
    if purchase is not None:
        if not purchase:
            return []
        local = sorted({cell for jaw in purchase for cell in jaw})
    if body['heldBy']:
        raise ValueError('OPERATIVE_BODY_ALREADY_HELD')
    if set(cfg['cells']) & getattr(engine, '_protected_ids', set()):
        raise ValueError('PROTECTED_STRUCTURE: grasp displaces protected exposure body')
    if body['closedAnchors']:
        raise ValueError('OPERATIVE_BODY_HAS_CLOSURE_ANCHORS')
    if body['status'] not in ('incised', 'supported', 'free', 'parked', 'seated'):
        raise ValueError('OPERATIVE_BODY_STILL_ATTACHED')
    if free_operation(engine):   # no closure order
        pass
    elif name == 'scalp' and body['status'] == 'supported' and _body(engine, 'bone')['status'] != 'fixed':
        raise ValueError('OPERATIVE_REPLACE_BONE_BEFORE_SCALP')
    if name == 'bone' and body['status'] == 'parked' and _body(engine, 'dura')['status'] != 'closed':
        raise ValueError('OPERATIVE_CLOSE_DURA_BEFORE_REPLACEMENT')
    if name == 'dura' and body['status'] == 'supported' and _outstanding(engine, 'cottonoid'):
        raise ValueError('OPERATIVE_REMOVE_COUNTED_COTTONOID')
    # A fixed jaw keeps contacting a small changing neighborhood as the sheet
    # rolls across the voxel raster. Never exempt a shaft, the rest of the flap,
    # retained neighbors or any source beyond the physical distal jaw length.
    neighborhood = ids[np.linalg.norm(xyz - grip, axis=1) <= 3.25].tolist()
    body['grip'] = {
        'cells': sorted(local),
        'jawNeighborhood': neighborhood,
        'toolPosition': p.tolist(),
        'toolQuaternion': q.tolist(),
        'startQuaternion': body['quaternion'][:],
        'startTranslationMm': body['translationMm'][:],
        'offset': (p - grip).tolist(),
    }
    body['heldBy'] = key
    body['status'] = 'held'
    contact = {'jawSourceCells': purchase, 'contactBasis': 'opposed-stock-cups-across-owned-bone'} if purchase else {}
    return [_event('exposure_body_grasped', name, sourceCells=sorted(local), slot=key, **contact)]


def _distance(xyz, a, b):
    d = np.asarray(b) - a
    length = float(d @ d)
    t = np.clip((xyz - a) @ d / length, 0, 1) if length > 1e-12 else np.zeros(len(xyz))
    return np.linalg.norm(xyz - np.asarray(a) - t[:, None] * d, axis=1)


def _surface_normal(engine, name, cell, state=None):
    body = state if state is not None else _body(engine, name)
    _, _, lookup, axis, normal, forward, _, _, s, _, _, hinge_band = rest(engine, name)
    if name == 'bone':
        return Rotation.from_quat(body['quaternion']).apply(normal)
    length = _source(engine, name)['bendLengthMm']
    theta = body['angleRad'] * np.clip((s[lookup[cell]] - hinge_band) / length, 0, 1)
    return np.cos(theta) * normal - np.sin(theta) * forward


def _object_position(engine, o, state=None):
    if 'fieldDressingRevision' in o:
        from .surgical_field_dressing import position
        return position(engine, o)
    if o['kind'] == 'raney-clip' and o['status'] == 'placed':
        from .surgical_operative_clip import rest as clip_rest

        return clip_rest(engine, o)[0]
    if o.get('body') == 'field' and 'sourceCell' in o and o['status'] not in ('carried', 'retrieved'):
        cell = o['sourceCell']
        shift = engine.state.get('deformation', {}).get(str(cell), [0.0, 0.0, 0.0])
        return engine.scene.points([cell])[0] + shift
    if (
        'sourceCell' in o
        and o['status'] not in ('carried', 'retrieved')
        and o['sourceCell'] in _shape(engine, o['body'])[0]
    ):
        point = source_position(engine, o['body'], o['sourceCell'], state)
        if 'surfaceOffsetMm' in o:
            point = point + _surface_normal(engine, o['body'], o['sourceCell'], state) * o['surfaceOffsetMm']
        return point
    return np.asarray(o['positionMm'])


def _object_envelope(engine, obj):
    point = _object_position(engine, obj)
    if obj.get('endpointsMm'):
        a, b = obj['endpointsMm']
        return np.asarray(a), np.asarray(b), obj['radiusMm'], 'fixture'
    return point, point, obj['radiusMm'], 'fixture'


def object_envelopes(engine, obj):
    if obj.get('fieldDressingRevision') == 3:
        return []  # A conforming lining follows the wall; it adds no rigid obstacle.
    if obj.get('fieldDressingRevision') == 2:
        from .surgical_topical_sheet import parts
        # Compatibility cover for whole-body guards. Surgical-tool contact and
        # field observation use the finite boxes directly.
        return [(center-axes[:,0]*half[0], center+axes[:,0]*half[0],
                 float(np.hypot(half[1],half[2])), 'fixture')
                for center,axes,half in parts(engine,obj)]
    if obj['kind'] == 'raney-clip':
        from .surgical_operative_clip import segments

        return segments(engine, obj)
    return [_object_envelope(engine, obj)]


def _check_carried_sample(engine, name, pos, occ, owned, bone_rest):
    """The carried-body law's test of one sample of a moving body against the grid and the material it may not
    enter (any material it does not own)."""
    if bone_rest is not None:
        bone_rest.check_body(engine, name, pos)
    ijk = np.rint(pos @ engine.scene.inverse[:3, :3].T + engine.scene.inverse[:3, 3]).astype(int)
    if np.any(ijk < 0) or np.any(ijk >= engine.scene.shape):
        raise ValueError('OPERATIVE_CARRIED_BODY_OUTSIDE_GRID')
    targets = np.ravel_multi_index(ijk.T, engine.scene.shape)
    blocked = set(occ.material_ids(targets)) - owned
    if blocked:
        raise ValueError('OPERATIVE_CARRIED_BODY_COLLISION')


def fold_sweep_refusal(engine, name, end_rad, *, start_rad=0.):
    """Authoring check of a sheet's whole fold: the first refusal of the carried-body law's sample test (grid,
    material, bone rest) from ``start_rad`` to ``end_rad`` about the authored hinge, sampled as a carry samples it,
    as ``(reason, angleRad)``; ``None`` when the whole sweep is admitted. No hand or object takes part: this is the
    sheet against the anatomy, the test a carry applies before any tool envelope. Read-only."""
    body = engine.state[PROPERTY]['bodies'][name]
    previous = dict(body, angleRad=float(start_rad))
    a = centers(engine, name, previous)
    step = float(np.min(engine.scene.spacing)) * 0.32
    extent = np.linalg.norm(a - rest(engine, name)[6], axis=1).max()
    count = max(1, math.ceil(extent * abs(end_rad - start_rad) / step))
    owned, _ = _shape(engine, name)
    occ = engine.occupancy()
    bone_rest = None
    if hasattr(engine, '_bone_rest'):
        from . import surgical_bone_rest as bone_rest
    for t in range(1, count + 1):
        angle = start_rad + t / count * (end_rad - start_rad)
        try:
            _check_carried_sample(engine, name, centers(engine, name, dict(previous, angleRad=angle)), occ, owned,
                                  bone_rest)
        except ValueError as error:
            return str(error), float(angle)
    return None


def _clear_body(engine, name, key, previous, proposed, p, q):
    a = centers(engine, name, previous)
    b = centers(engine, name, proposed)
    step = float(np.min(engine.scene.spacing)) * 0.32
    slot = engine.state['slots'][key]
    start_tip = np.asarray(slot['position'])
    tool_rotation = Rotation.from_quat(q) * Rotation.from_quat(slot['quaternion']).inv()
    if name == 'bone':
        extent = np.linalg.norm(a - start_tip, axis=1).max()
        travel = np.linalg.norm(p - start_tip) + extent * tool_rotation.magnitude()
    else:
        extent = np.linalg.norm(a - rest(engine, name)[6], axis=1).max()
        travel = extent * abs(proposed['angleRad'] - previous['angleRad'])
    count = max(1, math.ceil(travel / step))
    owned, _ = _shape(engine, name)
    if getattr(engine, '_protected_ids', None):
        from .surgical_rl_protection import cell_radius

        clearance_radius = cell_radius(engine.scene.affine)
        protected = engine._positions()
    previous_sample = a
    occ = engine.occupancy()
    other_tools = []
    own_working = []
    neighborhood = held_cells(engine, key)
    beyond_grip = ~np.isin(rest(engine, name)[0], list(neighborhood))
    for hand, slot in engine.state['slots'].items():
        tool = engine.tools[slot['instrument']]
        parts = (
            swept_envelopes(
                tool, engine._sweep_parameters(hand, slot), slot, {'position': p, 'quaternion': q}
            )
            if hand == key
            else envelopes(tool, engine.parameters(slot), slot['position'], slot['quaternion'])
        )
        for x, y, r, part in parts:
            if hand != key or part == 'shaft':
                other_tools.append((x, y, r, hand))
            else:
                own_working.append((x, y, r))
    objects = [
        part
        for o in engine.state[PROPERTY]['objects']
        if o['status'] != 'retrieved'
        and (o['status'] == 'carried' or o['body'] != name or o.get('sourceCell') not in owned)
        for part in object_envelopes(engine, o)
    ]
    bone_rest = None
    if hasattr(engine, '_bone_rest'):
        from . import surgical_bone_rest as bone_rest
    for t in range(1, count + 1):
        fraction = t / count
        if t == count:
            pos = b
        elif name == 'bone':
            partial = Rotation.from_rotvec(tool_rotation.as_rotvec() * fraction)
            pos = start_tip + fraction * (p - start_tip) + partial.apply(a - start_tip)
        else:
            angle = previous['angleRad'] + fraction * (proposed['angleRad'] - previous['angleRad'])
            pos = centers(engine, name, dict(previous, angleRad=angle))
        if getattr(engine, '_protected_ids', None):
            for start, end in zip(previous_sample, pos):
                if len(engine.protection.capsule_hits(start, end, clearance_radius, positions=protected)):
                    raise ValueError('PROTECTED_STRUCTURE: carried exposure body enters declared clearance')
        previous_sample = pos
        _check_carried_sample(engine, name, pos, occ, owned, bone_rest)
        for x, y, r in own_working:
            if np.any(_distance(pos[beyond_grip], x, y) < r + 0.3):
                raise ValueError('OPERATIVE_CARRIED_BODY_OTHER_JAW_CONTACT')
        for x, y, r, hand in other_tools:
            if np.any(_distance(pos, x, y) < r + 0.3):
                raise ValueError('OPERATIVE_CARRIED_BODY_TOOL_COLLISION:' + hand)
        for x, y, r, _ in objects:
            if np.any(_distance(pos, x, y) < r + 0.25):
                raise ValueError('OPERATIVE_CARRIED_BODY_OBJECT_COLLISION')


def _carry(engine, key, name, p, q, dt):
    body = _body(engine, name)
    grip = body['grip']
    cfg = _source(engine, name)
    oldpose = engine.state['slots'][key]
    check_purchase = name == 'bone' and bone_holder.enabled(engine)
    if np.allclose(p, oldpose['position'], rtol=0, atol=1e-10) and np.allclose(
        q, oldpose['quaternion'], rtol=0, atol=1e-10
    ):
        if check_purchase and not bone_holder.jaw_contacts(engine, key, body, p, q, grip['cells']):
            raise ValueError('BONE_FLAP_HOLDER_PURCHASE_LOST')
        if name != 'bone':
            body['momentNmm'] = (
                engine.scene.properties[PROPERTY]['materials'][name]['bendingStiffnessNmmPerRad']
                * body['angleRad']
            )
        return []
    proposed = body.copy()
    if name == 'bone':
        relative = Rotation.from_quat(q) * Rotation.from_quat(grip['toolQuaternion']).inv()
        old_center = np.asarray(cfg['restCenterMm']) + grip['startTranslationMm']
        new_center = p + relative.apply(old_center - grip['toolPosition'])
        proposed['translationMm'] = (new_center - cfg['restCenterMm']).tolist()
        proposed['quaternion'] = (relative * Rotation.from_quat(grip['startQuaternion'])).as_quat().tolist()
    else:
        angle = solve_angle(engine, name, p - grip['offset'])
        if abs(angle - body['angleRad']) < 1e-9:
            return []
        if _available(engine, name, 'retaining-stay') and abs(angle - body['angleRad']) > 1e-4:
            raise ValueError('OPERATIVE_REMOVE_STAY_WHILE_HELD')
        props = engine.scene.properties[PROPERTY]['materials'][name]
        moment = props['bendingStiffnessNmmPerRad'] * angle + props['torsionalDampingNmmsPerRad'] * (
            angle - body['angleRad']
        ) / max(dt, 1e-8)
        force = float(engine.parameters(oldpose)['forceN'])
        lever = max(
            1.0, np.linalg.norm(source_position(engine, name, cfg['gripCell']) - cfg['hingeOriginMm'])
        )
        if abs(moment) > force * lever:
            raise ValueError('OPERATIVE_REFLECTION_TRACTION_LIMIT')
        proposed.update(angleRad=angle, momentNmm=moment)
    witness = centers(engine, name, proposed, [rest(engine, name)[2][i] for i in grip['cells']])
    from .surgical_rl_protection import cell_radius

    tolerance = cell_radius(engine.scene.affine)
    working = envelopes(engine.tools[oldpose['instrument']], engine.parameters(oldpose), p, q)
    if not any(
        np.any(_distance(witness, a, b) <= r + tolerance) for a, b, r, part in working if part != 'shaft'
    ):
        raise ValueError('OPERATIVE_REGISTERED_GRIP_CONTACT_LOST')
    if check_purchase and not bone_holder.jaw_contacts(engine, key, proposed, p, q, grip['cells']):
        raise ValueError('BONE_FLAP_HOLDER_PURCHASE_LOST')
    _clear_body(engine, name, key, body, proposed, p, q)
    body.update(proposed)
    return []


def release(engine, key):
    obj = _portable(engine, key)
    if obj:
        from .surgical_exterior import plane

        point, normal = plane(engine.scene)
        if any(
            min((a - point) @ normal, (b - point) @ normal) < radius
            for a, b, radius, _ in object_envelopes(engine, obj)
        ):
            raise ValueError('OPERATIVE_RETRIEVAL_REQUIRES_EXTERIOR')
        obj.update(status='retrieved', heldBy=None)
        obj.pop('offset', None)
        return [_event('exposure_object_retrieved', obj['body'], objectId=obj['id'])]
    name = _held(engine, key)
    if not name:
        return None
    body = _body(engine, name)
    cfg = _source(engine, name)
    if name == 'bone':
        center = np.asarray(cfg['restCenterMm']) + body['translationMm']
        if (
            np.linalg.norm(center - cfg['parkCenterMm']) <= 1.2
            and Rotation.from_quat(body['quaternion']).magnitude() <= 0.12
        ):
            if hasattr(engine, '_bone_rest'):
                from .surgical_bone_rest import supported

                if not supported(engine):
                    raise ValueError('OPERATIVE_BONE_NEEDS_PHYSICAL_REST_CONTACT')
            status = 'parked'
        elif (
            np.linalg.norm(body['translationMm']) <= 0.6
            and Rotation.from_quat(body['quaternion']).magnitude() <= 0.035
        ):
            status = 'seated'
        else:
            raise ValueError('OPERATIVE_BONE_NEEDS_SUPPORTED_SEAT_OR_PARK')
    elif body['angleRad'] <= 0.035:
        status = 'seated'
    elif free_operation(engine) and not _available(engine, name, 'retaining-stay'):
        # No stay required: turned past upright the sheet rests over its base where it is put; short of upright it
        # falls back onto its bed through the space it came through (the carry's sweep test).
        stiffness = engine.scene.properties[PROPERTY]['materials'][name]['bendingStiffnessNmmPerRad']
        if body['angleRad'] >= math.pi / 2:
            body['momentNmm'] = stiffness * body['angleRad']
            status = 'supported'
        else:
            refusal = fold_sweep_refusal(engine, name, 0., start_rad=body['angleRad'])
            if refusal is not None:
                raise ValueError(refusal[0])
            body.update(angleRad=0., momentNmm=0.)
            status = 'seated'
    elif stay := _available(engine, name, 'retaining-stay'):
        if np.linalg.norm(_object_position(engine, stay) - stay['fixedPositionMm']) > 0.1:
            raise ValueError('OPERATIVE_RETAINING_STAY_LOST_CONTACT')
        stiffness = engine.scene.properties[PROPERTY]['materials'][name]['bendingStiffnessNmmPerRad']
        body['momentNmm'] = stiffness * body['angleRad']
        stay['reactionMomentNmm'] = -body['momentNmm']
        status = 'supported'
    else:
        raise ValueError('OPERATIVE_REFLECTED_SHEET_REQUIRES_STAY')
    body.update(status=status, heldBy=None, grip=None)
    return [_event('exposure_body_released', name, status=status)]


def _portable(engine, key):
    return next((o for o in engine.state[PROPERTY]['objects'] if o.get('heldBy') == key), None)


HEMOSTAT_RADIUS_MM = .95  # Existing assumed-research field material geometry.


def _place_object(engine, name, kind, position, *, cell=None, intended=False):
    objects = engine.state[PROPERTY]['objects']
    item = {
        'id': f'{kind}-{len(objects)+1}',
        'body': name,
        'kind': kind,
        'positionMm': np.asarray(position).tolist(),
        'status': 'intended-retained' if intended else 'placed',
        'heldBy': None,
        'radiusMm': {
            'cottonoid': 1.45,
            'hemostat': HEMOSTAT_RADIUS_MM,
            'raney-clip': 0.58,
            'retaining-stay': 0.9,
            'bone-anchor': 0.20,
            'suture': 0.45,
        }[kind],
    }
    if cell is not None:
        item['sourceCell'] = int(cell)
        if kind in ('retaining-stay', 'suture', 'bone-anchor'):
            normal = np.asarray(_source(engine, name)['outward'])
            # A built-in float (the same IEEE value as the NumPy sum and the same canonical JSON bytes), so a
            # sequentially replayed state and one rebuilt from JSON hold the same Python type.
            item['surfaceOffsetMm'] = float(0.5 * np.abs(engine.scene.affine[:3, :3].T @ normal).sum())
            item['positionMm'] = _object_position(engine, item).tolist()
    if kind == 'retaining-stay':
        item['fixedPositionMm'] = item['positionMm'][:]
        item['reactionMomentNmm'] = 0.0
    objects.append(item)
    return [_event('exposure_object_placed', name, objectId=item['id'], objectKind=kind)]


def _pick(engine, key, tool, p, q):
    allowed = ('cottonoid',) if tool == 'dressing_forceps' else ('raney-clip', 'retaining-stay')
    slot = engine.state['slots'][key]
    working = [
        (a, b, r)
        for a, b, r, part in envelopes(engine.tools[tool], engine.parameters(slot), p, q)
        if part != 'shaft'
    ]
    for obj in engine.state[PROPERTY]['objects']:
        if obj['kind'] not in allowed or obj['status'] != 'placed':
            continue
        xyz = _object_position(engine, obj)
        if not any(_distance(xyz[None, :], a, b)[0] <= r + obj['radiusMm'] for a, b, r in working):
            continue
        if obj['kind'] == 'retaining-stay' and _body(engine, obj['body'])['heldBy'] is None:
            raise ValueError('OPERATIVE_REGRASP_BEFORE_STAY_REMOVAL')
        if obj['kind'] == 'raney-clip':
            if _body(engine, 'scalp')['angleRad'] < math.pi / 2:
                raise ValueError('OPERATIVE_SCALP_CLIP_NEEDS_OPEN_MARGIN')
            obj['pickupQuaternion'] = q.tolist()
            obj['carriedRotation'] = [0.0, 0.0, 0.0, 1.0]
        if obj['kind'] == 'retaining-stay':
            obj['reactionMomentNmm'] = 0.0
        obj.update(
            positionMm=xyz.tolist(),
            offset=Rotation.from_quat(q).inv().apply(xyz - p).tolist(),
            heldBy=key,
            status='carried',
        )
        return [_event('exposure_object_grasped', obj['body'], objectId=obj['id'])]
    return []


def _anchors(engine, tool, name, key, p, contacts):
    body = _body(engine, name)
    cfg = _source(engine, name)
    if tool == 'raney_clip_applier':
        if body['angleRad'] >= math.pi / 2 and body['heldBy'] and body['heldBy'] != key:
            cell = cfg['anchorCells'][0]
            if cell in contacts and not _available(engine, name, 'retaining-stay'):
                return _place_object(
                    engine, name, 'retaining-stay', source_position(engine, name, cell), cell=cell
                )
        elif (
            name == 'scalp'
            and body['status'] in ('attached', 'incised')
            and body['cut']
            and not _available(engine, name, 'raney-clip')
        ):
            stump = engine.state.get('vascularGraphV1', {}).get('ports', {}).get('vascular:scalp:0')
            if stump and stump['cell'] in contacts:
                cell = stump['cell']
                return _place_object(engine, name, 'raney-clip', engine.scene.points([cell])[0], cell=cell)
        return []
    if body['status'] != 'seated':
        return []
    if name == 'scalp' and _outstanding(engine, 'raney-clip'):
        raise ValueError('OPERATIVE_REMOVE_SCALP_CLIP_BEFORE_CLOSURE')
    for index, cell in enumerate(cfg['anchorCells']):
        if index in body['closedAnchors'] or cell not in contacts:
            continue
        # A closure fixture must bridge the actual incised mobile margin and
        # stationary material. At a bone kerf the first neighbor was eroded.
        seam = next((edge for edge in cfg['seamEdges'] if edge[0] == cell), None)
        if not seam:
            raise ValueError('OPERATIVE_CLOSURE_REQUIRES_SEAM')
        original, stationary = engine.scene.points(seam)
        direction = stationary - original
        if name == 'bone':
            for distance in (2.0, 3.0, 4.0):
                ijk = np.rint(
                    engine.scene.inverse[:3, :3] @ (original + direction * distance)
                    + engine.scene.inverse[:3, 3]
                ).astype(int)
                if np.any(ijk < 0) or np.any(ijk >= engine.scene.shape):
                    raise ValueError('OPERATIVE_FIXATION_REQUIRES_RETAINED_BONE')
                candidate = int(np.ravel_multi_index(ijk, engine.scene.shape))
                if (
                    candidate not in _shape(engine, name)[0]
                    and candidate not in engine.state['removed']
                    and engine.by_label.get(int(engine.scene.labels.flat[candidate]), {}).get('material')
                    == 'bone'
                ):
                    stationary = engine.scene.points([candidate])[0]
                    break
            else:
                raise ValueError('OPERATIVE_FIXATION_REQUIRES_RETAINED_BONE')
        mobile = source_position(engine, name, cell)
        if np.linalg.norm(mobile - original) > 0.8:
            raise ValueError('OPERATIVE_CLOSURE_MARGIN_GAP')
        body['closedAnchors'].append(index)
        if len(body['closedAnchors']) == len(cfg['anchorCells']):
            body['status'] = 'fixed' if name == 'bone' else 'closed'
        events = _place_object(
            engine, name, 'bone-anchor' if name == 'bone' else 'suture', mobile, cell=cell, intended=True
        )
        obj = engine.state[PROPERTY]['objects'][-1]
        offset = np.asarray(cfg['outward']) * obj['surfaceOffsetMm']
        obj['endpointsMm'] = [_object_position(engine, obj).tolist(), (stationary + offset).tolist()]
        obj['marginErrorMm'] = float(np.linalg.norm(mobile - original))
        return events
    return []


def _dress(engine, p, contacts):
    if not contacts:
        return []
    if not _access(engine):
        raise ValueError('OPERATIVE_INTRACRANIAL_ACCESS_CLOSED')
    cfg = engine.scene.properties[PROPERTY]
    ports = engine.state.get('vascularGraphV1', {}).get('ports', {})
    outlet = ports.get('vascular:biopsy-bed:0')
    if outlet and outlet['cell'] in contacts and not _available(engine, 'field', 'hemostat'):
        cell = outlet['cell']
        position = engine.scene.points([cell])[0] + engine.state.get('deformation', {}).get(
            str(cell), [0.0, 0.0, 0.0]
        )
        return _place_object(engine, 'field', 'hemostat', position, cell=cell, intended=True)
    for label, kind in [('cottonoidSiteMm', 'cottonoid'), ('hemostatSiteMm', 'hemostat')]:
        site = np.asarray(cfg[label])
        if np.linalg.norm(p - site) > cfg['siteRadiusMm'] or _available(engine, 'field', kind):
            continue
        ids = np.asarray(sorted(contacts), dtype=int)
        xyz = engine.scene.points(ids)
        if np.linalg.norm(xyz - site, axis=1).min() > cfg['siteRadiusMm']:
            continue
        return _place_object(engine, 'field', kind, site, intended=kind == 'hemostat')
    return []


def _tool_may_touch_object(engine, key, op, obj, p):
    tool = engine.state['slots'][key]['instrument']
    if obj.get('heldBy') == key:
        return True
    if tool == 'raney_clip_applier' and obj['kind'] in ('retaining-stay', 'raney-clip'):
        return op in ('apply', 'grasp', 'release', 'deactivate', 'inspect', 'withdraw')
    if tool == 'dressing_forceps' and obj['kind'] in ('cottonoid', 'hemostat'):
        return op in ('apply', 'grasp', 'withdraw', 'release', 'deactivate', 'inspect')
    if tool in ('needle_driver', 'fixation_driver') and obj['kind'] in ('suture', 'bone-anchor'):
        return op in ('apply', 'deactivate', 'release', 'withdraw', 'inspect')
    if tool == 'membrane_forceps' and obj['kind'] == 'raney-clip' and obj['body'] in ('scalp', 'dura'):
        name = obj['body']
        grip = source_position(engine, name, _source(engine, name)['gripCell'])
        return np.linalg.norm(p - grip) < 4.0 and (
            op in ('grasp', 'release', 'deactivate', 'withdraw', 'inspect') or _held(engine, key) == name
        )
    return False


def _guard_side_cutter_feed(engine, slot, p, q):
    """A rotating tooth can work at its edge; its core requires cleared stock.

    Contact pressure and finite energy are applied at the current reachable
    rim. On a fast stroke the operator can dwell there, then retry the feed.
    """
    oldp = np.asarray(slot['position'])
    oldq = np.asarray(slot['quaternion'])
    if (
        np.linalg.norm(oldp - p) < 1e-10
        and (Rotation.from_quat(q) * Rotation.from_quat(oldq).inv()).magnitude() < 1e-10
    ):
        return
    from .surgical_tool_profiles import profile_segments

    params = engine.parameters(slot)
    a, b = next(
        (a, b)
        for a, b, _, role, form in profile_segments(params['operativeToolProfileV1'], params['jawOpeningMm'])
        if role == 'working' and form == 'side-cutter'
    )
    endpoints = np.asarray([a, b])
    previous = Rotation.from_quat(oldq).apply(endpoints) + oldp
    current = Rotation.from_quat(q).apply(endpoints) + p
    covers = engine.touched_many(((current[0], current[1], 0.0), (previous[0], previous[1], 0.0)))
    entered = set(covers[0]) - set(covers[1])
    for cell in entered:
        if engine.by_label[int(engine.scene.labels.flat[cell])]['material'] == 'bone':
            raise ValueError('OPERATIVE_KERF_FEED_REQUIRES_CUTTING_DWELL')


def closed_access_depth(engine, p):
    """The closed-access depth test: below the dural plane, inside the craniotomy footprint, before access is open.

    On a curved head the scalp beyond the craniotomy lies below the dural plane. A scene may bound the depth test to
    the footprint of the craniotomy (``accessDepthFootprintMm``), where intact bone is the only barrier. The footprint
    is centred on the dura's rest centre; ``accessFootprintRevision: 1`` (opt-in) centres it on the declared planned
    craniotomy axis (``accessFootprintCenterMm`` along the dural outward), with the same radius and depth rule.
    """
    dura = _source(engine, 'dura')
    outward = np.asarray(dura['outward'])
    offset = p - dura['restCenterMm']
    depth = offset @ outward
    if depth < -0.5 and not _access(engine) and not free_operation(engine):
        config = engine.scene.properties[PROPERTY]
        footprint = config.get('accessDepthFootprintMm')
        if footprint is not None and config.get(ACCESS_FOOTPRINT_REVISION) == 1:
            offset = p - np.asarray(config['accessFootprintCenterMm'], dtype=float)
            depth = offset @ outward
        if footprint is None or np.linalg.norm(offset - depth * outward) <= footprint:
            raise ValueError('OPERATIVE_INTRACRANIAL_ACCESS_CLOSED')


def check_motion(engine, key, op, p, q):
    p = np.asarray(p)
    slot = engine.state['slots'][key]
    tool = slot['instrument']
    if tool == 'dressing_forceps' and key == getattr(engine, '_field_dressing_hand', None):
        from .surgical_field_dressing import check_loaded_step
        check_loaded_step(engine, key, p)
    if tool == 'craniotome' and (op == 'apply' or op == 'move' and slot['active']):
        _guard_side_cutter_feed(engine, slot, p, q)
    if tool in (
        'cusa',
        'cortical_probe',
        'brain_retractor',
        'bipolar_forceps',
        'frazier_suction',
        'irrigation',
        'tumor_forceps',
        'micro_scissors',
        'subcortical_probe',
        'dissector',
        'scalpel',
    ):
        closed_access_depth(engine, p)
    objs = [o for o in engine.state[PROPERTY]['objects'] if o['status'] != 'retrieved']
    if not objs:
        return
    end = {'position': p, 'quaternion': q}
    swept = swept_envelopes(engine.tools[tool], engine._sweep_parameters(key, slot), slot, end)
    for obj in objs:
        if obj.get('fieldDressingRevision') == 2:
            from .surgical_topical_sheet import parts, tool_boxes_clear
            if key != getattr(engine,'_field_sheet_hand',None) and not tool_boxes_clear(swept,parts(engine,obj)):
                raise ValueError('OPERATIVE_PLACED_OBJECT_COLLISION:hemostat')
            continue
        obstacles = object_envelopes(engine, obj)
        allowed = _tool_may_touch_object(engine, key, op, obj, p)
        for a, b, r, part in swept:
            if part != 'shaft' and allowed:
                continue
            if pair_conflict([(a, b, r, part)], obstacles):
                raise ValueError('OPERATIVE_PLACED_OBJECT_COLLISION:' + obj['kind'])


def interact(engine, key, op, p, q, active, dt, cells):
    tool = engine.state['slots'][key]['instrument']
    p = np.asarray(p, dtype=float)
    q = np.asarray(q, dtype=float)
    if tool=='dressing_forceps' and key==getattr(engine,'_field_sheet_hand',None):
        return []  # The versioned action owns the single sheet transfer.
    carried = _portable(engine, key)
    name = _held(engine, key)
    if (carried or name) and engine.parameters(engine.state['slots'][key])['jawOpeningMm'] > 0.5:
        raise ValueError('OPERATIVE_SUPPORT_OR_RETRIEVE_BEFORE_OPENING_JAWS')
    if carried:
        old = np.asarray(carried['positionMm'])
        new = p + Rotation.from_quat(q).apply(carried['offset'])
        clip_rotation = None
        if carried['kind'] == 'raney-clip':
            clip_rotation = (
                (Rotation.from_quat(q) * Rotation.from_quat(carried['pickupQuaternion']).inv())
                .as_quat()
                .tolist()
            )
        if (
            np.linalg.norm(new - old) > 1e-8
            or clip_rotation is not None
            and not np.allclose(clip_rotation, carried['carriedRotation'], rtol=0, atol=1e-10)
        ):
            if clip_rotation is not None:
                from .surgical_operative_clip import check_retrieval_sweep, segments

                cargo_sweep = check_retrieval_sweep(
                    engine, segments(engine, carried), segments(engine, carried, new, clip_rotation)
                )
            else:
                blocked = set(engine.touched(old, new, carried['radiusMm'])) - set(
                    engine.touched(old, old, carried['radiusMm'])
                )
                if blocked:
                    raise ValueError('OPERATIVE_CARRIED_OBJECT_COLLISION')
                cargo_sweep = [(old, new, carried['radiusMm'], 'fixture')]
            if getattr(engine, '_protected_ids', None) and any(
                len(engine.protection.capsule_hits(a, b, r, positions=engine._positions()))
                for a, b, r, _ in cargo_sweep
            ):
                raise ValueError('PROTECTED_STRUCTURE: carried material enters declared clearance')
            if hasattr(engine, '_bone_rest'):
                from .surgical_bone_rest import check_tool

                check_tool(engine, cargo_sweep)
            for hand, slot in engine.state['slots'].items():
                handle = engine.tools[slot['instrument']]
                params = engine.parameters(slot)
                if hand == key:
                    full = swept_envelopes(
                        handle, engine._sweep_parameters(hand, slot), slot, {'position': p, 'quaternion': q}
                    )
                    parts = [part for part in full if part[3] == 'shaft']
                else:
                    parts = envelopes(handle, params, slot['position'], slot['quaternion'])
                if pair_conflict(cargo_sweep, parts):
                    raise ValueError('OPERATIVE_CARRIED_OBJECT_TOOL_COLLISION')
            other = [
                part
                for o in engine.state[PROPERTY]['objects']
                if o is not carried and o['status'] != 'retrieved'
                for part in object_envelopes(engine, o)
            ]
            if pair_conflict(cargo_sweep, other):
                raise ValueError('OPERATIVE_CARRIED_OBJECT_FIXTURE_COLLISION')
        if clip_rotation is not None:
            carried['carriedRotation'] = clip_rotation
        carried['positionMm'] = new.tolist()
        return []
    if name:
        return _carry(engine, key, name, p, q, dt)
    owned_tools = (
        'cranial_drill',
        'craniotome',
        'dural_scissors',
        'membrane_forceps',
        'bone_flap_holder',
        'raney_clip_applier',
        'dressing_forceps',
        'fixation_driver',
        'needle_driver',
    )
    if not active:
        return [] if tool in owned_tools else None
    contacts = set(cells)
    intracranial = (
        'cusa',
        'tumor_forceps',
        'brain_retractor',
        'micro_scissors',
        'dissector',
        'cortical_probe',
        'subcortical_probe',
    )
    if contacts and tool in intracranial:
        layers = getattr(engine.scene, '_operative_layer_labels', None)
        if layers is None:
            source = engine.scene.properties[PROPERTY]['bodies']
            layers = {
                int(label)
                for name in BODIES
                for label in np.unique(engine.scene.labels.ravel()[source[name]['cells']])
            }
            engine.scene._operative_layer_labels = layers
        if any(int(engine.scene.labels.flat[cell]) in layers for cell in contacts):
            raise ValueError('OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER')
        if not _access(engine) and not free_operation(engine):
            raise ValueError('OPERATIVE_INTRACRANIAL_ACCESS_CLOSED')
    if tool == 'scalpel':
        if contacts.intersection(_shape(engine, 'scalp')[0]) or contacts.intersection(
            _shape(engine, 'scalp')[1]
        ):
            return _incise(engine, 'scalp', contacts, key, p, q)
        return None
    if tool == 'dural_scissors':
        return _incise(engine, 'dura', contacts, key, p, q)
    if tool in ('cranial_drill', 'craniotome'):
        return _cut_bone(engine, tool, contacts, dt, engine.parameters(engine.state['slots'][key]))
    if tool in ('membrane_forceps', 'bone_flap_holder'):
        if op != 'grasp' or engine.parameters(engine.state['slots'][key])['jawOpeningMm'] > 0.5:
            return []
        for name in ('bone',) if tool == 'bone_flap_holder' else ('scalp', 'dura'):
            result = _grasp(engine, key, name, p, q, contacts)
            if result:
                return result
        return []
    if (
        tool in ('raney_clip_applier', 'dressing_forceps', 'needle_driver')
        and engine.parameters(engine.state['slots'][key])['jawOpeningMm'] > 0.5
    ):
        return []
    if tool in ('raney_clip_applier', 'dressing_forceps') and op == 'grasp':
        return _pick(engine, key, tool, p, q)
    if tool == 'dressing_forceps':
        if key == getattr(engine, '_field_dressing_hand', None):
            return []
        return _dress(engine, p, contacts)
    if tool in ('raney_clip_applier', 'fixation_driver', 'needle_driver') and op != 'grasp':
        for name in ('bone',) if tool == 'fixation_driver' else ('scalp', 'dura'):
            events = _anchors(engine, tool, name, key, p, contacts)
            if events:
                return events
        return []
    return None


def summary(engine):
    state = engine.state[PROPERTY]
    bodies = {}
    for name, body in state['bodies'].items():
        cfg = _source(engine, name)
        xyz = centers(engine, name)
        lookup = rest(engine, name)[2]
        cuts = [cfg['seamEdges'][i][:] for i in body['cut']]
        bodies[name] = {
            k: deepcopy(body[k]) for k in ('status', 'angleRad', 'heldBy', 'closedAnchors', 'momentNmm')
        }
        if body['grip']:
            bodies[name]['gripOffsetMm'] = body['grip']['offset'][:]
        removed = set(engine.state['removed'])
        retained = np.array([cell not in removed for cell in cfg['cells']], dtype=bool)
        # The display binds the original sheet even on a cold reopen. Removed
        # sources identify holes only and have no entry in the live pose array.
        if not retained.all():
            bodies[name]['removedCells'] = [cell for cell in cfg['cells'] if cell in removed]
        bodies[name].update(
            cells=[cell for cell, keep in zip(cfg['cells'], retained) if keep],
            centersMm=xyz[retained].tolist(),
            hingeOriginMm=rest(engine, name)[6].tolist(),
            hingeAxis=cfg['hingeAxis'][:],
            cutCells=sorted({i for edge in cuts for i in edge}),
            seamEdges=cuts,
            cutCount=len(cuts),
            edgeCount=len(cfg['seamEdges']),
            gripMm=xyz[lookup[cfg['gripCell']]].tolist(),
            anchorsMm=[xyz[lookup[i]].tolist() for i in cfg['anchorCells']],
        )
        if name == 'bone':
            # The flap's rigid pose (lifted, carried or parked) and the burr-hole port's progress; the kerf's is the
            # cut seam (each seam edge is cut once its kerf cell is removed).
            port = cfg.get('portCells') or ()
            bodies[name].update(translationMm=list(body['translationMm']), quaternion=list(body['quaternion']),
                                portCellCount=len(port), portRemovedCount=sum(cell in removed for cell in port))
    objects = []
    for obj in state['objects']:
        row = {**deepcopy(obj), 'positionMm': _object_position(engine, obj).tolist()}
        if obj.get('fieldDressingRevision') == 2:
            from .surgical_topical_sheet import view as sheet_view
            row['sheetParts'] = sheet_view(engine,obj)
            row.pop('sourceCell',None)
        if obj.get('fieldDressingRevision') in (3, 4, 5) and obj['status'] in ('placed', 'intended-retained'):
            from .surgical_cavity_lining import view_cells
            row['coveredCellsRasMm'] = view_cells(engine, obj)
        if 'surfaceOffsetMm' in obj and obj['status'] not in ('carried', 'retrieved'):
            row['normal'] = _surface_normal(engine, obj['body'], obj['sourceCell']).tolist()
        if obj['kind'] == 'raney-clip':
            from .surgical_operative_clip import rest as clip_rest

            row['clipSegments'] = [
                dict(aMm=a.tolist(), bMm=b.tolist(), radiusMm=r)
                for a, b, r, _ in object_envelopes(engine, obj)
            ]
            row['sourceContactMm'] = engine.scene.points([obj['sourceCell']])[0].tolist()
            row['incisionDirectionRas'] = clip_rest(engine, obj)[2].tolist()
        objects.append(row)
    closure_secure = (
        bodies['dura']['status'] == 'closed'
        and bodies['bone']['status'] == 'fixed'
        and bodies['scalp']['status'] == 'closed'
        and all(o['status'] in ('retrieved', 'intended-retained') for o in objects)
    )
    complete = closure_secure and not any(
        holding(engine, key) or slot['active'] or slot['inserted'] or slot['grip']
        for key, slot in engine.state['slots'].items()
    )
    out = {
        'schema': SCHEMA,
        'bodies': bodies,
        'objects': objects,
        'accessOpen': _access(engine),
        'complete': complete,
        'closureSecured': closure_secure,
        'exteriorNormalRas': engine.scene.properties[PROPERTY]['exterior']['normalRas'][:],
    }
    if PREPARED_PROPERTY in engine.scene.properties:
        from .core import thaw_json
        out['preparedExposure'] = thaw_json(engine.scene.properties[PREPARED_PROPERTY])
    return out
