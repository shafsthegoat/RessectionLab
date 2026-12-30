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
* **Builder** (``Lattice.cubes``, ``needed``, ``polys`` and ``bounds``):
  integer-exact feasibility, the barycentric weights as IEEE divisions of exact
  integers, the 4-term contraction as NumPy's fused chain. The lattice map
  (``lattice_map``) is row-independent by definition
  (``surgical_material_boundary.lattice_map``): the native kernel and the Python
  reference ``lattice_map_reference`` perform the same IEEE operations in the
  same order, and the loader qualifies the kernel against the reference. The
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

from bisect import bisect_left
from collections.abc import MutableMapping, Sequence
from copy import deepcopy
from itertools import count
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
FIELD_REFERENCE = 'material-field-store'
FIELD_KERNELS = 'material-store-kernels'
MODULE = 'resectionlab._material_cpp'
_MAX_MIRRORS = 4

# Run-time state (lower-case on purpose; see the module docstring).
_selection = None
_lock = RLock()
_mirrors = {}
_counters = {'native': 0, 'unavailable': 0, 'uncutDecoded': 0, 'uncutReused': 0, 'uncutDropped': 0,
             'piaRows': 0, 'residentHits': 0, 'residentMisses': 0,
             'cubeStampBumps': 0, 'transportReference': 0}
_transport_reference_reasons = dict.fromkeys(('reference-path', 'unavailable', 'other-type'), 0)
_field_fallbacks = {}
_field_stamps = count(1)
# RESECTIONLAB_REFERENCE_PATHS name: ``material-polytope-resident`` builds every gather directly instead of answering
# a gather whose inputs are unchanged from the held result (``_Mirror.held``).
RESIDENT = 'material-polytope-resident'
# ``material-polytope-fused`` maps the cube centres and the polytope vertices with ``lattice_map`` on whole arrays and
# bounds and filters them in NumPy instead of the fused native pass (``select_cubes``, ``Lattice.polys_mapped``).
FUSED = 'material-polytope-fused'
_HELD_GATHERS = 16
_CACHED_CUBES = 200_000  # CubeCache bound: past it the cache is emptied (about 0.5 KB a cube with its polytopes)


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
_kernel_reasons = {}


