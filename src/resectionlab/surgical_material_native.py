"""Native polytope builder of material boundary ``pia-clipped-v3`` over a resident typed lattice mirror.

``surgical_material_boundary.polytopes`` is the reference: it gathers the
quantised carve front ``phi_uncut`` (the ``uncutDistance`` word lists of the
removal field) and pial distance ``phi_pia`` (the per-scene ``_Table``) of every
source cell near a query, decodes them per query, and enumerates the convex
polytopes of the drawn zero set in NumPy. ``polytopes`` here returns the same
``Polytopes`` (owners, bits, codes, vertices, counts, centres, radii, bit for
bit) from the compiled builder ``resectionlab._material_cpp``:

* **Lattice mirror** (``_Mirror``, one per scene, sub-sample count and table
  law): contiguous int8 rows of ``phi_pia`` (scene-static, filled once per cell
  from ``_Table.info``) and of ``phi_uncut`` (pushed from the field). The field
  dict stays canonical: every query first reconciles the mirror with the
  querying engine's ``uncutDistance`` dict. The invalidation key is the identity
  of each stored word list: ``record_front`` always stores a fresh list and
  ``reconcile`` pops entries, so an entry whose list object is the one last
  mirrored is unchanged. A different object (a carve, a fork's copy, a rollback)
  is compared by content and decoded only when the words differ. The mirror
  holds a reference to every list it mirrors, so an identity is never reused.
* **Owners, kinds and transport** stay references read per query (the occupancy
  owners of the needed cells, ``_kind_table``, the cut transport), exactly as
  the reference reads them.
* **Builder** (``Lattice.cubes``, ``needed``, ``polys``, ``shift`` and
  ``bounds``): integer-exact feasibility, the barycentric weights as IEEE
  divisions of exact integers, the 4-term contraction as NumPy's fused chain.
  The world map keeps the reference's matrix product
  (``shifted @ affine[:3, :3].T + affine[:3, 3]``) in NumPy on the same array,
  and points of transported owners go through the same ``points_ras``. The
  final ``Polytopes`` is built by its own constructor.

Selection: ``RESECTIONLAB_REFERENCE_PATHS=material-polytope-builder`` runs the
reference; so does a missing binary (``python -m resectionlab.build_material_native``),
a binary that does not match its build receipt, or a load-time qualification
of the contraction and bound orders against this NumPy build that fails.
``polytopes`` returns None in those cases and the caller runs the reference.
Run-time memos are lower-case module globals: ``surgical_verified_cache``
fingerprints upper-case module globals as constants.
"""
from __future__ import annotations

import hashlib
from importlib import import_module
from importlib.util import find_spec
import json
import math
from pathlib import Path
from threading import RLock

import numpy as np

from . import reference_paths

REFERENCE = 'material-polytope-builder'
MODULE = 'resectionlab._material_cpp'
_MAX_MIRRORS = 4

# Run-time state (lower-case on purpose; see the module docstring).
_selection = None
_lock = RLock()
_mirrors = {}
_counters = {'native': 0, 'unavailable': 0, 'uncutDecoded': 0, 'uncutReused': 0, 'uncutDropped': 0,
             'piaRows': 0}


def _digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _qualify(native):
    """None when the native contraction and bounds repeat this NumPy build bit for bit, else the reason."""
    rng = np.random.default_rng(20261210)
    for T in (1, 2, 3, 7, 64, 1000):
        for W in (1, 2, 4, 7, 8, 13, 20):
            lam = rng.random((T, W, 4))
            lam[:, :, rng.integers(0, 4)] = 0.
            X = rng.integers(0, 4000, size=(T, 4, 3)).astype(float)
            if not np.array_equal(native.contract(lam, X), np.einsum('tvc,tcd->tvd', lam, X)):
                return f'contraction differs from np.einsum (T={T}, W={W})'
    for P in (1, 2, 5, 100):
        for W in (1, 3, 8, 9, 20):
            vertices = rng.normal(size=(P, W, 3)) * 40. + rng.normal(size=3) * 100.
            centres = vertices.sum(axis=1) / vertices.shape[1]
            radii = np.sqrt(np.sum((vertices - centres[:, None]) ** 2, axis=2)).max(axis=1)
            got = native.bounds(vertices)
            if not (np.array_equal(got[0], centres) and np.array_equal(got[1], radii)):
                return f'bounds differ from NumPy (P={P}, W={W})'
    return None


