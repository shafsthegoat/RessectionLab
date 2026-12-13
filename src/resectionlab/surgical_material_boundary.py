"""Opt-in pia-clipped material boundary (removal field revision 2, ``materialBoundary: 'pia-clipped-v1'``).

What it answers: where solid tissue is, at sub-sample precision, as ONE field
from which collision, removal, ownership and the drawn wall derive.

* Material = (labels of the registered pial regions) inside the REST registered
  pia. Each sub-sample carries ``phi = min(phi_uncut, phi_pia)`` (mm, positive
  = material): ``phi_uncut`` is +h/2 for retained and -h/2 for carved
  sub-samples; ``phi_pia`` is the signed distance of the sub-sample centre to
  the rest pia, clamped to +-h/2 and quantised to int8 steps of (h/2)/127.
  A sub-sample is material exactly when ``phi > 0``.
* The initial masks are derived deterministically from the scene's embedded
  pial arrays (sourcePialBoundaryV1) and labels, lazily per cell and cached per
  scene. They are not stored in state; the state records the law, the pial
  digests and the grid digest that fix them, and (as today) the masks of edited
  cells only. A cell crossed by the pia starts PARTIAL; a pial-region cell wholly
  outside the pia has no material (``exterior``) and is never in ``removed``.
* Vessel, membrane and every non-pial label are not clipped. A sub-sample whose
  nearest pial triangle is untrusted (open, inconsistent or branched surface) is
  not clipped either (``unknown``).
* Collision: a material sub-sample is a ball of radius ``phi`` about its centre.
  Untouched cells that the pia does not cross keep their raster cell box.

Limits: clipping is evaluated where the pia passes within one cell of a cell;
a labelled cell farther than that outside the pia keeps its label (reported by
``ledger``). Sign uses the area-weighted normal of the nearest triangles.

``materialBoundary: 'pia-clipped-v2'`` (opt-in, v1 unchanged) replaces the
binary ``phi_uncut`` by a quantised signed distance (int8, clamp +-2h and
quantum 2h/127 for both ``phi_uncut`` and ``phi_pia`` under v2) from each
sub-sample centre to the analytic carved
solids of the flat tip (``r <= Ro``, ``z <= D``: the tool body and the zone
ahead of its face, with ``D`` the depth the stroke's budget reached), combined
over strokes by min. Retained bits stay authoritative and equal
``(phi_uncut > 0) & (phi_pia > 0)`` for every sub-sample (checked by
``check_conservation``). Both fields are interpolated linearly on the fixed
six-tetrahedron split of each sub-sample lattice cube; inside a tetrahedron
material is ``{phi_uncut_lin > 0} & {phi_pia_lin > 0}``, a convex polytope.
The cut wall ``{phi_uncut_lin = 0, phi_pia_lin > 0}`` and the pial collision
surface ``{phi_pia_lin = 0, phi_uncut_lin > 0}`` are extracted by marching
tetrahedra (``material_surfaces``).
"""
from __future__ import annotations

import base64
from bisect import bisect_left
from collections import deque
import hashlib
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from itertools import islice
import math
from weakref import ref

import numpy as np

from . import reference_paths
from . import surgical_label_boundary as label_boundary
from . import surgical_removal_field as rf
from .surgical_material_native import FIELD_KERNELS, MaterialField

LAW = 'pia-clipped-v1'
LAW_2 = 'pia-clipped-v2'
LAW_3 = 'pia-clipped-v3'
LAWS = (LAW, LAW_2, LAW_3)
# Laws that record the carve front phi_uncut (v3 records it like v2, for the annular tube's swept region).
FRONT_LAWS = (LAW_2, LAW_3)
RECORD_SCHEMA = 'resectionlab.material-boundary.v1'
VIEW_SCHEMA = 'resectionlab.material-boundary-view.v1'
VIEW_SCHEMA_2 = 'resectionlab.material-boundary-view.v2'
VIEW_SCHEMA_3 = 'resectionlab.material-boundary-view.v3'
# Field state key (v2): packed int8 phi_uncut of sub-samples near a carve front, per source cell.
UNCUT = 'uncutDistance'
FULL, CLIPPED, EXTERIOR, UNKNOWN, FAR, NONPIAL_CROSSED = 0, 1, 2, 3, 4, 5
# unknown: a pial-region cell whose nearest pia is untrusted (kept whole);
# nonpial-crossed: a labelled cell of another region crossed by the pia (never clipped).
STATUS_NAMES = ('full', 'clipped', 'exterior', 'unknown', 'far', 'nonpial-crossed')
_NEAREST_CENTROIDS = 16
# RESECTIONLAB_REFERENCE_PATHS name: test each refined source's distances separately (the reference).
CONTACT_BATCH = 'material-contact-batch'

_tables = {}


def enabled(engine):
    return rf.material_boundary(engine) in LAWS


def front_law(engine):
    """True under ``pia-clipped-v2`` and ``-v3`` (signed-distance carve front)."""
    return rf.material_boundary(engine) in FRONT_LAWS


def polytope_law(engine):
    """True under ``pia-clipped-v3``: contact against the drawn zero set (``polytopes``)."""
    return rf.material_boundary(engine) == LAW_3


def _front_field(field):
    return field['revision'] == rf.REVISION_2 and field['declaration'].get('materialBoundary') in FRONT_LAWS


def _uncut_words(values):
    """Pack int8 values (n^3, multiple of 4) into little-endian uint32 words as built-in ints."""
    return [int(v) for v in np.ascontiguousarray(values, dtype=np.int8).view('<u4').tolist()]


def uncut_values(field, sources, count):
    """phi_uncut (k, n^3) int8 of source cells: stored values, else +127 (no front within h/2)."""
    if type(field) is MaterialField and not reference_paths.use_reference(FIELD_KERNELS):
        return field.store.gather(np.ascontiguousarray(sources, dtype=np.int64), False, True)[2]
    values = np.full((len(sources), count), 127, dtype=np.int8)
    stored = field.get(UNCUT)
    if stored:
        for row, source in enumerate(sources):
            words = stored.get(str(int(source)))
            if words is not None:
                values[row] = np.asarray(words, dtype='<u4').view(np.int8)
    return values


def require_supported(engine):
    from . import surgical_pial_boundary as pial
    if pial.PROPERTY not in engine.state or pial.PROPERTY not in engine.scene.properties:
        raise ValueError('MATERIAL_BOUNDARY_REQUIRES_REGISTERED_PIA: sourcePialBoundaryV1 is not declared')
    pial._surface(engine.scene)


def initial_record(engine, declaration):
    """The small state record that fixes the initial material (no masks)."""
    from . import surgical_pial_boundary as pial
    held = engine.state[pial.PROPERTY]
    label = declaration.get('labelBoundary')
    table = _table(engine, declaration['subSamplesPerAxis'], declaration['materialBoundary'], label)
    result = {'schema': RECORD_SCHEMA, 'law': declaration['materialBoundary'], 'pialDigests': dict(held['digests']),
              'workingGridDigest': held['workingGridDigest'], 'clippedRegions': list(held['regions']),
              'pialDistanceQuantumMm': table.quantum, 'orientation': table.orientation}
    if label is not None:
        result['labelBoundary'] = label_boundary.record(label)
    return result


class _Table:
    """Per-scene initial masks and quantised pial distances, computed lazily per cell."""

    def __init__(self, scene, n, law=LAW):
        from . import surgical_pial_boundary as pial
        self.scene, self.n, self.count = scene, n, n ** 3
        self.surface = pial._surface(scene)
        spacing = np.asarray(scene.spacing, dtype=float)
        self.h = float(spacing.max()) / n
        # Clamp of both int8 distances: v1 +-h/2; v2 +-2h, so every node of a
        # tetrahedron the zero set crosses (edges up to sqrt(3) h) is unclamped
        # and a plane is reproduced exactly up to the quantum.
        self.clamp = 2. * self.h if law == LAW_2 else self.h / 2.
        self.quantum = self.clamp / 127.
        self.regions = np.asarray(sorted(self.surface.regions), dtype=np.int64)
        self.affine = np.asarray(scene.affine, dtype=float)
        axis = (np.arange(n, dtype=float) + .5) / n - .5
        self.offsets = np.stack(np.meshgrid(axis, axis, axis, indexing='ij'), -1).reshape(-1, 3)
        self.half_diagonal = .5 * float(np.linalg.norm(scene.affine[:3, :3] @ np.ones(3)))
        rest = self.surface.rest
        faces = self.surface.faces.astype(np.int64)
        self.triangles = rest[faces]
        normals = np.cross(self.triangles[:, 1] - self.triangles[:, 0], self.triangles[:, 2] - self.triangles[:, 0])
        volume = float(np.sum(np.einsum('ij,ij->i', self.triangles[:, 0], normals))) / 6.
        # Outward normals when the closed surface encloses positive volume.
        self.orientation = 1 if volume >= 0. else -1
        self.normals = normals * self.orientation
        self.cells = {}

    def prepare(self, cells):
        """Fill missing scene-bound rows without materializing a read of the table."""
        missing = [c for c in cells if c not in self.cells]
        if missing:
            self._compute(missing)

    def status(self, cells):
        """The initial status of each source cell (``info``'s first array, without the masks)."""
        cells = [int(c) for c in cells]
        _Table.prepare(self, cells)
        entries = self.cells
        return [entries[c][0] for c in cells]

    def info(self, cells):
        """(status, mask (k, n^3) bool, quantised distance (k, n^3) int8) for source cells."""
        cells = [int(c) for c in cells]
        _Table.prepare(self, cells)
        status = np.asarray([self.cells[c][0] for c in cells], dtype=np.int64)
        masks = np.ones((len(cells), self.count), dtype=bool)
        values = np.full((len(cells), self.count), 127, dtype=np.int8)
        for row, cell in enumerate(cells):
            entry = self.cells[cell]
            if entry[1] is not None:
                values[row] = entry[1]
                masks[row] = entry[1] > 0
        return status, masks, values

    def _compute(self, cells):
        labels = self.scene.labels.ravel()
        index = np.column_stack(np.unravel_index(np.asarray(cells, dtype=np.int64), self.scene.shape)).astype(float)
        centres = index @ self.affine[:3, :3].T + self.affine[:3, 3]
        tree, extent = self.surface.tree, self.surface.extent
        limit = self.half_diagonal + max(self.h, self.clamp)
        for cell, label, centre, ijk in zip(cells, labels[cells].tolist(), centres, index):
            if not label or not np.isin(label, self.regions):
                # Non-pial labels are never clipped; record whether the pia crosses them.
                near = tree.query_ball_point(centre, limit + extent)
                crossing = False
                if near:
                    distance, _, _, _ = _nearest(np.asarray([centre]), self.triangles[near], self.normals[near])
                    crossing = bool(distance[0] <= self.half_diagonal)
                self.cells[cell] = (NONPIAL_CROSSED if crossing and label else FULL, None)
                continue
            near = set(tree.query_ball_point(centre, limit + extent))
            _, nearest = tree.query(centre, k=min(_NEAREST_CENTROIDS, tree.n))
            near.update(np.atleast_1d(nearest).tolist())
            candidates = np.asarray(sorted(near), dtype=np.int64)
            distance, signed, trusted, _ = _nearest(np.asarray([centre]), self.triangles[candidates],
                                                    self.normals[candidates], self.surface.trusted[candidates])
            if distance[0] > limit:
                if not trusted[0]:
                    self.cells[cell] = (UNKNOWN, None)
                elif signed[0] < 0:
                    self.cells[cell] = (EXTERIOR, np.full(self.count, -127, dtype=np.int8))
                else:
                    self.cells[cell] = (FAR, None)
                continue
            points = (ijk + self.offsets) @ self.affine[:3, :3].T + self.affine[:3, 3]
            _, signed, trusted, _ = _nearest(points, self.triangles[candidates], self.normals[candidates],
                                             self.surface.trusted[candidates])
            clamped = np.clip(signed, -self.clamp, self.clamp)
            values = np.clip(np.rint(clamped / self.quantum), -127, 127).astype(np.int8)
            # Untrusted pia offers no inside/outside witness: keep that material.
            values[~trusted] = np.maximum(values[~trusted], 1)
            if not np.any(values <= 0) and np.all(values == 127):
                self.cells[cell] = (FULL if trusted.all() else UNKNOWN, None)
            elif not np.any(values > 0):
                self.cells[cell] = (EXTERIOR, values)
            else:
                self.cells[cell] = (CLIPPED if trusted.all() else UNKNOWN, values)


