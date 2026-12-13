"""Fluid law revision 4: the liquid's container is the open space of the material field.

Opt-in, declared by ``fluidLawRevision: 4`` (``surgical_fluid_hydrostatic.configure``).
Revision 4 keeps revision 2's per-body hydrostatic fill-and-spill and first-order
settling (``surgical_fluid_hydrostatic``) and changes what holds the liquid,
how the ledger is booked and how suction takes it:

Container (what the renderer draws and contact uses)
----------------------------------------------------
* A sub-sample is **open** when it is not material under the declared field:
  the pia-clipped material (``materialBoundary`` pia-clipped-v1/v2) when
  declared, else the removal field's remaining-sub-sample masks, else whole
  cells (a raster cell is open exactly when ``engine.occupancy()`` is zero).
* A cell's **capacity** is ``floor(open * capacityQ / n**3)`` quanta: a free
  raster cell (unoccupied, outside every displacing object) holds a full voxel;
  an occupied cell holds its open fraction when

  - its owner source cell has been edited by the removal field (the carve
    opened it to the cavity: carved and never-material sub-samples are open),
  - or, under the pia-clipped boundary only, its owner is a never-edited
    clipped or exterior pial cell (part of its box lies outside the pia) **and**
    it is face-adjacent to a free raster cell. That outside-pia part is the
    open exterior space the free neighbour belongs to. A clipped cell buried
    behind other labelled cells holds nothing (its exterior part is not reached).

  Every other occupied cell holds nothing. Liquid reaches capacity only through
  6-connected cells of positive capacity (the flood), so the container is the
  open space connected to where the liquid is.
* **Volume-height relation.** A free cell is one element of vertical extent
  ``t`` (the cell box's extent along ``up``) holding ``capacityQ``; a partial
  cell is one element per distinct height of its open sub-samples, extent
  ``t/n``, holding ``count * capacityQ / n**3``. A level ``h`` holds
  ``sum cap_e * clip((h - z_e)/t_e + 1/2, 0, 1)``. So a half-carved cell holds
  half a voxel, filled from its lowest open sub-sample.
* **Incremental.** Capacities are derived (never stored in state): each tick
  compares the removal field's per-cell word lists by identity with the cached
  ones and recomputes only changed cells (O(partial cells) identity checks and
  one batched owner lookup; no grid scan).

Limits (stated, not hidden): flood order, basins, saddles and connectivity are
resolved per raster cell (a partial cell is connected to every face neighbour
of positive capacity, whatever sub-samples lie on the shared face). A partial
cell follows its owner source cell to its current raster cell (per-cell
displacement rounded to the nearest cell, as the raster does); the sub-cube
cut-boundary transport of tissue mechanics is not applied to the open space.
"""
from __future__ import annotations

import math

import operator

import numpy as np

from . import reference_paths, surgical_removal_field as rf
from .surgical_fluid_hydrostatic import SCALE, FreeLookup
from .surgical_occupancy import values_many

REVISION = 4
# assumed-research: liquid within one bore radius ahead of the mouth face is drawn in.
# No measurement of the capture range of a neurosurgical suction mouth in a pool is used.
APERTURE_REACH_BORE_RADII = 1.
# Spacing (mm) of the deterministic sample lattice of the capture cylinder.
APERTURE_SAMPLE_MM = .2
DIAGNOSTICS_KEPT = 16
# RESECTIONLAB_REFERENCE_PATHS name: the per-cell Python container lookups, flood rebuild on every container
# change and no quiescent-tick reuse (the implementation the resident-array path must reproduce exactly).
REFERENCE = 'fluid-container'
# RESECTIONLAB_REFERENCE_PATHS name: locate displaced edited sources with ``surgical_removal_field.locations``
# (one occupancy pass over every raster cell) instead of over the cells that can hold them (``source_cells``).
LOCATIONS_REFERENCE = 'fluid-container-locations'
EXTEND_REFERENCE = 'fluid-container-pia-noop'
EXTERIOR_ADJACENCY_REFERENCE = 'fluid-container-pia-adjacency'


def _holders(occupancy, sources):
    """Every raster cell whose occupancy value can be ``source + 1``, for the given sources, or None.

    Exhaustive for the two owners the engine builds (exact type only; anything else answers None):

    * ``MaterialOccupancy``: a cell answers its moved owner, else ``cell + 1`` (or 0), so ``s + 1`` is held only
      at ``s`` and at the moved keys whose owner is ``s + 1``;
    * ``ShiftedOccupancy``: a cell answers the shift's sparse owner at its location, else ``cell + 1``; an erased
      shared location answers one of its members; the moved keys override. So ``s + 1`` is held only at ``s``,
      at the shift locations owned by ``s + 1``, at the shared locations listing ``s`` and at the moved keys
      whose owner is ``s + 1``.
    """
    from .surgical_brain_shift import ShiftedOccupancy
    from .surgical_occupancy import MaterialOccupancy
    wanted = np.asarray(sources, dtype=np.int64) + 1
    kind = type(occupancy)
    parts = [wanted - 1]
    if kind is MaterialOccupancy:
        moved = occupancy.moved
        if type(moved) is not dict:
            return None
        if moved:
            keys = np.fromiter(moved.keys(), dtype=np.int64, count=len(moved))
            owners = np.fromiter(moved.values(), dtype=np.int64, count=len(moved))
            parts.append(keys[np.isin(owners, wanted)])
        return np.unique(np.concatenate(parts))
    if kind is ShiftedOccupancy:
        shift = occupancy._shift
        if len(shift.locations):
            parts.append(shift.locations[np.isin(shift.owners, wanted)])
        if shift.members:
            index = _member_index(shift)
            parts.append(index[1][np.isin(index[0], wanted - 1)])
        if len(occupancy._moved_keys):
            parts.append(occupancy._moved_keys[np.isin(occupancy._moved_owners, wanted)])
        return np.unique(np.concatenate(parts))
    return None


_member_indices = {}  # id(shift map) -> (shift map, member sources, their shared locations); one map per level


def _member_index(shift):
    found = _member_indices.get(id(shift))
    if found is None or found[0] is not shift:
        pairs = [(owner, location) for location, owners in shift.members.items() for owner in owners]
        found = (shift, np.asarray([p[0] for p in pairs], dtype=np.int64), np.asarray([p[1] for p in pairs], dtype=np.int64))
        if len(_member_indices) >= 4:
            _member_indices.clear()
        _member_indices[id(shift)] = found
    return found[1], found[2]