def kernel(name):
    """A kernel of the qualified module (``lattice_map``), or None.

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
                try:
                    reason = 'missing binding' if function is None else _qualify_transport(native, name)
                except (TypeError, ValueError) as error:
                    reason = f'{name} rejected qualification inputs: {error}'
                _kernels[name] = function if reason is None else None
                if reason is not None:
                    _kernel_reasons[name] = reason
    return _kernels[name]


def _qualify_transport(native, name):
    """None when the kernel ``name`` repeats its Python reference bit for bit, else the reason."""
    from . import surgical_material_boundary as boundary
    if name == 'lattice_map':
        for case in _lattice_map_cases():
            frame, points, transport, patch, location, follow = case
            want = boundary.lattice_map_reference(frame, points, transport, patch, location, follow)
            keys, cells = location if location is not None else (np.empty(0, np.int64), np.empty(0, np.int64))
            got = native.lattice_map(points, int(frame.n), np.asarray(frame.shape, dtype=np.int64), frame.affine[:3],
                                     keys, cells, transport.affine[:3], transport.owner_ids, transport.owner_elements,
                                     transport.element_low, float(transport.cells_per_element), transport.corners,
                                     np.unique(patch), follow, *boundary._split_arrays(transport))
            if got.tobytes() != want.tobytes():
                return f'lattice_map differs from lattice_map_reference ({len(points)} points)'
        if hasattr(native, 'transport_rows'):
            return _qualify_split_rows(native)
        return None
    if name == 'transport_rows':
        return _qualify_split_rows(native)
    return f'unknown kernel {name}'


class _QualifyFrame:
    def __init__(self, n, shape, affine):
        self.n, self.shape, self.affine = n, shape, affine


def _lattice_map_cases():
    """Random lattice maps with owners drawn elsewhere, unsupported and non-finite rows, ties and patch edges."""
    from . import surgical_tissue_mechanics_v3 as mechanics
    rng = np.random.default_rng(20261211)
    shape = (12, 14, 16)
    for count, n in ((1, 4), (7, 2), (3000, 4), (3000, 3)):
        affine = np.eye(4)
        affine[:3, :3] = rng.normal(size=(3, 3)) * .4 + np.diag([.9, -1.1, 1.3])
        affine[:3, 3] = rng.normal(size=3) * 60.
        frame = _QualifyFrame(n, shape, affine)
        transport = mechanics.CutBoundaryTransport.__new__(mechanics.CutBoundaryTransport)
        t_affine = affine.copy()
        t_affine[:3, 3] += rng.normal(size=3) * 1e-3
        cells = int(np.prod(shape))
        transport.affine, transport.cells_per_element, transport._split = t_affine, 2, None
        transport.owner_ids = np.unique(rng.integers(0, cells, cells // 3)).astype(np.int64)
        elements = 60
        transport.owner_elements = rng.integers(0, elements, len(transport.owner_ids)).astype(np.int64)
        ijk = np.column_stack(np.unravel_index(transport.owner_ids, shape))
        low = np.zeros((elements, 3))
        low[transport.owner_elements] = ijk - .5 - rng.integers(0, 2, (len(ijk), 3))
        transport.element_low = low
        corners = rng.normal(size=(elements, 8, 3)) * .2
        corners[0, 3, 1] = np.nan                                  # a non-finite element
        transport.corners = corners
        points = rng.random((count, 3)) * (np.asarray(shape) * n - 1)
        points[: count // 2] = np.round(points[: count // 2] * 4.) / 4.  # lattice values: ties and box faces
        patch = transport.owner_ids
        moved = rng.choice(cells, min(cells, 40), replace=False)
        keys = np.sort(moved).astype(np.int64)
        location = (keys, rng.integers(0, cells, len(keys)).astype(np.int64)) if count > 1 else None
        for follow in (True, False):
            yield frame, points, transport, patch, location, follow

    frame, transport, voxel = _split_case()
    points = (voxel + .5) * frame.n - .5
    for follow in (True, False):
        yield frame, points, transport, transport.owner_ids, None, follow


def _split_case():
    """A two-piece block with a shared face, a removed sub-sample, and a following neighbour."""
    from . import surgical_tissue_mechanics_v3 as mechanics
    frame = _QualifyFrame(4, (5, 5, 5), np.eye(4))
    transport = mechanics.CutBoundaryTransport.__new__(mechanics.CutBoundaryTransport)
    transport.affine, transport.cells_per_element = frame.affine, 1
    transport.owner_ids = np.array([np.ravel_multi_index((2, 2, 2), frame.shape)], dtype=np.int64)
    transport.owner_elements = np.array([0], dtype=np.int64)
    transport.element_low = np.full((2, 3), 1.5)
    transport.corners = np.broadcast_to(np.array([[.375, .25, -.125], [-.25, .5, .625]])[:, None, :],
                                        (2, 8, 3)).copy()
    labels = np.broadcast_to(np.array([0, 1, -1, 1], dtype=np.int8), (1, 4, 4, 4)).copy()
    transport._split = (np.array([0, 0], dtype=np.int64), labels, np.array([[0, 1]], dtype=np.int64))
    voxel = np.array([[2., 2., 1.75], [2., 2., 1.875], [2., 2., 2.125], [2.6, 2., 2.]])
    return frame, transport, voxel


def _qualify_split_rows(native):
    from . import surgical_material_boundary as boundary
    from . import surgical_tissue_mechanics_v3 as mechanics
    _, transport, voxel = _split_case()
    owners = np.repeat(transport.owner_ids, len(voxel))
    t = voxel - transport.element_low[0]
    supported = ((t >= 0.) & (t <= 1.)).all(axis=1)
    row = transport.piece_elements(np.zeros(supported.sum(), np.int64), t[supported])
    want = np.zeros_like(voxel)
    want[supported] = np.einsum('nc,ncd->nd', mechanics._corner_weights(t[supported]), transport.corners[row])
    got, admits = native.transport_rows(transport.owner_ids, transport.owner_elements, transport.element_low,
                                       float(transport.cells_per_element), transport.corners, owners, voxel,
                                       *boundary._split_arrays(transport))
    if not np.array_equal(admits, supported) or got.tobytes() != want.tobytes():
        return 'transport_rows differs from the reference on split rows'
    return None


def _qualified_module():
    global _selection
    if _selection is None:
        with _lock:
            if _selection is None:
                _selection = _load()
    return _selection[0]


def module():
    """The qualified compiled builder, or None (reference selected, not built, or not qualified)."""
    return None if reference_paths.use_reference(REFERENCE) else _qualified_module()


MASK_ROW = 1
EMPTY_ROW = 2
FRONT_ROW = 4
_ROW_KINDS = (MASK_ROW, EMPTY_ROW, FRONT_ROW)
_ORDER_COLUMNS = ('', 'maskOrder', '', '', 'frontOrder')


class _NumpyFieldStore:
    """The material columns used when the extension is unavailable."""

    def __init__(self, n, limit):
        if n not in (2, 4, 8) or limit < 1:
            raise ValueError('invalid material store frame')
        self.n, self.limit = n, limit
        self.count = n ** 3
        self.words = (self.count + 31) // 32
        self.serial = self.stamp = 0
        self._index = {}
        self._sizes = dict.fromkeys(_ROW_KINDS, 0)
        self._columns = {
            'cells': np.empty(0, np.int64), 'flags': np.empty(0, np.uint8),
            'mask': np.empty((0, self.words), '<u4'), 'uncut': np.empty((0, self.count), np.int8),
            'revision': np.empty(0, np.uint64), 'maskOrder': np.empty(0, np.uint64),
            'frontOrder': np.empty(0, np.uint64),
        }

    def fork(self):
        other = type(self)(self.n, self.limit)
        other.serial, other.stamp = self.serial, self.stamp
        other._index = self._index.copy()
        other._sizes = self._sizes.copy()
        length = len(self._index)
        other._columns = {name: value[:length].copy() for name, value in self._columns.items()}
        return other

    def column(self, name):
        used = self._columns[name][:len(self._index)]
        # A readonly memoryview of a writable ndarray exposes its writable exporter.
        # Pin immutable storage for external NumPy readers on this fallback.
        return np.frombuffer(used.tobytes(), used.dtype).reshape(used.shape)

    def size(self, kind):
        return self._sizes[kind]

    def has(self, kind, cell):
        self.size(kind)
        row = self._index.get(cell)
        return row is not None and bool(self._columns['flags'][row] & kind)

    def keys(self, kind):
        self.size(kind)
        columns = self._columns
        rows = np.flatnonzero(columns['flags'][:len(self._index)] & kind)
        ids = columns['cells'][rows]
        if kind == EMPTY_ROW:
            return np.sort(ids).tolist()
        return ids[np.argsort(columns[_ORDER_COLUMNS[kind]][rows])].tolist()

    def row(self, kind, cell):
        if not self.has(kind, cell) or kind == EMPTY_ROW:
            raise KeyError(str(cell))
        slot = self._index[cell]
        values = self._columns['mask'][slot] if kind == MASK_ROW else self._columns['uncut'][slot].view('<u4')
        return values.tolist()

    def record(self, kind):
        return {str(cell): self.row(kind, cell) for cell in self.keys(kind)}

    def _writable_slot(self, cell):
        row = self._index.get(cell)
        if row is None:
            columns = self._columns
            row = len(self._index)
            if row == len(columns['cells']):
                capacity = max(1, row * 2)
                grown = {}
                for name, value in columns.items():
                    grown[name] = np.empty((capacity, *value.shape[1:]), value.dtype)
                    grown[name][:row] = value[:row]
                self._columns = columns = grown
            columns['cells'][row] = cell
            columns['flags'][row] = 0
            columns['mask'][row] = 0
            columns['uncut'][row] = 127
            columns['maskOrder'][row] = columns['frontOrder'][row] = 0
            self._index[cell] = row
        self.serial += 1
        self.stamp = next(_field_stamps)
        self._columns['revision'][row] = self.serial
        return row

    def put(self, kind, cell, values):
        self.size(kind)
        width = self.words if kind == MASK_ROW else self.count // 4 if kind == FRONT_ROW else 0
        if (not 0 <= cell < self.limit or values.dtype != np.dtype('<u4')
                or values.shape != (width,) or not values.flags.c_contiguous or not values.flags.aligned):
            raise ValueError('invalid material row')
        if kind == MASK_ROW and self.count < 32 and values[0] >= 1 << self.count:
            raise ValueError('material mask has padding bits')
        row = self._writable_slot(cell)
        columns = self._columns
        if not columns['flags'][row] & kind:
            self._sizes[kind] += 1
            if kind != EMPTY_ROW:
                columns[_ORDER_COLUMNS[kind]][row] = self.serial
        columns['flags'][row] |= kind
        if kind == MASK_ROW:
            columns['mask'][row] = values
        elif kind == FRONT_ROW:
            columns['uncut'][row] = values.view(np.int8)

    def drop(self, kind, cell):
        if not self.has(kind, cell):
            return
        row = self._writable_slot(cell)
        self._columns['flags'][row] &= np.uint8(255 ^ kind)
        self._sizes[kind] -= 1
        if kind == MASK_ROW:
            self._columns['mask'][row] = 0
        if kind == FRONT_ROW:
            self._columns['uncut'][row] = 127

    def gather(self, sources, masks, uncut):
        if sources.dtype != np.dtype(np.int64) or sources.ndim != 1 or not sources.flags.c_contiguous:
            raise ValueError('invalid material sources')
        shape = (len(sources), self.count)
        bits = np.ones(shape, bool) if masks else None
        edited = np.zeros(len(sources), bool) if masks else None
        distances = np.full(shape, 127, np.int8) if uncut else None
        columns = self._columns
        for i, source in enumerate(sources.tolist()):
            row = self._index.get(source)
            if row is None:
                continue
            flags = columns['flags'][row]
            if masks and flags & MASK_ROW:
                edited[i] = True
                bits[i] = np.unpackbits(columns['mask'][row].view(np.uint8), bitorder='little')[:self.count]
            if uncut and flags & FRONT_ROW:
                distances[i] = columns['uncut'][row]
        return bits, edited, distances


def _new_field_store(n, limit):
    native = _qualified_module() if np.little_endian else None
    store_type = getattr(native, 'FieldStore', _NumpyFieldStore)
    if store_type is _NumpyFieldStore:
        note_field_fallback('numpy')
    return store_type(n, limit)


def _fork_store(store, memo):
    identity = id(store)
    if identity not in memo:
        memo[identity] = store.fork()
    return memo[identity]


def _checked_cell(key, limit, *, string):
    if string and type(key) is str:
        try:
            result = int(key)
        except ValueError:
            raise KeyError(key) from None
        if str(result) == key and 0 <= result < limit:
            return result
    if not string and type(key) is int and 0 <= key < limit:
        return key
    raise KeyError(key)


class _PackedWords(tuple):
    """Immutable row export, with the comparison semantics of the recorded word list."""

    def __eq__(self, other):
        if type(other) is list:
            other = tuple(other)
        return tuple.__eq__(self, other)

    def __ne__(self, other):
        result = self.__eq__(other)
        return NotImplemented if result is NotImplemented else not result


class _FieldRows(MutableMapping):
    def __init__(self, store, kind):
        self.store, self.kind = store, kind
        self._order = None
        self._exports = {}

    def __getitem__(self, key):
        cell = _checked_cell(key, self.store.limit, string=True)
        if key not in self._exports:
            self._exports[key] = _PackedWords(self.store.row(self.kind, cell))
        return self._exports[key]

    def get(self, key, default=None):
        # Sparse probes usually miss. Avoid constructing a native KeyError
        # across the extension boundary for each absent mask or front.
        if not reference_paths.use_reference('material-lookup-errors') and key not in self:
            return default
        return MutableMapping.get(self, key, default)

    def __contains__(self, key):
        try:
            cell = _checked_cell(key, self.store.limit, string=True)
        except KeyError:
            return False
        return key in self._exports or self.store.has(self.kind, cell)

    def __iter__(self):
        if self._order is None:
            self._order = tuple(map(str, self.store.keys(self.kind)))
        return iter(self._order)

    def __len__(self):
        return self.store.size(self.kind)

    def _checked_words(self, words):
        count = self.store.n ** 3
        width = (count + 31) // 32 if self.kind == MASK_ROW else count // 4
        if (type(words) not in (list, tuple, _PackedWords) or len(words) != width
                or any(type(word) is not int or not 0 <= word <= 0xffffffff for word in words)
                or (self.kind == MASK_ROW and count < 32 and words[0] >= 1 << count)):
            raise ValueError('invalid material row words')
        return np.asarray(words, dtype='<u4')

    def __setitem__(self, key, words):
        cell = _checked_cell(key, self.store.limit, string=True)
        row = self._checked_words(words)
        if self._order is not None and key not in self:
            self._order = None
        self.store.put(self.kind, cell, row)
        self._exports.pop(key, None)

    def __delitem__(self, key):
        cell = _checked_cell(key, self.store.limit, string=True)
        if key not in self:
            raise KeyError(key)
        self.store.drop(self.kind, cell)
        self._exports.pop(key, None)
        self._order = None

    def replace(self, other):
        if other is self:
            return
        rows = [(_checked_cell(key, self.store.limit, string=True), self._checked_words(words))
                for key, words in other.items()]
        for cell in self.store.keys(self.kind):
            self.store.drop(self.kind, cell)
        for cell, words in rows:
            self.store.put(self.kind, cell, words)
        self._exports.clear()
        self._order = None

    def invalidate(self, sources):
        self._order = None
        for source in sources:
            self._exports.pop(str(source), None)

    def copy(self):
        return self.store.record(self.kind)

    def __deepcopy__(self, memo):
        result = type(self)(_fork_store(self.store, memo), self.kind)
        result._order = self._order
        result._exports = self._exports.copy()
        memo[id(self)] = result
        return result


_no_words = np.empty(0, '<u4')
_no_words.flags.writeable = False


class _Emptied(Sequence):
    def __init__(self, store):
        self.store = store
        self._ids = None

    def __len__(self):
        return self.store.size(EMPTY_ROW)

    def __getitem__(self, index):
        if self._ids is None:
            self._ids = tuple(self.store.keys(EMPTY_ROW))
        return self._ids[index]

    def __contains__(self, cell):
        return type(cell) is int and 0 <= cell < self.store.limit and self.store.has(EMPTY_ROW, cell)

    def __eq__(self, other):
        if type(other) in (list, tuple, _Emptied):
            return tuple(self) == tuple(other)
        return NotImplemented

    def add(self, cell):
        cell = _checked_cell(cell, self.store.limit, string=False)
        if cell in self:
            raise ValueError('duplicate emptied material source')
        self.store.put(EMPTY_ROW, cell, _no_words)
        self._ids = None

    def insert(self, index, cell):
        if index != bisect_left(self, cell):
            raise ValueError('emptied material sources must be sorted')
        self.add(cell)

    def append(self, cell):
        self.insert(len(self), cell)

    def replace(self, cells):
        if cells is self:
            return
        cells = [_checked_cell(cell, self.store.limit, string=False) for cell in cells]
        if any(a >= b for a, b in zip(cells, cells[1:])):
            raise ValueError('emptied material sources must be sorted and unique')
        for cell in self.store.keys(EMPTY_ROW):
            self.store.drop(EMPTY_ROW, cell)
        for cell in cells:
            self.store.put(EMPTY_ROW, cell, _no_words)
        self._ids = None

    def __deepcopy__(self, memo):
        result = type(self)(_fork_store(self.store, memo))
        result._ids = self._ids
        memo[id(self)] = result
        return result


class MaterialField(MutableMapping):
    """The removal field's ordered JSON shape backed by the one typed row store."""

    def __init__(self, data, limit):
        self.store = _new_field_store(data['declaration']['subSamplesPerAxis'], limit)
        self._data = {}
        for key, value in data.items():
            self[key] = value

    def __getitem__(self, key):
        return self._data[key]

    def __contains__(self, key):
        return key in self._data

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)

    def __setitem__(self, key, value):
        if key in ('cells', 'uncutDistance', 'emptied'):
            rows = self._data.get(key)
            if rows is None:
                if key == 'emptied':
                    rows = _Emptied(self.store)
                else:
                    rows = _FieldRows(self.store, MASK_ROW if key == 'cells' else FRONT_ROW)
            rows.replace(value)
            value = rows
        self._data[key] = value

    def __delitem__(self, key):
        value = self._data[key]
        if type(value) is _FieldRows:
            value.replace({})
        elif type(value) is _Emptied:
            value.replace(())
        del self._data[key]

    def setdefault(self, key, value=None):
        if key not in self._data:
            self[key] = value
        return self._data[key]

    def __deepcopy__(self, memo):
        result = type(self).__new__(type(self))
        memo[id(self)] = result
        result.store = _fork_store(self.store, memo)
        result._data = deepcopy(self._data, memo)
        return result

    def write_front(self, sources, values):
        stored = self.setdefault('uncutDistance', {})
        put = getattr(self.store, 'put_front', None)
        if put is None or reference_paths.use_reference(FIELD_KERNELS):
            for source, row in zip(sources, values, strict=True):
                stored[str(source)] = row.view('<u4').tolist()
            return
        put(np.ascontiguousarray(sources, dtype=np.int64), np.ascontiguousarray(values, dtype=np.int8))
        stored.invalidate(sources)

    def write_masks(self, sources, masks, rows):
        put = getattr(self.store, 'put_masks', None)
        if put is None or reference_paths.use_reference(FIELD_KERNELS):
            return False
        changed = np.asarray(sources, dtype=np.int64)[rows]
        put(changed, masks[rows])
        self._data['cells'].invalidate(changed)
        self._data['emptied']._ids = None
        return True

    def json_view(self):
        """Ordered builtin containers for synchronous encoding."""
        return {key: value.copy() if type(value) is _FieldRows else list(value) if type(value) is _Emptied else value
                for key, value in self._data.items()}

    def column(self, name):
        """Pinned read-only typed rows in slot order."""
        return np.asarray(self.store.column(name))


