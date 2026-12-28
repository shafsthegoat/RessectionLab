"""Source-owned, oriented mouth contact for the opt-in Frazier acquisition law.

The aperture is the circular working profile before display tessellation. A
hold requires positive-area bore and rim contact. An analytic open-footprint
query withholds acquisition if occupied material covers the proximal bore.
This model does not infer the quality of a pressure seal.

Under ``frazierContactRevision`` 2 (``purchase_with_reason``) the capture reads the contact state of the
exact open tube instead: intact tissue is eligible, and a grip that fails names the first failing condition.

Under removal field revision 2 with ``suctionAcquisitionMaterial:
'material-boundary-v1'`` (opt-in; absent, nothing changes) the aperture tests
the pia-clipped material that contact and the renderer use: each material
sub-sample of a clipped, exterior or edited cell is a cube of half-width
``rho`` (its contact-ball radius, ``min(h/2, phi)``) about its current centre,
and sub-samples outside the pia are not material. Whole unclipped cells keep
their box.
"""

from dataclasses import dataclass
from itertools import chain, combinations, product
import math

import numpy as np
from scipy.spatial.transform import Rotation

from . import reference_paths
from .surgical_brain_shift import active_map
from .surgical_exposure_geometry import _at_rest, local_deformation
from .surgical_tool_profiles import frazier_suction_mouth


_UNIT_CORNERS = np.asarray(list(product((-.5, .5), repeat=3)))
_EDGES = [(i, j) for i, j in combinations(range(8), 2)
          if np.count_nonzero(_UNIT_CORNERS[i] != _UNIT_CORNERS[j]) == 1]
_TETRA_EDGES = tuple(combinations(range(4), 2))


@dataclass(frozen=True)
class Acquisition:
    held: tuple
    bore: tuple
    rim: tuple
    proximal_open: bool
    blocked_bore: bool
    contact: bool = False   # only with ``diagnose``: any solid, eligible or not, reaches the mouth disc within the capture reach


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


def _section(corners, tolerance_mm, edges=_EDGES):
    axial = corners[:, 2]
    if axial.min() > tolerance_mm or axial.max() < -tolerance_mm:
        return None
    points = list(corners[np.abs(axial) <= tolerance_mm, :2])
    for i, j in edges:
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


def _slab_shadows_bore(corners, edges, reach, radius, tolerance_mm):
    """Does the convex solid project into the bore anywhere along the capture path?"""
    depth = corners[:, 2]
    if depth.min() > reach + tolerance_mm or depth.max() < -tolerance_mm:
        return False
    points = list(corners[(depth >= -tolerance_mm) & (depth <= reach + tolerance_mm), :2])
    for i, j in edges:
        for plane in (0., reach):
            if min(depth[i], depth[j]) < plane < max(depth[i], depth[j]):
                fraction = (plane - depth[i]) / (depth[j] - depth[i])
                points.append(corners[i, :2] + fraction * (corners[j, :2] - corners[i, :2]))
    if not points:
        return False
    radius += tolerance_mm
    polygon = _hull(points, 0.)
    if polygon is not None:
        return _radial_interval(polygon)[0] <= radius
    # A numerically thin shadow cannot establish clearance by its area alone.
    # Its extreme projected points bound the possible line or point contact.
    points = np.unique(points, axis=0)
    if np.any(np.linalg.norm(points, axis=1) <= radius):
        return True
    for first, last in combinations(points, 2):
        direction = last - first
        fraction = np.clip(-(first @ direction) / (direction @ direction), 0., 1.)
        if np.linalg.norm(first + fraction * direction) <= radius:
            return True
    return False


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


