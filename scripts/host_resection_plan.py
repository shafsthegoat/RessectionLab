"""Bounded host rehearsal strokes in the operating-table frame, in millimetres.

The preoperative lesion contour guides a single central decompression. An exposed-surface
height map locates the approach. Named vessels, tract memberships and other critical
labels limit every working line. The policy has no residual mask or removal metric.
The authoritative engine accepts or stops each submitted motion.
"""
from __future__ import annotations

import math
from functools import cached_property

import numpy as np
from scipy import ndimage
from scipy.spatial.transform import Rotation, Slerp

TIP_MM = 1.5
SHAFT_MM = .5
SWEEP_MARGIN_MM = .45
SHANK_MM = 80.
HANDPIECE = (80., 184., 10.)
HANDPIECE_SWEEP_MM = 1.
EXTERIOR_Z = 60.
TRANSFER_HEIGHTS_MM = (6., 12., 20., 32.)
TRANSFER_SAMPLE_MM = .3

# Assumed-research rehearsal geometry and controls. These are not functional thresholds.
# The planned cortical openings overlap at the aspirator tip diameter. The small fan
# expands below this shared aperture, stopping before the uncertain deep/side margin.
CORTICAL_OFFSET_MM = 1.25
FAN_RADIUS_MM = 6.
DEPTH_STEP_MM = .5
NAVIGATION_ALLOWANCE_MM = 2.
MIN_CORE_TRAVEL_MM = 3.
MARGIN_POWER = .4


def tool_quaternion(direction):
    """Orientation whose local +z (into tissue) is ``direction``; downward tools keep DOWN's roll."""
    d = np.array(direction, dtype=float)
    d /= np.linalg.norm(d)
    down = Rotation.from_quat([1., 0., 0., 0.])
    current = down.apply([0., 0., 1.])
    axis = np.cross(current, d)
    if np.linalg.norm(axis) < 1e-9:
        return down.as_quat().tolist() if current @ d > 0 else [0., 0., 0., 1.]
    turn = Rotation.from_rotvec(axis / np.linalg.norm(axis) * math.atan2(np.linalg.norm(axis), current @ d))
    return (turn * down).as_quat().tolist()


class FreeSpace:
    """Distance from each cell centre to the nearest material cell, at planning time.

    Moves between corridor lines happen above the cortex, where carving does not
    change the field, so the field at planning time bounds them. A capsule of
    radius r is clear of every cell when the cell nearest each sampled axis point
    lies at least r + one cell diagonal from material (whole-cell cover).
    """

    def __init__(self, scene, labels, obstacles=()):
        self.scene = scene
        self.distance = ndimage.distance_transform_edt(labels == 0, sampling=scene.spacing)
        # A cell diagonal, plus half the 0.5 mm spacing of the sampled axis points.
        self.slack = float(np.linalg.norm(scene.spacing)) + .25
        self.obstacles = list(obstacles)
        start, end, radius = HANDPIECE
        rows = [(0., TIP_MM, TIP_MM + SWEEP_MARGIN_MM), (TIP_MM + .5, start, SHAFT_MM + SWEEP_MARGIN_MM),
                (start, end + radius, radius + HANDPIECE_SWEEP_MM)]
        self.offsets = np.concatenate([np.arange(a, b + 1e-9, .5) for a, b, _ in rows])
        self.radii = np.concatenate([np.full(len(np.arange(a, b + 1e-9, .5)), r) for a, b, r in rows])

    def tool_clear(self, tip, direction, *, start=0.):
        """Instrument clear of material (and of the other hand) from ``start`` mm behind the tip to its end."""
        d = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
        part = self.offsets >= start
        points = np.asarray(tip, dtype=float) - self.offsets[part, None] * d
        index = np.rint(points @ self.scene.inverse[:3, :3].T + self.scene.inverse[:3, 3]).astype(int)
        inside = np.all((index >= 0) & (index < self.scene.shape), axis=1)
        # Outside the working grid there is no material.
        free = np.ones(len(points), dtype=bool)
        free[inside] = self.distance[tuple(index[inside].T)] >= self.radii[part][inside] + self.slack
        if not free.all():
            return False
        if self.obstacles:
            from resectionlab.surgical_motion import pair_conflict
            start, end, radius = HANDPIECE
            tool = [(tip, tip - SHANK_MM * d, SHAFT_MM + 1., 'shaft'),
                    (tip - start * d, tip - end * d, radius + 2., 'shaft')]
            if pair_conflict(tool, self.obstacles):
                return False
        return True

    def move_clear(self, a, da, b, db):
        """Whole instrument clear at poses along the engine's linear-and-slerp motion from (a, da) to (b, db)."""
        a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
        angle = math.acos(min(1., max(-1., float(np.dot(da, db) / np.linalg.norm(da) / np.linalg.norm(db)))))
        count = max(1, int(math.ceil(max(np.linalg.norm(b - a), angle * 194.) / TRANSFER_SAMPLE_MM)))
        axes = swept_directions(da, db, count)
        return all(self.tool_clear((1 - t) * a + t * b, axis)
                   for t, axis in zip(np.linspace(0., 1., count + 1)[1:], axes))