def status():
    """The selected mode and, for native, the binary digest; for reference, why."""
    if reference_paths.use_reference(REFERENCE):
        return {'mode': 'reference', 'reason': 'selected'}
    native = module()
    if native is None:
        return {'mode': 'reference', 'reason': _selection[3]}
    result = {'mode': 'native', 'binarySha256': _selection[2]}
    if _kernel_reasons:
        result['kernelReasons'] = dict(_kernel_reasons)
    return result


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


def field_identity():
    if reference_paths.use_reference(FIELD_REFERENCE):
        return {'mode': 'dict'}
    native = _qualified_module() if np.little_endian else None
    if not hasattr(native, 'FieldStore'):
        return {'mode': 'numpy', 'reason': _selection[3] if _selection else 'non-little-endian host'}
    return {'mode': 'native', 'binarySha256': _selection[2]}


def field_byte_counts():
    """Measured column copies, row writes and allocated gather output of the native owner."""
    if reference_paths.use_reference(FIELD_REFERENCE):
        return {}
    native = _qualified_module() if np.little_endian else None
    count_bytes = getattr(getattr(native, 'FieldStore', None), 'byte_counts', None)
    return count_bytes() if count_bytes is not None else {}


def counters():
    return {**_counters, 'transportReferenceByReason': dict(_transport_reference_reasons),
            'fieldFallbackByReason': dict(_field_fallbacks)}


