"""Opt-in label boundary of material boundary ``pia-clipped-v3`` (``labelBoundary: {'law': 'label-net-v1', ...}``).

What it answers: where the tissue ends against space the labels leave empty (subarachnoid CSF that a derivative
does not label, a sulcus the registered pia bridges), and where a body the exposure moved away no longer is. Under
the plain v3 law material is ``{phi_uncut > 0} & {phi_pia > 0}`` on labelled cells and an unlabelled cell holds
nothing, so the tissue's edge against a vacancy is a voxel face. With the label boundary:

* **Label field.** Per class group (``brain``; ``dura``; ``bone``; ``scalp``: scalp and galea), a constrained
  surface net of the group's labelled indicator (``LabelNet``): one vertex per dual cube the indicator crosses,
  relaxed by 256 Jacobi steps of Taubin's lambda|mu smoothing (0.5, -0.51) on the uniform umbrella and clamped
  after each step to a band of its own dual cube (the umbrella alone shrinks convex labels by up to half a voxel),
  ``[0.5 - b, 0.5 + b]`` with ``b = 0.125`` voxel where a corner cell of the cube lies in a same-label run of at
  most two voxels along an axis (one- and two-voxel sheets, bridges, gaps, channels) and ``b = 0.5`` elsewhere.
  ``phi_X`` is the signed distance to that mesh in mm (positive inside the group), sampled at the sub-sample
  lattice points and quantised like ``phi_pia``. The rule is symmetric in tissue and gap. It is a model estimate
  of the tissue boundary derived from segmentation labels, not a measured surface.
* **Material.** ``g = min(phi_pia, phi_X)`` on a labelled point of an enabled group X (``phi_pia`` = +127 where
  the pia does not clip, as before); a point of a disabled group keeps ``phi_pia``.
* **Vacant points.** A point of an unlabelled cell or of a cell of an exposure body the engine holds displaced
  (``held``, ``supported`` or ``parked``: its cells are not material at their rest location) is vacant. Its
  label term is ``L = max_X phi_X`` over the enabled groups (X* the maximising group). Where ``L > 0`` the point
  is carried by the first labelled point q of X* within two lattice-tetrahedron steps (``STENCIL`` order) with
  ``g(q) > 0`` that is not a cell of an exposure body; then ``g = min(L, phi_pia)`` if q's label is a pial region,
  else ``L``, and ``f = min(stored phi_uncut of the vacant cell or +127, f(q))``. A point with ``L > 0`` and no
  carrier holds and owns nothing (``f = -127``, ``g = -1`` quantum); a point with ``L <= 0`` has ``g = L``.
* **Ownership.** A polytope whose best corner is vacant is owned by that corner's carrier, a retained sub-sample
  of a labelled cell (``f(p) > 0`` implies ``f(q) > 0``), so everything drawn is carvable; the carve front also
  lowers ``phi_uncut`` of vacant points in the swept solid (stored like labelled rows, not in the ledger).

The removal ledger stays on the sub-samples of labelled cells; the initial material of a labelled cell is its
points with ``g > 0`` (a definition change of v3 with this declaration, reported per site as trimmed and added
volume). The nets belong to the prepared patient assets: built on first use per process, keyed by the label
array's digest and the group's labels, never stored in state; the state carries only the declaration record.
"""
from __future__ import annotations

import math
from threading import RLock

import numpy as np

LAW = 'label-net-v1'
SCHEMA = 'resectionlab.label-boundary.v1'
GROUPS = ('brain', 'dura', 'bone', 'scalp')
DEFAULT_GROUPS = ('brain',)
THIN_BAND, THICK_BAND, THIN_RUN = .125, .5, 2
ITERATIONS = 256
# Taubin lambda|mu steps (non-shrinking; the uniform umbrella alone shrinks convex labels by up to half a voxel).
TAUBIN = (.5, -.51)
DISPLACED = ('held', 'supported', 'parked')
CARRIER_STEPS = 2
NO_CARRIER = -2   # L > 0 and no carrier: no material (f = -127, g = -1)
NOT_CARRIED = -1  # L <= 0
_SKEW = np.array([3.1e-7, 5.7e-7, 8.3e-7])
_lock = RLock()
_nets = {}
_MAX_NETS = 8


def _kuhn():
    """The 14 lattice neighbours along the edges of the six-tetrahedron split (shared diagonal 0-7) and 0."""
    unit = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1)]
    return [(0, 0, 0)] + unit + [tuple(-v for v in o) for o in unit]


def _stencil():
    """Offsets within CARRIER_STEPS tetrahedron edges, nearest first, then lexicographic (the carrier order)."""
    steps = {(0, 0, 0)}
    for _ in range(CARRIER_STEPS):
        steps = {tuple(a + b for a, b in zip(s, k)) for s in steps for k in _kuhn()}
    steps.discard((0, 0, 0))
    return np.asarray(sorted(steps, key=lambda o: (o[0] * o[0] + o[1] * o[1] + o[2] * o[2], o)), dtype=np.int64)