class _LabelTable(_Table):
    """``_Table`` of pia-clipped-v3 with the label boundary folded in (surgical_label_boundary).

    ``info`` and ``status`` of a labelled cell of an enabled class group give ``min(phi_pia, phi_X)`` (+127 where
    the pia does not clip) and its sign as the initial material; ``vacant`` gives the rows of vacant cells. Both
    are static per scene and computed lazily per cell.
    """

    def __init__(self, engine, n, law, label):
        super().__init__(engine.scene, n, law)
        self.label = label
        self.groups = [label_boundary.GROUPS.index(g) for g in label['groups']]
        self.group_of = label_boundary.group_table(engine)
        self.nets = {g: label_boundary.net(engine, label_boundary.GROUPS[g]) for g in self.groups}
        self.bodies = label_boundary.body_cells(engine)
        self.folded = {}   # cell -> (status, values int8)
        self.vacant_rows = {}  # cell -> None (not skin) or (g int8, carrier int8)
        self.geometric = {}  # cell -> geometric phi_pia int8 of a vacant cell

    def _group(self, cells):
        labels = self.scene.labels.ravel()[np.asarray(cells, dtype=np.int64)]
        table = self.group_of
        return np.where((labels > 0) & (labels < len(table)), table[np.minimum(labels, len(table) - 1)], -1)

    def _phi(self, group, cells):
        return self.nets[group].values(cells, self.offsets, self.affine, self.clamp, self.quantum)

    def _fold(self, cells):
        status, _, values = super().info(cells)
        groups = self._group(cells)
        values = values.copy()
        status = np.asarray(status, dtype=np.int64).copy()
        for group in self.groups:
            rows = np.flatnonzero(groups == group)
            if not len(rows):
                continue
            values[rows] = np.minimum(values[rows], self._phi(group, [cells[r] for r in rows]))
            for r in rows.tolist():
                if not np.any(values[r] > 0):
                    status[r] = EXTERIOR
                elif np.any(values[r] <= 0):
                    status[r] = CLIPPED
        for c, st, v in zip(cells, status.tolist(), values):
            self.folded[c] = (st, v)

    def prepare(self, cells):
        missing = [c for c in cells if c not in self.folded]
        if missing:
            self._fold(missing)

    def status(self, cells):
        cells = [int(c) for c in cells]
        self.prepare(cells)
        return [self.folded[c][0] for c in cells]

    def info(self, cells):
        cells = [int(c) for c in cells]
        self.prepare(cells)
        values = np.asarray([self.folded[c][1] for c in cells], dtype=np.int8).reshape(len(cells), self.count)
        status = np.asarray([self.folded[c][0] for c in cells], dtype=np.int64)
        return status, values > 0, values

    def _pia_points(self, cell):
        """phi_pia (int8, n^3) at the points of any cell, by the pial-cell rule (untrusted keeps material)."""
        held = self.geometric.get(cell)
        if held is not None:
            return held
        ijk = np.asarray(np.unravel_index(cell, self.scene.shape), dtype=float)
        centre = ijk @ self.affine[:3, :3].T + self.affine[:3, 3]
        tree, extent = self.surface.tree, self.surface.extent
        limit = self.half_diagonal + max(self.h, self.clamp)
        near = set(tree.query_ball_point(centre, limit + extent))
        _, nearest = tree.query(centre, k=min(_NEAREST_CENTROIDS, tree.n))
        near.update(np.atleast_1d(nearest).tolist())
        candidates = np.asarray(sorted(near), dtype=np.int64)
        points = (ijk + self.offsets) @ self.affine[:3, :3].T + self.affine[:3, 3]
        _, signed, trusted, _ = _nearest(points, self.triangles[candidates], self.normals[candidates],
                                         self.surface.trusted[candidates])
        values = np.clip(np.rint(np.clip(signed, -self.clamp, self.clamp) / self.quantum), -127, 127).astype(np.int8)
        values[~trusted] = np.maximum(values[~trusted], 1)
        self.geometric[cell] = values
        return values

    def vacant(self, cells):
        """Per cell None (no label term above -127: not skin) or (g int8 (n^3), carrier int8 (n^3)).

        The carrier is an index into ``surgical_label_boundary.STENCIL`` (the first labelled point of the
        maximising group within two tetrahedron steps with g > 0, not an exposure body cell), NOT_CARRIED where
        the label term is <= 0 and NO_CARRIER where it is positive without a carrier.
        """
        cells = [int(c) for c in cells]
        missing = [c for c in cells if c not in self.vacant_rows]
        if missing:
            self._vacant(missing)
        return [self.vacant_rows[c] for c in cells]

    def _vacant(self, cells):
        n = self.n
        shape = np.asarray(self.scene.shape)
        labels = self.scene.labels.ravel()
        terms = np.stack([self._phi(g, cells) for g in self.groups]).astype(np.int16)  # (G, k, n^3)
        best = np.argmax(terms, axis=0)
        term = np.max(terms, axis=0)
        star = np.asarray(self.groups, dtype=np.int64)[best]
        local = np.column_stack(np.unravel_index(np.arange(self.count), (n, n, n)))
        span = np.arange(-1, 2)
        around = np.stack(np.meshgrid(span, span, span, indexing='ij'), -1).reshape(-1, 3)
        stencil = label_boundary.STENCIL
        for row, cell in enumerate(cells):
            if not np.any(term[row] > -127):
                self.vacant_rows[cell] = None
                continue
            ijk = np.asarray(np.unravel_index(cell, self.scene.shape), dtype=np.int64)
            block_g = np.full((3 * n,) * 3, -128, dtype=np.int16)
            block_group = np.full((3 * n,) * 3, -1, dtype=np.int64)
            block_pial = np.zeros((3 * n,) * 3, bool)
            neighbours = ijk + around
            inside = np.all((neighbours >= 0) & (neighbours < shape), axis=1)
            ids = np.ravel_multi_index(neighbours[inside].T, self.scene.shape)
            offsets = around[inside] + 1
            eligible = (labels[ids] > 0) & ~np.isin(ids, self.bodies)
            if eligible.any():
                _, _, values = self.info(ids[eligible].tolist())
                groups = self._group(ids[eligible])
                pial = np.isin(labels[ids[eligible]], self.regions)
                for (oi, oj, ok), v, grp, pl in zip(offsets[eligible], values, groups, pial):
                    sl = (slice(oi * n, oi * n + n), slice(oj * n, oj * n + n), slice(ok * n, ok * n + n))
                    block_g[sl] = v.reshape(n, n, n)
                    block_group[sl] = grp
                    block_pial[sl] = pl
            carrier = np.full(self.count, label_boundary.NOT_CARRIED, dtype=np.int8)
            g = term[row].copy()
            positive = np.flatnonzero(term[row] > 0)
            if len(positive):
                p = local[positive] + n                                     # (m, 3) in the block
                q = p[:, None, :] + stencil[None]                           # (m, S, 3)
                ok = (block_g[q[..., 0], q[..., 1], q[..., 2]] > 0) & (
                    block_group[q[..., 0], q[..., 1], q[..., 2]] == star[row, positive][:, None])
                found = ok.any(axis=1)
                first = np.argmax(ok, axis=1)
                carrier[positive] = np.where(found, first, label_boundary.NO_CARRIER).astype(np.int8)
                # Without a carrier the point holds nothing and owns nothing: g = -1 quantum (as well as f = -127),
                # so no tetrahedron draws a sliver whose best corner is an uncarvable vacant point.
                g[positive[~found]] = -1
                chosen = q[np.arange(len(positive)), first]
                pial = found & block_pial[chosen[:, 0], chosen[:, 1], chosen[:, 2]]
                if pial.any():
                    pia = self._pia_points(cell).astype(np.int16)
                    g[positive[pial]] = np.minimum(g[positive[pial]], pia[positive[pial]])
            self.vacant_rows[cell] = (g.astype(np.int8), carrier)


def _nearest(points, triangles, normals, trusted=None):
    """Unsigned distance, signed distance (positive inside), trust and nearest index for each point."""
    closest = _closest_points(points, triangles)  # (m, k, 3)
    difference = points[:, None, :] - closest
    distances = np.sqrt(np.sum(difference * difference, axis=2))
    nearest = np.argmin(distances, axis=1)
    best = distances[np.arange(len(points)), nearest]
    ties = distances <= best[:, None] + 1e-7
    direction = np.einsum('mk,kj->mj', ties.astype(float), normals)
    outward = np.einsum('mj,mj->m', difference[np.arange(len(points)), nearest], direction)
    signed = np.where(outward > 0., -best, best)
    if trusted is None:
        ok = np.ones(len(points), bool)
    else:
        # Trust needs every triangle within 0.02 mm of the nearest to be trusted.
        ok = ~np.any((distances <= best[:, None] + .02) & ~trusted[None, :], axis=1)
    return best, signed, ok, nearest


@lru_cache(maxsize=1)
def _pial_closest_qualified(kernel):
    rng = np.random.default_rng(20261212)
    for count in (1, 8, 64, 512):
        points = rng.normal(size=(count, 3))
        triangles = rng.normal(size=(73, 3, 3))
        triangles[:5, 2] = triangles[:5, 1]
        triangles[5] = -0.
        points[0] = [0., -0., 0.]
        expected = _closest_points_reference(points, triangles)
        actual = kernel(points, triangles)
        if actual is None or actual.tobytes() != expected.tobytes():
            return False
    return True


def _closest_points(p, triangles):
    from . import surgical_world_state as world
    from .surgical_material_native import note_field_fallback

    kernel = world.pial_closest_points_kernel()
    if kernel is None:
        reason = ('reference' if any(reference_paths.use_reference(name)
                                    for name in ('pial-closest-points', world.NATIVE, world.RESIDENT, 'fields'))
                  else 'unavailable')
    elif type(p) is not np.ndarray or type(triangles) is not np.ndarray:
        reason = 'array-type'
    elif not _pial_closest_qualified(kernel):
        reason = 'arithmetic'
    else:
        result = kernel(p, triangles)
        if result is not None:
            return result
        reason = 'shape-or-values'
    note_field_fallback('pial-closest-' + reason)
    return _closest_points_reference(p, triangles)


