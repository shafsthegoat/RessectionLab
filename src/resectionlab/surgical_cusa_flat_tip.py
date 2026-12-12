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

``cusaTipRevision: 3`` (opt-in; revision 2 above is unchanged) separates the
regions of the same tube in one geometry shared by contact, removal,
aspiration and the drawn mesh (``descriptor``):

* METAL: the annular tube wall ``Ri <= r <= Ro``, ``-L <= z <= 0`` (rim face at
  z = 0, inner and outer walls), then the profile's shaft capsule (radius Ro,
  z = -40 to -L) whose round end closes the bore at ``L - Ro`` on the axis.
  Only metal stops a powered move and only metal is a hardware contact.
* APERTURE: the open bore ``r < Ri``. Tissue facing or inside it is not metal
  contact. The law has no tissue deformation under the rim and no force that
  draws tissue without aspiration: an inactive tube stops when the rim (or a
  wall) meets material, and tissue lies in the bore only where its undeformed
  shape already reaches past the face plane (a ridge or column narrower than
  the bore, or the sagitta ``Ri^2 / 2R`` of a convex surface of radius R).
  It is reported as ``aperture``. With aspiration on and no vibration, material
  whose ball meets ``r < Ri, -(L - Ro) <= z <= d`` is reported as
  ``apertureAcquisition`` (drawn to the mouth; no traction is modelled).
* FRAGMENTATION (vibration): the rim's stroke ``Ri <= r <= Ro, 0 <= z <= s``
  plus the aperture's ``r < Ri, 0 <= z <= s + d`` (suction draws tissue facing
  the bore into the stroke). Nothing behind the face plane is fragmented.
* ASPIRATION of fluid and debris: raster cells meeting the aperture disc
  ``r <= Ri, 0 <= z <= s + d`` only. The catalogue declares no irrigation
  sleeve; irrigation leaves at the face (cells meeting ``r <= Ro`` over the
  same depth), which is stated in the descriptor as ``irrigationSleeve: None``.
"""
from __future__ import annotations

import math
from functools import lru_cache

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
# cusaTipRevision 3: the open annular tube.
TIP_REVISION_3 = 3
SCHEMA_3 = 'resectionlab.cusa-flat-tip.v3'
# Swept annulus contact: the distance to the annulus is not convex along a
# translation, so it is bracketed by its 1-Lipschitz bound (branch and bound).
# A point whose bound stays within this tolerance of contact is reported in
# contact (a numerical decision, counted in sweep_counters).
SWEEP_TOLERANCE_MM = 1e-7
_SWEEP_INTERVAL_CAP = 1 << 18
sweep_counters = {'toleranceDecisions': 0, 'capDecisions': 0}
# Region names of every revision 3 contact or removal outcome.
REGIONS = ('metalRim', 'metalInnerWall', 'metalOuterWall', 'aperture', 'apertureAcquisition',
           'fragmentation', 'aspiration')
# (statement, provenance) of the revision 3 geometry.
REVISION_3_SOURCES = {
    'innerRadius': 'sourced: neurosurgical microtip bores 1.14-1.9 mm inner diameter (FDA GUDID); declared',
    'outerRadius': 'assumed-research: catalogue profile cusa_flat_tip (2 mm outer diameter)',
    'openBore': 'geometry: a hollow tube; open over the exactly tested distal length, closed by the shaft capsule',
    'apertureWithoutAspiration': 'model statement: no tissue deformation under the rim and no draw without '
                                 'aspiration; tissue enters the bore only by its undeformed shape. Real bulge under '
                                 'rim pressure is UNKNOWN (no contact pressure in this law)',
    'suctionDraw': 'assumed-research: d = suctionDrawMm x aspiration (Bond and Cimino 1996 describe the mechanism, '
                   'not a depth)',
    'stroke': 'sourced: up to 0.355 mm at 23 kHz (Integra CUSA Excel technical brief); amplitude mapping assumed',
    'irrigationSleeve': 'none declared by the catalogue: irrigation leaves at the face (assumed outlet)',
}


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


def tip_revision(engine):
    """2 (solid flat cylinder) or 3 (open annular tube) for an enabled revision 2 field."""
    return declaration(engine)['cusaTipRevision']


def open_bore(engine):
    return tip_revision(engine) == TIP_REVISION_3


def bore_open_depth(engine):
    """Depth of the open bore on the axis: the shaft capsule's round end closes it at L - Ro."""
    return exact_length(engine) - outer_radius(engine)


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
    if open_bore(engine):
        return descriptor_3(engine, s, d)
    return {'schema': SCHEMA, 'revision': 2, 'outerRadiusMm': outer_radius(engine),
            'innerRadiusMm': inner_radius(engine), 'faceLocal': [0., 0., 0.], 'axisLocal': [0., 0., 1.],
            'standOffMm': s, 'suctionDrawMm': d, 'zoneDepthMm': s + d,
            'exactLengthMm': exact_length(engine)}


def _shaft_segment():
    from .surgical_tool_profiles import profile_segments
    for a, b, radius, role, _ in profile_segments(profile_index(), 0.):
        if role == 'shaft':
            return [float(v) for v in a], [float(v) for v in b], float(radius)
    raise ValueError('CUSA_FLAT_TIP_PROFILE_HAS_NO_SHAFT')


