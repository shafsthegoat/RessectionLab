"""Access planning, protocol v2 (manifests/experiments/access-planning-v2.json).

Planning only: no engine action, no state change. Version 1 (``surgical_access_strategy``) is kept as recorded;
this module reuses its anatomy, clearance and readiness-law helpers and removes the restrictions that v1 put on
the candidate set, each named here:

* v1 tried three axes and skipped any axis more than 50 degrees from the working grid's +k. v2 samples the outward
  directions of the head from the lesion centroid and keeps every direction whose ray leaves the brain through
  the calvarium inside the working grid, then picks up to ``AXIS_COUNT`` distinct axes (named geometric axes first,
  then the shortest brain paths, at least ``AXIS_SEPARATION_DEG`` apart). Axes the working grid cannot open are
  reported with the exact requirement (a rebuilt grid, or the builder's convexity rule) instead of being dropped.
* v1 costed 22 mm rows with the recorded bodies and larger rows with a synthetic disc. v2 costs every row with one
  synthetic model (bone, scalp and dura) and reports the recorded bodies beside it as a calibration.
* v1 summed tract-estimate membership over overlapping tracts. v2 counts the union (each cell once), overall and
  per family, inside and outside the lesion contour.
* v1's cavity was the ball at each reachable tip; the line that reaches the tip was not swept, which made the
  Frazier channel narrower than the aspirator's own path (CTRL_1686 reported 0.00 pool reach in all 54 rows).
  v2's cavity is the swept capsule of each admitted line (``swept_lines``). On the C01 opening with a projection
  corticotomy the v1 tip-ball cavity gives 0.00 and the swept cavity 0.83 under the same Frazier clearance rule.
* v1 head positions changed only gravity. In v2 a head position sets the vertical: the straight-tool cone is about
  the vertical, so the position changes both the dependent pool and the admissible tool directions. The microscope
  directions are the readiness law's own, about the entry normal (the law is unchanged).
* v1 built only axial cones. v2 rows carry the corticotomy kind (axis cone, trans-sulcal cone, projection over the
  lesion) and one or two working axes, and ``build_plan_record`` turns a projection or two-axis row into an
  operator plan (``accessStrategyV2``).

Reach is reported for independent straight lines (45 degree cone, an upper bound for a straight tip), for the
recorded operator (pivot fan through one 1.5 mm neck, 42 degrees, cone rows only) and for the v2 operator
(independent lines through the corticotomy, 42 degrees about each working axis). Sensitivity to the declared
hidden-truth distribution is a privileged evaluation, kept separate. No row has a scalar score.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage

from . import surgical_access_strategy as v1
from .surgical_access_strategy import (Anatomy, Fields, TIP_INSET_MM, VESSEL_CLEARANCE_MM, KERF_MM, SCALP_MARGIN_MM,
                                       DURAL_HINGE_MM, _edt, _skull_depth, _window, basis, fibonacci_cap, pial_entry,
                                       wall_visibility, sensitivity, sulcal_entry, swept)

SCHEMA = 'resectionlab.access-strategy-candidates.v2'
AXIS_COUNT = 6
AXIS_SEPARATION_DEG = 20.
SPHERE_SAMPLES = 600
# assumed-research: approaches from below this RAS superior component would cross skull base, face or neck.
MIN_RAS_SUPERIOR = -.3
# scripts/build_host_glioma_rehearsal.py -> surgical_host_rehearsal.plan_entry(minimum_superior=0.15).
BUILDER_MIN_SUPERIOR = .15
# Exposures: (bone radius, dural margin) in mm. The recorded opening is (22, 7).
EXPOSURES = ((22., 7.), (22., 4.), (27., 4.))
CONE_RADIUS_MM = 11.5      # the recorded operator's widest corridor (entry zone of its opened dura)
OPERATOR_TILT_DEG = 42.    # host_staged_operation.TILT_RINGS_DEG[-1]
SECOND_AXIS_TILT_DEG = 30.
HEAD_TILT_DEG = 20.
PIVOT_NECK_MM = 1.5
PROVENANCE = v1.PROVENANCE
UNKNOWN = v1.UNKNOWN + ['microscope and table ergonomics beyond the readiness law\'s directions',
                        'whether the operator reaches what the static geometry predicts (dynamics, field and stops)']


# ---------------------------------------------------------------------------
# Openings and axes
# ---------------------------------------------------------------------------

def synthetic_opening(anatomy, axis, bone_radius_mm, dural_margin_mm):
    """Opened bone (flap and kerf), reflected scalp and opened dura of one circular craniotomy model, every row."""
    shape = anatomy.shape
    e1, e2, n = anatomy.opening_basis(axis)
    grid = np.indices(shape, dtype=np.float32).reshape(3, -1).T - anatomy.origin.astype(np.float32)
    along = grid @ n.astype(np.float32)
    a = grid @ e1.astype(np.float32)
    b = grid @ e2.astype(np.float32)
    rho = np.hypot(a, b)
    skull_along = _skull_depth(anatomy, n)
    near = (along > skull_along - 30.) & (along < skull_along + 30.)
    bone = (anatomy.bone.ravel() & near & (rho <= bone_radius_mm + KERF_MM)).reshape(shape)
    scalp = (anatomy.scalp.ravel() & near & (rho <= bone_radius_mm + SCALP_MARGIN_MM)).reshape(shape)
    rd = bone_radius_mm - dural_margin_mm
    horseshoe = ((rho <= rd) & (b <= 0.)) | ((np.abs(a) <= rd) & (b > 0.) & (b <= DURAL_HINGE_MM))
    dura = (anatomy.dura.ravel() & near & horseshoe).reshape(shape)
    return bone, scalp, dura


def recorded_opening(anatomy):
    """The scene's own declared opening bodies (the recorded operation's opening)."""
    return v1.opening_masks(anatomy, np.array([0., 0., 1.]), 0., 0., recorded=True)


def _ray_profile(anatomy, direction, limit=140.):
    """Brain cells outside the extent, tract-band cells and the first bone along a ray from the lesion centroid."""
    brain_path = tract_path = 0
    left_extent = False
    for s in np.arange(0., limit, .5):
        p = np.rint(anatomy.origin + s * direction).astype(int)
        if np.any(p < 0) or np.any(p >= anatomy.shape):
            return None
        if anatomy.bone[tuple(p)]:
            return {'brainPathMm': brain_path * .5, 'tractBandPathMm': tract_path * .5, 'skullMm': float(s)}
        if not anatomy.extent[tuple(p)]:
            left_extent = True
        if left_extent and (anatomy.brain[tuple(p)] or anatomy.tumour[tuple(p)]):
            brain_path += 1
            if anatomy.d_tract[tuple(p)] <= v1.STOP_BAND_MM:
                tract_path += 1
    return None


def candidate_axes(anatomy, count=AXIS_COUNT, separation_deg=AXIS_SEPARATION_DEG):
    """Distinct approach axes from the lesion centroid, with why each was kept and what each needs to be opened.

    Returns (kept, rejected). Each kept row: name, index-space unit axis, RAS axis, angle from the working grid's
    +k, the ray profile, and ``openable``: 'working-grid' when the working grid holds its craniotomy, else the
    requirement for a rebuilt scene.
    """
    affine = np.asarray(anatomy.scene.affine, float)[:3, :3]
    sphere = fibonacci_cap([0., 0., 1.], 180., SPHERE_SAMPLES)[1:]
    rows, rejected = [], {}
    for d in sphere:
        ras = affine @ d
        ras /= np.linalg.norm(ras)
        if ras[2] < MIN_RAS_SUPERIOR:
            rejected['below the declared skull-base limit'] = rejected.get('below the declared skull-base limit', 0) + 1
            continue
        profile = _ray_profile(anatomy, d)
        if profile is None:
            rejected['ray leaves the working grid before the calvarium'] = rejected.get(
                'ray leaves the working grid before the calvarium', 0) + 1
            continue
        rows.append((d, ras, profile))
    named = [('recorded-normal', np.array([0., 0., 1.]))]
    pial = (anatomy.brain | anatomy.tumour) & ndimage.binary_dilation(anatomy.free | anatomy.dura, iterations=1)
    d_ext = _edt(anatomy.extent)
    cells = np.argwhere(pial)
    if len(cells):
        shallow = cells[int(np.argmin(d_ext[tuple(cells.T)]))].astype(float) - anatomy.origin
        named.append(('shallowest-point', shallow / np.linalg.norm(shallow)))
    pts = np.argwhere(anatomy.extent) - anatomy.centroid
    _, _, vt = np.linalg.svd(pts, full_matrices=False)
    named += [('long-axis+', vt[0]), ('long-axis-', -vt[0])]
    if rows:
        best_brain = min(rows, key=lambda r: (r[2]['brainPathMm'], r[2]['tractBandPathMm']))[0]
        best_tract = min(rows, key=lambda r: (r[2]['tractBandPathMm'], r[2]['brainPathMm']))[0]
        named += [('shortest-brain-path', best_brain), ('least-tract-band-path', best_tract)]
    ordered = named + [(f'brain-path-rank-{i + 1}', r[0]) for i, r in enumerate(
        sorted(rows, key=lambda r: (r[2]['brainPathMm'], r[2]['tractBandPathMm'])))]
    kept, notes = [], []
    for name, v in ordered:
        v = np.asarray(v, float) / np.linalg.norm(v)
        ras = affine @ v
        ras /= np.linalg.norm(ras)
        if any(math.degrees(math.acos(np.clip(v @ k['axis'], -1, 1))) < separation_deg for k in kept):
            if not name.startswith('brain-path-rank'):
                notes.append({'axis': name, 'reason': f'within {separation_deg:g} degrees of a kept axis'})
            continue
        if ras[2] < MIN_RAS_SUPERIOR:
            notes.append({'axis': name, 'reason': f'RAS superior component {ras[2]:.2f} below the declared '
                                                  f'skull-base limit {MIN_RAS_SUPERIOR:g}'})
            continue
        profile = _ray_profile(anatomy, v)
        if profile is None:
            notes.append({'axis': name, 'reason': 'ray leaves the working grid before the calvarium: needs a scene '
                                                  'rebuilt with this outward direction (build_host_glioma_rehearsal '
                                                  '--outward)'})
            continue
        angle = math.degrees(math.acos(np.clip(v[2], -1, 1)))
        needs = []
        if angle > 1e-6:
            needs.append('a scene rebuilt about this outward direction (the operator and the guarded opening work in '
                         'a table frame whose vertical is the grid +k)')
        if ras[2] < BUILDER_MIN_SUPERIOR:
            needs.append(f'plan_entry accepts outward directions with RAS superior >= {BUILDER_MIN_SUPERIOR:g}; this '
                         f'axis has {ras[2]:.2f} (a lateral or low approach needs minimum_superior lowered and a '
                         'positioning model for it)')
        kept.append({'name': name, 'axis': v, 'axisRas': ras.tolist(), 'angleFromGridKDeg': angle,
                     'rasSuperior': float(ras[2]), **profile,
                     'openable': 'recorded-grid' if not needs else 'rebuild', 'requires': needs})
        if len(kept) >= count:
            break
    return kept, {'sampledDirections': int(len(sphere)), 'rejectedDirections': rejected,
                  'admissibleDirections': len(rows), 'notes': notes}


def head_positions(axis, hinge, tilt_deg=HEAD_TILT_DEG):
    """Vertical (up) for each head position: the axis uppermost, and tilted about the two plane axes."""
    e1, e2, n = basis(axis, hinge)
    t = math.radians(tilt_deg)
    rows = [('axis-up', n)]
    for name, e in (('tilt+lateral', e1), ('tilt-lateral', -e1), ('tilt+hinge', e2), ('tilt-hinge', -e2)):
        rows.append((name, math.cos(t) * n + math.sin(t) * e))
    return rows


# ---------------------------------------------------------------------------
# Reach and the swept cavity
# ---------------------------------------------------------------------------

def reach_lines(fields, tips, directions, *, pivot=None, chunk=48):
    """As ``surgical_access_strategy.reach``, also returning one admitted direction index per reachable tip."""
    s = np.arange(0., v1.HANDPIECE[1] + 1e-9, v1.RAY_STEP_MM, dtype=np.float32)
    shape = np.asarray(fields.shape)
    reachable = np.zeros(len(tips), dtype=bool)
    chosen = np.full(len(tips), -1, dtype=np.int64)
    dirs = np.asarray(directions, dtype=np.float32)
    flat_t, flat_r, flat_e, flat_v = (f.ravel() for f in (fields.d_tissue, fields.d_rigid, fields.d_exterior,
                                                          fields.d_vessel))
    need = v1.SHAFT_RADIUS_MM + v1.SLACK_MM

    def clear(origins, axes, travel):
        flat, inside = v1._ray_voxels(origins, axes, travel, shape)
        dr = flat_r[flat]
        shaft = travel <= v1.HANDPIECE[0]
        bad = (flat_t[flat] < TIP_INSET_MM) | (flat_v[flat] < VESSEL_CLEARANCE_MM)
        bad[:, shaft] |= dr[:, shaft] < need
        bad[:, ~shaft] |= flat_e[flat[:, ~shaft]] < v1.HANDPIECE[2] + v1.SLACK_MM
        return ~np.any(inside & bad, axis=1)

    for start in range(0, len(tips), chunk):
        t = np.asarray(tips[start:start + chunk], dtype=np.float32)
        allowed = np.ones((len(t), len(dirs)), dtype=bool)
        if pivot is not None:
            n_axis = np.asarray(pivot['axis'], dtype=np.float32)
            depth = (t - pivot['point']) @ n_axis
            cos = dirs @ n_axis
            with np.errstate(divide='ignore', invalid='ignore'):
                travel = -depth[:, None] / cos[None, :]
            cross = t[:, None, :] + travel[..., None] * dirs[None, :, :] - pivot['point']
            lateral = np.linalg.norm(cross - (cross @ n_axis)[..., None] * n_axis, axis=-1)
            allowed = (travel >= 0.) & (lateral <= pivot['neckMm']) & (
                cos[None, :] >= math.cos(math.radians(pivot['tiltDeg'])))
        i, j = np.nonzero(allowed)
        pre = clear(t[i], dirs[j], s[::8])
        i, j = i[pre], j[pre]
        ok = clear(t[i], dirs[j], s)
        i, j = i[ok], j[ok]
        first = np.unique(i, return_index=True)[1]
        reachable[start + i[first]] = True
        chosen[start + i[first]] = j[first]
    return reachable, chosen


def swept_lines(anatomy, allowed, tips, dirs, chosen, *, stride):
    """Cells the aspirator removes: the 2 mm capsule about each admitted line inside the tissue it may take."""
    marks = np.zeros(anatomy.shape, dtype=bool)
    ok = chosen >= 0
    if not ok.any():
        return marks
    t = np.asarray(tips, float)[ok]
    d = np.asarray(dirs, float)[chosen[ok]]
    for s in np.arange(0., 80., 1.):
        p = np.rint(t + s * d).astype(int)
        inside = np.all((p >= 0) & (p < anatomy.shape), axis=1)
        p = p[inside]
        keep = allowed[tuple(p.T)]
        marks[tuple(p[keep].T)] = True
    radius = TIP_INSET_MM + (math.sqrt(3.) * (stride - 1) / 2. if stride > 1 else 0.)
    return allowed & (_edt(marks) <= radius)


def frazier_reach(anatomy, cavity, opened, up, *, stride, cone_deg=v1.TOOL_CONE_DEG):
    """Pool cells a straight Frazier (1.5 mm radius) can reach from its admissible cone about the vertical."""
    if not cavity.any():
        return np.zeros(anatomy.shape, dtype=bool)
    bone, scalp, dura = opened
    occupied = (anatomy.labels > 0) & ~cavity & ~bone & ~scalp & ~dura
    cells = np.argwhere(cavity)
    d_occ = _edt(occupied).astype(np.float32)
    tips = cells[d_occ[tuple(cells.T)] >= v1.FRAZIER_RADIUS_MM]
    tips = tips[(tips % stride == 0).all(axis=1)] if stride > 1 else tips
    dirs = fibonacci_cap(up, cone_deg, 60).astype(np.float32)
    s = np.arange(0., v1.FRAZIER_SHAFT_MM, v1.RAY_STEP_MM, dtype=np.float32)
    shape = np.asarray(anatomy.shape)
    flat = d_occ.ravel()
    ok_tips = np.zeros(len(tips), dtype=bool)
    # v1's clearance rule, unchanged: the lumen radius at the mouth, 0.5 mm more along the shaft.
    need = np.where(s < 2., v1.FRAZIER_RADIUS_MM, v1.FRAZIER_RADIUS_MM + .5)
    for start in range(0, len(tips), 64):
        t = tips[start:start + 64].astype(np.float32)
        i = np.repeat(np.arange(len(t)), len(dirs))
        j = np.tile(np.arange(len(dirs)), len(t))
        index, inside = v1._ray_voxels(t[i], dirs[j], s, shape)
        ok = ~np.any((flat[index] < need) & inside, axis=1)
        ok_tips[start + np.unique(i[ok])] = True
    marks = np.zeros(anatomy.shape, dtype=bool)
    if ok_tips.any():
        marks[tuple(tips[ok_tips].T)] = True
    return _edt(marks) <= v1.SUCTION_REACH_MM + (math.sqrt(3.) * (stride - 1) / 2. if stride > 1 else 0.)


def pool(anatomy, cavity, up, frazier):
    """The lowest POOL_MM3 of the cavity under gravity -up, its low point and the share a Frazier reaches."""
    cells = np.argwhere(cavity)
    if not len(cells):
        return {'poolMm3': 0., 'poolReachedFraction': None}
    up = np.asarray(up, float) / np.linalg.norm(up)
    height = cells @ up
    order = np.argsort(height, kind='stable')
    lowest = cells[order[:int(min(v1.POOL_MM3, max(1, len(cells) // 2)))]]
    return {'poolMm3': float(len(lowest)), 'poolReachedFraction': float(frazier[tuple(lowest.T)].mean()),
            'lowPointIndex': cells[order[0]].tolist(), 'cavityHeightSpanMm': float(height.max() - height.min())}


def tract_union(anatomy, cavity):
    """Tract-estimate membership in the cavity counted once per cell: all tracts, and per family; in/out of lesion."""
    flat = cavity.ravel()
    filled = ndimage.binary_fill_holes(anatomy.tumour).ravel()
    union = np.zeros(flat.size, dtype=bool)
    families = {}
    for name, cells in anatomy.tract_cells.items():
        union[cells] = True
        family = name.replace(' (tract)', '').strip()
        mask = families.setdefault(family, np.zeros(flat.size, dtype=bool))
        mask[cells] = True
    hit = union & flat
    per = {}
    for family, mask in families.items():
        m = mask & flat
        if m.any():
            per[family] = {'insideLesionMm3': float(np.count_nonzero(m & filled)),
                           'outsideLesionMm3': float(np.count_nonzero(m & ~filled))}
    return {'unionMm3': float(np.count_nonzero(hit)), 'unionInsideLesionMm3': float(np.count_nonzero(hit & filled)),
            'unionOutsideLesionMm3': float(np.count_nonzero(hit & ~filled)), 'byFamily': per,
            'provenance': 'estimated tract membership; function UNKNOWN'}


def second_axis(anatomy, axis, uncovered, tilt_deg=SECOND_AXIS_TILT_DEG):
    """A second working axis tilted ``tilt_deg`` from ``axis`` toward the uncovered extent's centroid (or None)."""
    cells = np.argwhere(uncovered)
    if len(cells) < 50:
        return None
    toward = cells.mean(axis=0) - anatomy.origin
    lateral = toward - (toward @ axis) * axis
    if np.linalg.norm(lateral) < 1e-6:
        return None
    lateral /= np.linalg.norm(lateral)
    t = math.radians(tilt_deg)
    return math.cos(t) * axis + math.sin(t) * lateral