def line_point(tip, direction, z):
    """Point at table height ``z`` on the line through ``tip`` along ``direction`` (pointing into tissue)."""
    return tip - (z - tip[2]) / -direction[2] * direction


def swept_directions(d0, d1, count):
    """Tool axes the engine passes through between two poses (slerp of their orientations)."""
    if np.allclose(d0, d1):
        return [np.asarray(d1, dtype=float)] * count
    rotations = Rotation.from_quat([tool_quaternion(d0), tool_quaternion(d1)])
    return list(Slerp([0., 1.], rotations)(np.linspace(0., 1., count + 1)[1:]).apply([0., 0., 1.]))


def route(strokes, free, base_z):
    """Choose where each stroke leaves its line and the next one enters.

    A stroke ends by retracing its poses to its first working pose and rising
    along its entry line, the corridor its tip ball opened, to a height above
    the corticotomy surface ``base_z``; the next stroke enters on its own line
    at the same height. (A tilted line the tip never travelled has only the
    shaft's clearance, which tissue displaced by the aspirator can close.) The lowest height in
    TRANSFER_HEIGHTS_MM at which both poses and the move between them are clear
    is used, else EXTERIOR_Z. The first stroke enters and the last leaves at EXTERIOR_Z.
    Sets each stroke's first pose and its 'exit' pose.
    """
    heights = [base_z + h for h in TRANSFER_HEIGHTS_MM]
    for stroke in strokes:
        tip, d = stroke['poses'][1]
        stroke['exit'] = (line_point(tip, d, EXTERIOR_Z), d)
    for before, after in zip(strokes, strokes[1:]):
        out, d_out = before['poses'][1]
        into, d_in = after['poses'][1]
        for z in heights:
            if z < max(out[2], into[2]) + 2.:
                continue
            exit_, entry = line_point(out, d_out, z), line_point(into, d_in, z)
            if (free.tool_clear(exit_, d_out) and free.tool_clear(entry, d_in)
                    and free.move_clear(exit_, d_out, entry, d_in)):
                before['exit'] = (exit_, d_out)
                after['poses'][0] = (entry, d_in)
                break


def exposed_surface_z(scene, occupied):
    """Highest visible material cell centre in each table column; empty rays return NaN."""
    if occupied.shape != scene.shape or occupied.dtype != bool:
        raise ValueError('Pass a boolean occupancy grid to the surface projection')
    top = occupied.shape[2] - 1 - occupied[:, :, ::-1].argmax(axis=2)
    return np.where(occupied.any(axis=2), scene.affine[2, 3] + top * scene.spacing[2], np.nan)