def note_field_fallback(reason):
    _field_fallbacks[reason] = _field_fallbacks.get(reason, 0) + 1


def note_transport_reference(reason):
    _counters['transportReference'] += 1
    _transport_reference_reasons[reason] += 1


class _LatticeCache:
    """Derived scene-static rows and polytope scratch shared across material queries."""

    def __init__(self, native, frame, table):
        self.lattice = native.Lattice(int(frame.n), *(int(v) for v in frame.shape))
        self.table = table
        self.count = int(frame.count)
        self.transport, self.transport_epoch = None, 0  # the last cut transport seen and its content epoch
        self.held = {}  # capsule key -> (inputs, frozen Polytopes) of the last gathers (``_HELD_GATHERS``)
        self.cubes = None  # native CubeCache of this lattice (``_build_fused``), made on first use

    def cube_cache(self, native):
        """This lattice's cube cache, or None when the loaded binary has none."""
        if self.cubes is None and hasattr(native, 'CubeCache'):
            self.cubes = native.CubeCache(_CACHED_CUBES)
        return self.cubes

    def inputs(self, engine, field, transport, material_stamp):
        """Everything a direct gather reads besides its capsule, by value or by identity (``_same_inputs``).

        The phi_uncut rows (``material_epoch``), the cut transport's content (``transport_epoch``), the occupancy
        owner (replaced, never mutated, when removal, holds, fragments, deformation or exposure change), the emptied
        cells, the kind table and the unlabelled-cell value. The phi_pia rows are scene-static.
        """
        from . import surgical_label_boundary as label_boundary
        from . import surgical_material_boundary as boundary
        from . import surgical_removal_field as rf
        if transport is not self.transport:
            if not _same_transport(self.transport, transport):
                self.transport_epoch += 1
            self.transport = transport
        emptied = None if type(field) is MaterialField else tuple(field['emptied'])
        return (material_stamp, self.transport_epoch, engine.occupancy(), emptied,
                rf._kind_table(engine), boundary.unlabelled_uncut(engine), label_boundary.displaced_key(engine))

    def fill_vacant(self, cells):
        """Vacant rows (label boundary) of ``cells`` not mirrored yet, from the scene's label table."""
        missing = self.lattice.vacant_missing(cells)
        if len(missing):
            rows = self.table.vacant(missing.tolist())
            skin = np.asarray([r is not None for r in rows], dtype=bool)
            if skin.any():
                held = [r for r in rows if r is not None]
                self.lattice.vacant_put(missing[skin], np.ascontiguousarray(np.stack([r[0] for r in held]), np.int8),
                                        np.ascontiguousarray(np.stack([r[1] for r in held]), np.int8))
            if (~skin).any():
                self.lattice.vacant_none(missing[~skin])
        return len(missing)

    def fill_pia(self, cells):
        """phi_pia rows of labelled ``cells`` not mirrored yet, from the scene table."""
        missing = self.lattice.pia_missing(cells)
        if len(missing):
            _, _, values = self.table.info(missing.tolist())
            self.lattice.pia_put(missing, np.ascontiguousarray(values, dtype=np.int8))
        return len(missing)