def _closest_points_reference(p, triangles):
    """Closest points on each triangle for each point (Ericson), shape (m, k, 3)."""
    a, b, c = (triangles[None, :, i, :] for i in range(3))
    p = p[:, None, :]
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = np.sum(ab * ap, -1), np.sum(ac * ap, -1)
    bp = p - b
    d3, d4 = np.sum(ab * bp, -1), np.sum(ac * bp, -1)
    cp = p - c
    d5, d6 = np.sum(ab * cp, -1), np.sum(ac * cp, -1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    shape = np.broadcast_shapes(a.shape, p.shape)
    result = np.empty(shape)
    done = np.zeros(shape[:2], bool)

    def put(mask, value):
        nonlocal done
        mask = mask & ~done
        if mask.any():
            result[mask] = np.broadcast_to(value, shape)[mask]
            done |= mask
    put((d1 <= 0) & (d2 <= 0), a)
    put((d3 >= 0) & (d4 <= d3), b)
    with np.errstate(divide='ignore', invalid='ignore'):
        v = np.where(d1 - d3 != 0, d1 / (d1 - d3), 0.)
        put((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + v[..., None] * ab)
        put((d6 >= 0) & (d5 <= d6), c)
        w = np.where(d2 - d6 != 0, d2 / (d2 - d6), 0.)
        put((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + w[..., None] * ac)
        w2 = np.where((d4 - d3) + (d5 - d6) != 0, (d4 - d3) / ((d4 - d3) + (d5 - d6)), 0.)
        put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), b + w2[..., None] * (c - b))
        denominator = va + vb + vc
        safe = np.where(denominator != 0, denominator, 1.)
        v2, w3 = vb / safe, vc / safe
        put(np.ones(shape[:2], bool), a + ab * v2[..., None] + ac * w3[..., None])
    return result


def _table(engine, n, law=None, label=False):
    """The per-scene table of the law (v3 shares the v2 table) and, under v3, of the declared label boundary.

    ``label``: the merged ``labelBoundary`` declaration, or False to read it from the engine's field.
    """
    if law is None:
        law = rf.material_boundary(engine)
    if label is False:
        label = label_boundary.declaration(engine) if law == LAW_3 else None
    # v3 shares the v2 table (clamp +-2h): the same quantised pial distance.
    law = LAW_2 if law in FRONT_LAWS else LAW
    key = (engine.scene.identity, n, law, label_boundary.key(label))
    table = _tables.get(key)
    if table is None or table.scene is not engine.scene:
        table = _tables[key] = (_LabelTable(engine, n, law, label) if label is not None
                                else _Table(engine.scene, n, law))
        if len(_tables) > 4:
            _tables.pop(next(iter(_tables)))
    return table


def table(engine):
    return _table(engine, rf.state(engine)['declaration']['subSamplesPerAxis'])


# --- consumers of the removal field ------------------------------------------------

def current_masks_and_radii(engine, field, frame, sources):
    """Current material masks (k, n^3) and contact-ball radii (mm) of source cells.

    Without the material boundary: the removal field's masks and h/2.
    """
    front = _front_field(field)
    fused = type(field) is MaterialField and not reference_paths.use_reference(FIELD_KERNELS)
    if fused:
        masks, edited, uncut = field.store.gather(np.ascontiguousarray(sources, dtype=np.int64), True, front)
    else:
        masks = rf._masks(frame, field['cells'], sources)
    h = float(np.max(frame.spacing)) / frame.n
    rho = np.full(masks.shape, h / 2.)
    if field['revision'] != rf.REVISION_2 or field['declaration'].get('materialBoundary') not in LAWS:
        return masks, rho
    tab = _table(engine, frame.n)
    _, initial, values = tab.info(sources)
    if not fused:
        edited = np.asarray([str(s) in field['cells'] for s in sources], dtype=bool)
    masks = np.where(edited[:, None], masks & initial, initial)
    if front:
        if not fused:
            uncut = uncut_values(field, sources, frame.count)
        values = np.minimum(values, uncut)
    rho = np.minimum(rho, np.maximum(values.astype(float), 0.) * tab.quantum)
    return masks, rho


def record_front(engine, sweep, rows, columns, reached):
    """v2: lower phi_uncut to the signed distance of the carved solid of one substep (see module doc).

    ``sweep.front`` (from surgical_cusa_flat_tip.plan) holds the axial and
    radial coordinates of every sub-sample of the gathered rows; ``rows`` and
    ``columns`` are the sub-samples carve took; ``reached`` is the front depth
    D. Taken sub-samples end at or below 0, retained material at or above one
    quantum, so the retained bits equal ``phi_uncut > 0`` on material.
    """
    front = sweep.front
    field = rf.state(engine)
    tab = _table(engine, field['declaration']['subSamplesPerAxis'])
    clamp, q = tab.clamp, tab.quantum
    z, r, unique = front['z'], front['r'], front['unique']
    if 'innerRadius' in front:
        # v3: the open tube's swept fragmentation region, the aperture r <= Ri to the
        # suction draw and the rim r <= Ro to the stroke, both capped at the reached depth.
        parts = ((front['innerRadius'], min(front['depth'], reached)), (front['radius'], min(front['rimDepth'], reached)))
    else:
        parts = ((front['radius'], reached),)
    distance = None
    for radius, top in parts:
        outside = np.sqrt(np.maximum(r - radius, 0.) ** 2 + np.maximum(z - top, 0.) ** 2)
        inside = np.minimum(np.maximum(r - radius, z - top), 0.)
        distance = outside + inside if distance is None else np.minimum(distance, outside + inside)
    signed = np.full((len(sweep.sources), z.shape[1]), np.inf)
    np.minimum.at(signed, unique, distance)
    value = np.clip(np.rint(np.clip(signed, -clamp, clamp) / q), -127, 127).astype(np.int16)
    taken = np.zeros(value.shape, bool)
    taken[rows, columns] = True
    material = sweep.masks | taken  # material before this carve (carve cleared the taken bits)
    # v3 takes drawn material outside the swept solid too (the residual pass): a taken sub-sample ends at
    # or below -1 quantum there, so no zero value sits on a lattice point (a degenerate drawn vertex).
    floor = -1 if 'innerRadius' in front else 0
    value = np.where(taken, np.minimum(value, floor), np.where(material, np.maximum(value, 1), value))
    # Rows of owners the tip does not fragment keep their front (they are not carved).
    value[~front['fragmentable']] = 127
    if 'innerRadius' in front and field['emptied']:
        # v3: a cell this carve emptied keeps no positive value, also on its bits outside the material
        # (g <= 0). Otherwise a tetrahedron between a taken bit and such a bit holds a sliver of
        # {f > 0, g > 0} whose owner (the emptied cell) collides with nothing while the view draws it.
        gone = np.isin(sweep.sources, np.asarray(field['emptied'], dtype=np.int64))
        value[gone] = np.minimum(value[gone], -1)
    if 'innerRadius' in front and isinstance(tab, _LabelTable):
        _record_vacant_front(engine, field, tab, sweep, parts)
    lowered = np.flatnonzero((value < 127).any(axis=1))
    if not lowered.size:
        return
    sources = sweep.sources[lowered].tolist()
    old = uncut_values(field, sources, value.shape[1]).astype(np.int16)
    new = np.minimum(old, value[lowered]).astype(np.int8)
    stored = field.setdefault(UNCUT, {})
    material_changed(engine)
    changed = np.flatnonzero(np.any(new != old, axis=1))
    if type(field) is MaterialField:
        field.write_front([sources[row] for row in changed], new[changed])
    else:
        for row in changed:
            stored[str(sources[row])] = _uncut_words(new[row])
    _note_wall(engine, (sources[row] for row in changed), UNCUT_ROW)


def _record_vacant_front(engine, field, tab, sweep, parts):
    """Label boundary: lower phi_uncut of the unlabelled skin points near the stroke to the signed distance to the
    swept solid (``record_front``'s distance; a value at or below zero ends at or below -1 quantum, so no zero
    sits on a lattice point). These rows are geometry of the model-estimated skin, not ledger sub-samples."""
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    front = sweep.front
    axis = np.asarray(sweep.zone['axis'], dtype=float)
    position = np.asarray(sweep.start, dtype=float)
    end = position + float(front['depth']) * axis
    h = float(np.max(frame.spacing)) / n
    reach = float(front['radius']) + tab.clamp + math.sqrt(3.) * h + 1e-6
    cover = np.asarray(engine.cells(position, end, reach), dtype=np.int64)
    if not len(cover):
        return
    cells = _neighbours(frame.shape, cover)
    cells = cells[engine.scene.labels.ravel()[cells] == 0]
    if not len(cells):
        return
    rows = tab.vacant(cells.tolist())
    cells = np.asarray([c for c, r in zip(cells.tolist(), rows) if r is not None], dtype=np.int64)
    if not len(cells):
        return
    transport, patch, _ = rf._cut_transport(engine, field, position, end, reach, edited_only=False)
    local = np.column_stack(np.unravel_index(np.arange(frame.count), (n, n, n)))
    ijk = np.column_stack(np.unravel_index(cells, frame.shape))
    points = (ijk[:, None, :] * n + local[None]).reshape(-1, 3).astype(float)
    ras = _map_lattice_points(engine, frame, points, transport, patch, None).reshape(len(cells), frame.count, 3)
    offsets = ras - position
    z = offsets @ axis
    radial = offsets - z[..., None] * axis
    r = np.sqrt(np.sum(radial * radial, axis=2))
    distance = None
    for radius, top in parts:
        outside = np.sqrt(np.maximum(r - radius, 0.) ** 2 + np.maximum(z - top, 0.) ** 2)
        inside = np.minimum(np.maximum(r - radius, z - top), 0.)
        distance = outside + inside if distance is None else np.minimum(distance, outside + inside)
    value = np.clip(np.rint(np.clip(distance, -tab.clamp, tab.clamp) / tab.quantum), -127, 127).astype(np.int16)
    value = np.where(value <= 0, np.minimum(value, -1), value)
    lowered = np.flatnonzero((value < 127).any(axis=1))
    if not lowered.size:
        return
    sources = cells[lowered].tolist()
    old = uncut_values(field, sources, frame.count).astype(np.int16)
    new = np.minimum(old, value[lowered]).astype(np.int8)
    stored = field.setdefault(UNCUT, {})
    material_changed(engine)
    changed = np.flatnonzero(np.any(new != old, axis=1))
    if type(field) is MaterialField:
        field.write_front([sources[row] for row in changed], new[changed])
    else:
        for row in changed:
            stored[str(sources[row])] = _uncut_words(new[row])
    _note_wall(engine, (sources[row] for row in changed), VACANT)


def check_front(engine):
    """v2 invariant: on every stored or edited cell, retained bits == (phi_uncut > 0) & initial material."""
    field = rf.state(engine)
    if not _front_field(field):
        return 0
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    cells = sorted(set(map(int, field['cells'])) | set(field['emptied']) | set(map(int, field.get(UNCUT, {}))))
    # Label boundary: the stored rows of unlabelled skin cells are geometry, not material sub-samples.
    labels = engine.scene.labels.ravel()
    cells = [c for c in cells if labels[c] > 0]
    if not cells:
        return 0
    initial = initial_masks(engine, cells)
    retained = rf._masks(frame, field['cells'], cells)
    emptied = np.isin(cells, field['emptied'])
    retained[emptied] = False
    retained &= initial
    uncut = uncut_values(field, cells, frame.count) > 0
    if not np.array_equal(retained, uncut & initial):
        raise AssertionError('MATERIAL_BOUNDARY_FRONT_SIGN_MISMATCH')
    return len(cells)


def initial_counts(engine, sources):
    """Initial material sub-samples of each source cell (n^3 without the boundary)."""
    field = rf.state(engine)
    n = field['declaration']['subSamplesPerAxis']
    if not enabled(engine):
        return np.full(len(sources), n ** 3, dtype=np.int64)
    _, masks, _ = _table(engine, n).info(sources)
    return masks.sum(axis=1).astype(np.int64)


def initial_masks(engine, sources):
    field = rf.state(engine)
    n = field['declaration']['subSamplesPerAxis']
    if not enabled(engine):
        return np.ones((len(sources), n ** 3), bool)
    return _table(engine, n).info(sources)[1]


def check_conservation(engine):
    """Exact: initial material bits of every edited cell minus retained bits equals carved, per label.

    Per tract, the field's tract ledger is compared with the same per-cell sums.
    """
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    labels = engine.scene.labels.ravel()
    cells = sorted(int(c) for c in field['cells'])
    emptied = list(field['emptied'])
    edited = cells + emptied
    initial = initial_counts(engine, edited)
    retained = np.asarray([int(_popcount(field['cells'][str(c)])) for c in cells] + [0] * len(emptied), dtype=np.int64)
    carved = initial - retained
    if np.any(carved < 0):
        raise AssertionError('MATERIAL_BOUNDARY_NEGATIVE_CARVE')
    if len(cells):
        masks = rf._masks(frame, field['cells'], cells)
        start = initial_masks(engine, cells)
        if np.any(masks & ~start):
            raise AssertionError('MATERIAL_BOUNDARY_RETAINED_OUTSIDE_INITIAL_MATERIAL')
    by_label = {}
    for cell, value in zip(edited, carved.tolist()):
        key = str(int(labels[cell]))
        by_label[key] = by_label.get(key, 0) + value
    # Cells removed whole by another mechanism after partial carving are in the reconciled ledger.
    # A cell another mechanism removed whole leaves the field with its remaining
    # bits in the reconciled ledger; only fields without such cells are checked per label.
    if field['reconciledCells'] == 0:
        expected = {k: v for k, v in by_label.items() if v}
        recorded = {k: v for k, v in field['removedByLabel'].items() if v}
        if expected != recorded:
            raise AssertionError('MATERIAL_BOUNDARY_LABEL_CONSERVATION_VIOLATED')
        if sum(by_label.values()) != field['removedSubSamples']:
            raise AssertionError('MATERIAL_BOUNDARY_CONSERVATION_VIOLATED')
    result = {'removedSubSamples': field['removedSubSamples'], 'byLabel': by_label,
              'editedCells': len(edited), 'initialSubSamples': int(initial.sum())}
    if _front_field(field):
        result['frontCells'] = check_front(engine)
    return result


def _popcount(words):
    return sum(int(w).bit_count() for w in words)


# --- capsule contact (every instrument body) ---------------------------------------

def refine_contacts(engine, a, b, radius, contacts):
    """Capsule contact against the one material field.

    Raster contacts of cells that are clipped, exterior or edited are kept only
    where a material ball reaches the capsule; edited owners of the cut
    transport patch are tested at their transported centres and may add a
    contact outside the raster. Protected memberships keep their raster contact.
    """
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    tab = _table(engine, frame.n)
    contacts = list(contacts)
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    transport, patch, near = rf._cut_transport(engine, field, a, b, radius)
    near = [int(c) for c in np.asarray(near).tolist()]
    labels = engine.scene.labels.ravel()
    candidates = [int(c) for c in contacts if labels[int(c)]]
    status = tab.status(candidates)
    edited = set(map(int, field['cells'])) | set(field['emptied'])
    refine = {c for c, s in zip(candidates, status) if s in (CLIPPED, EXTERIOR) or c in edited}
    refine.update(near)
    if not refine:
        return contacts
    protected = set(getattr(engine, '_protected_ids', ())) | _tract_members(engine, refine)
    refine.difference_update(protected)
    if not refine:
        return contacts
    sources = sorted(refine)
    if field['declaration'].get('materialBoundary') == LAW_3:
        # v3: the refined owners touch the capsule through their drawn polytopes.
        polys = polytopes(engine, a, b, radius + 1e-6, sources=sources)
        touched = set(polys.owners[capsule_touch(polys, a, b, radius)].tolist())
        keep = [c for c in contacts if int(c) not in refine or int(c) in touched]
        added = sorted(touched.difference(map(int, contacts)))
        return sorted(set(keep).union(added)) if added else keep
    cover = np.sort(np.asarray(engine.cells(a, b, radius), dtype=np.int64))
    locations = {}
    for spatial, source in zip(*rf._pairs(engine, cover)):
        if source in refine:
            locations.setdefault(source, []).append(spatial)
    masks, rho = current_masks_and_radii(engine, field, frame, sources)
    seg_a, seg_b = a, b
    touched = set()
    moved = set(near)
    batched = not reference_paths.use_reference(CONTACT_BATCH)
    rows_points, rows_radii, rows_owner = [], [], []
    for row, source in enumerate(sources):
        bits = np.flatnonzero(masks[row])
        if not bits.size:
            continue
        centres = []
        if source in moved and transport is not None:
            index = np.asarray(np.unravel_index(source, frame.shape), dtype=float) + frame.offsets[bits]
            world, support = transport.points_ras(np.full(bits.size, source, dtype=np.int64), index)
            if support.all() and np.isfinite(world).all():
                centres.append(world)
            else:
                moved.discard(source)
        if source not in moved:
            for spatial in locations.get(source, ()):
                centres.append(frame.to_ras(frame.samples([spatial])[0][bits]))
        if not centres:
            continue
        points = np.concatenate(centres)
        radii = np.tile(rho[row, bits], len(centres))
        if batched:
            # One elementwise distance test for every source below (same values per point).
            rows_points.append(points)
            rows_radii.append(radii)
            rows_owner.append(np.full(len(points), source, dtype=np.int64))
            continue
        distance = np.sqrt(rf.segment_distance_squared(points, seg_a, seg_b))
        if np.any(distance - radii <= radius + 1e-9):
            touched.add(source)
    if rows_points:
        points, radii = np.concatenate(rows_points), np.concatenate(rows_radii)
        distance = np.sqrt(rf.segment_distance_squared(points, seg_a, seg_b))
        touched.update(np.unique(np.concatenate(rows_owner)[distance - radii <= radius + 1e-9]).tolist())
    keep = [c for c in contacts if int(c) not in refine or int(c) in touched]
    added = sorted(touched.difference(map(int, contacts)))
    return sorted(set(keep).union(added)) if added else keep


def _tract_members(engine, cells):
    members = set()
    for _, tract in rf._tract_table(engine) or ():
        values = np.asarray(sorted(cells), dtype=np.int64)
        positions = np.searchsorted(tract, values)
        valid = positions < tract.size
        members.update(values[valid][tract[positions[valid]] == values[valid]].tolist())
    return members


# --- export and reference extraction ------------------------------------------------

def band(engine):
    """Source cells within the declared band of any edit (rest frame, box distance)."""
    field = rf.state(engine)
    edits = set(map(int, field['cells'])) | set(field['emptied']) | set(engine.state['removed'])
    return _band_of(engine, edits).tolist()


def _band_of(engine, edits):
    if not edits:
        return np.empty(0, np.int64)
    field = rf.state(engine)
    shape = np.asarray(engine.scene.shape)
    spacing = np.asarray(engine.scene.spacing, dtype=float)
    reach = np.ceil(field['declaration']['bandMm'] / spacing).astype(int)
    index = np.column_stack(np.unravel_index(np.fromiter(edits, dtype=np.int64, count=len(edits)), engine.scene.shape))
    near = set()
    grid = np.stack(np.meshgrid(*[np.arange(-r, r + 1) for r in reach], indexing='ij'), -1).reshape(-1, 3)
    within = np.linalg.norm(np.maximum(np.abs(grid) - 1, 0) * spacing, axis=1) <= field['declaration']['bandMm']
    grid = grid[within]
    for start in range(0, len(index), 4096):
        points = (index[start:start + 4096, None, :] + grid[None]).reshape(-1, 3)
        valid = np.all((points >= 0) & (points < shape), axis=1)
        near.update(np.ravel_multi_index(points[valid].T, engine.scene.shape).tolist())
    labels = engine.scene.labels.ravel()
    return np.asarray(sorted(c for c in near if labels[c]), dtype=np.int64)


def _wall_skin(engine, tab, cells):
    near = _neighbours(engine.scene.shape, cells)
    vacant = near[_vacant_mask(engine, near)]
    skin = [row is not None for row in tab.vacant(vacant)]
    return vacant[np.asarray(skin, dtype=bool)]


def wall_cells(engine):
    """Sorted int64 source cells of the wall, including displaced bodies and their vacant skin."""
    tab = table(engine)
    cells = np.asarray(band(engine), dtype=np.int64)
    if not isinstance(tab, _LabelTable):
        return cells
    core = np.union1d(cells, label_boundary.displaced_cells(engine))
    return np.union1d(core, _wall_skin(engine, tab, core))


def _wall_present(engine, occupancy, cells):
    """Sources still in the raster, independently of the requested source-row subset."""
    if not len(cells):
        return set()
    owners = rf._cell_owners(occupancy, cells.tolist(), rf.values_many(occupancy, cells).tolist())
    present = {owner for row in owners for owner in row}
    missing = set(cells.tolist()) - present
    if missing and (getattr(occupancy, 'moved', None) or getattr(occupancy, '_shift', None) is not None):
        from .surgical_fluid_container import source_cells
        present.update(c for c, location in source_cells(engine, sorted(missing)).items() if location is not None)
    return present


def wall_rows(engine, cells):
    """Return (label u16, vacant bool, f int8, g int8, carrier int8) in input cell order."""
    cells = np.asarray(cells, dtype=np.int64)
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    tab = _table(engine, frame.n)
    has_labels = isinstance(tab, _LabelTable)
    gathered = _with_carriers(engine, frame, cells) if has_labels else np.unique(cells)
    labels = engine.scene.labels.ravel()[cells].astype(np.uint16)
    vacant = _vacant_mask(engine, cells) if has_labels else labels == 0
    labelled = gathered[~_vacant_mask(engine, gathered)] if has_labels else gathered
    present = _wall_present(engine, engine.occupancy(), labelled) if len(labelled) else set()
    f, g = _cell_values(engine, field, frame, tab, gathered, present)
    rows = np.searchsorted(gathered, cells)
    carrier = np.full((len(cells), frame.count), label_boundary.NOT_CARRIED, np.int8)
    if has_labels and vacant.any():
        for i, skin in zip(np.flatnonzero(vacant), tab.vacant(cells[vacant])):
            if skin is not None:
                carrier[i] = skin[1]
    return labels, vacant, f[rows].astype(np.int8), g[rows].astype(np.int8), carrier


# Journal bits are shared with the wall publisher and the planned field store.
MASK, EMPTIED, UNCUT_ROW, VACANT, DROPPED = 1, 2, 4, 8, 16
WALL_JOURNAL_REFERENCE = 'material-journal'
OWNED_WALL_REFERENCE = 'episode-wall-owned-rows'
_WALL_RECORD_LIMIT = 4096


class _WallJournal:
    def __init__(self, engine, field):
        self.owner = ref(engine)
        self.field = field
        self.epoch = 0
        self.records = deque(maxlen=_WALL_RECORD_LIMIT)

    def add(self, cells, kind):
        self.records.append((cells, kind))
        self.epoch += 1


@dataclass(eq=False)
class _WallTransition:
    journal: _WallJournal
    base_epoch: int
    field: dict
    epoch: int = 0
    records: deque | None = None

    def add(self, cells, kind):
        if self.records is None:
            self.records = deque(maxlen=_WALL_RECORD_LIMIT)
        self.records.append((cells, kind))
        self.epoch += 1


@dataclass(frozen=True, eq=False)
class _WallCursor:
    journal: _WallJournal
    epoch: int
    removed: frozenset
    edits: frozenset
    band: np.ndarray
    displaced: tuple
    cells: np.ndarray
    sources: np.ndarray
    occupancy: object
    present: set


@dataclass(frozen=True, eq=False)
class _MaskWallCursor:
    journal: _WallJournal
    epoch: int
    serial: int
    stamp: int
    removed: frozenset
    edits: frozenset
    band: np.ndarray


def owned_mask_wall(field):
    return (type(field) is MaterialField and not reference_paths.use_reference(OWNED_WALL_REFERENCE)
            and not reference_paths.use_reference(WALL_JOURNAL_REFERENCE))


def _note_wall(engine, cells, kind):
    """Record source-cell writes on a watched state or on its private transaction candidate."""
    journal = engine.__dict__.get('_wall_journal')
    if journal is None:
        return
    field = rf.state(engine)
    pending = engine.__dict__.get('_wall_transition')
    if pending is not None and pending.field is field:
        target = pending
    elif journal.owner() is engine and journal.field is field:
        target = journal
    else:
        return
    changed = tuple(int(c) for c in cells)
    if changed:
        target.add(changed, kind)


def begin_wall_transition(engine, candidate):
    """Track writes privately on the candidate made by SurgicalEngine._prepare_step."""
    journal = engine.__dict__.get('_wall_journal')
    if journal is None or journal.field is not rf.state(engine):
        return
    field = rf.state(candidate)
    if field is not None and field is not journal.field:
        candidate.__dict__['_wall_transition'] = _WallTransition(journal, journal.epoch, field)


def accept_wall_transition(engine, candidate, *, detached=False):
    """Publish staged writes at state adoption. Replaced candidate fields require a fresh wall."""
    pending = candidate.__dict__.pop('_wall_transition', None)
    if pending is None:
        return
    journal = pending.journal
    if (journal.owner() is not engine or journal.field is not rf.state(engine)
            or journal.epoch != pending.base_epoch or pending.field is not rf.state(candidate)
            or candidate.__dict__.get('_wall_journal') is not journal):
        return
    if pending.records is not None:
        journal.records.extend(pending.records)
        journal.epoch += pending.epoch
    journal.field = pending.field
    if detached:
        journal.owner = ref(candidate)


def save_wall_checkpoint(engine, state):
    """Identify the checkpoint just copied from this transaction's candidate."""
    pending = engine.__dict__.get('_wall_transition')
    if pending is not None and pending.field is rf.state(engine) and state is not engine.state:
        field = state.get('cusaV4', {}).get(rf.PROPERTY)
        if field is not None:
            return pending, state, field
    return None


def restore_wall_checkpoint(engine, checkpoint):
    """Keep staged writes through a proven rollback, including any writes it discarded."""
    pending, state, field = checkpoint
    if (engine.state is state and engine.__dict__.get('_wall_transition') is pending
            and rf.state(engine) is field):
        pending.field = field


def _wall_sources(engine, cells):
    # A published skin row can depend on an unedited carrier just outside the band.
    frame = rf._frame(engine, rf.state(engine)['declaration']['subSamplesPerAxis'])
    needed = _with_carriers(engine, frame, cells)
    return needed[~_vacant_mask(engine, needed)]


def wall_cursor(engine):
    """Take a cursor at the current full wall. Call on the episode writer thread."""
    field = rf.state(engine)
    label = label_boundary.declaration(engine) is not None
    if reference_paths.use_reference(WALL_JOURNAL_REFERENCE) or (not label and not owned_mask_wall(field)):
        return None
    journal = engine.__dict__.get('_wall_journal')
    if journal is None or journal.owner() is not engine or journal.field is not field:
        journal = engine.__dict__['_wall_journal'] = _WallJournal(engine, field)
    removed = frozenset(engine.state['removed'])
    edits = frozenset(map(int, field['cells'])) | frozenset(field['emptied']) | removed
    current_band = _band_of(engine, edits)
    if not label:
        return _MaskWallCursor(journal, journal.epoch, field.store.serial, field.store.stamp,
                               removed, edits, current_band)
    displaced = label_boundary.displaced_key(engine)
    core = np.union1d(current_band, label_boundary.displaced_cells(engine))
    cells = np.union1d(core, _wall_skin(engine, table(engine), core))
    sources = _wall_sources(engine, cells)
    occupancy = engine.occupancy()
    present = _wall_present(engine, occupancy, sources).intersection(sources.tolist())
    return _WallCursor(journal, journal.epoch, removed, edits, current_band, displaced, cells, sources,
                       occupancy, present)


def wall_changes(engine, cursor):
    """Return (sorted int64 cells, uint8 kinds, inclusive int32 ijk box, cursor), or None for a full rebuild."""
    field = rf.state(engine)
    journal = engine.__dict__.get('_wall_journal')
    if (cursor is None or journal is not cursor.journal or journal.owner() is not engine or journal.field is not field
            or reference_paths.use_reference(WALL_JOURNAL_REFERENCE)):
        return None
    unseen = journal.epoch - cursor.epoch
    if unseen > len(journal.records):
        return None
    dirty = {}
    for cells, kind in islice(reversed(journal.records), unseen):
        for cell in cells:
            dirty[cell] = dirty.get(cell, 0) | kind

    removed = frozenset(engine.state['removed'])
    for cell in removed ^ cursor.removed:
        dirty[cell] = dirty.get(cell, 0) | MASK
    if isinstance(cursor, _MaskWallCursor):
        if not owned_mask_wall(field):
            return None
        if field.store.stamp != cursor.stamp:
            if field.store.serial <= cursor.serial:
                return None
            # The accepted journal proves continuing ancestry. Columns keep revisions of tombstoned rows too.
            recent = field.column('revision') > cursor.serial
            for cell in field.column('cells')[recent].tolist():
                dirty[cell] = dirty.get(cell, 0) | MASK
    edits, current_band = cursor.edits, cursor.band
    lost, added = set(), set()
    emptied = field['emptied']
    for cell in dirty:
        at = bisect_left(emptied, cell)
        edited = str(cell) in field['cells'] or cell in removed or (at < len(emptied) and emptied[at] == cell)
        if edited and cell not in edits:
            added.add(cell)
        elif not edited and cell in edits:
            lost.add(cell)
    if added or lost:
        edits = (edits - lost) | added
        current_band = _band_of(engine, edits) if lost else np.union1d(current_band, _band_of(engine, added))

    if isinstance(cursor, _MaskWallCursor):
        if added or lost:
            for cell in np.setdiff1d(current_band, cursor.band, assume_unique=True).tolist():
                dirty[cell] = dirty.get(cell, 0) | MASK
            for cell in np.setdiff1d(cursor.band, current_band, assume_unique=True).tolist():
                dirty[cell] = dirty.get(cell, 0) | DROPPED
        next_cursor = _MaskWallCursor(journal, journal.epoch, field.store.serial, field.store.stamp,
                                      removed, edits, current_band)
        return _wall_delta(engine, dirty, current_band, cursor.band, next_cursor)

    displaced = label_boundary.displaced_key(engine)
    tab = table(engine)
    wall = cursor.cells
    if lost or displaced != cursor.displaced:
        core = np.union1d(current_band, label_boundary.displaced_cells(engine))
        wall = np.union1d(core, _wall_skin(engine, tab, core))
    elif added:
        new = np.setdiff1d(current_band, cursor.band, assume_unique=True)
        if len(new):
            wall = np.union1d(wall, np.union1d(new, _wall_skin(engine, tab, new)))

    if wall is not cursor.cells:
        for cell in np.setdiff1d(wall, cursor.cells, assume_unique=True).tolist():
            dirty[cell] = dirty.get(cell, 0) | MASK
        for cell in np.setdiff1d(cursor.cells, wall, assume_unique=True).tolist():
            dirty[cell] = dirty.get(cell, 0) | DROPPED
    if displaced != cursor.displaced:
        from .surgical_exposure_geometry import PROPERTY
        bodies = engine.scene.properties[PROPERTY]['bodies']
        for name in set(displaced) ^ set(cursor.displaced):
            for cell in bodies[name]['cells']:
                dirty[cell] = dirty.get(cell, 0) | VACANT

    occupancy = engine.occupancy()
    sources = cursor.sources if wall is cursor.cells else _wall_sources(engine, wall)
    present = cursor.present
    if occupancy is not cursor.occupancy or sources is not cursor.sources:
        present = _wall_present(engine, occupancy, sources).intersection(sources.tolist())
        for cell in present ^ cursor.present:
            dirty[cell] = dirty.get(cell, 0) | MASK

    if dirty:
        changed = np.asarray(sorted(dirty), dtype=np.int64)
        for cell in _wall_skin(engine, tab, changed[~_vacant_mask(engine, changed)]).tolist():
            dirty[cell] = dirty.get(cell, 0) | VACANT
    next_cursor = _WallCursor(journal, journal.epoch, removed, edits, current_band, displaced, wall,
                              sources, occupancy, present)
    return _wall_delta(engine, dirty, wall, cursor.cells, next_cursor)


def _wall_delta(engine, dirty, wall, prior_wall, cursor):
    # Carry dependency cells may be outside the wall. Only send current rows or former rows to evict.
    cells = np.asarray(sorted(dirty), dtype=np.int64)
    if len(cells):
        cells = cells[np.isin(cells, wall) | np.isin(cells, prior_wall)]
    kinds = np.asarray([dirty[c] for c in cells.tolist()], dtype=np.uint8)
    box = np.asarray([0, 0, 0, -1, -1, -1], dtype=np.int32)
    if len(cells):
        ijk = np.asarray(np.unravel_index(cells, engine.scene.shape))
        box[:3], box[3:] = ijk.min(axis=1), ijk.max(axis=1)
    return cells, kinds, box, cursor


def _wall_view_rows(engine):
    cells = wall_cells(engine)
    labels, vacant, f, g, carriers = wall_rows(engine, cells)

    def encode(rows, default):
        null = np.all(rows == default, axis=1)
        return [None if skip else base64.b64encode(row.tobytes()).decode('ascii') for row, skip in zip(rows, null)]

    return [list(row) for row in zip(cells.tolist(), labels.tolist(), vacant.tolist(),
                                     encode(f, 127), encode(g, 127), encode(carriers, -1))]


def view(engine):
    """The additive viewer field ``materialBoundaryV1`` (contract section 3)."""
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    tab = _table(engine, frame.n)
    label_view = isinstance(tab, _LabelTable)
    cells = [] if label_view else band(engine)
    status, initial, values = tab.info(cells) if cells else (np.empty(0), np.zeros((0, frame.count), bool), None)
    masks, _ = current_masks_and_radii(engine, field, frame, cells) if cells else (np.zeros((0, frame.count)), None)
    removed = set(engine.state['removed'])
    labels = engine.scene.labels.ravel()
    front = _front_field(field)
    stored = field.get(UNCUT, {}) if front else {}
    rows = _wall_view_rows(engine) if label_view else []
    for row, cell in enumerate(cells):
        mask = masks[row] & (cell not in removed)
        words = None if mask.all() else rf._pack(mask, frame.words)
        pia = None
        if status[row] in (CLIPPED, EXTERIOR, UNKNOWN) and values is not None and np.any(values[row] != 127):
            pia = base64.b64encode(values[row].astype(np.int8).tobytes()).decode('ascii')
        if front:
            # v2: phi_uncut beside phi_pia (None: +127 everywhere, no carve front within h/2).
            uncut = stored.get(str(cell))
            uncut = None if uncut is None else base64.b64encode(
                np.asarray(uncut, dtype='<u4').view(np.int8).tobytes()).decode('ascii')
            rows.append([int(cell), int(labels[cell]), words, pia, uncut])
        else:
            rows.append([int(cell), int(labels[cell]), words, pia])
    digest = 'sha256:' + hashlib.sha256(repr(rows).encode()).hexdigest()
    record = field['materialBoundaryV1']
    law = field['declaration']['materialBoundary'] if front else LAW
    schema = VIEW_SCHEMA_3 if label_view else (VIEW_SCHEMA_2 if front else VIEW_SCHEMA)
    result = {'schema': schema, 'materialBoundary': law,
              'sceneId': engine.scene.identity,
              'shape': list(frame.shape), 'affine': frame.affine.tolist(), 'subSamplesPerAxis': frame.n,
              'wordBits': rf.WORD_BITS, 'bitOrder': rf.BIT_ORDER, 'pialDistanceQuantumMm': tab.quantum,
              'pialDistanceEncoding': 'int8, value*q mm, positive inside material; clamp +-127',
              'bandMm': field['declaration']['bandMm'], 'bandDigest': digest, 'rows': rows,
              'pialDigests': record['pialDigests']}
    if front:
        result.update(uncutDistanceQuantumMm=tab.quantum,
                      uncutDistanceEncoding='int8, value*q mm signed distance to the carved solids, positive in '
                                            'uncut material; clamp +-127; row element 4, null = +127',
                      interpolation='linear on the six-tetrahedron split of each sub-sample lattice cube '
                                    '(corner c = 4*di + 2*dj + dk; tetrahedra 0137 0157 0237 0267 0457 0467)')
    if law == LAW_3:
        # v3 collides against exactly this drawn set (each vertex mapped by its nearest sample's owner).
        result['contactPrimitive'] = POLYTOPE_PRIMITIVE
    if label_view:
        result['labelBoundary'] = dict(record['labelBoundary'])
        result['pialDistanceEncoding'] = 'row element 4: int8 g (folded pia and label boundary), null = +127'
        result['uncutDistanceEncoding'] = 'row element 3: int8 f (uncut material), null = +127'
    return result


def lattice_field(engine, lo, hi):
    """phi on the sub-sample lattice of raster box [lo, hi) and the source owner of each sample.

    Rest source frame: a present source cell holds its own sub-samples at its
    source index; positions then follow the cut-boundary transport by owner.
    """
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    h = float(np.max(frame.spacing)) / n
    box = tuple(int(b - a) for a, b in zip(lo, hi))
    grid = np.stack(np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi)], indexing='ij'), -1).reshape(-1, 3)
    flat = np.ravel_multi_index(grid.T, frame.shape)
    # Source (rest) frame: each source cell at its own index, present unless it was
    # removed or cleared from the raster (exposure bodies); the viewer maps it by owner.
    # A source is present when the current raster still owns it somewhere near
    # (shifted, held or moved sources included); removed and cleared bodies are not.
    pad = 4
    wide = np.stack(np.meshgrid(*[np.arange(max(0, a - pad), min(n_, b + pad)) for a, b, n_ in
                                  zip(lo, hi, frame.shape)], indexing='ij'), -1).reshape(-1, 3)
    wide = np.ravel_multi_index(wide.T, frame.shape)
    owners_near = set()
    for row in rf._cell_owners(engine.occupancy(), wide.tolist(),
                               rf.values_many(engine.occupancy(), wide).tolist()):
        owners_near.update(row)
    labels = engine.scene.labels.ravel()
    phi = np.full((len(flat), frame.count), -h / 2.)
    present = np.flatnonzero((labels[flat] > 0) & np.isin(flat, np.fromiter(owners_near, dtype=np.int64,
                                                                            count=len(owners_near))))
    owner_of = flat
    if present.size:
        sources = owner_of[present].tolist()
        masks, rho = current_masks_and_radii(engine, field, frame, sources)
        if enabled(engine):
            tab = _table(engine, n)
            _, initial, values = tab.info(sources)
            pia = values.astype(float) * tab.quantum
            # min(phi_uncut, phi_pia): carved material is -h/2; never-material keeps its pial distance.
            phi[present] = np.where(masks, rho, np.where(initial, -h / 2., np.minimum(pia, -1e-9)))
        else:
            phi[present] = np.where(masks, rho, -h / 2.)
    block = phi.reshape(*box, n, n, n).transpose(0, 3, 1, 4, 2, 5).reshape(box[0] * n, box[1] * n, box[2] * n)
    owners = np.repeat(np.repeat(np.repeat(owner_of.reshape(box), n, 0), n, 1), n, 2)
    return block, owners