STENCIL = _stencil()


def validate(value):
    """The merged label boundary declaration (``labelBoundary`` of a revision 2 declaration)."""
    if (not isinstance(value, dict) or set(value) - {'law', 'groups'} or value.get('law') != LAW):
        raise ValueError(f'INVALID_REMOVAL_FIELD:labelBoundary requires law {LAW!r} and optional groups')
    groups = value.get('groups', list(DEFAULT_GROUPS))
    if (not isinstance(groups, list) or not groups or 'brain' not in groups or len(set(groups)) != len(groups)
            or set(groups) - set(GROUPS)):
        raise ValueError(f'INVALID_REMOVAL_FIELD:labelBoundary groups must include brain and lie in {GROUPS}')
    return {'law': LAW, 'groups': [g for g in GROUPS if g in groups]}


def record(value):
    """The state record of the declaration: law, groups, build rule and provenance."""
    return {'schema': SCHEMA, 'law': value['law'], 'groups': list(value['groups']),
            'band': {'thinVoxels': THIN_BAND, 'thickVoxels': THICK_BAND, 'thinRunVoxels': THIN_RUN},
            'relaxation': {'iterations': ITERATIONS, 'taubin': list(TAUBIN),
                           'rule': 'Taubin lambda|mu on the uniform umbrella, Jacobi, clamped to the band'},
            'carrierSteps': CARRIER_STEPS,
            'groupRule': ('brain: regions the registered pia clips and other labels; bone: material bone; '
                          'dura: CUSA kind dura; scalp: CUSA kind soft_tissue'),
            'displacedBodyStatuses': list(DISPLACED),
            'provenance': {'kind': 'model-estimate', 'description':
                           'Tissue boundary derived from segmentation labels (a constrained surface net of each class '
                           "group's labelled indicator); not a measured surface. The registered pial surface stays "
                           'drawn across the sulcus where no cut opened it.'}}


def declaration(engine):
    from . import surgical_removal_field as rf
    field = rf.state(engine)
    if field is None or field['revision'] != 2 or field['declaration'].get('materialBoundary') != 'pia-clipped-v3':
        return None
    return field['declaration'].get('labelBoundary')


def key(value):
    return None if value is None else (value['law'], tuple(value['groups']))


# --- class groups, bodies -------------------------------------------------------------

def group_table(engine):
    """Label -> group index into GROUPS (-1: unlabelled), cached per scene and CUSA profile.

    Brain: the regions the registered pia clips and every label not in another group; bone: material bone;
    dura: CUSA kind dura; scalp and galea: CUSA kind soft_tissue.
    """
    from . import surgical_cusa_v4 as cusa_v4
    p = cusa_v4.profile(engine)
    cached = engine.__dict__.get('_label_boundary_groups')
    if cached is not None and cached[0] is p and cached[1] is engine.scene:
        return cached[2]
    from . import surgical_pial_boundary as pial
    try:
        clipped = {int(r) for r in pial._surface(engine.scene).regions}
    except Exception:  # noqa: BLE001 - no registered pia: no region is brain by registration
        clipped = set()
    size = max([int(r['id']) for r in engine.scene.regions] + [0]) + 1
    table = np.full(size, -1, dtype=np.int64)
    for region in engine.scene.regions:
        kind = cusa_v4._region_kind(p, region)
        if int(region['id']) in clipped:
            group = 0  # a region the registered pia clips is brain, whatever its CUSA kind
        elif region['material'] == 'bone':
            group = 2
        elif kind == 'dura':
            group = 1
        elif kind == 'soft_tissue':
            group = 3
        else:
            group = 0
        table[int(region['id'])] = group
    engine.__dict__['_label_boundary_groups'] = (p, engine.scene, table)
    return table


def body_cells(engine):
    """Sorted cells of every declared exposure body (never carriers), or an empty array."""
    from .surgical_exposure_geometry import PROPERTY
    config = engine.scene.properties.get(PROPERTY)
    if not config:
        return np.empty(0, np.int64)
    cached = engine.__dict__.get('_label_boundary_bodies')
    if cached is not None and cached[0] is config:
        return cached[1]
    cells = np.unique(np.concatenate([np.asarray(b['cells'], dtype=np.int64) for b in config['bodies'].values()]))
    engine.__dict__['_label_boundary_bodies'] = (config, cells)
    return cells


def displaced_key(engine):
    """The names of the exposure bodies held displaced (their cells are vacant), as a tuple."""
    from .surgical_exposure_geometry import PROPERTY
    held = engine.state.get(PROPERTY)
    if not held or PROPERTY not in engine.scene.properties:
        return ()
    return tuple(name for name in sorted(held['bodies']) if held['bodies'][name]['status'] in DISPLACED)


