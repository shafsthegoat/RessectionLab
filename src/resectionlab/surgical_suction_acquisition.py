"""Source-owned, oriented mouth contact for the opt-in Frazier acquisition law.

The aperture is the circular working profile before display tessellation. A
hold requires positive-area bore and rim contact. An analytic open-footprint
query withholds acquisition if occupied material covers the proximal bore.
This model does not infer the quality of a pressure seal.
"""

from dataclasses import dataclass
from itertools import combinations, product
import math

import numpy as np
from scipy.spatial.transform import Rotation

from .surgical_brain_shift import active_map
from .surgical_exposure_geometry import _at_rest, local_deformation
from .surgical_tool_profiles import frazier_suction_mouth


_UNIT_CORNERS = np.asarray(list(product((-.5, .5), repeat=3)))
_EDGES = [(i, j) for i, j in combinations(range(8), 2)
          if np.count_nonzero(_UNIT_CORNERS[i] != _UNIT_CORNERS[j]) == 1]


@dataclass(frozen=True)
class Acquisition:
    held: tuple
    bore: tuple
    rim: tuple
    proximal_open: bool
    blocked_bore: bool


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _hull(points, tolerance_mm):
    """Positive-area CCW planar hull. A point or an edge has no footprint."""
    unique = sorted(set(map(tuple, points)))
    if len(unique) < 3:
        return None
    scale = max(map(abs, (component for point in unique for component in point)))
    tolerance_area = tolerance_mm * scale

    def chain(ordered):
        result = []
        for point in ordered:
            while len(result) >= 2 and _cross(np.subtract(result[-1], result[-2]),
                                               np.subtract(point, result[-1])) <= tolerance_area:
                result.pop()
            result.append(point)
        return result

    vertices = chain(unique)[:-1] + chain(reversed(unique))[:-1]
    return np.asarray(vertices) if len(vertices) >= 3 else None


def _section(corners, tolerance_mm):
    axial = corners[:, 2]
    if axial.min() > tolerance_mm or axial.max() < -tolerance_mm:
        return None
    points = list(corners[np.abs(axial) <= tolerance_mm, :2])
    for i, j in _EDGES:
        if min(axial[i], axial[j]) < -tolerance_mm and max(axial[i], axial[j]) > tolerance_mm:
            alpha = -axial[i] / (axial[j] - axial[i])
            points.append(corners[i, :2] + alpha * (corners[j, :2] - corners[i, :2]))
    return _hull(points, tolerance_mm)


def _radial_interval(poly):
    ends = np.roll(poly, -1, axis=0)
    edges = ends - poly
    inside = all(_cross(edge, -point) >= 0 for point, edge in zip(poly, edges, strict=True))
    if inside:
        low = 0.
    else:
        parameter = np.clip(-np.sum(poly * edges, axis=1) / np.sum(edges * edges, axis=1), 0, 1)
        low = float(np.linalg.norm(poly + parameter[:, None] * edges, axis=1).min())
    return low, float(np.linalg.norm(poly, axis=1).max())


def _open_disk(polygons, radius, tolerance_mm, check=None):
    """Whether an open subset of the disk survives the union of proximal sections.

    Sweep x slabs between polygon vertices, edge crossings and disk crossings.
    The vertical order of all boundary functions is fixed within each slab.
    A gap at any interior column has positive area, and testing every slab
    avoids a sampling assumption about the size or location of the gap.
    """
    if not polygons:
        return True
    critical = {-radius, radius}
    edges = [(point, end - point) for poly in polygons
             for point, end in zip(poly, np.roll(poly, -1, axis=0), strict=True)]
    for point, delta in edges:
        critical.add(float(point[0]))
        a = float(delta @ delta)
        b = float(point @ delta)
        c = float(point @ point) - radius * radius
        discriminant = b * b - a * c
        if discriminant >= 0.:
            root = math.sqrt(discriminant)
            for t in ((-b - root) / a, (-b + root) / a):
                if 0. < t < 1.:
                    critical.add(float(point[0] + t * delta[0]))
    for index, ((p, d), (q, e)) in enumerate(combinations(edges, 2)):
        if check is not None and index % 128 == 0:
            check()
        determinant = _cross(d, e)
        if determinant == 0.:
            continue
        t, u = _cross(q - p, e) / determinant, _cross(q - p, d) / determinant
        if 0. < t < 1. and 0. < u < 1.:
            critical.add(float(p[0] + t * d[0]))

    columns = sorted(x for x in critical if -radius <= x <= radius)
    for left, right in zip(columns, columns[1:]):
        if right - left <= tolerance_mm:
            continue
        x = left + .5 * (right - left)
        top = math.sqrt(max(0., radius * radius - x * x))
        intervals = []
        for poly in polygons:
            levels = [float(a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0]))
                      for a, b in zip(poly, np.roll(poly, -1, axis=0), strict=True)
                      if min(a[0], b[0]) < x < max(a[0], b[0])]
            if len(levels) >= 2 and min(levels) < top and max(levels) > -top:
                intervals.append((max(-top, min(levels)), min(top, max(levels))))
        lower = -top
        for start, stop in sorted(intervals):
            if start > lower + tolerance_mm:
                return True
            lower = max(lower, stop)
        if lower < top - tolerance_mm:
            return True
    return False