def material_surface(engine, *, region=None, margin=2):
    """Engine reference extraction of the material zero set (contract section 5), rest frame.

    Returns RAS vertices, faces, owner and label of each vertex (nearest sample).
    """
    from skimage import measure
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    if region is None:
        region = rf._region(engine, frame, margin)
        if region is None:
            return None
    lo, hi = (np.asarray(v, dtype=np.int64) for v in region)
    phi, owners = lattice_field(engine, lo, hi)
    if not (phi.min() < 0 < phi.max()):
        return None
    verts, faces, _, _ = measure.marching_cubes(phi, 0.)
    voxel = lo + (verts + .5) / n - .5
    ras = voxel @ frame.affine[:3, :3].T + frame.affine[:3, 3]
    nearest = np.clip(np.rint(verts).astype(np.int64), 0, np.asarray(phi.shape) - 1)
    owner = owners[tuple(nearest.T)]
    return {'verticesRas': ras, 'faces': faces.astype(np.int32), 'ownerCell': owner.astype(np.int64),
            'label': engine.scene.labels.ravel()[owner].astype(np.int32), 'region': [lo.tolist(), hi.tolist()],
            'phiLattice': phi}


def lattice_fields(engine, lo, hi):
    """v2: (phi_uncut, phi_pia) in mm on the sub-sample lattice of raster box [lo, hi), and owners.

    Rest source frame, like ``lattice_field``. A labelled cell that is not
    present (removed whole, cleared) is carved (phi_uncut = -clamp); an unlabelled
    cell is outside the material (phi_pia = -clamp; phi_uncut = -clamp under v3,
    +clamp under v2: ``unlabelled_uncut``). Under the label boundary the values are
    the polytope builder's (``_cell_values``: vacant rows and carriers) and the owner
    of a carried point is its carrier's cell.
    """
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    tab = _table(engine, n)
    q = tab.quantum
    box = tuple(int(b - a) for a, b in zip(lo, hi))
    grid = np.stack(np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi)], indexing='ij'), -1).reshape(-1, 3)
    flat = np.ravel_multi_index(grid.T, frame.shape)
    pad = 4
    wide = np.stack(np.meshgrid(*[np.arange(max(0, a - pad), min(n_, b + pad)) for a, b, n_ in
                                  zip(lo, hi, frame.shape)], indexing='ij'), -1).reshape(-1, 3)
    wide = np.ravel_multi_index(wide.T, frame.shape)
    owners_near = set()
    for row in rf._cell_owners(engine.occupancy(), wide.tolist(), rf.values_many(engine.occupancy(), wide).tolist()):
        owners_near.update(row)
    cells = _with_carriers(engine, frame, flat) if isinstance(tab, _LabelTable) else flat
    f, g, owner_cell, _ = _cell_values(engine, field, frame, tab, cells, owners_near, owners=True)
    rows = np.searchsorted(cells, flat) if cells is not flat else np.arange(len(flat))
    uncut, pia, owner_cell = f[rows] * q, g[rows] * q, owner_cell[rows]

    def block(values):
        return values.reshape(*box, n, n, n).transpose(0, 3, 1, 4, 2, 5).reshape(box[0] * n, box[1] * n, box[2] * n)
    return block(uncut.astype(float)), block(pia.astype(float)), block(owner_cell)