def displaced_cells(engine):
    """Sorted cells of the displaced bodies."""
    from .surgical_exposure_geometry import PROPERTY
    names = displaced_key(engine)
    if not names:
        return np.empty(0, np.int64)
    config = engine.scene.properties[PROPERTY]
    cached = engine.__dict__.get('_label_boundary_displaced')
    if cached is not None and cached[0] is config and cached[1] == names:
        return cached[2]
    cells = np.unique(np.concatenate([np.asarray(config['bodies'][n]['cells'], dtype=np.int64) for n in names]))
    engine.__dict__['_label_boundary_displaced'] = (config, names, cells)
    return cells


# --- the constrained surface net ------------------------------------------------------

def _thin(ind):
    """Cells in a same-label run of at most THIN_RUN voxels along some axis (edge padding beyond the grid)."""
    pad = np.pad(ind, 2, mode='edge')
    S = np.asarray(ind.shape)
    core = tuple(slice(2, 2 + s) for s in S)
    out = np.zeros(ind.shape, bool)
    for a in range(3):
        def at(k):
            sl = list(core)
            sl[a] = slice(2 + k, 2 + k + S[a])
            return pad[tuple(sl)]
        x = at(0)
        m1, p1, m2, p2 = at(-1) == x, at(1) == x, at(-2) == x, at(2) == x
        out |= (~m1 & ~p1) | (p1 & ~m1 & ~p2) | (m1 & ~p1 & ~m2)
    return out


class LabelNet:
    """The constrained surface net of one labelled indicator (module docstring) and the signed distance to it."""

    def __init__(self, indicator):
        from scipy.spatial import cKDTree
        indicator = np.asarray(indicator, bool)
        ind = np.pad(indicator, 1, mode='edge')
        self.shape = np.asarray(indicator.shape)
        S = np.asarray(ind.shape)
        corners = [ind[i:S[0] - 1 + i, j:S[1] - 1 + j, k:S[2] - 1 + k] for i in (0, 1) for j in (0, 1) for k in (0, 1)]
        active = np.logical_or.reduce(corners) & ~np.logical_and.reduce(corners)
        del corners
        cubes = np.argwhere(active)
        index = np.full(active.shape, -1, dtype=np.int64)
        index[tuple(cubes.T)] = np.arange(len(cubes))
        quads = []
        for a in range(3):
            b, c = (a + 1) % 3, (a + 2) % 3
            e = np.zeros(3, int)
            e[a] = 1
            lo = ind[:S[0] - e[0], :S[1] - e[1], :S[2] - e[2]]
            hi = ind[e[0]:, e[1]:, e[2]:]
            x = np.argwhere(lo != hi)
            x = x[(x[:, b] >= 1) & (x[:, b] <= S[b] - 2) & (x[:, c] >= 1) & (x[:, c] <= S[c] - 2)]
            if not len(x):
                continue
            ring = []
            for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                d = x.copy()
                d[:, b] += u - 1
                d[:, c] += v - 1
                ring.append(index[tuple(d.T)])
            ring = np.stack(ring, 1)
            tissue_below = lo[tuple(x.T)]  # outward (tissue to gap) is +e_a, the ring's own orientation
            ring[~tissue_below] = ring[~tissue_below][:, ::-1]
            quads.append(ring)
        quads = np.concatenate(quads) if quads else np.empty((0, 4), np.int64)
        edges = np.concatenate([quads[:, [0, 1]], quads[:, [1, 2]], quads[:, [2, 3]], quads[:, [3, 0]]])
        edges = np.unique(np.sort(edges, axis=1), axis=0)
        rows = np.concatenate([edges[:, 0], edges[:, 1]])
        cols = np.concatenate([edges[:, 1], edges[:, 0]])
        order = np.lexsort((cols, rows))
        rows, cols = rows[order], cols[order]
        degree = np.maximum(np.bincount(rows, minlength=len(cubes)).astype(float), 1.)[:, None]
        thin = _thin(ind)
        near = np.logical_or.reduce([thin[i:S[0] - 1 + i, j:S[1] - 1 + j, k:S[2] - 1 + k]
                                     for i in (0, 1) for j in (0, 1) for k in (0, 1)])
        width = np.where(near[tuple(cubes.T)], THIN_BAND, THICK_BAND)[:, None]
        low, high = cubes + (.5 - width), cubes + (.5 + width)
        v = cubes + .5
        v = _relax(v, rows, cols, degree, low, high)
        self.vertices = v - 1.  # voxel index coordinates of the unpadded grid
        d02 = np.sum((v[quads[:, 0]] - v[quads[:, 2]]) ** 2, 1)
        d13 = np.sum((v[quads[:, 1]] - v[quads[:, 3]]) ** 2, 1)
        split = d13 < d02
        t1 = np.where(split[:, None], quads[:, [0, 1, 3]], quads[:, [0, 1, 2]])
        t2 = np.where(split[:, None], quads[:, [1, 2, 3]], quads[:, [0, 2, 3]])
        self.faces = np.concatenate([t1, t2])
        tri = self.vertices[self.faces]
        self.centroids = tri.mean(1)
        self.radius = float(np.sqrt(np.max(np.sum((tri - self.centroids[:, None]) ** 2, -1)))) if len(tri) else 0.
        self.tree = cKDTree(self.centroids) if len(tri) else None
        self.indicator = indicator

    def nbytes(self):
        return int(self.vertices.nbytes + self.faces.nbytes + self.centroids.nbytes + self.indicator.nbytes
                   + len(self.centroids) * 48)

    def values(self, cells, offsets, affine, clamp, quantum):
        """Quantised phi (k, len(offsets)) int8 at index coordinates ``cell + offsets`` (sign: module docstring)."""
        from .surgical_material_boundary import _closest_points
        cells = np.asarray(cells, dtype=np.int64)
        ijk = np.column_stack(np.unravel_index(cells, tuple(self.shape))).astype(float)
        inside = self.indicator.ravel()[cells]
        out = (np.where(inside, 127, -127).astype(np.int8)[:, None] * np.ones((1, len(offsets)), np.int8))
        if self.tree is None or not len(cells):
            return out
        M = np.asarray(affine, float)[:3, :3]
        reach = (float(np.max(np.abs(offsets))) * math.sqrt(3.) + clamp / float(np.min(np.linalg.svd(M, compute_uv=False)))
                 + self.radius + 1e-9)
        for row, (centre, near) in enumerate(zip(ijk, self.tree.query_ball_point(ijk, reach))):
            if not near:
                continue
            near = np.asarray(sorted(near), dtype=np.int64)
            tri = self.vertices[self.faces[near]]
            p = centre + offsets
            odd = _crossings(p, centre + _SKEW, tri) % 2 == 1
            sign = np.where(odd != bool(inside[row]), 1., -1.)
            p_mm = p @ M.T
            closest = _closest_points(p_mm, tri @ M.T)
            d = np.sqrt(np.min(np.sum((p_mm[:, None] - closest) ** 2, -1), 1))
            # No zero on a lattice point: |phi| is at least one quantum, on the side the parity gives (symmetric in
            # tissue and gap), so no drawn sheet has zero thickness.
            magnitude = np.clip(np.rint(np.minimum(d, clamp) / quantum), 1, 127)
            out[row] = (magnitude * sign).astype(np.int8)
        return out