def _mesh_open_disk(polygons, radius, tolerance_mm, check=None):
    """The same vertical-slab union test for the many sections of mapped tetrahedra."""
    if len(polygons) < 12:
        return _open_disk(polygons, radius, tolerance_mm, check)
    first = np.concatenate(polygons)
    last = np.concatenate([np.roll(p, -1, axis=0) for p in polygons])
    groups = np.cumsum([0] + [len(p) for p in polygons[:-1]])
    delta = last - first
    low, high = np.minimum(first, last), np.maximum(first, last)
    critical = {-radius, radius, *first[:, 0]}
    lengths = np.einsum('ij,ij->i', delta, delta)
    linear = np.einsum('ij,ij->i', first, delta)
    constant = np.einsum('ij,ij->i', first, first) - radius * radius
    discs = linear * linear - lengths * constant
    valid = (discs >= 0) & (lengths > 0)
    for sign in (-1, 1):
        t = (-linear[valid] + sign * np.sqrt(discs[valid])) / lengths[valid]
        critical.update((first[valid, 0] + t * delta[valid, 0])[(t > 0) & (t < 1)])
    # Only pairs with overlapping bounds can cross strictly inside both edges.
    # Working one edge at a time bounds memory even at eight samples per axis.
    for i in range(len(delta) - 1):
        if check is not None and i % 128 == 0:
            check()
        j = i + 1
        mask = ((low[i, 0] < high[j:, 0]) & (low[j:, 0] < high[i, 0])
                & (low[i, 1] < high[j:, 1]) & (low[j:, 1] < high[i, 1]))
        eligible = j + np.flatnonzero(mask)
        if not len(eligible):
            continue
        dx, dy = delta[i]
        ex, ey = delta[eligible].T
        det = dx * ey - dy * ex
        keep = det != 0.
        qx, qy = (first[eligible[keep]] - first[i]).T
        t = (qx * ey[keep] - qy * ex[keep]) / det[keep]
        u = (qx * dy - qy * dx) / det[keep]
        critical.update((first[i, 0] + t * dx)[(t > 0.) & (t < 1.) & (u > 0.) & (u < 1.)])
    columns = sorted(x for x in critical if -radius <= x <= radius)
    for i, (left, right) in enumerate(zip(columns, columns[1:])):
        if check is not None and i % 64 == 0:
            check()
        if right - left <= tolerance_mm:
            continue
        x = left + .5 * (right - left)
        top = math.sqrt(max(0., radius * radius - x * x))
        spans = (low[:, 0] < x) & (x < high[:, 0])
        y = np.zeros(len(first))
        y[spans] = first[spans, 1] + (x - first[spans, 0]) * delta[spans, 1] / delta[spans, 0]
        ymin = np.minimum.reduceat(np.where(spans, y, np.inf), groups)
        ymax = np.maximum.reduceat(np.where(spans, y, -np.inf), groups)
        use = (ymin < top) & (ymax > -top)
        lower = -top
        for a, b in sorted(zip(ymin[use], ymax[use])):
            if a > lower + tolerance_mm:
                return True
            lower = max(lower, b)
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


def classify(mouth, pose_ras, quaternion, axes_ras, solids, *, check=None, tetrahedra=(), samples=None,
             capture_mm=0., diagnose=False):
    """Use accepted source IDs and current RAS centres. ``solids`` includes blockers.

    Axes are the three voxel edge vectors in RAS, represented as rows. The
    accepted shifted/deformed cells share those axes and translate by their
    solved displacements. Supply each row as (source_id, centre_ras, eligible).
    ``diagnose`` (with a capture reach) also reports ``contact``: whether any solid reaches the mouth.
    """
    origin, rotation = _mouth_frame(mouth, pose_ras, quaternion)
    corners_local = _UNIT_CORNERS @ np.asarray(axes_ras, dtype=float) @ rotation
    extent = np.max(np.abs(corners_local), axis=0)
    tolerance_mm = 128. * math.ulp(1.) * max(mouth.outer_radius_mm, float(extent.max()))
    def whole_cells():
        for cell, center, eligible in solids:
            local = (np.asarray(center) - origin) @ rotation
            if -extent[2] - tolerance_mm <= local[2] <= extent[2] + capture_mm + tolerance_mm and np.all(
                    np.abs(local[:2]) <= extent[:2] + mouth.outer_radius_mm + tolerance_mm):
                yield cell, corners_local + local, eligible, _EDGES, None

    bore, rim, proximal = set(), set(), []
    blocked_bore = contact = False
    for cell, corners, eligible, edges, bit in chain(whole_cells(), tetrahedra):
        if diagnose and not contact:
            contact = _slab_shadows_bore(corners, edges, capture_mm, mouth.outer_radius_mm, tolerance_mm)
        if capture_mm and not eligible:
            blocked_bore |= _slab_shadows_bore(corners, edges, capture_mm, mouth.inner_radius_mm, tolerance_mm)
            continue
        actual = _section(corners, tolerance_mm, edges)
        if capture_mm and actual is not None and _radial_interval(actual)[0] < mouth.inner_radius_mm - tolerance_mm:
            if corners[:, 2].min() < -tolerance_mm:
                proximal.append(actual)
        footprint = _section(corners - (0., 0., capture_mm), tolerance_mm, edges) if capture_mm else actual
        if footprint is None:
            continue
        near, far = _radial_interval(footprint)
        touches_bore = near < mouth.inner_radius_mm - tolerance_mm
        blocked_bore = blocked_bore or (touches_bore and not eligible)
        if not capture_mm and touches_bore and corners[:, 2].min() < -tolerance_mm:
            proximal.append(footprint)
        if eligible:
            touches_rim = near < mouth.outer_radius_mm - tolerance_mm and far > mouth.inner_radius_mm + tolerance_mm
            if touches_bore:
                bore.add(cell)
            if touches_rim:
                rim.add(cell)
            if samples is not None:
                for role, touches in (('bore', touches_bore), ('rim', touches_rim)):
                    if touches:
                        if bit is None:
                            samples[role][cell] = None
                        else:
                            samples[role].setdefault(cell, set()).add(bit)
    open_query = (_mesh_open_disk if samples is not None and not reference_paths.use_reference('cut-aperture-sweep')
                  else _open_disk)
    open_proximally = open_query(proximal, mouth.inner_radius_mm, tolerance_mm, check)
    held = tuple(sorted(bore)) if bore and rim and open_proximally and not blocked_bore else ()
    return Acquisition(held, tuple(sorted(bore)), tuple(sorted(rim)), open_proximally, blocked_bore, bool(contact))