def descriptor_3(engine, s, d):
    """Revision 3: every drawn and tested part of the tube in tool-local mm (+Z towards tissue, face at z = 0)."""
    ro, ri, length = outer_radius(engine), inner_radius(engine), exact_length(engine)
    a, b, shaft_radius = _shaft_segment()
    return {'schema': SCHEMA_3, 'revision': TIP_REVISION_3, 'outerRadiusMm': ro, 'innerRadiusMm': ri,
            'faceLocal': [0., 0., 0.], 'axisLocal': [0., 0., 1.], 'standOffMm': s, 'suctionDrawMm': d,
            'zoneDepthMm': s + d, 'exactLengthMm': length, 'wallThicknessMm': ro - ri,
            'metal': {'kind': 'annular-tube', 'innerRadiusMm': ri, 'outerRadiusMm': ro, 'zFromMm': -length,
                      'zToMm': 0.},
            'shaft': {'aLocal': a, 'bLocal': b, 'radiusMm': shaft_radius, 'kind': 'capsule'},
            'bore': {'open': True, 'radiusMm': ri, 'openDepthOnAxisMm': bore_open_depth(engine),
                     'closure': 'the shaft capsule round end (centre bLocal, radius shaft radiusMm)'},
            'fragmentation': {'rim': {'rMinMm': ri, 'rMaxMm': ro, 'zFromMm': 0., 'zToMm': s},
                              'aperture': {'rMaxMm': ri, 'zFromMm': 0., 'zToMm': s + d}},
            'aspiration': {'rMaxMm': ri, 'zFromMm': 0., 'zToMm': s + d},
            'irrigationSleeve': None, 'irrigationOutlet': {'rMaxMm': ro, 'zFromMm': 0., 'zToMm': s + d},
            'sources': dict(REVISION_3_SOURCES)}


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


TUBE_TRANSPORT_REFERENCE = 'cusa-gather-transport'
TUBE_WEIGHT_REFERENCE = 'cusa-gather-weight-table'
TUBE_WARM_REFERENCE = 'cusa-discarded-gather-table-only'


@lru_cache(maxsize=1)
def _grouped_transport_qualified():
    """The grouped NumPy contraction must use the original per-point accumulation order."""
    rng = np.random.default_rng(20261212)
    for count in (8, 64, 512):
        for rows in (1, 2, 3, 17):
            weights = rng.random((rows, count, 8))
            corners = rng.normal(size=(rows, 8, 3))
            reference = np.einsum('nc,ncd->nd', weights.reshape(-1, 8), np.repeat(corners, count, axis=0))
            grouped = np.einsum('kbc,kcd->kbd', weights, corners)
            if grouped.tobytes() != reference.tobytes():
                return False
    return True


@lru_cache(maxsize=4)
def _weights_by_local_cell(n, elements):
    from .surgical_tissue_mechanics_v3 import _corner_weights

    axis = (np.arange(n, dtype=float) + .5) / n - .5
    offsets = np.stack(np.meshgrid(axis, axis, axis, indexing='ij'), -1).reshape(-1, 3)
    local = rf._source_indices((elements,) * 3, np.arange(elements ** 3)) + .5
    parameter = (local[:, None, :] + offsets) / elements
    weights = _corner_weights(parameter.reshape(-1, 3)).reshape(len(local), n ** 3, 8)
    offsets.setflags(write=False)
    weights.setflags(write=False)
    return offsets, weights


def _table_weights(frame, size, sources, low):
    # Bounded integer source coordinates and half-integer element origins make both
    # subtraction orders exact, including the smallest supported sub-sample offsets.
    if (type(frame) is not rf._Frame or size not in (1, 2, 3, 4) or max(frame.shape) >= 2 ** 49
            or not np.isfinite(low).all() or np.max(np.abs(low), initial=0.) >= 2 ** 49):
        return None
    cell = sources - (low + .5)
    relative = cell.astype(np.int64)
    if not np.all((cell == relative) & (relative >= 0) & (relative < size)):
        return None
    size = int(size)
    offsets, weights = _weights_by_local_cell(frame.n, size)
    if not np.array_equal(offsets, frame.offsets):
        return None
    return weights[np.ravel_multi_index(relative.T, (size,) * 3)]


def _grouped_transport(frame, transport, owners):
    """Map complete unsplit source rows without expanding owner ids and corners per sample."""
    from . import surgical_tissue_mechanics_v3 as mechanics
    from .surgical_material_native import note_field_fallback

    if reference_paths.use_reference(TUBE_TRANSPORT_REFERENCE):
        note_field_fallback('gather-reference')
    elif type(transport) is not mechanics.CutBoundaryTransport:
        note_field_fallback('gather-custom-transport')
    elif transport._split is not None:
        note_field_fallback('gather-split')
    elif not _grouped_transport_qualified():
        note_field_fallback('gather-contraction')
    else:
        row = np.searchsorted(transport.owner_ids, owners)
        if np.any(row == len(transport.owner_ids)) or not np.array_equal(transport.owner_ids[row], owners):
            note_field_fallback('gather-owner')
            return None
        elements = transport.owner_elements[row]
        sources = rf._source_indices(frame.shape, owners)
        low = transport.element_low[elements]
        index = sources[:, None, :] + frame.offsets[None]
        if reference_paths.use_reference(TUBE_WEIGHT_REFERENCE):
            weights = None
        else:
            weights = _table_weights(frame, transport.cells_per_element, sources, low)
            if weights is None:
                note_field_fallback('gather-weight-grid')
        if weights is None:
            parametric = (index - low[:, None, :]) / transport.cells_per_element
            if not np.all((parametric >= 0.) & (parametric <= 1.)):
                note_field_fallback('gather-partial-support')
                return None
            weights = mechanics._corner_weights(parametric.reshape(-1, 3)).reshape(len(owners), frame.count, 8)
        shape = index.shape
        ras = (index.reshape(-1, 3) @ transport.affine[:3, :3].T + transport.affine[:3, 3]).reshape(shape)
        ras += np.einsum('kbc,kcd->kbd', weights, transport.corners[elements])
        if np.isfinite(ras).all():
            return ras
        note_field_fallback('gather-nonfinite')
    return None


def _sample_centres(frame, rows_source, rows_spatial, transport, patch, mapped):
    moving = (np.flatnonzero(np.isin(rows_source, list(mapped)) & np.isin(rows_source, np.asarray(patch)))
              if transport is not None and mapped else np.empty(0, np.int64))
    world = _grouped_transport(frame, transport, rows_source[moving]) if moving.size else None
    if world is not None and moving.size == len(rows_source):
        return world
    # Preserve the full raster batch and its affine operation order whenever any raster row will be read.
    scaled = frame.samples(rows_spatial)
    centres = frame.to_ras(scaled.reshape(-1, 3)).reshape(len(rows_source), frame.count, 3)
    if world is not None:
        centres[moving] = world
    elif moving.size:
        owners = rows_source[moving]
        index = rf._source_indices(frame.shape, owners)[:, None, :] + frame.offsets[None]
        world, support = transport.points_ras(np.repeat(owners, frame.count), index.reshape(-1, 3))
        world = world.reshape(len(owners), frame.count, 3)
        supported = support.reshape(len(owners), frame.count).all(axis=1) & np.isfinite(world).reshape(
            len(owners), -1).all(axis=1)
        centres[moving[supported]] = world[supported]
    return centres


