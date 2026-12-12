"""Access strategies on a host-rehearsal working grid, measured before any opening is committed.

Planning only: no engine action, no state change. A candidate is a head position, a craniotomy (centre on
the calvarium along an axis through the lesion centroid, radius), a dural opening (the recorded
horseshoe, its radius set by a margin inside the bone edge), a cortical entry and corticotomy, and the
straight-tool working cone they leave. For each candidate the planner reports, from geometry and the
engine's own laws where cheap:

* the planned extent a straight aspirator can reach: a tip centre inset ``TIP_INSET_MM`` inside the
  extent (the staged operator's rule), on a straight line inside ``TOOL_CONE_DEG`` of the opening axis
  whose ball path keeps the same inset from tissue that is not removed by decision, whose shaft clears
  retained bone, dura and scalp by its radius plus the operator's slack and whose 10 mm handpiece clears
  them beyond 80 mm (the recorded instrument assembly);
* the cavity wall that the closure-readiness law can see from its admissible microscope directions
  (``surgical_closure_readiness.march`` and its tilt rings, reused read-only, about the candidate axis);
* the corticotomy's cortex, white matter and tract-estimate membership, tract-estimate membership inside
  the reachable extent, and the nearest vessel estimate;
* the dependent liquid (the lowest ``POOL_MM3`` of the cavity under the head position's gravity) and the
  share of it a straight Frazier can reach;
* sensitivity to the declared hidden-truth distribution (``surgical_operator_env.TruthDistribution``):
  a privileged evaluation, kept apart from the operator-visible plan.

Inputs are the case's estimated layers as the scripted operator reads them (the nominal estimate).
Function, vascular territory and the true lesion boundary remain UNKNOWN. Every margin here is
assumed-research.
"""
from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
from scipy import ndimage

SCHEMA = 'resectionlab.access-strategy-candidates.v1'
TIP_INSET_MM = 2.          # host_staged_operation.EXTENT_INSET_MM
STOP_BAND_MM = 3.          # host_staged_operation.STOP_BAND_MM
VESSEL_CLEARANCE_MM = 2.4  # host_staged_operation.VESSEL_CLEARANCE_MM
VESSEL_SPARING_MM = 4.5
SHAFT_RADIUS_MM = .5       # aspirator shaft (surgical_tool_profiles, cusa)
HANDPIECE = (80., 184., 10.)
SLACK_MM = math.sqrt(3.) / 2. + .25  # host_staged_operation.ShaftClearance slack on a 1 mm grid
TOOL_CONE_DEG = 45.        # assumed-research hand tilt about the opening axis (recorded operator: 42)
RAY_STEP_MM = .5
FRAZIER_RADIUS_MM = 1.5
FRAZIER_SHAFT_MM = 100.
SUCTION_REACH_MM = 2.      # assumed-research: liquid within this distance of an admissible Frazier tip
POOL_MM3 = 300.            # assumed-research: dependent liquid volume left after a suction pass
KERF_MM = 2.7              # bone removed beyond the flap radius by the guarded cutter
SCALP_MARGIN_MM = 6.
DURAL_HINGE_MM = 10.
RECORDED_DURAL_MARGIN_MM = 7.
PROVENANCE = ('assumed-research geometry on the case estimates (skull, scalp, cortex, white matter, vessels and '
              'tracts estimated; lesion generated; dura assumed); not a measured access or a recommendation')
UNKNOWN = ['patient function (tract figures are estimate membership)', 'vascular territory and perfusion',
           'true lesion boundary', 'dural sinus and bridging-vein anatomy', 'tissue mechanics: retraction, '
           'brain shift and wall collapse are not in the geometry', 'cost of the larger opening itself '
           '(scalp, bone and dural exposure is reported as area, not as harm)']


def _edt(mask):
    """Distance (mm, 1 mm grid) from each cell to the nearest True cell of ``mask``; large where none."""
    if not mask.any():
        return np.full(mask.shape, 1e3)
    return ndimage.distance_transform_edt(~mask)


def fibonacci_cap(axis, half_angle_deg, count):
    """Unit directions spread over the cap within ``half_angle_deg`` of ``axis`` (index space)."""
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    helper = np.array([1., 0., 0.]) if abs(axis[0]) < .9 else np.array([0., 1., 0.])
    e1 = np.cross(axis, helper)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(axis, e1)
    low = math.cos(math.radians(half_angle_deg))
    n = np.arange(count) + .5
    z = 1. - (1. - low) * n / count
    phi = n * math.pi * (3. - math.sqrt(5.))
    r = np.sqrt(np.maximum(0., 1. - z * z))
    dirs = z[:, None] * axis + (r * np.cos(phi))[:, None] * e1 + (r * np.sin(phi))[:, None] * e2
    return np.vstack([axis, dirs])


def basis(axis, hinge_hint=(0., 1., 0.)):
    """(e1, e2, n): n the axis, e2 the projection of ``hinge_hint`` (grid +j, toward the flap hinge)."""
    n = np.asarray(axis, float) / np.linalg.norm(axis)
    e2 = np.asarray(hinge_hint, float) - n * (np.asarray(hinge_hint, float) @ n)
    if np.linalg.norm(e2) < 1e-6:
        e2 = np.array([1., 0., 0.]) - n * n[0]
    e2 /= np.linalg.norm(e2)
    return np.cross(e2, n), e2, n