def material_rows(engine, cells):
    """(f, g) int16 (k, n^3): the quantised phi_uncut and g of source cells as the polytope builder reads them.

    For the fluid container and other consumers of the open space of the material field: material is
    ``(f > 0) & (g > 0)`` at a lattice point (linear in each tetrahedron between points). Under the label
    boundary a vacant cell's rows are the vacant rules (surgical_label_boundary).
    """
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    tab = _table(engine, frame.n)
    cells = np.asarray(cells, dtype=np.int64)
    every = _with_carriers(engine, frame, cells) if isinstance(tab, _LabelTable) else np.unique(cells)
    owners_near = set()
    occupancy = engine.occupancy()
    for row in rf._cell_owners(occupancy, every.tolist(), rf.values_many(occupancy, every).tolist()):
        owners_near.update(row)
    f, g = _cell_values(engine, field, frame, tab, every, owners_near)
    rows = np.searchsorted(every, cells)
    return f[rows], g[rows]


# Corner c = 4*di + 2*dj + dk of a lattice cube; the split shared with the cut transport.
_CUBE_CORNERS = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
_CUBE_TETRAHEDRA = np.array([[0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7], [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]])


def march_tetrahedra(f, g):
    """Zero set of f restricted to g > 0, both linear on the six-tetrahedron split (lattice coordinates).

    Returns (vertices (m, 3) float, triangles (t, 3) int). Each polygon is the
    exact zero set of the linear f in one tetrahedron, clipped by the linear g.
    """
    shape = np.asarray(f.shape)
    base = np.stack(np.meshgrid(*[np.arange(s - 1) for s in shape], indexing='ij'), -1).reshape(-1, 3)
    corner = base[:, None, :] + _CUBE_CORNERS[None]
    fc = f[tuple(corner.reshape(-1, 3).T)].reshape(-1, 8)
    gc = g[tuple(corner.reshape(-1, 3).T)].reshape(-1, 8)
    keep = (fc > 0).any(1) & (fc <= 0).any(1) & (gc > 0).any(1)
    base, fc, gc = base[keep], fc[keep], gc[keep]
    vertices, triangles = [], []
    for cube in range(len(base)):
        for tet in _CUBE_TETRAHEDRA:
            fv, gv = fc[cube, tet], gc[cube, tet]
            positive = fv > 0
            if positive.all() or not positive.any() or not (gv > 0).any():
                continue
            xs = (base[cube] + _CUBE_CORNERS[tet]).astype(float)
            inside, outside = np.flatnonzero(positive), np.flatnonzero(~positive)
            if len(inside) == 2:
                edges = [(inside[0], outside[0]), (inside[0], outside[1]), (inside[1], outside[1]),
                         (inside[1], outside[0])]
            else:
                lone = inside if len(inside) == 1 else outside
                rest = outside if len(inside) == 1 else inside
                edges = [(lone[0], other) for other in rest]
            polygon = []
            for a, b in edges:
                t = fv[a] / (fv[a] - fv[b])
                polygon.append((xs[a] + t * (xs[b] - xs[a]), gv[a] + t * (gv[b] - gv[a])))
            clipped = []
            for index, (point, value) in enumerate(polygon):
                nxt, nvalue = polygon[(index + 1) % len(polygon)]
                if value > 0:
                    clipped.append(point)
                if (value > 0) != (nvalue > 0):
                    t = value / (value - nvalue)
                    clipped.append(point + t * (nxt - point))
            if len(clipped) < 3:
                continue
            first = len(vertices)
            vertices.extend(clipped)
            triangles.extend([first, first + i, first + i + 1] for i in range(1, len(clipped) - 1))
    return (np.asarray(vertices, dtype=float).reshape(-1, 3), np.asarray(triangles, dtype=np.int64).reshape(-1, 3))


def material_surfaces(engine, *, region=None, margin=2):
    """v2 reference extraction (contract section 5): the cut wall and the pial collision surface, RAS rest frame.

    wall = {phi_uncut_lin = 0, phi_pia_lin > 0}; pia = {phi_pia_lin = 0, phi_uncut_lin > 0}.
    """
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    if region is None:
        region = rf._region(engine, frame, margin)
        if region is None:
            return None
    lo, hi = (np.asarray(v, dtype=np.int64) for v in region)
    uncut, pia, owners = lattice_fields(engine, lo, hi)
    result = {'region': [lo.tolist(), hi.tolist()], 'uncutLattice': uncut, 'piaLattice': pia}
    for name, f, g in (('wall', uncut, pia), ('pia', pia, uncut)):
        lattice, faces = march_tetrahedra(f, g)
        voxel = lo + (lattice + .5) / n - .5
        nearest = np.clip(np.rint(lattice).astype(np.int64), 0, np.asarray(f.shape) - 1)
        owner = owners[tuple(nearest.T)] if len(lattice) else np.empty(0, np.int64)
        result[name] = {'verticesRas': voxel @ frame.affine[:3, :3].T + frame.affine[:3, 3], 'faces': faces,
                        'ownerCell': owner.astype(np.int64), 'latticeVertices': lattice}
    return result


def ledger(engine, cells):
    """Counts of each initial status among the given cells (analysis and reporting)."""
    status, masks, _ = _table(engine, rf.state(engine)['declaration']['subSamplesPerAxis']).info(cells)
    counts = {name: int(np.sum(status == code)) for code, name in enumerate(STATUS_NAMES)}
    counts['exteriorSubSamples'] = int(np.sum(~masks[status == EXTERIOR])) if len(cells) else 0
    counts['clippedSubSamples'] = int(np.sum(~masks[status == CLIPPED])) if len(cells) else 0
    return counts


# --- pia-clipped-v3: contact against the drawn zero set ------------------------------
#
# Material under v3 is exactly the set the viewer draws: on the fixed
# six-tetrahedron split of every sub-sample lattice cube, {phi_uncut_lin > 0} and
# {phi_pia_lin > 0} with both fields linear in the tetrahedron (the v2 quantised
# values, clamp +-2h; the front is recorded as for v2, for the open tube's swept
# fragmentation region). Each tetrahedron's material is a convex polytope whose
# vertices are enumerated exactly from the integer quantised corner values
# (corners, edge crossings of either field, and face points where both vanish).
# A cube whose eight corners are all material is one whole-cube polytope. Every
# vertex is mapped like a drawn vertex: by the owner of its nearest lattice sample
# (the cut-boundary transport for patch owners, the raster location otherwise).
# A shape touches the material when it meets some polytope's convex hull; the
# tests below are exact for that hull (no ball radius, no sampling).

POLYTOPE_PRIMITIVE = 'drawn-zero-set-polytopes-v1'
# RESECTIONLAB_REFERENCE_PATHS name: run the scalar Python tests instead of the native kernels.
POLYTOPE_NATIVE = 'material-polytope-native'
# RESECTIONLAB_REFERENCE_PATHS name: build the polytopes here instead of in surgical_material_native.
POLYTOPE_BUILDER = 'material-polytope-builder'
POLYTOPE_TAKE = 'material-polytope-take'
_EDGE_PAIRS = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))
_TET_FACES = ((1, 2, 3), (0, 2, 3), (0, 1, 3), (0, 1, 2))
# Corner offsets of a lattice cube in the order c = 4*di + 2*dj + dk (as _CUBE_CORNERS below).
_CUBE_OFFSETS = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)], dtype=np.int64)
_CUBE_TETS = np.array([[0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7], [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]])


class Polytopes:
    """Convex material polytopes near a query: padded vertex rows (P, K, 3) with counts, owners and kinds."""

    def __init__(self, owners, bits, codes, vertices, counts):
        self.owners = np.asarray(owners, dtype=np.int64)
        self.bits = np.asarray(bits, dtype=np.int64)
        self.codes = np.asarray(codes, dtype=np.int64)
        vertices = np.ascontiguousarray(vertices, dtype=np.float64)
        self.vertices = (vertices.reshape(len(self.owners), -1, 3) if len(self.owners)
                         else np.zeros((0, 1, 3)))
        self.counts = np.ascontiguousarray(counts, dtype=np.int64)
        if len(self.owners):
            self.centres = self.vertices.sum(axis=1) / self.vertices.shape[1]
            self.radii = np.sqrt(np.sum((self.vertices - self.centres[:, None]) ** 2, axis=2)).max(axis=1)
        else:
            self.centres, self.radii = np.empty((0, 3)), np.empty(0)

    def __len__(self):
        return len(self.owners)

    def freeze(self):
        """Make every array read-only (a memoised set is shared by its callers) and return the set."""
        for array in (self.owners, self.bits, self.codes, self.vertices, self.counts, self.centres, self.radii):
            array.flags.writeable = False
        return self

    def take(self, mask):
        index = np.flatnonzero(mask) if np.asarray(mask).dtype == bool else np.asarray(mask, dtype=np.int64)
        if not len(index) or reference_paths.use_reference(POLYTOPE_TAKE):
            return Polytopes(self.owners[index], self.bits[index], self.codes[index], self.vertices[index],
                             self.counts[index])
        # Centres and radii are per-row reductions over the same padded rows, so slicing them equals recomputing.
        taken = Polytopes.__new__(Polytopes)
        taken.owners, taken.bits, taken.codes = self.owners[index], self.bits[index], self.codes[index]
        taken.vertices, taken.counts = self.vertices[index], self.counts[index]
        taken.centres, taken.radii = self.centres[index], self.radii[index]
        return taken

    def concat(self, other):
        if not len(other):
            return self
        if not len(self):
            return other
        width = max(self.vertices.shape[1], other.vertices.shape[1])
        return Polytopes(np.concatenate((self.owners, other.owners)), np.concatenate((self.bits, other.bits)),
                         np.concatenate((self.codes, other.codes)),
                         np.concatenate((_pad(self.vertices, width), _pad(other.vertices, width))),
                         np.concatenate((self.counts, other.counts)))


def _pad(vertices, width):
    """Pad vertex rows to ``width`` with copies of their first vertex (hull and bound unchanged)."""
    if vertices.shape[1] >= width:
        return vertices
    extra = np.repeat(vertices[:, :1], width - vertices.shape[1], axis=1)
    return np.concatenate((vertices, extra), axis=1)


def _tet_vertices(F, G):
    """Barycentric vertices (T, 20, 4) and validity (T, 20) of {f_lin >= 0} & {g_lin >= 0} in each tetrahedron.

    ``F`` and ``G`` are the integer quantised corner values; every feasibility
    decision is an exact integer sign.
    """
    T = len(F)
    lam = np.zeros((T, 20, 4))
    valid = np.zeros((T, 20), dtype=bool)
    slot = 0
    for corner in range(4):
        lam[:, slot, corner] = 1.
        valid[:, slot] = (F[:, corner] >= 0) & (G[:, corner] >= 0)
        slot += 1
    for i, j in _EDGE_PAIRS:
        for A, B in ((F, G), (G, F)):
            ai, aj = A[:, i], A[:, j]
            cross = ((ai > 0) & (aj < 0)) | ((ai < 0) & (aj > 0))
            den = np.where(cross, ai - aj, 1)
            other = B[:, j] * ai - B[:, i] * aj  # the other field at the crossing times (ai - aj)
            valid[:, slot] = cross & (other * np.sign(den) >= 0)
            t = ai / den
            lam[:, slot, i] = 1. - t
            lam[:, slot, j] = t
            slot += 1
    for j, k, l in _TET_FACES:
        fj, fk, fl, gj, gk, gl = F[:, j], F[:, k], F[:, l], G[:, j], G[:, k], G[:, l]
        nj, nk, nl = fk * gl - fl * gk, fl * gj - fj * gl, fj * gk - fk * gj
        det = nj + nk + nl
        sign = np.sign(det)
        valid[:, slot] = (det != 0) & (nj * sign >= 0) & (nk * sign >= 0) & (nl * sign >= 0)
        safe = np.where(det != 0, det, 1)
        lam[:, slot, j], lam[:, slot, k], lam[:, slot, l] = nj / safe, nk / safe, nl / safe
        slot += 1
    return lam, valid


def unlabelled_uncut(engine):
    """Quantised phi_uncut of an unlabelled cell: -127 under pia-clipped-v3, +127 under v1 and v2.

    v3 draws and collides with {phi_uncut > 0} and {phi_pia > 0} linear in each tetrahedron. With +127 on an
    unlabelled cell (source vacancy), a taken bit beside it (phi_uncut <= -1, phi_pia up to +127) leaves a
    sliver of drawn material owned by that taken bit, which no retained sub-sample can remove, so the tube
    stalls on it. With -127 an unlabelled cell holds no uncut material: beside it the material ends at the
    first of the two zero crossings, where the pia already ended it for uncut material.
    """
    return -127 if polytope_law(engine) else 127