def _relax(v, rows, cols, degree, low, high):
    """ITERATIONS Jacobi steps of Taubin's lambda|mu smoothing on the uniform umbrella, each clamped to the band."""
    lam, mu = TAUBIN
    for step in range(ITERATIONS):
        total = np.zeros_like(v)
        np.add.at(total, rows, v[cols])
        v = np.minimum(np.maximum(v + (lam if step % 2 == 0 else mu) * (total / degree - v), low), high)
    return v


def _crossings(p, q, tri):
    """Number of triangles each segment p_i -> q crosses (Moller-Trumbore, open in t)."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    e1, e2 = b - a, c - a
    d = q[None, :] - p
    h = np.cross(d[:, None, :], e2[None])
    det = np.sum(e1[None] * h, -1)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1. / np.where(ok, det, 1.), 0.)
    s = p[:, None, :] - a[None]
    u = np.sum(s * h, -1) * inv
    qv = np.cross(s, e1[None])
    v = np.sum(d[:, None, :] * qv, -1) * inv
    t = np.sum(e2[None] * qv, -1) * inv
    return (ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0) & (t < 1)).sum(1)


def net(engine, group):
    """The scene's net of one class group (prepared asset: keyed by the label digest and the group's labels)."""
    from .core import array_digest
    labels = engine.scene.labels
    table = group_table(engine)
    members = np.flatnonzero(table == GROUPS.index(group))
    cached = engine.scene.__dict__.get('_label_net_digest')
    if cached is None or cached[0] is not labels:
        cached = (labels, array_digest(labels))
        engine.scene.__dict__['_label_net_digest'] = cached
    k = (cached[1], LAW, group, tuple(members.tolist()))
    with _lock:
        built = _nets.get(k)
        if built is None:
            built = _nets[k] = LabelNet(np.isin(labels, members))
            while len(_nets) > _MAX_NETS:
                _nets.pop(next(iter(_nets)))
    return built


def nets_built():
    """Build cost bookkeeping for reports: (vertices, triangles, bytes) of the held nets."""
    return [(len(n.vertices), len(n.faces), n.nbytes()) for n in _nets.values()]
