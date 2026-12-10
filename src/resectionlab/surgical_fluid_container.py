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

import numpy as np

from . import surgical_removal_field as rf
from .surgical_fluid_hydrostatic import SCALE, FreeLookup
from .surgical_occupancy import values_many

REVISION = 4
# assumed-research: liquid within one bore radius ahead of the mouth face is drawn in.
# No measurement of the capture range of a neurosurgical suction mouth in a pool is used.
APERTURE_REACH_BORE_RADII = 1.
# Spacing (mm) of the deterministic sample lattice of the capture cylinder.
APERTURE_SAMPLE_MM = .2
DIAGNOSTICS_KEPT = 16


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
    if changed or gone or found.signature != tag:
        found.version += 1
        names = sorted(found.entries, key=int)
        sources = np.asarray([int(n_) for n_ in names], dtype=np.int64)
        owners = np.asarray(values_many(occupancy, sources), dtype=np.int64) if len(sources) else sources
        where = dict(zip(sources.tolist(), sources.tolist()))
        moved = sources[owners != sources + 1].tolist() if len(sources) else []
        if moved:
            where.update(rf.locations(engine, moved))
        dz = _offsets(_geometry(engine), n)
        spatial = {}
        for name, source in zip(names, sources.tolist()):
            cell = where.get(source)
            if cell is None:
                continue
            opened = found.entries[name][1]
            if not opened.any():
                continue
            spatial[int(cell)] = _elements(dz, opened, capacity_q, count)
        found.spatial = spatial
        found.signature = tag
    return found


def _geometry(engine):
    from .surgical_fluid_hydrostatic import geometry
    return geometry(engine)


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
        self.key = self.key + ((REVISION, self.found.version if self.found is not None else 0),)
        self._faces = {}

    def _raster(self, cells):
        return FreeLookup.many(self, cells)

    def _extend(self, cells):
        """Lazily add never-edited pia-clipped exterior cells (pia-clipped boundary only)."""
        if not self.pia or not len(cells):
            return
        todo = [c for c in np.asarray(cells, dtype=np.int64).tolist() if c not in self.partial]
        if todo:
            self.partial.update(exterior_open(self.engine, self.found, self.occupancy, self.tag, todo, self._raster,
                                              self.capacity_q, self.geo))

    def many(self, cells):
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
                self._extend([cell])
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
        cells = np.asarray(cells, dtype=np.int64)
        free = self._raster(cells)
        caps = np.where(free, self.capacity_q, 0).astype(np.int64)
        if self.partial and len(cells):
            rows = np.flatnonzero(~free)
            if len(rows):
                self._extend(cells[rows])
                blocked = self.blocked_set
                caps[rows] = [self.partial[c][0] if c in self.partial and c not in blocked else 0
                              for c in cells[rows].tolist()]
        return caps

    def elements(self, cells):
        """(position, height, vertical extent, quanta) of the volume-height elements of ``cells`` (by position)."""
        cells = np.asarray(cells, dtype=np.int64)
        z = self.geo.heights(cells)
        free = self._raster(cells)
        t = self.geo.thickness
        pos, ze, te, ce = [np.flatnonzero(free)], [z[free]], [np.full(int(free.sum()), t)], \
            [np.full(int(free.sum()), float(self.capacity_q))]
        rows = np.flatnonzero(~free)
        if len(rows) and self.partial:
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
            return math.inf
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
        level = end_level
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
