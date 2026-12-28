"""Resident world state of stepping revision 2 and its native field tick.

Active only for an engine that declared stepping revision 2
(``surgical_world_clock``); revision 1 never reaches this module.

Layout
------
* Per scene, shared by every engine instance and fork (``tables(scene)``):
  grid shape and integer strides (face neighbours in ``_neighbors`` order:
  -x, +x, -y, +y, -z, +z), and an occupancy memo raster, one ``uint32`` per
  cell holding ``tag << 1 | occupied``. Each occupancy owner returned by
  ``SurgicalEngine.occupancy()`` receives a tag (revision counter) the first
  time it is seen; an owner's values are fixed at construction (the engine
  replaces the owner whenever its cache key changes), so an entry is valid
  exactly while its tag is the owner's. A new owner costs nothing until it is
  queried: entries of other tags count as misses and are refilled from the
  owner's vectorised ``values_many``. No digest-based cache key is involved.
* Per engine (``resident(engine)``): the liquid and debris fields as typed
  arrays (structure of arrays: cell ``int64``, volume ``float64``) in the
  JSON dicts' insertion order, which the laws' arithmetic and the later
  ``sum(debris.values())`` depend on, plus the canonical decimal key of each
  cell. Labels, materials and neighbour strides are scene data and are not
  copied per engine.

Synchronisation
---------------
The JSON graph (``engine.state``) stays canonical everywhere except inside
one call of ``field_laws``: at entry the arrays are loaded from the current
``fluid``/``debris`` dicts (the keys' integer cells are reused while a key is
the same string), the native kernel runs relocation, overflow and posture
relaxation on them, and at exit the dicts are rewritten in place, in the
kernel's insertion order, before any other code runs. Every other reader and
writer of these fields (suction, irrigation, CUSA uptake, drilling and kerf
debris, bipolar wetting, dressings, telemetry, observations, assessments,
closure readiness, the bridge view, snapshots, rollback checkpoints, forks
and state ids) therefore sees the dict, which is current at every point it
can run, so no stale value is observable by construction. The cost is a
load and a write-back per world tick (measured in docs/rehearsal-performance.md).

Exactness
---------
The Python laws are the reference: ``RESECTIONLAB_REFERENCE_PATHS``
``world-tick-native`` runs them instead of the kernel, ``world-state-resident``
turns this module off entirely (also the lattice obstacle test and the
broad-phase lumen memo). The kernel repeats the reference's expressions in
binary64 and in the same order; it is built with ``-fno-fast-math
-ffp-contract=off`` as a separate optional extension (``build_world_native``)
so the qualified ``_geometry_cpp`` identity is untouched. Anything outside its
qualified domain (non-float volumes, non-canonical keys, an active flow
display trace, a non-3-D grid, no extension) takes the reference path.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from importlib import import_module
from importlib.util import find_spec
import itertools
import json
import math
from pathlib import Path
import sys
from threading import Lock

import numpy as np

from . import reference_paths

RESIDENT = 'world-state-resident'
NATIVE = 'world-tick-native'
PRIORITY_FLOOD = 'fluid-priority-flood'
POINT_TRIANGLES = 'point-triangle-native'
_NATIVE_MODULE = 'resectionlab._world_cpp'

_native_selection = None
_native_lock = Lock()
_tags = itertools.count(1)
_counters = {'nativeTicks': 0, 'referenceTicks': 0, 'memoMisses': 0, 'kernelMisses': 0, 'scopes': 0}


def _file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _load_native():
    specification = find_spec(_NATIVE_MODULE)
    if specification is None:
        return None, None, None, None, None, None, None
    binary = Path(specification.origin).resolve()
    # A module imported before selection has no file identity observed before load.
    try:
        before = None if _NATIVE_MODULE in sys.modules else _file_digest(binary)
        module = import_module(_NATIVE_MODULE)
        if before is not None and _file_digest(binary) != before:
            before = None
    except ImportError:
        return None, None, None, None, None, None, None
    return (module, binary, before, module.field_laws, getattr(module, 'priority_flood', None),
            getattr(module, 'point_triangles', None), getattr(module, 'pial_closest_points', None))


def native_module():
    """The compiled kernel, or None when ``_world_cpp`` was not built."""
    global _native_selection
    if _native_selection is None:
        with _native_lock:
            if _native_selection is None:
                _native_selection = _load_native()
    return _native_selection[0]


def point_triangle_contact(point, triangles, with_points):
    """Use the bound binary64 feature kernel when the optional build supports it."""
    if any(reference_paths.use_reference(name)
           for name in (POINT_TRIANGLES, 'point-triangle-contact', NATIVE, RESIDENT, 'fields')):
        return None
    if native_module() is None:
        return None
    kernel = _native_selection[5]
    return kernel(point, triangles, with_points) if kernel is not None else None



def pial_closest_points_kernel():
    """The selected optional pial kernel. The pial table qualifies its arithmetic."""
    if any(reference_paths.use_reference(name)
           for name in ('pial-closest-points', NATIVE, RESIDENT, 'fields')):
        return None
    return _native_selection[6] if native_module() is not None else None


def strict_live_identity():
    """Bind the selected world kernel at replay/cache boundaries.

    When the optional flat-tip contact kernels (``_contact_cpp``) are selected
    their build identity is bound too (key ``contactKernels``); without them
    the identity is unchanged.
    """
    identity = _world_identity()
    from . import surgical_contact_native as contact
    if contact.module() is not None:
        identity = {**identity, 'contactKernels': contact.strict_live_identity()}
    return identity


def _world_identity():
    if any(reference_paths.use_reference(path) for path in (NATIVE, RESIDENT, 'fields')):
        return {'mode': 'reference', 'selection': 'explicit'}
    if native_module() is None:
        return {'mode': 'reference', 'selection': 'unavailable'}
    from . import build_world_native as recipe

    module, binary, digest, entry, flood, point_triangles, pial_points = _native_selection
    if (digest is None or sys.modules.get(_NATIVE_MODULE) is not module or module.field_laws is not entry
            or Path(module.__spec__.origin).resolve() != binary or _file_digest(binary) != digest):
        raise ValueError('Selected world-tick binary or entry point changed since load')
    flood_reference = reference_paths.use_reference(PRIORITY_FLOOD)
    if not flood_reference and getattr(module, 'priority_flood', None) is not flood:
        raise ValueError('Selected priority-flood entry point changed since load')
    triangle_reference = (reference_paths.use_reference(POINT_TRIANGLES)
                          or reference_paths.use_reference('point-triangle-contact'))
    if not triangle_reference and getattr(module, 'point_triangles', None) is not point_triangles:
        raise ValueError('Selected point-triangle entry point changed since load')
    if not reference_paths.use_reference('pial-closest-points') and getattr(module, 'pial_closest_points', None) is not pial_points:
        raise ValueError('Selected pial closest-points entry point changed since load')
    receipt = binary.with_name('_world_cpp.build.json').read_bytes()
    build = json.loads(receipt)
    if (build.get('schema') != recipe.SCHEMA or build.get('module') != _NATIVE_MODULE
            or build.get('binaryName') != binary.name or build.get('binarySha256') != digest
            or build.get('flags') != list(recipe.FLAGS)
            or build.get('sourceSha256') != _file_digest(binary.with_name(recipe.SOURCE))
            or build.get('recipeSha256') != _file_digest(Path(recipe.__file__))):
        raise ValueError('Selected world-tick binary does not match its build receipt')
    return {'mode': 'native', 'binarySha256': digest, 'buildReceiptSha256': hashlib.sha256(receipt).hexdigest(),
            'priorityFlood': 'reference' if flood_reference or flood is None else 'native',
            'pointTriangles': 'reference' if triangle_reference or point_triangles is None else 'native',
            'containerFlood': ('reference' if reference_paths.use_reference('fluid-container')
                               or getattr(module, 'priority_flood_container', None) is None else 'native')}


def counters():
    return dict(_counters)


def active(engine):
    """True for a revision-2 engine unless the reference is selected."""
    from .surgical_world_clock import FIELD
    return FIELD in engine.state and not reference_paths.use_reference(RESIDENT)


class SceneTables:
    """Immutable grid tables and the shared occupancy memo of one scene."""

    def __init__(self, scene):
        X, Y, Z = (int(n) for n in scene.shape)
        self.shape = (X, Y, Z)
        self.size = X * Y * Z
        self._memo = None
        self._lut = {}

    def memo(self):
        if self._memo is None:
            self._memo = np.zeros(self.size, dtype=np.uint32)
        return self._memo

    def blocking_lut(self, labels_dtype, blocking):
        """Boolean table over every label value: ``lut[l] == (l in blocking)``."""
        key = (np.dtype(labels_dtype).str, blocking.tobytes())
        lut = self._lut.get(key)
        if lut is None:
            lut = np.zeros(np.iinfo(labels_dtype).max + 1, dtype=bool)
            lut[blocking] = True
            lut.flags.writeable = False
            self._lut[key] = lut
        return lut


def tables(scene):
    found = scene.__dict__.get('_world_state_tables')
    if found is None:
        found = scene.__dict__['_world_state_tables'] = SceneTables(scene)
    return found


PIN = 'occupancy-scope'


@dataclass(slots=True)
class _WorldPin:
    """Derived query results for one read-only scope. Releasing the state invalidates all of them."""
    state: dict | None
    owner: object = None
    edited_cut: tuple | None = None
    pial_motion: tuple | None = None


@contextmanager
def unchanged_world(engine):
    """Scope in which the engine's occupancy inputs cannot change: one keyed owner answers every query.

    The caller guarantees that no writer runs inside the scope (the scopes are
    the broad-phase query of a free-flight run and the shaft recheck of a
    world tick up to its first injury admission, which calls ``release``).
    The first ``occupancy()`` inside builds or validates the owner with the
    full key exactly as before; later calls return that owner for the same
    state object without re-deriving the key. Replacing ``engine.state``
    ends the pin implicitly. Revision 2 only (``active``); nested scopes join
    the outer one. ``RESECTIONLAB_REFERENCE_PATHS=occupancy-scope`` keys every
    call; ``RESECTIONLAB_VERIFY_OCCUPANCY_PIN=1`` re-keys every pinned answer
    and raises if the owner would differ.
    """
    previous = engine.__dict__.get('_occupancy_pin')
    if (not active(engine) or reference_paths.use_reference(PIN)
            or (previous is not None and previous.state is engine.state)):
        yield
        return
    # A pin copied with an engine fork names the parent's state and is inert here.
    engine.__dict__['_occupancy_pin'] = _WorldPin(engine.state)
    _counters['scopes'] += 1
    try:
        yield
    finally:
        if previous is None:
            engine.__dict__.pop('_occupancy_pin', None)
        else:
            engine.__dict__['_occupancy_pin'] = previous


def release(engine):
    """End the current unchanged-world scope's pin (a writer is about to run inside it)."""
    pin = engine.__dict__.get('_occupancy_pin')
    if pin is not None:
        pin.state = None