class _Mirror(_LatticeCache):
    """The reference dict's carve front, decoded on demand by the legacy mirror."""

    def __init__(self, native, frame, table):
        super().__init__(native, frame, table)
        self.mirrored = {}
        self.material_epoch = 0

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
        if decode or dropped:
            self.material_epoch += 1
        if decode:
            # uncut_values' decoding: the little-endian uint32 words viewed as int8, n^3 per cell.
            rows = np.asarray([stored[key] for key in decode], dtype='<u4').view(np.int8).reshape(len(decode), -1)
            if rows.shape[1] != self.count:
                raise ValueError('uncutDistance rows do not hold n^3 values')
            self.lattice.uncut_put(np.asarray([int(key) for key in decode], dtype=np.int64), rows)
        return len(decode), reused, len(dropped)


def _same_inputs(held, now):
    return (held[0] == now[0] and held[1] == now[1] and held[2] is now[2] and held[3] == now[3]
            and held[4] is now[4] and held[5] == now[5] and held[6] == now[6])


def _same_array(x, y):
    return x is y or (x.dtype == y.dtype and x.shape == y.shape and np.array_equal(x, y))


def _same_transport(old, new):
    """Whether two cut transports map every point to the same bits."""
    from . import surgical_tissue_mechanics_v3 as mechanics
    if old is None or new is None:
        return old is new
    if type(old) is not mechanics.CutBoundaryTransport or type(new) is not mechanics.CutBoundaryTransport:
        return False
    if (old.cells_per_element != new.cells_per_element
            or getattr(old, 'piece_index_base', None) != getattr(new, 'piece_index_base', None)):
        return False
    if old._split is not new._split and (old._split is None or new._split is None
                                         or not all(_same_array(x, y) for x, y in zip(old._split, new._split))):
        return False
    return (old.motion_bound_mm == new.motion_bound_mm
            and all(_same_array(getattr(old, name), getattr(new, name))
                    for name in ('affine', 'owner_ids', 'owner_elements', 'element_low', 'corners')))