# ---------------------------------------------------------------------------
# One row
# ---------------------------------------------------------------------------

def evaluate(anatomy, spec, *, stride=2, directions=120, samples=0, positions=False, operator_models=False,
             recorded_bodies=None):
    """Measure one candidate. ``spec``: axisName, axis (index unit), boneRadiusMm, duralMarginMm, corticotomy
    ('cone' | 'projection'), entryName, entry (index point or None), workingAxes (list of index units),
    up (index unit, default the axis), openingModel ('synthetic' | 'recorded')."""
    axis = np.asarray(spec['axis'], float)
    axis /= np.linalg.norm(axis)
    model = spec.get('openingModel', 'synthetic')
    opened = (recorded_bodies if model == 'recorded' else
              synthetic_opening(anatomy, axis, spec['boneRadiusMm'], spec['duralMarginMm']))
    bone, scalp, dura = opened
    if not dura.any():
        raise ValueError('ACCESS_OPENING_HAS_NO_DURA')
    window = _window(anatomy, dura, axis, margin=1.)
    entry = spec.get('entry')
    entry = pial_entry(anatomy, axis) if entry is None else np.asarray(entry, float)
    if entry is None:
        raise ValueError('ACCESS_AXIS_MISSES_PIAL_ENTRY')
    cut = v1.corticotomy(anatomy, axis, spec['corticotomy'], entry=entry,
                         radius_mm=spec.get('coneRadiusMm', CONE_RADIUS_MM), window=window)
    fields = Fields(anatomy, opened, cut)
    allowed = anatomy.extent | cut
    tips = np.argwhere((anatomy.inset >= TIP_INSET_MM) & (anatomy.d_vessel >= VESSEL_CLEARANCE_MM))
    if stride > 1:
        tips = tips[(tips % stride == 0).all(axis=1)]
    up = np.asarray(spec.get('up', axis), float)
    up /= np.linalg.norm(up)
    working = [np.asarray(w, float) / np.linalg.norm(w) for w in spec.get('workingAxes', [axis.tolist()])]

    def cone(about, deg):
        # Working axes are expressed relative to the opening axis; the head position rotates them with the vertical.
        rotation = _rotation(axis, up)
        return np.vstack([fibonacci_cap(rotation @ w, deg, directions) for w in about])

    dirs = cone(working, v1.TOOL_CONE_DEG)
    flags, chosen = reach_lines(fields, tips.astype(np.float32), dirs)
    cavity_lines = swept_lines(anatomy, allowed, tips, dirs, chosen, stride=stride)
    removed = anatomy.extent & cavity_lines
    cavity = removed | cut
    row = {'spec': _plain(spec), 'axisRas': anatomy.ras_vector(axis), 'entryIndex': entry.tolist(),
           'plannedExtentMm3': anatomy.extent_mm3, 'tumourMm3': anatomy.tumour_mm3,
           'reach': {'independentLines45Mm3': float(removed.sum())},
           'reachableExtentMm3': float(removed.sum()),
           'reachableExtentFraction': float(removed.sum()) / anatomy.extent_mm3,
           'reachableTumourFraction': float(removed.sum()) / anatomy.tumour_mm3,
           'tipsSampled': int(len(tips)), 'tipsReachable': int(flags.sum()), 'stride': stride}
    if operator_models:
        dirs42 = cone(working, OPERATOR_TILT_DEG)
        f42, c42 = reach_lines(fields, tips.astype(np.float32), dirs42)
        row['reach']['operatorV2IndependentLines42Mm3'] = float(np.count_nonzero(
            anatomy.extent & swept_lines(anatomy, allowed, tips, dirs42, c42, stride=stride)))
        if spec['corticotomy'] == 'cone' and len(working) == 1:
            pivot = {'point': (entry - (spec.get('pivotDepthMm', 4.)) * axis).astype(np.float32),
                     'axis': axis.astype(np.float32), 'tiltDeg': OPERATOR_TILT_DEG, 'neckMm': PIVOT_NECK_MM}
            fp, cp = reach_lines(fields, tips.astype(np.float32), dirs42, pivot=pivot)
            row['reach']['operatorV1PivotFanMm3'] = float(np.count_nonzero(
                anatomy.extent & swept_lines(anatomy, allowed, tips, dirs42, cp, stride=stride)))
    non_target = cavity & ~anatomy.tumour
    row['exposure'] = {'model': model, 'boneOpenedMm3': float(bone.sum()), 'scalpReflectedMm3': float(scalp.sum()),
                       'duraOpenedCells': int(dura.sum()),
                       'cortexMm3': float(np.count_nonzero(non_target & anatomy.cortex)),
                       'whiteMatterMm3': float(np.count_nonzero(non_target & anatomy.white)),
                       'corticotomyMm3': float(cut.sum())}
    row['tractMembership'] = tract_union(anatomy, cavity)
    row['nearestVesselEstimateToCavityMm'] = float(anatomy.d_vessel[cavity].min()) if cavity.any() else None
    row['vesselEstimateCellsWithinSparingMm'] = (int(np.count_nonzero(anatomy.vessel & (_edt(cavity) <= v1.VESSEL_SPARING_MM)))
                                                 if cavity.any() else 0)
    row['wall'] = wall_visibility(anatomy, cavity, opened, axis)
    hinge = anatomy.opening_basis(axis)[1]
    frazier = frazier_reach(anatomy, cavity, opened, up, stride=stride)
    row['liquid'] = [dict(pool(anatomy, cavity, up, frazier), position=spec.get('position', 'axis-up'))]
    if positions:
        for name, vertical in head_positions(axis, hinge)[1:]:
            moved = dict(spec, up=vertical.tolist(), position=name)
            other = evaluate(anatomy, moved, stride=stride, directions=directions, recorded_bodies=recorded_bodies)
            row['liquid'].append(other['liquid'][0])
            row.setdefault('positions', []).append({'position': name, 'reachableExtentMm3': other['reachableExtentMm3'],
                                                    'poolReachedFraction': other['liquid'][0]['poolReachedFraction']})
    if samples:
        margin = np.full(anatomy.shape, np.inf, dtype=np.float32)
        row['sensitivity'] = sensitivity(anatomy, cavity, margin, samples)
    row['_masks'] = {'cavity': cavity, 'removed': removed}
    return row