def _cell_values(engine, field, frame, tab, cells, present, owners=False):
    """(f, g) int16 (k, n^3) quantised phi_uncut and phi_pia of source cells (lattice_fields' rules).

    Under the label boundary (``_LabelTable``) a vacant cell (unlabelled, or a cell of a displaced exposure
    body) takes the vacant rules of ``surgical_label_boundary``; the carriers' cells must be among ``cells``
    (``_with_carriers``). ``owners``: also return the owner (cell, bit) of every point (k, n^3) int64: the point
    itself, or a carried vacant point's carrier.
    """
    labels = engine.scene.labels.ravel()
    cells = np.asarray(cells, dtype=np.int64)
    f = np.full((len(cells), frame.count), unlabelled_uncut(engine), dtype=np.int16)
    g = np.full((len(cells), frame.count), -127, dtype=np.int16)
    labelled = labels[cells] > 0
    label = isinstance(tab, _LabelTable)
    if label:
        displaced = label_boundary.displaced_cells(engine)
        if len(displaced):
            labelled &= ~np.isin(cells, displaced)
    if labelled.any():
        sources = cells[labelled].tolist()
        _, _, values = tab.info(sources)
        g[labelled] = values
        stored = uncut_values(field, sources, frame.count).astype(np.int16)
        emptied = np.isin(cells[labelled], np.asarray(field['emptied'], dtype=np.int64))
        kept = np.asarray([c in present for c in sources], dtype=bool) | emptied
        f[labelled] = np.where(kept[:, None], stored, -127)
    owner_cell = owner_bit = None
    if owners:
        owner_cell = np.repeat(cells[:, None], frame.count, axis=1)
        owner_bit = np.repeat(np.arange(frame.count, dtype=np.int64)[None], len(cells), axis=0)
    if label and (~labelled).any():
        _vacant_values(engine, field, frame, tab, cells, labelled, f, g, owner_cell, owner_bit)
    if owners:
        return f, g, owner_cell, owner_bit
    return f, g