def owner_tag(owner):
    """The revision tag of an occupancy owner (a fresh tag for an owner that cannot carry one)."""
    tag = getattr(owner, '_world_state_tag', None)
    if tag is None:
        tag = next(_tags)
        if tag >= 1 << 31:
            raise RuntimeError('WORLD_STATE_TAGS_EXHAUSTED')
        try:
            owner._world_state_tag = tag
        except (AttributeError, TypeError):
            pass
    return tag


def prefill(table, owner, tag, cells):
    """Answer ``cells`` (any int64 cover inside the grid) from the owner into the memo."""
    from .surgical_occupancy import values_many
    memo = table.memo()
    missing = cells[(memo[cells] >> 1) != tag]
    if len(missing):
        missing = np.unique(missing)
        values = np.asarray(values_many(owner, missing))
        memo[missing] = (np.uint32(tag) << np.uint32(1)) | (values != 0).astype(np.uint32)
        _counters['memoMisses'] += len(missing)


def blocking_lut(engine, blocking_labels):
    """The scene's label table, or None outside the qualified domain (small unsigned labels)."""
    labels = engine.scene.labels
    if labels.dtype not in (np.uint8, np.uint16) or blocking_labels.dtype != labels.dtype:
        return None
    return tables(engine.scene).blocking_lut(labels.dtype, blocking_labels)


