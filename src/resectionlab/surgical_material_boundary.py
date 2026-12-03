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
import hashlib
import math

import numpy as np

from . import reference_paths
from . import surgical_removal_field as rf

LAW = 'pia-clipped-v1'
LAW_2 = 'pia-clipped-v2'
LAWS = (LAW, LAW_2)
RECORD_SCHEMA = 'resectionlab.material-boundary.v1'
VIEW_SCHEMA = 'resectionlab.material-boundary-view.v1'
VIEW_SCHEMA_2 = 'resectionlab.material-boundary-view.v2'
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
    """True under ``pia-clipped-v2`` (signed-distance carve front)."""
    return rf.material_boundary(engine) == LAW_2


def _front_field(field):
    return field['revision'] == rf.REVISION_2 and field['declaration'].get('materialBoundary') == LAW_2


def _uncut_words(values):
    """Pack int8 values (n^3, multiple of 4) into little-endian uint32 words as built-in ints."""
    return [int(v) for v in np.ascontiguousarray(values, dtype=np.int8).view('<u4').tolist()]


def uncut_values(field, sources, count):
    """phi_uncut (k, n^3) int8 of source cells: stored values, else +127 (no front within h/2)."""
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
    table = _table(engine, declaration['subSamplesPerAxis'], declaration['materialBoundary'])
    return {'schema': RECORD_SCHEMA, 'law': declaration['materialBoundary'], 'pialDigests': dict(held['digests']),
            'workingGridDigest': held['workingGridDigest'], 'clippedRegions': list(held['regions']),
            'pialDistanceQuantumMm': table.quantum, 'orientation': table.orientation}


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

    def status(self, cells):
        """The initial status of each source cell (``info``'s first array, without the masks)."""
        cells = [int(c) for c in cells]
        missing = [c for c in cells if c not in self.cells]
        if missing:
            self._compute(missing)
        entries = self.cells
        return [entries[c][0] for c in cells]

    def info(self, cells):
        """(status, mask (k, n^3) bool, quantised distance (k, n^3) int8) for source cells."""
        cells = [int(c) for c in cells]
        missing = [c for c in cells if c not in self.cells]
        if missing:
            self._compute(missing)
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


def _closest_points(p, triangles):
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


def _table(engine, n, law=None):
    if law is None:
        law = rf.material_boundary(engine)
    law = LAW_2 if law == LAW_2 else LAW
    key = (engine.scene.identity, n, law)
    table = _tables.get(key)
    if table is None or table.scene is not engine.scene:
        table = _tables[key] = _Table(engine.scene, n, law)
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
    masks = rf._masks(frame, field['cells'], sources)
    h = float(np.max(frame.spacing)) / frame.n
    rho = np.full(masks.shape, h / 2.)
    if field['revision'] != rf.REVISION_2 or field['declaration'].get('materialBoundary') not in LAWS:
        return masks, rho
    tab = _table(engine, frame.n)
    _, initial, values = tab.info(sources)
    edited = np.asarray([str(s) in field['cells'] for s in sources], dtype=bool)
    masks = np.where(edited[:, None], masks & initial, initial)
    if _front_field(field):
        values = np.minimum(values, uncut_values(field, sources, frame.count))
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
    outside = np.sqrt(np.maximum(r - front['radius'], 0.) ** 2 + np.maximum(z - reached, 0.) ** 2)
    inside = np.minimum(np.maximum(r - front['radius'], z - reached), 0.)
    signed = np.full((len(sweep.sources), z.shape[1]), np.inf)
    np.minimum.at(signed, unique, outside + inside)
    value = np.clip(np.rint(np.clip(signed, -clamp, clamp) / q), -127, 127).astype(np.int16)
    taken = np.zeros(value.shape, bool)
    taken[rows, columns] = True
    material = sweep.masks | taken  # material before this carve (carve cleared the taken bits)
    value = np.where(taken, np.minimum(value, 0), np.where(material, np.maximum(value, 1), value))
    # Rows of owners the tip does not fragment keep their front (they are not carved).
    value[~front['fragmentable']] = 127
    lowered = np.flatnonzero((value < 127).any(axis=1))
    if not lowered.size:
        return
    sources = sweep.sources[lowered].tolist()
    old = uncut_values(field, sources, value.shape[1]).astype(np.int16)
    new = np.minimum(old, value[lowered]).astype(np.int8)
    stored = field.setdefault(UNCUT, {})
    for row, source in enumerate(sources):
        if not np.array_equal(new[row], old[row]):
            stored[str(int(source))] = _uncut_words(new[row])