class PreoperativeAnatomy:
    """One fixed preoperative target estimate and named anatomical constraints."""

    def __init__(self, scene):
        self.scene = scene
        declaration = scene.properties['hostRehearsalV1']
        layers = {row['name']: row for row in declaration['layers']}
        target_ids, cerebral_ids = [], []
        risk = np.zeros(scene.shape, dtype=np.int32)
        self.names = ['']
        self.provenance = {row['name']: row.get('provenance', 'unknown') for row in layers.values()}
        released_layers = {'skin', 'subcutaneous', 'extracranial', 'cortical_bone', 'cancellous_bone', 'dura'}
        self.target_evidence = {}
        self.tract_ids = set()
        for region in scene.regions:
            layer = layers.get(region['name'], {})
            role = layer.get('role')
            if role in ('tumour_rim', 'tumour_core') and region['material'] == 'tumor':
                target_ids.append(region['id'])
                self.target_evidence[region['name']] = layer.get('provenance', 'unknown')
            elif role not in ('cortex', 'white'):
                if role not in released_layers or region['material'] in ('vessel', 'functional_region', 'unknown'):
                    self.names.append(region['name'])
                    index = len(self.names) - 1
                    risk[scene.labels == region['id']] = index
                    if region['name'].endswith(' (tract)'):
                        self.tract_ids.add(index)
            if role in ('cortex', 'white', 'tumour_rim', 'tumour_core', 'deep', 'brainstem', 'cerebellum') or (
                    region['material'] in ('vessel', 'functional_region') or region['name'].endswith(' (tract)')):
                cerebral_ids.append(region['id'])

        source_tracts = scene.properties.get('hostTractMembershipV1')
        self.tract_coverage = 'material owners only; overlapping tract memberships unknown'
        if source_tracts is not None:
            if source_tracts.get('frame') != 'source-working-grid' or not isinstance(source_tracts.get('regions'), dict):
                raise ValueError('Invalid preoperative tract membership declaration')
            self.tract_coverage = 'declared source bundles, including overlaps; completeness unknown'
            for name, runs in source_tracts['regions'].items():
                self.names.append(name)
                self.tract_ids.add(len(self.names) - 1)
                self.provenance[name] = source_tracts.get('provenance', self.provenance.get(name, 'unknown'))
                last = 0
                for start, count in runs:
                    if (type(start) is not int or type(count) is not int or start < last
                            or count < 1 or start + count > risk.size):
                        raise ValueError('Invalid preoperative tract membership run')
                    risk.ravel()[start:start + count] = len(self.names) - 1
                    last = start + count
        for row in scene.properties.get('protectedAnatomyV1', []):
            self.names.append(row.get('displayName') or row['structureId'])
            risk.ravel()[row['cells']] = len(self.names) - 1

        self.risk_labels = risk
        self.target = np.isin(scene.labels, target_ids)
        cells = np.flatnonzero(self.target)
        if not len(cells):
            raise ValueError('A declared preoperative tumour contour is required')
        self.centroid = scene.points(cells).mean(axis=0)
        self.target_depth = ndimage.distance_transform_edt(self.target, sampling=scene.spacing)
        self.cerebral = np.isin(scene.labels, cerebral_ids)
        self.cerebral_top = exposed_surface_z(scene, self.cerebral)
        if risk.any():
            distance, nearest = ndimage.distance_transform_edt(risk == 0, sampling=scene.spacing, return_indices=True)
            self.risk_distance = distance
            self.nearest_risk = risk[tuple(nearest)]
        else:
            self.risk_distance = np.full(scene.shape, np.inf)
            self.nearest_risk = risk
        # EDT distances are between cell centres. Account for the actual sampling
        # offset below, half the critical cell diagonal and half an axial step.
        self.cell_slack = float(np.linalg.norm(scene.spacing)) / 2. + DEPTH_STEP_MM / 2.

    @cached_property
    def deep_footprint_distance(self):
        # Extend each contoured column toward the surface. The true source contour
        # still has to contain the nominal tip in a superficial treatment lane.
        footprint = np.maximum.accumulate(self.target, axis=2)
        return ndimage.distance_transform_edt(footprint, sampling=self.scene.spacing)

    def working_line(self, surface, axis, allowance, *, core_depth, superficial=False, refusals=None):
        """Contiguous route from first contact to the first uncertain margin or structure.

        A central approach may traverse the overlying cortex and white matter. After
        entering the contoured lesion the line never bridges a gap in the estimate.
        When supplied, ``refusals`` counts the first failed opening check.
        """
        def refuse(reason):
            if refusals is not None:
                refusals[reason] = refusals.get(reason, 0) + 1

        scene = self.scene
        distances = np.arange(-(TIP_MM + 2.), core_depth + 1e-9, DEPTH_STEP_MM)
        points = surface + distances[:, None] * axis
        index = np.rint(points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int)
        inside = np.all((index >= 0) & (index < scene.shape), axis=1)
        if not inside.all():
            return refuse('workingGridBoundary')
        indices = tuple(index.T)
        centres = index @ scene.affine[:3, :3].T + scene.affine[:3, 3]
        envelope = np.linalg.norm(points - centres, axis=1) + self.cell_slack + TIP_MM + SWEEP_MARGIN_MM
        clearances = self.risk_distance[indices] - envelope
        critical = np.flatnonzero(clearances < allowance)
        stop = int(critical[0]) if len(critical) else len(distances)
        lesion = self.target[indices]
        entered = np.flatnonzero(lesion[:stop] & (distances[:stop] >= 0.))
        if not len(entered):
            if np.any(lesion[stop:] & (distances[stop:] >= 0.)):
                structure = self.names[self.nearest_risk[tuple(index[stop])]]
                return refuse(f'structureBeforeLesion: {structure}')
            return refuse('noSourceLesionBeforeDepthCeiling')
        first = int(entered[0])
        sleeve = (distances >= scene.spacing[2] / 2.) & (distances <= distances[first])
        if np.any(sleeve & (scene.labels[indices] != 0) & ~self.cerebral[indices]):
            return refuse('nonCerebralOverburden')
        left = np.flatnonzero(~lesion[first:stop])
        if len(left):
            stop = first + int(left[0])
        interior = self.target_depth[indices] - envelope >= allowance
        if superficial:
            # In the open cortical window the proximal lesion boundary has already
            # been traversed. The physical tip must still fit inside the lesion.
            # Keep the full uncertainty envelope inside its projected far/lateral
            # footprint AND away from critical anatomy along the entire path.
            nominal_fit = self.target_depth[indices] >= envelope
            interior = nominal_fit & (self.deep_footprint_distance[indices] >= envelope + allowance)
        core = np.flatnonzero(interior[first:stop])
        if not len(core):
            if refusals is not None and len(critical) and stop == critical[0]:
                far_wall = np.flatnonzero(~lesion[stop:])
                limit = stop + int(far_wall[0]) if len(far_wall) else len(distances)
                if np.any(interior[stop:limit]):
                    structure = self.names[self.nearest_risk[tuple(index[stop])]]
                    return refuse(f'structureBeforeBufferedInterior: {structure}')
            return refuse('noBufferedTipFitInContiguousLesion')
        # End the lane on the estimated inner wall before the first loss of the
        # envelope. Re-entry into a deeper island would cross an uncertain boundary.
        begin = first + int(core[0])
        lost = np.flatnonzero(~interior[begin:stop])
        end = begin + int(lost[0]) - 1 if len(lost) else stop - 1
        if distances[end] - distances[first] < MIN_CORE_TRAVEL_MM:
            return refuse('insufficientBufferedCoreTravel')
        nearest = int(np.argmin(clearances[:end + 1]))
        name = self.names[self.nearest_risk[tuple(index[nearest])]] or None
        distance = clearances[nearest]
        return {'axis': axis, 'surface': surface, 'entry': points[first], 'end': points[end],
                'tissueDepthMm': float(distances[first]), 'coreTravelMm': float(distances[end] - distances[first]),
                'clearanceMm': max(0., float(distance)) if np.isfinite(distance) else None,
                'nearestStructure': name}

    def landmarks(self, points):
        """Record the preoperative anatomy at representative depths on the selected axis."""
        scene = self.scene
        names = {r['id']: r['name'] for r in scene.regions}
        indices = np.rint(points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int)
        records = [{'tableMm': point.tolist(), 'expectedLayer': names.get(int(scene.labels[tuple(index)]),
                                                                         'Free space on source grid')}
                   for point, index in zip(points, indices)]
        # Only report named structures inside this local search. A miss is unknown coverage.
        # Use the original vessel owner labels even when a tract membership overlaps a vessel.
        for key, grid, ids, labels in (
                ('nearbyTract', self.risk_labels, self.tract_ids, dict(enumerate(self.names))),
                ('nearbyVessel', scene.labels, {r['id'] for r in scene.regions if r['material'] == 'vessel'}, names)):
            reach = 20.  # assumed-research reporting field in mm
            radius = np.ceil(reach / scene.spacing).astype(int)
            lo = np.maximum(0, indices.min(axis=0) - radius)
            hi = np.minimum(scene.shape, indices.max(axis=0) + radius + 1)
            local = grid[tuple(slice(a, b) for a, b in zip(lo, hi))]
            cells = np.argwhere(np.isin(local, list(ids))) + lo
            centres = cells @ scene.affine[:3, :3].T + scene.affine[:3, 3]
            for point, record in zip(points, records):
                record[key] = None
                if not len(centres):
                    continue
                distances = np.linalg.norm(centres - point, axis=1)
                nearest = int(np.argmin(distances))
                if distances[nearest] <= reach:
                    name = labels[int(grid[tuple(cells[nearest])])]
                    record[key] = {'name': name, 'provenance': self.provenance.get(name, 'unknown'),
                                   'centreDistanceMm': float(distances[nearest])}
        return records


