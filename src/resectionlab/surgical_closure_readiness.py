"""Opt-in closure readiness: the engine justifies each field-covering closure action from recorded evidence.

A driver opts in by submitting one ``assessClosure`` action carrying
``closureReadiness: {'revision': 1, ...}``. Episodes that never submit one keep
their state and identities unchanged: nothing here runs and no closure action
is checked.

The record gates closure on observable criteria only:

(a) ``stopDecision``: a recorded stop decision (the latest ``assessResection``
    with decision ``stop``), its reason and category, and the operator's
    residual estimate or UNKNOWN;
(b) ``footprintCoversCavity``: the operator's declared window footprint covers
    every column of the current resection cavity seen along the declared axial
    view. The cavity is the engine's vacancy left by removed intracranial
    tissue, at its current (shifted) position. The record fails, and does not
    shrink the cavity, when a column is outside the footprint;
(c) ``fieldVisible``: two consecutive matched axial windows (same aim and
    footprint, each at least ``WINDOW_SECONDS``) are the two actions before the
    record, and at all four window ends at least ``MIN_ASSESSABLE_FRACTION`` of
    the footprint columns, and of the cavity columns, are seen: a column hidden
    by an instrument, a placed object or pooled liquid counts against it;
(d) ``visibleReturn``: per-column signed liquid change in each window over
    every column whose liquid the view can attribute (losses and gains both
    reported). The gross gain and the largest column gain stay below
    ``RETURN_THRESHOLD_MM3``, and liquid leaving the attributed columns (net
    loss, which drains into volume the view cannot see) stays below
    ``DRAIN_TOLERANCE_MM3``. Tumour-bed and parenchymal ooze that reaches the
    seen cavity appears here; ooze that collects out of view does not;
(e) ``retainedHaemostats``: each retained haemostat with the bed beneath it UNKNOWN;
(f) ``itemsCounted``: every removable field item counted out, none carried.

The engine ledger (open vessel wounds, blocked reservoirs, active ooze sites at
the time of the record) is stored beside the criteria as ``engineLedger``. It
never gates closure and never reaches the operator view. A missing bleeding
model makes it UNKNOWN. When closure proceeds over bleeding the ledger still
holds, that is recorded as a consequence (``unseenBleedingAtClosure``).

Each record is bound to the state it assessed: a digest of the removed cells
and the vessel wound identifiers, valid for ``VALIDITY_SECONDS`` of simulated
time. In guarded mode every closure transition taken while the dural opening
is still uncovered is refused unless the latest record passed, its binding is
unchanged and it is still valid. Unguarded, closure proceeds and each check
states whether haemostasis was resolved by recorded criteria.

Revision 2 (opt-in per record and per window; revision 1 is unchanged) judges
the cavity WALL along declared microscope directions instead of axial columns:

* A readiness window is an ``inspect`` action carrying ``closureReadiness:
  {'revision': 2, 'viewDirectionRas': d}`` with the hardware-aware optics and a
  declared field radius. ``d`` points from the microscope into the field and
  lies within ``VIEW_TILT_LIMIT_DEG`` of the entry normal (assumed-research).
  At both ends of the window the engine records which wall cells are seen
  along ``d``: the ray from the wall cell toward the microscope passes through
  vacated cells only, crosses the aim plane inside the declared field disc,
  meets no instrument or placed object, and the liquid it crosses is clear.
* Clear liquid follows the occlusion law the operator observation already
  uses (one voxel-equivalent of blood-tinted liquid per column hides tissue),
  applied to the blood-equivalent thickness along the ray: the liquid's
  thickness times the field's blood share. The fluid ledger records one
  field-wide mixture, so the share is a field-wide tint, not a local
  composition; it is an upper bound under that uniform mixture
  (``_update_tint``), so an unknown mixture reads as whole blood.
* The record consumes the matched window pairs immediately before it (one pair
  per direction, at most ``MAX_VIEW_DIRECTIONS``), all bound to one state
  digest. Coverage applies to the union of wall cells seen at all four ends of
  some pair. Wall that no admissible direction can see (sampled directions
  within the tilt limit, geometry only) is listed as ``unseeableWallCells`` and
  may be at most ``MAX_UNSEEABLE_WALL_FRACTION`` of the wall.
* A pair fails when the visible liquid's level rises (the revision-1 return
  thresholds over the liquid on unblocked sightlines) or its blood content
  (share times visible volume) rises by ``BLOOD_RISE_TOLERANCE_MM3`` or more.

Known defect of revision 2, kept for replay: ``hardware_blocked`` lets a
sightline pass a revision-3 haemostatic lining (the lining hides the tissue
beneath it, not the sightline above it), but ``window_sample`` never removes
the lined wall cells from ``seen``, and revision 2 reports no lined count
(revision 1 reported ``liningCoveredColumns``). So covered, possibly bleeding
wall counts as seen in ``fieldVisible``/``wallSeenFraction``. Recordings exist
under revision 2 (CTRL_1277 run 10, refused on other criteria) and their state
ids depend on this behaviour, so it is not changed.

Revision 3 (opt-in per record and per window; revisions 1 and 2 are unchanged)
is revision 2 with that defect fixed: a wall cell whose source cell lies under
a retained lining, a placed patty or any other placed or retained cover
(``coveredCells`` of an object not carried or retrieved) is NOT seen. Each
sample reports those cells as ``coveredWallCells`` with the bed beneath
UNKNOWN, and they count against the coverage requirement exactly as unseen
wall does. A revision-3 record consumes only revision-3 windows (and a
revision-2 record only revision-2 windows). A cover that carries no
``coveredCells`` (the revision-2 topical sheet, an unpressed patty) already
blocks sightlines through ``hardware_blocked`` under both revisions.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

import numpy as np

PROPERTY = 'closureReadinessV1'
REVISION = 1
OPERATION = 'assessClosure'
# assumed-research: the matched axial observation window used by the host
# rehearsal operator before closure.
WINDOW_SECONDS = 20.
# assumed-research: one 1 mm working-grid voxel-equivalent of visible liquid per
# 20 s window, the operator's existing reporting threshold. Implied rate below
# which return is not resolved: 1 mm3 / 20 s = 0.05 mm3/s.
RETURN_THRESHOLD_MM3 = 1.
IMPLIED_RATE_MM3_PER_S = RETURN_THRESHOLD_MM3 / WINDOW_SECONDS
# assumed-research: at least this fraction of footprint columns, and of cavity
# columns, must be seen (not hidden by hardware or pooled liquid) at every window end.
MIN_ASSESSABLE_FRACTION = .9
# assumed-research: net liquid leaving the attributed columns in one window
# (mm3) above which the field is draining into volume the view cannot see.
DRAIN_TOLERANCE_MM3 = .1
# assumed-research: simulated seconds a passing record justifies field-covering closure actions.
VALIDITY_SECONDS = 120.
STOP_REASONS = {
    'functional-risk': 'functional boundary', 'vascular-risk': 'vascular boundary',
    'uncontrolled-bleeding': 'uncontrolled bleeding', 'goal-reached': 'planned extent reached',
    'planned-accessible-tissue': 'planned extent reached', 'uncertain-margin': 'uncertain margin',
    'limited-exposure': 'limited exposure (instrument access)', 'field-visibility': 'field visibility',
    'declared-budget-spent': 'operator time budget', 'other': 'other',
}
_KEYS = {'revision', 'guarded', 'residualEstimateMm3', 'note'}
_intracranial_memo = {}

# Revision 2: angled readiness windows over the cavity wall and clear irrigation.
REVISION_2 = 2
# Revision 3: revision 2 with covered wall not seen (module docstring).
REVISION_3 = 3
REVISIONS = (REVISION, REVISION_2, REVISION_3)
WINDOW_REVISIONS = (REVISION_2, REVISION_3)
# assumed-research: a re-angled operating microscope looks into the cavity within this angle of the
# entry normal (the declared outward grid direction).
VIEW_TILT_LIMIT_DEG = 30.
# One matched window pair per direction; at most this many directions per record (the axial one included).
MAX_VIEW_DIRECTIONS = 4
# assumed-research: wall no admissible direction can see may be at most this fraction of the wall cells.
MAX_UNSEEABLE_WALL_FRACTION = .02
# assumed-research: rise of the visible liquid's blood content (mm3 of blood) within one window that
# counts as new blood, the same magnitude as the drain tolerance.
BLOOD_RISE_TOLERANCE_MM3 = .1
# Sampled admissible directions for the geometric unseeable-wall test: (tilt degrees, azimuths).
ADMISSIBLE_SAMPLES = ((0., 1), (10., 8), (20., 12), (30., 16))
# Ray march step along a sightline, in voxels of the smallest grid spacing.
RAY_STEP_VOXELS = .5
WINDOW_KEYS = {'revision', 'viewDirectionRas'}
TINT_PROPERTY = 'closureFieldTintV1'


def validate(engine, action):
    if not engine._operative:
        raise ValueError('CLOSURE_READINESS_REQUIRES_OPERATIVE_SCENE')
    if action.get('operation') == 'inspect':
        validate_window(engine, action)
        return
    if (set(action) != {'slot', 'operation', 'duration', 'closureReadiness'} or action['operation'] != OPERATION
            or type(action['duration']) not in (int, float) or action['duration'] != 0):
        raise ValueError('CLOSURE_READINESS_REQUIRES_STATIONARY_ZERO_TIME_ACTION')
    request = action['closureReadiness']
    if (type(request) is not dict or set(request) - _KEYS or type(request.get('revision')) is not int
            or request['revision'] not in REVISIONS or type(request.get('guarded')) is not bool):
        raise ValueError('INVALID_CLOSURE_READINESS_REQUEST')
    residual = request.get('residualEstimateMm3', 'UNKNOWN')
    if residual != 'UNKNOWN' and (type(residual) not in (int, float) or not math.isfinite(residual) or residual < 0):
        raise ValueError('INVALID_CLOSURE_READINESS_RESIDUAL_ESTIMATE')
    note = request.get('note')
    if note is not None and (type(note) is not str or not note.strip() or len(note) > 320 or not note.isprintable()):
        raise ValueError('INVALID_CLOSURE_READINESS_NOTE')
    state = engine.state.get(PROPERTY)
    if state is not None and state['guarded'] and not request['guarded']:
        raise ValueError('CLOSURE_READINESS_GUARD_CANNOT_BE_RELAXED')
    if state is not None and state.get('closureBegan') is not None:
        raise ValueError('CLOSURE_READINESS_AFTER_CLOSURE_BEGAN')


def view_direction(engine, request):
    """Unit view direction (microscope into the field) and its tilt from the entry normal, in degrees."""
    direction = request.get('viewDirectionRas') if type(request) is dict else None
    if (type(direction) is not list or len(direction) != 3
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in direction)):
        raise ValueError('CLOSURE_WINDOW_REQUIRES_VIEW_DIRECTION')
    vector = np.asarray(direction, dtype=float)
    norm = float(np.linalg.norm(vector))
    if norm < 1e-9:
        raise ValueError('CLOSURE_WINDOW_REQUIRES_VIEW_DIRECTION')
    vector /= norm
    normal = np.asarray(engine.scene.affine[:3, 2], dtype=float) / engine.scene.spacing[2]
    tilt = math.degrees(math.acos(min(1., max(-1., float(-vector @ normal)))))
    return vector, tilt


def validate_window(engine, action):
    """An opted-in readiness window: a hardware-aware, footprint-declaring inspection along a declared direction."""
    from .surgical_resection_assessment import validate_field_inspection
    allowed = {'slot', 'operation', 'duration', 'bedSiteRasMm', 'fieldOpticsRevision', 'fieldRadiusMm',
               'closureReadiness'}
    if set(action) != allowed:
        raise ValueError('CLOSURE_WINDOW_REQUIRES_DECLARED_FOOTPRINT_AND_OPTICS')
    request = action['closureReadiness']
    if type(request) is not dict or set(request) != WINDOW_KEYS or type(request.get('revision')) is not int \
            or request['revision'] not in WINDOW_REVISIONS:
        raise ValueError('INVALID_CLOSURE_WINDOW_REQUEST')
    _, tilt = view_direction(engine, request)
    if tilt > VIEW_TILT_LIMIT_DEG + 1e-9:
        raise ValueError('CLOSURE_WINDOW_DIRECTION_OUTSIDE_ADMISSIBLE_CONE')
    duration = action['duration']
    # The engine's readiness route skips its generic duration check; it is repeated here.
    if type(duration) not in (int, float) or not math.isfinite(duration) or not 0 < duration <= 30:
        raise ValueError('Duration must be in (0, 30] seconds')
    validate_field_inspection(engine, {k: v for k, v in action.items() if k != 'closureReadiness'})
    state = engine.state.get(PROPERTY)
    if state is not None and state.get('closureBegan') is not None:
        raise ValueError('CLOSURE_READINESS_AFTER_CLOSURE_BEGAN')


def _intracranial(scene):
    key = scene.identity
    if key not in _intracranial_memo:
        from .surgical_brain_shift import intracranial_region_ids
        try:
            ids = intracranial_region_ids(scene)
        except ValueError:
            ids = [r['id'] for r in scene.regions if r['material'] in ('soft_tissue', 'tumor', 'vessel')]
        _intracranial_memo.clear()
        _intracranial_memo[key] = np.asarray(ids, dtype=np.int64)
    return _intracranial_memo[key]


def cavity_cells(engine):
    """Current raster cells of the resection cavity: removed intracranial tissue at its current position."""
    scene = engine.scene
    removed = np.asarray(engine.state['removed'], dtype=np.int64)
    if not len(removed):
        return np.zeros(0, dtype=np.int64)
    removed = removed[np.isin(scene.labels.ravel()[removed], _intracranial(scene))]
    bodies = engine._operative_body_for_cell
    removed = np.asarray([c for c in removed.tolist() if c not in bodies], dtype=np.int64)
    if not len(removed):
        return np.zeros(0, dtype=np.int64)
    from .surgical_brain_shift import current_cells
    return np.asarray(current_cells(engine, removed), dtype=np.int64)


def cavity_columns(engine):
    """(i, j) columns of the current resection cavity: removed intracranial tissue at its current position."""
    cells = cavity_cells(engine)
    if not len(cells):
        return set()
    i, j, _ = np.unravel_index(cells, engine.scene.shape)
    return set(zip(i.tolist(), j.tolist()))


# ---------------------------------------------------------------------------
# Revision 2: the cavity wall seen along declared directions
# ---------------------------------------------------------------------------

def _occupied(engine):
    """Dense current occupancy (True where tissue, bone, membrane or a moved flap lies)."""
    count = int(np.prod(engine.scene.shape))
    return np.asarray(engine.occupancy()[np.arange(count, dtype=np.int64)]) != 0


def wall_cells(engine, occupied):
    """Occupied current cells face-adjacent to a vacated cavity cell, sorted."""
    shape = engine.scene.shape
    cavity = cavity_cells(engine)
    cavity = cavity[~occupied[cavity]] if len(cavity) else cavity
    if not len(cavity):
        return np.zeros(0, dtype=np.int64)
    ijk = np.column_stack(np.unravel_index(cavity, shape))
    found = []
    for axis in range(3):
        for offset in (-1, 1):
            moved = ijk.copy()
            moved[:, axis] += offset
            inside = (moved[:, axis] >= 0) & (moved[:, axis] < shape[axis])
            found.append(np.ravel_multi_index(tuple(moved[inside].T), shape))
    near = np.unique(np.concatenate(found))
    return near[occupied[near]]


def runs(cells):
    """Sorted integer ids as [start, count] runs (compact for recorded sets)."""
    cells = np.unique(np.asarray(cells, dtype=np.int64))
    if not len(cells):
        return []
    breaks = np.flatnonzero(np.diff(cells) != 1) + 1
    starts = np.concatenate(([0], breaks))
    ends = np.concatenate((breaks, [len(cells)]))
    return [[int(cells[a]), int(b - a)] for a, b in zip(starts, ends)]


def from_runs(rows):
    if not rows:
        return np.zeros(0, dtype=np.int64)
    return np.concatenate([np.arange(start, start + count, dtype=np.int64) for start, count in rows])


_FACE_NORMALS = np.array([(-1, 0, 0), (1, 0, 0), (0, -1, 0), (0, 1, 0), (0, 0, -1), (0, 0, 1)], dtype=np.int64)


def exposed_faces(engine, occupied, wall):
    """Faces of wall cells toward an unoccupied cell: (owner index into ``wall``, index-space face normal)."""
    shape = np.asarray(engine.scene.shape)
    ijk = np.column_stack(np.unravel_index(np.asarray(wall, dtype=np.int64), engine.scene.shape))
    owners, normals = [], []
    for normal in _FACE_NORMALS:
        moved = ijk + normal
        inside = ((moved >= 0) & (moved < shape)).all(axis=1)
        index = np.flatnonzero(inside)
        flat = np.ravel_multi_index(tuple(moved[index].T), engine.scene.shape)
        index = index[~occupied[flat]]
        owners.append(index)
        normals.append(np.broadcast_to(normal, (len(index), 3)))
    if not owners:
        return np.zeros(0, dtype=np.int64), np.zeros((0, 3), dtype=np.int64)
    return np.concatenate(owners), np.concatenate(normals)


def face_starts(engine, wall, owners, normals):
    """Index-space start points just outside each exposed face."""
    ijk = np.column_stack(np.unravel_index(np.asarray(wall, dtype=np.int64)[owners], engine.scene.shape))
    return ijk.astype(float) + (.5 + 1e-6) * normals


def march(engine, occupied, starts, outward, *, liquid=None):
    """Sightlines from index-space ``starts`` along ``outward`` (unit RAS) through vacated cells only.

    Returns ``blocked`` (the line met an occupied cell before leaving the grid),
    the liquid thickness crossed (mm, from per-cell fill fractions) and the
    (ray, cell) pairs of liquid cells crossed. ``liquid`` is a pair of sorted
    cell ids and fill fractions, or None to march geometry only.
    """
    scene = engine.scene
    shape = np.asarray(scene.shape)
    origin = np.asarray(starts, dtype=float).reshape(-1, 3)
    step_mm = RAY_STEP_VOXELS * float(np.min(scene.spacing))
    delta = (np.asarray(scene.inverse, dtype=float)[:3, :3] @ np.asarray(outward, dtype=float)) * step_mm
    blocked = np.zeros(len(origin), dtype=bool)
    thickness = np.zeros(len(origin))
    pairs = []
    active = np.arange(len(origin))
    limit = int(math.ceil(float(np.linalg.norm(shape)) / max(float(np.linalg.norm(delta)), 1e-9))) + 2
    for n in range(0, limit + 1):
        if not len(active):
            break
        index = np.rint(origin[active] + n * delta).astype(np.int64)
        outside = ((index < 0) | (index >= shape)).any(axis=1)
        active = active[~outside]
        index = index[~outside]
        if not len(active):
            break
        flat = np.ravel_multi_index(tuple(index.T), scene.shape)
        hit = occupied[flat]
        blocked[active[hit]] = True
        keep = ~hit
        active, flat = active[keep], flat[keep]
        if liquid is not None and len(liquid[0]) and len(active):
            ids, fill = liquid
            where = np.clip(np.searchsorted(ids, flat), 0, len(ids) - 1)
            wet = ids[where] == flat
            if wet.any():
                thickness[active[wet]] += fill[where[wet]] * step_mm
                pairs.append(np.column_stack((active[wet], flat[wet])))
    pairs = np.unique(np.concatenate(pairs), axis=0) if pairs else np.zeros((0, 2), dtype=np.int64)
    return blocked, thickness, pairs


def _in_field(engine, starts, outward, aim, radius):
    """Whether each sightline crosses the aim plane (normal to the grid's outward axis) inside the field disc."""
    scene = engine.scene
    inverse = np.asarray(scene.inverse, dtype=float)
    start = np.asarray(starts, dtype=float).reshape(-1, 3)
    target = inverse[:3, :3] @ np.asarray(aim, dtype=float) + inverse[:3, 3]
    velocity = inverse[:3, :3] @ np.asarray(outward, dtype=float)
    rise = target[2] - start[:, 2]
    along = np.where((rise > 0) & (velocity[2] > 1e-12), rise / max(velocity[2], 1e-12), 0.)
    at = start[:, :2] + along[:, None] * velocity[:2]
    offset = (at - target[:2]) * np.asarray(scene.spacing[:2], dtype=float)
    return np.hypot(offset[:, 0], offset[:, 1]) <= radius + 1e-9


def _segment_ray_distance(origins, outward, a, b):
    """Distance from each half-line origin + t * outward (t >= 0) to the segment ab."""
    e = np.asarray(b, dtype=float) - np.asarray(a, dtype=float)
    w0 = origins - np.asarray(a, dtype=float)
    u = np.asarray(outward, dtype=float)
    B, C = float(u @ e), float(e @ e)
    D, E = w0 @ u, w0 @ e
    denom = C - B * B
    if C <= 1e-18:
        s = np.zeros(len(origins))
        t = np.maximum(0., -D)
    elif denom > 1e-12:
        t = np.maximum(0., (B * E - C * D) / denom)
        s = np.clip((E + t * B) / C, 0., 1.)
    else:
        t = np.zeros(len(origins))
        s = np.clip(E / C, 0., 1.)
    for _ in range(3):
        t = np.maximum(0., s * B - D)
        if C > 1e-18:
            s = np.clip((E + t * B) / C, 0., 1.)
    gap = w0 + t[:, None] * u - s[:, None] * e
    return np.linalg.norm(gap, axis=1)


def hardware_blocked(engine, origins, outward):
    """Sightlines from RAS ``origins`` along ``outward`` that meet an instrument or a placed object."""
    from .surgical_motion import envelopes
    from .surgical_operative_exposure import object_envelopes
    origins = np.asarray(origins, dtype=float).reshape(-1, 3)
    blocked = np.zeros(len(origins), dtype=bool)
    capsules = []
    for obj in engine.state['operativeExposureV1']['objects']:
        if obj['status'] == 'retrieved' or obj.get('fieldDressingRevision') == 3:
            continue  # A lining hides the tissue beneath it, not the sightline above it.
        if obj.get('fieldDressingRevision') == 2 and obj['kind'] == 'hemostat':
            from .surgical_topical_sheet import blocked_columns
            blocked |= blocked_columns(engine, obj, origins, np.asarray(outward, dtype=float))
        else:
            capsules.extend(object_envelopes(engine, obj))
    for slot in engine.state['slots'].values():
        if slot['inserted']:
            capsules.extend(envelopes(engine.tools[slot['instrument']], engine.parameters(slot),
                                      slot['position'], slot['quaternion']))
    for a, b, radius, _ in capsules:
        blocked |= _segment_ray_distance(origins, outward, a, b) <= radius + 1e-9
    return blocked


def _ledger_totals(engine):
    """Fluid ledger totals for the field-wide tint: blood deposited into free liquid, added, removed, present."""
    state = engine.state
    bleeding = state.get('vesselBleedingV1') or {}
    return {'depositedBloodMm3': float(bleeding.get('depositedMm3', 0.)),
            'addedMm3': float(state['fluidAddedMm3']),
            'removedMm3': float(state['fluidRemovedMm3']) + float(state['fluidEscapedMm3']),
            'presentMm3': math.fsum(state['fluid'].values())}


def _update_tint(engine):
    """Upper bound of the blood share of the free liquid under the ledger's one uniform mixture.

    Between two samples the ledger gives blood deposited (dB), other liquid
    added (dI), liquid removed or escaped (dR) and present liquid. Whatever the
    order of events, blood present before keeps at most exp(-dR / Vmax) of
    itself, where Vmax is the most liquid present at any moment (the earlier
    present volume plus all additions); new blood keeps at most all of itself;
    and blood never exceeds the present liquid. An unexplained gain of liquid
    counts as blood. The first sample knows nothing and bounds the blood by all
    blood ever deposited. Other bleeding sources leave the tint UNKNOWN (opaque).
    """
    totals = _ledger_totals(engine)
    present = totals['presentMm3']
    previous = engine.state.get(TINT_PROPERTY)
    if engine.state.get('sources'):
        bound, basis = present, 'UNKNOWN: a bleeding source outside the vessel-bleeding ledger; read as whole blood'
    elif previous is None:
        bound, basis = min(present, totals['depositedBloodMm3']), 'first sample: all blood ever deposited'
    else:
        blood = max(0., totals['depositedBloodMm3'] - previous['depositedBloodMm3'])
        other = max(0., totals['addedMm3'] - previous['addedMm3'] - blood)
        removed = max(0., totals['removedMm3'] - previous['removedMm3'])
        unexplained = max(0., present - previous['presentMm3'] - (blood + other - removed))
        largest = previous['presentMm3'] + blood + other + unexplained
        kept = previous['bloodBoundMm3'] * (math.exp(-removed / largest) if largest > 1e-12 else 1.)
        bound, basis = min(present, kept + blood + unexplained), 'uniform-mixture upper bound since the last sample'
    bound = max(0., bound)
    engine.state[TINT_PROPERTY] = {**totals, 'revision': 1, 'bloodBoundMm3': bound,
                                   'samples': (previous or {}).get('samples', 0) + 1}
    share = bound / present if present > 1e-12 else 0.
    return {'bloodShareUpperBound': float(min(1., share)), 'basis': basis,
            'meaning': 'Field-wide tint from the fluid ledger (one uniform mixture); not a local composition.'}


def opaque_thickness_mm(scene):
    """The operator observation's occlusion law as a thickness: one voxel-equivalent over one column."""
    return float(scene.voxel_mm3) / float(scene.spacing[0] * scene.spacing[1])


def covered_wall(engine, wall):
    """Wall cells whose source cell lies under a placed or retained cover (``coveredCells``); revision 3."""
    covered = set()
    for obj in engine.state.get('operativeExposureV1', {}).get('objects', ()):
        if obj.get('coveredCells') and obj['status'] not in ('carried', 'retrieved'):
            covered.update(int(c) for c in obj['coveredCells'])
    if not covered or not len(wall):
        return np.zeros(len(wall), dtype=bool)
    occupancy = engine.occupancy()
    return np.array([bool(set(occupancy.material_ids([int(cell)])) & covered) for cell in wall.tolist()], dtype=bool)


def window_sample(engine, aim, radius, direction, revision=REVISION_2):
    """Which wall cells are seen along ``direction`` now, and the liquid on the unblocked sightlines.

    Revision 3 also removes covered wall (``covered_wall``) from the seen cells and reports it.
    """
    scene = engine.scene
    view = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
    outward = -view
    occupied = _occupied(engine)
    wall = wall_cells(engine, occupied)
    fluid = engine.state['fluid']
    keys = np.asarray(sorted(int(k) for k, v in fluid.items() if v > 0.), dtype=np.int64)
    amounts = np.asarray([fluid[str(k)] for k in keys.tolist()], dtype=float)
    fill = np.minimum(1., amounts / float(scene.voxel_mm3))
    from .surgical_fluid_hydrostatic import container_law, share_of_cells
    sight = None
    if container_law(engine.state):
        # Fluid law revision 4: sightlines cross the open space of partly carved cells, whose liquid
        # is spread over that space (surgical_fluid_container.Sight); the wall includes their material.
        from .surgical_fluid_container import Sight
        sight = Sight(engine, occupied)
        wall = sight.wall(wall)
        fill = sight.fill(keys, amounts, fill)
    # Fluid law revision 2 only: each cell's liquid counts at its body's blood share, so the
    # march returns the blood-equivalent thickness directly (no field-wide tint applies).
    body_shares = share_of_cells(engine, keys)
    if body_shares is not None:
        fill = fill * body_shares
    owners, normals = exposed_faces(engine, occupied, wall) if sight is None else sight.faces(wall)
    velocity = np.asarray(scene.inverse, dtype=float)[:3, :3] @ outward
    front = normals @ velocity > 1e-9  # A face is seen only from in front of it.
    owners, normals = owners[front], normals[front]
    starts = face_starts(engine, wall, owners, normals)
    if sight is None:
        blocked, thickness, pairs = march(engine, occupied, starts, outward, liquid=(keys, fill))
    else:
        blocked, thickness, pairs = sight.march(wall, owners, normals, starts, outward, (keys, fill))
    inside = _in_field(engine, starts, outward, aim, radius)
    candidates = ~blocked & inside
    hardware = np.zeros(len(starts), dtype=bool)
    if candidates.any():
        points = starts[candidates] @ np.asarray(scene.affine, dtype=float)[:3, :3].T + np.asarray(scene.affine)[:3, 3]
        hardware[candidates] = hardware_blocked(engine, points, outward)
    tint = _update_tint(engine)
    sightline = candidates & ~hardware
    blood_thickness = thickness if body_shares is not None else tint['bloodShareUpperBound'] * thickness
    opaque = sightline & (blood_thickness >= opaque_thickness_mm(scene) - 1e-12)
    clear_face = sightline & ~opaque

    def any_face(mask):
        result = np.zeros(len(wall), dtype=bool)
        result[owners[mask]] = True
        return result
    geometric, in_field, unhindered, seen_cells = (any_face(~blocked), any_face(candidates), any_face(sightline),
                                                   any_face(clear_face))
    seen = seen_cells
    covered = None
    if revision == REVISION_3:
        covered = covered_wall(engine, wall)
        seen = seen_cells & ~covered
    # Liquid on unblocked sightlines is what the view attributes, whether or not it is clear.
    on_sight = pairs[sightline[pairs[:, 0]]] if len(pairs) else pairs
    liquid_cells = np.unique(on_sight[:, 1]) if len(on_sight) else np.zeros(0, dtype=np.int64)
    columns = {}
    if len(liquid_cells):
        i, j, _ = np.unravel_index(liquid_cells, scene.shape)
        for a, b, cell in zip(i.tolist(), j.tolist(), liquid_cells.tolist()):
            columns[(a, b)] = columns.get((a, b), 0.) + float(fluid[str(cell)])
    visible = math.fsum(columns.values())
    sample = {'elapsedSeconds': engine.state['elapsedSeconds'], 'bindingDigest': binding(engine),
              'wallCells': int(len(wall)), 'wallRuns': runs(wall), 'seenRuns': runs(wall[seen]),
              'seenCells': int(seen.sum()), 'hiddenByGeometry': int((~geometric).sum()),
              'outsideField': int((geometric & ~in_field).sum()), 'hiddenByHardware': int((in_field & ~unhindered).sum()),
              'hiddenByLiquid': int((unhindered & ~seen_cells).sum()), 'visibleLiquidMm3': visible,
              'liquidColumns': [[a, b, v] for (a, b), v in sorted(columns.items())],
              'tint': tint, 'opaqueBloodThicknessMm': opaque_thickness_mm(scene)}
    if body_shares is not None:
        cell_share = dict(zip(keys.tolist(), body_shares.tolist()))
        sample['visibleBloodMm3'] = math.fsum(float(fluid[str(c)]) * cell_share.get(int(c), 0.) for c in liquid_cells.tolist())
        sample['tintBasis'] = 'per-body blood share (fluid law revision 2)'
    if covered is not None:
        sample.update(coveredWallCells=int(covered.sum()), coveredRuns=runs(wall[covered]),
                      bedBeneathCovered='UNKNOWN')
    return sample


def window(engine, action):
    """The revision-2 or -3 block recorded with a readiness window's axial samples; ``sample`` is taken at each end."""
    vector, tilt = view_direction(engine, action['closureReadiness'])
    # Field-tint and window state are checked by the reference step only.
    engine.__dict__['_native_disabled'] = 'closure-readiness-v2'
    return {'revision': action['closureReadiness']['revision'], 'viewDirectionRas': vector.tolist(), 'tiltDeg': tilt}


def unseeable(engine, occupied, wall, sight=None):
    """Wall cells that no sampled admissible direction sees (geometry only: liquid and hardware can be cleared).

    With ``sight`` (fluid law revision 4, ``surgical_fluid_container.Sight``) the faces look into open space and the
    sightlines cross open sub-samples of partly carved cells, as ``window_sample`` does.
    """
    if not len(wall):
        return np.zeros(0, dtype=bool)
    normal = np.asarray(engine.scene.affine[:3, 2], dtype=float) / engine.scene.spacing[2]
    helper = np.array([1., 0., 0.]) if abs(normal[0]) < .9 else np.array([0., 1., 0.])
    first = np.cross(normal, helper)
    first /= np.linalg.norm(first)
    second = np.cross(normal, first)
    owners, normals = exposed_faces(engine, occupied, wall) if sight is None else sight.faces(wall)
    starts = face_starts(engine, wall, owners, normals)
    inverse = np.asarray(engine.scene.inverse, dtype=float)[:3, :3]
    hidden = np.ones(len(wall), dtype=bool)
    dry = (np.zeros(0, dtype=np.int64), np.zeros(0))
    for tilt, count in ADMISSIBLE_SAMPLES:
        for n in range(count):
            azimuth = 2 * math.pi * n / count
            t = math.radians(tilt)
            outward = (math.cos(t) * normal + math.sin(t) * (math.cos(azimuth) * first + math.sin(azimuth) * second))
            todo = np.flatnonzero(hidden[owners] & (normals @ (inverse @ outward) > 1e-9))
            if not hidden.any():
                return hidden
            if not len(todo):
                continue
            if sight is None:
                blocked, _, _ = march(engine, occupied, starts[todo], outward)
            else:
                blocked, _, _ = sight.march(wall, owners[todo], normals[todo], starts[todo], outward, dry)
            hidden[owners[todo[~blocked]]] = False
    return hidden


def _windows(engine):
    """The two most recent axial inspections, if they are the two most recent actions."""
    rows = [(index, row) for index, row in enumerate(engine.state['observations'])
            if row.get('kind') == 'surface-fluid-inspection']
    if len(rows) < 2:
        return None, 'Two recorded axial observation windows are required.'
    (i, first), (j, second) = rows[-2:]
    count = len(engine.actions)
    if second['actionNumber'] != count or first['actionNumber'] != count - 1:
        return None, 'The two windows must be the two actions immediately before this assessment.'
    return (i, first, j, second), None


def _column_changes(before, after):
    """Signed liquid change per attributed column; columns that emptied report their loss."""
    old = {tuple(p['ij']): p['mixedFluidMm3'] for p in before['pools']}
    new = {tuple(p['ij']): p['mixedFluidMm3'] for p in after['pools']}
    return {ij: new.get(ij, 0.) - old.get(ij, 0.) for ij in sorted(old.keys() | new.keys())}


def _field_criteria(engine):
    """Criteria (b), (c) and (d) from the two recorded windows."""
    from .surgical_resection_assessment import _field_columns
    found, problem = _windows(engine)
    if found is None:
        failed = {'passed': False, 'reason': problem}
        return dict(failed), dict(failed), dict(failed)
    i, first, j, second = found
    samples = [first['before'], first['after'], second['before'], second['after']]
    durations = [first['after']['elapsedSeconds'] - first['before']['elapsedSeconds'],
                 second['after']['elapsedSeconds'] - second['before']['elapsedSeconds']]
    footprints = [sample.get('assessableColumns') for sample in samples]
    evidence = {'observationIndices': [i, j], 'actionNumbers': [first['actionNumber'], second['actionNumber']],
                'aimRasMm': first['aimRasMm'], 'radiusMm': first['radiusMm'], 'windowSeconds': durations}
    problem = None
    if first.get('fieldOpticsRevision') != 2 or second.get('fieldOpticsRevision') != 2:
        problem = 'Both windows need the hardware-aware field optics.'
    elif first['aimRasMm'] != second['aimRasMm'] or first['radiusMm'] != second['radiusMm']:
        problem = 'The two windows do not share one aim and footprint.'
    elif min(durations) < WINDOW_SECONDS - 1e-6:
        problem = f'Each window must last at least {WINDOW_SECONDS:g} s.'
    elif abs(second['before']['elapsedSeconds'] - first['after']['elapsedSeconds']) > 1e-6:
        problem = 'The windows are not consecutive in time.'
    elif any(f is None for f in footprints):
        problem = 'The windows did not record their column footprint (declare fieldRadiusMm).'
    elif any([tuple(c[:2]) for c in f] != [tuple(c[:2]) for c in footprints[0]] for f in footprints):
        problem = 'The assessable footprint changed between samples.'
    if problem is not None:
        failed = {'passed': False, 'reason': problem, **evidence}
        return dict(failed), dict(failed), dict(failed)
    # (b) The declared footprint against the current cavity.
    columns, _ = _field_columns(engine.scene, first['aimRasMm'], radius=first['radiusMm'])
    ii, jj, _ = np.unravel_index(columns[:, 0], engine.scene.shape)
    footprint = set(zip(ii.tolist(), jj.tolist()))
    cavity = cavity_columns(engine)
    outside = sorted(cavity - footprint)
    coverage = {'passed': not outside, 'footprintColumns': len(footprint),
                'cavityColumns': len(cavity), 'cavityColumnsOutsideFootprint': len(outside),
                'aimRasMm': first['aimRasMm'], 'radiusMm': first['radiusMm'],
                'definition': 'Columns of removed intracranial tissue at its current position, along the '
                              'declared axial view; the footprint must contain all of them.',
                'reason': (None if not outside else
                           f'{len(outside)} cavity columns lie outside the declared footprint; widen or re-aim it.')}
    # (c) Seen fraction of the footprint and of the cavity at every window end.
    footprint_fraction, cavity_fraction = [], []
    hidden_liquid, hidden_hardware = [], []
    for sample, listed in zip(samples, footprints):
        total = len(footprint)
        seen = {(a, b) for a, b, k in listed if k is not None}
        hidden_liquid.append(sum(1 for c in listed if c[2] is None))
        hidden_hardware.append(sample.get('hardwareOccludedColumns'))
        footprint_fraction.append(len(seen & footprint) / total if total else 0.)
        cavity_fraction.append(len(seen & cavity) / len(cavity) if cavity else 1.)
    worst = min(footprint_fraction + cavity_fraction)
    seen_ok = worst >= MIN_ASSESSABLE_FRACTION - 1e-12
    visibility = {'passed': bool(seen_ok), **evidence,
                  'minimumAssessableFraction': MIN_ASSESSABLE_FRACTION,
                  'footprintSeenFraction': footprint_fraction, 'cavitySeenFraction': cavity_fraction,
                  'columnsHiddenByLiquid': hidden_liquid, 'columnsHiddenByHardware': hidden_hardware,
                  'liningCoveredColumns': [sample.get('liningCoveredColumns', 0) for sample in samples],
                  'reason': (None if seen_ok else
                             f'Only {worst:.2f} of the columns were seen at a window end; hardware or pooled '
                             'liquid hid the rest. Clear the field and observe again.')}
    # (d) Signed per-column change over every attributed column; a net loss left the view.
    windows = []
    for before, after in ((first['before'], first['after']), (second['before'], second['after'])):
        changes = _column_changes(before, after)
        gain = math.fsum(max(0., v) for v in changes.values())
        loss = math.fsum(max(0., -v) for v in changes.values())
        windows.append({'grossGainMm3': gain, 'grossLossMm3': loss, 'netMm3': gain - loss,
                        'drainedOutOfViewMm3': max(0., loss - gain),
                        'largestColumnGainMm3': max([0., *changes.values()]),
                        'largestColumnLossMm3': max([0., *(-v for v in changes.values())]),
                        'attributedColumns': len(changes)})
    quiet = all(w['grossGainMm3'] < RETURN_THRESHOLD_MM3 and w['largestColumnGainMm3'] < RETURN_THRESHOLD_MM3
                for w in windows)
    retained = all(w['drainedOutOfViewMm3'] < DRAIN_TOLERANCE_MM3 for w in windows)
    passed = bool(quiet and retained)
    return_record = {
        'passed': passed, 'windows': windows, 'thresholdMm3PerWindow': RETURN_THRESHOLD_MM3,
        'impliedRateMm3PerSecond': IMPLIED_RATE_MM3_PER_S, 'drainToleranceMm3PerWindow': DRAIN_TOLERANCE_MM3,
        'thresholdProvenance': 'assumed-research: one voxel-equivalent per 20 s window',
        'method': 'Signed change per column whose liquid the view attributes; gross gain, gross loss and the net '
                  'loss that left the attributed columns are all reported.',
        'reason': (None if passed else 'Visible return reached the threshold.' if not quiet else
                   'Liquid drained from the seen columns into volume the view cannot see.')}
    return coverage, visibility, return_record


def _windows_v2(engine):
    """The readiness windows that are the actions immediately before this record, grouped in pairs.

    A window lasts at least ``WINDOW_SECONDS``; a shorter revision-2 look (for
    example during irrigation) ends the run of windows and is not judged.
    """
    rows = {row['actionNumber']: (index, row) for index, row in enumerate(engine.state['observations'])
            if row.get('kind') == 'surface-fluid-inspection' and 'closureWindow' in row
            and row['after']['elapsedSeconds'] - row['before']['elapsedSeconds'] >= WINDOW_SECONDS - 1e-6}
    found = []
    number = len(engine.actions)
    while number in rows and len(found) < 2 * MAX_VIEW_DIRECTIONS + 1:
        found.append(rows[number])
        number -= 1
    found.reverse()
    if len(found) < 2:
        return None, 'At least one matched pair of readiness windows must immediately precede this record.'
    if len(found) % 2:
        found = found[1:]  # An unpaired earlier window is not part of this record.
    if len(found) > 2 * MAX_VIEW_DIRECTIONS:
        found = found[-2 * MAX_VIEW_DIRECTIONS:]
    return [found[n:n + 2] for n in range(0, len(found), 2)], None


def _pair_problem(first, second, revision=REVISION_2):
    a, b = first['closureWindow'], second['closureWindow']
    if a['revision'] != revision or b['revision'] != revision:
        return f'A revision-{revision} record consumes only revision-{revision} readiness windows.'
    durations = [first['after']['elapsedSeconds'] - first['before']['elapsedSeconds'],
                 second['after']['elapsedSeconds'] - second['before']['elapsedSeconds']]
    if first.get('fieldOpticsRevision') != 2 or second.get('fieldOpticsRevision') != 2:
        return 'Both windows need the hardware-aware field optics.'
    if (first['aimRasMm'] != second['aimRasMm'] or first['radiusMm'] != second['radiusMm']
            or a['viewDirectionRas'] != b['viewDirectionRas']):
        return 'The two windows of a pair do not share one aim, footprint and direction.'
    if min(durations) < WINDOW_SECONDS - 1e-6:
        return f'Each window must last at least {WINDOW_SECONDS:g} s.'
    return None


def _column_change_v2(before, after):
    old = {(a, b): v for a, b, v in before['liquidColumns']}
    new = {(a, b): v for a, b, v in after['liquidColumns']}
    return {ij: new.get(ij, 0.) - old.get(ij, 0.) for ij in sorted(old.keys() | new.keys())}


def _field_criteria_v2(engine, revision=REVISION_2):
    """Criteria (b), (c), (d) and the unseeable-wall cap from angled window pairs bound to one state digest."""
    pairs, problem = _windows_v2(engine)
    names = ('footprintCoversCavity', 'fieldVisible', 'visibleReturn', 'wallSeeable')
    if pairs is None:
        return {name: {'passed': False, 'reason': problem} for name in names}
    windows = [row for pair in pairs for _, row in pair]
    evidence = {'observationIndices': [index for pair in pairs for index, _ in pair],
                'actionNumbers': [row['actionNumber'] for row in windows],
                'directions': [{'viewDirectionRas': pair[0][1]['closureWindow']['viewDirectionRas'],
                                'tiltDeg': pair[0][1]['closureWindow']['tiltDeg'],
                                'aimRasMm': pair[0][1]['aimRasMm'], 'radiusMm': pair[0][1]['radiusMm']}
                               for pair in pairs]}
    digest = binding(engine)
    samples = [row['closureWindow'][phase] for row in windows for phase in ('before', 'after')]
    directions = [tuple(pair[0][1]['closureWindow']['viewDirectionRas']) for pair in pairs]
    problem = next((p for p in (_pair_problem(pair[0][1], pair[1][1], revision) for pair in pairs) if p), None)
    if problem is None and len(set(directions)) != len(directions):
        problem = 'Each direction contributes one matched pair.'
    if problem is None and any(abs(later['before']['elapsedSeconds'] - earlier['after']['elapsedSeconds']) > 1e-6
                               for earlier, later in zip(windows, windows[1:])):
        problem = 'The windows are not consecutive in time.'
    if problem is None and any(sample['bindingDigest'] != digest for sample in samples):
        problem = 'The windows were not all taken on the tissue and vessel state this record assesses.'
    if problem is not None:
        return {name: {'passed': False, 'reason': problem, **evidence} for name in names}
    occupied = _occupied(engine)
    wall = wall_cells(engine, occupied)
    sight = None
    from .surgical_fluid_hydrostatic import container_law
    if container_law(engine.state):
        # Fluid law revision 4: the wall the windows sample (partly carved cells and the cells behind them).
        from .surgical_fluid_container import Sight
        sight = Sight(engine, occupied)
        wall = sight.wall(wall)
    total = len(wall)
    # (b) Every cavity column lies inside some declared field disc (the ray test decides what is seen).
    cavity = cavity_cells(engine)
    outside = 0
    if len(cavity):
        ijk = np.column_stack(np.unravel_index(cavity, engine.scene.shape))
        xy = np.unique(ijk[:, :2], axis=0)
        covered = np.zeros(len(xy), dtype=bool)
        for pair in pairs:
            row = pair[0][1]
            at = engine.scene.inverse[:2, :3] @ np.asarray(row['aimRasMm'], dtype=float) + engine.scene.inverse[:2, 3]
            gap = (xy - at) * np.asarray(engine.scene.spacing[:2], dtype=float)
            covered |= np.hypot(gap[:, 0], gap[:, 1]) <= row['radiusMm'] + 1e-9
        outside = int((~covered).sum())
    coverage = {'passed': outside == 0, 'cavityColumnsOutsideFields': outside, **evidence,
                'definition': 'Every column of removed intracranial tissue at its current position lies inside a '
                              'declared field disc; what is actually seen is decided by the wall sightlines.',
                'reason': None if outside == 0 else f'{outside} cavity columns lie outside every declared field.'}
    # Union of wall cells seen at all four ends of some pair.
    union = np.zeros(0, dtype=np.int64)
    per_direction = []
    for pair in pairs:
        sets = [from_runs(row['closureWindow'][phase]['seenRuns']) for _, row in pair for phase in ('before', 'after')]
        common = sets[0]
        for other in sets[1:]:
            common = np.intersect1d(common, other, assume_unique=True)
        common = np.intersect1d(common, wall, assume_unique=True)
        per_direction.append({'tiltDeg': pair[0][1]['closureWindow']['tiltDeg'], 'seenAtAllEnds': int(len(common)),
                              'hiddenByLiquid': [row['closureWindow'][p]['hiddenByLiquid'] for _, row in pair
                                                 for p in ('before', 'after')],
                              'hiddenByHardware': [row['closureWindow'][p]['hiddenByHardware'] for _, row in pair
                                                   for p in ('before', 'after')],
                              'tintShare': [row['closureWindow'][p]['tint']['bloodShareUpperBound'] for _, row in pair
                                            for p in ('before', 'after')],
                              **({'coveredWallCells': [row['closureWindow'][p]['coveredWallCells'] for _, row in pair
                                                       for p in ('before', 'after')]}
                                 if revision == REVISION_3 else {})})
        union = np.union1d(union, common)
    fraction = len(union) / total if total else 1.
    seen_ok = fraction >= MIN_ASSESSABLE_FRACTION - 1e-12
    visibility = {'passed': bool(seen_ok), **evidence, 'minimumAssessableFraction': MIN_ASSESSABLE_FRACTION,
                  'wallCells': total, 'wallSeenFraction': fraction, 'byDirection': per_direction,
                  'definition': 'Wall cells (occupied, face-adjacent to the vacated cavity) seen at all four window '
                                'ends of at least one direction: sightline through vacated cells only, inside the '
                                'field disc, clear of hardware, crossing clear liquid.',
                  'reason': (None if seen_ok else
                             f'Only {fraction:.2f} of the wall was seen; geometry, hardware or tinted liquid hid the '
                             'rest. Clear the field, irrigate until clear or add a direction.')}
    if revision == REVISION_3:
        covered = covered_wall(engine, wall)
        visibility.update(
            coveredWallCells=int(covered.sum()), bedBeneathCovered='UNKNOWN',
            definition=visibility['definition'] + ' Wall under a placed or retained cover (lining, patty) is not seen.',
            reason=(None if seen_ok else
                    f'Only {fraction:.2f} of the wall was seen; geometry, hardware, tinted liquid or '
                    f'{int(covered.sum())} covered wall cells (bed beneath UNKNOWN) hid the rest.'))
    hidden = unseeable(engine, occupied, wall, sight)
    lost = wall[hidden]
    share = len(lost) / total if total else 0.
    cap_ok = share <= MAX_UNSEEABLE_WALL_FRACTION + 1e-12
    seeable = {'passed': bool(cap_ok), 'wallCells': total, 'unseeableWallCells': lost[:500].tolist(),
               'unseeableCount': int(len(lost)), 'unseeableFraction': share,
               'capFraction': MAX_UNSEEABLE_WALL_FRACTION, 'tiltLimitDeg': VIEW_TILT_LIMIT_DEG,
               'sampledDirections': sum(count for _, count in ADMISSIBLE_SAMPLES),
               'meaning': 'Wall no sampled admissible microscope direction can see (geometry only).',
               'reason': (None if cap_ok else
                          f'{len(lost)} wall cells ({share:.3f}) cannot be seen from any admissible direction.')}
    # (d) Level and blood content of the liquid on unblocked sightlines, per window.
    rows = []
    for row in windows:
        before, after = row['closureWindow']['before'], row['closureWindow']['after']
        changes = _column_change_v2(before, after)
        gain = math.fsum(max(0., v) for v in changes.values())
        loss = math.fsum(max(0., -v) for v in changes.values())
        # Fluid law revision 2 samples carry the per-body blood content; others the field-wide tint.
        blood_before = before.get('visibleBloodMm3', before['tint']['bloodShareUpperBound'] * before['visibleLiquidMm3'])
        blood_after = after.get('visibleBloodMm3', after['tint']['bloodShareUpperBound'] * after['visibleLiquidMm3'])
        rows.append({'actionNumber': row['actionNumber'], 'tiltDeg': row['closureWindow']['tiltDeg'],
                     'grossGainMm3': gain, 'grossLossMm3': loss, 'netMm3': gain - loss,
                     'drainedOutOfViewMm3': max(0., loss - gain),
                     'largestColumnGainMm3': max([0., *changes.values()]), 'attributedColumns': len(changes),
                     'visibleLiquidMm3': [before['visibleLiquidMm3'], after['visibleLiquidMm3']],
                     'tintShare': [before['tint']['bloodShareUpperBound'], after['tint']['bloodShareUpperBound']],
                     'bloodContentRiseMm3': blood_after - blood_before})
    quiet = all(w['grossGainMm3'] < RETURN_THRESHOLD_MM3 and w['largestColumnGainMm3'] < RETURN_THRESHOLD_MM3
                for w in rows)
    retained = all(w['drainedOutOfViewMm3'] < DRAIN_TOLERANCE_MM3 for w in rows)
    clean = all(w['bloodContentRiseMm3'] < BLOOD_RISE_TOLERANCE_MM3 for w in rows)
    passed = bool(quiet and retained and clean)
    liquid = {'passed': passed, 'windows': rows, 'thresholdMm3PerWindow': RETURN_THRESHOLD_MM3,
              'impliedRateMm3PerSecond': IMPLIED_RATE_MM3_PER_S, 'drainToleranceMm3PerWindow': DRAIN_TOLERANCE_MM3,
              'bloodRiseToleranceMm3PerWindow': BLOOD_RISE_TOLERANCE_MM3,
              'thresholdProvenance': 'assumed-research: one voxel-equivalent per 20 s window; blood rise tolerance '
                                     'equal to the drain tolerance',
              'tintProvenance': 'fluid ledger, one field-wide uniform mixture (upper bound); a declared observation '
                                'model, not a local composition',
              'method': 'Signed change per column of the liquid on unblocked sightlines; the visible blood content is '
                        'the field-wide share times that liquid.',
              'reason': (None if passed else 'Visible return reached the threshold.' if not quiet else
                         'Liquid drained from the seen columns into volume the view cannot see.' if not retained else
                         'The visible liquid\'s blood content rose.')}
    return {'footprintCoversCavity': coverage, 'fieldVisible': visibility, 'visibleReturn': liquid,
            'wallSeeable': seeable}


def _ledger(engine):
    """Engine-ledger bleeding state. Never gates closure and never reaches the operator."""
    state = engine.state.get('vesselBleedingV1')
    if state is None:
        return {'status': 'UNKNOWN', 'reason': 'No bleeding model is declared for this episode.',
                'evidenceClass': 'engine-ledger'}
    open_wounds = sorted(k for k, w in state['wounds'].items() if w['sealFraction'] < 1)
    active = [e for e in state.get('oozeCells', {}).values() if not e[3] and e[1] > 0]
    graph_ports = sorted(k for k, port in engine.state.get('vascularGraphV1', {}).get('ports', {}).items()
                         if isinstance(port, dict) and port.get('status', 'open') == 'open'
                         and not port.get('sealed', False))
    reservoir = math.fsum(state['reservoirMm3'].values())
    bleeding = bool(open_wounds or active or graph_ports or reservoir > 0.)
    return {'status': 'bleeding' if bleeding else 'none-modeled', 'openVesselWounds': open_wounds,
            'openGraphPorts': graph_ports, 'blockedReservoirMm3': reservoir,
            'activeOozeSites': len(active), 'activeOozeAreaMm2': math.fsum(e[1] for e in active),
            'rateMm3PerSecond': state.get('rateMm3PerSecond'), 'bloodLossMm3': state.get('bloodLossMm3'),
            'evidenceClass': 'engine-ledger',
            'meaning': 'Hidden model state, kept for the debrief. It does not decide closure.'}


def _objects(engine):
    objects = engine.state.get('operativeExposureV1', {}).get('objects', [])
    retained, outstanding, counted = [], [], []
    for obj in objects:
        if obj.get('body') != 'field':
            continue
        if obj['status'] == 'intended-retained':
            row = {'id': obj['id'], 'kind': obj['kind'], 'revision': obj.get('fieldDressingRevision'),
                   'bedBeneath': 'UNKNOWN'}
            if 'coveredCells' in obj:
                row['coveredSourceCells'] = len(obj['coveredCells'])
                row['coveredAreaMm2'] = obj.get('coveredAreaMm2')
            retained.append(row)
        elif obj['status'] == 'retrieved':
            counted.append(obj['id'])
        else:
            outstanding.append({'id': obj['id'], 'kind': obj['kind'], 'status': obj['status']})
    return ({'passed': True, 'retainedHaemostats': retained,
             'meaning': 'Each retained haemostat covers a bed whose state beneath it is UNKNOWN.'},
            {'passed': not outstanding, 'countedOut': counted, 'outstanding': outstanding,
             'exposureStays': sum(o['kind'] == 'retaining-stay' and o['status'] == 'placed' for o in objects),
             'meaning': 'Removable field items must be retrieved. Exposure stays are removed during closure.'})


def binding(engine):
    """Digest of the removed cells and vessel wound identifiers the record assessed."""
    wounds = sorted((engine.state.get('vesselBleedingV1') or {}).get('wounds', {}))
    payload = json.dumps({'removed': sorted(int(c) for c in engine.state['removed']), 'wounds': wounds},
                         separators=(',', ':'))
    return 'sha256:' + hashlib.sha256(payload.encode()).hexdigest()


def record(engine, action):
    request = action['closureReadiness']
    stop = engine.state.get('resectionAssessmentV1')
    stopped = stop is not None and stop['decision'] == 'stop'
    decision = {'passed': stopped, 'actionNumber': stop['actionNumber'] if stop else None,
                'reason': stop['reason'] if stop else None,
                'category': STOP_REASONS.get(stop['reason']) if stop else None,
                'note': stop.get('note') if stop else None,
                'residualEstimateMm3': request.get('residualEstimateMm3', 'UNKNOWN')}
    if not stopped:
        decision['problem'] = 'No recorded stop decision precedes this assessment.'
    revision = request['revision']
    if revision in WINDOW_REVISIONS:
        field = _field_criteria_v2(engine, revision)
    else:
        coverage, visibility, liquid = _field_criteria(engine)
        field = {'footprintCoversCavity': coverage, 'fieldVisible': visibility, 'visibleReturn': liquid}
    haemostats, items = _objects(engine)
    criteria = {'stopDecision': decision, **field, 'retainedHaemostats': haemostats, 'itemsCounted': items}
    passed = all(row['passed'] for row in criteria.values())
    elapsed = engine.state['elapsedSeconds']
    ledger = _ledger(engine)
    if revision in WINDOW_REVISIONS and TINT_PROPERTY in engine.state:
        ledger['fieldTintLedger'] = copy.deepcopy(engine.state[TINT_PROPERTY])
    entry = {'revision': revision, 'provenance': 'engine-assessment-of-recorded-evidence',
             'actionNumber': len(engine.actions) + 1, 'elapsedSeconds': elapsed,
             **({'limitations': 'Gates on observable criteria only; the field tint is the fluid ledger\'s one '
                                'uniform mixture (an upper bound), not a local composition.'}
                if revision in WINDOW_REVISIONS else {}),
             'guarded': request['guarded'], 'passed': passed, 'criteria': criteria,
             'bindingDigest': binding(engine), 'validUntilElapsedSeconds': elapsed + VALIDITY_SECONDS,
             'engineLedger': ledger,
             'functionalMargin': 'UNKNOWN', 'patientOutcome': 'UNKNOWN'}
    if 'note' in request:
        entry['note'] = request['note']
    state = engine.state.setdefault(PROPERTY, {'revision': REVISION, 'guarded': False, 'records': [],
                                               'closureBegan': None})
    state['guarded'] = state['guarded'] or request['guarded']
    state['records'].append(entry)
    # Closure transitions are checked by the reference step only.
    engine.__dict__['_native_disabled'] = 'closure-readiness-v1'
    failed = sorted(name for name, row in criteria.items() if not row['passed'])
    return {'status': 'accepted', 'reason': None, 'completedFraction': 1.,
            'events': [{'kind': 'closure_readiness_assessed', 'passed': passed, 'guarded': state['guarded'],
                        'failedCriteria': failed, 'actionNumber': entry['actionNumber']}]}


def _layer_closing(before, after):
    """Whether this transition starts returning the dura, bone or scalp, or places a closure fixture."""
    old = before.state['operativeExposureV1']
    new = after.state['operativeExposureV1']
    for name in ('dura', 'scalp'):
        if new['bodies'][name]['angleRad'] < old['bodies'][name]['angleRad'] - 1e-9:
            return name + ' returned'
    if old['bodies']['bone']['status'] == 'parked' and new['bodies']['bone']['status'] != 'parked':
        return 'bone flap lifted from its rest'
    states = {o['id']: o['status'] for o in old['objects']}
    for obj in new['objects']:
        if obj['kind'] in ('suture', 'bone-anchor') and obj['id'] not in states:
            return 'closure fixture placed'
        if (obj['kind'] == 'retaining-stay' and obj['body'] == 'dura' and states.get(obj['id']) == 'placed'
                and obj['status'] != 'placed'):
            return 'dural stay removed'
    return None


def _field_uncovered(engine):
    return engine.state['operativeExposureV1']['bodies']['dura']['angleRad'] > 1e-6


def check_transition(before, after, action):
    """Refuse or annotate each closure transition while the field is uncovered (opt-in state only)."""
    state = after.state.get(PROPERTY)
    if state is None or action.get('operation') == OPERATION:
        return
    if state.get('closureBegan') is not None and not _field_uncovered(before):
        return
    reason = _layer_closing(before, after)
    if reason is None:
        return
    latest = state['records'][-1]
    unchanged = binding(before) == latest['bindingDigest']
    valid = before.state['elapsedSeconds'] <= latest['validUntilElapsedSeconds'] + 1e-9
    current = latest['passed'] and unchanged and valid
    if state['guarded'] and not current:
        why = ('did not pass' if not latest['passed'] else
               'was taken on different tissue or vessel state' if not unchanged else 'has expired')
        raise ValueError(f'CLOSURE_READINESS_REQUIRED: the most recent closure readiness record {why}')
    check = {'actionNumber': len(before.actions) + 1, 'trigger': reason,
             'readinessActionNumber': latest['actionNumber'],
             'haemostasis': 'resolved-by-recorded-criteria' if current else 'unresolved'}
    if state.get('closureBegan') is None:
        ledger = _ledger(before)
        check['unseenBleedingAtClosure'] = (
            ledger if ledger['status'] != 'none-modeled' else {'status': 'none-modeled'})
        if ledger['status'] == 'bleeding':
            check['unseenBleedingAtClosure']['consequence'] = (
                'Closure began over modeled bleeding the windows did not show: a postoperative haematoma risk. '
                'Clinical significance UNKNOWN.')
        state['closureBegan'] = check
        state['closureChecks'] = []
    state['closureChecks'].append({k: v for k, v in check.items() if k != 'unseenBleedingAtClosure'})


def view(engine):
    state = engine.state.get(PROPERTY)
    return None if state is None else copy.deepcopy(state)


def operator_view(engine):
    """The operator sees the observable record; the engine ledger and unseen bleeding stay hidden."""
    state = view(engine)
    if state is None:
        return None
    for entry in state['records']:
        entry.pop('engineLedger', None)
    if state.get('closureBegan'):
        state['closureBegan'].pop('unseenBleedingAtClosure', None)
    return state