class Anatomy:
    """Operator-visible estimate masks of a host-rehearsal working grid (1 mm cells, index space)."""

    def __init__(self, scene):
        if not np.allclose(scene.spacing, 1.):
            raise ValueError('ACCESS_PLANNING_REQUIRES_1MM_GRID')
        self.scene = scene
        source = scene.properties['hostRehearsalV1']
        self.source_hash = source['hostCaseHash']
        inverse = np.asarray(scene.inverse, dtype=float)
        self.origin = inverse[:3, :3] @ source['entry']['targetRasMm'] + inverse[:3, 3]
        self.hinge = -inverse[:3, :3] @ np.array([0., 0., 1.])
        self.posterior = -inverse[:3, :3] @ np.array([0., 1., 0.])
        labels = np.asarray(scene.labels)
        self.labels = labels
        self.shape = labels.shape
        roles = {row['name']: row.get('role') for row in scene.properties['hostRehearsalV1']['layers']}
        material = {r['id']: r['material'] for r in scene.regions}
        by_role = {}
        for r in scene.regions:
            by_role.setdefault(roles.get(r['name']), []).append(r['id'])

        def ids(*names):
            return [i for name in names for i in by_role.get(name, [])]
        self.bone = np.isin(labels, [i for i, m in material.items() if m == 'bone'])
        self.dura = np.isin(labels, [i for i, m in material.items() if m == 'membrane'])
        self.vessel = np.isin(labels, [i for i, m in material.items() if m == 'vessel'])
        if not self.vessel.any():
            raise ValueError('ACCESS_PLANNING_MISSING_VESSEL_ESTIMATE')
        self.tumour = np.isin(labels, [i for i, m in material.items() if m == 'tumor'])
        self.scalp = np.isin(labels, ids('skin', 'subcutaneous', 'extracranial'))
        tract_region = np.isin(labels, [r['id'] for r in scene.regions if r['name'].endswith('(tract)')])
        self.cortex = np.isin(labels, ids('cortex'))
        self.white = np.isin(labels, ids('white')) | tract_region
        self.brain = self.cortex | self.white | np.isin(labels, ids('deep', 'cerebellum', 'brainstem'))
        self.free = labels == 0
        filled = ndimage.binary_fill_holes(self.tumour).ravel()
        outside = np.zeros(labels.size, dtype=bool)
        self.tract_cells = {}
        for name, runs in scene.properties.get('hostTractMembershipV1', {}).get('regions', {}).items():
            if runs:
                cells = np.concatenate([np.arange(s, s + c) for s, c in runs])
                if len(cells):
                    self.tract_cells[name] = cells
                    outside[cells[~filled[cells]]] = True
        if not self.tract_cells:
            raise ValueError('ACCESS_PLANNING_MISSING_TRACT_ESTIMATE_MEMBERSHIP')
        self.tract_outside = outside.reshape(self.shape)
        self.d_tract = _edt(self.tract_outside)
        self.d_vessel = _edt(self.vessel)
        self.extent = self.tumour & (self.d_tract > STOP_BAND_MM) & ~self.vessel
        self.inset = _edt(~self.extent)
        cells = np.argwhere(self.extent)
        if not len(cells):
            raise ValueError('ACCESS_PLANNING_EMPTY_PLANNED_EXTENT')
        self.centroid = cells.mean(axis=0)
        self.extent_mm3 = float(len(cells))
        self.tumour_mm3 = float(self.tumour.sum())
        # Tissue a corridor may take by decision: brain estimate outside the tract stop band and vessel clearance.
        self.corridor_tissue = (self.brain & ~self.tumour & (self.d_tract > STOP_BAND_MM)
                                & (self.d_vessel >= VESSEL_CLEARANCE_MM))

    def ras_vector(self, v):
        return (np.asarray(self.scene.affine, float)[:3, :3] @ np.asarray(v, float)).tolist()

    def opening_basis(self, axis):
        axis = np.asarray(axis, dtype=float)
        hint = self.hinge if np.linalg.norm(self.hinge - axis * (self.hinge @ axis)) >= .2 else self.posterior
        return basis(axis, hint)

    def ray_exit(self, origin, direction, mask, *, limit=120.):
        """Last cell of ``mask`` met along a ray (index space) before ``limit`` mm, or None."""
        last = None
        for s in np.arange(0., limit, .5):
            p = np.rint(origin + s * direction).astype(int)
            if np.any(p < 0) or np.any(p >= self.shape):
                break
            if mask[tuple(p)]:
                last = p
        return last


# ---------------------------------------------------------------------------
# Candidate geometry
# ---------------------------------------------------------------------------

def opening_masks(anatomy, axis, bone_radius_mm, dural_margin_mm, *, recorded=False):
    """Opened bone (flap and kerf), reflected scalp and opened dura for a circular craniotomy on ``axis``.

    The axis passes through the builder's lesion centroid. With ``recorded`` the scene's own declared
    opening bodies are used instead (the recorded operation's opening).
    """
    shape = anatomy.shape
    exposure = anatomy.scene.properties['operativeExposureV1']
    exact_bone = bool(np.allclose(axis, [0., 0., 1.])
                      and math.isclose(bone_radius_mm, exposure['accessDepthFootprintMm'] - 2.))
    if recorded or exact_bone:
        bodies = exposure['bodies']
        masks = []
        for name in ('bone', 'scalp', 'dura'):
            m = np.zeros(int(np.prod(shape)), dtype=bool)
            m[np.asarray(bodies[name]['cells'], dtype=np.int64)] = True
            masks.append(m.reshape(shape))
        bone, scalp, dura = masks
        extra = np.zeros(bone.size, dtype=bool)
        for key in ('portCells', 'kerfCells'):
            extra[np.asarray(bodies['bone'].get(key, []), dtype=np.int64)] = True
        bone = bone | extra.reshape(shape)
        # The guarded cutter removes bone up to about 2.7 mm outside the flap (KERF_MM).
        bone |= ndimage.binary_dilation(bone, iterations=3) & anatomy.bone
        if recorded:
            return bone, scalp, dura
    e1, e2, n = anatomy.opening_basis(axis)
    grid = np.indices(shape, dtype=np.float32).reshape(3, -1).T - anatomy.origin.astype(np.float32)
    along = grid @ n.astype(np.float32)
    a = grid @ e1.astype(np.float32)
    b = grid @ e2.astype(np.float32)
    rho = np.hypot(a, b)
    skull_along = _skull_depth(anatomy, n)
    near = (along > skull_along - 30.) & (along < skull_along + 30.)
    if not exact_bone:
        bone = (anatomy.bone.ravel() & near & (rho <= bone_radius_mm + KERF_MM)).reshape(shape)
        scalp = (anatomy.scalp.ravel() & near & (rho <= bone_radius_mm + SCALP_MARGIN_MM)).reshape(shape)
    rd = bone_radius_mm - dural_margin_mm
    horseshoe = ((rho <= rd) & (b <= 0.)) | ((np.abs(a) <= rd) & (b > 0.) & (b <= DURAL_HINGE_MM))
    dura = (anatomy.dura.ravel() & near & horseshoe).reshape(shape)
    return bone, scalp, dura


def _skull_depth(anatomy, n):
    """Distance along ``n`` from the extent centroid to the outer calvarium (mm)."""
    last = anatomy.ray_exit(anatomy.origin, n, anatomy.bone)
    if last is None:
        raise ValueError('ACCESS_AXIS_MISSES_THE_SKULL')
    return float((last - anatomy.origin) @ n)


def pial_entry(anatomy, axis, *, through=None):
    """Last brain or lesion cell along ``axis`` from ``through`` (default the lesion centroid) before the skull."""
    axis = np.asarray(axis, dtype=float)
    origin = anatomy.origin if through is None else np.asarray(through, float)
    tissue = anatomy.brain | anatomy.tumour
    last = None
    for s in np.arange(0., 120., .5):
        p = np.rint(origin + s * axis).astype(int)
        if np.any(p < 0) or np.any(p >= anatomy.shape) or anatomy.bone[tuple(p)] or anatomy.dura[tuple(p)]:
            break
        if tissue[tuple(p)]:
            last = p
    return None if last is None else last.astype(float)