def current_solids(engine, mouth_origin, outer_radius, axes, extra_ids=()):
    """Find nearby accepted owners, then locate each solid in physical space."""
    half_diagonal = float(np.linalg.norm(_UNIT_CORNERS @ axes, axis=1).max())
    # One half diagonal bounds a cell's support and the other bounds rounding
    # its current continuous centre to the accepted occupancy grid.
    cover = engine.cells(mouth_origin, mouth_origin, outer_radius + 2. * half_diagonal)
    owner = engine.occupancy()
    ids = owner.material_ids(cover)
    if len(extra_ids):
        ids = sorted(set(ids).union(map(int, extra_ids)))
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


def _capsule_covers_bore(a, b, radius, mouth_radius, capture_mm=0.):
    """Check an object capsule against the inlet disk or the full capture cylinder."""
    delta = b - a

    def distance_and_slope(fraction):
        point = a + fraction * delta
        radial = math.hypot(*point[:2])
        outside = max(0., radial - mouth_radius)
        axial = point[2] - min(max(0., point[2]), capture_mm) if capture_mm else point[2]
        distance = math.hypot(axial, outside)
        slope = axial * delta[2]
        if outside:
            slope += outside * float(point[:2] @ delta[:2]) / radial
        return distance, slope

    first, opening = distance_and_slope(0.)
    last, closing = distance_and_slope(1.)
    tolerance = 128. * math.ulp(1.) * max(radius, mouth_radius)
    guard = radius + tolerance if capture_mm else radius - tolerance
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


def _covered_by_objects(engine, origin, rotation, mouth_radius, capture_mm=0.):
    from .surgical_operative_exposure import object_envelopes

    for obj in engine.state.get('operativeExposureV1', {}).get('objects', []):
        if obj['status'] == 'retrieved':
            continue
        for a, b, radius, _ in object_envelopes(engine, obj):
            if _capsule_covers_bore((a - origin) @ rotation, (b - origin) @ rotation, radius, mouth_radius, capture_mm):
                return True
    return False


MATERIAL = 'material-boundary-v1'


def material_enabled(field):
    """The removal field declares the pia-clipped acquisition material (suctionAcquisitionMaterial)."""
    return (field is not None and field['revision'] == 2
            and field['declaration'].get('suctionAcquisitionMaterial') == MATERIAL)


def polytope_material(field):
    """Under ``pia-clipped-v3`` the acquisition material is the drawn polytopes, not sub-sample boxes."""
    return material_enabled(field) and field['declaration'].get('materialBoundary') == 'pia-clipped-v3'


_pair_edges_memo = {}


def _pair_edges(count):
    """All vertex pairs: the section of a convex hull is the hull of its crossing points."""
    if count not in _pair_edges_memo:
        _pair_edges_memo[count] = tuple(combinations(range(count), 2))
    return _pair_edges_memo[count]