def source_cells(engine, sources):
    """``surgical_removal_field.locations(engine, sources)``, read only at the cells that can hold the sources.

    The reference takes, for each source, the last (highest) raster cell whose occupancy is ``source + 1``, else
    the first shared cell (in membership order) listing it, else None. ``_holders`` names every cell that can
    answer ``source + 1``, so the highest such cell among them is the same cell; the membership fallback is the
    reference's own loop, restricted to the sources still unplaced.
    """
    sources = [int(s) for s in sources]
    occupancy = engine.occupancy()
    cells = None if reference_paths.use_reference(LOCATIONS_REFERENCE) or not sources else _holders(occupancy, sources)
    if cells is None:
        return rf.locations(engine, sources)
    values = np.asarray(values_many(occupancy, cells), dtype=np.int64)
    wanted = set(sources)
    owner_to_cell = {}
    for cell, value in zip(cells.tolist(), values.tolist()):
        if value - 1 in wanted:
            owner_to_cell[value - 1] = cell  # ascending cells: the highest holder wins, as the reference dict
    if len(owner_to_cell) < len(wanted):
        for cell, owners in (getattr(occupancy, 'memberships', None) or {}).items():
            for owner in owners:
                owner = int(owner)
                if owner in wanted and owner not in owner_to_cell:
                    owner_to_cell[owner] = int(cell)
    return {s: owner_to_cell.get(s) for s in sources}


class Table:
    """Derived per-engine container capacities of occupied cells (open sub-samples)."""

    def __init__(self, scene, n):
        self.scene = scene
        self.n = n
        self.entries = {}      # source name -> (words list object, open mask bool (n^3,))
        self.version = 0
        self.spatial = {}      # spatial cell -> (capQ, element height offsets, element counts)
        self.signature = None
        self.exterior = {}     # occupancy key -> {cell: (capQ, dz, counts) or None}
        self.memo = {}         # source name -> (open mask object, capacity, elements): unchanged sources reused
        self.dz = None         # sub-sample height offsets the spatial elements were built with


def _offsets(geo, n):
    """Height offset (along up) of every sub-sample centre of a cell, bit order of the removal field."""
    axis = (np.arange(n, dtype=float) + .5) / n - .5
    a, b, c = np.meshgrid(axis, axis, axis, indexing='ij')
    hx, hy, hz = geo.axis_heights
    return (a * hx + b * hy + c * hz).ravel()


def _elements(dz, mask, capacity_q, count):
    heights, counts = np.unique(np.round(dz[mask], 12), return_counts=True)
    cap = int(mask.sum()) * capacity_q // count
    return cap, heights, counts, mask


def table(engine, geo, occupancy, capacity_q):
    """The derived container table for this tick (``Table``)."""
    field = rf.state(engine)
    if field is None:
        return None
    n = field['declaration']['subSamplesPerAxis']
    found = engine.__dict__.get('_fluid_container')
    if found is None or found.scene is not engine.scene or found.n != n:
        found = engine.__dict__['_fluid_container'] = Table(engine.scene, n)
    count = n ** 3
    cells = field['cells']
    from . import surgical_world_state as world_state
    snapshot = getattr(found, 'snapshot', None)
    if (snapshot is not None and snapshot[0] == world_state.owner_tag(occupancy) and snapshot[1] == capacity_q
            and len(snapshot[2]) == len(cells) and all(map(operator.is_, snapshot[2], cells))
            and all(map(operator.is_, snapshot[3], cells.values()))
            and np.array_equal(found.dz, _offsets(_geometry(engine), n))):
        # Nothing edited, moved or turned since the last call: the table stands (identity, as below).
        return found
    changed = [name for name, words in cells.items()
               if found.entries.get(name, (None,))[0] is not words]
    gone = [name for name in found.entries if name not in cells]
    for name in gone:
        del found.entries[name]
    if changed:
        frame = rf._frame(engine, n)
        sources = [int(name) for name in changed]
        from . import surgical_material_boundary as boundary
        masks, _ = boundary.current_masks_and_radii(engine, field, frame, sources)
        for name, mask in zip(changed, masks):
            found.entries[name] = (cells[name], ~mask)
    # Locate each edited source in the current raster (owner value = source + 1 at its cell).
    from . import surgical_world_state as world_state
    tag = world_state.owner_tag(occupancy)
    dz = _offsets(_geometry(engine), n)
    turned = found.dz is None or not np.array_equal(found.dz, dz)
    if turned:
        # A new head position turns the sub-sample heights: every element is rebuilt.
        found.memo, found.dz = {}, dz
    if changed or gone or found.signature != tag or turned:
        found.version += 1
        names = sorted(found.entries, key=int)
        sources = np.asarray([int(n_) for n_ in names], dtype=np.int64)
        owners = np.asarray(values_many(occupancy, sources), dtype=np.int64) if len(sources) else sources
        where = dict(zip(sources.tolist(), sources.tolist()))
        moved = sources[owners != sources + 1].tolist() if len(sources) else []
        if moved:
            where.update(source_cells(engine, moved))
        spatial = {}
        memo = {}
        for name, source in zip(names, sources.tolist()):
            cell = where.get(source)
            if cell is None:
                continue
            opened = found.entries[name][1]
            kept = found.memo.get(name)
            if kept is not None and kept[0] is opened and kept[1] == capacity_q:
                memo[name] = kept
            else:
                memo[name] = (opened, capacity_q, _elements(dz, opened, capacity_q, count) if opened.any() else None)
            if memo[name][2] is not None:
                spatial[int(cell)] = memo[name][2]
        found.memo = memo
        found.spatial = spatial
        found.signature = tag
    found.snapshot = (tag, capacity_q, list(cells), list(cells.values()))
    return found


def _geometry(engine):
    from .surgical_fluid_hydrostatic import geometry
    return geometry(engine)


def _exterior_adjacent(cells, shape, free_raster):
    """One occupancy query for the valid faces of these clipped cells."""
    x, y, z = shape
    cells = np.asarray(cells, dtype=np.int64)
    ii, rest = np.divmod(cells, y * z)
    jj, kk = np.divmod(rest, z)
    valid = np.stack((ii > 0, ii < x - 1, jj > 0, jj < y - 1, kk > 0, kk < z - 1), axis=1)
    faces = cells[:, None] + np.array((-y * z, y * z, -z, z, -1, 1), dtype=np.int64)
    free = np.zeros(valid.shape, dtype=bool)
    free[valid] = free_raster(faces[valid])
    return cells[free.any(axis=1)].tolist()