def _mirror(native, engine, frame, table, *, owned=False):
    from . import surgical_material_boundary as boundary
    from . import surgical_removal_field as rf
    law = boundary.LAW_2 if rf.material_boundary(engine) in boundary.FRONT_LAWS else boundary.LAW
    key = (engine.scene.identity, int(frame.n), law, owned)
    mirror = _mirrors.get(key)
    if mirror is None or mirror.table is not table:
        cache_type = _LatticeCache if owned else _Mirror
        mirror = _mirrors[key] = cache_type(native, frame, table)
        while len(_mirrors) > _MAX_MIRRORS:
            _mirrors.pop(next(iter(_mirrors)))
    return mirror


def _map(engine, lattice, frame, points, transport, patch, location):
    """surgical_material_boundary._map_lattice_points (the lattice map is one native kernel)."""
    from . import surgical_material_boundary as boundary
    return boundary._map_lattice_points(engine, frame, points, transport, patch, location)


def _empty(boundary):
    return boundary.Polytopes(np.empty(0), np.empty(0), np.empty(0), np.empty((0, 1, 3)), np.empty(0))


def polytopes(engine, a, b, reach, *, sources=None):
    """``surgical_material_boundary.polytopes`` from the native builder, or None when it is not selected.

    The caller applies its own query scope first (``_scoped``), as the reference does. A gather without
    ``sources`` whose capsule and inputs (``_Mirror.inputs``) equal a held gather's returns that frozen set: a
    direct gather is a function of exactly those inputs, so the result is the one a direct gather builds.
    """
    native = module()
    if native is None:
        _counters['unavailable'] += 1
        return None
    from . import surgical_material_boundary as boundary
    from . import surgical_removal_field as rf
    from . import surgical_tissue_mechanics_v3 as mechanics
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    tab = boundary._table(engine, frame.n)
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    resident = sources is None and not reference_paths.use_reference(RESIDENT)
    owned = field.store if type(field) is MaterialField else None
    if owned is not None and (not hasattr(native.Lattice, 'bind_field') or not isinstance(owned, native.FieldStore)):
        note_field_fallback('polytope-store-binding')
        return None
    with _lock:
        mirror = _mirror(native, engine, frame, tab, owned=owned is not None)
        if owned is None:
            decoded, reused, dropped = mirror.reconcile(field)
            _counters['uncutDecoded'] += decoded
            _counters['uncutReused'] += reused
            _counters['uncutDropped'] += dropped
            material_stamp = mirror.material_epoch
        else:
            material_stamp = owned.stamp
        if resident:
            transport = mechanics.cut_transport(engine) if mechanics.cut_transport_enabled(engine) else None
            inputs = mirror.inputs(engine, field, transport, material_stamp)
            key = (a.tobytes(), b.tobytes(), float(reach))
            held = mirror.held.pop(key, None)
            if held is not None and _same_inputs(held[0], inputs):
                mirror.held[key] = held
                _counters['residentHits'] += 1
                return held[1]
            _counters['residentMisses'] += 1
        # The cube cache serves sourced gathers too: a cube's polytopes are a function of its corner values
        # (compared on every use, so a different kept set rebuilds it) and its corner cells' map stamps.
        if owned is not None:
            mirror.lattice.bind_field(owned)
        try:
            result = _build(native, boundary, rf, engine, field, frame, mirror, a, b, reach, sources,
                            not reference_paths.use_reference(RESIDENT))
        finally:
            if owned is not None:
                mirror.lattice.bind_field(None)
        if result is None:
            _counters['unavailable'] += 1
            return None
        if resident:
            mirror.held[key] = (inputs, result.freeze())
            while len(mirror.held) > _HELD_GATHERS:
                mirror.held.pop(next(iter(mirror.held)))
    return result


