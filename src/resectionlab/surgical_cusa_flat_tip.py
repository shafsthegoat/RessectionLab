"""Opt-in flat-faced CUSA tip law (removal field revision 2, ``cusaTipRevision: 2``).

What it answers: where the ultrasonic aspirator's metal is and where it takes
tissue, with no hidden reach. The tip is the open end of a tube:

* Geometry. A solid cylinder of outer radius ``Ro`` (catalogue profile
  ``cusa_flat_tip``, 2 mm outer diameter, assumed) whose FLAT end face lies in
  the tool's z = 0 plane at the slot position, axis tool +Z. The bore (inner
  diameter from the published 1.14-1.9 mm range) is closed for collision; it is
  the mouth disc for suction and irrigation. There is no ball and no cap.
* Contact. Material is the removal field's retained sub-samples, each a ball of
  radius ``rho`` about its centre (``h/2``, or less where the pia-clipped
  material boundary cuts it). The ball centres follow the tissue mechanics
  cut-boundary transport by source owner where it is declared. A powered move
  stops at the last pose where no ball penetrates the cylinder deeper than it
  did at the start of the move, so the face stops on the material surface.
* Removal. Fragmentation happens only when fragmentable or spared material
  lies within the stroke ``s`` of the face, and then only in the zone ahead of
  the face:
  ``0 <= z <= s + d`` and ``r <= Ro`` (a sub-sample is in it when its material
  ball meets it, so its centre is within ``s + d + rho`` of the face plane and
  ``Ro + rho`` of the axis), with ``s = stroke x amplitude`` (stroke
  up to 0.355 mm at 23 kHz, sourced; the amplitude mapping is assumed) and
  ``d = suction draw x aspiration`` (compliant tissue drawn into the mouth,
  assumed, at most 0.5 mm). Eligible sub-samples go nearest the face first and
  are paid from the unchanged V4 capacity law and selectivity. Vessel walls,
  dura and membranes in the zone keep V4's dwell dose and failure.
* No numerical margin. One substep fragments at most the zone depth; the next
  substep's pose may advance into what was taken. If the capacity-limited
  advance stalls the tool, that is the answer of this law.

All arithmetic is elementwise NumPy in a fixed order; allocation stays exact
rational arithmetic (surgical_removal_field.carve).
"""
from __future__ import annotations

import math

import numpy as np
from scipy.spatial.transform import Rotation

from . import reference_paths
from . import surgical_removal_field as rf
from .surgical_tool_profiles import CUSA_FLAT_TIP_EXACT_LENGTH_MM, PROFILE_INDEX

SCHEMA = 'resectionlab.cusa-flat-tip.v2'
# The distal cylinder z in [-12, 0] mm is tested exactly; the profile's shaft
# capsule (radius Ro from z = -40 to z = -12) covers the tube behind it.
CONTACT_EPSILON_MM = 1e-6
_BISECTION_STEPS = 40
_GOLDEN = (math.sqrt(5.) - 1.) / 2.
_SWEEP_STEPS = 40
# RESECTIONLAB_REFERENCE_PATHS name: rebuild the transport owner set on every gather.
PATCH_SET = 'flat-tip-patch-set'


def enabled(engine):
    field = rf.state(engine)
    return field is not None and field['revision'] == rf.REVISION_2


def declaration(engine):
    return rf.state(engine)['declaration']


def outer_radius(engine):
    return .5 * declaration(engine)['tipOuterDiameterMm']


def inner_radius(engine):
    return .5 * declaration(engine)['tipInnerDiameterMm']


def exact_length(engine):
    return CUSA_FLAT_TIP_EXACT_LENGTH_MM


def profile_index():
    return PROFILE_INDEX['cusa_flat_tip']


def zone_depth(engine, amplitude, aspiration):
    """(stand-off s, suction draw d) in mm for one application's settings."""
    d = declaration(engine)
    return d['tipStrokeMm'] * float(amplitude), d['suctionDrawMm'] * float(aspiration)


def axis_of(quaternion):
    return Rotation.from_quat(np.asarray(quaternion, dtype=float)).apply([0., 0., 1.])