def corticotomy(anatomy, axis, kind, *, entry=None, radius_mm=12., window=None):
    """Brain cells taken by decision to open the lesion, inside the dural window footprint.

    ``cone``: a cylinder of ``radius_mm`` about the line through ``entry`` along the axis, from the pia down
    to the extent roof (the recorded operator's corridor cone). ``projection``: all corridor tissue that lies
    over the extent along the axis (a corticectomy over the lesion's projection). Tract stop band and vessel
    clearance are never taken.
    """
    n = np.asarray(axis, float) / np.linalg.norm(axis)
    tissue = anatomy.corridor_tissue
    if window is not None:
        tissue = tissue & window
    if kind == 'none':
        return np.zeros(anatomy.shape, dtype=bool)
    if kind == 'cone':
        cells = np.argwhere(tissue)
        rel = cells - entry
        along = rel @ n
        lateral = np.linalg.norm(rel - along[:, None] * n, axis=1)
        ext = np.argwhere(anatomy.extent) - entry
        ext_along = ext @ n
        ext_lat = np.linalg.norm(ext - ext_along[:, None] * n, axis=1)
        under = ext_along[ext_lat <= radius_mm]
        roof = float(under.max()) if len(under) else float(ext_along.max())
        keep = (lateral <= radius_mm) & (along >= roof - TIP_INSET_MM - .5) & (along <= 2.)
        out = np.zeros(anatomy.shape, dtype=bool)
        out[tuple(cells[keep].T)] = True
        return out
    if kind == 'projection':
        out = np.zeros(anatomy.shape, dtype=bool)
        starts = np.argwhere(anatomy.extent).astype(float)
        active = np.ones(len(starts), dtype=bool)
        for s in np.arange(.5, 80., .5):
            p = np.rint(starts[active] + s * n).astype(int)
            inside = np.all((p >= 0) & (p < anatomy.shape), axis=1)
            idx = np.flatnonzero(active)
            active[idx[~inside]] = False
            p, idx = p[inside], idx[inside]
            if not len(idx):
                break
            here = tuple(p.T)
            take = tissue[here]
            out[tuple(p[take].T)] = True
            # A column ends where it leaves brain and lesion (pial surface, CSF, dura) or meets a forbidden cell.
            go_on = take | anatomy.extent[here]
            active[idx[~go_on]] = False
        return out
    raise ValueError(kind)


# ---------------------------------------------------------------------------
# Straight-tool reach
# ---------------------------------------------------------------------------

class Fields:
    """Clearance fields for one candidate: tissue not taken, retained rigid layers, exterior for the handpiece."""

    def __init__(self, anatomy, opened, cut):
        bone, scalp, dura = opened
        rigid = (anatomy.bone & ~bone) | (anatomy.dura & ~dura) | (anatomy.scalp & ~scalp)
        allowed_tissue = anatomy.extent | cut
        kept = (anatomy.brain | anatomy.tumour | anatomy.vessel) & ~allowed_tissue
        self.d_tissue = _edt(kept).astype(np.float32)
        self.d_rigid = _edt(rigid).astype(np.float32)
        self.d_exterior = _edt((anatomy.bone & ~bone) | (anatomy.scalp & ~scalp)).astype(np.float32)
        self.d_vessel = anatomy.d_vessel.astype(np.float32)
        self.shape = anatomy.shape


def _ray_voxels(tips, directions, travel, shape):
    points = tips[:, None, :] + travel[None, :, None] * directions[:, None, :]
    index = np.rint(points).astype(np.int32)
    inside = np.all((index >= 0) & (index < shape), axis=-1)
    np.clip(index, 0, shape - 1, out=index)
    flat = ((index[..., 0] * shape[1] + index[..., 1]) * shape[2]) + index[..., 2]
    return flat, inside


def reach(anatomy, fields, tips, directions, *, pivot=None, neck_mm=None, chunk=48):
    """Reachable tips among ``tips`` (index points) along any of ``directions`` (outward units).

    Returns (reachable flags, best rigid margin per tip in mm). The ball path (all along the line inside
    the tissue) keeps TIP_INSET_MM from tissue not taken and the vessel clearance; the shaft keeps its radius
    plus slack from retained rigid layers to 80 mm and the handpiece its radius plus slack beyond. With
    ``pivot``/``neck_mm`` a line must also cross the pivot depth within ``neck_mm`` of the pivot (the
    recorded pivot-fan operator).
    """
    s = np.arange(0., HANDPIECE[1] + 1e-9, RAY_STEP_MM, dtype=np.float32)
    shape = np.asarray(fields.shape)
    reachable = np.zeros(len(tips), dtype=bool)
    margin = np.full(len(tips), -np.inf, dtype=np.float32)
    dirs = np.asarray(directions, dtype=np.float32)
    flat_t, flat_r, flat_e, flat_v = (f.ravel() for f in (fields.d_tissue, fields.d_rigid, fields.d_exterior,
                                                          fields.d_vessel))
    need = SHAFT_RADIUS_MM + SLACK_MM

    def clear(origins, axes, travel):
        flat, inside = _ray_voxels(origins, axes, travel, shape)
        dr = flat_r[flat]
        shaft = travel <= HANDPIECE[0]
        bad = (flat_t[flat] < TIP_INSET_MM) | (flat_v[flat] < VESSEL_CLEARANCE_MM)
        bad[:, shaft] |= dr[:, shaft] < need
        bad[:, ~shaft] |= flat_e[flat[:, ~shaft]] < HANDPIECE[2] + SLACK_MM
        ok = ~np.any(inside & bad, axis=1)
        rim = np.where(inside[:, shaft], dr[:, shaft] - need, np.inf).min(axis=1)
        return ok, rim

    for start in range(0, len(tips), chunk):
        t = np.asarray(tips[start:start + chunk], dtype=np.float32)
        allowed = np.ones((len(t), len(dirs)), dtype=bool)
        if pivot is not None:
            n_axis = np.asarray(pivot['axis'], dtype=np.float32)
            depth = (t - pivot['point']) @ n_axis  # negative below the pivot
            cos = dirs @ n_axis
            with np.errstate(divide='ignore', invalid='ignore'):
                travel = -depth[:, None] / cos[None, :]
            cross = t[:, None, :] + travel[..., None] * dirs[None, :, :] - pivot['point']
            lateral = np.linalg.norm(cross - (cross @ n_axis)[..., None] * n_axis, axis=-1)
            allowed = (travel >= 0.) & (lateral <= neck_mm) & (cos[None, :] >= math.cos(math.radians(pivot['tiltDeg'])))
        i, j = np.nonzero(allowed)
        # Reject blocked rails on a subset of the original samples before
        # checking every original sample on the survivors.
        preflight, _ = clear(t[i], dirs[j], s[::8])
        i, j = i[preflight], j[preflight]
        ok, rim = clear(t[i], dirs[j], s)
        indices = start + i[ok]
        reachable[indices] = True
        np.maximum.at(margin, indices, rim[ok])
    return reachable, margin


def swept(anatomy, tips, flags, stride):
    """Planned extent removed by a 1.5 mm ball with 0.5 mm margin at the reachable tips (cells)."""
    marks = np.zeros(anatomy.shape, dtype=bool)
    good = np.asarray(tips)[flags].astype(int)
    if len(good):
        marks[tuple(good.T)] = True
    radius = TIP_INSET_MM + (math.sqrt(3.) * (stride - 1) / 2. if stride > 1 else 0.)
    return anatomy.extent & (_edt(marks) <= radius)


def angled_extension(anatomy, fields, removed_tips_mask, length_mm):
    """Upper bound for an angled tip of ``length_mm``: extent within that geodesic reach of reachable tips."""
    free = (fields.d_tissue >= TIP_INSET_MM) & anatomy.extent
    grown = removed_tips_mask & free
    for _ in range(int(round(length_mm))):
        grown = ndimage.binary_dilation(grown) & free
    return anatomy.extent & (_edt(grown) <= TIP_INSET_MM)