def check_front(engine):
    """v2 invariant: on every stored or edited cell, retained bits == (phi_uncut > 0) & initial material."""
    field = rf.state(engine)
    if not _front_field(field):
        return 0
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    cells = sorted(set(map(int, field['cells'])) | set(field['emptied']) | set(map(int, field.get(UNCUT, {}))))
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
    edits = sorted(set(map(int, field['cells'])) | set(field['emptied']) | set(engine.state['removed']))
    if not edits:
        return []
    shape = np.asarray(engine.scene.shape)
    spacing = np.asarray(engine.scene.spacing, dtype=float)
    reach = np.ceil(field['declaration']['bandMm'] / spacing).astype(int)
    index = np.column_stack(np.unravel_index(np.asarray(edits, dtype=np.int64), engine.scene.shape))
    near = set()
    grid = np.stack(np.meshgrid(*[np.arange(-r, r + 1) for r in reach], indexing='ij'), -1).reshape(-1, 3)
    within = np.linalg.norm(np.maximum(np.abs(grid) - 1, 0) * spacing, axis=1) <= field['declaration']['bandMm']
    grid = grid[within]
    for start in range(0, len(index), 4096):
        points = (index[start:start + 4096, None, :] + grid[None]).reshape(-1, 3)
        valid = np.all((points >= 0) & (points < shape), axis=1)
        near.update(np.ravel_multi_index(points[valid].T, engine.scene.shape).tolist())
    labels = engine.scene.labels.ravel()
    return sorted(c for c in near if labels[c])


def view(engine):
    """The additive viewer field ``materialBoundaryV1`` (contract section 3)."""
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    tab = _table(engine, frame.n)
    cells = band(engine)
    status, initial, values = tab.info(cells) if cells else (np.empty(0), np.zeros((0, frame.count), bool), None)
    masks, _ = current_masks_and_radii(engine, field, frame, cells) if cells else (np.zeros((0, frame.count)), None)
    removed = set(engine.state['removed'])
    labels = engine.scene.labels.ravel()
    front = _front_field(field)
    stored = field.get(UNCUT, {}) if front else {}
    rows = []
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
    result = {'schema': VIEW_SCHEMA_2 if front else VIEW_SCHEMA, 'materialBoundary': LAW_2 if front else LAW,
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
    present (removed whole, cleared) is carved (phi_uncut = -h/2); an unlabelled
    cell is outside the material (phi_pia = -h/2).
    """
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    tab = _table(engine, n)
    clamp, q = tab.clamp, tab.quantum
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
    labels = engine.scene.labels.ravel()
    labelled = labels[flat] > 0
    uncut = np.full((len(flat), frame.count), clamp)
    pia = np.full((len(flat), frame.count), -clamp)
    present = labelled & np.isin(flat, np.fromiter(owners_near, dtype=np.int64, count=len(owners_near)))
    if labelled.any():
        sources = flat[labelled].tolist()
        _, _, values = tab.info(sources)
        pia[labelled] = values.astype(float) * q
        stored = uncut_values(field, sources, frame.count).astype(float) * q
        # A cell the carve emptied keeps its stored front; one removed whole by
        # another mechanism (or cleared) is carved everywhere.
        kept = present[labelled] | np.isin(flat[labelled], field['emptied'])
        uncut[labelled] = np.where(kept[:, None], stored, -clamp)

    def block(values):
        return values.reshape(*box, n, n, n).transpose(0, 3, 1, 4, 2, 5).reshape(box[0] * n, box[1] * n, box[2] * n)
    owners = np.repeat(np.repeat(np.repeat(flat.reshape(box), n, 0), n, 1), n, 2)
    return block(uncut), block(pia), owners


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