def descriptor(engine, params):
    """The slot's flat-tip geometry for the viewer (contract section 1)."""
    from . import surgical_cusa_v4 as cusa_v4
    amplitude, aspiration, _, _ = cusa_v4.validate_parameters(params, cusa_v4.profile(engine))
    s, d = zone_depth(engine, amplitude, aspiration)
    return {'schema': SCHEMA, 'revision': 2, 'outerRadiusMm': outer_radius(engine),
            'innerRadiusMm': inner_radius(engine), 'faceLocal': [0., 0., 0.], 'axisLocal': [0., 0., 1.],
            'standOffMm': s, 'suctionDrawMm': d, 'zoneDepthMm': s + d,
            'exactLengthMm': exact_length(engine)}


# --- material samples -------------------------------------------------------

class Samples:
    """Retained material sub-samples near a query: one row per sample."""

    def __init__(self, sources, bits, centres, rho, codes, rows, row_sources, row_spatial, masks, n, row_centres=None):
        self.sources, self.bits, self.centres, self.rho, self.codes = sources, bits, centres, rho, codes
        self.rows = rows  # row of each sample in the per-(location, source) tables
        self.row_sources, self.row_spatial, self.masks = row_sources, row_spatial, masks
        self.n = n
        self.row_centres = row_centres  # (rows, n^3, 3) current centres of every sub-sample of each row

    def __len__(self):
        return len(self.sources)


def _patch_set(engine, transport, patch):
    """The owner ids of the cut transport as a set, kept while the same immutable owner array is current."""
    memo = engine.__dict__.get('_flat_tip_patch_set')
    patch = np.asarray(patch)
    if (memo is not None and memo[0] is transport and memo[1] is patch and not patch.flags.writeable
            and not reference_paths.use_reference(PATCH_SET)):
        return memo[2]
    result = frozenset(patch.tolist())
    engine.__dict__['_flat_tip_patch_set'] = (transport, patch, result)
    return result


def gather(engine, a, b, reach):
    """Retained sub-samples whose ball may come within ``reach`` of the segment a-b (current geometry).

    Raster owners are evaluated at each raster location; owners of the
    cut-boundary transport patch at their transported sub-sample centres when
    the owner map supports them (rf.plan's convention), including owners whose
    old raster carriers lie outside the cover.
    """
    from . import surgical_material_boundary as boundary
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n, count = frame.n, frame.count
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    cover = np.sort(np.asarray(engine.cells(a, b, reach), dtype=np.int64))
    spatial, sources = rf._pairs(engine, cover)
    transport, patch, near = rf._cut_transport(engine, field, a, b, reach, edited_only=False)
    patch_set = _patch_set(engine, transport, patch)
    rows_spatial, rows_source, mapped = [], [], set()
    for cell, source in zip(spatial, sources):
        if source in patch_set:
            if source in mapped:
                continue
            mapped.add(source)
        rows_spatial.append(cell)
        rows_source.append(source)
    for source in np.asarray(near).tolist():
        if source not in mapped:
            mapped.add(source)
            rows_spatial.append(source)
            rows_source.append(source)
    labels = engine.scene.labels.ravel()
    rows_source = np.asarray(rows_source, dtype=np.int64)
    rows_spatial = np.asarray(rows_spatial, dtype=np.int64)
    keep = labels[rows_source] > 0 if rows_source.size else np.zeros(0, bool)
    rows_source, rows_spatial = rows_source[keep], rows_spatial[keep]
    if not rows_source.size:
        empty = np.empty(0, dtype=np.int64)
        return Samples(empty, empty, np.empty((0, 3)), np.empty(0), empty, empty, empty, empty,
                       np.zeros((0, count), bool), n, np.zeros((0, count, 3)))
    masks, rho = boundary.current_masks_and_radii(engine, field, frame, rows_source.tolist())
    # Rest (raster) centres in RAS.
    scaled = frame.samples(rows_spatial)
    centres = frame.to_ras(scaled.reshape(-1, 3)).reshape(len(rows_source), count, 3)
    if transport is not None and len(mapped):
        moving = np.flatnonzero(np.isin(rows_source, list(mapped)) & np.isin(rows_source, np.asarray(patch)))
        if moving.size:
            owners = rows_source[moving]
            index = rf._source_indices(frame.shape, owners)[:, None, :] + frame.offsets[None]
            world, support = transport.points_ras(np.repeat(owners, count), index.reshape(-1, 3))
            world = world.reshape(len(owners), count, 3)
            supported = support.reshape(len(owners), count).all(axis=1) & np.isfinite(world).reshape(
                len(owners), -1).all(axis=1)
            centres[moving[supported]] = world[supported]
    table = rf._kind_table(engine)
    codes_row = table[labels[rows_source]]
    row, bit = np.nonzero(masks)
    return Samples(rows_source[row], bit.astype(np.int64), centres[row, bit], rho[row, bit], codes_row[row], row,
                   rows_source, rows_spatial, masks, n, centres)