class Resident:
    """Per-engine arrays of the liquid and debris fields (see the module docstring)."""

    def __init__(self, size):
        self.size = size
        self.cell_of = {}   # canonical key -> cell
        self.key_of = {}    # cell -> canonical key

    def load(self, field):
        """Cells and volumes in insertion order, or None outside the qualified domain."""
        cell_of = self.cell_of
        try:
            cells = np.fromiter(map(cell_of.__getitem__, field), dtype=np.int64, count=len(field))
        except KeyError:
            for key in field:
                if key in cell_of:
                    continue
                if type(key) is not str:
                    return None
                try:
                    cell = int(key)
                except ValueError:
                    return None
                if str(cell) != key or not 0 <= cell < self.size:
                    return None
                cell_of[key] = cell
                self.key_of[cell] = key
            cells = np.fromiter(map(cell_of.__getitem__, field), dtype=np.int64, count=len(field))
        values = field.values()
        if values and set(map(type, values)) != {float}:
            return None
        return cells, np.fromiter(values, dtype=np.float64, count=len(field)), list(field)

    def store(self, field, loaded, cells, values):
        """Rewrite ``field`` in place with ``cells``/``values`` in that insertion order."""
        if len(cells) == len(loaded[0]) and np.array_equal(cells, loaded[0]):
            # Same keys in the same order: an update keeps every position.
            field.update(zip(loaded[2], values.tolist()))
            return
        key_of = self.key_of
        keys = []
        for cell in cells.tolist():
            key = key_of.get(cell)
            if key is None:
                key = key_of[cell] = str(cell)
                self.cell_of[key] = cell
            keys.append(key)
        field.clear()
        field.update(zip(keys, values.tolist()))