def _rotation(a, b):
    """Rotation taking unit ``a`` to unit ``b`` (Rodrigues)."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(a @ b)
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3) if c > 0 else -np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1. + c)


def _plain(spec):
    return {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in spec.items()}


# ---------------------------------------------------------------------------
# The table and its Pareto set
# ---------------------------------------------------------------------------

PARETO_KEYS = (('reachableExtentMm3', 'max'), ('wallUnseeable', 'min'), ('nonTargetBrainMm3', 'min'),
               ('boneOpenedMm3', 'min'), ('tractUnionMm3', 'min'), ('poolUnreached', 'min'),
               ('nearestVesselMm', 'max'))
LABELS = {'reachableExtentMm3': 'most reachable extent', 'wallUnseeable': 'least unseeable wall',
          'nonTargetBrainMm3': 'least cortex and white matter taken', 'boneOpenedMm3': 'smallest craniotomy',
          'tractUnionMm3': 'least tract-estimate membership in the cavity (union)',
          'poolUnreached': 'most dependent liquid within Frazier reach', 'nearestVesselMm': 'farthest from vessel estimates'}


def objectives(row):
    pools = [l['poolReachedFraction'] for l in row['liquid'] if l.get('poolReachedFraction') is not None]
    return {'reachableExtentMm3': row['reachableExtentMm3'], 'wallUnseeable': row['wall'].get('unseeableFraction', 1.),
            'nonTargetBrainMm3': row['exposure']['cortexMm3'] + row['exposure']['whiteMatterMm3'],
            'boneOpenedMm3': row['exposure']['boneOpenedMm3'], 'tractUnionMm3': row['tractMembership']['unionMm3'],
            'poolUnreached': 1. - (max(pools) if pools else 0.),
            'nearestVesselMm': row['nearestVesselEstimateToCavityMm'] or 0.}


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
    o, all_o = objectives(row), [objectives(r) for r in rows]
    out = []
    for key, sense in PARETO_KEYS:
        values = [x[key] for x in all_o]
        best = max(values) if sense == 'max' else min(values)
        span = max(values) - min(values)
        if span > 0. and abs(o[key] - best) <= .05 * span:
            out.append(LABELS[key])
    return out


def plan_table(scene, *, axis_count=AXIS_COUNT, refine=12, samples=16, report=None, exposures=EXPOSURES):
    """Every axis x exposure x corticotomy x working-axis row at stride 2, then the Pareto rows refined."""
    anatomy = Anatomy(scene)
    axes, axis_record = candidate_axes(anatomy, axis_count)
    rows, skipped = [], []
    recorded = recorded_opening(anatomy)
    for item in axes:
        axis = item['axis']
        for bone_r, margin in exposures:
            try:
                opened = synthetic_opening(anatomy, axis, bone_r, margin)
                window = _window(anatomy, opened[2], axis, margin=1.)
                sulcus = sulcal_entry(anatomy, axis, window, opened)
            except ValueError as error:
                skipped.append({'axis': item['name'], 'boneRadiusMm': bone_r, 'reason': str(error)})
                continue
            base = {'axisName': item['name'], 'axis': axis.tolist(), 'boneRadiusMm': bone_r, 'duralMarginMm': margin,
                    'openable': item['openable'], 'requires': item['requires']}
            specs = [dict(base, corticotomy='cone', entryName='axis-entry', entry=None),
                     dict(base, corticotomy='projection', entryName='over-lesion', entry=None)]
            if sulcus is not None:
                specs.insert(1, dict(base, corticotomy='cone', entryName='trans-sulcal', entry=sulcus.tolist()))
            for spec in specs:
                try:
                    row = evaluate(anatomy, spec)
                except ValueError as error:
                    skipped.append({'spec': _plain(spec), 'reason': str(error)})
                    continue
                masks = row.pop('_masks')
                rows.append(row)
                if spec['corticotomy'] == 'projection':
                    extra = second_axis(anatomy, axis, anatomy.extent & ~masks['removed'])
                    if extra is not None:
                        two = dict(spec, workingAxes=[axis.tolist(), extra.tolist()], entryName='over-lesion, two axes')
                        try:
                            row2 = evaluate(anatomy, two)
                            row2.pop('_masks')
                            rows.append(row2)
                        except ValueError as error:
                            skipped.append({'spec': _plain(two), 'reason': str(error)})
                if report is not None:
                    report({'axis': item['name'], 'boneRadiusMm': bone_r, 'duralMarginMm': margin,
                            'corticotomy': spec['corticotomy'], 'evaluated': len(rows)})
    front = pareto(rows)
    for i, row in enumerate(rows):
        row['id'] = f'V{i + 1:03d}'
        row['pareto'] = i in front
        if row['pareto']:
            row['whyChoose'] = reasons(row, rows)
    order = sorted(front, key=lambda i: -rows[i]['reachableExtentMm3'])[:refine]
    refined = []
    for i in order:
        fine = evaluate(anatomy, rows[i]['spec'], stride=2, samples=samples, positions=True, operator_models=True)
        fine.pop('_masks')
        fine['id'] = rows[i]['id']
        refined.append(fine)
        if report is not None:
            report({'refined': fine['id'], 'done': len(refined), 'total': len(order)})
    calibration = []
    recorded_spec = {'axisName': 'recorded-normal', 'axis': [0., 0., 1.],
                     'boneRadiusMm': float(scene.properties['operativeExposureV1']['accessDepthFootprintMm']) - 2.,
                     'duralMarginMm': v1.RECORDED_DURAL_MARGIN_MM, 'openingModel': 'recorded', 'openable': 'recorded',
                     'requires': []}
    for kind, entry_name in (('cone', 'axis-entry'), ('projection', 'over-lesion')):
        spec = dict(recorded_spec, corticotomy=kind, entryName=entry_name, entry=None)
        row = evaluate(anatomy, spec, samples=samples, operator_models=True, recorded_bodies=recorded)
        row.pop('_masks')
        row['id'] = f'R{len(calibration) + 1}'
        calibration.append(row)
    return {'schema': SCHEMA, 'sceneId': scene.identity, 'sourceCaseHash': anatomy.source_hash,
            'plannedExtentMm3': anatomy.extent_mm3, 'tumourMm3': anatomy.tumour_mm3, 'provenance': PROVENANCE,
            'unknown': UNKNOWN, 'axes': [{k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in a.items()}
                                         for a in axes], 'axisSearch': axis_record,
            'exposures': [list(e) for e in exposures], 'candidates': rows, 'skipped': skipped,
            'paretoIds': [rows[i]['id'] for i in front], 'refined': refined, 'recordedOpening': calibration,
            'margins': {'tipInsetMm': TIP_INSET_MM, 'stopBandMm': v1.STOP_BAND_MM,
                        'vesselClearanceMm': VESSEL_CLEARANCE_MM, 'toolConeDeg': v1.TOOL_CONE_DEG,
                        'operatorTiltDeg': OPERATOR_TILT_DEG, 'coneRadiusMm': CONE_RADIUS_MM,
                        'secondAxisTiltDeg': SECOND_AXIS_TILT_DEG, 'headTiltDeg': HEAD_TILT_DEG,
                        'frazierRadiusMm': v1.FRAZIER_RADIUS_MM, 'poolMm3': v1.POOL_MM3}}


def build_plan_record(table, candidate_id):
    """The operator plan of one row (``accessStrategyV2`` in the landmarks): opening, corticotomy, working axes."""
    pool_rows = table['candidates'] + table.get('recordedOpening', [])
    rows = [r for r in pool_rows if r.get('id') == candidate_id]
    if len(rows) != 1:
        raise ValueError(f'Expected exactly one candidate with id {candidate_id}')
    row = rows[0]
    spec = row['spec']
    if spec['corticotomy'] not in ('cone', 'projection'):
        raise ValueError('Unknown corticotomy kind')
    return {'schema': SCHEMA, 'candidateId': candidate_id, 'planningSceneId': table['sceneId'],
            'sourceCaseHash': table['sourceCaseHash'], 'axisRas': row['axisRas'],
            'boneRadiusMm': spec['boneRadiusMm'], 'duralMarginMm': spec['duralMarginMm'],
            'openingModel': spec.get('openingModel', 'synthetic'), 'corticotomy': spec['corticotomy'],
            'entryName': spec['entryName'], 'workingAxesIndex': spec.get('workingAxes', [spec['axis']]),
            'operator': 'independent-lines-local-closure-v2', 'position': spec.get('position', 'axis-up'),
            'predictedReachMm3': row['reach'], 'openable': spec.get('openable'), 'requires': spec.get('requires', [])}


def write_table(result):
    f = v1._fmt
    lines = [f"# Access candidates v2 · scene {result['sceneId'][:19]}", '',
             f"Planned extent {result['plannedExtentMm3']:,.0f} mm³ of {result['tumourMm3']:,.0f} mm³ tumour. "
             f"{result['provenance']}.", '',
             f"Axes: {len(result['axes'])} kept of {result['axisSearch']['admissibleDirections']} admissible outward "
             f"directions ({result['axisSearch']['sampledDirections']} sampled). Exposure costs use one synthetic "
             'opening model for every row; tract figures are the union of estimate membership in the cavity.', '',
             '| Axis | Angle from grid +k | RAS sup | Brain path mm | Tract-band path mm | Openable |', '| --- |' + ' ---: |' * 4 + ' --- |']
    for a in result['axes']:
        lines.append(f"| {a['name']} | {a['angleFromGridKDeg']:.0f}° | {a['rasSuperior']:.2f} | {a['brainPathMm']:.1f} | "
                     f"{a['tractBandPathMm']:.1f} | {a['openable']}{': ' + '; '.join(a['requires']) if a['requires'] else ''} |")
    lines += ['', '| Id | Axis | Bone r / dural margin | Corticotomy | Reach 45° mm³ (% extent) | Bone mm³ | Cortex / WM mm³ | '
              'Tract union in / out mm³ | Wall unseeable | Pool reached | Nearest vessel mm | Pareto |',
              '|' + ' --- |' * 12]
    for row in result['candidates']:
        s = row['spec']
        t = row['tractMembership']
        pools = [l['poolReachedFraction'] for l in row['liquid'] if l.get('poolReachedFraction') is not None]
        lines.append(f"| {row['id']} | {s['axisName']} | {s['boneRadiusMm']:g} / {s['duralMarginMm']:g} | "
                     f"{s['corticotomy']} {s['entryName']} | {row['reachableExtentMm3']:,.0f} "
                     f"({100 * row['reachableExtentFraction']:.0f}) | {row['exposure']['boneOpenedMm3']:,.0f} | "
                     f"{row['exposure']['cortexMm3']:,.0f} / {row['exposure']['whiteMatterMm3']:,.0f} | "
                     f"{t['unionInsideLesionMm3']:,.0f} / {t['unionOutsideLesionMm3']:,.0f} | "
                     f"{f(row['wall'].get('unseeableFraction'), 2)} | {f(max(pools) if pools else None, 2)} | "
                     f"{f(row['nearestVesselEstimateToCavityMm'], 1)} | "
                     f"{('yes: ' + ('; '.join(row.get('whyChoose', [])) or 'a trade-off, near best on no single objective')) if row['pareto'] else ''} |")
    lines += ['', '## Pareto rows refined: operator models, head positions and privileged sensitivity', '',
              '| Id | Indep. 45° | Operator v2 (indep. 42°) | Operator v1 (pivot fan) | Reach by position min–max | '
              'Pool reached by position | True lesion removed, median (worst) | Tract outside removed, median (worst) |',
              '|' + ' --- |' * 8]
    for row in result['refined'] + result['recordedOpening']:
        r = row['reach']
        pos = [p['reachableExtentMm3'] for p in row.get('positions', [])] + [row['reachableExtentMm3']]
        pools = [l['poolReachedFraction'] for l in row['liquid'] if l.get('poolReachedFraction') is not None]
        q = row.get('sensitivity', {}).get('summary')
        ident = row['id'] + (f" (recorded opening, {row['spec']['corticotomy']})" if row['id'].startswith('R') else '')
        lines.append(f"| {ident} | {r['independentLines45Mm3']:,.0f} | {f(r.get('operatorV2IndependentLines42Mm3'))} | "
                     f"{f(r.get('operatorV1PivotFanMm3'))} | {min(pos):,.0f}–{max(pos):,.0f} | "
                     f"{f(min(pools) if pools else None, 2)}–{f(max(pools) if pools else None, 2)} | "
                     + (f"{q['trueLesionRemovedMm3']['median']:,.0f} ({q['trueLesionRemovedMm3']['worst']:,.0f}) | "
                        f"{q['tractOutsideRemovedMm3']['median']:,.0f} ({q['tractOutsideRemovedMm3']['worst']:,.0f}) |"
                        if q else '– | – |'))
    if result['skipped']:
        lines += ['', 'Not evaluated: ' + '; '.join(f"{s.get('axis') or s['spec']['axisName']}: {s['reason']}"
                                                   for s in result['skipped'])]
    lines += ['', 'UNKNOWN: ' + '; '.join(result['unknown']) + '.', '']
    return '\n'.join(lines)