def _build(native, boundary, rf, engine, field, frame, mirror, a, b, reach, sources, resident=False):
    """A native gather (the mirror is reconciled with ``field``): direct, or with ``resident`` from the cube cache."""
    n = frame.n
    labels = engine.scene.labels.ravel()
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
    lattice = mirror.lattice
    label = isinstance(mirror.table, boundary._LabelTable)
    if label and not _stencil_qualified(native):
        return None
    corner0 = lattice.cubes(boundary._cube_cells(engine, frame, candidates) if label else candidates)
    location = boundary._location_arrays(location)
    context = _context(native, boundary, engine, frame, transport, patch, location)
    if context is not None:
        cubes = mirror.cube_cache(native) if resident else None
        return _build_fused(native, boundary, rf, engine, field, frame, mirror, a, b, reach, candidates, corner0,
                            location, transport, patch, context, h, cubes)
    if location is None:
        bound = float(transport.motion_bound_mm) if transport is not None and len(patch) else 0.
        centres = _map(engine, lattice, frame, corner0 + .5, transport, patch, None)
        slack = reach + .5 * math.sqrt(3.) * h + 2. * bound + 1e-9
        corner0 = np.ascontiguousarray(corner0[rf.segment_distance_squared(centres, a, b) <= slack * slack])
        if not len(corner0):
            return _empty(boundary)
    needed, labelled, kept, vacant = _needed(boundary, rf, engine, field, frame, mirror, corner0, candidates)
    if vacant is None:
        owner, bit, points, counts = lattice.polys(corner0, needed, labelled, kept, candidates,
                                                   boundary.unlabelled_uncut(engine))
    else:
        owner, bit, points, counts = lattice.polys_v(corner0, needed, labelled, kept, candidates,
                                                     boundary.unlabelled_uncut(engine), vacant)
    if not len(owner):
        return _empty(boundary)
    world = _map(engine, lattice, frame, points.reshape(-1, 3), transport, patch, location).reshape(points.shape)
    codes = rf._kind_table(engine)[labels[owner]]
    centres, radii = native.bounds(world)
    index = np.flatnonzero(np.sqrt(rf.segment_distance_squared(centres, a, b)) - radii <= reach)
    _counters['native'] += 1
    return boundary.Polytopes(owner[index], bit[index], codes[index], world[index], counts[index])


def _stencil_qualified(native):
    """Whether the binary's carrier stencil is surgical_label_boundary.STENCIL (else the reference builds)."""
    from . import surgical_label_boundary as label_boundary
    stencil = getattr(native, 'label_stencil', None)
    return stencil is not None and np.array_equal(stencil(), label_boundary.STENCIL)


def _needed(boundary, rf, engine, field, frame, mirror, corner0, candidates):
    """(needed cells, labelled, kept, vacant or None) of a native gather, with the mirror's rows filled.

    Under the label boundary the needed cells include every possible carrier cell and ``vacant`` flags the
    unlabelled and displaced-body cells (surgical_material_boundary._cell_values' rules).
    """
    labels = engine.scene.labels.ravel()
    lattice = mirror.lattice
    needed = lattice.needed(corner0)
    label = isinstance(mirror.table, boundary._LabelTable)
    if label:
        needed = boundary._with_carriers(engine, frame, needed)
    occupancy = engine.occupancy()
    present = set()
    for row in rf._cell_owners(occupancy, needed.tolist(), rf.values_many(occupancy, needed).tolist()):
        present.update(row)
    present.update(candidates.tolist())
    labelled = labels[needed] > 0
    vacant = None
    if label:
        vacant = np.ascontiguousarray(boundary._vacant_mask(engine, needed))
        labelled &= ~vacant
        mirror.fill_vacant(needed[vacant])
    _counters['piaRows'] += mirror.fill_pia(needed[labelled])
    kept = (np.isin(needed, np.fromiter(present, dtype=np.int64, count=len(present)))
            | np.isin(needed, np.asarray(field['emptied'], dtype=np.int64)))
    return needed, labelled, kept, vacant