def exterior_open(engine, found, occupancy, tag, cells, free_raster, capacity_q, geo):
    """Pia-clipped only: never-edited clipped/exterior pial cells face-adjacent to a free raster cell."""
    from . import surgical_material_boundary as boundary
    if found is None or not boundary.enabled(engine):
        return {}
    memo = found.exterior.setdefault(tag, {})
    if len(found.exterior) > 4:
        for key in list(found.exterior)[:-4]:
            del found.exterior[key]
    out = {}
    todo = [c for c in cells if c not in memo]
    if todo:
        owners = np.asarray(values_many(occupancy, np.asarray(todo, dtype=np.int64)), dtype=np.int64)
        tab = boundary.table(engine)
        candidates = [c for c, o in zip(todo, owners.tolist()) if o == c + 1 and str(c) not in found.entries]
        for c in todo:
            memo[c] = None
        if candidates:
            status = tab.status(candidates)
            clipped = [c for c, s in zip(candidates, status) if s in (boundary.CLIPPED, boundary.EXTERIOR)]
            if clipped:
                if len(clipped) > 1 and not reference_paths.use_reference(EXTERIOR_ADJACENCY_REFERENCE):
                    adjacent = _exterior_adjacent(clipped, geo.shape, free_raster)
                else:
                    X, Y, Z = geo.shape
                    adjacent = []
                    for c in clipped:
                        i, rest = divmod(c, Y * Z); j, k = divmod(rest, Z)
                        around = [m for m, ok in ((c - Y * Z, i > 0), (c + Y * Z, i < X - 1), (c - Z, j > 0),
                                                  (c + Z, j < Y - 1), (c - 1, k > 0), (c + 1, k < Z - 1)) if ok]
                        if free_raster(np.asarray(around, dtype=np.int64)).any():
                            adjacent.append(c)
                if adjacent:
                    _, initial, _ = tab.info(adjacent)
                    dz = _offsets(geo, found.n)
                    for c, mask in zip(adjacent, initial):
                        if (~mask).any():
                            memo[c] = _elements(dz, ~mask, capacity_q, found.n ** 3)
    for c in cells:
        if memo.get(c) is not None:
            out[c] = memo[c]
    return out