def resident(engine):
    """The engine's own resident arrays (a fork builds its own on first use)."""
    found = engine.__dict__.get('_world_state_resident')
    if found is None or found[0] is not engine:
        found = (engine, Resident(tables(engine.scene).size))
        engine.__dict__['_world_state_resident'] = found
    return found[1]


def _escape_value(state, name):
    value = state.get(name, 0.)
    if type(value) is float or (type(value) is int and value == 0):
        return float(value)
    return None


def field_laws(engine, occupancy, capacity, dt):
    """Relocation, overflow and relaxation of ``tick_fields`` on the resident arrays.

    Returns False (nothing done) when the reference must run instead.
    Afterwards ``fluid``, ``debris``, both escape ledgers and ``debrisMm3`` are
    exactly what ``_relocate``, ``_overflow``, the ``debrisMm3`` sum and
    ``relax_fluid`` leave.
    """
    if reference_paths.use_reference(NATIVE):
        return False
    module = native_module()
    state = engine.state
    if module is None or len(engine.scene.shape) != 3 or type(state.get('fluid')) is not dict:
        return False
    if type(state.get('debris')) is not dict or type(capacity) is not float:
        return False
    trace = getattr(engine, '_flow_display_trace', None)
    if trace is not None and trace.active:
        return False
    relax = 'patientPosition' in state
    fraction, directions, allowed, relax_capacity = 0., np.zeros(6), np.zeros(6, bool), 0.
    if relax:
        from . import surgical_position as position
        if reference_paths.use_reference('fluid-relax') or position.relax_fluid is not _stock_relax[0]:
            return False
        # relax_fluid's own validation and constants, in its order.
        position._number(dt, 'fluidTimeSeconds', 0, 1)
        position._number(4., 'fluidMobilityPerSecond', 0, 100)
        if not dt:
            relax = False
        else:
            frame = position.validate_position(state['patientPosition']); _, head = position._frames(frame)
            down = head.T @ np.array([0., -1., 0.])
            affine = engine.scene.affine
            relax_capacity = abs(float(np.linalg.det(affine[:3, :3])))
            fraction = min(1., 4. * dt)
            steps = []
            for axis in range(3):
                for sign in (-1, 1):
                    unit = np.zeros(3, dtype=int); unit[axis] = sign
                    delta = unit @ affine[:3, :3].T
                    steps.append((float(delta @ down), float(np.linalg.norm(affine[:3, axis]))))
            directions = np.array([-descent / length if descent > 1e-10 else 0. for descent, length in steps])
            allowed = np.array([descent > 1e-10 for descent, _ in steps], dtype=bool)
    fluid_escaped = _escape_value(state, 'fluidEscapedMm3')
    debris_escaped = _escape_value(state, 'debrisEscapedMm3')
    if fluid_escaped is None or debris_escaped is None or 'fluidEscapedMm3' not in state:
        return False
    store = resident(engine)
    fluid = store.load(state['fluid'])
    debris = store.load(state['debris'])
    if fluid is None or debris is None:
        return False
    table = tables(engine.scene)
    X, Y, Z = table.shape
    tag = owner_tag(occupancy)
    if len(fluid[0]):
        cells = fluid[0]
        i = cells // (Y * Z); j = cells // Z % Y; k = cells % Z
        cover = np.concatenate([cells, cells[i > 0] - Y * Z, cells[i < X - 1] + Y * Z, cells[j > 0] - Z,
                                cells[j < Y - 1] + Z, cells[k > 0] - 1, cells[k < Z - 1] + 1])
        prefill(table, occupancy, tag, cover)
    result = module.field_laws(fluid[0], fluid[1], debris[0], debris[1], X, Y, Z, table.memo(), tag,
                               lambda cell: int(occupancy[cell]), capacity, fluid_escaped, debris_escaped,
                               relax, relax_capacity, fraction, directions, allowed, 2000)
    (fluid_cells, fluid_values), (debris_cells, debris_values), fluid_out, fluid_written, debris_out, debris_written, misses = result
    _counters['kernelMisses'] += misses
    _counters['nativeTicks'] += 1
    store.store(state['fluid'], fluid, fluid_cells, fluid_values)
    store.store(state['debris'], debris, debris_cells, debris_values)
    if fluid_written:
        state['fluidEscapedMm3'] = fluid_out
    if debris_written:
        state['debrisEscapedMm3'] = debris_out
    state['debrisMm3'] = sum(state['debris'].values())
    return True


def _stock():
    from . import surgical_position
    return [surgical_position.relax_fluid]


_stock_relax = _stock()