def _context(native, boundary, engine, frame, transport, patch, location):
    """The native lattice map of one gather (``MapContext``), or None (fused pass not selected or not built, or a
    transport the kernel does not evaluate)."""
    if reference_paths.use_reference(FUSED) or not hasattr(native, 'MapContext'):
        return None
    if boundary._transport_kernel('lattice_map') is None:
        return None
    if transport is not None and not boundary._plain_transport(transport):
        return None
    empty = np.empty(0, np.int64)
    keys, cells = location if location is not None else (empty, empty)
    shape = np.asarray(frame.shape, dtype=np.int64)
    if transport is None or not len(patch):
        return native.MapContext(int(frame.n), shape, frame.affine[:3], keys, cells, frame.affine[:3], empty, empty,
                                 np.empty((0, 3)), 1., np.empty((0, 8, 3)), empty, boundary.polytope_law(engine))
    split_block, split_labels, split_rows = boundary._split_arrays(transport)
    return native.MapContext(int(frame.n), shape, frame.affine[:3], keys, cells,
                             np.asarray(transport.affine, dtype=np.float64)[:3], transport.owner_ids,
                             transport.owner_elements, transport.element_low, float(transport.cells_per_element),
                             transport.corners, np.unique(np.asarray(patch, dtype=np.int64)),
                             boundary.polytope_law(engine), split_block_of_row=split_block,
                             split_labels=split_labels, split_rows=split_rows)


def _build_fused(native, boundary, rf, engine, field, frame, mirror, a, b, reach, candidates, corner0, location,
                 transport, patch, context, h, cubes=None):
    """The rest of ``_build`` in two native passes: the cube prefilter (``select_cubes``) and the polytopes, mapped,
    bounded and filtered (``Lattice.polys_mapped``). The same values as the separate steps (``FUSED``).

    With ``cubes`` (the mirror's ``CubeCache``) both passes answer from cached cubes: a cube is built again only
    when one of its eight corner values (f, g) changed, and its vertices and centre are mapped again only when the
    map stamp of one of its corner cells changed (``CubeCache.sync`` bumps the stamps of the cells around every
    owner whose patch membership or element contents differ, bitwise, from the last transport seen). The values are
    the direct passes' by construction (the differential test compares them with ``RESIDENT`` selected). A cube
    mapped with owners drawn at other raster cells (``location``) is mapped again when any of those cells differ.
    """
    labels = engine.scene.labels.ravel()
    lattice = mirror.lattice
    if cubes is not None:
        _counters['cubeStampBumps'] += max(cubes.sync(context), 0)
    if location is None:
        bound = float(transport.motion_bound_mm) if transport is not None and len(patch) else 0.
        slack = reach + .5 * math.sqrt(3.) * h + 2. * bound + 1e-9
        if cubes is not None:
            corner0 = cubes.select(mirror.lattice, corner0, context, a, b, slack * slack)
        else:
            corner0 = native.select_cubes(corner0, context, a, b, slack * slack)
        if not len(corner0):
            return _empty(boundary)
    needed, labelled, kept, vacant = _needed(boundary, rf, engine, field, frame, mirror, corner0, candidates)
    unlabelled = boundary.unlabelled_uncut(engine)
    if cubes is None:
        owner, bit, vertices, counts, centres, radii = lattice.polys_mapped(
            corner0, needed, labelled, kept, candidates, unlabelled, context, a, b, float(reach),
            *(() if vacant is None else (vacant,)))
    elif getattr(native, 'cube_corner_reuse', False):
        reuse = not reference_paths.use_reference('material-cube-corner-reuse')
        if vacant is None:
            owner, bit, vertices, counts, centres, radii = cubes.polys(
                lattice, corner0, needed, labelled, kept, candidates, unlabelled, context, a, b, float(reach), reuse)
        else:
            owner, bit, vertices, counts, centres, radii = cubes.polys_v(
                lattice, corner0, needed, labelled, kept, candidates, unlabelled, context, a, b, float(reach), vacant, reuse)
    elif vacant is None:
        owner, bit, vertices, counts, centres, radii = cubes.polys(
            lattice, corner0, needed, labelled, kept, candidates, unlabelled, context, a, b, float(reach))
    else:
        owner, bit, vertices, counts, centres, radii = cubes.polys_v(
            lattice, corner0, needed, labelled, kept, candidates, unlabelled, context, a, b, float(reach), vacant)
    _counters['native'] += 1
    if not len(owner):
        return _empty(boundary)
    result = boundary.Polytopes.__new__(boundary.Polytopes)
    result.owners, result.bits, result.counts = owner, bit, counts
    result.codes = rf._kind_table(engine)[labels[owner]]
    result.vertices, result.centres, result.radii = vertices, centres, radii
    return result