def _load():
    """(module, binary, digest, reason): the qualified extension or None and why not."""
    specification = find_spec(MODULE)
    if specification is None or specification.origin is None:
        return None, None, None, 'not built'
    binary = Path(specification.origin).resolve()
    from . import build_material_native as recipe
    receipt = binary.with_name(recipe.RECEIPT)
    try:
        build = json.loads(receipt.read_text())
    except (OSError, ValueError):
        return None, binary, None, 'no build receipt'
    digest = _digest(binary)
    if (build.get('schema') != recipe.SCHEMA or build.get('module') != MODULE or build.get('binaryName') != binary.name
            or build.get('binarySha256') != digest or build.get('flags') != list(recipe.FLAGS)
            or build.get('sourceSha256') != _digest(binary.with_name(recipe.SOURCE))
            or build.get('recipeSha256') != _digest(recipe.__file__)):
        return None, binary, digest, 'binary does not match its build receipt'
    try:
        native = import_module(MODULE)
    except ImportError as error:
        return None, binary, digest, f'import failed: {error}'
    reason = _qualify(native)
    if reason is not None:
        return None, binary, digest, reason
    return native, binary, digest, None


_kernels = {}


def kernel(name):
    """A transport kernel of the qualified module (``transport_rows``, ``neighbour_follow``), or None.

    An older binary without the kernel, or a kernel that does not repeat its Python reference bit for bit
    on this NumPy build (``_qualify_transport``), gives None and the caller runs the Python reference.
    """
    native = module()
    if native is None:
        return None
    if name not in _kernels:
        with _lock:
            if name not in _kernels:
                function = getattr(native, name, None)
                _kernels[name] = function if function is not None and _qualify_transport(native, name) is None else None
    return _kernels[name]