class ContainerLookup(FreeLookup):
    """Revision 4 free status and capacities: free raster cells plus occupied cells with open sub-samples."""

    def __init__(self, engine, occupancy, blocked, geo, capacity_q):
        super().__init__(engine, occupancy, blocked)
        from . import surgical_material_boundary as boundary
        self.engine, self.geo, self.capacity_q = engine, geo, capacity_q
        self.found = table(engine, geo, occupancy, capacity_q)
        self.partial = dict(self.found.spatial) if self.found is not None else {}
        self.pia = self.found is not None and boundary.enabled(engine)
        self.count = self.found.n ** 3 if self.found is not None else 1
        self.sub_t = geo.thickness / self.found.n if self.found is not None else geo.thickness
        self.version = self.found.version if self.found is not None else 0
        self.key = self.key + ((REVISION, self.version),)
        self._faces = {}
        # Resident arrays of the partial cells (rebuilt when the lazily extended set grows); n**2 <= 64 bits a face.
        n = self.found.n if self.found is not None else 1
        self.reference = self.found is None or reference_paths.use_reference(REFERENCE) or n * n > 64
        self._built, self._arr, self._extended = -1, None, set()
        self._reuse_exterior = not reference_paths.use_reference(EXTEND_REFERENCE)

    def _raster(self, cells):
        return FreeLookup.many(self, cells)

    def _lift(self, entry):
        """How far a partial cell's open bottom lies above its box bottom (``z - t/2``)."""
        return float(entry[1][0]) - self.sub_t / 2. + self.geo.thickness / 2.

    def key_height(self):
        """Scalar flood key of a cell: its open bottom plus ``t/2`` (the cell height for a free cell).

        The flood's entry levels (``running max - t/2``) are then the open bottoms
        of the cells, so a basin's saddle lies at the bottom of the open space it
        spills through, resolved to the sub-sample (a pia-clipped rim, a carved lip).
        """
        height = self.geo.height
        base = FreeLookup.scalar(self)
        partial, pia = self.partial, self.pia

        def key(cell):
            z = height(cell)
            if base(cell):
                return z
            if pia and cell not in partial:
                self._extend_one(cell)
            entry = partial.get(cell)
            return z if entry is None else z + self._lift(entry)
        return key

    def key_heights(self, cells):
        """``key_height`` of many cells."""
        if self.reference:
            return self._key_heights_reference(cells)
        cells = np.asarray(cells, dtype=np.int64)
        z = self.geo.heights(cells)
        if (self.partial or self.pia) and len(cells):
            rows = np.flatnonzero(~self._raster(cells))
            if len(rows):
                self._extend(cells[rows])
                at, hit = self._index(cells[rows])
                z[rows[hit]] += self._arrays()[2][at[hit]]
        return z

    def _key_heights_reference(self, cells):
        cells = np.asarray(cells, dtype=np.int64)
        z = self.geo.heights(cells)
        if (self.partial or self.pia) and len(cells):
            rows = np.flatnonzero(~self._raster(cells))
            if len(rows):
                self._extend(cells[rows])
                partial = self.partial
                for r in rows.tolist():
                    entry = partial.get(int(cells[r]))
                    if entry is not None:
                        z[r] += self._lift(entry)
        return z

    def _arrays(self):
        """(cells sorted, capacities, lifts, face words (P, 6), element offsets, element dz, element counts)."""
        if self._built != len(self.partial):
            # Shared across the lookups of one container version (the table) with the same lazily extended cells.
            key = (self.version, frozenset(self._extended))
            shared = getattr(self.found, 'resident', None)
            if shared is not None and shared[0] == key and shared[1] == len(self.partial):
                self._arr, self._built = shared[2], len(self.partial)
                return self._arr
            cells = np.asarray(sorted(self.partial), dtype=np.int64)
            entries = [self.partial[c] for c in cells.tolist()]
            n = self.found.n
            if entries:
                masks = np.stack([e[3] for e in entries]).reshape(-1, n, n, n)
                faces = np.stack([masks[:, 0], masks[:, -1], masks[:, :, 0], masks[:, :, -1], masks[:, :, :, 0],
                                  masks[:, :, :, -1]], axis=1).reshape(len(cells), 6, n * n)
                weights = np.left_shift(np.uint64(1), np.arange(n * n, dtype=np.uint64))
                words = (faces.astype(np.uint64) * weights).sum(axis=2, dtype=np.uint64)
                sizes = np.asarray([len(e[1]) for e in entries], dtype=np.int64)
                dz = np.concatenate([e[1] for e in entries])
                counts = np.concatenate([e[2] for e in entries])
            else:
                words = np.zeros((0, 6), dtype=np.uint64)
                sizes = np.zeros(0, dtype=np.int64); dz = np.zeros(0); counts = np.zeros(0, dtype=np.int64)
                masks = None
            packed = np.packbits(masks.reshape(len(cells), -1), axis=1) if entries else np.zeros((0, 1), np.uint8)
            self._arr = (cells, np.asarray([e[0] for e in entries], dtype=np.int64),
                         np.asarray([self._lift(e) for e in entries], dtype=float), words,
                         np.concatenate([[0], np.cumsum(sizes)]).astype(np.int64), dz, counts, packed)
            self._built = len(self.partial)
            self.found.resident = (key, self._built, self._arr)
        return self._arr

    def _entry_words(self, entry):
        """The six face words of one partial entry (bit ``b*n + c`` of a face, as ``_arrays``)."""
        n = self.found.n
        m = entry[3].reshape(n, n, n)
        return tuple(sum(1 << b for b, v in enumerate(face.ravel().tolist()) if v)
                     for face in (m[0], m[-1], m[:, 0], m[:, -1], m[:, :, 0], m[:, :, -1]))

    def _extend_on_miss(self, cell):
        """Pia-clipped only: extend lazily to ``cell`` and return (lift, six face words), or None."""
        self._extend_one(int(cell))
        entry = self.partial.get(int(cell))
        if entry is None:
            return None
        return (self._lift(entry), *self._entry_words(entry))

    def kernel_arrays(self):
        """(partial cells, lifts, face words flat, full face word, pia extension callback) for the native flood."""
        cells, _, lifts, words = self._arrays()[:4]
        n = self.found.n
        return (cells, lifts, np.ascontiguousarray(words.ravel(), dtype=np.uint64), (1 << (n * n)) - 1,
                self._extend_on_miss if self.pia else None)

    def unchanged_since(self, before, cells):
        """Whether no cell within one face of ``cells`` changed its container entry since the arrays ``before``.

        A revision 4 flood reads, besides the free status of the cells it traced,
        the key height and face masks of those cells and of their face neighbours
        (a descent compares neighbour heights before it asks if they are free).
        Free status is checked by the caller; this checks the partial entries.
        """
        X, Y, Z = self.geo.shape
        cells = np.asarray(cells, dtype=np.int64)
        near = np.unique(np.concatenate([cells + d for d in (0, -Y * Z, Y * Z, -Z, Z, -1, 1)]))
        near = near[(near >= 0) & (near < X * Y * Z)]
        self._extend(near[~self._raster(near)])
        now = self._arrays()
        if now is before:
            return True
        changed = np.setxor1d(before[0], now[0], assume_unique=True)
        common, ia, ib = np.intersect1d(before[0], now[0], assume_unique=True, return_indices=True)
        differs = ((before[1][ia] != now[1][ib]) | (before[2][ia] != now[2][ib])
                   | (before[7][ia] != now[7][ib]).any(axis=1))
        changed = np.concatenate([changed, common[differs]])
        return not np.isin(changed, near, assume_unique=False).any()

    def _index(self, cells):
        """Row of each cell in the partial arrays and whether it is a partial cell."""
        table_cells = self._arrays()[0]
        if not len(table_cells):
            return np.zeros(len(cells), dtype=np.int64), np.zeros(len(cells), dtype=bool)
        at = np.minimum(np.searchsorted(table_cells, cells), len(table_cells) - 1)
        return at, table_cells[at] == cells

    def _extend(self, cells):
        """Lazily add never-edited pia-clipped exterior cells (pia-clipped boundary only)."""
        if not self.pia or not len(cells):
            return
        extended = self._extended if self._reuse_exterior else ()
        todo = [c for c in np.asarray(cells, dtype=np.int64).tolist() if c not in self.partial and c not in extended]
        if todo:
            self._extended.update(todo)
            self.partial.update(exterior_open(self.engine, self.found, self.occupancy, self.tag, todo, self._raster,
                                              self.capacity_q, self.geo))

    def _extend_one(self, cell):
        if not self._reuse_exterior:
            self._extend([cell])
            return
        if not self.pia or cell in self.partial or cell in self._extended:
            return
        # The table keeps both outcomes for this raster tag. A scalar flood
        # read can reuse either without building a one-element NumPy query.
        memo = self.found.exterior.get(self.tag)
        if memo is None or cell not in memo:
            self._extend([cell])
            return
        self._extended.add(cell)
        entry = memo[cell]
        if entry is not None:
            self.partial[cell] = entry

    def many(self, cells):
        if self.reference:
            return self._many_reference(cells)
        cells = np.asarray(cells, dtype=np.int64)
        free = self._raster(cells)
        if (self.partial or self.pia) and len(cells) and not free.all():
            rows = np.flatnonzero(~free)
            self._extend(cells[rows])
            _, hit = self._index(cells[rows])
            if len(self.blocked) and hit.any():
                at = np.minimum(np.searchsorted(self.blocked, cells[rows]), len(self.blocked) - 1)
                hit &= self.blocked[at] != cells[rows]
            free[rows[hit]] = True
        return free

    def _many_reference(self, cells):
        cells = np.asarray(cells, dtype=np.int64)
        free = self._raster(cells)
        if (self.partial or self.pia) and len(cells) and not free.all():
            rows = np.flatnonzero(~free)
            self._extend(cells[rows])
            partial = self.partial
            hit = np.fromiter((int(c) in partial for c in cells[rows].tolist()), dtype=bool, count=len(rows))
            if len(self.blocked) and hit.any():
                at = np.minimum(np.searchsorted(self.blocked, cells[rows]), len(self.blocked) - 1)
                hit &= self.blocked[at] != cells[rows]
            free[rows[hit]] = True
        return free

    def scalar(self, trace=None):
        base = FreeLookup.scalar(self, trace)
        if not self.partial and not self.pia:
            return base
        partial, blocked = self.partial, self.blocked_set

        def free_at(cell):
            if base(cell):
                return True
            if self.pia and cell not in partial:
                self._extend_one(cell)
            return cell in partial and cell not in blocked
        return free_at

    def _face(self, cell, direction):
        """Open sub-samples of ``cell``'s face toward ``direction`` (0..5: -i +i -j +j -k +k), or None if fully open."""
        entry = self.partial.get(cell)
        if entry is None:
            return None
        faces = self._faces.get(cell)
        if faces is None:
            n = self.found.n
            m = entry[3].reshape(n, n, n)
            faces = self._faces[cell] = (m[0], m[-1], m[:, 0], m[:, -1], m[:, :, 0], m[:, :, -1])
        return faces[direction]

    def link(self, c, m):
        """Whether the shared face of face neighbours ``c`` and ``m`` (both in the container) is open on both sides."""
        if not self.partial or (c not in self.partial and m not in self.partial):
            return True
        X, Y, Z = self.geo.shape
        d = m - c
        axis = 0 if abs(d) == Y * Z else 1 if abs(d) == Z else 2
        toward = 2 * axis + (1 if d > 0 else 0)
        back = 2 * axis + (0 if d > 0 else 1)
        a, b = self._face(c, toward), self._face(m, back)
        if a is None and b is None:
            return True
        if a is None:
            return bool(b.any())
        if b is None:
            return bool(a.any())
        return bool((a & b).any())

    def links(self, cells, neighbours):
        """``link`` for rows of ``cells`` (k,) against their face neighbours (k, 6); True where neither is partial."""
        if self.reference:
            return self._links_reference(cells, neighbours)
        out = np.ones(neighbours.shape, dtype=bool)
        if not self.partial:
            return out
        cells = np.asarray(cells, dtype=np.int64)
        words = self._arrays()[3]
        full = np.uint64((1 << (self.found.n ** 2)) - 1) if self.found.n ** 2 < 64 else np.uint64(2 ** 64 - 1)
        own_at, own_hit = self._index(cells)
        own = np.where(own_hit[:, None], words[own_at], full)
        at, hit = self._index(neighbours.ravel())
        other = np.where(hit, words[at, np.tile(np.arange(6) ^ 1, len(cells))], full).reshape(neighbours.shape)
        out = (own & other) != 0
        out[neighbours == cells[:, None]] = True
        return out

    def _links_reference(self, cells, neighbours):
        """``link`` for rows of ``cells`` (k,) against their face neighbours (k, 6); True where neither is partial."""
        out = np.ones(neighbours.shape, dtype=bool)
        if not self.partial:
            return out
        partial = self.partial
        for r, c in enumerate(np.asarray(cells).tolist()):
            row = neighbours[r].tolist()
            if c not in partial and not any(m in partial for m in row):
                continue
            for q, m in enumerate(row):
                if m != c:
                    out[r, q] = self.link(c, m)
        return out

    def capacities(self, cells):
        """Whole quanta each cell can hold (0 outside the container)."""
        if self.reference:
            return self._capacities_reference(cells)
        cells = np.asarray(cells, dtype=np.int64)
        free = self._raster(cells)
        caps = np.where(free, self.capacity_q, 0).astype(np.int64)
        if (self.partial or self.pia) and len(cells):
            rows = np.flatnonzero(~free)
            if len(rows):
                self._extend(cells[rows])
                at, hit = self._index(cells[rows])
                if len(self.blocked) and hit.any():
                    where = np.minimum(np.searchsorted(self.blocked, cells[rows]), len(self.blocked) - 1)
                    hit &= self.blocked[where] != cells[rows]
                caps[rows[hit]] = self._arrays()[1][at[hit]]
        return caps

    def _capacities_reference(self, cells):
        """Whole quanta each cell can hold (0 outside the container)."""
        cells = np.asarray(cells, dtype=np.int64)
        free = self._raster(cells)
        caps = np.where(free, self.capacity_q, 0).astype(np.int64)
        if (self.partial or self.pia) and len(cells):
            rows = np.flatnonzero(~free)
            if len(rows):
                self._extend(cells[rows])
                blocked = self.blocked_set
                caps[rows] = [self.partial[c][0] if c in self.partial and c not in blocked else 0
                              for c in cells[rows].tolist()]
        return caps

    def elements(self, cells):
        """(position, height, vertical extent, quanta) of the volume-height elements of ``cells`` (by position)."""
        if self.reference:
            return self._elements_reference(cells)
        cells = np.asarray(cells, dtype=np.int64)
        z = self.geo.heights(cells)
        free = self._raster(cells)
        t = self.geo.thickness
        sizes = free.astype(np.int64)
        rows = np.flatnonzero(~free)
        at = hit = None
        if len(rows) and (self.partial or self.pia):
            self._extend(cells[rows])
            at, hit = self._index(cells[rows])
            if len(self.blocked) and hit.any():
                where = np.minimum(np.searchsorted(self.blocked, cells[rows]), len(self.blocked) - 1)
                hit &= self.blocked[where] != cells[rows]
            offsets = self._arrays()[4]
            sizes[rows[hit]] = offsets[at[hit] + 1] - offsets[at[hit]]
        total = int(sizes.sum())
        pos = np.repeat(np.arange(len(cells), dtype=np.int64), sizes)
        ze = np.repeat(z, sizes)
        te = np.full(total, t)
        ce = np.full(total, float(self.capacity_q))
        if at is not None and hit.any():
            offsets, dz, counts = self._arrays()[4:7]
            starts = np.concatenate([[0], np.cumsum(sizes)])[:-1]
            prow = rows[hit]
            lengths = sizes[prow]
            # Element k of a partial cell: dz/counts at its offset + k; slots in the output from the row's start.
            within = np.arange(int(lengths.sum())) - np.repeat(np.cumsum(lengths) - lengths, lengths)
            source = np.repeat(offsets[at[hit]], lengths) + within
            slots = np.repeat(starts[prow], lengths) + within
            ze[slots] = np.repeat(z[prow], lengths) + dz[source]
            te[slots] = self.sub_t
            ce[slots] = counts[source] * (self.capacity_q / self.count)
        return pos, ze, te, ce

    def _elements_reference(self, cells):
        """(position, height, vertical extent, quanta) of the volume-height elements of ``cells`` (by position)."""
        cells = np.asarray(cells, dtype=np.int64)
        z = self.geo.heights(cells)
        free = self._raster(cells)
        t = self.geo.thickness
        pos, ze, te, ce = [np.flatnonzero(free)], [z[free]], [np.full(int(free.sum()), t)], \
            [np.full(int(free.sum()), float(self.capacity_q))]
        rows = np.flatnonzero(~free)
        if len(rows) and (self.partial or self.pia):
            self._extend(cells[rows])
            unit = self.capacity_q / self.count
            for r in rows.tolist():
                entry = self.partial.get(int(cells[r]))
                if entry is None or int(cells[r]) in self.blocked_set:
                    continue
                dz, counts = entry[1], entry[2]
                pos.append(np.full(len(dz), r)); ze.append(z[r] + dz)
                te.append(np.full(len(dz), self.sub_t)); ce.append(counts * unit)
        pos, ze, te, ce = (np.concatenate(v) for v in (pos, ze, te, ce))
        order = np.argsort(pos, kind='stable')
        return pos[order].astype(np.int64), ze[order], te[order], ce[order]

    def flood_elements(self, flood, geo):
        cached = getattr(flood, 'elements', None)
        if cached is not None and cached[0] == self.key:
            return cached[1]
        result = self.elements(flood.cells)
        flood.elements = (self.key, result, self.capacities(flood.cells))
        return result

    def flood_caps(self, flood):
        cached = getattr(flood, 'elements', None)
        if cached is None or cached[0] != self.key:
            self.flood_elements(flood, self.geo)
        return flood.elements[2]