# ---------------------------------------------------------------------------
# Readiness-law wall visibility and dependent liquid
# ---------------------------------------------------------------------------

def wall_visibility(anatomy, cavity, opened, axis):
    """Wall cells and what the readiness law's admissible directions about ``axis`` can see (geometry only)."""
    from . import surgical_closure_readiness as readiness
    bone, scalp, dura = opened
    occupied = (anatomy.labels > 0) & ~cavity & ~bone & ~scalp & ~dura
    flat_occ = occupied.ravel()
    cav = np.argwhere(cavity)
    found = []
    for ax in range(3):
        for off in (-1, 1):
            moved = cav.copy()
            moved[:, ax] += off
            ok = (moved[:, ax] >= 0) & (moved[:, ax] < anatomy.shape[ax])
            found.append(np.ravel_multi_index(tuple(moved[ok].T), anatomy.shape))
    near = np.unique(np.concatenate(found)) if found else np.zeros(0, np.int64)
    wall = near[flat_occ[near]]
    if not len(wall):
        return {'wallCells': 0}
    engine = SimpleNamespace(scene=anatomy.scene)
    owners, normals = readiness.exposed_faces(engine, flat_occ, wall)
    starts = readiness.face_starts(engine, wall, owners, normals)
    inverse = np.asarray(anatomy.scene.inverse, float)[:3, :3]
    e1, e2, n = basis(axis)
    ras = lambda v: np.asarray(anatomy.scene.affine, float)[:3, :3] @ v  # noqa: E731
    seen_by = []
    for tilt, count in readiness.ADMISSIBLE_SAMPLES:
        for k in range(count):
            az = 2 * math.pi * k / count
            t = math.radians(tilt)
            outward = ras(math.cos(t) * n + math.sin(t) * (math.cos(az) * e1 + math.sin(az) * e2))
            outward /= np.linalg.norm(outward)
            todo = np.flatnonzero(normals @ (inverse @ outward) > 1e-9)
            seen = np.zeros(len(wall), dtype=bool)
            if len(todo):
                blocked, _, _ = readiness.march(engine, flat_occ, starts[todo], outward)
                seen[owners[todo[~blocked]]] = True
            seen_by.append((tilt, az, seen))
    union = np.zeros(len(wall), dtype=bool)
    for *_, seen in seen_by:
        union |= seen
    # Greedy choice of up to four directions (the readiness record's limit), axial first.
    chosen, cover = [0], seen_by[0][2].copy()
    for _ in range(readiness.MAX_VIEW_DIRECTIONS - 1):
        gains = [int(np.count_nonzero(s & ~cover)) for *_, s in seen_by]
        best = int(np.argmax(gains))
        if gains[best] == 0:
            break
        chosen.append(best)
        cover |= seen_by[best][2]
    return {'wallCells': int(len(wall)), 'axialSeenFraction': float(seen_by[0][2].mean()),
            'fourDirectionSeenFraction': float(cover.mean()), 'unseeableFraction': float(1. - union.mean()),
            'unseeableCap': readiness.MAX_UNSEEABLE_WALL_FRACTION, 'coverageNeeded': readiness.MIN_ASSESSABLE_FRACTION,
            'directionsTiltDeg': [seen_by[i][0] for i in chosen]}


def frazier_reach(anatomy, cavity, opened, axis, *, stride):
    """A Frazier-clear pool-cell mask, shared by the gravity choices for one opening."""
    if not cavity.any():
        return np.zeros(anatomy.shape, dtype=bool)
    bone, scalp, dura = opened
    occupied = (anatomy.labels > 0) & ~cavity & ~bone & ~scalp & ~dura
    cells = np.argwhere(cavity)
    d_occ = _edt(occupied).astype(np.float32)
    tips = cells[d_occ[tuple(cells.T)] >= FRAZIER_RADIUS_MM]
    tips = tips[(tips % stride == 0).all(axis=1)] if stride > 1 else tips
    dirs = fibonacci_cap(axis, TOOL_CONE_DEG, 60).astype(np.float32)
    s = np.arange(0., FRAZIER_SHAFT_MM, RAY_STEP_MM, dtype=np.float32)
    shape = np.asarray(anatomy.shape)
    flat = d_occ.ravel()
    ok_tips = np.zeros(len(tips), dtype=bool)

    def clear(origins, axes, travel):
        index, inside = _ray_voxels(origins, axes, travel, shape)
        need = np.where(travel < 2., FRAZIER_RADIUS_MM, FRAZIER_RADIUS_MM + .5)
        return ~np.any((flat[index] < need) & inside, axis=1)

    for start in range(0, len(tips), 64):
        t = tips[start:start + 64].astype(np.float32)
        i = np.repeat(np.arange(len(t)), len(dirs))
        j = np.tile(np.arange(len(dirs)), len(t))
        preflight = clear(t[i], dirs[j], s[::8])
        i, j = i[preflight], j[preflight]
        ok_tips[start + i[clear(t[i], dirs[j], s)]] = True
    marks = np.zeros(anatomy.shape, dtype=bool)
    if ok_tips.any():
        marks[tuple(tips[ok_tips].T)] = True
    return _edt(marks) <= SUCTION_REACH_MM + (math.sqrt(3.) * (stride - 1) / 2. if stride > 1 else 0.)