def _mouth_frame(mouth, pose, quaternion):
    matrix = Rotation.from_quat(quaternion).as_matrix()
    direction = np.subtract(mouth.end, mouth.start).astype(float)
    direction /= np.linalg.norm(direction)
    origin = np.asarray(pose, dtype=float) + matrix @ np.asarray(mouth.end)
    if np.array_equal(direction, [0., 0., 1.]):
        return origin, matrix
    # The aperture is circular. Any orthonormal pair normal to the axis
    # describes the same disc as it follows the authored tool profile.
    perpendicular = np.cross(direction, np.eye(3)[np.argmin(np.abs(direction))])
    perpendicular /= np.linalg.norm(perpendicular)
    axes = np.column_stack((perpendicular, np.cross(direction, perpendicular), direction))
    return origin, matrix @ axes


def classify(mouth, pose_ras, quaternion, axes_ras, solids, *, check=None):
    """Use accepted source IDs and current RAS centres. ``solids`` includes blockers.

    Axes are the three voxel edge vectors in RAS, represented as rows. The
    accepted shifted/deformed cells share those axes and translate by their
    solved displacements. Supply each row as (source_id, centre_ras, eligible).
    """
    origin, rotation = _mouth_frame(mouth, pose_ras, quaternion)
    corners_local = _UNIT_CORNERS @ np.asarray(axes_ras, dtype=float) @ rotation
    extent = np.max(np.abs(corners_local), axis=0)
    tolerance_mm = 128. * math.ulp(1.) * max(mouth.outer_radius_mm, float(extent.max()))
    bore, rim, proximal = set(), set(), []
    blocked_bore = False
    for cell, center, eligible in solids:
        local = (np.asarray(center) - origin) @ rotation
        if abs(local[2]) > extent[2] + tolerance_mm:
            continue
        if np.any(np.abs(local[:2]) > extent[:2] + mouth.outer_radius_mm + tolerance_mm):
            continue
        corners = corners_local + local
        footprint = _section(corners, tolerance_mm)
        if footprint is None:
            continue
        near, far = _radial_interval(footprint)
        touches_bore = near < mouth.inner_radius_mm - tolerance_mm
        blocked_bore = blocked_bore or (touches_bore and not eligible)
        if touches_bore and corners[:, 2].min() < -tolerance_mm:
            proximal.append(footprint)
        if eligible:
            if touches_bore:
                bore.add(cell)
            if near < mouth.outer_radius_mm - tolerance_mm and far > mouth.inner_radius_mm + tolerance_mm:
                rim.add(cell)
    open_proximally = _open_disk(proximal, mouth.inner_radius_mm, tolerance_mm, check)
    held = tuple(sorted(bore)) if bore and rim and open_proximally and not blocked_bore else ()
    return Acquisition(held, tuple(sorted(bore)), tuple(sorted(rim)), open_proximally, blocked_bore)