def gather(engine, a, b, reach, *, _warm_only=False):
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
        if _warm_only:
            return None
        empty = np.empty(0, dtype=np.int64)
        return Samples(empty, empty, np.empty((0, 3)), np.empty(0), empty, empty, empty, empty,
                       np.zeros((0, count), bool), n, np.zeros((0, count, 3)))
    if _warm_only:
        from .surgical_material_native import note_field_fallback
        from .surgical_tissue_mechanics_v3 import CutBoundaryTransport
        if transport is None or type(transport) is CutBoundaryTransport:
            if reference_paths.use_reference(TUBE_WARM_REFERENCE):
                boundary.current_masks_and_radii(engine, field, frame, rows_source)
            elif rf.material_boundary(engine) is not None:
                boundary.table(engine).prepare(rows_source.tolist())
            return None
        note_field_fallback('discarded-gather-custom-transport')
    masks, rho = boundary.current_masks_and_radii(engine, field, frame, rows_source)
    centres = _sample_centres(frame, rows_source, rows_spatial, transport, patch, mapped)
    table = rf._kind_table(engine)
    codes_row = table[labels[rows_source]]
    row, bit = np.nonzero(masks)
    return Samples(rows_source[row], bit.astype(np.int64), centres[row, bit], rho[row, bit], codes_row[row], row,
                   rows_source, rows_spatial, masks, n, centres)


UNUSED_TUBE_GATHER = 'cusa-unused-tube-gather'