# ---------------------------------------------------------------------------
# Level solve over elements


def held(ze, te, ce, h):
    if not len(ze):
        return 0.
    return float((ce * np.clip((h - ze) / te + .5, 0., 1.)).sum())


def solve_level(ze, te, ce, volume, lo, hi):
    """Level in [lo, hi] at which the elements hold ``volume`` quanta (piecewise linear, exact per segment)."""
    if held(ze, te, ce, hi) <= volume:
        return hi
    if held(ze, te, ce, lo) >= volume:
        return lo
    points = np.unique(np.concatenate([ze - te / 2., ze + te / 2.]))
    points = points[(points > lo) & (points < hi)]
    left, right = 0, len(points)
    while left < right:
        mid = (left + right) // 2
        if held(ze, te, ce, float(points[mid])) < volume:
            left = mid + 1
        else:
            right = mid
    x0 = float(points[left - 1]) if left > 0 else lo
    x1 = float(points[left]) if left < len(points) else hi
    middle = (x0 + x1) / 2.
    ramp = (ze - te / 2. < middle) & (middle < ze + te / 2.)
    slope = float((ce[ramp] / te[ramp]).sum())
    if slope <= 0.:
        return x1
    h = x0 + (volume - held(ze, te, ce, x0)) / slope
    return min(max(h, x0), x1)