def _gather_tube(engine, start, end, axis, radius, length, inflation):
    """Samples near the distal tube swept from start to end: one capsule per end along the axis."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    reach = radius + inflation + 1e-6
    first = gather(engine, start - length * axis, start, reach)
    if np.array_equal(start, end):
        return first
    # The translated tube lies within the capsule over the axis segment from
    # the rear of the start pose to the face of the end pose, widened by the
    # lateral part of the translation.
    delta = end - start
    lateral = float(np.linalg.norm(delta - (delta @ axis) * axis))
    rear = start - length * axis if (delta @ axis) >= 0 else end - length * axis
    front = end if (delta @ axis) >= 0 else start
    return gather(engine, rear, front, reach + lateral)


def _concat(a, b):
    if not len(b):
        return a
    if not len(a):
        return b
    return Samples(np.concatenate((a.sources, b.sources)), np.concatenate((a.bits, b.bits)),
                   np.concatenate((a.centres, b.centres)), np.concatenate((a.rho, b.rho)),
                   np.concatenate((a.codes, b.codes)), None, None, None, None, a.n)


# --- exact cylinder geometry --------------------------------------------------

def cylinder_gap(points, face, axis, radius, length):
    """Exact distance from points to the solid cylinder r <= radius, -length <= z <= 0 (0 inside).

    The optional native kernel (surgical_contact_native) returns the same bits;
    ``_cylinder_gap_reference`` is the reference.
    """
    from . import surgical_contact_native as native
    result = native.cylinder_gap(points, face, axis, radius, length)
    return result if result is not None else _cylinder_gap_reference(points, face, axis, radius, length)


def _cylinder_gap_reference(points, face, axis, radius, length):
    d = points - face
    z = d @ axis
    radial = d - z[:, None] * axis
    r = np.sqrt(np.sum(radial * radial, axis=1))
    dz = np.maximum(z, 0.) + np.maximum(-length - z, 0.)
    dr = np.maximum(r - radius, 0.)
    return np.sqrt(dz * dz + dr * dr)


def swept_gap(points, start, end, axis, radius, length):
    """Distance from points to the cylinder translated from start to end (convex in the parameter)."""
    start, end = np.asarray(start, float), np.asarray(end, float)
    if np.array_equal(start, end):
        return cylinder_gap(points, start, axis, radius, length)
    from . import surgical_contact_native as native
    result = native.swept_gap(points, start, end, axis, radius, length, _GOLDEN, _SWEEP_STEPS)
    if result is not None:
        return result
    return _swept_gap_reference(points, start, end, axis, radius, length)


def _swept_gap_reference(points, start, end, axis, radius, length):
    delta = end - start
    low = np.zeros(len(points))
    high = np.ones(len(points))

    def at(t):
        return cylinder_gap(points - t[:, None] * delta, start, axis, radius, length)
    for _ in range(_SWEEP_STEPS):
        first = high - _GOLDEN * (high - low)
        second = low + _GOLDEN * (high - low)
        better = at(first) <= at(second)
        high = np.where(better, second, high)
        low = np.where(better, low, first)
    ends = np.minimum(at(np.zeros(len(points))), at(np.ones(len(points))))
    return np.minimum(np.minimum(at(low), at(high)), ends)


def _rotation_inflation(q0, q1, reach):
    if np.array_equal(np.asarray(q0, float), np.asarray(q1, float)):
        return 0.
    rotations = Rotation.from_quat([q0, q1])
    angle = (rotations[1] * rotations[0].inv()).magnitude()
    return 2. * reach * math.sin(angle / 4.)


# --- contact ---------------------------------------------------------------------

def contact_limited_pose(engine, start, requested, quaternion):
    """Stop the powered flat tip where its face meets retained material; changes no state.

    Returns (pose, touching sources). Only V4-fragmentable and spared kinds stop
    the tip (V4's rule); other materials are left to the engine's guards.
    """
    from . import surgical_cusa_v4 as cusa_v4
    from .surgical_vessel_lumen import unchanged_state
    cusa_v4.profile(engine)
    start, requested = cusa_v4._position(start), cusa_v4._position(requested)
    axis = axis_of(quaternion)
    radius, length = outer_radius(engine), exact_length(engine)
    with unchanged_state(engine):
        samples = _gather_tube(engine, start, requested, axis, radius, length, 0.)
    stopping = (samples.codes >= 0) | (samples.codes == rf.SPARED_CODE)
    centres, rho = samples.centres[stopping], samples.rho[stopping]
    sources = samples.sources[stopping]
    if not len(centres):
        return requested.copy(), []
    initial = cylinder_gap(centres, start, axis, radius, length) - rho
    allowed = np.minimum(initial, 0.) - 1e-9

    def touching(point):
        gap = cylinder_gap(centres, point, axis, radius, length) - rho
        return sorted(set(sources[gap <= CONTACT_EPSILON_MM].tolist()))
    distance = float(np.linalg.norm(requested - start))
    spacing = float(engine.scene.spacing.min()) / samples.n / 2.
    steps = max(1, math.ceil(distance / spacing))
    from . import surgical_contact_native as native
    marched = native.contact_march(centres, rho, allowed, start, requested, axis, float(radius), float(length),
                                   steps, _BISECTION_STEPS)
    if marched is None:
        marched = _contact_march_reference(centres, rho, allowed, start, requested, axis, radius, length, steps)
    hit, low = marched
    return (low, touching(low)) if hit else (requested.copy(), touching(requested))


def _contact_march_reference(centres, rho, allowed, start, requested, axis, radius, length, steps):
    """(blocked, last free pose): march start -> requested in ``steps``, bisect the first blocked step."""
    def blocked(point):
        return bool(np.any(cylinder_gap(centres, point, axis, radius, length) - rho < allowed))
    low = start.copy()
    for index in range(1, steps + 1):
        high = start + (requested - start) * (index / steps)
        if blocked(high):
            for _ in range(_BISECTION_STEPS):
                mid = (low + high) / 2
                if blocked(mid):
                    high = mid
                else:
                    low = mid
            return True, low
        low = high
    return False, low


def swept_contacts(engine, start, q0, end, q1):
    """Sources of every material (all labels) touching the distal flat cylinder over one substep.

    Exact for translation; a rotation inflates the cylinder by its rigid
    angular travel bound (conservative), like the engine's swept capsules.
    """
    radius, length = outer_radius(engine), exact_length(engine)
    inflation = _rotation_inflation(q0, q1, math.hypot(radius, length))
    axis1 = axis_of(q1)
    samples = _gather_tube(engine, start, end, axis1, radius, length, inflation)
    if inflation:
        extra = _gather_tube(engine, start, start, axis_of(q0), radius, length, 0.)
        samples = _concat(samples, extra)
    if not len(samples):
        return set()
    gap = swept_gap(samples.centres, start, end, axis1, radius, length) - inflation
    if inflation:
        gap = np.minimum(gap, cylinder_gap(samples.centres, np.asarray(start, float), axis_of(q0), radius, length))
    return set(samples.sources[gap - samples.rho <= CONTACT_EPSILON_MM].tolist())


def pose_contacts(engine, position, quaternion):
    return swept_contacts(engine, position, quaternion, position, quaternion)


def face_gap(engine, position, quaternion):
    """Smallest material gap to the cylinder (mm, negative = penetration) and its source; analysis."""
    radius, length = outer_radius(engine), exact_length(engine)
    samples = _gather_tube(engine, position, position, axis_of(quaternion), radius, length, 2.)
    if not len(samples):
        return math.inf, None
    gap = cylinder_gap(samples.centres, np.asarray(position, float), axis_of(quaternion), radius, length) - samples.rho
    at = int(np.argmin(gap))
    return float(gap[at]), int(samples.sources[at])


# --- removal zone ------------------------------------------------------------------

def plan(engine, position, quaternion, amplitude, aspiration):
    """Eligible sub-samples in the zone ahead of the face, as an rf.Plan, and the spared contacts."""
    position = np.asarray(position, dtype=float)
    axis = axis_of(quaternion)
    radius = outer_radius(engine)
    s, d = zone_depth(engine, amplitude, aspiration)
    depth = s + d
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    h = float(np.max(frame.spacing)) / frame.n
    from . import surgical_material_boundary as boundary
    front = boundary.front_law(engine)
    # pia-clipped-v2 lowers phi_uncut within its clamp of the carved solid: gather that far.
    reach = radius + (boundary.table(engine).clamp if front else 0.) + 1e-6
    samples = gather(engine, position, position + depth * axis, reach)
    offsets = samples.centres - position
    z = offsets @ axis
    radial = offsets - z[:, None] * axis
    r = np.sqrt(np.sum(radial * radial, axis=1))
    if front:
        # v2: a sub-sample is carved when its centre lies in the carved solid
        # (r <= Ro, z <= depth: the tool body and the zone ahead of the face), so
        # the retained bits are the sign of the signed distance to the solid.
        zone = (r <= radius) & (z <= depth)
    else:
        # A sub-sample is in the zone when its material ball meets the zone cylinder,
        # the same ball the face and rim collide with (so the rim never stalls on
        # material it cannot take).
        zone = (r - samples.rho <= radius) & (z - samples.rho <= depth) & (z + samples.rho >= 0.)
    # Fragmentation needs material within the vibrating stroke of the face;
    # only then does suction draw tissue from deeper in the zone.
    if not np.any(zone & (z - samples.rho <= s) & ((samples.codes >= 0) | (samples.codes == rf.SPARED_CODE))):
        zone[:] = False
    # Spared kinds touching the face or in the zone take V4's dwell dose.
    touching = cylinder_gap(samples.centres, position, axis, radius, exact_length(engine)) - samples.rho
    spared = (samples.codes == rf.SPARED_CODE) & (zone | (touching <= CONTACT_EPSILON_MM))
    spared_sources = sorted(set(samples.sources[spared].tolist()))
    fragmentable = zone & (samples.codes >= 0)
    # Allocation order: nearest the face first (v2: by centre, inside the tool body first).
    gap = z if front else np.maximum(z - samples.rho, 0.)
    # One row per source: an owner drawn at several raster locations carves once.
    unique, first = np.unique(samples.row_sources, return_index=True) if len(samples.row_sources) else (
        np.empty(0, np.int64), np.empty(0, np.int64))
    order = np.argsort(first, kind='stable')
    unique, first = unique[order], first[order]
    row_of_source = {int(source): i for i, source in enumerate(unique.tolist())}
    count = frame.count
    masks = samples.masks[first] if len(first) else np.zeros((0, count), bool)
    eligible = np.zeros((len(unique), count), bool)
    distance = np.full((len(unique), count), np.inf)
    points = frame.samples(samples.row_spatial[first]) if len(first) else np.zeros((0, count, 3))
    inverse = np.asarray(frame.inverse)
    for index in np.flatnonzero(fragmentable).tolist():
        row = row_of_source[int(samples.sources[index])]
        bit = int(samples.bits[index])
        if gap[index] < distance[row, bit]:
            distance[row, bit] = gap[index]
            eligible[row, bit] = True
            points[row, bit] = (inverse[:, :3] @ samples.centres[index] + inverse[:, 3]) * frame.spacing
    labels = engine.scene.labels.ravel()
    kinds = rf._kind_table(engine)[labels[unique]] if len(unique) else np.empty(0, np.int64)
    # Rows of non-fragmentable owners carry no eligible bits; carve skips them.
    eligible &= masks
    sweep = rf.Plan(position, position, unique, samples.row_spatial[first] if len(first) else unique,
                    np.maximum(kinds, 0), masks, eligible, distance, points)
    sweep.zone = {'standOffMm': s, 'suctionDrawMm': d, 'depthMm': depth, 'radiusMm': radius,
                  'axis': axis.tolist(), 'subSampleMm': h}
    if front and len(unique):
        # Every sub-sample of the gathered rows (material or not), for the signed distance to the solid.
        every = samples.row_centres - position
        row_z = every @ axis
        row_radial = every - row_z[..., None] * axis
        sweep.front = {'z': row_z, 'r': np.sqrt(np.sum(row_radial * row_radial, axis=2)),
                       'unique': np.asarray([row_of_source[int(c)] for c in samples.row_sources.tolist()],
                                            dtype=np.int64),
                       'fragmentable': kinds >= 0, 'radius': radius, 'depth': depth}
    return sweep, spared_sources


def mouth_cells(engine, position, quaternion, depth, *, sleeve=False):
    """Raster cells of the mouth disc's draw region (or the irrigation sleeve ring region), sorted."""
    position = np.asarray(position, dtype=float)
    axis = axis_of(quaternion)
    radius = outer_radius(engine) if sleeve else inner_radius(engine)
    return sorted(map(int, engine.cells(position, position + max(depth, 1e-6) * axis, radius)))
