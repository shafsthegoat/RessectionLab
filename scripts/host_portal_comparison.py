"""Compare the recorded portal with a separate one inside the same opened dura."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
from time import perf_counter

import numpy as np

from host_rehearsal_actions import _dural_opening, _observed_heights, hands
from host_rehearsal_frame import TableEpisode
from host_resection_plan import (DEPTH_STEP_MM, EXTERIOR_Z, HANDPIECE, NAVIGATION_ALLOWANCE_MM, SHAFT_MM,
                                 SWEEP_MARGIN_MM, TIP_MM, line_point)
from host_staged_operation import (EXTENT_INSET_MM, EXTENT_MIN_GAIN_MM3, SECTOR_HALF_WIDTH_RAD,
                                   STAGES, STOP_BAND_MM, TILT_RINGS_DEG, VESSEL_CLEARANCE_MM,
                                   _ball_mask_cells, _rebuild, _select_or_extend, _state, stage_progress)


# Match the original opening planner's straight directions. Each alternate
# portal is one independently costed line, with no assumed second opening cut.
PORTAL_TILTS_DEG = (0., 12., 24.)
WIDER_PORTAL_TILTS_DEG = (35., 42.)
PORTAL_AZIMUTHS = 8
PORTAL_SEPARATION_MM = 2 * (TIP_MM + SWEEP_MARGIN_MM)
DEPTH_DIAGNOSTIC_LIMIT_MM = 45.
PARTS = ((0., 0., TIP_MM + SWEEP_MARGIN_MM), (0., HANDPIECE[0], SHAFT_MM), HANDPIECE)


def _in_closed_sector(points, pivot, closed):
    """Use the recorded pivot even while evaluating a different portal."""
    lateral = np.asarray(points)[..., :2] - np.asarray(pivot)[:2]
    angle = np.arctan2(lateral[..., 1], lateral[..., 0])
    off_axis = np.linalg.norm(lateral, axis=-1) > 1.
    active = np.zeros(np.shape(angle), dtype=bool)
    for sector in closed:
        active |= np.abs((angle - sector + math.pi) % (2. * math.pi) - math.pi) <= SECTOR_HALF_WIDTH_RAD
    return off_axis & active


def _portal_is_distinct(plan, swept, site):
    if np.linalg.norm(site[:2] - plan.surface[:2]) <= PORTAL_SEPARATION_MM:
        return False
    lip = _ball_mask_cells(plan, site, site - [0., 0., plan.scene.spacing[2]])
    return not swept[lip].any()


def _directions(tilts):
    for degrees in tilts:
        if degrees == 0.:
            yield degrees, np.array([0., 0., -1.])
            continue
        tilt = math.radians(degrees)
        for azimuth in np.arange(PORTAL_AZIMUTHS) * (2. * math.pi / PORTAL_AZIMUTHS):
            yield degrees, np.array([math.sin(tilt) * math.cos(azimuth),
                                     math.sin(tilt) * math.sin(azimuth), -math.cos(tilt)])


def _nominal_inset(plan, surface, axis, depth):
    """Locate the first estimated inset before testing any opening guard."""
    distance = np.arange(0., max(depth, DEPTH_DIAGNOSTIC_LIMIT_MM) + 1e-9, DEPTH_STEP_MM)
    cells = plan._index(surface + distance[:, None] * axis)
    within = np.all((cells >= 0) & (cells < plan.scene.shape), axis=1)
    reaches_inset = plan.inset[tuple(cells[within].T)] >= EXTENT_INSET_MM
    positions = distance[within][reaches_inset]
    return positions[0] if len(positions) else math.inf


def _survey_opening(live, check):
    from resectionlab.surgical_resection_assessment import FIELD_OPTICS_REVISION

    action = {'slot': 'right', 'operation': 'inspect', 'duration': .1,
              'bedSiteRasMm': live.frame.ras_point([0., 0., -1.]),
              'fieldOpticsRevision': FIELD_OPTICS_REVISION, 'surveyDuralOpening': True}
    # Inspection advances the field clock on a disposable branch only.
    outcome = live.engine.preview(action, check=check, include_history=False)
    if outcome['status'] != 'accepted':
        return None, {'status': outcome['status'], 'reason': outcome.get('reason')}
    survey = outcome['view']['operatorObservationV1']['surfaceSurvey']
    if not survey:
        return None, {'status': 'unknown', 'reason': 'No public opening survey at the preview boundary'}
    heights = _observed_heights(live.scene, survey)
    columns = json.dumps(survey['columns'], separators=(',', ':')).encode()
    return heights, {'status': 'accepted', 'previewStateId': outcome['stateId'],
                     'columns': len(survey['columns']), 'visibleColumns': int(np.isfinite(heights).sum()),
                     'columnSha256': hashlib.sha256(columns).hexdigest()}


def _full_tool_clear(aspirator, surface, end, axis):
    # The axis stays fixed. Translating each segment along it extends that
    # segment's offset range by the distance of the full approach.
    exterior = line_point(surface, axis, EXTERIOR_Z)
    travel = float(np.linalg.norm(exterior - end))
    sweep = tuple((lo, hi + travel, radius) for lo, hi, radius in PARTS)
    return aspirator.clearance.clear(end, axis, start=0., radii=sweep)


def _gains(plan, aspirator, cells):
    return plan.extent_now[cells] & ~aspirator.swept[cells]


def _baseline(live, plan, aspirator, state):
    first = len(STAGES) + 1
    number = first
    while stage_progress(state, number) == 'completed':
        number += 1
    state = deepcopy(state)
    plan.septa_first = True
    rows = _select_or_extend(live, plan, aspirator, state, number, first)
    union = np.zeros(plan.scene.shape, dtype=bool)
    normal_union = np.zeros_like(union)
    report = {'proposals': len(rows), 'shaftClearProposals': 0, 'nextStage': number,
              'corticotomyExtensions': state.get('corticotomyExtensions', []), 'firstLine': None}
    for row in rows:
        axis, end = np.asarray(row['direction']), np.asarray(row['end'])
        start = aspirator.h_point(axis, row['origin'])
        if not _full_tool_clear(aspirator, start, end, axis):
            continue
        report['shaftClearProposals'] += 1
        cells = _ball_mask_cells(plan, start, end)
        gains = _gains(plan, aspirator, cells)
        union[cells] |= gains
        normal_union[cells] |= aspirator.tissue[cells] & ~plan.tumour_now[cells] & ~aspirator.swept[cells]
        if report['firstLine'] is None:
            report['firstLine'] = row
    report['estimatedTargetUnionMm3'] = float(union.sum()) * plan.scene.voxel_mm3
    report['estimatedNonTargetUnionMm3'] = float(normal_union.sum()) * plan.scene.voxel_mm3
    return report, union


def _source_roles(scene):
    layers = {layer['name']: layer.get('role') for layer in scene.properties['hostRehearsalV1']['layers']}
    return {role: [region['id'] for region in scene.regions if layers.get(region['name']) == role]
            for role in ('cortex', 'white')}


def _second_portal(plan, aspirator, state, heights, baseline_union, check):
    scene = plan.scene
    inside_dura = _dural_opening(scene)
    closed = state['closedSectors']
    sag = np.array([0., 0., plan.sag_cells * scene.spacing[2]])
    allowance = scene.properties.get('navigationV1', {}).get('registration', {}).get('targetRegistrationErrorRmsMm')
    allowance = max(float(allowance or 0.), NAVIGATION_ALLOWANCE_MM)
    roles = _source_roles(scene)
    counts = Counter()
    line_counts = {name: {'counts': Counter(), 'centralOpeningRefusals': {}, 'superficialOpeningRefusals': {}}
                   for name in ('initialOpeningTilts', 'widerStagedTilts')}
    directions = [(tilt, axis, line_counts[name])
                  for name, tilts in (('initialOpeningTilts', PORTAL_TILTS_DEG),
                                      ('widerStagedTilts', WIDER_PORTAL_TILTS_DEG))
                  for tilt, axis in _directions(tilts)]
    best = None
    best_admissible = None
    alternatives = []
    for i, j in np.argwhere(np.isfinite(heights)):
        check()
        surface = scene.affine[:3, 3] + np.array([i, j, 0]) * scene.spacing
        surface[2] = heights[i, j] + scene.spacing[2] / 2.
        if not inside_dura(*surface[:2]):
            counts['outsideDuralMarginColumns'] += 1
            continue
        if not _portal_is_distinct(plan, aspirator.swept, surface):
            counts['oldPortalOrLipOverlapColumns'] += 1
            continue
        source_site = surface + sag
        source_column = plan.anatomy.cerebral_top[i, j]
        if not np.isfinite(source_column) or abs(source_site[2] - source_column) > 1.5 * scene.spacing[2]:
            counts['unconfirmedSurfaceColumns'] += 1
            continue
        source_top = int(round((source_column - scene.affine[2, 3]) / scene.spacing[2]))
        if scene.labels[i, j, source_top] not in roles['cortex']:
            counts['sourceCorticalSurfaceUnknownColumns'] += 1
            continue
        if _in_closed_sector(surface, plan.pivot, closed):
            counts['closedLipSectorColumns'] += 1
            continue
        counts['separateSurfaceColumns'] += 1
        for tilt, axis, bucket in directions:
            ray_counts = bucket['counts']
            ray_counts['sampledDirections'] += 1
            depth = (source_site[2] - plan.anatomy.centroid[2]) / -axis[2]
            if depth <= 0.:
                ray_counts['entryBelowPreoperativeDepthCeilingLines'] += 1
                continue
            first_inset = _nominal_inset(plan, surface, axis, depth)
            if first_inset > depth + 1e-9:
                ray_counts['noInsetExtentBeforeDepthCeilingLines'] += 1
                if first_inset <= DEPTH_DIAGNOSTIC_LIMIT_MM:
                    ray_counts['nominalInsetOnlyBeyondDepthCeilingLines'] += 1
                continue
            lane = plan.anatomy.working_line(source_site, axis, allowance, core_depth=depth,
                                             refusals=bucket['centralOpeningRefusals'])
            if lane is None:
                lane = plan.anatomy.working_line(source_site, axis, allowance, core_depth=depth,
                                                 superficial=True, refusals=bucket['superficialOpeningRefusals'])
            if lane is None:
                ray_counts['openingAnatomyOrOverburdenRefusedLines'] += 1
                continue
            stop = lane['end'] - sag
            end = tuple(plan._index([stop])[0])
            if (not all(0 <= k < bound for k, bound in zip(end, scene.shape))
                    or plan.inset[end] < EXTENT_INSET_MM or plan.vessel_gap[end] < VESSEL_CLEARANCE_MM):
                ray_counts['extentOrVesselMarginRefusedLines'] += 1
                continue
            cells = _ball_mask_cells(plan, surface, stop)
            points = np.column_stack(cells) @ scene.affine[:3, :3].T + scene.affine[:3, 3]
            retained = (aspirator.tissue[cells] | plan.tumour_now[cells]) & ~aspirator.swept[cells]
            if _in_closed_sector(points[retained], plan.pivot, closed).any():
                ray_counts['closedSweptSectorRefusedLines'] += 1
                continue
            unplanned = plan.tumour_now[cells] & ~plan.extent_now[cells] & retained
            source_cells = (cells[0], cells[1], cells[2] + plan.sag_cells)
            if np.any(source_cells[2] >= scene.shape[2]):
                ray_counts['sourceWorkingGridRefusedLines'] += 1
                continue
            if unplanned.any() or np.any(plan.d_tract[source_cells][retained] <= STOP_BAND_MM):
                ray_counts['sweptTractStopRefusedLines'] += 1
                continue
            if not _full_tool_clear(aspirator, surface, stop, axis):
                ray_counts['fullToolClearanceRefusedLines'] += 1
                continue
            gains = _gains(plan, aspirator, cells)
            gain = float(gains.sum()) * scene.voxel_mm3
            if gain < EXTENT_MIN_GAIN_MM3:
                ray_counts['belowStockGainThresholdLines'] += 1
                continue
            normal = retained & ~plan.tumour_now[cells]
            owners = scene.labels[source_cells][normal]
            cortex, white = (float(np.isin(owners, roles[role]).sum()) * scene.voxel_mm3
                             for role in ('cortex', 'white'))
            cost = float(normal.sum()) * scene.voxel_mm3
            additional = float((gains & ~baseline_union[cells]).sum()) * scene.voxel_mm3
            row = {'surfaceTableMm': surface.tolist(), 'endTableMm': stop.tolist(), 'tiltDeg': tilt,
                   'directionTable': axis.tolist(), 'entryDepthMm': lane['tissueDepthMm'],
                   'newTargetMm3': gain, 'targetOutsideBaselineUnionMm3': additional,
                   'nonTargetMm3': cost, 'cortexMm3': cortex, 'whiteMatterMm3': white,
                   'otherNonTargetMm3': cost - cortex - white,
                   'overburdenMm3': float((normal & ((points - surface) @ axis <= lane['tissueDepthMm'])).sum())
                                    * scene.voxel_mm3,
                   'minimumOpeningStructureClearanceMm': lane['clearanceMm'],
                   'nearestOpeningStructureEstimate': lane['nearestStructure']}
            alternatives.append(row)
            score = (additional, gain, -cost)
            if best is None or score > best[0]:
                best = (score, row)
            if additional >= EXTENT_MIN_GAIN_MM3 and additional > 2. * cost:
                if best_admissible is None or score > best_admissible[0]:
                    best_admissible = (score, row)
    return {'surfaceCounts': dict(counts), 'lineCounts': line_counts, 'candidateCount': len(alternatives),
            'bestByIncrementalGain': best[1] if best else None,
            'bestPassingGainAndCostGate': best_admissible[1] if best_admissible else None,
            'candidates': alternatives}


def compare_portals(package, output_dir, *, wall_seconds=60.):
    """Read a checkpoint, compare one alternate portal geometrically, change no state."""
    from rehearse_host_glioma import DirectEpisode

    began = perf_counter()

    def check():
        if perf_counter() - began > wall_seconds:
            raise TimeoutError(f'Portal screen exceeded its {wall_seconds:g} second wall budget')

    physical = DirectEpisode(package, output_dir, {})
    live = TableEpisode(physical)
    start, position = physical.engine.state_id, len(physical.rows)
    state = _state(live)
    if state is None or not state.get('completedStages'):
        raise ValueError('A saved staged-resection checkpoint with a reviewed opening is required')
    left, right = hands(live)
    plan, aspirator = _rebuild(live, right, state, left)
    baseline, union = _baseline(live, plan, aspirator, state)
    check()
    height, survey = _survey_opening(live, check)
    alternative = None if height is None else _second_portal(plan, aspirator, state, height, union, check)
    check()
    if physical.engine.state_id != start or len(physical.engine.actions) != position or len(physical.rows) != position:
        raise RuntimeError('A geometry screen changed the saved checkpoint')
    if alternative is None:
        decision = 'no public survey of the second portal'
    elif alternative['bestPassingGainAndCostGate'] is None:
        decision = 'no alternative cleared the incremental gain and overburden gate'
    else:
        decision = 'requires fresh site-specific navigation and mapping on a separate guarded branch'
    return {'schema': 'resectionlab.host-portal-comparison.v1', 'caseHash': physical.case_hash,
            'branchId': physical.branch, 'stateId': start, 'position': position,
            'recordedPivotTableMm': plan.pivot.tolist(), 'closedSectorsRad': state['closedSectors'],
            'provenance': 'Operative surface survey preview and source estimates in the staged operator table frame',
            'functionalEvidenceAtNewPortal': 'UNKNOWN', 'physicalComparison': 'not run',
            'initialOpeningTiltsDeg': list(PORTAL_TILTS_DEG), 'widerStagedTiltsDeg': list(WIDER_PORTAL_TILTS_DEG),
            'stockMaximumTiltDeg': max(TILT_RINGS_DEG), 'depthDiagnosticLimitMm': DEPTH_DIAGNOSTIC_LIMIT_MM,
            'sampledAzimuthsPerObliqueTilt': PORTAL_AZIMUTHS,
            'minimumIncrementalGainMm3': EXTENT_MIN_GAIN_MM3, 'nonTargetCostMultiplier': 2.,
            'survey': survey, 'recordedPortal': baseline, 'secondPortal': alternative,
            'decision': decision,
            'wallSeconds': perf_counter() - began}
