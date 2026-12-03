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
"""
from __future__ import annotations

import base64
import hashlib
import math

import numpy as np

from . import reference_paths
from . import surgical_removal_field as rf

LAW = 'pia-clipped-v1'
RECORD_SCHEMA = 'resectionlab.material-boundary.v1'
VIEW_SCHEMA = 'resectionlab.material-boundary-view.v1'
FULL, CLIPPED, EXTERIOR, UNKNOWN, FAR, NONPIAL_CROSSED = 0, 1, 2, 3, 4, 5
# unknown: a pial-region cell whose nearest pia is untrusted (kept whole);
# nonpial-crossed: a labelled cell of another region crossed by the pia (never clipped).
STATUS_NAMES = ('full', 'clipped', 'exterior', 'unknown', 'far', 'nonpial-crossed')
_NEAREST_CENTROIDS = 16
# RESECTIONLAB_REFERENCE_PATHS name: test each refined source's distances separately (the reference).
CONTACT_BATCH = 'material-contact-batch'

_tables = {}


def enabled(engine):
    return rf.material_boundary(engine) == LAW


def require_supported(engine):
    from . import surgical_pial_boundary as pial
    if pial.PROPERTY not in engine.state or pial.PROPERTY not in engine.scene.properties:
        raise ValueError('MATERIAL_BOUNDARY_REQUIRES_REGISTERED_PIA: sourcePialBoundaryV1 is not declared')
    pial._surface(engine.scene)


def initial_record(engine, declaration):
    """The small state record that fixes the initial material (no masks)."""
    from . import surgical_pial_boundary as pial
    held = engine.state[pial.PROPERTY]
    table = _table(engine, declaration['subSamplesPerAxis'])
    return {'schema': RECORD_SCHEMA, 'law': LAW, 'pialDigests': dict(held['digests']),
            'workingGridDigest': held['workingGridDigest'], 'clippedRegions': list(held['regions']),
            'pialDistanceQuantumMm': table.quantum, 'orientation': table.orientation}


class _Table:
    """Per-scene initial masks and quantised pial distances, computed lazily per cell."""

    def __init__(self, scene, n):
        from . import surgical_pial_boundary as pial
        self.scene, self.n, self.count = scene, n, n ** 3
        self.surface = pial._surface(scene)
        spacing = np.asarray(scene.spacing, dtype=float)
        self.h = float(spacing.max()) / n
        self.quantum = (self.h / 2.) / 127.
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
        limit = self.half_diagonal + self.h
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
            clamped = np.clip(signed, -self.h / 2., self.h / 2.)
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


def _table(engine, n):
    key = (engine.scene.identity, n)
    table = _tables.get(key)
    if table is None or table.scene is not engine.scene:
        table = _tables[key] = _Table(engine.scene, n)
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
    if field['revision'] != rf.REVISION_2 or field['declaration'].get('materialBoundary') != LAW:
        return masks, rho
    tab = _table(engine, frame.n)
    _, initial, values = tab.info(sources)
    edited = np.asarray([str(s) in field['cells'] for s in sources], dtype=bool)
    masks = np.where(edited[:, None], masks & initial, initial)
    rho = np.minimum(rho, np.maximum(values.astype(float), 0.) * tab.quantum)
    return masks, rho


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
    return {'removedSubSamples': field['removedSubSamples'], 'byLabel': by_label,
            'editedCells': len(edited), 'initialSubSamples': int(initial.sum())}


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
    rows = []
    for row, cell in enumerate(cells):
        mask = masks[row] & (cell not in removed)
        words = None if mask.all() else rf._pack(mask, frame.words)
        pia = None
        if status[row] in (CLIPPED, EXTERIOR, UNKNOWN) and values is not None and np.any(values[row] != 127):
            pia = base64.b64encode(values[row].astype(np.int8).tobytes()).decode('ascii')
        rows.append([int(cell), int(labels[cell]), words, pia])
    digest = 'sha256:' + hashlib.sha256(repr(rows).encode()).hexdigest()
    record = field['materialBoundaryV1']
    return {'schema': VIEW_SCHEMA, 'materialBoundary': LAW, 'sceneId': engine.scene.identity,
            'shape': list(frame.shape), 'affine': frame.affine.tolist(), 'subSamplesPerAxis': frame.n,
            'wordBits': rf.WORD_BITS, 'bitOrder': rf.BIT_ORDER, 'pialDistanceQuantumMm': tab.quantum,
            'pialDistanceEncoding': 'int8, value*q mm, positive inside material; clamp +-127',
            'bandMm': field['declaration']['bandMm'], 'bandDigest': digest, 'rows': rows,
            'pialDigests': record['pialDigests']}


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


def ledger(engine, cells):
    """Counts of each initial status among the given cells (analysis and reporting)."""
    status, masks, _ = _table(engine, rf.state(engine)['declaration']['subSamplesPerAxis']).info(cells)
    counts = {name: int(np.sum(status == code)) for code, name in enumerate(STATUS_NAMES)}
    counts['exteriorSubSamples'] = int(np.sum(~masks[status == EXTERIOR])) if len(cells) else 0
    counts['clippedSubSamples'] = int(np.sum(~masks[status == CLIPPED])) if len(cells) else 0
    return counts