def _qualify_transport(native, name):
    """None when the transport kernel ``name`` repeats its Python reference bit for bit, else the reason."""
    from . import surgical_material_boundary as boundary
    from . import surgical_tissue_mechanics_v3 as mechanics
    rng = np.random.default_rng(20261211)
    if name == 'transport_rows':
        transport = mechanics.CutBoundaryTransport.__new__(mechanics.CutBoundaryTransport)
        affine = np.eye(4)
        affine[:3, :3] = rng.normal(size=(3, 3)) * .3 + np.eye(3)
        transport.affine, transport.cells_per_element, transport._split = affine, 2, None
        transport.owner_ids = np.sort(rng.choice(5000, 300, replace=False)).astype(np.int64)
        transport.owner_elements = rng.integers(0, 40, 300).astype(np.int64)
        transport.element_low = rng.integers(0, 20, (40, 3)).astype(float) - .5
        transport.corners = rng.normal(size=(40, 8, 3)) * .2
        for count in (1, 3, 8, 1000):
            pick = rng.integers(0, 300, count)
            owners = np.where(rng.random(count) < .8, transport.owner_ids[pick], 9999)
            index = transport.element_low[transport.owner_elements[pick]] + rng.random((count, 3)) * 2.2 - .1
            ras, supported = transport.points_ras(owners, index)
            displacement, accepted = native.transport_rows(transport.owner_ids, transport.owner_elements,
                                                           transport.element_low, 2., transport.corners, owners, index)
            mine = index @ affine[:3, :3].T + affine[:3, 3]
            mine[accepted] += displacement[accepted]
            if not (np.array_equal(mine, ras) and np.array_equal(accepted, supported)):
                return f'transport_rows differs from points_ras (count={count})'
        return None
    if name == 'neighbour_follow':
        g = rng.random((5000, 3))
        if not np.array_equal(native.sumsq3(g), np.einsum('rd,rd->r', g, g)) or not np.array_equal(
                native.sumsq3(g), np.einsum('rkd,rkd->rk', g[:, None], g[:, None])[:, 0]):
            return 'sumsq3 differs from np.einsum'
        shape = np.array([12, 14, 16], dtype=np.int64)
        for count in (1, 7, 2000):
            owner = rng.integers(0, int(np.prod(shape)), count)
            voxel = np.column_stack(np.unravel_index(owner, tuple(shape))) + rng.random((count, 3)) - .5
            voxel[: count // 2] = np.round(voxel[: count // 2] * 4.) / 4.             # lattice values: ties
            patch = np.unique(rng.integers(0, int(np.prod(shape)), int(np.prod(shape)) // 3))
            want = boundary.neighbour_follow_reference(shape, patch, owner, voxel)
            got = native.neighbour_follow(shape, patch, owner, voxel)
            if not all(np.array_equal(x, y) for x, y in zip(want, got, strict=True)):
                return f'neighbour_follow differs from its reference (count={count})'
        return None
    return f'unknown kernel {name}'


def module():
    """The qualified compiled builder, or None (reference selected, not built, or not qualified)."""
    global _selection
    if reference_paths.use_reference(REFERENCE):
        return None
    if _selection is None:
        with _lock:
            if _selection is None:
                _selection = _load()
    return _selection[0]


def status():
    """The selected mode and, for native, the binary digest; for reference, why."""
    if reference_paths.use_reference(REFERENCE):
        return {'mode': 'reference', 'reason': 'selected'}
    native = module()
    if native is None:
        return {'mode': 'reference', 'reason': _selection[3]}
    return {'mode': 'native', 'binarySha256': _selection[2]}


def strict_live_identity():
    """The selected mode and loaded binary identity, for the verified-cache fingerprint (no paths)."""
    if reference_paths.use_reference(REFERENCE):
        return {'mode': 'reference', 'reason': 'selected'}
    module()
    native, _, digest, reason = _selection
    if native is None:
        return {'mode': 'reference', 'reason': reason, 'binarySha256': digest}
    from . import build_material_native as recipe
    return {'mode': 'native', 'module': MODULE, 'binarySha256': digest, 'schema': recipe.SCHEMA,
            'flags': list(recipe.FLAGS)}


def counters():
    return dict(_counters)


class _Mirror:
    """Typed int8 rows of one scene's lattice (``phi_pia``) and of the last reconciled ``phi_uncut``."""

    def __init__(self, native, frame, table):
        self.lattice = native.Lattice(int(frame.n), *(int(v) for v in frame.shape))
        self.table = table
        self.count = int(frame.count)
        self.mirrored = {}  # uncutDistance key -> the word list object whose values the lattice holds

    def reconcile(self, field):
        """Bring the phi_uncut rows to ``field``'s dict; return (decoded, reused, dropped) counts."""
        from .surgical_material_boundary import UNCUT
        stored = field.get(UNCUT) or {}
        mirrored = self.mirrored
        changed = [key for key, words in stored.items() if mirrored.get(key) is not words]
        if not changed and len(stored) == len(mirrored):
            return 0, 0, 0
        dropped = [key for key in mirrored if key not in stored]
        if dropped:
            self.lattice.uncut_drop(np.asarray([int(key) for key in dropped], dtype=np.int64))
            for key in dropped:
                del mirrored[key]
        decode, reused = [], 0
        for key in changed:
            words = stored[key]
            held = mirrored.get(key)
            if held is not None and held == words:
                reused += 1
            else:
                decode.append(key)
            mirrored[key] = words
        if decode:
            # uncut_values' decoding: the little-endian uint32 words viewed as int8, n^3 per cell.
            rows = np.asarray([stored[key] for key in decode], dtype='<u4').view(np.int8).reshape(len(decode), -1)
            if rows.shape[1] != self.count:
                raise ValueError('uncutDistance rows do not hold n^3 values')
            self.lattice.uncut_put(np.asarray([int(key) for key in decode], dtype=np.int64), rows)
        return len(decode), reused, len(dropped)

    def fill_pia(self, cells):
        """phi_pia rows of labelled ``cells`` not mirrored yet, from the scene table."""
        missing = self.lattice.pia_missing(cells)
        if len(missing):
            _, _, values = self.table.info(missing.tolist())
            self.lattice.pia_put(missing, np.ascontiguousarray(values, dtype=np.int8))
        return len(missing)


def _mirror(native, engine, frame, table):
    from . import surgical_material_boundary as boundary
    from . import surgical_removal_field as rf
    law = boundary.LAW_2 if rf.material_boundary(engine) in boundary.FRONT_LAWS else boundary.LAW
    key = (engine.scene.identity, int(frame.n), law)
    mirror = _mirrors.get(key)
    if mirror is None or mirror.table is not table:
        mirror = _mirrors[key] = _Mirror(native, frame, table)
        while len(_mirrors) > _MAX_MIRRORS:
            _mirrors.pop(next(iter(_mirrors)))
    return mirror


def _map(engine, lattice, frame, points, transport, patch, location):
    """surgical_material_boundary._map_lattice_points with the shift computed natively."""
    from . import surgical_material_boundary as boundary
    keys, cells = location if location is not None else (np.empty(0, np.int64), np.empty(0, np.int64))
    shifted, voxel, owner = lattice.shift(np.ascontiguousarray(points, dtype=np.float64), keys, cells)
    world = shifted @ frame.affine[:3, :3].T + frame.affine[:3, 3]
    return boundary._transport_points(engine, frame, owner, voxel, world, transport, patch)


def _empty(boundary):
    return boundary.Polytopes(np.empty(0), np.empty(0), np.empty(0), np.empty((0, 1, 3)), np.empty(0))


def polytopes(engine, a, b, reach, *, sources=None):
    """``surgical_material_boundary.polytopes`` from the native builder, or None when it is not selected.

    The caller applies its own query scope first (``_scoped``), as the reference does.
    """
    native = module()
    if native is None:
        _counters['unavailable'] += 1
        return None
    from . import surgical_material_boundary as boundary
    from . import surgical_removal_field as rf
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    tab = boundary._table(engine, n)
    labels = engine.scene.labels.ravel()
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    # The reference's candidate owners: raster owners of the widened cover and cut-transport owners near it.
    h = float(np.max(frame.spacing)) / n
    cover = np.sort(np.asarray(engine.cells(a, b, reach + math.sqrt(3.) * h), dtype=np.int64))
    spatial, owners = rf._pairs(engine, cover)
    transport, patch, near = rf._cut_transport(engine, field, a, b, reach, edited_only=False)
    location = {}
    for cell, owner in zip(spatial, owners):
        location.setdefault(owner, cell)
    candidates = set(o for o in owners if labels[o]) | set(int(c) for c in np.asarray(near).tolist() if labels[int(c)])
    if sources is not None:
        candidates &= set(int(s) for s in sources)
    if not candidates:
        return _empty(boundary)
    candidates = np.asarray(sorted(candidates), dtype=np.int64)
    with _lock:
        mirror = _mirror(native, engine, frame, tab)
        decoded, reused, dropped = mirror.reconcile(field)
        _counters['uncutDecoded'] += decoded
        _counters['uncutReused'] += reused
        _counters['uncutDropped'] += dropped
        lattice = mirror.lattice
        corner0 = lattice.cubes(candidates)
        location = boundary._location_arrays(location)
        if location is None:
            bound = float(transport.motion_bound_mm) if transport is not None and len(patch) else 0.
            centres = _map(engine, lattice, frame, corner0 + .5, transport, patch, None)
            slack = reach + .5 * math.sqrt(3.) * h + 2. * bound + 1e-9
            corner0 = np.ascontiguousarray(corner0[rf.segment_distance_squared(centres, a, b) <= slack * slack])
            if not len(corner0):
                return _empty(boundary)
        needed = lattice.needed(corner0)
        occupancy = engine.occupancy()
        present = set()
        for row in rf._cell_owners(occupancy, needed.tolist(), rf.values_many(occupancy, needed).tolist()):
            present.update(row)
        present.update(candidates.tolist())
        labelled = labels[needed] > 0
        _counters['piaRows'] += mirror.fill_pia(needed[labelled])
        kept = (np.isin(needed, np.fromiter(present, dtype=np.int64, count=len(present)))
                | np.isin(needed, np.asarray(field['emptied'], dtype=np.int64)))
        owner, bit, points, counts = lattice.polys(corner0, needed, labelled, kept, candidates,
                                                   boundary.unlabelled_uncut(engine))
        if not len(owner):
            return _empty(boundary)
        world = _map(engine, lattice, frame, points.reshape(-1, 3), transport, patch, location).reshape(points.shape)
    codes = rf._kind_table(engine)[labels[owner]]
    centres, radii = native.bounds(world)
    index = np.flatnonzero(np.sqrt(rf.segment_distance_squared(centres, a, b)) - radii <= reach)
    _counters['native'] += 1
    return boundary.Polytopes(owner[index], bit[index], codes[index], world[index], counts[index])