def current_solids(engine, mouth_origin, outer_radius, axes):
    """Find nearby accepted owners, then locate each solid in physical space."""
    half_diagonal = float(np.linalg.norm(_UNIT_CORNERS @ axes, axis=1).max())
    # One half diagonal bounds a cell's support and the other bounds rounding
    # its current continuous centre to the accepted occupancy grid.
    cover = engine.cells(mouth_origin, mouth_origin, outer_radius + 2. * half_diagonal)
    owner = engine.occupancy()
    ids = owner.material_ids(cover)
    if not ids:
        return []

    holds = list(engine.state['holds'].values())
    withheld = {cell for hold in holds for cell in hold['cells']}
    rigid = {cell for hold in (*holds, *engine.state.get('detachedFragments', ()))
             if 'target' not in hold for cell in hold['cells']}
    body_ownership = getattr(engine, '_operative_body_for_cell', {})
    if body_ownership:
        bodies = engine.state['operativeExposureV1']['bodies']
        moved_bodies = {name for name, body in bodies.items() if not _at_rest(body)}
        rigid.update(cell for cell in ids if body_ownership.get(cell) in moved_bodies)

    local_ids = [cell for cell in ids if cell not in rigid]
    result = []
    if local_ids:
        centres = engine.scene.points(local_ids)
        shift = active_map(engine)
        if shift is not None:
            centres += shift.displacement_mm(local_ids)
        local = local_deformation(engine) or {}
        centres += np.asarray([local.get(str(cell), (0., 0., 0.)) for cell in local_ids])
        excluded = withheld | engine._protected_ids | set(engine.state['removed'])
        labels = engine.scene.labels.ravel()
        result.extend((cell, centre, cell not in excluded and
                       engine.by_label[int(labels[cell])]['material'] in ('soft_tissue', 'tumor'))
                      for cell, centre in zip(local_ids, centres, strict=True))

    # A transported body or detached fragment may have a different orientation
    # or a folded footprint. Its accepted raster can block the inlet, without
    # authorizing suction purchase on a source cube in an unrelated rest pose.
    if rigid.intersection(ids):
        occupied = [int(dest) for dest in cover if rigid.intersection(owner.material_ids([dest]))]
        if occupied:
            result.extend((-(dest + 1), centre, False)
                          for dest, centre in zip(occupied, engine.scene.points(occupied), strict=True))
    return result


def _capsule_covers_bore(a, b, radius, mouth_radius):
    """Positive-area intersection of a declared object capsule and the bore."""
    delta = b - a

    def distance_and_slope(fraction):
        point = a + fraction * delta
        radial = math.hypot(*point[:2])
        outside = max(0., radial - mouth_radius)
        distance = math.hypot(point[2], outside)
        slope = point[2] * delta[2]
        if outside:
            slope += outside * float(point[:2] @ delta[:2]) / radial
        return distance, slope

    first, opening = distance_and_slope(0.)
    last, closing = distance_and_slope(1.)
    guard = radius - 128. * math.ulp(1.) * max(radius, mouth_radius)
    if first < guard or last < guard:
        return True
    if opening >= 0. or closing <= 0.:
        return False
    low, high = 0., 1.
    for _ in range(53):
        middle = low + (high - low) / 2.
        distance, slope = distance_and_slope(middle)
        if distance < guard:
            return True
        if slope < 0.:
            low = middle
        else:
            high = middle
    return False


def _covered_by_objects(engine, origin, rotation, mouth_radius):
    from .surgical_operative_exposure import object_envelopes

    for obj in engine.state.get('operativeExposureV1', {}).get('objects', []):
        if obj['status'] == 'retrieved':
            continue
        for a, b, radius, _ in object_envelopes(engine, obj):
            if _capsule_covers_bore((a - origin) @ rotation, (b - origin) @ rotation, radius, mouth_radius):
                return True
    return False


def contacts(engine, pose, quaternion):
    mouth = frazier_suction_mouth()
    origin, rotation = _mouth_frame(mouth, pose, quaternion)
    if _covered_by_objects(engine, origin, rotation, mouth.inner_radius_mm):
        return []
    axes = engine.scene.affine[:3, :3].T
    solids = current_solids(engine, origin, mouth.outer_radius_mm, axes)
    return list(classify(mouth, pose, quaternion, axes, solids,
                         check=getattr(engine, '_transition_check', None)).held)