def _vacant_values(engine, field, frame, tab, cells, labelled, f, g, owner_cell, owner_bit):
    """Fill the vacant rows of ``_cell_values`` (surgical_label_boundary): g, f = min(stored, f(carrier))."""
    n = frame.n
    vacant = np.flatnonzero(~labelled)
    rows = tab.vacant(cells[vacant].tolist())
    skin = [r for r, held in zip(vacant.tolist(), rows) if held is not None]
    if not skin:
        return
    skin = np.asarray(skin, dtype=np.int64)
    held = [h for h in rows if h is not None]
    gv = np.stack([h[0] for h in held]).astype(np.int16)
    carrier = np.stack([h[1] for h in held]).astype(np.int64)
    stored = uncut_values(field, cells[skin].tolist(), frame.count).astype(np.int16)
    g[skin] = gv
    value = np.where(carrier == label_boundary.NO_CARRIER, -127, stored)
    carried = carrier >= 0
    if carried.any():
        r, b = np.nonzero(carried)
        local = np.column_stack(np.unravel_index(b, (n, n, n)))
        ijk = np.column_stack(np.unravel_index(cells[skin][r], frame.shape))
        q = ijk * n + local + label_boundary.STENCIL[carrier[r, b]]
        q_cell = np.ravel_multi_index((q // n).T, frame.shape)
        rem = q % n
        q_bit = (rem[:, 0] * n + rem[:, 1]) * n + rem[:, 2]
        order = np.argsort(cells, kind='stable')
        position = np.searchsorted(cells[order], q_cell)
        if np.any(position >= len(cells)) or np.any(cells[order][np.minimum(position, len(cells) - 1)] != q_cell):
            raise AssertionError('LABEL_BOUNDARY_CARRIER_NOT_GATHERED')
        q_row = order[position]
        value[r, b] = np.minimum(value[r, b], f[q_row, q_bit])
        if owner_cell is not None:
            owner_cell[skin[r], b] = q_cell
            owner_bit[skin[r], b] = q_bit
    f[skin] = value


def _vacant_mask(engine, cells):
    """Vacant source cells under the label boundary: unlabelled, or cells of a displaced exposure body."""
    cells = np.asarray(cells, dtype=np.int64)
    vacant = engine.scene.labels.ravel()[cells] == 0
    displaced = label_boundary.displaced_cells(engine)
    if len(displaced):
        vacant |= np.isin(cells, displaced)
    return vacant


def _neighbours(shape, cells):
    """The 26 raster neighbours of each cell (sorted unique, inside the grid)."""
    cells = np.asarray(cells, dtype=np.int64)
    if not len(cells):
        return cells
    span = np.arange(-1, 2)
    around = np.stack(np.meshgrid(span, span, span, indexing='ij'), -1).reshape(-1, 3)
    ijk = np.column_stack(np.unravel_index(cells, shape))
    near = (ijk[:, None, :] + around[None]).reshape(-1, 3)
    near = near[np.all((near >= 0) & (near < np.asarray(shape)), axis=1)]
    return np.unique(np.ravel_multi_index(near.T, shape))


def _with_carriers(engine, frame, cells):
    """``cells`` and the labelled raster neighbours of its vacant cells (every possible carrier cell), sorted."""
    cells = np.asarray(cells, dtype=np.int64)
    vacant = cells[_vacant_mask(engine, cells)]
    if not len(vacant):
        return np.unique(cells)
    near = _neighbours(frame.shape, vacant)
    # Carriers are labelled cells outside every exposure body: a displaced body's labelled cell is vacant itself.
    near = near[~_vacant_mask(engine, near)]
    return np.union1d(cells, near)


def _cube_cells(engine, frame, candidates):
    """The cells whose lattice cubes a gather enumerates: the candidates and, under the label boundary, their
    vacant raster neighbours (a carried point lies within one cell of its carrier)."""
    near = _neighbours(frame.shape, candidates)
    return np.union1d(candidates, near[_vacant_mask(engine, near)])


@contextmanager
def polytope_scope(engine, a, b, reach):
    """Within the block, polytope queries contained in the capsule (a, b, reach) read one gathered set.

    Only valid while the material does not change (no carve inside the block).
    A query capsule lies inside the scope capsule when both its end balls do (both
    are convex), and it returns the scope's polytopes whose bound comes within its
    reach, the same filter as a direct query.
    """
    if not polytope_law(engine):
        yield
        return
    previous = engine.__dict__.get('_polytope_scope')
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    engine.__dict__['_polytope_scope'] = (a, b, float(reach), polytopes(engine, a, b, reach))
    try:
        yield
    finally:
        if previous is None:
            engine.__dict__.pop('_polytope_scope', None)
        else:
            engine.__dict__['_polytope_scope'] = previous


def _inside(scope, a, b, reach):
    """The scope's polytopes whose bound comes within ``reach`` of a-b, or None when a-b is not inside it."""
    sa, sb, sreach, polys = scope
    room = sreach - reach
    if room < 0. or rf.segment_distance_squared(np.stack((a, b)), sa, sb).max() > room * room:
        return None
    return polys.take(np.sqrt(rf.segment_distance_squared(polys.centres, a, b)) - polys.radii <= reach) \
        if len(polys) else polys


def _scoped(engine, a, b, reach, holder=None):
    scope = engine.__dict__.get('_polytope_scope')
    if scope is not None:
        found = _inside(scope, a, b, reach)
        if found is not None:
            return found
    memo = engine.__dict__.get('_polytope_gathers')
    exact, contained = _memo_selected(), not reference_paths.use_reference(TICK_GATHER)
    if memo is None or not (exact or contained) or not _same_token(memo[0], _token(engine, holder)):
        return None
    if exact:
        key = _capsule_key(a, b, reach)
        for entry in memo[1]:
            if entry[0] == key:
                return entry[1][3]                       # the same set a direct gather of this capsule returned
    if contained:
        # Only a substep's gather (``gather_tick``) serves capsules inside it, with the scope's filter.
        for entry in memo[1]:
            found = _inside(entry[1], a, b, reach) if entry[2] else None
            if found is not None:
                return found
    return None


# RESECTIONLAB_REFERENCE_PATHS names: ``material-polytope-tick`` stops reading a gather for a capsule inside it
# (one gather per substep); ``material-polytope-memo`` stops returning the gather of an identical capsule.
TICK_GATHER = 'material-polytope-tick'
MEMO = 'material-polytope-memo'
# ``material-memo-token`` computes the material token at every read and write of the held gathers of one query
# instead of once per query.
MEMO_TOKEN = 'material-memo-token'
_MEMO_ENTRIES = 8


def material_changed(engine):
    """Writers of the material (carve, front, reconcile, sub-sample removal) end every held gather."""
    engine.__dict__['_material_epoch'] = engine.__dict__.get('_material_epoch', 0) + 1


def _material_token(engine):
    """What ``polytopes`` reads, by identity: state, field, material writes, owner map and cut transport.

    A rollback replaces ``engine.state``; the occupancy owner and the cut transport are replaced, never
    mutated, when removal, holds, fragments or deformation change; the field's own writers call
    ``material_changed``.
    """
    from . import surgical_tissue_mechanics_v3 as mechanics
    # The builder selection is part of the token, so a reference build never reads a native one.
    field = rf.state(engine)
    epoch = (getattr(field.store, 'stamp', field.store.serial) if type(field) is MaterialField
             else engine.__dict__.get('_material_epoch', 0))
    return (engine.state, field, epoch,
            engine.occupancy(), mechanics.cut_transport(engine), reference_paths.use_reference(POLYTOPE_BUILDER))


def _token(engine, holder):
    """The material token, computed once per query through ``holder`` (a dict, or None for a fresh token).

    A query's gather writes nothing, so the token is the same object tuple before and after it; a held token
    that went stale could only miss, since a read compares it with a fresh token by identity.
    """
    if holder is None or reference_paths.use_reference(MEMO_TOKEN):
        return _material_token(engine)
    if 'token' not in holder:
        holder['token'] = _material_token(engine)
    return holder['token']


def _same_token(held, now):
    """Objects by identity (the held token keeps them alive, so an id is never reused); epoch and builder by value."""
    return (all(held[i] is now[i] for i in (0, 1, 3, 4)) and held[2] == now[2] and held[5] == now[5])


def _memo_selected():
    """Identical capsules share one held set, unless ``material-polytope-memo`` is selected. Selecting
    the Python builder (``material-polytope-builder``) also builds every query directly: its differential
    tests compare direct builds of states they edit in place, outside the material writers."""
    return not (reference_paths.use_reference(MEMO) or reference_paths.use_reference(POLYTOPE_BUILDER))


def _capsule_key(a, b, reach):
    return (np.asarray(a, dtype=float).tobytes(), np.asarray(b, dtype=float).tobytes(), float(reach))


def _remember(engine, a, b, reach, polys, contains=False, holder=None):
    """Hold a direct gather for the current material token (a few capsules, the oldest dropped first).

    Later queries under the same token read it: an identical capsule gets this very set (memo); when
    ``contains`` (a substep's gather), a capsule inside it gets the scope's filtered subset (``_inside``),
    which may hold more polytopes than a direct gather of that capsule. The set is frozen: callers must
    not mutate it.
    """
    if not (_memo_selected() or (contains and not reference_paths.use_reference(TICK_GATHER))):
        return polys
    token = _token(engine, holder)
    memo = engine.__dict__.get('_polytope_gathers')
    if memo is None or not _same_token(memo[0], token):
        memo = engine.__dict__['_polytope_gathers'] = (token, [])
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    key = _capsule_key(a, b, reach)
    memo[1][:] = [entry for entry in memo[1] if entry[0] != key]
    memo[1].append((key, (a, b, float(reach), polys.freeze()), contains))
    del memo[1][:-_MEMO_ENTRIES]
    return polys


def gather_tick(engine, a, b, reach):
    """pia-clipped-v3: gather once for one substep (contact stop, swept contacts and the apply pose scope).

    The gather is held like any direct gather (``_remember``) and also serves later queries inside the
    capsule (a, b, reach) while the material token is unchanged. Returns the gathered set.
    """
    holder = {}
    return _remember(engine, a, b, reach, polytopes(engine, a, b, reach, _holder=holder), contains=True, holder=holder)


def polytopes(engine, a, b, reach, *, sources=None, _holder=None):
    """The v3 material polytopes whose bound may come within ``reach`` of the segment a-b (current geometry).

    Candidate owners are the raster owners of the segment's cover and the
    cut-transport owners near it (``gather``'s rule), restricted to ``sources``
    when given. Polytopes are kept per owner (the lattice sample of the
    polytope's tetrahedron with the largest ``min(f, g)``).

    Without ``sources`` a query is answered from a held gather of the same material token when one
    serves it (``_scoped``), and a direct gather is held for later queries (``_remember``).
    """
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if sources is not None:
        return _gather(engine, a, b, reach, sources)
    holder = {} if _holder is None else _holder
    scoped = _scoped(engine, a, b, float(reach), holder)
    if scoped is not None:
        return scoped
    return _remember(engine, a, b, reach, _gather(engine, a, b, reach, None), holder=holder)


def _gather(engine, a, b, reach, sources):
    """A direct gather (``polytopes`` without held sets)."""
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n, count = frame.n, frame.count
    tab = _table(engine, n)
    shape = np.asarray(frame.shape, dtype=np.int64)
    labels = engine.scene.labels.ravel()
    background = _lattice_background(engine)
    if not reference_paths.use_reference(POLYTOPE_BUILDER):
        from . import surgical_material_native as native
        if background is not None:
            native.note_field_fallback('background-shift-polytope-map')
        else:
            built = native.polytopes(engine, a, b, reach, sources=sources)
            if built is not None:
                return built
    # A polytope lies within one lattice cube of its owner's sample: widen the owner cover by that.
    h = float(np.max(frame.spacing)) / n
    bound = background.motion_bound_mm if background is not None else 0.
    cover = np.sort(np.asarray(engine.cells(a, b, reach + math.sqrt(3.) * h + bound), dtype=np.int64))
    spatial, owners = rf._pairs(engine, cover)
    transport, patch, near = rf._cut_transport(engine, field, a, b, reach, edited_only=False)
    location = {}
    for cell, owner in zip(spatial, owners):
        location.setdefault(owner, cell)
    candidates = set(o for o in owners if labels[o]) | set(int(c) for c in np.asarray(near).tolist() if labels[int(c)])
    if sources is not None:
        candidates &= set(int(s) for s in sources)
    empty = Polytopes(np.empty(0), np.empty(0), np.empty(0), np.empty((0, 1, 3)), np.empty(0))
    if not candidates:
        return empty
    candidates = np.asarray(sorted(candidates), dtype=np.int64)
    label = isinstance(tab, _LabelTable)
    # Every lattice cube that has a corner in a candidate cell (under the label boundary, or in a vacant
    # neighbour of one: a carried point is owned by a candidate).
    ijk = np.column_stack(np.unravel_index(_cube_cells(engine, frame, candidates) if label else candidates,
                                           frame.shape))
    span = np.arange(-1, n)
    local = np.stack(np.meshgrid(span, span, span, indexing='ij'), -1).reshape(-1, 3)
    lattice = shape * n
    corner0 = (ijk[:, None, :] * n + local[None]).reshape(-1, 3)
    corner0 = corner0[np.all((corner0 >= 0) & (corner0 + 1 < lattice), axis=1)]
    corner0 = np.unique(np.ravel_multi_index(corner0.T, lattice))
    corner0 = np.column_stack(np.unravel_index(corner0, lattice))
    location = _location_arrays(location) if background is None else None
    if location is None:
        # Cubes whose mapped centre is farther than reach + half a cube diagonal (+ twice the
        # transport's motion bound, the largest relative motion inside a cube) cannot come within reach.
        if transport is not None and len(patch):
            bound = max(bound, float(transport.motion_bound_mm))
        centres = _map_lattice_points(engine, frame, corner0 + .5, transport, patch, None)
        slack = reach + .5 * math.sqrt(3.) * h + 2. * bound + 1e-9
        corner0 = corner0[rf.segment_distance_squared(centres, a, b) <= slack * slack]
        if not len(corner0):
            return empty
    corners = corner0[:, None, :] + _CUBE_OFFSETS[None]                       # (Q, 8, 3) lattice points
    cells_of = np.ravel_multi_index((corners // n).reshape(-1, 3).T, frame.shape).reshape(-1, 8)
    rem = corners % n
    bits = (rem[..., 0] * n + rem[..., 1]) * n + rem[..., 2]
    needed = np.unique(cells_of)
    if label:
        needed = _with_carriers(engine, frame, needed)
    inverse = np.searchsorted(needed, cells_of)
    owners_near = set()
    for row in rf._cell_owners(engine.occupancy(), needed.tolist(), rf.values_many(engine.occupancy(), needed).tolist()):
        owners_near.update(row)
    owners_near.update(candidates.tolist())
    f_rows, g_rows, owner_rows, owner_bits = _cell_values(engine, field, frame, tab, needed, owners_near, owners=True)
    F = f_rows[inverse, bits].astype(np.int64)
    G = g_rows[inverse, bits].astype(np.int64)
    # The owner (cell, bit) of each corner: itself, or a carried vacant point's carrier.
    cells_of, bits = owner_rows[inverse, bits], owner_bits[inverse, bits]
    some = (F > 0).any(axis=1) & (G > 0).any(axis=1)
    corners, cells_of, bits, F, G = corners[some], cells_of[some], bits[some], F[some], G[some]
    if not len(F):
        return empty
    interior = ((F > 0) & (G > 0)).all(axis=1)
    rows_owner, rows_bit, rows_vertices, rows_counts, rows_nearest = [], [], [], [], []
    score = np.minimum(F, G)
    if interior.any():
        best = np.argmax(score[interior], axis=1)
        pick = np.arange(int(interior.sum()))
        rows_owner.append(cells_of[interior][pick, best])
        rows_bit.append(bits[interior][pick, best])
        rows_vertices.append(corners[interior].astype(float))
        rows_counts.append(np.full(int(interior.sum()), 8, dtype=np.int64))
    boundary_cubes = ~interior
    if boundary_cubes.any():
        TF = F[boundary_cubes][:, _CUBE_TETS].reshape(-1, 4)
        TG = G[boundary_cubes][:, _CUBE_TETS].reshape(-1, 4)
        TX = corners[boundary_cubes][:, _CUBE_TETS].reshape(-1, 4, 3).astype(float)
        TC = cells_of[boundary_cubes][:, _CUBE_TETS].reshape(-1, 4)
        TB = bits[boundary_cubes][:, _CUBE_TETS].reshape(-1, 4)
        live = (TF > 0).any(axis=1) & (TG > 0).any(axis=1)
        TF, TG, TX, TC, TB = TF[live], TG[live], TX[live], TC[live], TB[live]
        lam, valid = _tet_vertices(TF, TG)
        counts = valid.sum(axis=1)
        keep = counts > 0
        lam, valid, TX, TC, TB, counts = lam[keep], valid[keep], TX[keep], TC[keep], TB[keep], counts[keep]
        TS = np.minimum(TF, TG)[keep]
        # Owner: the corner with g > 0 and the largest min(f, g).
        best = np.argmax(np.where(TG[keep] > 0, TS, np.iinfo(np.int64).min), axis=1)
        pick = np.arange(len(best))
        order = np.argsort(~valid, axis=1, kind='stable')
        lam = np.take_along_axis(lam, order[..., None], axis=1)
        width = int(counts.max()) if len(counts) else 1
        lam = lam[:, :width]
        filled = np.arange(width)[None, :] < counts[:, None]
        lam = np.where(filled[..., None], lam, lam[:, :1])
        rows_owner.append(TC[pick, best])
        rows_bit.append(TB[pick, best])
        rows_vertices.append(np.einsum('tvc,tcd->tvd', lam, TX))
        rows_counts.append(counts.astype(np.int64))
    width = max(v.shape[1] for v in rows_vertices)
    owner = np.concatenate(rows_owner)
    bit = np.concatenate(rows_bit)
    points = np.concatenate([_pad(v, width) for v in rows_vertices])
    counts = np.concatenate(rows_counts)
    chosen = np.isin(owner, candidates)
    owner, bit, points, counts = owner[chosen], bit[chosen], points[chosen], counts[chosen]
    if not len(owner):
        return empty
    world = _map_lattice_points(engine, frame, points.reshape(-1, 3), transport, patch, location)
    world = world.reshape(points.shape)
    codes = rf._kind_table(engine)[labels[owner]]
    result = Polytopes(owner, bit, codes, world, counts)
    # Keep the polytopes whose bound may come within reach of the segment.
    near_enough = np.sqrt(rf.segment_distance_squared(result.centres, a, b)) - result.radii <= reach
    return result.take(near_enough)


def _location_arrays(location):
    """Sorted (owners, raster cells) of the owners that sit away from their own cell, or None."""
    moved = sorted((int(k), int(v)) for k, v in location.items() if int(k) != int(v))
    if not moved:
        return None
    return np.asarray([k for k, _ in moved], dtype=np.int64), np.asarray([v for _, v in moved], dtype=np.int64)


def _map_lattice_points(engine, frame, points, transport, patch, location):
    """RAS position of lattice points (sub-sample lattice coordinates): the pia-clipped-v3 lattice map.

    ``location`` is None or ``_location_arrays``: owners drawn at another raster cell. See ``lattice_map``.
    """
    return lattice_map(frame, points, transport, patch, location, polytope_law(engine),
                       background=_lattice_background(engine, transport))


def _lattice_background(engine, transport=None):
    background = getattr(transport, 'background', None)
    if background is not None:
        return background
    from . import surgical_tissue_mechanics_v3 as mechanics
    if mechanics.background_shift_phase(engine.state.get(mechanics.FIELD, {})) is None:
        return None
    from .surgical_brain_shift import active_map
    return mechanics.background_shift(engine, active_map(engine))


# ``material-transport-native`` runs the lattice map in Python (``lattice_map_reference``) instead of the native
# kernel ``_material_cpp.lattice_map``.
TRANSPORT_NATIVE = 'material-transport-native'


def _transport_kernel(name):
    """The qualified native kernel ``name`` of ``_material_cpp``, or None (reference, not built, older binary)."""
    if reference_paths.use_reference(TRANSPORT_NATIVE):
        return None
    from . import surgical_material_native as material_native
    return material_native.kernel(name)


def _plain_transport(transport):
    """Whether the legacy native lattice map can evaluate this transport's complete law."""
    from . import surgical_tissue_mechanics_v3 as mechanics
    return type(transport) is mechanics.CutBoundaryTransport and getattr(transport, 'background', None) is None


_EMPTY_SPLIT = (np.empty(0, np.int64), np.empty((0, 0, 0, 0), np.int64), np.empty((0, 0), np.int64))


def _split_arrays(transport):
    """C-contiguous int64 block indices, piece labels and piece rows for the native map."""
    if transport._split is None:
        return _EMPTY_SPLIT
    return tuple(np.ascontiguousarray(array, dtype=np.int64) for array in transport._split)


def lattice_map(frame, points, transport, patch, location, follow, *, background=None):
    """The pia-clipped-v3 lattice map of ``points`` (M, 3) in sub-sample lattice coordinates, (M, 3) RAS.

    Row-independent by definition: the map of a lattice point is a function of that point, its owner and the
    owner's location only (each operation one IEEE operation in a fixed order, no fused multiply-add, no matrix
    product whose rows depend on the batch), so the same point maps to the same bits in every gather and the
    native kernel equals the Python reference (``lattice_map_reference``) bit for bit.
    """
    points = np.ascontiguousarray(points, dtype=np.float64).reshape(-1, 3)
    patch = np.unique(np.asarray(patch, dtype=np.int64)) if transport is not None else np.empty(0, np.int64)
    if background is None:
        background = getattr(transport, 'background', None)
    if background is not None:
        # MapContext and the legacy lattice kernel lack this declared law.
        return lattice_map_reference(frame, points, transport, patch, location, follow, background=background)
    kernel = _transport_kernel('lattice_map') if transport is None or _plain_transport(transport) else None
    if kernel is None:
        from . import surgical_material_native as material_native
        if reference_paths.use_reference(TRANSPORT_NATIVE):
            reason = 'reference-path'
        elif transport is not None and not _plain_transport(transport):
            reason = 'other-type'
        else:
            reason = 'unavailable'
        material_native.note_transport_reference(reason)
        return lattice_map_reference(frame, points, transport, patch, location, follow)
    keys, cells = location if location is not None else (np.empty(0, np.int64), np.empty(0, np.int64))
    if transport is None or not len(patch):
        empty = np.empty(0, np.int64)
        return kernel(points, int(frame.n), np.asarray(frame.shape, dtype=np.int64), frame.affine[:3], keys, cells,
                      frame.affine[:3], empty, empty, np.empty((0, 3)), 1., np.empty((0, 8, 3)), empty, bool(follow))
    split_block, split_labels, split_rows = _split_arrays(transport)
    return kernel(points, int(frame.n), np.asarray(frame.shape, dtype=np.int64), frame.affine[:3], keys, cells,
                  np.asarray(transport.affine, dtype=np.float64)[:3], transport.owner_ids, transport.owner_elements,
                  transport.element_low, float(transport.cells_per_element), transport.corners, patch, bool(follow),
                  split_block_of_row=split_block, split_labels=split_labels, split_rows=split_rows)


def affine_rows(x, affine):
    """((a0 * x0 + a1 * x1) + a2 * x2) + a3 per output axis, elementwise (the lattice map's affine)."""
    x = np.asarray(x, dtype=np.float64)
    out = np.empty((len(x), 3))
    for d in range(3):
        out[:, d] = ((x[:, 0] * affine[d, 0] + x[:, 1] * affine[d, 1]) + x[:, 2] * affine[d, 2]) + affine[d, 3]
    return out


def transport_rows_reference(transport, owners, index, *, retained_only=False):
    """``CutBoundaryTransport.points_ras`` in the lattice map's row-independent arithmetic: (RAS, supported).

    The affine of ``affine_rows``, the owner lookup and closed-element test of ``points_ras``, the trilinear weights
    of ``_corner_weights`` ((1 * f0) * f1) * f2, and the displacement w0 * c0 + w1 * c1 + ... + w7 * c7 summed left
    to right. A transport of another type (a test double) answers with its own ``points_ras``.
    """
    from . import surgical_tissue_mechanics_v3 as mechanics
    if type(transport) is not mechanics.CutBoundaryTransport:
        return transport.points_ras(owners, index)
    index = np.asarray(index, dtype=np.float64)
    owners = np.asarray(owners, dtype=np.int64)
    ras = affine_rows(index, transport.affine)
    supported = np.zeros(len(owners), dtype=bool)
    if not len(transport.owner_ids):
        return ras, supported
    rows = np.searchsorted(transport.owner_ids, owners).clip(0, len(transport.owner_ids) - 1)
    matched = np.flatnonzero(transport.owner_ids[rows] == owners)
    elements = transport.owner_elements[rows[matched]]
    t = (index[matched] - transport.element_low[elements]) / transport.cells_per_element
    inside = np.all((t >= 0.) & (t <= 1.), axis=1)
    if transport._split is not None:
        if retained_only:
            elements = mechanics.split_piece_rows(transport._split, elements, t, void='none')
            inside &= elements >= 0
        else:
            elements = transport.piece_elements(elements, t)
    accepted = matched[inside]
    weights = mechanics._corner_weights(t[inside])
    corners = transport.corners[elements[inside]]
    displacement = weights[:, 0, None] * corners[:, 0]
    for c in range(1, 8):
        displacement = displacement + weights[:, c, None] * corners[:, c]
    ras[accepted] = ras[accepted] + displacement
    supported[accepted] = True
    return ras, supported


# Offsets of the 26 raster neighbours of a cell.
_NEIGHBOURS = np.array([o for o in np.ndindex(3, 3, 3) if o != (1, 1, 1)], dtype=np.int64) - 1


def follow_reference(shape, patch, owner, voxel):
    """The follow rule of points whose owner is not a patch owner (part of ``lattice_map_reference``).

    Among the 26 raster neighbours of the owner that are in ``patch`` (sorted ids), the one whose cell box is
    nearest by (g0 * g0 + g1 * g1) + g2 * g2; ties go to the lower cell id (the columns are in raster order and
    argmin keeps the first). Returns (rows that have such a neighbour, the neighbour, the point clamped into its box).
    """
    shape = np.asarray(shape, dtype=np.int64)
    grid = tuple(int(x) for x in shape)
    cells_u, row_of = np.unique(owner, return_inverse=True)
    near_u = np.column_stack(np.unravel_index(cells_u, grid))[:, None, :] + _NEIGHBOURS[None]
    valid_u = ((near_u >= 0) & (near_u < shape)).all(axis=2)
    ids_u = np.where(valid_u, np.ravel_multi_index(np.clip(near_u, 0, shape - 1).reshape(-1, 3).T, grid)
                     .reshape(near_u.shape[:2]), -1)
    eligible_u = valid_u & np.isin(ids_u, patch)
    rows = np.flatnonzero(eligible_u.any(axis=1)[row_of])
    if not len(rows):
        return rows, np.empty(0, dtype=np.int64), np.empty((0, 3))
    row_of = row_of[rows]
    near, cells, eligible = near_u[row_of], ids_u[row_of], eligible_u[row_of]
    gap = np.maximum(np.abs(voxel[rows][:, None, :] - near) - .5, 0.)
    distance = np.where(eligible, gap[..., 0] * gap[..., 0] + gap[..., 1] * gap[..., 1] + gap[..., 2] * gap[..., 2],
                        np.inf)
    order = np.argmin(distance, axis=1)
    pick = np.arange(len(rows))
    chosen, cube = cells[pick, order], near[pick, order]
    return rows, chosen, np.clip(voxel[rows], cube - .5, cube + .5)


def lattice_map_reference(frame, points, transport, patch, location, follow, *, background=None):
    """Python reference of ``_material_cpp.lattice_map`` (see ``lattice_map``).

    A lattice point's voxel coordinates (x + 0.5) / n - 0.5 and owner (the cell of its nearest lattice sample);
    the location shift of an owner drawn at another raster cell; the frame affine (``affine_rows``). A patch
    owner's point takes the owner's transport (``transport_rows_reference``) where supported and finite. Under
    pia-clipped-v3 (``follow``) a point owned outside the patch takes the displacement of its nearest patch
    neighbour (``follow_reference``) evaluated at the point clamped into that neighbour's cell, so the drawn
    surface and the collision polytopes do not tear at the patch edge.

    Background shift revision 1 maps unbound points in the fixed source field. An owned point uses its
    retained piece's composed map. Raster claims and neighbouring pieces do not supply displacement.
    """
    n = int(frame.n)
    shape = tuple(int(v) for v in frame.shape)
    points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    voxel = (points + .5) / n - .5
    nearest = np.clip(np.rint(points).astype(np.int64), 0, np.asarray(shape) * n - 1)
    owner = np.ravel_multi_index((nearest // n).T, shape)
    if background is None:
        background = getattr(transport, 'background', None)
    if background is not None:
        world = affine_rows(voxel, frame.affine)
        unbound = np.ones(len(voxel), dtype=bool)
        if transport is not None and len(patch):
            moving = np.flatnonzero(np.isin(owner, patch))
            mapped, support = transport_rows_reference(transport, owner[moving], voxel[moving], retained_only=True)
            accepted = np.asarray(support, dtype=bool) & np.isfinite(mapped).all(axis=1)
            world[moving[accepted]] = mapped[accepted]
            unbound[moving[accepted]] = False
        world[unbound] += background.displacement_mm(voxel[unbound])
        return world
    shifted = voxel.copy()
    if location is not None and len(location[0]):
        keys, cells = location
        at = np.searchsorted(keys, owner).clip(0, len(keys) - 1)
        moved = np.where(keys[at] == owner, cells[at], owner)
        differs = moved != owner
        if differs.any():
            delta = (np.column_stack(np.unravel_index(moved[differs], shape))
                     - np.column_stack(np.unravel_index(owner[differs], shape)))
            shifted[differs] = voxel[differs] + delta
    world = affine_rows(shifted, frame.affine)
    if transport is None or not len(patch):
        return world
    patch = np.unique(np.asarray(patch, dtype=np.int64))
    inside = np.isin(owner, patch)
    moving = np.flatnonzero(inside)
    if moving.size:
        mapped, support = transport_rows_reference(transport, owner[moving], voxel[moving])
        ok = np.asarray(support, dtype=bool) & np.isfinite(mapped).all(axis=1)
        world[moving[ok]] = mapped[ok]
    rest = np.flatnonzero(~inside)
    if not rest.size or not follow:
        return world
    rows, chosen, clamped = follow_reference(shape, patch, owner[rest], voxel[rest])
    if not len(rows):
        return world
    mapped, support = transport_rows_reference(transport, chosen, clamped)
    ok = np.asarray(support, dtype=bool) & np.isfinite(mapped).all(axis=1)
    displacement = mapped - affine_rows(clamped, frame.affine)
    target = rest[rows][ok]
    world[target] = world[target] + displacement[ok]
    return world


def basis(axis):
    """Deterministic orthonormal (u, v) perpendicular to a unit axis."""
    axis = np.asarray(axis, dtype=float)
    helper = np.eye(3)[int(np.argmin(np.abs(axis)))]
    u = np.cross(axis, helper)
    u = u / np.linalg.norm(u)
    return u, np.cross(axis, u)


# Scalar reference of the polytope tests (the native kernels repeat them operation for operation).

def _hull2(points):
    """Counter-clockwise convex hull of 2D points (monotone chain; collinear points dropped)."""
    unique = sorted(set(points))
    if len(unique) < 3:
        return unique

    def chain(ordered):
        result = []
        for p in ordered:
            while len(result) >= 2:
                o, q = result[-2], result[-1]
                if (q[0] - o[0]) * (p[1] - o[1]) - (q[1] - o[1]) * (p[0] - o[0]) <= 0.:
                    result.pop()
                else:
                    break
            result.append(p)
        return result
    lower = chain(unique)
    upper = chain(unique[::-1])
    return lower[:-1] + upper[:-1]


def _disc_meets(hull, rr):
    """Does the convex polygon (CCW hull, possibly a point or a segment) meet the disc r^2 <= rr at the origin?"""
    m = len(hull)
    for x, y in hull:
        if x * x + y * y <= rr:
            return True
    edges = m if m >= 3 else m - 1
    for i in range(max(edges, 0)):
        px, py = hull[i]
        qx, qy = hull[(i + 1) % m]
        dx, dy = qx - px, qy - py
        length = dx * dx + dy * dy
        t = 0.
        if length > 0.:
            t = -(px * dx + py * dy) / length
            t = 0. if t < 0. else (1. if t > 1. else t)
        cx, cy = px + t * dx, py + t * dy
        if cx * cx + cy * cy <= rr:
            return True
    if m >= 3:
        for i in range(m):
            px, py = hull[i]
            qx, qy = hull[(i + 1) % m]
            if (qx - px) * (-py) - (qy - py) * (-px) < 0.:
                return False
        return True
    return False


def _section_meets(xs, ys, zs, z0, z1, rin, rout):
    """Does the hull of the points, cut to z0 <= z <= z1, meet rin <= r <= rout (rin <= 0: no inner bound)?"""
    k = len(zs)
    section = []
    for i in range(k):
        if z0 <= zs[i] <= z1:
            section.append((xs[i], ys[i]))
    for i in range(k):
        zi = zs[i]
        for j in range(i + 1, k):
            zj = zs[j]
            for c in (z0, z1):
                if (zi < c < zj) or (zj < c < zi):
                    t = (c - zi) / (zj - zi)
                    section.append((xs[i] + t * (xs[j] - xs[i]), ys[i] + t * (ys[j] - ys[i])))
    if not section:
        return False
    if rin > 0.:
        largest = 0.
        for x, y in section:
            value = x * x + y * y
            if value > largest:
                largest = value
        if largest < rin * rin:
            return False
    return _disc_meets(_hull2(section), rout * rout)


def _local(vertices, count, face, axis, u, v):
    f0, f1, f2 = face
    a0, a1, a2 = axis
    u0, u1, u2 = u
    v0, v1, v2 = v
    xs, ys, zs = [], [], []
    for i in range(count):
        p0, p1, p2 = vertices[i]
        d0, d1, d2 = p0 - f0, p1 - f1, p2 - f2
        zs.append((d0 * a0 + d1 * a1) + d2 * a2)
        xs.append((d0 * u0 + d1 * u1) + d2 * u2)
        ys.append((d0 * v0 + d1 * v1) + d2 * v2)
    return xs, ys, zs


def _sphere_clear(centre, radius, face, axis, u, v, z0, z1, rin, rout):
    """The polytope's bounding sphere misses the solid of revolution rin <= r <= rout, z0 <= z <= z1."""
    xs, ys, zs = _local((centre,), 1, face, axis, u, v)
    z, r = zs[0], math.sqrt(xs[0] * xs[0] + ys[0] * ys[0])
    dz = max(z - z1, 0.) + max(z0 - z, 0.)
    dr = max(r - rout, 0.)
    if rin > 0.:
        dr = max(dr, rin - r)
    return math.sqrt(dz * dz + dr * dr) > radius


def tube_touch_reference(vertices, counts, centres, radii, face, axis, u, v, z0, z1, rin, rout):
    """Per polytope: does its hull meet {rin <= r <= rout, z0 <= z <= z1} about ``axis`` from ``face``?"""
    out = np.zeros(len(counts), dtype=bool)
    face, axis, u, v = (tuple(float(x) for x in w) for w in (face, axis, u, v))
    for p in range(len(counts)):
        if _sphere_clear(tuple(centres[p].tolist()), float(radii[p]), face, axis, u, v, z0, z1, rin, rout):
            continue
        xs, ys, zs = _local(vertices[p].tolist(), int(counts[p]), face, axis, u, v)
        out[p] = _section_meets(xs, ys, zs, z0, z1, rin, rout)
    return out


def _triangle_distance_squared(p, a, b, c):
    """Squared distance from p to the triangle abc (Ericson's closest point, scalar)."""
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    ap = (p[0] - a[0], p[1] - a[1], p[2] - a[2])

    def dot(x, y):
        return (x[0] * y[0] + x[1] * y[1]) + x[2] * y[2]

    def at(origin, s, d1v, t, d2v):
        return (origin[0] + s * d1v[0] + t * d2v[0], origin[1] + s * d1v[1] + t * d2v[1],
                origin[2] + s * d1v[2] + t * d2v[2])
    d1, d2 = dot(ab, ap), dot(ac, ap)
    zero = (0., 0., 0.)
    if d1 <= 0. and d2 <= 0.:
        q = a
    else:
        bp = (p[0] - b[0], p[1] - b[1], p[2] - b[2])
        d3, d4 = dot(ab, bp), dot(ac, bp)
        cp = (p[0] - c[0], p[1] - c[1], p[2] - c[2])
        d5, d6 = dot(ab, cp), dot(ac, cp)
        vc = d1 * d4 - d3 * d2
        vb = d5 * d2 - d1 * d6
        va = d3 * d6 - d5 * d4
        if d3 >= 0. and d4 <= d3:
            q = b
        elif vc <= 0. and d1 >= 0. and d3 <= 0. and d1 - d3 != 0.:
            q = at(a, d1 / (d1 - d3), ab, 0., zero)
        elif d6 >= 0. and d5 <= d6:
            q = c
        elif vb <= 0. and d2 >= 0. and d6 <= 0. and d2 - d6 != 0.:
            q = at(a, 0., zero, d2 / (d2 - d6), ac)
        elif va <= 0. and d4 - d3 >= 0. and d5 - d6 >= 0. and (d4 - d3) + (d5 - d6) != 0.:
            w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
            bc = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
            q = at(b, w, bc, 0., zero)
        else:
            denominator = va + vb + vc
            if denominator == 0.:
                q = a
            else:
                q = at(a, vb / denominator, ab, vc / denominator, ac)
    e = (p[0] - q[0], p[1] - q[1], p[2] - q[2])
    return dot(e, e)


def _segment_distance_squared(p, a, b):
    """Squared distance from p to the segment a-b (scalar)."""
    e = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    d = (p[0] - a[0], p[1] - a[1], p[2] - a[2])
    denominator = (e[0] * e[0] + e[1] * e[1]) + e[2] * e[2]
    t = 0.
    if denominator > 0.:
        t = ((d[0] * e[0] + d[1] * e[1]) + d[2] * e[2]) / denominator
        t = 0. if t < 0. else (1. if t > 1. else t)
    w = (d[0] - t * e[0], d[1] - t * e[1], d[2] - t * e[2])
    return (w[0] * w[0] + w[1] * w[1]) + w[2] * w[2]


def _ball_meets(vertices, count, centre, rr):
    """Does the hull of the vertices meet the closed ball |x - centre|^2 <= rr (vertices, edges, faces)?"""
    pts = [tuple(vertices[i]) for i in range(count)]
    for p in pts:
        d = (p[0] - centre[0], p[1] - centre[1], p[2] - centre[2])
        if (d[0] * d[0] + d[1] * d[1]) + d[2] * d[2] <= rr:
            return True
    for i in range(count):
        for j in range(i + 1, count):
            if _segment_distance_squared(centre, pts[i], pts[j]) <= rr:
                return True
    for i in range(count):
        for j in range(i + 1, count):
            for k in range(j + 1, count):
                if _triangle_distance_squared(centre, pts[i], pts[j], pts[k]) <= rr:
                    return True
    return False


def capsule_touch_reference(vertices, counts, centres, radii, a, b, axis, u, v, length, radius):
    """Per polytope: does its hull meet the capsule a-b of ``radius`` (``axis`` the unit a->b, ``length`` |b-a|)?"""
    out = np.zeros(len(counts), dtype=bool)
    a, b, axis, u, v = (tuple(float(x) for x in w) for w in (a, b, axis, u, v))
    rr = radius * radius
    for p in range(len(counts)):
        if math.sqrt(_segment_distance_squared(tuple(centres[p].tolist()), a, b)) > radius + float(radii[p]):
            continue
        rows = vertices[p].tolist()
        count = int(counts[p])
        xs, ys, zs = _local(rows, count, a, axis, u, v)
        if _section_meets(xs, ys, zs, 0., length, 0., radius):
            out[p] = True
            continue
        out[p] = _ball_meets(rows, count, a, rr) or _ball_meets(rows, count, b, rr)
    return out


def tube_sweep_reference(vertices, counts, centres, radii, start, delta, axis, u, v, z0, z1, rin, rout, bisection):
    """(hit, t): the first fraction t of the translation ``delta`` at which a polytope meets the tube.

    The tube posed at ``start + t * delta`` meets a polytope exactly when the
    polytope swept back by ``-t * delta`` (hull of V and V - t delta) meets the
    tube at ``start``; that set grows with t, so the predicate is monotone and
    bisection returns the last free fraction (0 <= t < first contact).
    """
    start, delta = tuple(float(x) for x in start), tuple(float(x) for x in delta)
    axis, u, v = (tuple(float(x) for x in w) for w in (axis, u, v))
    span = math.sqrt((delta[0] * delta[0] + delta[1] * delta[1]) + delta[2] * delta[2])

    def touch(t):
        shift = (t * delta[0], t * delta[1], t * delta[2])
        for p in range(len(counts)):
            c = tuple(centres[p].tolist())
            centre = (c[0] - .5 * shift[0], c[1] - .5 * shift[1], c[2] - .5 * shift[2])
            if _sphere_clear(centre, float(radii[p]) + .5 * t * span, start, axis, u, v, z0, z1, rin, rout):
                continue
            count = int(counts[p])
            rows = vertices[p].tolist()[:count]
            rows = rows + [(q[0] - shift[0], q[1] - shift[1], q[2] - shift[2]) for q in rows]
            xs, ys, zs = _local(rows, 2 * count, start, axis, u, v)
            if _section_meets(xs, ys, zs, z0, z1, rin, rout):
                return True
        return False
    if not touch(1.):
        return False, 1.
    low, high = 0., 1.
    for _ in range(bisection):
        mid = (low + high) / 2
        if touch(mid):
            high = mid
        else:
            low = mid
    return True, low


def tube_touch(polys, face, axis, z0, z1, rin, rout):
    """Native-or-reference ``tube_touch_reference`` for a Polytopes set (bool per polytope)."""
    if not len(polys):
        return np.zeros(0, dtype=bool)
    u, v = basis(axis)
    from . import surgical_contact_native as native
    result = native.tube_touch(polys.vertices, polys.counts, polys.centres, polys.radii, face, axis, u, v,
                               float(z0), float(z1), float(rin), float(rout))
    if result is None:
        result = tube_touch_reference(polys.vertices, polys.counts, polys.centres, polys.radii, face, axis, u, v,
                                      float(z0), float(z1), float(rin), float(rout))
    return result


def capsule_touch(polys, a, b, radius):
    if not len(polys):
        return np.zeros(0, dtype=bool)
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    e = b - a
    length = float(np.sqrt((e[0] * e[0] + e[1] * e[1]) + e[2] * e[2]))
    axis = e / length if length > 0. else np.array([0., 0., 1.])
    u, v = basis(axis)
    from . import surgical_contact_native as native
    result = native.capsule_touch(polys.vertices, polys.counts, polys.centres, polys.radii, a, b, axis, u, v,
                                  length, float(radius))
    if result is None:
        result = capsule_touch_reference(polys.vertices, polys.counts, polys.centres, polys.radii, a, b, axis, u,
                                         v, length, float(radius))
    return result


def tube_sweep(polys, start, delta, axis, z0, z1, rin, rout, bisection):
    """Native-or-reference ``tube_sweep_reference``: (hit, last free fraction of the translation)."""
    if not len(polys):
        return False, 1.
    u, v = basis(axis)
    from . import surgical_contact_native as native
    start, delta = np.asarray(start, dtype=float), np.asarray(delta, dtype=float)
    result = native.tube_sweep(polys.vertices, polys.counts, polys.centres, polys.radii, start, delta, axis, u, v,
                               float(z0), float(z1), float(rin), float(rout), int(bisection))
    if result is None:
        result = tube_sweep_reference(polys.vertices, polys.counts, polys.centres, polys.radii, start, delta, axis,
                                      u, v, float(z0), float(z1), float(rin), float(rout), int(bisection))
    return result


def swept(polys, delta):
    """The polytopes swept back by ``-delta`` (a translation start -> start + delta): hull of V and V - delta.

    ``delta`` is one vector or one per polytope.
    """
    delta = np.asarray(delta, dtype=float)
    if not len(polys) or not np.any(delta):
        return polys
    v = polys.vertices
    shifted = v - (delta[:, None, :] if delta.ndim == 2 else delta)
    width = v.shape[1]
    # Pack each row's live vertices then their shifted copies: counts double.
    live = np.arange(width)[None, :] < polys.counts[:, None]
    order = np.argsort(~live, axis=1, kind='stable')
    v = np.take_along_axis(v, order[..., None], axis=1)
    shifted = np.take_along_axis(shifted, order[..., None], axis=1)
    rows = np.concatenate((v, shifted), axis=1)
    index = np.arange(2 * width)[None, :]
    counts = polys.counts
    source = np.where(index < counts[:, None], index, np.where(index < 2 * counts[:, None], index - counts[:, None] + width, 0))
    packed = np.take_along_axis(rows, source[..., None], axis=1)
    return Polytopes(polys.owners, polys.bits, polys.codes, packed, 2 * counts)