def _polytope_entries(engine, cells, origin, rotation, reach, radius, eligible):
    """v3: classify entries (owner, local vertices, eligible, edges, bit) of the drawn polytopes of ``cells``."""
    from . import surgical_material_boundary as boundary
    if not cells:
        return []
    polys = boundary.polytopes(engine, origin, origin + reach * rotation[:, 2], radius + 1e-6, sources=cells)
    entries = []
    for owner, bit, rows, count in zip(polys.owners.tolist(), polys.bits.tolist(), polys.vertices,
                                       polys.counts.tolist(), strict=True):
        entries.append((owner, (rows[:count] - origin) @ rotation, eligible[owner], _pair_edges(count), bit))
    return entries


def _material_rows(engine, field, sources):
    """(masks (k, n^3), half-widths (k, n^3)) of the pia-clipped material of source cells."""
    from . import surgical_material_boundary as boundary, surgical_removal_field as removal
    frame = removal._frame(engine, field['declaration']['subSamplesPerAxis'])
    masks, rho = boundary.current_masks_and_radii(engine, field, frame, list(map(int, sources)))
    return frame, masks & (rho > 0.), rho


def _split_whole(engine, field, solids, origin, rotation, axes, reach=0.):
    """Material mode: replace whole boxes of clipped, exterior or edited cells by their material sub-cubes.

    Under ``pia-clipped-v3`` they are replaced by their drawn polytopes instead.
    """
    from . import surgical_material_boundary as boundary
    ids = [cell for cell, _, _ in solids if cell >= 0]
    if not ids:
        return solids, []
    status = boundary.table(engine).status(ids)
    edited = set(map(int, field['cells'])) | set(field['emptied'])
    split = {cell for cell, code in zip(ids, status)
             if code in (boundary.CLIPPED, boundary.EXTERIOR) or cell in edited}
    if not split:
        return solids, []
    if polytope_material(field):
        whole = [(cell, centre, eligible) for cell, centre, eligible in solids if cell not in split]
        eligible = {cell: admits for cell, _, admits in solids if cell in split}
        return whole, _polytope_entries(engine, sorted(split), origin, rotation, reach,
                                        frazier_suction_mouth().outer_radius_mm, eligible)
    order = sorted(split)
    frame, masks, rho = _material_rows(engine, field, order)
    row = {cell: i for i, cell in enumerate(order)}
    lengths = np.linalg.norm(axes, axis=1)
    units = axes / lengths[:, None]
    offsets = frame.offsets @ np.asarray(axes, dtype=float)  # sub-sample centre offsets from the cell centre (RAS)
    whole, cubes = [], []
    for cell, centre, eligible in solids:
        if cell not in split:
            whole.append((cell, centre, eligible))
            continue
        i = row[cell]
        for bit in np.flatnonzero(masks[i]).tolist():
            corners = np.asarray(centre) + offsets[bit] + (_UNIT_CORNERS * (2. * rho[i, bit])) @ units
            cubes.append((cell, (corners - origin) @ rotation, eligible, _EDGES, int(bit)))
    return whole, cubes


def _shrink_material_boxes(engine, field, owners, corners, bits):
    """Material mode: keep transported sub-sample boxes of material only, scaled about their centre to rho."""
    if not len(owners):
        return owners, corners, bits
    order = sorted(set(map(int, owners)))
    frame, masks, rho = _material_rows(engine, field, order)
    row = np.searchsorted(np.asarray(order), owners)
    keep = masks[row, bits]
    h = float(np.max(frame.spacing)) / frame.n
    scale = rho[row, bits][keep] / (h / 2.)
    boxes = corners[keep]
    centre = boxes.mean(axis=1, keepdims=True)
    return owners[keep], centre + (boxes - centre) * scale[:, None, None], bits[keep]