def liquid(anatomy, cavity, up, frazier):
    """Dependent liquid: the lowest POOL_MM3 of the cavity under gravity -``up`` and its Frazier reach."""
    cells = np.argwhere(cavity)
    if not len(cells):
        return {}
    up = np.asarray(up, float) / np.linalg.norm(up)
    height = cells @ up
    order = np.argsort(height, kind='stable')
    pool = cells[order[:int(min(POOL_MM3, max(1, len(cells) // 2)))]]
    reached = frazier[tuple(pool.T)]
    depth = float(height.max() - height.min())
    return {'poolMm3': float(len(pool)), 'poolReachedFraction': float(reached.mean()),
            'cavityHeightSpanMm': depth, 'gravityUpIndex': up.tolist()}


# ---------------------------------------------------------------------------
# Privileged sensitivity under the declared hidden-truth distribution
# ---------------------------------------------------------------------------

def _shift(mask, cells, axis=2):
    out = np.zeros_like(mask)
    if cells == 0:
        return mask.copy()
    src = [slice(None)] * 3
    dst = [slice(None)] * 3
    if cells > 0:
        src[axis], dst[axis] = slice(0, -cells), slice(cells, None)
    else:
        src[axis], dst[axis] = slice(-cells, None), slice(0, cells)
    out[tuple(dst)] = mask[tuple(src)]
    return out


def sensitivity(anatomy, removal, tip_margin_mask, samples):
    """Outcomes of the fixed plan under sampled hidden truth (privileged evaluation, assumed-research)."""
    from .surgical_operator_env import TruthDistribution
    lesion_ids = sorted({int(v) for v in np.unique(anatomy.labels[anatomy.tumour])})
    truth = TruthDistribution(lesion_labels=tuple(lesion_ids), background_label=0)
    inverse = np.asarray(anatomy.scene.inverse, float)[:3, :3]
    rows = []
    for seed in range(1, samples + 1):
        draw = truth.sample(seed)
        lesion = _shift(anatomy.tumour, draw['lesionShiftCells'])
        tract = _shift(anatomy.tract_outside, draw['tractShiftCells'])
        offset = np.rint(inverse @ np.asarray(draw['registrationOffsetMm'])).astype(int)
        magnitude = float(np.linalg.norm(draw['registrationOffsetMm']))
        # Commanded image positions land offset in the patient: the removal region moves by -offset.
        kept = tip_margin_mask >= magnitude
        region = removal & kept
        moved = region
        for axis, cells in enumerate(offset):
            if cells:
                moved = _shift(moved, -cells, axis)
        brain = anatomy.brain | anatomy.tumour
        rows.append({'seed': seed, **{k: draw[k] for k in ('lesionShiftCells', 'tractShiftCells')},
                     'registrationMm': round(magnitude, 2),
                     'trueLesionRemovedMm3': float(np.count_nonzero(moved & lesion)),
                     'nonTargetRemovedMm3': float(np.count_nonzero(moved & brain & ~lesion)),
                     'tractOutsideRemovedMm3': float(np.count_nonzero(moved & tract & ~lesion)),
                     'vesselEstimateRemovedMm3': float(np.count_nonzero(moved & anatomy.vessel)),
                     'planLostToRimFraction': float(1. - np.count_nonzero(region) / max(np.count_nonzero(removal), 1))})
    def q(key):
        v = np.array([r[key] for r in rows])
        return {'median': float(np.median(v)), 'q25': float(np.percentile(v, 25)), 'q75': float(np.percentile(v, 75)),
                'worst': float(v.min() if key == 'trueLesionRemovedMm3' else v.max())}
    return {'provenance': truth.provenance, 'privileged': True, 'samples': samples,
            'summary': {k: q(k) for k in ('trueLesionRemovedMm3', 'nonTargetRemovedMm3', 'tractOutsideRemovedMm3',
                                           'vesselEstimateRemovedMm3', 'planLostToRimFraction')},
            'rows': rows}


# ---------------------------------------------------------------------------
# One candidate
# ---------------------------------------------------------------------------

def evaluate(anatomy, spec, *, stride=2, directions=120, samples=0, pivot_fan=None, angled_mm=0.):
    """Measure one candidate ``spec`` (dict: axis, boneRadiusMm, duralMarginMm, corticotomy, entry, coneRadiusMm,
    toolConeDeg, up, recordedOpening)."""
    axis = np.asarray(spec['axis'], float)
    axis /= np.linalg.norm(axis)
    opened = opening_masks(anatomy, axis, spec['boneRadiusMm'], spec['duralMarginMm'],
                           recorded=spec.get('recordedOpening', False))
    bone, scalp, dura = opened
    # Footprint of the opened dura along the axis: the corticotomy stays inside it (1 mm margin).
    window = _window(anatomy, dura, axis, margin=1.)
    entry = spec.get('entry') if spec.get('entry') is not None else pial_entry(anatomy, axis)
    if entry is None:
        raise ValueError('ACCESS_AXIS_MISSES_PIAL_ENTRY')
    entry = np.asarray(entry, float)
    cut = corticotomy(anatomy, axis, spec['corticotomy'], entry=entry, radius_mm=spec.get('coneRadiusMm', 12.),
                      window=window)
    fields = Fields(anatomy, opened, cut)
    tips = np.argwhere((anatomy.inset >= TIP_INSET_MM) & (anatomy.d_vessel >= VESSEL_CLEARANCE_MM))
    if stride > 1:
        tips = tips[(tips % stride == 0).all(axis=1)]
    dirs = fibonacci_cap(axis, spec.get('toolConeDeg', TOOL_CONE_DEG), directions)
    pivot = None
    if pivot_fan is not None:
        pivot = {'point': np.asarray(pivot_fan['point'], np.float32), 'axis': axis.astype(np.float32),
                 'tiltDeg': pivot_fan['tiltDeg']}
    flags, margins = reach(anatomy, fields, tips.astype(np.float32), dirs, pivot=pivot,
                           neck_mm=None if pivot_fan is None else pivot_fan['neckMm'])
    removed = swept(anatomy, tips, flags, stride)
    tip_mask = np.zeros(anatomy.shape, dtype=bool)
    if flags.any():
        tip_mask[tuple(tips[flags].T)] = True
    angled = None
    if angled_mm:
        angled = float(np.count_nonzero(angled_extension(anatomy, fields, tip_mask, angled_mm) | removed))
    cavity = removed | cut
    row = {'spec': {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in spec.items()},
           'axisRas': anatomy.ras_vector(axis), 'entryIndex': entry.tolist(),
           'executableOpening': (spec['corticotomy'] == 'cone' and spec.get('entryName') == 'axis-entry'
                                 and anatomy.ras_vector(axis)[2] >= .15 and all(mask.any() for mask in opened)),
           'reachableExtentMm3': float(removed.sum()), 'plannedExtentMm3': anatomy.extent_mm3,
           'reachableExtentFraction': float(removed.sum()) / anatomy.extent_mm3,
           'reachableTumourFraction': float(removed.sum()) / anatomy.tumour_mm3,
           'tipsSampled': int(len(tips)), 'tipsReachable': int(flags.sum()), 'stride': stride,
           'corticotomy': {'cortexMm3': float(np.count_nonzero(cut & anatomy.cortex)),
                           'whiteMatterMm3': float(np.count_nonzero(cut & anatomy.white)),
                           'tractOutsideMm3': float(np.count_nonzero(cut & anatomy.tract_outside)),
                           'pialAreaMm2': float(np.count_nonzero(cut & ndimage.binary_dilation(
                               anatomy.free | dura, iterations=1)))},
           'tractMembershipInReachableExtentMm3': {
               name: float(np.count_nonzero(removed.ravel()[cells])) for name, cells in anatomy.tract_cells.items()
               if np.count_nonzero(removed.ravel()[cells])},
           'nearestVesselEstimateToCavityMm': (float(anatomy.d_vessel[cavity].min())
                                                if cavity.any() and anatomy.vessel.any() else None),
           'vesselEstimateCellsWithinSparingMm': int(np.count_nonzero(
               anatomy.vessel & (_edt(cavity) <= VESSEL_SPARING_MM))) if cavity.any() else 0,
           'exposure': {'boneOpenedMm3': float(bone.sum()), 'duraOpenedCells': int(dura.sum()),
                        'scalpReflectedMm3': float(scalp.sum())},
           'rigidMarginMm': {'median': float(np.median(margins[flags])) if flags.any() else None,
                             'p10': float(np.percentile(margins[flags], 10)) if flags.any() else None}}
    if angled is not None:
        row['angledTipUpperBoundMm3'] = angled
    row['wall'] = wall_visibility(anatomy, cavity, opened, axis)
    frazier = frazier_reach(anatomy, cavity, opened, axis, stride=stride)
    row['liquid'] = [dict(liquid(anatomy, cavity, up, frazier), position=name)
                     for name, up in head_positions(axis, hinge_hint=anatomy.opening_basis(axis)[1])]
    observed_liquid = [item for item in row['liquid'] if 'poolReachedFraction' in item]
    if observed_liquid:
        best_reach = max(item['poolReachedFraction'] for item in observed_liquid)
        row['bestLiquidPositions'] = [item['position'] for item in observed_liquid
                                      if item['poolReachedFraction'] == best_reach]
    if samples:
        margin_field = np.full(anatomy.shape, -np.inf, dtype=np.float32)
        if flags.any():
            margin_field[tuple(tips[flags].T)] = margins[flags]
            # Each removed cell keeps the best margin of a tip within reach.
            _, nearest = ndimage.distance_transform_edt(~tip_mask, return_indices=True)
            margin_field = margin_field[tuple(nearest)]
        margin_field[cut] = np.inf
        row['sensitivity'] = sensitivity(anatomy, cavity, margin_field, samples)
    return row


def _window(anatomy, dura, axis, *, margin):
    """Cells whose projection along the axis falls inside the opened dura's footprint, less ``margin``."""
    e1, e2, n = anatomy.opening_basis(axis)
    pts = np.argwhere(dura) - anatomy.origin
    if not len(pts):
        return np.zeros(anatomy.shape, dtype=bool)
    footprint = np.column_stack((pts @ e1, pts @ e2))
    lo = np.floor(footprint.min(axis=0)) - 2
    hi = np.ceil(footprint.max(axis=0)) + 2
    size = (hi - lo + 1).astype(int)
    image = np.zeros(size, dtype=bool)
    ij = np.rint(footprint - lo).astype(int)
    image[tuple(ij.T)] = True
    image = ndimage.binary_closing(image, iterations=2)
    image = ndimage.binary_fill_holes(image)
    inner = _edt(~image) > margin
    grid = np.indices(anatomy.shape, dtype=np.float32).reshape(3, -1).T - anatomy.origin.astype(np.float32)
    a = np.rint(grid @ e1.astype(np.float32) - lo[0]).astype(int)
    b = np.rint(grid @ e2.astype(np.float32) - lo[1]).astype(int)
    ok = (a >= 0) & (a < size[0]) & (b >= 0) & (b < size[1])
    out = np.zeros(len(grid), dtype=bool)
    out[ok] = inner[a[ok], b[ok]]
    return out.reshape(anatomy.shape)


def head_positions(axis, tilt_deg=20., *, hinge_hint=(0., 1., 0.)):
    """Gravity options: the opening axis uppermost, and tilted ``tilt_deg`` about the two plane axes."""
    e1, e2, n = basis(axis, hinge_hint)
    t = math.radians(tilt_deg)
    rows = [('axis-up', n)]
    for name, e in (('tilt+lateral', e1), ('tilt-lateral', -e1), ('tilt+hinge', e2), ('tilt-hinge', -e2)):
        rows.append((name, math.cos(t) * n + math.sin(t) * e))
    return rows


# ---------------------------------------------------------------------------
# Enumeration and the Pareto set
# ---------------------------------------------------------------------------

def candidate_axes(anatomy):
    """Opening axes through the extent centroid: the recorded shortest corridor, the shallowest point, the long axis."""
    n0 = np.array([0., 0., 1.])
    axes = [('shortest-corridor', n0)]
    pial = (anatomy.brain | anatomy.tumour) & ndimage.binary_dilation(anatomy.free | anatomy.dura, iterations=1)
    pial &= np.arange(anatomy.shape[2]) > anatomy.origin[2]
    d_ext = _edt(anatomy.extent)
    cells = np.argwhere(pial)
    if len(cells):
        shallow = cells[int(np.argmin(d_ext[tuple(cells.T)]))].astype(float)
        v = shallow - anatomy.origin
        axes.append(('shallowest-point', v / np.linalg.norm(v)))
    pts = np.argwhere(anatomy.extent) - anatomy.centroid
    _, _, vt = np.linalg.svd(pts, full_matrices=False)
    long = vt[0] * (1. if vt[0] @ n0 >= 0 else -1.)
    axes.append(('long-axis', long / np.linalg.norm(long)))
    kept = []
    for name, v in axes:
        angle = math.degrees(math.acos(np.clip(v @ n0, -1, 1)))
        if angle > 50.:
            kept.append((name, None, f'{angle:.0f} degrees from the convexity normal: outside the working grid'))
            continue
        if any(other is not None and math.degrees(math.acos(np.clip(v @ other, -1, 1))) < 6. for _, other, _ in kept):
            kept.append((name, None, 'within 6 degrees of an earlier axis'))
            continue
        kept.append((name, v, f'{angle:.0f} degrees from the shortest corridor'))
    return kept


def sulcal_entry(anatomy, axis, window, opened):
    """Deepest pial free-space column with a direct outward line through the opening."""
    from .surgical_closure_readiness import march
    bone, scalp, dura = opened
    occupied = (anatomy.labels > 0) & ~bone & ~scalp & ~dura
    free = anatomy.free & window & ndimage.binary_dilation(anatomy.brain | anatomy.tumour)
    cells = np.argwhere(free)
    d_ext = _edt(anatomy.extent)
    order = np.argsort(d_ext[tuple(cells.T)], kind='stable')
    grid = SimpleNamespace(scene=anatomy.scene)
    for idx in range(0, len(order), 128):
        starts = cells[order[idx:idx + 128]]
        blocked, _, _ = march(grid, occupied.ravel(), starts, anatomy.ras_vector(axis))
        clear = np.flatnonzero(~blocked)
        if len(clear):
            best = starts[clear[0]]
            return best.astype(float)
    return None


PARETO_KEYS = (('reachableExtentMm3', 'max'), ('wallUnseeable', 'min'), ('corticotomyMm3', 'min'),
               ('exposureBoneMm3', 'min'), ('tractInsideMm3', 'min'), ('poolUnreached', 'min'))


def objectives(row):
    liquid_best = max((l.get('poolReachedFraction', 0.) for l in row['liquid']), default=0.)
    return {'reachableExtentMm3': row['reachableExtentMm3'],
            'wallUnseeable': row['wall'].get('unseeableFraction', 1.),
            'corticotomyMm3': row['corticotomy']['cortexMm3'] + row['corticotomy']['whiteMatterMm3'],
            'exposureBoneMm3': row['exposure']['boneOpenedMm3'],
            'tractInsideMm3': sum(row['tractMembershipInReachableExtentMm3'].values()),
            'poolUnreached': 1. - liquid_best}


def pareto(rows):
    keyed = [objectives(r) for r in rows]

    def dominates(a, b):
        better = False
        for key, sense in PARETO_KEYS:
            x, y = a[key], b[key]
            if (x < y - 1e-9) if sense == 'max' else (x > y + 1e-9):
                return False
            if (x > y + 1e-9) if sense == 'max' else (x < y - 1e-9):
                better = True
        return better
    return [i for i, a in enumerate(keyed) if not any(dominates(b, a) for j, b in enumerate(keyed) if j != i)]


def reasons(row, rows):
    """Why a non-dominated option might be chosen: the objectives on which it is best or near best."""
    o = objectives(row)
    all_o = [objectives(r) for r in rows]
    out = []
    labels = {'reachableExtentMm3': 'most reachable extent', 'wallUnseeable': 'least unseeable wall',
              'corticotomyMm3': 'smallest corticotomy', 'exposureBoneMm3': 'smallest craniotomy',
              'tractInsideMm3': 'least tract-estimate membership in the reachable extent',
              'poolUnreached': 'most dependent liquid within Frazier reach'}
    for key, sense in PARETO_KEYS:
        values = [x[key] for x in all_o]
        best = max(values) if sense == 'max' else min(values)
        span = max(values) - min(values)
        if span > 0. and abs(o[key] - best) <= .05 * span:
            out.append(labels[key])
    return out


def recorded_exposure_comparison(anatomy, operation, landmarks):
    """Planning estimates holding the recorded preoperative exposure and entry fixed."""
    if operation['caseHash'] != landmarks['caseHash']:
        raise ValueError('The operation receipt does not bind to the planning scene')
    stop = next(r for r in reversed(operation['actions'])
                if (r['action'].get('assessment') or {}).get('reason') == 'limited-exposure'
                and r['action']['assessment']['decision'] == 'stop')
    staged = stop['resectionState']
    # Use the recorded lateral cortical entry, with preoperative height. These
    # are idealized open cavities without the observed sag or prior removal.
    def index(table):
        affine = np.asarray(anatomy.scene.affine, dtype=float)
        ras = np.asarray(landmarks['entryCenterRasMm']) + affine[:3, :3] @ table
        inverse = np.asarray(anatomy.scene.inverse, dtype=float)
        return inverse[:3, :3] @ ras + inverse[:3, 3]

    axis = np.array([0., 0., 1.])
    pial = pial_entry(anatomy, axis, through=index(staged['plan']['pivotTableMm']))
    if pial is None:
        raise ValueError('The recorded entry column could not be placed on the preoperative surface')
    pivot = index(staged['plan']['pivotTableMm'])
    pivot[2] += staged['plan']['appliedSagMm']
    spec = {'axis': axis.tolist(), 'boneRadiusMm': float(landmarks['boneRadiusMm']),
            'duralMarginMm': float(landmarks.get('duralMarginMm', RECORDED_DURAL_MARGIN_MM)),
            'recordedOpening': True, 'corticotomy': 'cone', 'entryName': 'recorded-entry', 'entry': pial.tolist(),
            'toolConeDeg': 42.}
    compared = []
    for radius in (4., float(staged['corticotomyRadiiMm'][0])):
        spec['coneRadiusMm'] = radius
        for name, fan in [('pivot fan', {'point': pivot, 'tiltDeg': 42., 'neckMm': 1.5}),
                          ('independent straight rays', None)]:
            row = evaluate(anatomy, spec, stride=1, pivot_fan=fan, angled_mm=8. if fan is None else 0.)
            compared.append({'controller': name, 'coneRadiusMm': radius, **row})
    return {'stopAction': stop['index'], 'stopStateId': stop['stateAfter'], 'reason': staged['stop'],
            'recordedTumourRemovedMm3': stop['metrics']['targetRemovedMm3'],
            'recordedCorticotomyRadiiMm': staged['corticotomyRadiiMm'],
            'closedSectorCount': len(staged['closedSectors']), 'geometryComparisons': compared}


def plan_candidates(case_path, landmarks, *, quick=False, samples=16, report=None, operation=None):
    """Enumerate the candidate table on a host-rehearsal case (planning only)."""
    from .imaging import load_case, read_case_artifacts
    from .surgical_scene import from_case
    case = load_case(case_path)
    scene = from_case(case, read_case_artifacts(case_path)['surgical_toolbox']['mapping'])
    if scene.identity != landmarks['sceneId'] or case.semantic_hash != landmarks['caseHash']:
        raise ValueError('Candidate table landmarks do not bind to the planning scene')
    anatomy = Anatomy(scene)
    stride = 2
    rows, skipped = [], []
    recorded_radius = float(landmarks.get('boneRadiusMm', 22.))
    radii = (recorded_radius,) if quick else (recorded_radius, recorded_radius + 4., recorded_radius + 8.)
    margins = (RECORDED_DURAL_MARGIN_MM, 4.)
    for name, axis, note in candidate_axes(anatomy):
        if axis is None:
            skipped.append({'axis': name, 'reason': note})
            continue
        for radius in radii:
            for margin in margins:
                opened = opening_masks(anatomy, axis, radius, margin)
                window = _window(anatomy, opened[2], axis, margin=1.)
                entries = [('axis-entry', None)]
                sulcus = sulcal_entry(anatomy, axis, window, opened)
                if sulcus is not None:
                    entries.append(('trans-sulcal', sulcus))
                options = [('cone', label, point) for label, point in entries] + [('projection', 'over-lesion', None)]
                for kind, label, point in options:
                    spec = {'axisName': name, 'axis': axis.tolist(), 'boneRadiusMm': radius, 'duralMarginMm': margin,
                            'corticotomy': kind, 'entryName': label, 'coneRadiusMm': 12.,
                            'recordedOpening': name == 'shortest-corridor' and radius == recorded_radius
                            and margin == float(landmarks.get('duralMarginMm', RECORDED_DURAL_MARGIN_MM)),
                            'entry': None if point is None else point.tolist(), 'axisNote': note}
                    try:
                        rows.append(evaluate(anatomy, spec, stride=stride))
                    except ValueError as error:
                        skipped.append({'spec': spec, 'reason': str(error)})
                    if report is not None:
                        report({'axis': name, 'radiusMm': radius, 'duralMarginMm': margin,
                                'corticotomy': kind, 'entry': label, 'evaluated': len(rows)})
    front = pareto(rows)
    for i, row in enumerate(rows):
        row['id'] = f'C{i + 1:02d}'
        row['pareto'] = i in front
        if row['pareto']:
            row['whyChoose'] = reasons(row, rows)
    refined = []
    if samples:
        for i in front:
            spec = rows[i]['spec']
            fine = evaluate(anatomy, spec, stride=1, samples=samples, angled_mm=8.)
            fine['id'] = rows[i]['id']
            refined.append(fine)
            if report is not None:
                report({'candidateId': fine['id'], 'refined': len(refined), 'total': len(front)})
    result = {'schema': SCHEMA, 'case': str(case_path), 'sceneId': scene.identity, 'sourceCaseHash': anatomy.source_hash,
            'plannedExtentMm3': anatomy.extent_mm3, 'tumourMm3': anatomy.tumour_mm3,
            'provenance': PROVENANCE, 'unknown': UNKNOWN,
            'margins': {'tipInsetMm': TIP_INSET_MM, 'stopBandMm': STOP_BAND_MM, 'vesselClearanceMm': VESSEL_CLEARANCE_MM,
                        'shaftRadiusMm': SHAFT_RADIUS_MM, 'slackMm': SLACK_MM, 'handpiece': HANDPIECE,
                        'toolConeDeg': TOOL_CONE_DEG, 'poolMm3': POOL_MM3, 'suctionReachMm': SUCTION_REACH_MM},
            'candidates': rows, 'skipped': skipped, 'paretoIds': [rows[i]['id'] for i in front],
            'refined': refined}
    if operation is not None:
        result['recordedExposure'] = recorded_exposure_comparison(anatomy, operation, landmarks)
    return result


def _fmt(v, digits=0):
    return '–' if v is None else f'{v:,.{digits}f}'


def write_table(result):
    lines = [f"# Access candidates · {result['case'].split('/')[-1]}", '',
             f"Planned extent {result['plannedExtentMm3']:,.0f} mm³ of {result['tumourMm3']:,.0f} mm³ tumour. "
             f"{result['provenance']}.", '',
             '| Id | Axis | Bone r | Dural margin | Corticotomy | Reachable extent mm³ (%) | Corticotomy cortex / WM mm³ | '
             'Tract-estimate in reachable extent mm³ | Wall cells | Unseeable | 4-view seen | Pool reached (axis-up / best) | '
             'Nearest vessel est. mm | Pareto |', '|' + ' --- |' * 14]
    for row in result['candidates']:
        s = row['spec']
        tract = sum(row['tractMembershipInReachableExtentMm3'].values())
        pools = [l['poolReachedFraction'] for l in row['liquid'] if 'poolReachedFraction' in l]
        lines.append(f"| {row['id']} | {s['axisName']} | {s['boneRadiusMm']:g} | {s['duralMarginMm']:g} | "
                     f"{s['corticotomy']} {s['entryName']} | {row['reachableExtentMm3']:,.0f} "
                     f"({100 * row['reachableExtentFraction']:.0f}) | {row['corticotomy']['cortexMm3']:,.0f} / "
                     f"{row['corticotomy']['whiteMatterMm3']:,.0f} | {tract:,.0f} | {row['wall'].get('wallCells', 0):,} | "
                     f"{_fmt(row['wall'].get('unseeableFraction'), 2)} | "
                     f"{_fmt(row['wall'].get('fourDirectionSeenFraction'), 2)} | "
                     f"{f'{pools[0]:.2f} / {max(pools):.2f}' if pools else '–'} | "
                     f"{_fmt(row['nearestVesselEstimateToCavityMm'], 1)} | "
                     f"{'yes: ' + '; '.join(row.get('whyChoose', [])) if row['pareto'] else ''} |")
    if result['refined']:
        lines += ['', '## Pareto set at full resolution, with angled-tip bound and privileged sensitivity', '',
                  '| Id | Reachable extent mm³ | Angled 8 mm tip, upper bound mm³ | True lesion removed, median (worst) mm³ | '
                  'Non-target, median (worst) | Tract outside, median (worst) | Plan lost to rim under registration, median (worst) |',
                  '|' + ' --- |' * 7]
        for row in result['refined']:
            q = row['sensitivity']['summary']
            lines.append(f"| {row['id']} | {row['reachableExtentMm3']:,.0f} | {_fmt(row.get('angledTipUpperBoundMm3'))} | "
                         f"{q['trueLesionRemovedMm3']['median']:,.0f} ({q['trueLesionRemovedMm3']['worst']:,.0f}) | "
                         f"{q['nonTargetRemovedMm3']['median']:,.0f} ({q['nonTargetRemovedMm3']['worst']:,.0f}) | "
                         f"{q['tractOutsideRemovedMm3']['median']:,.0f} ({q['tractOutsideRemovedMm3']['worst']:,.0f}) | "
                         f"{q['planLostToRimFraction']['median']:.2f} ({q['planLostToRimFraction']['worst']:.2f}) |")
    if result['skipped']:
        lines += ['', 'Not evaluated: ' + '; '.join(f"{s.get('axis') or s['spec']['axisName']}: {s['reason']}"
                                                   for s in result['skipped'])]
    if 'recordedExposure' in result:
        recorded = result['recordedExposure']
        lines += ['', '## Geometry with the recorded opening and entry', '',
                  f"Action {recorded['stopAction']} stopped at {recorded['recordedTumourRemovedMm3']:,.0f} mm³ "
                  f"of tumour removed. {recorded['reason']['note']}", '',
                  '| Corticotomy radius (mm) | Straight-tool strategy | Reachable extent (mm³) | '
                  'Cortex / WM (mm³) | Wall unseeable | 8 mm angled-tip bound (mm³) |',
                  '|' + ' --- |' * 6]
        for row in recorded['geometryComparisons']:
            lines.append(f"| {row['coneRadiusMm']:g} | {row['controller']} | {row['reachableExtentMm3']:,.0f} | "
                         f"{row['corticotomy']['cortexMm3']:,.0f} / {row['corticotomy']['whiteMatterMm3']:,.0f} | "
                         f"{_fmt(row['wall'].get('unseeableFraction'), 2)} | "
                         f"{_fmt(row.get('angledTipUpperBoundMm3'))} |")
    lines += ['', 'UNKNOWN: ' + '; '.join(result['unknown']) + '.', '']
    return '\n'.join(lines)


def footplate_diagnosis(scene, radius=None):
    """Where the guarded cutter's footplate window (above the dura, below the inner table) closes, and why."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
    from host_rehearsal_actions import _foot_window
    cfg = scene.properties['operativeExposureV1']['bodies']['bone']
    bone_radius = float(scene.properties['operativeExposureV1']['accessDepthFootprintMm']) - 2.
    radius = bone_radius + 1.2 if radius is None else radius
    bone_ids = {r['id'] for r in scene.regions if r['material'] == 'bone'}
    dura_ids = {r['id'] for r in scene.regions if r['material'] == 'membrane'}
    angles = np.linspace(0., 2 * math.pi, 721)[:-1]
    rows = []
    for a in angles:
        p = np.array([radius * math.cos(a), radius * math.sin(a)])
        back = np.array([math.sin(a), -math.cos(a)])
        low, high = _foot_window(scene, p, back, bone_ids, dura_ids)
        rows.append((a, low, high))
    rows = np.array(rows)
    gap = rows[:, 2] - rows[:, 1]
    bad = gap <= 0.
    worst = int(np.argmin(gap))
    return {'boneRadiusMm': bone_radius, 'courseRadiusMm': radius,
            'pilotTableMm': cfg['pilotCenterMm'], 'closedFraction': float(bad.mean()),
            'closedAzimuthsDeg': [round(math.degrees(a), 1) for a in rows[bad, 0]][:60],
            'worst': {'azimuthDeg': round(math.degrees(rows[worst, 0]), 1),
                      'pointTableMm': [round(radius * math.cos(rows[worst, 0]), 2), round(radius * math.sin(rows[worst, 0]), 2)],
                      'footLowestAllowedMm': float(rows[worst, 1]), 'footHighestAllowedMm': float(rows[worst, 2]),
                      'windowMm': float(gap[worst])},
            'medianWindowMm': float(np.median(gap))}
