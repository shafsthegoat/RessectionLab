#!/usr/bin/env python3
"""Build a host rehearsal opening from represented anatomy and stock instrument geometry.

The recorded rule uses the lesion projection, the nearest convexity cortex, the
local calvarial normal and a full guarded-course check. The output is simulator
geometry with an explicit account of unavailable evidence.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

SAMPLES, SEED, MINIMUM_SUPERIOR = 4000, 20261127, .15
NORMAL_FIT_RADIUS_MM = 10.
EXTENT_PERCENTILE = 90.
_PILOT_INDEPENDENT_PREFIXES = ('EXPOSURE_', 'HOST_REHEARSAL_GRIP_', 'HOST_REHEARSAL_LANDMARK_',
                               'HOST_REHEARSAL_EMPTY_BODY', 'HOST_REHEARSAL_ENTRY_NOT_FOUND')
_MOVED_TISSUE_BLOCKER = 'PREPARED_CORRIDOR_BLOCKED: REFLECTED_OR_PARKED:'
_SCALP_BLOCKERS = {_MOVED_TISSUE_BLOCKER + layer for layer in ('Scalp skin', 'Subcutaneous tissue and galea')}


class PreparedOpeningRefused(ValueError):
    def __init__(self, attempts):
        super().__init__('OPENING_BY_RULE_NO_CONSISTENT_PREPARED_EXPOSURE: see candidate refusals in opening-rule.json')
        reasons = [row.get('reason', '') for row in attempts]
        self.reflected_tissue_blocked = bool(reasons) and all(reason.startswith(_MOVED_TISSUE_BLOCKER) for reason in reasons)
        self.outside_dural_footprint = set(reasons) == {'PREPARED_CORRIDOR_BLOCKED: OUTSIDE_DURAL_FOOTPRINT'}


def is_pilot_independent_refusal(reason):
    """Return True when a refusal precedes pilot-bearing placement and affects every pilot identically."""
    return str(reason).startswith(_PILOT_INDEPENDENT_PREFIXES)


def unit(vector):
    vector = np.asarray(vector, float)
    length = np.linalg.norm(vector)
    if not np.isfinite(length) or length == 0.:
        raise ValueError('The opening direction must be a finite, nonzero vector')
    return vector / length


def ras_affine(case):
    affine = np.asarray(case.affine, float)
    return np.diag([-1., -1., 1., 1.]) @ affine if case.frame == 'LPS+' else affine


def lesion_cells(case, roles):
    tumour = roles.get('tumour_rim', False) | roles.get('tumour_core', False)
    affine = ras_affine(case)
    return np.argwhere(tumour) @ affine[:3, :3].T + affine[:3, 3]


def _ray_indices(case, points):
    affine = ras_affine(case)
    inverse = np.linalg.inv(affine)
    ijk = np.rint(points @ inverse[:3, :3].T + inverse[:3, 3]).astype(int)
    shape = np.asarray(case.mri.shape)
    valid = ((ijk >= 0) & (ijk < shape)).all(axis=-1)
    return np.clip(ijk, 0, shape - 1), valid


def corridor_axes(case, roles, first=None, separation_deg=0.):
    """Order convexity rays by depth to the represented brain boundary."""
    points = lesion_cells(case, roles)
    if not len(points):
        raise ValueError('OPENING_BY_RULE_NO_LESION')
    centroid = points.mean(axis=0)
    brain = ndimage.binary_fill_holes(np.logical_or.reduce(
        [roles[key] for key in ('cortex', 'white', 'deep', 'tumour_rim', 'tumour_core') if key in roles]))
    rng = np.random.default_rng(SEED)
    candidates = rng.normal(size=(SAMPLES, 3))
    candidates /= np.linalg.norm(candidates, axis=1)[:, None]
    candidates = candidates[candidates[:, 2] >= MINIMUM_SUPERIOR]
    if first is not None:
        candidates = candidates[candidates @ unit(first) <= math.cos(math.radians(separation_deg))]
    step = np.linalg.norm(ras_affine(case)[:3, :3], axis=0).min() / 2
    stations = np.arange(0., 200., step)
    ranked = []
    for start in range(0, len(candidates), 64):
        directions = candidates[start:start + 64]
        indices, valid = _ray_indices(case, centroid + directions[:, None, :] * stations[:, None])
        inside = valid & brain[tuple(np.moveaxis(indices, -1, 0))]
        # A non-convex lesion can have its centroid outside brain. Require an
        # actual cortical run on the ray and a represented exit from it.
        occupied = np.where(inside, np.arange(len(stations)), -1).max(axis=1)
        for j, index in enumerate(occupied):
            if 0 <= index < len(stations) - 1:
                ranked.append((index, start + j))
    return [candidates[index] for _, index in sorted(ranked)]


def calvarial_normal(case, roles, nominal):
    """Fit the exterior calvarial table in a local physical neighbourhood."""
    nominal = unit(nominal)
    centroid = lesion_cells(case, roles).mean(axis=0)
    bone = roles['cortical_bone'] | roles.get('cancellous_bone', False)
    affine = ras_affine(case)
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    u = unit(np.cross(nominal, [0., 0., 1.] if abs(nominal[2]) < .9 else [1., 0., 0.]))
    v = np.cross(nominal, u)
    pitch = spacing.min()
    coordinates = np.arange(-NORMAL_FIT_RADIUS_MM, NORMAL_FIT_RADIUS_MM + .01, pitch)
    uv = np.stack(np.meshgrid(coordinates, coordinates, indexing='ij'), axis=-1).reshape(-1, 2)
    uv = uv[np.linalg.norm(uv, axis=1) <= NORMAL_FIT_RADIUS_MM]
    starts = centroid + uv[:, :1] * u + uv[:, 1:] * v
    steps = np.arange(0., 200., pitch / 2)
    indices, valid = _ray_indices(case, starts[:, None, :] + steps[:, None] * nominal)
    hits = valid & bone[tuple(np.moveaxis(indices, -1, 0))]
    top = np.where(hits, np.arange(len(steps)), -1).max(axis=1)
    good = top >= 0
    design = np.column_stack((uv[good], np.ones(np.count_nonzero(good))))
    if len(design) < 6 or np.linalg.matrix_rank(design) < 3:
        raise ValueError('OPENING_BY_RULE_CALVARIAL_NORMAL_UNKNOWN')
    slopes, *_ = np.linalg.lstsq(design, steps[top[good]], rcond=None)
    return unit(nominal - slopes[0] * u - slopes[1] * v)


def projected_radius(case, roles, axis, percentile=EXTENT_PERCENTILE):
    points = lesion_cells(case, roles)
    offset = points - points.mean(axis=0)
    across = offset - np.outer(offset @ axis, axis)
    return float(np.percentile(np.linalg.norm(across, axis=1), percentile))


def radius_ladder(extent, margin, low, high, step):
    """Step from the projected extent (with margin) down to the declared floor."""
    radius = float(min(high, max(low, round(extent + margin, 1))))
    ladder = [radius]
    while step > 0 and ladder[-1] > low:
        lower = max(low, round(ladder[-1] - step, 1))
        if lower >= ladder[-1]:
            break
        ladder.append(lower)
    return ladder


def tilted(axis, tilt_deg, bearing_deg, toward=None):
    if toward is not None:
        toward = toward - (toward @ axis) * axis
    if toward is None or np.linalg.norm(toward) < 1e-8:
        helper = np.array([0., 0., 1.]) if abs(axis[2]) < .9 else np.array([1., 0., 0.])
        toward = np.cross(axis, helper)
    u = unit(toward)
    v = np.cross(axis, u)
    t, b = math.radians(tilt_deg), math.radians(bearing_deg)
    return unit(math.cos(t) * axis + math.sin(t) * (math.cos(b) * u + math.sin(b) * v))


def nearby_axes(nominal, normal, tilts, bearings):
    """Try the shortest ray and the local normal before sampling their neighbourhood."""
    yield nominal, 0., 0.
    normal_angle = math.degrees(math.acos(float(np.clip(nominal @ normal, -1., 1.))))
    if 1e-3 < normal_angle <= max(max(tilts, default=0.), 30.) and normal[2] >= MINIMUM_SUPERIOR:
        yield normal, normal_angle, 0.
    for tilt in tilts:
        for index in range(bearings):
            bearing = ((index + 1) // 2) * (-1 if index % 2 else 1) * 360. / bearings
            axis = tilted(nominal, tilt, bearing, toward=normal)
            if axis[2] >= MINIMUM_SUPERIOR:
                yield axis, tilt, bearing


def compact_opening(case, roles, nominal, *, radius_range, radius_step):
    """Start within the projected lesion extent on the fitted exterior axis."""
    normal = calvarial_normal(case, roles, nominal)
    axes = list(nearby_axes(nominal, normal, (), 1))
    axis, tilt, bearing = axes[-1]
    extent = projected_radius(case, roles, axis)
    low, high = radius_range
    radius = radius_step * math.floor(extent / radius_step) if radius_step else extent
    return {'outwardRasUnit': axis.tolist(), 'localCalvarialNormalRasUnit': normal.tolist(),
            'tiltDeg': tilt, 'bearingDeg': bearing, 'projectedExtentMm': round(extent, 2),
            'boneRadiusMm': min(high, max(low, radius))}


def explore_openings(host_path, *, check=lambda: None):
    """Summarize two separated projections before validating a physical opening."""
    from resectionlab.imaging import load_case
    from resectionlab.surgical_host_rehearsal import host_roles, plan_entry

    host = load_case(host_path)
    roles, _, provenance = host_roles(host)
    points = lesion_cells(host, roles)
    target = points.mean(axis=0)
    affine = ras_affine(host)
    vessel = roles.get('angiography_vessel')
    vessel_points = np.argwhere(vessel) @ affine[:3, :3].T + affine[:3, 3] if vessel is not None else np.empty((0, 3))
    corridors = []
    first = None
    for ident in ('a', 'b'):
        check()
        axes = corridor_axes(host, roles, first, 30. if first is not None else 0.)
        for nominal in axes:
            check()
            try:
                candidate = compact_opening(host, roles, nominal, radius_range=(18., 30.), radius_step=2.)
                outward = np.asarray(candidate['outwardRasUnit'])
                if first is not None and outward @ first > math.cos(math.radians(30.)):
                    continue
                entry = plan_entry(host, roles, outward=outward)
            except ValueError:
                continue
            bone_radius = candidate['boneRadiusMm']
            dura_radius = bone_radius - 7.
            start = np.asarray(entry['entryRasMm'])
            depth = entry['depthMm']
            across = points - target
            radial = np.linalg.norm(across - np.outer(across @ outward, outward), axis=1)
            reached = (radial <= dura_radius - 1.) & ((points - start) @ outward <= 0.)
            offset = vessel_points - start
            axis_depth = np.clip(offset @ -outward, 0., depth)
            distances = np.linalg.norm(offset + np.outer(axis_depth, outward), axis=1)
            corridors.append({
                'id': ident, 'entry': entry['entryRasMm'], 'target': entry['targetRasMm'], 'inward': (-outward).tolist(),
                'depthMm': depth, 'boneDiameterMm': 2. * bone_radius, 'duralDiameterMm': 2. * dura_radius,
                'straightReachPercent': 100. * np.count_nonzero(reached) / len(points),
                'nearestVesselMm': float(distances.min()) if distances.size else None,
                'lesionEvidence': 'supplied annotation' if provenance.get('tumour_rim') == 'observed' else 'model estimate',
                'candidate': candidate,
            })
            if first is None:
                first = outward
            break
        else:
            break
    return {'hostCaseHash': host.semantic_hash, 'corridors': corridors}


def prepared_corridor(host, package, start, opening_rule, proposed):
    """Measure the saved working column and the recorded aperture in physical space."""
    from resectionlab.core import thaw_json
    from resectionlab.imaging import load_case
    from resectionlab.surgical_host_rehearsal import host_roles
    from resectionlab.surgical_operative_exposure import expand_runs

    case = load_case(package)
    exposure = thaw_json(case.metadata['surgical_properties']['preparedExposureV1'])
    planned, window = exposure['plannedOpening'], exposure['duralOpening']
    site = np.asarray(start['standOff']['posedPiaRasMm'])
    outward = unit(np.asarray(start['standOff']['cusaStandoffRasMm']) - site)
    entry_on_plane = np.asarray(planned['entryRasMm'])
    entry = site + ((entry_on_plane - site) @ outward) * outward
    roles, _, _ = host_roles(host)
    points = lesion_cells(host, roles)
    depth = float((entry - points.mean(axis=0)) @ outward)
    target = entry - depth * outward
    affine = ras_affine(case)
    inverse = np.linalg.inv(affine)
    grid_axis = unit(affine[:3, 2])
    plane = np.asarray(window['centerRasMm'])
    crossings = points + ((plane - points) @ grid_axis / (outward @ grid_axis))[:, None] * outward
    xy = crossings @ inverse[:2, :3].T + inverse[:2, 3]
    centre = np.rint(xy).astype(int)
    shape = case.mri.shape[:2]
    pitch = np.linalg.norm(affine[:3, :2], axis=0)
    footprint = np.zeros(shape, dtype=bool)
    footprint.flat[expand_runs(window['columnRuns'], max_index=int(np.prod(shape)), label='duralOpening.column')] = True
    reached = (points - entry) @ outward <= 0.
    bounds = np.ceil(1. / pitch + 1.).astype(int)
    for i in range(-bounds[0], bounds[0] + 1):
        for j in range(-bounds[1], bounds[1] + 1):
            cell = centre + [i, j]
            gap = np.maximum(np.abs(xy - cell) - .5, 0.) * pitch
            touches = np.einsum('ij,ij->i', gap, gap) <= 1.
            inside = np.all((cell >= 0) & (cell < shape), axis=1)
            covered = np.zeros(len(cell), dtype=bool)
            covered[inside] = footprint[cell[inside, 0], cell[inside, 1]]
            reached &= ~touches | covered

    vessel = roles.get('angiography_vessel')
    nearest = None
    if vessel is not None and np.any(vessel):
        host_affine = ras_affine(host)
        offsets = np.argwhere(vessel) @ host_affine[:3, :3].T + host_affine[:3, 3] - entry
        travel = np.clip(offsets @ -outward, 0., max(0., depth))
        nearest = float(np.min(np.linalg.norm(offsets + travel[:, None] * outward, axis=1)))
    reasons = []
    refusals = [row.get('reason', '') for row in opening_rule.get('tried', []) if row['status'] == 'refused']
    fold_attempts = (opening_rule.get('chosen') or {}).get('foldAttempts', [])
    first_fold = fold_attempts[0] if fold_attempts else {}
    used_fold = fold_attempts[-1] if fold_attempts else {}
    if any(first_fold.get(key) != used_fold.get(key) for key in
           ('hingeAzimuthDeg', 'hingeDistanceMm', 'bendLengthMm', 'reflectionDeg', 'scalpReflectionDeg')):
        refusals += [row.get('reason', '') for row in fold_attempts if row['status'] == 'refused']
    for refusal in refusals:
        if refusal.startswith(_MOVED_TISSUE_BLOCKER):
            reason = 'Tissue moved aside for the opening still crossed the instrument path.'
        elif 'OUTSIDE_DURAL_FOOTPRINT' in refusal:
            reason = 'The instrument did not fit through the opening in the dura.'
        elif 'PASSIVELY_STABLE' in refusal:
            reason = 'The supported tissue did not settle with the head in position.'
        elif 'DISPLACEMENT_COLLISION' in refusal or 'intersects stationary material' in refusal:
            reason = 'Moved tissue or a retaining stay collided with nearby anatomy.'
        elif 'HINGE_OR_SEAM' in refusal:
            reason = 'The modeled flap had no usable attachment for that fold.'
        else:
            reason = 'The earlier opening did not pass the exposure checks.'
        if reason not in reasons:
            reasons.append(reason)
    if start['standOff'].get('cusaStandoffPlannedOnly'):
        reasons.append('This projection uses the proposed instrument axis. Both hands remain withdrawn.')
    elif np.linalg.norm(entry - np.asarray(proposed['entry'])) > .05:
        reasons.append('The instrument was positioned on a clear site on registered cortex inside the opening.')
    larger = (opening_rule.get('chosen') or {}).get('requestedBoneRadiusMm')
    requested_window = None
    if larger is not None and larger > planned['boneRadiusMm']:
        requested_window = {'boneDiameterMm': 2. * larger,
                            'duralDiameterMm': 2. * (larger - planned['duralMarginMm'])}
    return {'entry': entry.tolist(), 'target': target.tolist(), 'inward': (-outward).tolist(),
            'depthMm': depth, 'boneDiameterMm': 2. * planned['boneRadiusMm'],
            'duralDiameterMm': 2. * window['radiusMm'], 'straightReachPercent': 100. * float(np.mean(reached)),
            'nearestVesselMm': nearest, 'workingSite': site.tolist(), 'reasons': reasons,
            'workingField': start.get('workingField'), 'requestedWindow': requested_window,
            'scalpReflectionDeg': math.degrees(exposure['initial']['scalpAngleRad']) if 'initial' in exposure else None,
            'duralReflectionDeg': math.degrees(exposure['initial']['duraAngleRad']) if 'initial' in exposure else None}


def pilot_bearings(case, roles, axis, radius):
    """Rank represented skull columns by thickness and local tilt at the burr footprint."""
    from resectionlab.surgical_host_rehearsal import PILOT_OFFSET_MM, plan_entry, working_frame
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments

    entry = plan_entry(case, roles, outward=axis)
    _, table, centre = working_frame(entry)
    burr = next(part for part in profile_segments(PROFILE_INDEX['cranial_drill'], 0.) if part[4] == 'fluted-burr')
    burr_radius = burr[2]
    bearings = np.arange(0., 360., 45.)
    angles = np.deg2rad(bearings)
    lateral = np.cos(angles)[:, None] * table[:3, 0] + np.sin(angles)[:, None] * table[:3, 1]
    point = table[:3, :3] @ centre + table[:3, 3]
    starts = point + (radius + PILOT_OFFSET_MM) * lateral
    tangent = np.cross(axis, lateral)
    rays = np.stack((starts, starts + burr_radius * tangent, starts - burr_radius * tangent), axis=1)
    depths = np.arange(-4., 40., .5)
    ijk, valid = _ray_indices(case, rays[:, :, None, :] - axis * depths[:, None])
    bone = roles['cortical_bone'] | roles.get('cancellous_bone', False)
    hit = bone[tuple(np.moveaxis(ijk, -1, 0))] & valid
    rows = []
    for bearing, coverage in zip(bearings, hit):
        if not coverage.any(axis=1).all():
            continue
        edges = np.argmax(coverage, axis=1)
        centre_line = coverage[0, edges[0]:]
        unsupported = np.flatnonzero(~centre_line)
        thickness = (int(unsupported[0]) if len(unsupported) else len(centre_line)) * .5
        row = (float(np.ptp(edges)) * .5, thickness, float((bearing + 180) % 360 - 180))
        rows.append(row)
    # The modeled scalp and dura fold toward table +j. At otherwise comparable
    # sites prefer an opening away from that hinge and its reflected material.
    return sorted(rows, key=lambda row: (0. < row[2] < 180., row[0], row[1], abs(row[2]), row[2]))


# The scalp hinge bearings an intact opening may take, in the working frame (90 is the builder's default, toward +j).
# Only at these bearings do the voxel horseshoe's straight sides run on grid lines, parallel to the fold's motion,
# so that no cell crosses its own side cut as the flap turns.
SCALP_HINGE_AZIMUTHS_DEG = (90., 0., 180., 270.)
SCALP_HINGE_RULE = 'scalp-hinge-low-side-v1'


def scalp_hinge_azimuths(case, roles, axis, radius):
    """Rank the scalp flap's hinge bearings by how far its far rim lies below its hinge on this head.

    A sheet folds about its hinge's deep face. Where the far rim lies below the hinge (a hinge on the high side of a
    curved head), the fold swings the rim outward into the retained scalp across the incision in the first degrees,
    so the hinge belongs on the low side. Heights are the outer skin surface along the planned axis on the host, at
    the hinge line (radius plus the hinge margin) and round the far semicircle (radius plus the scalp margin).
    """
    from resectionlab.surgical_host_rehearsal import SCALP_HINGE_MARGIN_MM, SCALP_MARGIN_MM, plan_entry, working_frame

    entry = plan_entry(case, roles, outward=axis)
    _, table, centre = working_frame(entry)
    point = table[:3, :3] @ centre + table[:3, 3]
    scalp = roles['skin'] | roles.get('subcutaneous', False)
    heights = np.arange(60., -40., -.5)

    def surface(points):
        ijk, valid = _ray_indices(case, points[:, None, :] + axis * heights[None, :, None])
        hit = scalp[tuple(np.moveaxis(ijk, -1, 0))] & valid
        return np.where(hit.any(axis=1), heights[np.argmax(hit, axis=1)], np.nan)

    rows = []
    for azimuth in SCALP_HINGE_AZIMUTHS_DEG:
        turn = math.radians(azimuth)
        toward = math.cos(turn) * table[:3, 0] + math.sin(turn) * table[:3, 1]
        side = math.sin(turn) * table[:3, 0] - math.cos(turn) * table[:3, 1]
        hinge = point + toward * (radius + SCALP_HINGE_MARGIN_MM) + np.outer(np.linspace(-radius, radius, 5), side)
        phi = np.radians(np.linspace(-90., 90., 9))
        rim = (point + toward * 2. + np.outer(-np.cos(phi), toward) * (radius + SCALP_MARGIN_MM)
               + np.outer(np.sin(phi), side) * (radius + SCALP_MARGIN_MM))
        hinge_h, rim_h = surface(hinge), surface(rim)
        drop = float(np.nanmean(hinge_h) - np.nanmin(rim_h)) if np.isfinite(rim_h).any() else float('inf')
        rows.append({'azimuthDeg': azimuth, 'rimDropBelowHingeMm': round(drop, 1),
                     'hingeTowardRasUnit': [round(float(v), 6) for v in toward]})
    return sorted(rows, key=lambda row: (row['rimDropBelowHingeMm'], row['azimuthDeg'] != 90., row['azimuthDeg']))


def _intact_build(host, axis, radius, pilot, **grid):
    from resectionlab.surgical_host_rehearsal import build_host_rehearsal

    # The host builder parks the flap one radius plus 26 mm to the side.
    # Include the translated flap radius and four grid cells of exterior
    # clearance. The default grid only contains smaller flaps at that rest.
    half_width = max(75., math.ceil(2. * radius + 26. + 4.))
    return build_host_rehearsal(host, outward=axis, bone_radius_mm=radius, operative_scenario=True,
                                pilot_azimuth_deg=pilot, half_width_mm=half_width, **grid)


def evaluate(host, axis, radius, pilot, **grid):
    from host_rehearsal_actions import anatomical_course, check_pilot_sweep, kerf_radius
    from host_rehearsal_frame import TableFrame, TableScene

    built = _intact_build(host, axis, radius, pilot, **grid)
    scene = built[1]
    frame = TableFrame(scene)
    table = TableScene(scene, frame)
    check_pilot_sweep(table)
    try:
        course = anatomical_course(table, kerf_radius(built[2]))
    except ValueError as error:
        if grid.get('surface_revision', 1) == 1:
            raise
        # The dura lies against the bone: no guarded path is clear of it until the operation frees it.
        built[2]['kerfCourseRefusal'] = str(error)
        return built, 0, None
    built[2]['kerfCourseRadiusMm'] = math.hypot(*course[-1][:2])
    return built, len(course), [frame.ras_point(point) for point in course]


def settle_opening_candidate(engine, outward):
    """Use the sandbox world clock and the same site-up posture as prepared-start."""
    from host_rehearsal_actions import site_up_position
    from integrated_rehearsal import opening_declarations
    from resectionlab.surgical_operative_exposure import validate_prepared_passive_settle

    probe = engine.fork()
    stepping, _, _ = opening_declarations()
    for action in ({**stepping, 'steppingRevision': 3},
                   {'slot': 'right', 'operation': 'position', 'duration': .1,
                    'position': site_up_position(outward)}):
        outcome = probe.step(action)
        if outcome['status'] != 'accepted':
            raise ValueError(f"PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE: {outcome['reason']}")
    return validate_prepared_passive_settle(probe)


def evaluate_prepared(host, axis, radius, *, dural_margin_mm, rule_meta, attempts=None, check=lambda: None,
                      retry_scalp=False, working_field=False):
    from resectionlab.surgical_exposure_geometry import MAX_ANGLE
    from resectionlab.surgical_host_rehearsal import build_host_rehearsal

    def validate(engine, outward):
        check()
        settled = settle_opening_candidate(engine, outward)
        check()
        return settled

    reach = max(75., math.ceil(2. * radius + 30.))
    attempts = [] if attempts is None else attempts
    prepared = {'mode': 'supported-bodies', 'rule': rule_meta, 'requireClearCorridor': True}

    def build(exposure, working_reach=reach):
        return build_host_rehearsal(
            host, outward=axis, bone_radius_mm=radius, dural_margin_mm=dural_margin_mm,
            operative_scenario=True, half_width_mm=working_reach, above_mm=working_reach,
            prepared_exposure=exposure, prepared_validator=validate,
            prepared_attempts=attempts, prepared_check=check,
        )

    if working_field:
        extended = {**prepared, 'workingField': True, 'scalpAngleRad': MAX_ANGLE}
        try:
            return build(extended)
        except ValueError as error:
            if str(error).startswith('PREPARED_EXPOSURE_INCONSISTENT: moved scalp outside grid'):
                check()
                try:
                    return build(extended, reach + math.ceil(radius / 2.))
                except ValueError:
                    pass
        # On some head shapes an extended fold collides with retained tissue.
        # Try the more compact fold at the same bone and dural window.
        check()
        return build({**prepared, 'scalpAngleRad': MAX_ANGLE})
    try:
        return build(prepared)
    except ValueError:
        if not retry_scalp or not any(row.get('reason') in _SCALP_BLOCKERS for row in attempts):
            raise
    check()
    return build({**prepared, 'scalpAngleRad': MAX_ANGLE})


def assess_prepared_candidate(host, axis, candidate, *, rule_schema, margin_mm, check=lambda: None, retry_scalp=False,
                              working_field=False):
    rule_meta = {'schema': rule_schema, 'candidateRank': candidate['candidateRank'],
                 'marginMm': margin_mm, 'extentPercentile': EXTENT_PERCENTILE,
                 'normalSource': candidate['normalSource']}
    attempts = candidate['foldAttempts'] = []
    try:
        built = evaluate_prepared(host, axis, candidate['boneRadiusMm'], dural_margin_mm=candidate['duralMarginMm'],
                                  rule_meta=rule_meta, attempts=attempts, check=check, retry_scalp=retry_scalp,
                                  **({'working_field': True} if working_field else {}))
    except ValueError as error:
        candidate.update(status='refused', reason=str(error))
        return None
    candidate.update(status='feasible', mode='supported-bodies', workingGridShape=list(built[1].shape),
                     passiveSettle=built[2]['preparedPassiveSettle'])
    return built


def write_opening(directory, built, host, provenance):
    from host_rehearsal_actions import OPENING_RULE_SCHEMA
    from resectionlab.imaging import save_case
    from resectionlab.surgical_engine import SurgicalEngine

    case, scene, landmarks = built
    landmarks['openingRule'] = {'schema': OPENING_RULE_SCHEMA}
    landmarks['patchSiteRule'] = 'registered-pia-v1'
    data_case = host.metadata.get('data_case') or {}
    source_rows = (data_case.get('host_conversion') or {}).get('sourceLayers') or ()
    lesions = [row for row in source_rows if row['kind'] == 'tumor']
    missing = set(data_case.get('missing_anatomy') or ()) | set(host.unknowns)
    layers = host.metadata.get('anatomy_layers') or {}
    if not host.metadata.get('is_synthetic') and (not lesions or any(
            layers.get(row['name'], {}).get('review_status') != 'reviewed' for row in lesions)):
        missing.add('independent lesion boundary review')
    landmarks['lesionEvidence'] = {
        'targetRasMm': landmarks['targetRasMm'],
        'provenance': {key: provenance[key] for key in ('tumour_rim', 'tumour_core') if key in provenance},
        'unknown': sorted(missing),
    }
    engine = SurgicalEngine(scene)
    record = {'mapping': scene.regions, 'branches': {'main': engine.snapshot()}, 'branchId': 'main',
              'position': 0, 'parents': {'main': None}, 'timeline': {'main': []}}
    save_case(case, directory / 'host-rehearsal.ressectionlab', artifacts={'surgical_toolbox': record})
    (directory / 'landmarks.json').write_text(json.dumps(landmarks, separators=(',', ':'), allow_nan=False) + '\n')


def choose_scalp_hinge(host, roles, axis, radius, pilot, reach, dural_margin, rule_meta, *, check=lambda: None,
                       log=lambda message: None, **anatomy):
    """The scalp hinge of an intact opening by rule: bearings ranked low side first (``scalp_hinge_azimuths``), each
    built and its whole fold, attached to the retaining-stay angle, tested by the engine's carried-body check
    (``fold_sweep_refusal``) before anything is written. The first admitted bearing is kept; every candidate is
    recorded with its rank, its rim drop and its refusal (reason and angle)."""
    from resectionlab.surgical_engine import SurgicalEngine
    from resectionlab.surgical_host_rehearsal import REFLECTED_DEG
    from resectionlab.surgical_operative_exposure import fold_sweep_refusal

    rows, chosen = [], None
    for rank, row in enumerate(scalp_hinge_azimuths(host, roles, axis, radius)):
        check()
        row = {'rank': rank, **row}
        try:
            _, scene, _ = _intact_build(host, axis, radius, pilot, above_mm=reach, dural_margin_mm=dural_margin,
                                        intact_opening=dict(rule_meta), scalp_hinge_azimuth_deg=row['azimuthDeg'],
                                        **anatomy)
            refusal = fold_sweep_refusal(SurgicalEngine(scene), 'scalp', math.radians(REFLECTED_DEG))
        except ValueError as error:
            refusal = (str(error), None)
        if refusal is None:
            row['status'] = 'admitted'
            chosen = row
        else:
            row.update(status='refused', reason=refusal[0],
                       atDeg=None if refusal[1] is None else round(math.degrees(refusal[1]), 2))
        rows.append(row)
        log(json.dumps({'scalpHinge': row}))
        if chosen is not None:
            break
    return {'rule': SCALP_HINGE_RULE, 'provenance': 'assumed-research',
            'hingeAzimuthDeg': None if chosen is None else chosen['azimuthDeg'],
            'rank': None if chosen is None else chosen['rank'],
            'hingeTowardRasUnit': None if chosen is None else chosen['hingeTowardRasUnit'],
            'sweepDeg': [0., REFLECTED_DEG], 'check': 'surgical_operative_exposure.fold_sweep_refusal',
            'statement': ('The hinge goes on the side where the far rim lies least below it; a bearing is kept only if '
                          'the engine admits the whole fold from attached to the retaining-stay angle. The bone '
                          'flap and the craniotomy are unchanged.'),
            'candidates': rows}


def plan_intact_opening(host_path, directory, prepared_rule, *, check=lambda: None,
                        log=lambda message: print(message, flush=True), vein_estimate=None,
                        surface_revision=1, brain_surface=None, scalp_layers=False):
    """Author the attached opening of a prepared rule's corridor on the intact head; perform nothing.

    The axis, bone radius and dural margin are those the prepared rule chose, on the prepared start's working grid.
    Pilot bearings are ranked as in the burr route and the first whose pilot sweep and guarded kerf course pass is
    kept. The case is marked ``intact_opening_planned`` with the rule and ranks (``assumed-research``).

    ``vein_estimate`` is the path of a ``resectionlab.vein-estimate.v1`` file for this host; its branches join the
    scene as estimated veins before any of those checks, so the plan is checked with them in place.

    ``surface_revision=2`` builds the corrected surfaces (``surgical_brain_surface``), with the brain edge read on the
    scan from ``brain_surface`` when given. There the dura lies against the bone, so a guarded kerf path is published
    only if one is clear of it; otherwise the row records why not (``kerfCourseRefusal``).

    ``scalp_layers`` (part of surface revision 2) leaves the scalp on the bone and labels its two inner cells as assumed
    loose areolar tissue and pericranium (``surgical_scalp_layers``) instead of emptying a plane under the flap.
    """
    from host_rehearsal_actions import OPENING_RULE_SCHEMA
    from resectionlab.imaging import load_case
    from resectionlab.surgical_host_rehearsal import host_roles

    if (directory / 'host-rehearsal.ressectionlab').exists():
        raise ValueError(f'{directory} already holds a scene')
    started = time.perf_counter()
    host = load_case(host_path)
    roles, _, provenance = host_roles(host, include_source_tracts=True)
    prior = json.loads(Path(prepared_rule).read_text())
    chosen = prior.get('chosen')
    if not chosen or prior.get('hostCaseHash') != host.semantic_hash:
        raise ValueError('--intact-from-rule requires a chosen opening from the same host')
    if vein_estimate is not None:
        from resectionlab.surgical_vein_estimate import load
        vein_estimate = load(vein_estimate, host_case_hash=host.semantic_hash)
    if brain_surface is not None:
        from resectionlab.surgical_brain_surface import load as load_surface
        brain_surface = load_surface(brain_surface, host_case_hash=host.semantic_hash)
    anatomy = {'vein_estimate': vein_estimate}
    if surface_revision != 1:
        anatomy.update(surface_revision=surface_revision, brain_surface=brain_surface)
    if scalp_layers:
        anatomy.update(scalp_layers=True)
    axis = unit(chosen['outwardRasUnit'])
    radius = float(chosen['boneRadiusMm'])
    dural_margin = float(chosen.get('duralMarginMm', 7.))
    # The prepared start's grid: half width and height above the entry both reach the raised flap.
    reach = max(75., math.ceil(2. * radius + 30.))
    rule_meta = {'schema': OPENING_RULE_SCHEMA, 'fromRule': str(prepared_rule),
                 'fromRuleSchema': prior.get('schema'), 'corridorRank': int(chosen.get('corridorRank', 0)),
                 'candidateRank': int(chosen.get('candidateRank', 0)), 'normalSource': chosen.get('normalSource'),
                 'marginMm': (prior.get('rule') or {}).get('marginMm'), 'extentPercentile': EXTENT_PERCENTILE}
    directory.mkdir(parents=True, exist_ok=True)
    tried, built = [], None
    record = {'schema': OPENING_RULE_SCHEMA, 'host': str(host_path), 'hostCaseHash': host.semantic_hash,
              'intactOpening': True, 'fromRule': str(prepared_rule), 'rule': prior.get('rule'),
              'tried': tried, 'chosen': None}
    receipt = directory / 'opening-rule.json'
    pilots = pilot_bearings(host, roles, axis, radius)
    scalp_flap = choose_scalp_hinge(host, roles, axis, radius, pilots[0][2] if pilots else 0., reach, dural_margin,
                                    rule_meta, check=check, log=log, **anatomy)
    record['scalpFlap'] = scalp_flap
    receipt.write_text(json.dumps(record, indent=1) + '\n')
    if scalp_flap['hingeAzimuthDeg'] is None:
        raise ValueError('OPENING_BY_RULE_NO_ADMISSIBLE_SCALP_FOLD: every scalp hinge bearing is refused by the '
                         'carried-body check of its fold (see opening-rule.json)')
    rule_meta['scalpFlap'] = scalp_flap
    hinge_azimuth = scalp_flap['hingeAzimuthDeg']
    for slope, thickness, pilot in pilots:
        check()
        row = {key: chosen[key] for key in ('corridorRank', 'tiltDeg', 'bearingDeg', 'outwardRasUnit',
                                            'localCalvarialNormalRasUnit', 'projectedExtentMm') if key in chosen}
        row.update(boneRadiusMm=radius, duralMarginMm=dural_margin, pilotAzimuthDeg=pilot,
                   pilotSourceThicknessMm=thickness, pilotRimReliefMm=slope, pilotRank=len(tried))
        try:
            built, count, course = evaluate(host, axis, radius, pilot, above_mm=reach, dural_margin_mm=dural_margin,
                                            intact_opening={**rule_meta, 'pilotRank': len(tried)},
                                            scalp_hinge_azimuth_deg=hinge_azimuth, dural_fold_search=True, **anatomy)
            # The same build again, now publishing the guarded kerf course the first build planned (the course
            # needs the scene; the case's metadata is fixed when it is built).
            built, count, _ = evaluate(host, axis, radius, pilot, above_mm=reach, dural_margin_mm=dural_margin,
                                       intact_opening={**rule_meta, 'pilotRank': len(tried),
                                                       **({'guardedKerfCourseRasMm': course} if course else {})},
                                       scalp_hinge_azimuth_deg=hinge_azimuth, dural_fold_search=True, **anatomy)
            row.update(status='feasible', kerfPoints=count, workingGridShape=list(built[1].shape),
                       **{key: built[2][key] for key in ('kerfCourseRadiusMm', 'kerfCourseRefusal') if key in built[2]})
        except ValueError as error:
            built = None
            row.update(status='refused', reason=str(error))
        tried.append(row)
        log(json.dumps(row))
        record['seconds'] = round(time.perf_counter() - started, 1)
        receipt.write_text(json.dumps(record, indent=1) + '\n')
        if built is not None:
            record['chosen'] = row
            break
        if is_pilot_independent_refusal(row['reason']):
            break
    check()
    if built is not None:
        write_opening(directory, built, host, provenance)
    record['seconds'] = round(time.perf_counter() - started, 1)
    receipt.write_text(json.dumps(record, indent=1) + '\n')
    if built is None:
        raise ValueError('OPENING_BY_RULE_NO_FEASIBLE_KERF: every pilot bearing of the intact opening is refused '
                         '(see opening-rule.json)')
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host', type=Path)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--margin-mm', type=float, default=5.)
    parser.add_argument('--radius-range', type=float, nargs=2, default=(18., 30.))
    parser.add_argument('--separation-deg', type=float, default=0.)
    parser.add_argument('--from', dest='first', type=Path, help='Landmarks of a first geometric candidate')
    parser.add_argument('--tilts', type=float, nargs='*', default=(3., 6., 9.))
    parser.add_argument('--bearings', type=int, default=8)
    parser.add_argument('--radius-step', type=float, default=2.)
    parser.add_argument('--corridors', type=int, default=1, help='Number of nominal cortical rays')
    parser.add_argument('--budget-seconds', type=float, default=420., help='Stop between candidates at this wall time')
    parser.add_argument('--prepared-exposure', action='store_true',
                        help='Prepare an assumed opened exposure (supported-bodies) without burr or kerf-course feasibility')
    parser.add_argument('--dural-margin-mm', type=float, default=7., help='Dural flap radial inset inside bone flap')
    parser.add_argument('--candidate-rule', type=Path,
                        help='With --prepared-exposure: keep the chosen axis from an existing opening-rule.json and try its radius ladder')
    parser.add_argument('--intact-from-rule', type=Path,
                        help='Author the attached (unopened) opening of a prepared opening-rule.json on the same host')
    parser.add_argument('--vein-estimate', type=Path,
                        help='With --intact-from-rule: cortical veins traced on the scan (resectionlab.vein-estimate.v1)')
    parser.add_argument('--surface-revision', type=int, choices=(1, 2, 3, 4), default=1,
                        help='With --intact-from-rule: 2 lays the assumed dura against the bone over the whole head '
                             'and strips no epidural plane in advance; 3 also lifts the pia with the brain, which changes contact; 4 extracts '
                             'that pia anew and evens out the raise')
    parser.add_argument('--brain-surface', type=Path,
                        help='With --surface-revision 2 or later: the brain edge read on the scan (resectionlab.brain-surface-estimate.v1)')
    parser.add_argument('--scalp-layers', action='store_true',
                        help='With --intact-from-rule: label loose areolar tissue and pericranium (assumed) and elevate no '
                             'subgaleal plane in advance; part of --surface-revision 2')
    args = parser.parse_args()
    if args.intact_from_rule is None and (args.vein_estimate is not None or args.surface_revision != 1 or args.scalp_layers):
        parser.error('--vein-estimate, --surface-revision and --scalp-layers require --intact-from-rule')
    if args.brain_surface is not None and args.surface_revision < 2:
        parser.error('--brain-surface requires --surface-revision 2 or later')
    try:
        if args.intact_from_rule is not None:
            plan_intact_opening(args.host, args.directory, args.intact_from_rule, vein_estimate=args.vein_estimate,
                                surface_revision=args.surface_revision, brain_surface=args.brain_surface,
                                scalp_layers=args.scalp_layers)
            return
        plan_opening(args)
    except ValueError as error:
        parser.error(str(error))


def plan_opening(args, *, check=lambda: None, log=lambda message: print(message, flush=True),
                 candidate=None, compact=False, working_field=False):
    from host_rehearsal_actions import KERF_COURSE_OUTSET_MM, OPENING_RULE_SCHEMA
    from resectionlab.imaging import load_case
    from resectionlab.surgical_host_rehearsal import host_roles

    low, high = args.radius_range
    if (args.separation_deg > 0) != (args.first is not None) or not 0. <= args.separation_deg <= 180.:
        raise ValueError('--separation-deg and --from go together')
    if (not all(map(math.isfinite, [low, high, args.margin_mm, args.radius_step, args.budget_seconds, args.dural_margin_mm, *args.tilts]))
            or not 7. < low <= high or args.margin_mm < 0. or args.radius_step < 0.
            or not 0. < args.dural_margin_mm < low
            or args.bearings < 1 or args.corridors < 1 or args.budget_seconds <= 0.
            or not all(0. < t < 90. for t in args.tilts)):
        raise ValueError('Invalid geometric search bounds')
    if (args.candidate_rule is not None or candidate is not None) and not args.prepared_exposure:
        raise ValueError('--candidate-rule requires --prepared-exposure')
    if (args.directory / 'host-rehearsal.ressectionlab').exists():
        raise ValueError(f'{args.directory} already holds a scene')
    started = time.perf_counter()
    host = load_case(args.host)
    roles, _, provenance = host_roles(host, include_source_tracts=True)
    first = None if args.first is None else unit(json.loads(args.first.read_text())['outwardRasUnit'])
    if compact:
        axes = corridor_axes(host, roles, first, args.separation_deg)
        if not axes:
            raise ValueError('OPENING_BY_RULE_NO_CORTICAL_RAY')
        candidate = {'hostCaseHash': host.semantic_hash,
                     'chosen': compact_opening(host, roles, axes[0], radius_range=args.radius_range,
                                               radius_step=args.radius_step)}
    fixed_candidate = args.candidate_rule is not None or candidate is not None
    axes = () if fixed_candidate else corridor_axes(host, roles, first, args.separation_deg)[:args.corridors]
    cosine = math.cos(math.radians(args.separation_deg))
    tried, chosen, built = [], None, None
    args.directory.mkdir(parents=True, exist_ok=True)
    rule_summary = {'marginMm': args.margin_mm, 'radiusRangeMm': [low, high],
                    'extentPercentile': EXTENT_PERCENTILE, 'normalFitRadiusMm': NORMAL_FIT_RADIUS_MM,
                    'separationDeg': args.separation_deg, 'firstOutwardRasUnit': None if first is None else first.tolist(),
                    'tiltsDeg': list(args.tilts), 'bearings': args.bearings, 'radiusStepMm': args.radius_step,
                    'budgetSeconds': args.budget_seconds,
                    'kerfOutsetMm': KERF_COURSE_OUTSET_MM, 'candidateSet': {'samples': SAMPLES, 'seed': SEED,
                                                                        'minimumSuperior': MINIMUM_SUPERIOR}}
    if args.prepared_exposure:
        rule_summary.update(preparedExposure=True, duralMarginMm=args.dural_margin_mm)
    record = {'schema': OPENING_RULE_SCHEMA, 'host': str(args.host), 'hostCaseHash': host.semantic_hash,
              'rule': rule_summary, 'tried': tried, 'chosen': None}
    receipt = args.directory / 'opening-rule.json'
    budget_spent = False
    if fixed_candidate:
        prior_receipt = candidate if candidate is not None else json.loads(args.candidate_rule.read_text())
        prior = prior_receipt.get('chosen')
        if not prior or prior_receipt.get('hostCaseHash') != host.semantic_hash:
            raise ValueError('--candidate-rule requires a chosen opening from the same host')
        axis = unit(prior['outwardRasUnit'])
        normal = unit(prior.get('localCalvarialNormalRasUnit', prior['outwardRasUnit']))
        radius = float(prior['boneRadiusMm'])
        rank = int(prior.get('corridorRank', 0))
        normal_source = 'calvarial-fit' if np.allclose(axis, normal, atol=1e-4) else 'cortical-ray'
        extent = prior['projectedExtentMm'] if 'projectedExtentMm' in prior else projected_radius(host, roles, axis)
        if not math.isfinite(radius) or not args.dural_margin_mm < radius:
            raise ValueError('--candidate-rule has an invalid bone radius')
        row_base = {
            'corridorRank': rank,
            'tiltDeg': float(prior.get('tiltDeg', 0.)),
            'bearingDeg': float(prior.get('bearingDeg', 0.)),
            'normalSource': normal_source,
            'outwardRasUnit': axis.tolist(),
            'localCalvarialNormalRasUnit': normal.tolist(),
            'projectedExtentMm': float(extent),
            'duralMarginMm': args.dural_margin_mm,
        }
        if args.candidate_rule is not None:
            row_base['fromRule'] = str(args.candidate_rule)
        if working_field:
            radii = radius_ladder(extent, args.margin_mm, low, high, 0.)
            if radius < radii[0]:
                radii.append(radius)
        else:
            radii = radius_ladder(radius, 0., min(low, radius), radius, args.radius_step)
        for candidate_rank, candidate_radius in enumerate(radii):
            check()
            if time.perf_counter() - started >= args.budget_seconds:
                budget_spent = True
                break
            row = dict(row_base, candidateRank=candidate_rank, boneRadiusMm=candidate_radius,
                       exposureShortfallMm=round(max(0., extent + args.margin_mm - candidate_radius), 2))
            if working_field:
                row['requestedBoneRadiusMm'] = radii[0]
            built = assess_prepared_candidate(host, axis, row,
                                              rule_schema='resectionlab.opening-by-rule.field-v2' if working_field else OPENING_RULE_SCHEMA,
                                              margin_mm=args.margin_mm, check=check, retry_scalp=candidate is not None,
                                              **({'working_field': True} if working_field and candidate_rank == 0 else {}))
            tried.append(row)
            log(json.dumps(row))
            receipt.write_text(json.dumps(record, indent=1) + '\n')
            if built is not None:
                chosen = row
                break
    for rank, nominal in enumerate(axes):
        normal = calvarial_normal(host, roles, nominal)
        candidates = [(axis, tilt, bearing, projected_radius(host, roles, axis))
                      for axis, tilt, bearing in nearby_axes(nominal, normal, args.tilts, args.bearings)
                      if first is None or axis @ first <= cosine]
        levels = max((len(radius_ladder(extent, args.margin_mm, low, high, args.radius_step))
                      for _, _, _, extent in candidates), default=0)
        for level in range(levels):
            for axis, tilt, bearing, extent in candidates:
                check()
                if time.perf_counter() - started >= args.budget_seconds:
                    budget_spent = True
                    break
                radii = radius_ladder(extent, args.margin_mm, low, high, args.radius_step)
                if level >= len(radii):
                    continue
                radius = radii[level]
                if args.prepared_exposure:
                    normal_source = 'calvarial-fit' if np.allclose(axis, normal, atol=1e-4) else 'cortical-ray'
                    row = {'corridorRank': rank, 'candidateRank': len(tried), 'tiltDeg': tilt, 'bearingDeg': bearing,
                           'normalSource': normal_source,
                           'outwardRasUnit': axis.tolist(), 'localCalvarialNormalRasUnit': normal.tolist(),
                           'projectedExtentMm': round(extent, 2), 'boneRadiusMm': radius,
                           'duralMarginMm': args.dural_margin_mm,
                           'exposureShortfallMm': round(max(0., extent + args.margin_mm - radius), 2)}
                    built = assess_prepared_candidate(host, axis, row, rule_schema=OPENING_RULE_SCHEMA,
                                                      margin_mm=args.margin_mm, check=check)
                    tried.append(row)
                    log(json.dumps(row))
                    record['seconds'] = round(time.perf_counter() - started, 1)
                    receipt.write_text(json.dumps(record, indent=1) + '\n')
                    if built is not None:
                        chosen = row
                        break
                    continue
                for slope, thickness, pilot in pilot_bearings(host, roles, axis, radius):
                    check()
                    if time.perf_counter() - started >= args.budget_seconds:
                        budget_spent = True
                        break
                    row = {'corridorRank': rank, 'tiltDeg': tilt, 'bearingDeg': bearing,
                           'outwardRasUnit': axis.tolist(), 'localCalvarialNormalRasUnit': normal.tolist(),
                           'projectedExtentMm': round(extent, 2), 'boneRadiusMm': radius,
                           'exposureShortfallMm': round(max(0., extent + args.margin_mm - radius), 2),
                           'pilotAzimuthDeg': pilot, 'pilotSourceThicknessMm': thickness,
                           'pilotRimReliefMm': slope}
                    try:
                        built, count, _ = evaluate(host, axis, radius, pilot)
                        row.update(status='feasible', kerfPoints=count, workingGridShape=list(built[1].shape),
                                   kerfCourseRadiusMm=built[2]['kerfCourseRadiusMm'])
                    except ValueError as error:
                        row.update(status='refused', reason=str(error))
                    tried.append(row)
                    log(json.dumps(row))
                    record['seconds'] = round(time.perf_counter() - started, 1)
                    receipt.write_text(json.dumps(record, indent=1) + '\n')
                    if built is not None:
                        chosen = row
                        break
                    if is_pilot_independent_refusal(row['reason']):
                        break
                if chosen or budget_spent:
                    break
            if chosen or budget_spent:
                break
        if chosen or budget_spent:
            break
    check()
    if chosen is not None:
        write_opening(args.directory, built, host, provenance)
    record.update(chosen=chosen, budgetSpent=budget_spent, seconds=round(time.perf_counter() - started, 1))
    receipt.write_text(json.dumps(record, indent=1) + '\n')
    log(json.dumps({'chosen': chosen, 'tried': len(tried), 'seconds': record['seconds']}))
    if budget_spent:
        raise ValueError('OPENING_BY_RULE_BUDGET_SPENT: search stopped between candidates (see opening-rule.json)')
    if chosen is None:
        if args.prepared_exposure:
            raise PreparedOpeningRefused(tried)
        raise ValueError('OPENING_BY_RULE_NO_FEASIBLE_KERF: every represented candidate is refused (see opening-rule.json)')
    return record


if __name__ == '__main__':
    main()