def _retained_mouth_solids(engine, mouth, origin, rotation, axes, field, transport, patch, near, reach=0.,
                           *, seated=False):
    """Resolve mouth support in the same mapped tetrahedra as cut-wall contact.

    Existing protected and rigid blockers remain conservative. A partial owner
    outside the supported mechanical domain cannot establish a whole-cell grip.
    The seated law keeps whole intact owners and distinguishes an invalid carrier from other failures.
    """
    from . import surgical_removal_field as removal

    solids = current_solids(engine, origin, mouth.outer_radius_mm + reach, axes, near)
    if reach:
        from .surgical_frazier_contact import evidence_overlaps

        protected = evidence_overlaps(engine)
        solids = [(cell, centre, admits and cell not in protected) for cell, centre, admits in solids]
    eligible = {cell: admits for cell, _, admits in solids if cell >= 0}
    resolved = set(patch) - set(near)
    unresolved = set(near) if reach else set()
    frame = removal._frame(engine, field['declaration']['subSamplesPerAxis'])
    tetrahedra = []
    radius = mouth.outer_radius_mm
    tol = 128. * math.ulp(1.) * max(radius, *(float(v) for v in frame.spacing))
    for supported, owners, world, bits, invalid in removal._retained_boxes(
            transport, frame, field, near, with_sample_ids=True, with_invalid_ids=True):
        if len(invalid):
            # A folded or collapsed carrier within the conservative mouth cover
            # cannot establish either an open proximal bore or a load-bearing rim.
            return 'FOLDED_CARRIER' if seated else None
        resolved.update(supported)
        unresolved.difference_update(supported)
        if polytope_material(field):
            # v3: the supported owners enter as their drawn polytopes (mapped by the same transport).
            tetrahedra.extend(_polytope_entries(engine, sorted(set(map(int, owners)) & set(eligible)), origin,
                                                rotation, reach, radius, eligible))
            continue
        if material_enabled(field):
            owners, world, bits = _shrink_material_boxes(engine, field, owners, world, bits)
        corners = (world - origin) @ rotation
        low, high = corners.min(axis=1), corners.max(axis=1)
        meets = ((low[:, 2] <= reach + tol) & (high[:, 2] >= -tol)
                 & (low[:, :2] <= radius + tol).all(axis=1)
                 & (high[:, :2] >= -radius - tol).all(axis=1))
        for owner, box, bit in zip(owners[meets], corners[meets], bits[meets], strict=True):
            if owner in eligible:
                tetrahedra.extend((int(owner), tetra, eligible[owner], _TETRA_EDGES, int(bit))
                                  for tetra in box[removal._TETRAHEDRA])
    if unresolved:
        return 'UNRESOLVED_CARRIER' if seated else None
    if seated:
        whole = [(cell, center, admits and str(cell) not in field['cells'])
                 for cell, center, admits in solids if cell not in resolved]
    else:
        whole = [(cell, center, admits and not reach and str(cell) not in field['cells'])
                 for cell, center, admits in solids if not admits or cell not in resolved]
    if material_enabled(field):
        whole, cubes = _split_whole(engine, field, whole, origin, rotation, axes, reach)
        tetrahedra.extend(cubes)
    return whole, tetrahedra