def _gather_tube(engine, start, end, axis, radius, length, inflation):
    """Samples near the distal tube swept from start to end: one capsule per end along the axis."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    reach = radius + inflation + 1e-6
    if np.array_equal(start, end):
        return gather(engine, start - length * axis, start, reach)
    # The translated cover is the result. Preserve the initial pial query and its batch order
    # (first touch can populate the scene table) without mapping geometry that will never be read.
    if reference_paths.use_reference(UNUSED_TUBE_GATHER):
        gather(engine, start - length * axis, start, reach)
    else:
        gather(engine, start - length * axis, start, reach, _warm_only=True)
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


def annulus_gap(points, face, axis, inner, outer, length):
    """Exact distance from points to the annular tube inner <= r <= outer, -length <= z <= 0 (0 inside).

    The tube is a solid of revolution, so the distance is the meridian-plane
    distance from (r, z) to the rectangle [inner, outer] x [-length, 0].
    """
    d = points - face
    z = d @ axis
    radial = d - z[:, None] * axis
    r = np.sqrt(np.sum(radial * radial, axis=1))
    dz = np.maximum(z, 0.) + np.maximum(-length - z, 0.)
    dr = np.maximum(r - outer, 0.) + np.maximum(inner - r, 0.)
    return np.sqrt(dz * dz + dr * dr)


def metal_gap(engine, points, face, axis):
    """Distance from points to the tested distal metal of the declared tip revision."""
    radius, length = outer_radius(engine), exact_length(engine)
    if open_bore(engine):
        return annulus_gap(points, np.asarray(face, float), axis, inner_radius(engine), radius, length)
    return cylinder_gap(points, np.asarray(face, float), axis, radius, length)


def swept_annulus_touch(points, limit, start, end, axis, inner, outer, length):
    """For each point, (touches, pose parameter t of a touching pose or NaN) for the annulus translated start -> end.

    A point touches when min over t of annulus_gap(point, start + t (end - start)) <= limit.
    Branch and bound on t. Over an interval the point's meridian coordinates
    lie in a box: z(t) is linear, r(t) is convex (so its maximum is at an end)
    and its minimum is at least (r(a) + r(b) - lateral speed x width) / 2. The
    box-to-rectangle distance is a lower bound that tends to the gap as the
    interval shrinks, also where the gap is flat (motion along the axis). The
    result is exact up to SWEEP_TOLERANCE_MM; decisions within it count as
    contact (sweep_counters).
    """
    start, end = np.asarray(start, float), np.asarray(end, float)
    limit = np.broadcast_to(np.asarray(limit, float), (len(points),))
    delta = end - start
    relative = points - start
    z0 = relative @ axis
    radial0 = relative - z0[:, None] * axis
    zd = float(delta @ axis)
    radial_d = delta - zd * axis
    lateral = float(np.linalg.norm(radial_d))

    def norm(radial):
        return np.sqrt(np.sum(radial * radial, axis=1))

    def meridian(index, t):
        return norm(radial0[index] - t[:, None] * radial_d), z0[index] - t * zd

    def gap(r, z):
        dz = np.maximum(z, 0.) + np.maximum(-length - z, 0.)
        dr = np.maximum(r - outer, 0.) + np.maximum(inner - r, 0.)
        return np.sqrt(dz * dz + dr * dr)
    if reference_paths.use_reference('cusa-sweep-endpoint-arrays'):
        every = np.arange(len(points))
        ra, za = meridian(every, np.zeros(len(points)))
        rb, zb = meridian(every, np.ones(len(points)))
    else:
        ra, za = norm(radial0 - 0. * radial_d), z0 - 0. * zd
        rb, zb = norm(radial0 - 1. * radial_d), z0 - 1. * zd
    g0, g1 = gap(ra, za), gap(rb, zb)
    touch = (g0 <= limit) | (g1 <= limit)
    when = np.where(g0 <= limit, 0., np.where(g1 <= limit, 1., np.nan))
    if not float(np.linalg.norm(delta)) or not len(points):
        return touch, when
    index = np.flatnonzero(~touch)
    low, high = np.zeros(len(index)), np.ones(len(index))
    ra, za, rb, zb = ra[index], za[index], rb[index], zb[index]
    travel = float(np.linalg.norm(delta))
    while len(index):
        width = high[0] - low[0]  # every interval of a level has the same width
        rlo = np.maximum((ra + rb - lateral * width) / 2., 0.)
        rhi = np.maximum(ra, rb)
        zlo, zhi = np.minimum(za, zb), np.maximum(za, zb)
        dr = np.maximum(np.maximum(inner - rhi, rlo - outer), 0.)
        dz = np.maximum(np.maximum(-length - zhi, zlo), 0.)
        keep = (np.sqrt(dr * dr + dz * dz) <= limit[index]) & ~touch[index]
        index, low, high, ra, za, rb, zb = (v[keep] for v in (index, low, high, ra, za, rb, zb))
        if not len(index):
            break
        final = width * travel <= 2. * SWEEP_TOLERANCE_MM
        capped = len(index) > _SWEEP_INTERVAL_CAP
        if final or capped:
            counter = 'capDecisions' if capped and not final else 'toleranceDecisions'
            for point, t in zip(index.tolist(), low.tolist()):
                if not touch[point]:
                    touch[point] = True
                    when[point] = t
                    sweep_counters[counter] += 1
            break
        middle = (low + high) / 2.
        rm, zm = meridian(index, middle)
        hit = gap(rm, zm) <= limit[index]
        for point, t in zip(index[hit].tolist(), middle[hit].tolist()):
            if not touch[point]:
                touch[point] = True
                when[point] = t
        miss = ~hit
        index, low, high, ra, za, rb, zb, middle, rm, zm = (
            v[miss] for v in (index, low, high, ra, za, rb, zb, middle, rm, zm))
        index = np.concatenate((index, index))
        low, high = np.concatenate((low, middle)), np.concatenate((middle, high))
        ra, za, rb, zb = (np.concatenate((ra, rm)), np.concatenate((za, zm)), np.concatenate((rm, rb)),
                          np.concatenate((zm, zb)))
    return touch, when


def _rotation_inflation(q0, q1, reach):
    if np.array_equal(np.asarray(q0, float), np.asarray(q1, float)):
        return 0.
    rotations = Rotation.from_quat([q0, q1])
    angle = (rotations[1] * rotations[0].inv()).magnitude()
    return 2. * reach * math.sin(angle / 4.)


# --- contact ---------------------------------------------------------------------

def contact_limited_pose(engine, start, requested, quaternion, stop_length=None):
    """Stop the powered flat tip where its face meets retained material; changes no state.

    Returns (pose, touching sources). Only V4-fragmentable and spared kinds stop
    the tip (V4's rule); other materials are left to the engine's guards.
    ``stop_length`` (mm behind the face, None = the whole exact tube): only that
    much of the tube stops it. Tissue mechanics ``tubeContactRevision`` passes its
    face margin when the tube's side rests on compliant tissue it carries
    (``surgical_passive_contact.tube_limited_pose``).
    """
    from . import surgical_cusa_v4 as cusa_v4
    from .surgical_vessel_lumen import unchanged_state
    cusa_v4.profile(engine)
    start, requested = cusa_v4._position(start), cusa_v4._position(requested)
    axis = axis_of(quaternion)
    radius, length = outer_radius(engine), exact_length(engine)
    if polytope_contact(engine):
        with unchanged_state(engine):
            return _contact_limited_pose_3(engine, start, requested, axis, stop_length)
    with unchanged_state(engine):
        samples = _gather_tube(engine, start, requested, axis, radius, length, 0.)
    if stop_length is not None:
        length = min(length, float(stop_length))
    stopping = (samples.codes >= 0) | (samples.codes == rf.SPARED_CODE)
    centres, rho = samples.centres[stopping], samples.rho[stopping]
    sources = samples.sources[stopping]
    if not len(centres):
        return requested.copy(), []
    distance = float(np.linalg.norm(requested - start))
    spacing = float(engine.scene.spacing.min()) / samples.n / 2.
    steps = max(1, math.ceil(distance / spacing))
    if open_bore(engine):
        # Revision 3: only the annular metal stops the tube; the open aperture does not.
        inner = inner_radius(engine)

        def gap(point):
            return annulus_gap(centres, point, axis, inner, radius, length) - rho
        allowed = np.minimum(gap(start), 0.) - 1e-9
        hit, low = _march(lambda point: bool(np.any(gap(point) < allowed)), start, requested, steps)
        pose = low if hit else requested.copy()
        return pose, sorted(set(sources[gap(pose) <= CONTACT_EPSILON_MM].tolist()))
    initial = cylinder_gap(centres, start, axis, radius, length) - rho
    allowed = np.minimum(initial, 0.) - 1e-9

    def touching(point):
        gap = cylinder_gap(centres, point, axis, radius, length) - rho
        return sorted(set(sources[gap <= CONTACT_EPSILON_MM].tolist()))
    from . import surgical_contact_native as native
    marched = native.contact_march(centres, rho, allowed, start, requested, axis, float(radius), float(length),
                                   steps, _BISECTION_STEPS)
    if marched is None:
        marched = _contact_march_reference(centres, rho, allowed, start, requested, axis, radius, length, steps)
    hit, low = marched
    return (low, touching(low)) if hit else (requested.copy(), touching(requested))


def _march(blocked, start, requested, steps):
    """The reference march and bisection for any blocking predicate (revision 3)."""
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
    if open_bore(engine):
        regions = swept_regions(engine, start, q0, end, q1, metal_only=True)
        return regions['metalRim'] | regions['metalInnerWall'] | regions['metalOuterWall']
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


def _metal_part(points, face, axis, inner, length):
    """Which metal part is nearest each point: 0 rim face (z >= 0), 1 inner wall, 2 outer wall (rear end: 2)."""
    d = points - face
    z = d @ axis
    radial = d - z[:, None] * axis
    r = np.sqrt(np.sum(radial * radial, axis=1))
    return np.where(z >= 0., 0, np.where(r < inner, 1, 2)), r, z


def swept_regions(engine, start, q0, end, q1, *, aspiration=0., metal_only=False):
    """Revision 3: sources of the material touching each region of the distal tube over one substep.

    ``metalRim``, ``metalInnerWall`` and ``metalOuterWall`` are hardware contacts
    (exact for translation; a rotation inflates the tube by its rigid angular
    bound, as for revision 2). ``aperture`` is material whose ball meets the open
    bore ``r < Ri, -(L - Ro) <= z <= 0`` at the end pose without touching metal;
    with ``aspiration`` > 0, ``apertureAcquisition`` is material whose ball meets
    ``r < Ri`` from the bore closure to the suction draw ``d`` ahead of the face.
    ``metal_only`` leaves the two aperture regions empty (the metal contacts alone).
    """
    radius, inner, length = outer_radius(engine), inner_radius(engine), exact_length(engine)
    inflation = _rotation_inflation(q0, q1, math.hypot(radius, length))
    axis1 = axis_of(q1)
    start, end = np.asarray(start, float), np.asarray(end, float)
    _, draw = zone_depth(engine, 0., aspiration)
    if polytope_contact(engine):
        return _swept_regions_3(engine, start, q0, end, axis1, inflation, 0. if metal_only else draw,
                                0. if metal_only else aspiration, metal_only)
    samples = _gather_tube(engine, start, end, axis1, radius, length, inflation + draw)
    if inflation:
        samples = _concat(samples, _gather_tube(engine, start, start, axis_of(q0), radius, length, 0.))
    result = {name: set() for name in REGIONS}
    if not len(samples):
        return result
    centres, rho, sources = samples.centres, samples.rho, samples.sources

    touch, when = swept_annulus_touch(centres, rho + inflation + CONTACT_EPSILON_MM, start, end, axis1, inner, radius,
                                      length)
    if inflation:
        static = annulus_gap(centres, start, axis_of(q0), inner, radius, length) - rho <= CONTACT_EPSILON_MM
        when = np.where(touch, when, np.where(static, 0., np.nan))
        touch |= static
    faces = start + np.nan_to_num(when)[:, None] * (end - start)
    part, _, _ = _metal_part(centres - faces + start, start, axis1, inner, length)
    for code, name in enumerate(('metalRim', 'metalInnerWall', 'metalOuterWall')):
        result[name] = set(sources[touch & (part == code)].tolist())
    if metal_only and aspiration <= 0. and not reference_paths.use_reference('cusa-sweep-endpoint-arrays'):
        return result
    # Open aperture at the end pose: the ball meets the bore cylinder r < Ri, -(L - Ro) <= z <= top.
    _, r, z = _metal_part(centres, end, axis1, inner, length)
    depth = bore_open_depth(engine)
    for name, top, wanted in (('aperture', 0., not metal_only), ('apertureAcquisition', draw, aspiration > 0.)):
        if not wanted:
            continue
        dz = np.maximum(z - top, 0.) + np.maximum(-depth - z, 0.)
        dr = np.maximum(r - inner, 0.)
        meets = np.sqrt(dz * dz + dr * dr) <= rho + CONTACT_EPSILON_MM
        result[name] = set(sources[meets & ~touch].tolist())
    return result


def pose_contacts(engine, position, quaternion):
    return swept_contacts(engine, position, quaternion, position, quaternion)


def face_gap(engine, position, quaternion):
    """Smallest material gap to the cylinder (mm, negative = penetration) and its source; analysis."""
    radius, length = outer_radius(engine), exact_length(engine)
    samples = _gather_tube(engine, position, position, axis_of(quaternion), radius, length, 2.)
    if not len(samples):
        return math.inf, None
    gap = metal_gap(engine, samples.centres, position, axis_of(quaternion)) - samples.rho
    at = int(np.argmin(gap))
    return float(gap[at]), int(samples.sources[at])


# --- removal zone ------------------------------------------------------------------

def plan(engine, position, quaternion, amplitude, aspiration, *, residual=False):
    """Eligible sub-samples in the zone ahead of the face, as an rf.Plan, and the spared contacts.

    ``residual`` (pia-clipped-v3 only, after the stroke's carve and front record): the zone is the
    retained sub-samples whose drawn polytope still meets the stroke solid (``residual_plan``).
    """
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
    polytopes = boundary.polytope_law(engine)
    # pia-clipped-v2 lowers phi_uncut within its clamp of the carved solid: gather that far.
    reach = radius + (boundary.table(engine).clamp if front else 0.) + 1e-6
    samples = gather(engine, position, position + depth * axis, reach)
    offsets = samples.centres - position
    z = offsets @ axis
    radial = offsets - z[:, None] * axis
    r = np.sqrt(np.sum(radial * radial, axis=1))
    rho = samples.rho
    stroke_owners = set()
    if polytopes:
        # pia-clipped-v3: a sub-sample is carved when its centre lies in the tube's swept
        # fragmentation region (rim r <= Ro to z <= s, aperture r <= Ri to z <= s + d, the
        # tube body behind the face), so the retained bits are the sign of the recorded front.
        inner = inner_radius(engine)
        # The drawn front is linear on lattice tetrahedra (edges up to sqrt(3) h). Linear interpolation
        # of the distance to a cylinder overestimates it by at most 3 h^2 / (8 r_min), r_min >= R - sqrt(3) h
        # on any tetrahedron the wall crosses, so drawn material can reach that far inside the cut. The
        # swept region is widened by that bound plus one quantum so the tube clears its own drawn cut
        # (a numerical margin of the representation, reported as frontClearanceMm; not a physical law).
        quantum = boundary.table(engine).quantum
        reach_inside = radius - math.sqrt(3.) * h
        if reach_inside <= 0.:
            raise ValueError('PIA_CLIPPED_V3_REQUIRES_SUB_SAMPLE_BELOW_TIP_RADIUS')
        clearance = 3. * h * h / (8. * reach_inside) + quantum
        outer_front, inner_front = radius + clearance, inner + clearance
        zone = ((r <= outer_front) & (z <= s)) | ((r <= inner_front) & (z <= depth))
        # Fragmentation needs drawn material within the vibrating stroke ahead of the face.
        # Reach: the stroke solid with the contact tolerance on every side (r and both ends).
        polys = boundary.polytopes(engine, position, position + s * axis, radius + 2. * CONTACT_EPSILON_MM + 1e-6)
        stopping = polys.take((polys.codes >= 0) | (polys.codes == rf.SPARED_CODE))
        in_stroke = boundary.tube_touch(stopping, position, axis, -CONTACT_EPSILON_MM, s + CONTACT_EPSILON_MM,
                                        0., radius + CONTACT_EPSILON_MM)
        stroke_owners = set(stopping.owners[in_stroke].tolist())
        if not stroke_owners:
            zone[:] = False
        if residual:
            # The removal zone is defined on the drawn material, as contact is: after the stroke's
            # carve and front record, a retained sub-sample whose drawn polytope still meets the
            # stroke solid (r <= Ro, 0 <= z <= s, the contact tolerance included) is in the zone,
            # whatever its centre, so the tube is never stopped by material it cannot carve. The
            # clamp gather (2h >= sqrt(3) h) holds every owner whose polytope can reach the solid.
            touched = set(zip(stopping.owners[in_stroke].tolist(), stopping.bits[in_stroke].tolist()))
            zone = np.fromiter(((int(c), int(b)) in touched for c, b in zip(samples.sources, samples.bits)),
                               dtype=bool, count=len(samples.sources))
    elif open_bore(engine):
        # Revision 3: the rim's stroke (Ri <= r <= Ro, 0 <= z <= s) and the aperture's
        # stroke plus suction draw (r < Ri, 0 <= z <= s + d); the ball must meet it.
        inner = inner_radius(engine)

        def meets(rmax, top):
            # Exact: the ball's centre lies within rho of the solid cylinder r <= rmax, 0 <= z <= top.
            dz = np.maximum(z - top, 0.) + np.maximum(-z, 0.)
            dr = np.maximum(r - rmax, 0.)
            return np.sqrt(dz * dz + dr * dr) <= rho
        zone = meets(radius, s) | meets(inner, depth)
    elif front:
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
    if not polytopes and not np.any(
            zone & (z - samples.rho <= s) & ((samples.codes >= 0) | (samples.codes == rf.SPARED_CODE))):
        zone[:] = False
    # Spared kinds touching the face or in the zone take V4's dwell dose.
    if polytopes:
        metal = set(pose_contacts(engine, position, quaternion))
        spared = (samples.codes == rf.SPARED_CODE) & zone
        spared_sources = sorted(set(samples.sources[spared].tolist()) | {
            c for c in metal if samples_code(engine, c) == rf.SPARED_CODE})
    else:
        touching = metal_gap(engine, samples.centres, position, axis) - samples.rho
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
    if open_bore(engine):
        sweep.zone.update(innerRadiusMm=inner_radius(engine), rimDepthMm=s, apertureDepthMm=depth)
    if front and len(unique):
        # Every sub-sample of the gathered rows (material or not), for the signed distance to the solid.
        every = samples.row_centres - position
        row_z = every @ axis
        row_radial = every - row_z[..., None] * axis
        sweep.front = {'z': row_z, 'r': np.sqrt(np.sum(row_radial * row_radial, axis=2)),
                       'unique': np.asarray([row_of_source[int(c)] for c in samples.row_sources.tolist()],
                                            dtype=np.int64),
                       'fragmentable': kinds >= 0, 'radius': radius, 'depth': depth}
        if polytopes:
            sweep.front.update(radius=outer_front, innerRadius=inner_front, rimDepth=s)
    if polytopes:
        sweep.zone['materialInStroke'] = bool(stroke_owners)
        sweep.zone['frontClearanceMm'] = [outer_front - radius, inner_front - inner_radius(engine)]
        sweep.stroke_owners = stroke_owners
    return sweep, spared_sources


def residual_plan(engine, position, quaternion, amplitude, aspiration):
    """pia-clipped-v3: the second pass of one application, or None when nothing drawn remains in the stroke.

    After the zone is carved and the front recorded, drawn material that still meets the stroke
    solid (typically material bounded by the initial pia rather than the front, beside cells
    the front cannot reach) is fragmented too, so contact and removal agree on the drawn surface.
    """
    from . import surgical_material_boundary as boundary
    if not boundary.polytope_law(engine):
        return None
    sweep, _ = plan(engine, position, quaternion, amplitude, aspiration, residual=True)
    return sweep if sweep.eligible.any() else None


SIDE_CONTACT_REASON = 'TUBE_SIDE_CONTACT'


def side_contact(engine, key):
    """pia-clipped-v3: the event of a moving tube stopped by retained material on its side, or None.

    A dwelling CUSA reports ``TISSUE_ASPIRATION_IN_PROGRESS`` while removal is under way. The side of the
    tube does not cut, so when nothing ahead of the face is eligible (neither the stroke's zone nor the
    residual pass) and every polytope the metal touches lies wholly behind the face plane, the stop is a
    side contact and no later apply at this pose removes anything. Returns the ``tube_side_contact`` event:
    the unit side direction (RAS, perpendicular to the axis, towards the contacts), the smallest distance
    of a contact behind the face (mm), the wall (outer or inner) and the touching sources. Changes no state.
    """
    from . import surgical_material_boundary as boundary
    if not boundary.polytope_law(engine):
        return None
    slot = engine.state['slots'][key]
    if slot['instrument'] != 'cusa' or not open_tube_slot(engine, slot):
        return None
    params = engine.parameters(slot)
    position, quaternion = np.asarray(slot['position'], dtype=float), slot['quaternion']
    amplitude, aspiration = float(params.get('amplitude', 1.)), float(params.get('aspiration', 0.))
    sweep, _ = plan(engine, position, quaternion, amplitude, aspiration)
    if sweep.eligible.any() or residual_plan(engine, position, quaternion, amplitude, aspiration) is not None:
        return None
    axis = axis_of(quaternion)
    radius, inner, length = outer_radius(engine), inner_radius(engine), exact_length(engine)
    polys = boundary.polytopes(engine, position - length * axis, position, radius + 2. * CONTACT_EPSILON_MM + 1e-6)
    polys = polys.take((polys.codes >= 0) | (polys.codes == rf.SPARED_CODE))
    touching = boundary.tube_touch(polys, position, axis, *_metal_dims(inner, radius, length, CONTACT_EPSILON_MM))
    if not touching.any():
        return None
    polys = polys.take(touching)
    filled = np.arange(polys.vertices.shape[1])[None, :] < polys.counts[:, None]
    offsets = polys.vertices - position
    z = offsets @ axis
    radial = offsets - z[..., None] * axis
    r = np.sqrt(np.sum(radial * radial, axis=-1))
    top = np.where(filled, z, -np.inf).max(axis=1)
    if top.max() >= 0.:
        return None                                    # material at or ahead of the face plane: the face law's
    nearest = np.where(filled, r, np.inf).min(axis=1)
    centre = np.where(filled[..., None], radial, 0.).sum(axis=1) / polys.counts[:, None]
    side = centre.sum(axis=0)
    norm = float(np.linalg.norm(side))
    return {'kind': 'tube_side_contact', 'reason': SIDE_CONTACT_REASON, 'position': position.tolist(),
            'sideRas': (side / norm).tolist() if norm > 1e-12 else None,
            'behindFaceMm': float(-top.max()), 'wall': 'inner' if bool((nearest < inner).all()) else 'outer',
            'sources': sorted(set(int(o) for o in polys.owners.tolist()))}


# --- contact parts of a slot under any tip revision ------------------------------------

RING_CAPSULES = 32


def open_tube_slot(engine, slot, params=None):
    """True when the slot carries the open annular CUSA tube (cusaTipRevision 3)."""
    if slot['instrument'] != 'cusa':
        return False
    params = engine.parameters(slot) if params is None else params
    return (params.get('operativeToolProfileV1') == profile_index() and enabled(engine) and open_bore(engine))


def ring_radius(engine, count=RING_CAPSULES):
    """Radius of ``count`` wall capsules (centre line at the mean wall radius) whose union contains the annulus."""
    inner, outer = inner_radius(engine), outer_radius(engine)
    middle, half = .5 * (inner + outer), math.pi / count
    return max(math.sqrt(r * r + middle * middle - 2. * r * middle * math.cos(half)) for r in (inner, outer))


def contact_parts(engine, slot, position=None, quaternion=None, params=None):
    """(a, b, radius, part) contact capsules of a slot, correct under every CUSA tip revision.

    For every slot except the open tube this is ``surgical_motion.envelopes`` of the
    slot's tool, parameters and pose (the same list, same order). For the open tube
    (cusaTipRevision 3) the profile's 'flat-annular-tip' part is a sphere that fills
    the open bore (a phantom contact); it is replaced by RING_CAPSULES 'working'
    capsules along the tube wall (z from -L to the face) whose union contains the
    metal annulus. That cover is conservative: it overshoots the metal by at most
    ``ring_radius - (Ro - Ri) / 2`` radially (0.035 mm at the catalogue tip) and by
    up to ``ring_radius`` ahead of the face (0.142 mm at the catalogue tip). The exact
    metal test against material is ``pose_contacts``.
    """
    from .surgical_motion import envelopes
    params = engine.parameters(slot) if params is None else params
    position = slot['position'] if position is None else position
    quaternion = slot['quaternion'] if quaternion is None else quaternion
    from .surgical_tools import TOOLS
    parts = envelopes(getattr(engine, 'tools', TOOLS)[slot['instrument']], params, position, quaternion)
    if not open_tube_slot(engine, slot, params):
        return parts
    axis = axis_of(quaternion)
    u = np.cross(axis, np.eye(3)[int(np.argmin(np.abs(axis)))])
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    middle = .5 * (inner_radius(engine) + outer_radius(engine))
    radius, length = ring_radius(engine), exact_length(engine)
    face = np.asarray(position, dtype=float)
    ring = []
    for k in range(RING_CAPSULES):
        angle = 2. * math.pi * k / RING_CAPSULES
        offset = middle * (math.cos(angle) * u + math.sin(angle) * v)
        ring.append((face + offset - length * axis, face + offset, radius, 'working'))
    return [part for part in parts if part[3] == 'shaft'] + ring


# --- pia-clipped-v3: the open tube against the drawn zero set -------------------------

def polytope_contact(engine):
    """True under ``pia-clipped-v3`` (defined with cusaTipRevision 3): contact against the drawn polytopes."""
    from . import surgical_material_boundary as boundary
    return boundary.polytope_law(engine)


def samples_code(engine, source):
    return int(rf._kind_table(engine)[int(engine.scene.labels.ravel()[int(source)])])


def pose_scope(engine, position, quaternion, amplitude, aspiration):
    """pia-clipped-v3: one polytope gather for the tube and its zone at a pose (region report and plan)."""
    from contextlib import nullcontext
    if not (enabled(engine) and polytope_contact(engine)):
        return nullcontext()
    from . import surgical_material_boundary as boundary
    axis = axis_of(quaternion)
    s, d = zone_depth(engine, max(float(amplitude), 0.), max(float(aspiration), 0.))
    position = np.asarray(position, dtype=float)
    return boundary.polytope_scope(engine, position - exact_length(engine) * axis, position + (s + d) * axis,
                                   outer_radius(engine) + 2. * CONTACT_EPSILON_MM)


def _tube_cover(start, end, axis, length):
    """The capsule axis (rear, front) and lateral widening that cover the tube translated start -> end."""
    delta = end - start
    lateral = float(np.linalg.norm(delta - (delta @ axis) * axis))
    rear = start - length * axis if (delta @ axis) >= 0 else end - length * axis
    front = end if (delta @ axis) >= 0 else start
    return rear, front, lateral


def _metal_dims(inner, radius, length, dilation):
    return -length - dilation, dilation, inner - dilation, radius + dilation


def _contact_limited_pose_3(engine, start, requested, axis, stop_length=None):
    """v3: stop the open tube at the first translation fraction where its metal meets a drawn polytope.

    Exact for the translation (bisection on the swept polytopes); polytopes the
    tube already meets at ``start`` do not stop it (as revision 2 allows the start depth).
    """
    from . import surgical_material_boundary as boundary
    radius, inner, length = outer_radius(engine), inner_radius(engine), exact_length(engine)
    rear, front, lateral = _tube_cover(start, requested, axis, length)
    # One gather for the substep: this stop, the swept contacts (start -> stop) and the apply pose scope
    # (the zone ahead of the face) read it while the material is unchanged (boundary.gather_tick).
    s, d = zone_depth(engine, 1., 1.)
    boundary.gather_tick(engine, rear, front + (s + d) * axis, radius + lateral + 2. * CONTACT_EPSILON_MM + 1e-6)
    polys = boundary.polytopes(engine, rear, front, radius + lateral + 1e-6)
    polys = polys.take((polys.codes >= 0) | (polys.codes == rf.SPARED_CODE))
    stop = length if stop_length is None else min(length, float(stop_length))
    exact = _metal_dims(inner, radius, stop, 0.)
    pose = requested.copy()
    if len(polys) and not np.array_equal(start, requested):
        movers = polys.take(~boundary.tube_touch(polys, start, axis, *exact))
        hit, fraction = boundary.tube_sweep(movers, start, requested - start, axis, *exact, _BISECTION_STEPS)
        if hit:
            pose = start + (requested - start) * fraction
    touching = boundary.tube_touch(polys, pose, axis, *_metal_dims(inner, radius, stop, CONTACT_EPSILON_MM))
    return pose, sorted(set(polys.owners[touching].tolist()))


def _swept_regions_3(engine, start, q0, end, axis1, inflation, draw, aspiration, metal_only=False):
    """v3 ``swept_regions``: the same regions, tested against the drawn polytopes."""
    from . import surgical_material_boundary as boundary
    radius, inner, length = outer_radius(engine), inner_radius(engine), exact_length(engine)
    result = {name: set() for name in REGIONS}
    rear, front, lateral = _tube_cover(start, end, axis1, length)
    polys = boundary.polytopes(engine, rear, front + draw * axis1, radius + inflation + lateral + 1e-6)
    if not len(polys):
        return result
    delta = end - start
    dims = _metal_dims(inner, radius, length, inflation + CONTACT_EPSILON_MM)
    touch = boundary.tube_touch(boundary.swept(polys, delta), start, axis1, *dims)
    if inflation:
        touch |= boundary.tube_touch(polys, start, axis_of(q0), *_metal_dims(inner, radius, length,
                                                                               CONTACT_EPSILON_MM))
    # The part a touched polytope meets is reported at the face position nearest its centre along the
    # translation (a reporting label: which metal surface, not the contact law).
    span = float(delta @ delta)
    when = np.clip((polys.centres - start) @ delta / span, 0., 1.) if span > 0. else np.zeros(len(polys))
    faces = start + when[:, None] * delta
    part, _, _ = _metal_part(polys.centres - faces + start, start, axis1, inner, length)
    for code, name in enumerate(('metalRim', 'metalInnerWall', 'metalOuterWall')):
        result[name] = set(polys.owners[touch & (part == code)].tolist())
    depth = bore_open_depth(engine)
    for name, top, wanted in (('aperture', 0., not metal_only), ('apertureAcquisition', draw, aspiration > 0.)):
        if not wanted:
            continue
        meets = boundary.tube_touch(polys, end, axis1, -depth - CONTACT_EPSILON_MM, top + CONTACT_EPSILON_MM, 0.,
                                    inner + CONTACT_EPSILON_MM)
        result[name] = set(polys.owners[meets & ~touch].tolist())
    return result


def mouth_cells(engine, position, quaternion, depth, *, sleeve=False):
    """Raster cells of the mouth disc's draw region (or the irrigation sleeve ring region), sorted.

    Revision 3: the raster cells that contain a point of the disc ``r <= R``,
    ``0 <= z <= depth`` (R = Ri for aspiration; Ro for the irrigation outlet at the
    face, the catalogue declaring no sleeve); nothing behind the face plane.
    """
    position = np.asarray(position, dtype=float)
    axis = axis_of(quaternion)
    radius = outer_radius(engine) if sleeve else inner_radius(engine)
    if open_bore(engine):
        return disc_cells(engine, position, axis, radius, depth)
    return sorted(map(int, engine.cells(position, position + max(depth, 1e-6) * axis, radius)))


# Sampling step of the aperture disc against the raster (at most a fifth of the 0.25 mm sub-sample).
DISC_SAMPLE_MM = .05


def disc_points(position, axis, radius, depth, step=DISC_SAMPLE_MM):
    """Points of the closed disc cylinder r <= radius, 0 <= z <= depth, its boundary included."""
    helper = np.eye(3)[int(np.argmin(np.abs(axis)))]
    u = np.cross(axis, helper)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    rings = max(1, math.ceil(radius / step))
    radial, angle = [0.], [0.]
    for ring in range(1, rings + 1):
        rr = radius * ring / rings
        count = max(6, math.ceil(2 * math.pi * rr / step))
        radial.extend([rr] * count)
        angle.extend((2 * math.pi * np.arange(count) / count).tolist())
    radial, angle = np.asarray(radial), np.asarray(angle)
    layers = np.linspace(0., max(depth, 0.), max(1, math.ceil(max(depth, 0.) / step)) + 1)
    plane = radial[:, None] * (np.cos(angle)[:, None] * u + np.sin(angle)[:, None] * v)
    return (position + layers[:, None, None] * axis + plane[None]).reshape(-1, 3)


def disc_cells(engine, position, axis, radius, depth):
    """Raster cells (flat ids, sorted) containing a sampled point of the disc cylinder."""
    points = disc_points(position, axis, radius, depth)
    inverse = np.asarray(engine.scene.inverse, dtype=float)
    index = np.rint(points @ inverse[:3, :3].T + inverse[:3, 3]).astype(np.int64)
    shape = np.asarray(engine.scene.shape)
    inside = np.all((index >= 0) & (index < shape), axis=1)
    return sorted(set(np.ravel_multi_index(index[inside].T, engine.scene.shape).tolist()))