def cell_fill(pos, ze, te, ce, h, count, offset=0):
    """Per-cell float quanta held at level ``h`` (cells indexed by ``pos - offset``)."""
    return np.bincount(pos - offset, weights=ce * np.clip((h - ze) / te + .5, 0., 1.), minlength=count)


def distribute(f, total, caps, cells):
    """``_distribute`` of revision 2 with a capacity per cell (whole quanta summing exactly to ``total``)."""
    caps = np.asarray(caps, dtype=np.int64)
    base = np.minimum(np.maximum(np.floor(f).astype(np.int64), 0), caps)
    rest = int(total - int(base.sum()))
    if rest == 0 or not len(base):
        return base
    frac = f - np.floor(f)
    if rest > 0:
        room = np.flatnonzero(base < caps)
        order = room[np.lexsort((cells[room], -frac[room]))]
        one = order[:rest]
        base[one] += 1
        rest -= len(one)
        if rest > 0:
            space = caps[order] - base[order]
            used = np.minimum(space, np.maximum(rest - (np.cumsum(space) - space), 0))
            base[order] += used
            rest -= int(used.sum())
            if rest > 0:
                raise RuntimeError('FLUID_LAW_CAPACITY_EXHAUSTED')
    else:
        need = -rest
        have = np.flatnonzero(base > 0)
        order = have[np.lexsort((cells[have], frac[have], base[have] == caps[have]))]
        one = order[:need]
        base[one] -= 1
        need -= len(one)
        if need > 0:
            space = base[order]
            used = np.minimum(space, np.maximum(need - (np.cumsum(space) - space), 0))
            base[order] -= used
    return base


def solve(flood, volume_q, geo, lookup, capacity_q):
    """Revision 4 equilibrium of ``volume_q`` quanta in a flood: (cells, quanta, spill, level, sub_level) or None.

    The structure of revision 2's ``solve`` (group boundaries by entry level,
    fill-and-spill at a saddle, outlet) with the element volume-height relation.
    """
    z, theta, n = flood.z, flood.theta, len(flood.cells)
    if volume_q <= 0 or not n:
        return np.zeros(0, np.int64), np.zeros(0, np.int64), int(max(volume_q, 0)), None, None
    pos, ze, te, ce = lookup.flood_elements(flood, geo)
    caps = lookup.flood_caps(flood)
    starts = np.flatnonzero(np.concatenate([[True], theta[1:] != theta[:-1]]))
    bounds = list(starts[1:].tolist()) + [n]
    end_level = flood.end_level if flood.end != 'closed' else math.inf

    def level_of(b):
        return float(theta[b]) if b < n else end_level

    def upto(b):
        return int(np.searchsorted(pos, b))

    def held_at(b):
        level = level_of(b)
        if level == math.inf:
            # A closed region holds at most its capacity; what it cannot hold is returned as overflow below.
            return float(caps[:b].sum()) if flood.end == 'closed' else math.inf
        k = upto(b)
        return held(ze[:k], te[:k], ce[:k], level)
    lo_i, hi_i = 0, len(bounds) - 1
    if held_at(bounds[hi_i]) < volume_q:
        if flood.end == 'valid':
            return None
        found = None
    else:
        while lo_i < hi_i:
            mid = (lo_i + hi_i) // 2
            if held_at(bounds[mid]) >= volume_q:
                hi_i = mid
            else:
                lo_i = mid + 1
        found = lo_i
    if found is None:
        # Open end: the outlet level. Closed region: full to its top (the excess is the returned overflow).
        level = end_level if end_level != math.inf else float((ze + te / 2.).max())
        f = cell_fill(pos, ze, te, ce, level, n)
        q = np.minimum(np.floor(f).astype(np.int64), caps)
        kept = int(q.sum())
        keep = q > 0
        return flood.cells[keep], q[keep], int(volume_q - kept), level, None
    b = bounds[found]
    g = int(starts[found])
    theta_g = float(theta[g])
    kg, kb = upto(g), upto(b)
    before = held(ze[:kg], te[:kg], ce[:kg], theta_g) if g else 0.
    jump = held(ze[:kb], te[:kb], ce[:kb], theta_g)
    if volume_q <= jump and jump > before + 1e-6 * capacity_q:
        main = np.minimum(np.floor(cell_fill(pos[:kg], ze[:kg], te[:kg], ce[:kg], theta_g, g)).astype(np.int64),
                          caps[:g])
        main_q = int(main.sum())
        sub_volume = volume_q - main_q
        sz, st, sc = ze[kg:kb], te[kg:kb], ce[kg:kb]
        h2 = solve_level(sz, st, sc, float(sub_volume), float((sz - st / 2.).min()), theta_g)
        f = cell_fill(pos[kg:kb], sz, st, sc, h2, b - g, g)
        sub = distribute(f, sub_volume, caps[g:b], flood.cells[g:b])
        q = np.concatenate([main, sub])
        keep = q > 0
        return flood.cells[:b][keep], q[keep], 0, theta_g, h2
    upper = level_of(b) if level_of(b) != math.inf else float((ze[:kb] + te[:kb] / 2.).max())
    h = solve_level(ze[:kb], te[:kb], ce[:kb], float(volume_q), theta_g, upper)
    f = cell_fill(pos[:kb], ze[:kb], te[:kb], ce[:kb], h, b)
    q = distribute(f, volume_q, caps[:b], flood.cells[:b])
    keep = q > 0
    return flood.cells[:b][keep], q[keep], 0, h, None


# ---------------------------------------------------------------------------
# Aperture capture


def capture_samples(origin, axis, radius, reach, step=APERTURE_SAMPLE_MM):
    """Deterministic points of the capture cylinder r <= radius, 0 <= z <= reach about ``axis`` from ``origin``."""
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    helper = np.eye(3)[int(np.argmin(np.abs(axis)))]
    u = np.cross(axis, helper); u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    rings = max(1, int(math.ceil(radius / step)))
    disc = [(0., 0.)]
    for r_index in range(1, rings + 1):
        r = radius * r_index / rings
        around = max(6, int(math.ceil(2. * math.pi * r / step)))
        disc.extend((r * math.cos(2. * math.pi * a / around), r * math.sin(2. * math.pi * a / around))
                    for a in range(around))
    layers = max(1, int(math.ceil(reach / step)))
    zs = [reach * l / layers for l in range(layers + 1)]
    disc = np.asarray(disc)
    points = [np.asarray(origin, float) + z * axis + disc[:, :1] * u + disc[:, 1:] * v for z in zs]
    return np.concatenate(points)