def purchase_with_reason(engine, pose, quaternion, *, hand=None, regrip_blocked=False):
    """``frazierContactRevision`` 2: grip on the contact state of the exact open tube, with the reason when none.

    ``(held, footprint, reason class, reason code)``, the class and code None when held. The decision
    order: an object over the bore, then the retained material within the outer radius plus the capture
    reach of the mouth disc (every retained cell, intact or cut, at its transported position inside the
    Hex8 patch and at its current position outside it), then the first failing condition of ``classify``.
    The tip's own working contact is not a refusal: the tube law stops the tube against tissue, and
    the rim seating on it is what captures.
    """
    from . import surgical_frazier_contact as frazier, surgical_removal_field as removal

    mouth = frazier_suction_mouth()
    origin, rotation = _mouth_frame(mouth, pose, quaternion)
    axes = engine.scene.affine[:3, :3].T
    reach = frazier.REACH_MM
    if _covered_by_objects(engine, origin, rotation, mouth.inner_radius_mm, reach):
        return [], None, 'covered-by-object', 'OBJECT_COVERS_BORE'
    if regrip_blocked:
        return [], None, 'regrip-blocked', 'REGRIP_BLOCKED_AFTER_TEAR'
    field = removal.state(engine)
    # Intact cells too (edited_only=False): the capture law no longer sees only cut material.
    transport, patch, near = removal._cut_transport(engine, field, origin, origin + reach * rotation[:, 2],
                                                    mouth.outer_radius_mm, edited_only=False)
    whole_cell_field = {'revision': 0, 'declaration': {'subSamplesPerAxis': 1}, 'cells': {}}
    resolved = _retained_mouth_solids(engine, mouth, origin, rotation, axes, field or whole_cell_field,
                                      transport, patch, near, reach, seated=True)
    if isinstance(resolved, str):
        return [], None, 'bore-blocked', resolved
    solids, tetrahedra = resolved
    samples = {'bore': {}, 'rim': {}}
    result = classify(mouth, pose, quaternion, axes, solids, check=getattr(engine, '_transition_check', None),
                      tetrahedra=tetrahedra, samples=samples, capture_mm=reach, diagnose=True)
    if result.held:
        if hand is not None:
            from . import surgical_tissue_mechanics_v4 as hex4
            if not hex4.can_carry_hold(engine, hand, result.held, pose):
                return [], None, 'bore-blocked', 'HOLD_OUTSIDE_SUPPORTED_DOMAIN'
        footprint = {role: {str(c): sorted(bits) if bits is not None else None for c, bits in rows.items()}
                     for role, rows in samples.items()}
        return list(result.held), footprint, None, None
    # No grip: the first failing condition. A rim implies contact, and the grip is the conjunction of the
    # rest, so the last case is the proximal bore.
    if not result.contact:
        return [], None, 'no-contact', 'NO_MATERIAL_WITHIN_REACH'
    if not result.rim:
        return [], None, 'rim-not-seated', 'NO_ELIGIBLE_MATERIAL_AT_RIM'
    if not result.bore:
        return [], None, 'bore-not-facing', 'NO_ELIGIBLE_MATERIAL_AT_BORE'
    if result.blocked_bore:
        return [], None, 'bore-blocked', 'INELIGIBLE_MATERIAL_AT_BORE'
    return [], None, 'proximal-covered', 'MATERIAL_COVERS_PROXIMAL_BORE'


def purchase(engine, pose, quaternion, *, slot=None):
    """Eligible source owners and their initial bore/rim footprint under the shared cut law."""
    mouth = frazier_suction_mouth()
    origin, rotation = _mouth_frame(mouth, pose, quaternion)
    axes = engine.scene.affine[:3, :3].T
    from . import (surgical_frazier_contact as frazier, surgical_removal_field as removal,
                   surgical_tissue_mechanics_v3 as mechanics)

    if slot is not None and frazier.exact_tube(engine, slot):
        hand = next((key for key, row in engine.state['slots'].items() if row is slot), None)
        return purchase_with_reason(engine, pose, quaternion, hand=hand)[:2]
    tetrahedra = ()
    samples = None
    reach = frazier.REACH_MM if slot is not None and frazier.enabled(engine, slot) else 0.
    if _covered_by_objects(engine, origin, rotation, mouth.inner_radius_mm, reach):
        return [], None
    if reach:
        actual = {'position': pose, 'quaternion': quaternion}
        if frazier.stationary_working(engine, engine.tools[slot['instrument']], engine.parameters(slot), actual):
            return [], None
    field = removal.state(engine)
    if field is not None and mechanics.cut_transport_enabled(engine):
        transport, patch, near = removal._cut_transport(engine, field, origin, origin + reach * rotation[:, 2],
                                                        mouth.outer_radius_mm, edited_only=bool(reach))
        if reach and not len(near):
            return [], None
        resolved = _retained_mouth_solids(engine, mouth, origin, rotation, axes, field, transport, patch, near, reach)
        if resolved is None:
            return [], None
        solids, tetrahedra = resolved
        samples = {'bore': {}, 'rim': {}}
    else:
        solids = current_solids(engine, origin, mouth.outer_radius_mm, axes)
        if material_enabled(field):
            solids, tetrahedra = _split_whole(engine, field, solids, origin, rotation, axes, reach)
            samples = {'bore': {}, 'rim': {}}
    held = list(classify(mouth, pose, quaternion, axes, solids, check=getattr(engine, '_transition_check', None),
                         tetrahedra=tetrahedra, samples=samples, capture_mm=reach).held)
    footprint = None
    if held and samples is not None:
        footprint = {role: {str(c): sorted(bits) if bits is not None else None for c, bits in rows.items()}
                     for role, rows in samples.items()}
    return held, footprint


def contacts(engine, pose, quaternion):
    return purchase(engine, pose, quaternion)[0]