def _axial_stroke(line, end, kind, power):
    """Submit one straight lane; divide the active advance into short, timed working segments."""
    axis, surface = line['axis'], line['surface']
    align = line_point(surface, axis, EXTERIOR_Z)
    approach = surface - axis * (TIP_MM + 2.)
    length = max(0., np.dot(end - approach, axis))
    # Assumed-research 3 mm work segments. Time is estimated from swept tip-ball
    # cross-section; actual duration/partial progress is determined by the executor.
    count = max(1, math.ceil(length / (2. * TIP_MM)))
    work_points = np.linspace(approach, end, count + 1)[1:]
    return {'kind': kind, 'power': power, 'poses': [(align, axis)] + [(p, axis) for p in work_points],
            'work': [0.] + [math.pi * TIP_MM ** 2 * length / count] * count, 'approach': approach}


def plan_corridor(scene, exposed_surface, *, opening, obstacles=(), navigation_allowance_mm=None):
    """Plan one bounded core and inner-wall treatment in the operating-table frame.

    The estimate is fixed before treatment. `exposed_surface` contains only the
    observed top of the operative field. Return (tumour-entry pivot, strokes,
    serializable assessment). If no corridor qualifies, return (None, [], assessment).
    """
    allowance = NAVIGATION_ALLOWANCE_MM if navigation_allowance_mm is None else float(navigation_allowance_mm)
    if not np.isfinite(allowance) or allowance < 0.:
        raise ValueError('A navigation allowance must be finite and nonnegative')
    allowance = max(NAVIGATION_ALLOWANCE_MM, allowance)
    surface_z = np.asarray(exposed_surface, dtype=float)
    if surface_z.shape != scene.shape[:2] or np.isinf(surface_z).any():
        raise ValueError('Expected an observed height or NaN for each table column')
    anatomy = PreoperativeAnatomy(scene)
    assessment = {
        'targetEvidence': anatomy.target_evidence, 'tractCoverage': anatomy.tract_coverage,
        'navigationAllowanceMm': allowance,
        'navigationEvidence': 'assumed-research buffer; patient registration and shift error unknown',
        'functionalEvidence': 'unknown without local task-specific mapping',
        'vascularCoverage': 'visible source estimates only; completeness and perfusion unknown',
        'sulcalEvidence': 'outer cortical contour; named sulci and bridging veins unknown',
        'stopReason': 'No exposed corridor reaches the estimated interior within the structure and navigation buffers.',
    }
    target_columns = np.argwhere(anatomy.target.any(axis=2) & np.isfinite(surface_z))
    surface_rows = []
    for i, j in target_columns:
        xy = scene.affine[:2, 3] + np.array([i, j]) * scene.spacing[:2]
        if not opening(*xy) or not np.isfinite(anatomy.cerebral_top[i, j]):
            continue
        if surface_z[i, j] > anatomy.cerebral_top[i, j] + scene.spacing[2] / 2.:
            # The outermost visible material still lies above the preoperative brain.
            continue
        surface = np.array([*xy, surface_z[i, j] + scene.spacing[2] / 2.])
        surface_rows.append(surface)
    if not surface_rows:
        return None, [], assessment

    heights = scene.affine[2, 3] + np.arange(scene.shape[2]) * scene.spacing[2]
    occupied_silhouette = heights[None, None, :] <= surface_z[:, :, None]
    free = FreeSpace(scene, occupied_silhouette, obstacles)
    shadow = (np.isnan(anatomy.cerebral_top) | (surface_z > anatomy.cerebral_top + scene.spacing[2] / 2.))
    obstruction = (occupied_silhouette & shadow[:, :, None]
                   & (heights[None, None, :] > np.nan_to_num(anatomy.cerebral_top, nan=-np.inf)[:, :, None]))
    obstruction_distance = (ndimage.distance_transform_edt(~obstruction, sampling=scene.spacing)
                            if obstruction.any() else None)
    down = np.array([0., 0., -1.])

    def candidate(surface, axis, *, superficial=False):
        # Bound all work at the preoperative centroid plane. This leaves the
        # unobserved far wall and deep pole in place independently of volume.
        depth = (surface[2] - anatomy.centroid[2]) / -axis[2]
        if depth <= 0.:
            return None
        line = anatomy.working_line(surface, axis, allowance, core_depth=depth, superficial=superficial)
        if line:
            # Any material still hiding the cortex may belong to the reflected flap,
            # dural edge or skull. Test the entire straight shaft/aperture line.
            exterior = line_point(surface, axis, EXTERIOR_Z)
            steps = math.ceil(np.linalg.norm(line['end'] - exterior) / DEPTH_STEP_MM)
            points = np.linspace(exterior, line['end'], steps + 1)
            index = np.rint(points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int)
            inside = np.all((index >= 0) & (index < scene.shape), axis=1)
            index = index[inside]
            centres = index @ scene.affine[:3, :3].T + scene.affine[:3, 3]
            radii = np.linalg.norm(points[inside] - centres, axis=1) + anatomy.cell_slack + TIP_MM + SWEEP_MARGIN_MM
            if obstruction_distance is not None and np.any(obstruction_distance[tuple(index.T)] <= radii):
                return None
            # Working-line checks start at the tissue approach. An overhanging
            # vessel or other critical label can intersect the tool above it.
            above = (points[inside] - surface) @ axis < -(TIP_MM + 2.)
            if above.any():
                upper = tuple(index[above].T)
                clearance = anatomy.risk_distance[upper] - radii[above]
                closest = int(np.argmin(clearance))
                if clearance[closest] < allowance:
                    return None
                if line['clearanceMm'] is not None and clearance[closest] < line['clearanceMm']:
                    line['clearanceMm'] = float(clearance[closest])
                    line['nearestStructure'] = anatomy.names[anatomy.nearest_risk[upper][closest]]
        if line and (not free.tool_clear(line['end'], axis, start=HANDPIECE[0])
                     or not free.tool_clear(line_point(surface, axis, EXTERIOR_Z), axis)):
            return None
        return line

    axes = [down]
    # Assumed-research approach catalogue. Compare modest tilt through the
    # existing aperture; an off-axis lesion does not require a second corticotomy.
    for tilt in (math.radians(12.), math.radians(24.)):
        for azimuth in np.arange(8) * np.pi / 4.:
            axes.append(np.array([math.sin(tilt) * math.cos(azimuth),
                                  math.sin(tilt) * math.sin(azimuth), -math.cos(tilt)]))
    ranked = []
    for superficial in (False, True):
        for surface in surface_rows:
            for axis in axes:
                centre = candidate(surface, axis, superficial=superficial)
                if centre is None:
                    continue
                clearance = centre['clearanceMm']
                room = FAN_RADIUS_MM if clearance is None else min(clearance - allowance, FAN_RADIUS_MM)
                score = (centre['tissueDepthMm'] - room, -float(axis @ down),
                         np.linalg.norm(surface[:2] - anatomy.centroid[:2]))
                ranked.append((score, centre))
        if ranked:
            break
    if not ranked:
        return None, [], assessment
    _, centre = min(ranked, key=lambda row: row[0])
    surface = centre['surface']
    lines = [centre]
    edge_lines = []
    for sector in range(16):
        angle = sector * np.pi / 8.
        radial = np.array([math.cos(angle), math.sin(angle)])
        xy = surface[:2] + CORTICAL_OFFSET_MM * radial
        ij = np.rint((xy - scene.affine[:2, 3]) / scene.spacing[:2]).astype(int)
        if (np.any(ij < 0) or np.any(ij >= scene.shape[:2]) or not opening(*xy)
                or not np.isfinite(surface_z[tuple(ij)]) or not np.isfinite(anatomy.cerebral_top[tuple(ij)])
                or surface_z[tuple(ij)] > anatomy.cerebral_top[tuple(ij)] + scene.spacing[2] / 2.):
            continue
        origin = np.array([*xy, surface_z[tuple(ij)] + scene.spacing[2] / 2.])
        for radius in (FAN_RADIUS_MM, FAN_RADIUS_MM / 2., 2. * CORTICAL_OFFSET_MM):
            destination = centre['end'] + np.array([*(radial * radius), 0.])
            axis = destination - origin
            if axis[2] >= 0.:
                break
            line = candidate(origin, axis / np.linalg.norm(axis), superficial=superficial)
            if line is None:
                continue
            # Alternate core spokes and interposed candidates. Work one accessible
            # cavity-wall sector at reduced power; leave the others for reassessment.
            (lines if sector % 2 == 0 else edge_lines).append(line)
            break
    # If a narrow corridor admits only one spoke, reserve its deeper part for
    # low-power inspection/treatment, still within the same preoperative ceiling.
    selected_wall = max(edge_lines, key=lambda row: row['coreTravelMm'], default=None)
    if selected_wall is None:
        selected_wall = centre
        lines[0] = {**centre, 'end': .5 * (centre['entry'] + centre['end'])}
    strokes = [_axial_stroke(centre, centre['entry'], 'corticotomy', 1.)]
    strokes.extend(_axial_stroke(line, line['end'], 'debulk', 1.) for line in lines)
    strokes.append(_axial_stroke(selected_wall, selected_wall['end'], 'margin', MARGIN_POWER))
    route(strokes, free, surface[2])
    working = lines + [selected_wall]
    nearest = min((line for line in working if line['clearanceMm'] is not None),
                  key=lambda line: line['clearanceMm'], default=None)
    assessment.update({
        'strategy': 'superficial-rim-decompression' if superficial else 'central-decompression',
        'declinedAlternative': ('No assessed central route contained both the buffered tip within the lesion '
                                'and the full anatomical clearance.' if superficial else
                                'The far pole and untested peripheral margins are outside this planned access.'),
        'surfaceMm': surface.tolist(), 'estimatedLesionEntryMm': centre['entry'].tolist(),
        'estimatedCorticalRouteMm': centre['tissueDepthMm'],
        'deepestWorkingDepthMm': float(max(surface[2] - line['end'][2] for line in working)),
        'minimumEstimatedToolClearanceMm': None if nearest is None else nearest['clearanceMm'],
        'nearestNamedStructure': None if nearest is None else nearest['nearestStructure'],
        'expectedDepthLandmarks': anatomy.landmarks(np.array([surface - [0., 0., scene.spacing[2] / 2.],
                                                             centre['entry'], centre['end']])),
        'workingLanes': [{'phase': stroke['kind'], 'tipTableMm': stroke['poses'][-1][0].tolist()}
                         for stroke in strokes],
        'stopReason': 'Stop after the accessible inner cavity wall. Leave the deep pole and lateral '
                      'margin: local function, vessel completeness and residual extent remain unknown.',
    })
    return centre['entry'].copy(), strokes, assessment