def wet_bodies(engine, law, geo, points, lookup_caps):
    """Ids of the bodies whose liquid a capture point lies in (open space below the body's surface)."""
    scene = engine.scene
    index = np.rint(points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(np.int64)
    inside = np.all((index >= 0) & (index < np.asarray(scene.shape)), axis=1)
    if not inside.any():
        return []
    points, index = points[inside], index[inside]
    cells = np.ravel_multi_index(index.T, scene.shape)
    fluid = engine.state['fluid']
    capacity_q = law['capacityQ']
    heights = points @ geo.up
    hit = []
    for body in law['bodies']:
        own = np.isin(cells, np.asarray(body['cells'], dtype=np.int64))
        if not own.any():
            continue
        level = body.get('levelMm')
        c_cells = cells[own]
        if level is None or body.get('subLevelMm') is not None:
            # Unsolved or spilling body: the cell's own fill from its bottom (a full cell is wet throughout).
            caps = lookup_caps(c_cells)
            fill = np.asarray([fluid.get(str(c), 0.) for c in c_cells.tolist()]) * SCALE / np.maximum(caps, 1)
            surface = geo.heights(c_cells) + (np.minimum(fill, 1.) - .5) * geo.thickness
        else:
            surface = np.full(len(c_cells), float(level))
        if np.any(heights[own] <= surface + 1e-9):
            hit.append(body['id'])
    return hit


# ---------------------------------------------------------------------------
# Sight: what the operator observation's sightlines cross under revision 4
#
# Rule (stated): a sightline crosses open space only, the free raster cells and
# the open sub-samples of positive-capacity cells, and stops at the first
# material sub-sample (or occupied cell of zero capacity). Liquid in a
# positive-capacity cell is spread over its open space (density held/capacity,
# the analogue of held/voxel in a free cell), so a cell with positive container
# capacity is see-through down to its liquid; the liquid crossed hides the
# surface by the operator observation's existing rule (one voxel-equivalent per
# column, blood-tinted). Partial cells are resolved at sub-sample level along the
# grid axes; a partial wall cell's own liquid lies, at cell resolution, in front
# of its material on every sightline that leaves it.


def container_lookup(engine):
    """The engine's ``ContainerLookup``, reused while occupancy, displacing objects and the field are unchanged."""
    from . import surgical_fluid_hydrostatic as hydrostatic
    from . import surgical_world_state as world_state
    law = engine.state[hydrostatic.FIELD]
    occupancy = engine.occupancy()
    blocked = hydrostatic.object_cells(engine)
    geo = hydrostatic.geometry(engine)
    capacity_q = law['capacityQ']
    found = table(engine, geo, occupancy, capacity_q)
    version = found.version if found is not None else 0
    cached = engine.__dict__.get('_fluid_container_lookup')
    if (cached is not None and cached.engine is engine and cached.geo is geo and np.array_equal(cached.blocked, blocked)
            and cached.capacity_q == capacity_q and cached.version == version
            and cached.tag == world_state.owner_tag(occupancy) and cached.occupancy is occupancy):
        return cached
    lookup = ContainerLookup(engine, occupancy, blocked, geo, capacity_q)
    engine.__dict__['_fluid_container_lookup'] = lookup
    return lookup


def sight_lookup(engine):
    return container_lookup(engine)


def _partial_entry(lookup, cell):
    """The open-space entry of an occupied cell of positive capacity, else None."""
    if lookup.capacities(np.asarray([cell], dtype=np.int64))[0] <= 0:
        return None
    return lookup.partial.get(int(cell))


def column_sight(engine, columns, occupied, k):
    """Revision 4 surface and liquid floor of axial columns (``_visible_field``), looking inward from +k.

    ``columns`` (m, Z) cell ids by k, ``occupied`` (m, Z), ``k`` the first occupied
    level from the top. Returns (surface level, liquid floor): the surface is the
    first cell whose material closes every remaining sub-column (an occupied cell
    of zero capacity closes all; the walk keeps the deepest partial cell crossed if
    it reaches the bottom); liquid at levels above the floor is in the line of sight
    (the surface cell's own liquid counts when it has positive capacity).
    """
    k = np.asarray(k).copy()
    floor = k.copy()
    lookup = sight_lookup(engine)
    if not lookup.partial and not lookup.pia:
        return k, floor
    n = lookup.found.n
    covered = occupied.any(axis=1)
    rows = np.flatnonzero(covered)
    if not len(rows):
        return k, floor
    top = columns[rows, k[rows]]
    caps = lookup.capacities(top)
    for r in rows[caps > 0].tolist():
        through = np.ones((n, n), dtype=bool)
        level, stop, own = int(k[r]), int(k[r]), True
        while level >= 0:
            if occupied[r, level]:
                entry = _partial_entry(lookup, int(columns[r, level]))
                stop = level
                if entry is None:
                    own = False
                    break
                own = True
                through &= entry[3].reshape(n, n, n).all(axis=2)
                if not through.any():
                    break
            level -= 1
        k[r] = stop
        floor[r] = stop - 1 if own else stop
    return k, floor


class Sight:
    """Revision 4 sightlines of ``surgical_closure_readiness.window_sample`` through the open space."""

    def __init__(self, engine, occupied):
        self.engine = engine
        self.occupied = occupied
        self.lookup = sight_lookup(engine)
        self.scene = engine.scene
        lookup = self.lookup
        self.n = lookup.found.n if lookup.found is not None else 1
        edited = sorted(c for c in (lookup.found.spatial if lookup.found is not None else {})
                        if c not in lookup.blocked_set)
        self.edited = np.asarray(edited, dtype=np.int64)

    def wall(self, wall):
        """The wall plus every edited partial cell and the occupied cells face-adjacent to one."""
        if not len(self.edited):
            return wall
        shape = self.scene.shape
        ijk = np.column_stack(np.unravel_index(self.edited, shape))
        found = [np.asarray(wall, dtype=np.int64), self.edited]
        for axis in range(3):
            for offset in (-1, 1):
                moved = ijk.copy()
                moved[:, axis] += offset
                inside = (moved[:, axis] >= 0) & (moved[:, axis] < shape[axis])
                near = np.ravel_multi_index(tuple(moved[inside].T), shape)
                found.append(near[self.occupied[near]])
        return np.unique(np.concatenate(found))

    def fill(self, keys, amounts, fill):
        """Liquid density in the open space: held / capacity in a partial cell, the given fill elsewhere."""
        if not len(keys):
            return fill
        caps = self.lookup.capacities(keys)
        partial = self.occupied[keys] & (caps > 0)
        fill = np.asarray(fill, dtype=float).copy()
        fill[partial] = np.minimum(1., amounts[partial] * SCALE / caps[partial])
        return fill

    def faces(self, wall):
        """Faces of wall cells toward an unoccupied cell or a cell of positive capacity: (owner index, normal)."""
        from .surgical_closure_readiness import _FACE_NORMALS
        shape = np.asarray(self.scene.shape)
        ijk = np.column_stack(np.unravel_index(np.asarray(wall, dtype=np.int64), self.scene.shape))
        owners, normals = [], []
        for normal in _FACE_NORMALS:
            moved = ijk + normal
            inside = ((moved >= 0) & (moved < shape)).all(axis=1)
            index = np.flatnonzero(inside)
            flat = np.ravel_multi_index(tuple(moved[index].T), self.scene.shape)
            open_ = ~self.occupied[flat]
            if (~open_).any():
                open_[~open_] = self.lookup.capacities(flat[~open_]) > 0
            index = index[open_]
            owners.append(index)
            normals.append(np.broadcast_to(normal, (len(index), 3)))
        if not owners:
            return np.zeros(0, dtype=np.int64), np.zeros((0, 3), dtype=np.int64)
        return np.concatenate(owners), np.concatenate(normals)

    def march(self, wall, owners, normals, starts, outward, liquid):
        """``march`` through open space (sub-sample test in partial cells) plus each partial wall cell's own liquid."""
        from .surgical_closure_readiness import RAY_STEP_VOXELS
        scene, occupied, lookup, n = self.scene, self.occupied, self.lookup, self.n
        shape = np.asarray(scene.shape)
        origin = np.asarray(starts, dtype=float).reshape(-1, 3)
        step_mm = RAY_STEP_VOXELS * float(np.min(scene.spacing))
        direction = np.asarray(scene.inverse, dtype=float)[:3, :3] @ np.asarray(outward, dtype=float)
        delta = direction * step_mm
        blocked = np.zeros(len(origin), dtype=bool)
        thickness = np.zeros(len(origin))
        pairs = []
        ids, fill = liquid
        cache = {}

        def opened(cells):
            out = np.zeros((len(cells), n ** 3), dtype=bool)
            for row, c in enumerate(cells.tolist()):
                if c not in cache:
                    entry = _partial_entry(lookup, c)
                    cache[c] = entry[3] if entry is not None else None
                if cache[c] is not None:
                    out[row] = cache[c]
            return out
        active = np.arange(len(origin))
        limit = int(math.ceil(float(np.linalg.norm(shape)) / max(float(np.linalg.norm(delta)), 1e-9))) + 2
        for s in range(0, limit + 1):
            if not len(active):
                break
            point = origin[active] + s * delta
            index = np.rint(point).astype(np.int64)
            outside = ((index < 0) | (index >= shape)).any(axis=1)
            active, point, index = active[~outside], point[~outside], index[~outside]
            if not len(active):
                break
            flat = np.ravel_multi_index(tuple(index.T), scene.shape)
            hit = occupied[flat].copy()
            if hit.any():
                rows = np.flatnonzero(hit)
                local = np.clip(np.floor((point[rows] - index[rows] + .5) * n).astype(np.int64), 0, n - 1)
                bit = (local[:, 0] * n + local[:, 1]) * n + local[:, 2]
                masks = opened(flat[rows])
                hit[rows[masks[np.arange(len(rows)), bit]]] = False
            blocked[active[hit]] = True
            keep = ~hit
            active, flat = active[keep], flat[keep]
            if len(ids) and len(active):
                where = np.clip(np.searchsorted(ids, flat), 0, len(ids) - 1)
                wet = ids[where] == flat
                if wet.any():
                    thickness[active[wet]] += fill[where[wet]] * step_mm
                    pairs.append(np.column_stack((active[wet], flat[wet])))
        # A partial wall cell's own liquid: its open fraction of the path across the cell box.
        if len(ids) and len(owners):
            cells = np.asarray(wall, dtype=np.int64)[owners]
            where = np.clip(np.searchsorted(ids, cells), 0, len(ids) - 1)
            wet = (ids[where] == cells) & occupied[cells]
            if wet.any():
                rows = np.flatnonzero(wet)
                caps = lookup.capacities(cells[rows])
                axis = np.argmax(np.abs(normals[rows]), axis=1)
                unit = direction / np.linalg.norm(direction)
                spacing = np.asarray(scene.spacing, dtype=float)
                cosine = np.abs(unit[axis])
                diagonal = float(np.linalg.norm(spacing))
                path = np.minimum(spacing[axis] / np.maximum(cosine, 1e-12), diagonal)
                share = caps / float(lookup.capacity_q)
                thickness[rows] += fill[where[rows]] * share * path
                pairs.append(np.column_stack((rows, cells[rows])))
        pairs = np.unique(np.concatenate(pairs), axis=0) if pairs else np.zeros((0, 2), dtype=np.int64)
        return blocked, thickness, pairs


def export_body(lookup, geo, body, capacity_q, n):
    """Renderer record of one body's container (``container`` of a revision 4 ``fluidBodiesV2`` body).

    ``partial``: [cell, capacity mm^3, open-sub-sample words] of the body's
    partial cells (bit order of the removal field; a set bit is open space);
    every other body cell is a free cell holding a full voxel.
    ``volumeHeight``: breakpoints [height mm, held mm^3] of the body's
    volume-height relation (piecewise linear between them); ``heldAtLevelMm3``
    is the relation at the body's level (None for a body spilling over a saddle,
    whose lower basin has its own level).
    """
    cells = np.asarray(body['cells'], dtype=np.int64)
    pos, ze, te, ce = lookup.elements(cells)
    partial = []
    words = rf.WORD_BITS
    for c in cells.tolist():
        entry = lookup.partial.get(c)
        if entry is not None and not lookup._raster(np.asarray([c], dtype=np.int64))[0]:
            mask = entry[3]
            packed = rf._pack(mask, (len(mask) + words - 1) // words)
            partial.append([int(c), entry[0] / SCALE, [int(w) for w in packed]])
    points = np.unique(np.concatenate([ze - te / 2., ze + te / 2.])) if len(ze) else np.zeros(0)
    relation = [[float(h), held(ze, te, ce, float(h)) / SCALE] for h in points.tolist()]
    level = body.get('levelMm')
    at_level = None if level is None or body.get('subLevelMm') is not None else held(ze, te, ce, float(level)) / SCALE
    return {'subSamplesPerAxis': n, 'partial': partial, 'volumeHeight': relation, 'heldAtLevelMm3': at_level}
