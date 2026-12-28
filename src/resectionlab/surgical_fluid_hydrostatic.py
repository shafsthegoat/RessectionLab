"""Fluid law revision 2: hydrostatic fill-and-spill of the free liquid, per connected body.

Opt-in. Declared by a replayed ``configure`` action with ``fluidLawRevision: 2``
after stepping revision 2 (``surgical_world_clock``) and a patient position.
Without the declaration nothing here runs and every recorded state id is
unchanged; with it, this module replaces relocation, overflow and posture
relaxation in ``surgical_effects.tick_fields`` (sources, ooze and the vascular
graph are unchanged and still deposit first).

Law (one world tick of ``dt`` seconds)
--------------------------------------
* **Volumes are integers.** Every cell holds a whole number of quanta of
  ``2**-QUANTUM_BITS`` mm^3; the ``fluid`` dict carries the exact binary64 value
  ``quanta * 2**-QUANTUM_BITS``, so every reader keeps working and every sum is
  exact. A cell never holds more than ``capacityQ = floor(voxel_mm3 * 2**B)``.
  Other modules (suction, irrigation, CUSA, bleeding) write floats between
  ticks; at the tick each change is booked to the body it touched as a
  declared inflow (blood or irrigant, noted by the writers through
  ``note_inflow``), an unattributed gain (counted as non-blood: CUSA irrigation,
  scripted edits) or a removal, rounded once to whole quanta; the sub-quantum
  residual is recorded (``quantizationResidualMm3``). From there the ledger is
  exact integer arithmetic.
* **Bodies.** A body is a connected (6-neighbour) set of wet free cells, or
  several of them that drain into one basin or spill into each other. Free
  means unoccupied by tissue (``engine.occupancy()``) and outside every placed
  operative object's envelope (patties, clips; not the conforming lining or the
  topical sheet, and not instruments). Liquid found in a cell that became
  occupied moves to its first free face neighbour or, with none, leaves the
  field as displaced liquid (ledger).
* **Equilibrium.** Under gravity (patient position; ``up`` is minus the
  gravity unit, height ``z = up . x`` in physical RAS mm), a body settles in the
  basin its lowest cell drains into (steepest descent). A priority flood from
  that basin's lowest cell orders its free cells; each cell's entry level is
  the running maximum of heights popped (the lowest level at which it connects
  to the basin) less half the cell's vertical extent ``t``. The level ``h``
  holds ``capacityQ * sum clip((h - z_i)/t + 1/2, 0, 1)`` over the cells that
  have entered, solved exactly by bisection on sorted heights (sub-cell fill in
  the surface layer). When the level reaches a saddle beyond which the flood
  descends (fill-and-spill), the lake stays at the saddle and the excess fills
  the lower basin from its own bottom at its own level; when the flood reaches
  the grid border or the descent past a saddle runs off the head, that saddle
  is an outlet: the level stops there and the rest leaves the field (spill
  ledger). Nested sub-basins below one saddle fill as one level.
* **Dynamics.** Each tick every cell moves a fraction ``1 - exp(-dt/tau)`` of
  its difference from the equilibrium (``tau = SETTLING_TIME_SECONDS``,
  assumed-research), in whole quanta: surplus cells give ``ceil`` of it (and
  at least their excess over capacity), and what they give goes to the deficit
  cells and the outlet in proportion to their deficits (largest remainder,
  ties by cell). Exponential relaxation is exact in ``dt``, so the world rate
  changes only when the target changes. The path the liquid takes is not
  modelled: liquid fades from where it is and appears where it settles.
* **Composition.** Each body carries integer blood quanta, well mixed within
  the body. Within one interval inflow mixes into the body before any removal;
  removal and spill take blood at the body's share (rounded up, so blood never
  exceeds liquid); merges add, splits divide by volume (largest remainder).
  Liquid present at the declaration is adopted with the field-wide estimate
  (vessel-bleeding blood deposited / all liquid added, capped at 1).

Exactness: integer quanta, ``floor``/``ceil`` integer arithmetic, a sorted
deterministic order everywhere; the only floats are heights and the solved
levels (binary64, the same expressions every run). Debris (sediment) is not
transported by this law.
"""
from __future__ import annotations

import copy
import hashlib
import heapq
import math
from collections import OrderedDict

import numpy as np

from . import reference_paths, surgical_fluid_transient as transient

REVISION = 2
TRANSIENT_REVISION = 3
# Fluid law revision 4 (surgical_fluid_container): the container is the open space of the material field.
CONTAINER_REVISION = 4
# Fluid law revision 5: revision 4 inside explicit boundaries of the known field. A cell of source label 0 (no
# segmented content) holds no liquid: liquid reaching one leaves the field, booked as spilled when the cell is
# background connected to the grid border (off the head) and as ``unknownSpaceQ`` when it is an unlabelled
# space enclosed by labelled cells (its content is UNKNOWN). Liquid falls through background on its way down.
BOUNDED_REVISION = 5
FIELD = 'fluidLawV2'
PREFILL_REFERENCE = 'fluid-container-prefill-sparse'
QUANTUM_BITS = 20
SCALE = float(1 << QUANTUM_BITS)
# assumed-research: first-order settling time constant of free liquid in a
# millimetre-scale cavity (no measured value; sensitivity reported in
# docs/surgical-physics-v2.md).
SETTLING_TIME_SECONDS = 0.2
DESCENT_LIMIT = 4096
FLOOD_LIMIT = 400_000
EPS = 1e-9
INFLOW_KINDS = ('blood', 'irrigant')
# Revision 4 books vessel-bleeding (vesselBleedingV1) inflow apart from wounds, ports and declared sources.
INFLOW_KINDS_4 = ('blood', 'ooze', 'irrigant')
DIAGNOSTICS_KEPT = 16
LEDGER_IN_4 = ('woundQ', 'oozeQ', 'irrigationQ', 'cusaIrrigationQ', 'roundingQ', 'unattributedQ')
LEDGER_OUT_4 = ('suctionQ', 'cusaAspirationQ', 'spilledQ', 'displacedQ', 'roundingQ', 'unattributedQ')

_flood_cache = OrderedDict()   # module-level, lowercase: (scene id, key) -> flood
_counters = {'ticks': 0, 'floods': 0, 'floodHits': 0, 'floodsKeptAcrossContainerChange': 0}


def counters():
    return dict(_counters)


def enabled(engine):
    return FIELD in engine.state


def container_law(state):
    """True when the declared law is revision 4 (container = open space of the material field)."""
    law = state.get(FIELD)
    return law is not None and law.get('containerRevision') == CONTAINER_REVISION


UNKNOWN_SPACE_CAPACITY = 'component-volume-upper-bound'   # assumption: the true capacity is UNKNOWN
FINITE_BOUNDARY_REVISION = 2


def bounded_law(state):
    """True when the declared law is revision 5 (revision 4 inside the explicit boundaries of the known field)."""
    law = state.get(FIELD)
    return law is not None and law.get('boundaryRevision') in (1, FINITE_BOUNDARY_REVISION)


def finite_boundary(state):
    return state.get(FIELD, {}).get('boundaryRevision') == FINITE_BOUNDARY_REVISION


def boundary_masks(engine):
    """Revision 5: (label-0 cells, label-0 cells enclosed by labelled cells), flat bool arrays per scene."""
    found = engine.__dict__.get('_fluid_boundary_masks')
    if found is None or found[0] is not engine.scene:
        from scipy.ndimage import binary_fill_holes
        background = np.asarray(engine.scene.labels) == 0
        enclosed = background & binary_fill_holes(~background)
        found = (engine.scene, background.ravel(), enclosed.ravel())
        engine.__dict__['_fluid_boundary_masks'] = found
    return found[1], found[2]


def _pocket_index(engine):
    found = engine.__dict__.get('_fluid_pocket_index')
    if found is not None and found[0] is engine.scene:
        return found
    from scipy.ndimage import label
    _, enclosed = boundary_masks(engine)
    # Enclosed unlabelled components (face-connected), each named by its smallest cell: its capacity is its volume.
    components, count = label(enclosed.reshape(engine.scene.shape))
    components = components.ravel()
    members = np.flatnonzero(components)
    first = np.full(count + 1, np.iinfo(np.int64).max, dtype=np.int64)
    np.minimum.at(first, components[members], members)
    sizes = np.bincount(components[members], minlength=count + 1)
    found = (engine.scene, components, first, sizes)
    engine.__dict__['_fluid_pocket_index'] = found
    return found


def unknown_space_component(engine, cell):
    """Revision 5: (name, cells) of the enclosed unlabelled component holding ``cell``, or None."""
    _, components, first, sizes = _pocket_index(engine)
    label = int(components[int(cell)])
    return None if label == 0 else (str(int(first[label])), int(sizes[label]))


def _full_unknown_cells(engine):
    """Revision 5: cells of enclosed unlabelled components that hold their whole volume (sorted); they are walls."""
    law = engine.state.get(FIELD)
    if not finite_boundary(engine.state):
        return None
    fills = law.get('unknownSpaceFillQ') or {}
    if not fills:
        return None
    capacity_q = law['capacityQ']
    _, components, _, sizes = _pocket_index(engine)
    full = sorted(name for name, fill in fills.items()
                  if fill >= int(sizes[components[int(name)]]) * capacity_q)
    if not full:
        return None
    cached = engine.__dict__.get('_fluid_full_unknown')
    if cached is not None and cached[0] is engine.scene and cached[1] == full:
        return cached[2]
    cells = np.sort(np.concatenate([_unknown_space_cells(engine, name) for name in full]))
    engine.__dict__['_fluid_full_unknown'] = (engine.scene, full, cells)
    return cells


def _unknown_space_cells(engine, name):
    _, components, _, _ = _pocket_index(engine)
    cached = engine.__dict__.get('_fluid_unknown_space_cells')
    if cached is None or cached[0] is not engine.scene:
        cached = (engine.scene, {})
        engine.__dict__['_fluid_unknown_space_cells'] = cached
    if name not in cached[1]:
        cached[1][name] = np.flatnonzero(components == components[int(name)])
    return cached[1][name]


def descriptor(engine=None):
    law = engine.state.get(FIELD) if engine is not None else None
    version = law.get('transportRevision', REVISION) if law else REVISION
    if law and law.get('containerRevision') == CONTAINER_REVISION:
        version = CONTAINER_REVISION
    result = {'revision': version, 'quantumMm3': 2. ** -QUANTUM_BITS,
            'settlingTimeSeconds': law['settlingTimeSeconds'] if law else SETTLING_TIME_SECONDS,
            'law': 'per-body hydrostatic fill-and-spill equilibrium with first-order settling',
            'parameterSource': 'assumed-research',
            'notModelled': ['surface tension and menisci', 'wetting films on walls', 'clot formation in the pool',
                            'flow resistance and travel time through narrow channels', 'turbulence and splashing',
                            'instrument displacement', 'absorption into patties', 'debris transport',
                            'mixing gradients within one body']}
    if version == TRANSIENT_REVISION:
        result['law'] = 'bounded face transport toward hydrostatic fill-and-spill equilibrium'
        result['transportSpeedMmPerSecond'] = law['transportSpeedMmPerSecond']
        result['outletModel'] = law['outletModel']
        result['notModelled'][3] = 'resolved flow resistance and fluid momentum'
    if version == CONTAINER_REVISION:
        result['law'] = ('per-body hydrostatic fill-and-spill in the open space of the material field '
                         '(sub-sample capacity) with first-order settling')
        result['container'] = 'open (non-material) sub-samples connected to the liquid; see surgical_fluid_container'
        result['apertureReachBoreRadii'] = law['apertureReachBoreRadii']
        result['ledgerKinds'] = {'in': list(LEDGER_IN_4), 'out': list(LEDGER_OUT_4)}
        if bounded_law(engine.state):
            result['revision'] = BOUNDED_REVISION
            result['ledgerKinds']['out'].append('unknownSpaceQ')
            result['boundary'] = ('source label 0 holds no liquid: border-connected background is an outlet '
                                  '(spilledQ, off the head), enclosed unlabelled space is an outlet of UNKNOWN '
                                  'content (unknownSpaceQ); liquid falls through background on its way down')
            if finite_boundary(engine.state):
                result['boundaryRevision'] = FINITE_BOUNDARY_REVISION
                result['unknownSpaceCapacity'] = UNKNOWN_SPACE_CAPACITY
                result['unknownSpaceTrueCapacity'] = 'UNKNOWN'
    return result


# ---------------------------------------------------------------------------
# Declaration and writer hooks


def configure(engine, revision=REVISION, *, boundary_revision=None):
    from .surgical_world_clock import FIELD as CLOCK
    state = engine.state
    finite = (revision == BOUNDED_REVISION and type(boundary_revision) is int
              and boundary_revision == FINITE_BOUNDARY_REVISION)
    if boundary_revision is not None and not finite:
        raise ValueError('INVALID_FLUID_BOUNDARY_REVISION')
    if FIELD in state:
        law = state[FIELD]
        if (finite and law.get('boundaryRevision') == 1
                and not law['ledgerV4']['out']['unknownSpaceQ']):
            _declare_finite_boundary(law)
            return {'kind': 'fluid_boundary_enabled', 'revision': FINITE_BOUNDARY_REVISION}
        raise ValueError('FLUID_LAW_ALREADY_DECLARED')
    if CLOCK not in state:
        raise ValueError('FLUID_LAW_2_REQUIRES_STEPPING_REVISION_2')
    if 'patientPosition' not in state:
        raise ValueError('FLUID_LAW_2_REQUIRES_PATIENT_POSITION')
    if len(engine.scene.shape) != 3:
        raise ValueError('FLUID_LAW_2_REQUIRES_3D_GRID')
    capacity_q = int(math.floor(float(engine.scene.voxel_mm3) * SCALE))
    if capacity_q < 1:
        raise ValueError('FLUID_LAW_2_INVALID_CAPACITY')
    fluid = state['fluid']
    cells, quanta, residual = _quantize(fluid)
    total = int(quanta.sum())
    bleeding = state.get('vesselBleedingV1') if isinstance(state.get('vesselBleedingV1'), dict) else {}
    deposited = float(bleeding.get('depositedMm3', 0.) or 0.)
    added = float(state.get('fluidAddedMm3', 0.) or 0.)
    share = min(1., deposited / added) if added > 1e-12 else 0.
    blood = min(total, int(math.floor(share * total)))
    order = np.argsort(cells, kind='stable')
    fluid.clear()
    fluid.update((str(int(c)), int(n) / SCALE) for c, n in zip(cells[order].tolist(), quanta[order].tolist()) if n > 0)
    bodies = []
    wet = sorted(int(c) for c, n in zip(cells.tolist(), quanta.tolist()) if n > 0)
    if wet:
        bodies.append({'id': 1, 'cells': wet, 'volumeQ': total, 'bloodQ': blood})
    state[FIELD] = {
        'revision': REVISION, 'quantumBits': QUANTUM_BITS, 'capacityQ': capacity_q,
        'settlingTimeSeconds': SETTLING_TIME_SECONDS, 'ticks': 0, 'nextBodyId': 2,
        'adoptedBloodShare': share, 'bodies': bodies,
        'inflow': {kind: {} for kind in INFLOW_KINDS},
        'ledger': {'initialQ': total, 'initialBloodQ': blood, 'bloodInQ': 0, 'irrigantInQ': 0,
                   'unattributedInQ': 0, 'removedQ': 0, 'removedBloodQ': 0, 'spilledQ': 0,
                   'spilledBloodQ': 0, 'displacedOutQ': 0, 'displacedOutBloodQ': 0},
        'quantizationResidualMm3': float(residual)}
    if revision in (CONTAINER_REVISION, BOUNDED_REVISION):
        from . import surgical_fluid_container as container
        state[FIELD]['inflow']['ooze'] = {}
        state[FIELD].update(
            containerRevision=CONTAINER_REVISION, apertureReachBoreRadii=container.APERTURE_REACH_BORE_RADII,
            ledgerV4={'initialQ': total, 'in': {kind: 0 for kind in LEDGER_IN_4},
                      'out': {kind: 0 for kind in LEDGER_OUT_4}},
            instrumentCounters=_instrument_counters(state), noted={'suctionMm3': 0.},
            conservation={'checkedTicks': 0, 'violations': 0, 'roundingToleranceQ': 0},
            diagnostics=[], diagnosticCount=0)
        if revision == BOUNDED_REVISION:
            state[FIELD]['boundaryRevision'] = 1
            state[FIELD]['ledgerV4']['out']['unknownSpaceQ'] = 0
            if finite:
                _declare_finite_boundary(state[FIELD])
    if revision == TRANSIENT_REVISION:
        state[FIELD].update(transportRevision=revision, transportSpeedMmPerSecond=transient.SPEED_MM_PER_SECOND,
                            transportTimeCarrySeconds=0.,
                            outletModel='source-label-exterior-collar' if transient.prepare(engine) is not None else 'grid-border')
    return {'kind': 'fluid_law_enabled', 'revision': revision, 'adoptedMm3': total / SCALE,
            'adoptedBloodShare': share, 'settlingTimeSeconds': SETTLING_TIME_SECONDS}


def _declare_finite_boundary(law):
    law.update(boundaryRevision=FINITE_BOUNDARY_REVISION, unknownSpaceCapacity=UNKNOWN_SPACE_CAPACITY,
               unknownSpaceFillQ={})


def _instrument_counters(state):
    cusa = state.get('cusaV4') if isinstance(state.get('cusaV4'), dict) else {}
    return {'fluidRemovedMm3': float(state.get('fluidRemovedMm3', 0.)),
            'cusaFluidAspiratedMm3': float(cusa.get('fluidAspiratedMm3', 0.)),
            'cusaIrrigationDepositedMm3': float(cusa.get('irrigationAddedMm3', 0.)) - float(cusa.get('irrigationEscapedMm3', 0.))}


def note_removal(state, amount, kind='suction'):
    """Revision 4: an instrument that took liquid from ``fluid`` notes it (only ``suction`` is noted by kind)."""
    law = state.get(FIELD)
    if law is None or law.get('containerRevision') != CONTAINER_REVISION or not amount > 0.:
        return
    law['noted'][kind + 'Mm3'] = law['noted'].get(kind + 'Mm3', 0.) + float(amount)


def reclassify_inflow(state, held_blood, kind='ooze'):
    """Revision 4: blood noted since ``held_blood`` was swapped out is booked as ``kind``; restores the blood rows."""
    law = state[FIELD]
    fresh = law['inflow']['blood']
    row = law['inflow'][kind]
    for key, amount in fresh.items():
        row[key] = row.get(key, 0.) + amount
    law['inflow']['blood'] = held_blood


def note_inflow(state, cell, amount, kind):
    """Writers call this at a positive deposit into ``fluid`` (kind ``blood`` or ``irrigant``)."""
    law = state.get(FIELD)
    if law is None or not amount > 0.:
        return
    row = law['inflow'][kind]
    key = str(int(cell))
    row[key] = row.get(key, 0.) + float(amount)


def aspirate(engine, mouth, budget, flow=None):
    """Suction past the mouth's own cells: draw down the surface of each body the mouth is in.

    ``mouth`` is the suction's spatial cell set (the cells it already emptied
    stay in their body's last cell list). Bodies in id order; within a body the
    highest liquid goes first, so the free surface falls level (no drawdown
    cone is modelled). Returns (taken, remaining budget). The tick books the
    removal at the body's blood share.
    """
    law = engine.state[FIELD]
    fluid = engine.state['fluid']
    mouth = {int(c) for c in mouth}
    taken = 0.
    geo = geometry(engine)
    for body in law['bodies']:
        if budget <= 0.:
            break
        if mouth.isdisjoint(body['cells']):
            continue
        cells = np.asarray(body['cells'], dtype=np.int64)
        z = geo.heights(cells)
        for cell in cells[np.lexsort((cells, -z))].tolist():
            if budget <= 0.:
                break
            k = str(cell)
            take = min(budget, fluid.get(k, 0.))
            if take:
                fluid[k] -= take; taken += take; budget -= take
                if flow is not None:
                    flow.record('uptake', 'fluid', 'mixed', cell, None, take)
                if fluid[k] <= 1e-12:
                    del fluid[k]
    return taken, budget


def _draw_down(engine, body, budget, flow, geo):
    """Take up to ``budget`` from one body, highest liquid first (the free surface falls level)."""
    fluid = engine.state['fluid']
    cells = np.asarray(body['cells'], dtype=np.int64)
    z = geo.heights(cells)
    taken = 0.
    for cell in cells[np.lexsort((cells, -z))].tolist():
        if budget <= 0.:
            break
        k = str(cell)
        take = min(budget, fluid.get(k, 0.))
        if take:
            fluid[k] -= take; taken += take; budget -= take
            if flow is not None:
                flow.record('uptake', 'fluid', 'mixed', cell, None, take)
            if fluid[k] <= 1e-12:
                del fluid[k]
    return taken, budget


def aperture_aspirate(engine, origin, axis, radius, budget, flow=None, reach=None):
    """Revision 4 suction through an oriented mouth disc: (taken, remaining budget).

    The capture region is the cylinder ``r <= radius`` about ``axis`` from the
    mouth centre ``origin``, ``0 <= z <= reach`` ahead of the mouth (``reach``
    defaults to the declared ``apertureReachBoreRadii`` bore radii). Liquid is
    captured only when a point of that region lies in a body's liquid (below its
    level, in a cell of the body) or in a fresh deposit not yet in any body
    (below that cell's own fill from its bottom); a captured body is drawn down
    from its highest liquid, a fresh deposit cell is emptied first. Nothing
    beside the region is taken. The suction notes nothing here: the caller
    books the total with ``note_removal``.
    """
    from . import surgical_fluid_container as container
    law = engine.state[FIELD]
    if reach is None:
        reach = law['apertureReachBoreRadii'] * float(radius)
    geo = geometry(engine)
    points = container.capture_samples(origin, axis, float(radius), float(reach))
    lookup = container.ContainerLookup(engine, engine.occupancy(), object_cells(engine), geo, law['capacityQ'])
    fluid = engine.state['fluid']
    taken = 0.
    # Fresh deposits outside every body: the cell's own fill from its bottom.
    scene = engine.scene
    index = np.rint(points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(np.int64)
    inside = np.all((index >= 0) & (index < np.asarray(scene.shape)), axis=1)
    cells = np.ravel_multi_index(index[inside].T, scene.shape) if inside.any() else np.zeros(0, np.int64)
    heights = points[inside] @ geo.up
    in_body = set(c for b in law['bodies'] for c in b['cells'])
    loose = sorted({int(c) for c in cells.tolist() if str(int(c)) in fluid and int(c) not in in_body})
    if loose:
        caps = lookup.capacities(np.asarray(loose, dtype=np.int64))
        for c, cap in zip(loose, caps.tolist()):
            if budget <= 0.:
                break
            fill = min(1., fluid[str(c)] * SCALE / max(cap, 1))
            surface = geo.height(c) + (fill - .5) * geo.thickness
            if not np.any(heights[cells == c] <= surface + 1e-9):
                continue
            take = min(budget, fluid[str(c)])
            fluid[str(c)] -= take; taken += take; budget -= take
            if flow is not None:
                flow.record('uptake', 'fluid', 'mixed', c, None, take)
            if fluid[str(c)] <= 1e-12:
                del fluid[str(c)]
    hit = container.wet_bodies(engine, law, geo, points, lookup.capacities)
    for body in law['bodies']:
        if budget <= 0.:
            break
        if body['id'] in hit:
            t, budget = _draw_down(engine, body, budget, flow, geo)
            taken += t
    return taken, budget


def note_inflow_many(state, rows, kind):
    """``note_inflow`` for many ``(key, amount)`` rows (canonical cell keys, positive amounts)."""
    law = state.get(FIELD)
    if law is None or not rows:
        return
    row = law['inflow'][kind]
    get = row.get
    for key, amount in rows:
        row[key] = get(key, 0.) + amount


def _quantize(fluid):
    cells = np.fromiter((int(k) for k in fluid), dtype=np.int64, count=len(fluid))
    values = np.fromiter((float(v) for v in fluid.values()), dtype=np.float64, count=len(fluid))
    scaled = values * SCALE
    quanta = np.rint(scaled)
    quanta = np.maximum(quanta, 0.).astype(np.int64)
    residual = math.fsum((values - quanta / SCALE).tolist()) if len(values) else 0.
    return cells, quanta, residual


# ---------------------------------------------------------------------------
# Geometry: heights, free cells, objects


class Geometry:
    """Heights along ``up`` and grid helpers for one scene and posture."""

    def __init__(self, engine):
        from .surgical_position import _frames, validate_position
        scene = engine.scene
        _, head = _frames(validate_position(engine.state['patientPosition']))
        down = head.T @ np.array([0., -1., 0.])
        up = -down / np.linalg.norm(down)
        affine = np.asarray(scene.affine, dtype=float)
        self.max_axis_mm = float(np.linalg.norm(affine[:3, :3], axis=0).max())
        self.up = up
        self.shape = tuple(int(n) for n in scene.shape)
        X, Y, Z = self.shape
        self.strides = (Y * Z, Z, 1)
        hx, hy, hz = (float(affine[:3, a] @ up) for a in range(3))
        self.h0 = float(affine[:3, 3] @ up)
        self.zi = np.arange(X, dtype=np.float64) * hx
        self.zj = np.arange(Y, dtype=np.float64) * hy
        self.zk = np.arange(Z, dtype=np.float64) * hz
        self.thickness = abs(hx) + abs(hy) + abs(hz)
        self.axis_heights = (hx, hy, hz)
        self.key = (tuple(up.tolist()), self.shape, tuple(affine.ravel().tolist()))
        # Python lists for the scalar form: the same binary64 sums in the same order.
        self._zi, self._zj, self._zk = self.zi.tolist(), self.zj.tolist(), self.zk.tolist()

    def height(self, cell):
        Y, Z = self.shape[1], self.shape[2]
        i, rest = divmod(cell, Y * Z); j, k = divmod(rest, Z)
        return ((self._zi[i] + self._zj[j]) + self._zk[k]) + self.h0

    def heights(self, cells):
        cells = np.asarray(cells, dtype=np.int64)
        X, Y, Z = self.shape
        i = cells // (Y * Z); j = cells // Z % Y; k = cells % Z
        return ((self.zi[i] + self.zj[j]) + self.zk[k]) + self.h0

    def on_border(self, cells):
        cells = np.asarray(cells, dtype=np.int64)
        X, Y, Z = self.shape
        i = cells // (Y * Z); j = cells // Z % Y; k = cells % Z
        return (i == 0) | (j == 0) | (k == 0) | (i == X - 1) | (j == Y - 1) | (k == Z - 1)


def geometry(engine):
    position = engine.state['patientPosition']
    found = engine.__dict__.get('_fluid_law_geometry')
    if found is None or found[0][0] is not engine.scene or found[0][1] != position:
        found = ((engine.scene, copy.deepcopy(position)), Geometry(engine))
        engine.__dict__['_fluid_law_geometry'] = found
    return found[1]


def _operative_object_cells(engine):
    """Cells inside the envelopes of placed operative objects that displace liquid (sorted)."""
    exposure = engine.state.get('operativeExposureV1')
    if not isinstance(exposure, dict) or not exposure.get('objects'):
        return np.zeros(0, dtype=np.int64)
    key = (exposure['objects'], exposure.get('bodies'))
    found = engine.__dict__.get('_fluid_law_objects')
    if found is not None and found[0] == key:
        return found[1]
    cells = _object_cells(engine, exposure)
    engine.__dict__['_fluid_law_objects'] = (copy.deepcopy(key), cells)
    return cells


def object_cells(engine):
    """Cells no liquid may enter: the displacing operative objects and, under revision 5, the enclosed unlabelled
    components that already hold their volume (walls). Sorted int64."""
    cells = _operative_object_cells(engine)
    full = _full_unknown_cells(engine)
    return cells if full is None else np.union1d(cells, full)


def _object_cells(engine, exposure):
    from .surgical_operative_exposure import object_envelopes
    parts = []
    for obj in exposure['objects']:
        if obj.get('status') == 'retrieved' or obj.get('fieldDressingRevision') in (2, 3):
            continue
        for a, b, radius, _ in object_envelopes(engine, obj):
            parts.append(np.asarray(engine.cells(np.asarray(a, float), np.asarray(b, float), float(radius)),
                                    dtype=np.int64).ravel())
    if not parts:
        return np.zeros(0, dtype=np.int64)
    return np.unique(np.concatenate(parts))


class FreeLookup:
    """Free status of grid cells at one tick: unoccupied and outside every displacing object.

    Occupancy is read through the scene's shared memo raster of stepping
    revision 2 (``surgical_world_state``), so repeated queries of an unchanged
    occupancy owner cost one array read.
    """

    def __init__(self, engine, occupancy, blocked):
        from . import surgical_world_state as world_state
        self.occupancy = occupancy
        self.blocked = blocked
        self.blocked_set = set(blocked.tolist())
        self.table = world_state.tables(engine.scene)
        self.tag = world_state.owner_tag(occupancy)
        self.memo = self.table.memo()
        self.key = (self.tag, hashlib.blake2b(blocked.tobytes(), digest_size=16).digest())

    def many(self, cells):
        from . import surgical_world_state as world_state
        cells = np.asarray(cells, dtype=np.int64)
        if not len(cells):
            return np.zeros(0, dtype=bool)
        world_state.prefill(self.table, self.occupancy, self.tag, cells)
        free = (self.memo[cells] & 1) == 0
        if len(self.blocked):
            at = np.minimum(np.searchsorted(self.blocked, cells), len(self.blocked) - 1)
            free &= self.blocked[at] != cells
        return free

    def prefill_box(self, geo, cells, margin, *, sparse=False):
        """Warm the occupancy memo before a flood. A miss still uses the exact owner lookup."""
        from . import surgical_world_state as world_state
        X, Y, Z = geo.shape
        cells = np.asarray(cells, dtype=np.int64)
        ijk = np.column_stack([cells // (Y * Z), cells // Z % Y, cells % Z])
        lo = np.maximum(ijk.min(axis=0) - margin, 0); hi = np.minimum(ijk.max(axis=0) + margin, np.array([X, Y, Z]) - 1)
        if sparse and int(np.prod(hi - lo + 1)) > 12 * len(cells):
            # A long narrow trace can enclose a large box of unrelated cells.
            # Warm the cells the previous flood read and their face neighbours.
            offsets = np.array([0, -Y * Z, Y * Z, -Z, Z, -1, 1])
            nearby = (cells[:, None] + offsets).ravel()
            cover = nearby[(nearby >= 0) & (nearby < X * Y * Z)]
        else:
            ii, jj, kk = (np.arange(lo[a], hi[a] + 1, dtype=np.int64) for a in range(3))
            cover = ((ii[:, None, None] * (Y * Z)) + (jj[None, :, None] * Z) + kk[None, None, :]).ravel()
        world_state.prefill(self.table, self.occupancy, self.tag, cover)

    def scalar(self, trace=None):
        """A scalar ``free_at(cell)``; with ``trace`` (a list) every queried cell is appended."""
        from . import surgical_world_state as world_state
        memo, tag, blocked = self.memo, self.tag, self.blocked_set
        table, occupancy = self.table, self.occupancy

        def free_at(cell):
            if trace is not None:
                trace.append(cell)
            value = int(memo[cell])
            if value >> 1 != tag:
                world_state.prefill(table, occupancy, tag, np.array([cell], dtype=np.int64))
                value = int(memo[cell])
            return not value & 1 and cell not in blocked
        return free_at


# ---------------------------------------------------------------------------
# Flood and level solve


class Flood:
    """Priority flood of one basin: cells in pop order, heights and entry levels."""
    __slots__ = ('seed', 'cells', 'z', 'theta', 'end', 'end_level', 'needs', 'inspected', 'inspected_free', 'valid_for',
                 'escape_path', 'elements', 'container_arrays', 'outlet')


def _descend(geo, cell, free_at, exterior=None, link=None, height=None):
    """Steepest descent through free cells from ``cell``: (local minimum, ran off the grid border).

    ``height`` (revision 4) is the container's key height (open bottom + t/2); default the cell height.
    """
    X, Y, Z = geo.shape
    sx, sy = Y * Z, Z
    height = geo.height if height is None else height
    z = height(cell)
    for _ in range(DESCENT_LIMIT):
        i, rest = divmod(cell, sx); j, k = divmod(rest, sy)
        if exterior is not None and exterior[cell]:
            return cell, True
        if i == 0 or j == 0 or k == 0 or i == X - 1 or j == Y - 1 or k == Z - 1:
            return cell, True
        best = None
        for n in (cell - sx, cell + sx, cell - sy, cell + sy, cell - 1, cell + 1):
            h = height(n)
            # Lower, or level within EPS and a smaller cell: a flat drains to one point.
            if (h < z - EPS or (h <= z + EPS and n < cell)) and free_at(n) and (best is None or (h, n) < best):
                # Revision 4: the shared face must be open on both sides (sub-sample face masks).
                if link is None or link(cell, n):
                    best = (h, n)
        if best is None:
            return cell, False
        z, cell = best
    return cell, True


def _flood_target(need_q, capacity_q):
    return int((int(need_q // capacity_q) + 1) * 1.25) + 64


def _flood(geo, seed, need_q, capacity_q, free_at, local=False, exterior=None, link=None, height=None):
    """Flood from ``seed`` until the popped cells can hold ``need_q`` (or an outlet stops it)."""
    X, Y, Z = geo.shape
    sx, sy = Y * Z, Z
    half = geo.thickness / 2.
    target = _flood_target(need_q, capacity_q)
    key_height = height
    height = geo.height if height is None else height
    heap = [(height(seed), seed)]
    seen = {seed}
    cells, zs, thetas = [], [], []
    running = -math.inf
    checked = set()
    flood = Flood()
    flood.seed = seed
    flood.escape_path = ()
    flood.outlet = None     # revision 5: the cell where the liquid leaves (an outlet end), for booking
    flood.end = 'valid'; flood.end_level = math.inf; flood.needs = need_q
    while heap:
        zc, c = heap[0]
        if len(cells) >= target and zc > running + EPS:
            flood.end = 'valid'
            flood.end_level = zc - half
            break
        if len(cells) >= FLOOD_LIMIT:
            flood.end = 'outlet'; flood.end_level = running - half
            break
        heapq.heappop(heap)
        if zc > running:
            running = zc
        elif zc < running - EPS and running not in checked:
            checked.add(running)
            exit_cell, off = _descend(geo, c, free_at, exterior, link, key_height)
            if off:
                flood.outlet = exit_cell
                if local:
                    flood.escape_path = transient.downhill(geo, exterior, c, free_at, EPS, DESCENT_LIMIT)
                flood.end = 'outlet'; flood.end_level = running - half
                break
        i, rest = divmod(c, sx); j, k = divmod(rest, sy)
        if (exterior is not None and exterior[c]) or i == 0 or j == 0 or k == 0 or i == X - 1 or j == Y - 1 or k == Z - 1:
            if local:
                flood.escape_path = (c,)
            flood.outlet = c
            flood.end = 'outlet'; flood.end_level = max(running, zc) - half
            break
        cells.append(c); zs.append(zc); thetas.append(running - half)
        for n in (c - sx, c + sx, c - sy, c + sy, c - 1, c + 1):
            if n not in seen:
                if link is None:
                    seen.add(n)
                    if free_at(n):
                        heapq.heappush(heap, (height(n), n))
                elif free_at(n) and link(c, n):
                    # Revision 4: entered only through an open face; a closed face leaves n reachable from another.
                    seen.add(n)
                    heapq.heappush(heap, (height(n), n))
    else:
        flood.end = 'valid'; flood.end_level = math.inf if len(cells) < target else running - half
        if not heap:
            # A closed region: nothing beyond the popped cells.
            flood.end = 'closed'; flood.end_level = math.inf
    flood.cells = np.asarray(cells, dtype=np.int64)
    flood.z = np.asarray(zs, dtype=np.float64)
    flood.theta = np.asarray(thetas, dtype=np.float64)
    return flood


def _held(z, h, t, capacity_q):
    """Quanta (float) held by cells of heights ``z`` at level ``h``."""
    if not len(z):
        return 0.
    return capacity_q * float(np.clip((h - z) / t + .5, 0., 1.).sum())


def _solve_level(z_sorted, prefix, volume, t, capacity_q, lo, hi):
    """Level in [lo, hi] at which cells with sorted heights ``z_sorted`` hold ``volume`` quanta.

    The held volume is piecewise linear in the level with breakpoints at each
    cell's bottom and top (``z -+ t/2``): a binary search over the breakpoints
    finds the segment, which is solved exactly.
    """
    half = t / 2.

    def counts(h):
        return (int(np.searchsorted(z_sorted, h - half, 'right')),   # full cells: z <= h - t/2
                int(np.searchsorted(z_sorted, h + half, 'left')))    # partial cells: h - t/2 < z < h + t/2

    def held(h):
        a, b = counts(h)
        return capacity_q * (a + (b - a) * (h / t + .5) - (prefix[b] - prefix[a]) / t)
    if held(hi) <= volume:
        return hi
    if held(lo) >= volume:
        return lo
    points = np.concatenate([z_sorted - half, z_sorted + half])
    points = np.unique(points[(points > lo) & (points < hi)])
    left, right = 0, len(points)          # the segment lies between points[left-1] and points[right]
    while left < right:
        mid = (left + right) // 2
        if held(float(points[mid])) < volume:
            left = mid + 1
        else:
            right = mid
    x0 = float(points[left - 1]) if left > 0 else lo
    x1 = float(points[left]) if left < len(points) else hi
    a, b = counts((x0 + x1) / 2.)
    if b == a:
        return x1
    h = ((volume / capacity_q - a + (prefix[b] - prefix[a]) / t) / (b - a) - .5) * t
    return min(max(h, x0), x1)


def _distribute(f, total, capacity_q, cells):
    """Whole quanta from float targets ``f`` summing exactly to ``total``.

    Floors first; a positive remainder goes one quantum at a time to the cells
    with the largest fractional parts (ties by cell), then, if the targets were
    short by more than the partial cells can take, fills cells with room in
    that order; a negative remainder is taken back from the partly filled
    cells, smallest fractional part first, before any full cell.
    """
    base = np.clip(np.floor(f).astype(np.int64), 0, capacity_q)
    rest = int(total - int(base.sum()))
    if rest == 0 or not len(base):
        return base
    frac = f - np.floor(f)
    if rest > 0:
        room = np.flatnonzero(base < capacity_q)
        order = room[np.lexsort((cells[room], -frac[room]))]
        one = order[:rest]
        base[one] += 1
        rest -= len(one)
        if rest > 0:
            order = order[np.lexsort((cells[order], -frac[order]))]
            space = capacity_q - base[order]
            used = np.minimum(space, np.maximum(rest - (np.cumsum(space) - space), 0))
            base[order] += used
            rest -= int(used.sum())
            if rest > 0:
                raise RuntimeError('FLUID_LAW_CAPACITY_EXHAUSTED')
    else:
        need = -rest
        have = np.flatnonzero(base > 0)
        # The surface layer (partly filled cells) gives first, smallest fractional part first.
        order = have[np.lexsort((cells[have], frac[have], base[have] == capacity_q))]
        one = order[:need]
        base[one] -= 1
        need -= len(one)
        if need > 0:
            space = base[order]
            used = np.minimum(space, np.maximum(need - (np.cumsum(space) - space), 0))
            base[order] -= used
    return base


def solve(flood, volume_q, geo, capacity_q):
    """Equilibrium of ``volume_q`` quanta in a flood: (cells, quanta, spill, level, sub_level) or None."""
    t = geo.thickness
    z, theta, n = flood.z, flood.theta, len(flood.cells)
    if volume_q <= 0 or not n:
        return np.zeros(0, np.int64), np.zeros(0, np.int64), int(max(volume_q, 0)), None, None
    starts = np.flatnonzero(np.concatenate([[True], theta[1:] != theta[:-1]]))
    bounds = list(starts[1:].tolist()) + [n]
    end_level = flood.end_level if flood.end != 'closed' else math.inf

    def level_of(b):
        return float(theta[b]) if b < n else end_level

    def held_at(b):
        level = level_of(b)
        if level == math.inf:
            return math.inf
        return _held(z[:b], level, t, capacity_q)
    # Smallest boundary whose filled prefix holds the volume.
    lo_i, hi_i = 0, len(bounds) - 1
    if held_at(bounds[hi_i]) < volume_q:
        if flood.end == 'valid':
            return None   # the flood must be extended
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
        # Outlet: everything the basin holds at the outlet level stays; the rest spills.
        b = n
        level = end_level
        f = capacity_q * np.clip((level - z) / t + .5, 0., 1.)
        q = np.clip(np.floor(f).astype(np.int64), 0, capacity_q)
        kept = int(q.sum())
        keep = q > 0
        return flood.cells[keep], q[keep], int(volume_q - kept), level, None
    b = bounds[found]
    g = int(starts[found])          # first cell of the last-entered group
    theta_g = float(theta[g])
    before = _held(z[:g], theta_g, t, capacity_q) if g else 0.
    jump = _held(z[:b], theta_g, t, capacity_q)
    if volume_q <= jump and jump > before + 1e-6 * capacity_q:
        # Fill-and-spill: the lake stays at the saddle, the excess fills the lower basin from its bottom.
        main = np.clip(np.floor(capacity_q * np.clip((theta_g - z[:g]) / t + .5, 0., 1.)).astype(np.int64), 0, capacity_q)
        main_q = int(main.sum())
        sub_z = z[g:b]
        order = np.argsort(sub_z, kind='stable')
        zs = sub_z[order]
        prefix = np.concatenate([[0.], np.cumsum(zs)])
        sub_volume = volume_q - main_q
        h2 = _solve_level(zs, prefix, float(sub_volume), t, capacity_q, float(zs[0]) - t, theta_g)
        f = capacity_q * np.clip((h2 - sub_z) / t + .5, 0., 1.)
        sub = _distribute(f, sub_volume, capacity_q, flood.cells[g:b])
        q = np.concatenate([main, sub])
        keep = q > 0
        return flood.cells[:b][keep], q[keep], 0, theta_g, h2
    zs = np.sort(z[:b], kind='stable')
    prefix = np.concatenate([[0.], np.cumsum(zs)])
    upper = level_of(b) if level_of(b) != math.inf else float(zs[-1]) + t
    h = _solve_level(zs, prefix, float(volume_q), t, capacity_q, theta_g, upper)
    f = capacity_q * np.clip((h - z[:b]) / t + .5, 0., 1.)
    q = _distribute(f, volume_q, capacity_q, flood.cells[:b])
    keep = q > 0
    return flood.cells[:b][keep], q[keep], 0, h, None


def _flood_for(engine, geo, lookup, seed, need_q, capacity_q, local=False, exterior=None, container=False, walled=None):
    """The cached flood from ``seed`` if every cell it inspected is still as free as it was, else a new one."""
    key = (engine.scene.identity, geo.key, seed, TRANSIENT_REVISION) if local else (engine.scene.identity, geo.key, seed)
    if walled is not None:
        key = key + (('walled', walled),)      # revision 5: an enclosed component that fills this tick is a wall
    if container:
        # Revision 4 floods read the container (partial cells are free); never shared with revisions 2 and 3.
        key = key + (CONTAINER_REVISION,)
        if exterior is not None:
            # Revision 5: floods stop at the known field's boundary; never shared with revision 4.
            key = key + (BOUNDED_REVISION,)
    found = _flood_cache.get(key)
    if found is not None:
        _flood_cache.move_to_end(key)
        if container and found.valid_for != lookup.key:
            # Revision 4: face links and key heights depend on sub-sample masks, not only on free status. The
            # flood stands if no cell it read changed (its traced cells and their face neighbours); else rebuild.
            arrays = getattr(found, 'container_arrays', None)
            if (arrays is not None and not getattr(lookup, 'reference', True)
                    and np.array_equal(lookup.many(found.inspected), found.inspected_free)
                    and lookup.unchanged_since(arrays, found.inspected)):
                found.valid_for = lookup.key
                found.container_arrays = lookup._arrays()
                _counters['floodsKeptAcrossContainerChange'] += 1
                if getattr(found, 'elements', None) is not None:
                    found.elements = (lookup.key,) + tuple(found.elements[1:])
            else:
                found.valid_for = None
        elif found.valid_for != lookup.key:
            if np.array_equal(lookup.many(found.inspected), found.inspected_free):
                found.valid_for = lookup.key
            else:
                found.valid_for = None
    if found is not None and found.valid_for is not None and (found.end != 'valid' or found.needs >= need_q):
        _counters['floodHits'] += 1
        return found
    grow = found is not None and found.valid_for is not None
    need = max(need_q, found.needs * 2 if grow else 0)
    from . import surgical_world_state as world_state
    kernel = None
    if (not local and not container and world_state.active(engine) and not reference_paths.use_reference(world_state.NATIVE)
            and not reference_paths.use_reference('fields') and not reference_paths.use_reference(world_state.PRIORITY_FLOOD)):
        kernel = getattr(world_state.native_module(), 'priority_flood', None)
    container_kernel = None
    if (container and not local and exterior is None and not getattr(lookup, 'reference', True) and world_state.active(engine)
            and not reference_paths.use_reference(world_state.NATIVE) and not reference_paths.use_reference('fields')
            and not reference_paths.use_reference(world_state.PRIORITY_FLOOD)):
        # Revision 4: the same flood over the container in the optional native kernel (world_native.cpp).
        container_kernel = getattr(world_state.native_module(), 'priority_flood_container', None)
    # Memo warming does not change the cells visited by the flood. Only native
    # container floods with a prior trace use the selective cover.
    inspected = found.inspected if found is not None else np.asarray([seed], dtype=np.int64)
    margin = 2 if found is not None else max(8, int(round((need_q / capacity_q) ** (1 / 3))) + 4)
    if (container_kernel is not None and found is not None
            and not reference_paths.use_reference(PREFILL_REFERENCE)):
        lookup.prefill_box(geo, inspected, margin, sparse=True)
    else:
        lookup.prefill_box(geo, inspected, margin)
    if container_kernel is not None:
        flood = Flood()
        flood.seed, flood.needs = seed, need
        target = min(FLOOD_LIMIT + 1, _flood_target(need, capacity_q))
        partial_cells, lifts, words, full, extend = lookup.kernel_arrays()
        (flood.cells, flood.z, flood.theta, flood.end, flood.end_level,
         flood.inspected) = container_kernel(geo.zi, geo.zj, geo.zk, geo.h0, geo.thickness / 2., seed, target,
                                             FLOOD_LIMIT, DESCENT_LIMIT, EPS, lookup.memo, lookup.tag,
                                             lookup.blocked, FreeLookup.scalar(lookup), partial_cells, lifts,
                                             words, full, extend)
    elif kernel is None:
        trace = [seed]
        flood = _flood(geo, seed, need, capacity_q, lookup.scalar(trace), local, exterior,
                       lookup.link if container else None, lookup.key_height() if container else None)
        flood.inspected = np.unique(np.asarray(trace, dtype=np.int64))
    else:
        flood = Flood()
        flood.seed, flood.needs = seed, need
        target = min(FLOOD_LIMIT + 1, _flood_target(need, capacity_q))
        (flood.cells, flood.z, flood.theta, flood.end, flood.end_level,
         flood.inspected) = kernel(geo.zi, geo.zj, geo.zk, geo.h0, geo.thickness / 2., seed, target,
                                   FLOOD_LIMIT, DESCENT_LIMIT, EPS, lookup.memo, lookup.tag,
                                   lookup.blocked, lookup.scalar())
    flood.inspected_free = lookup.many(flood.inspected)
    flood.valid_for = lookup.key
    if container and not getattr(lookup, 'reference', True):
        flood.container_arrays = lookup._arrays()
    _counters['floods'] += 1
    _flood_cache[key] = flood
    while len(_flood_cache) > 512:
        _flood_cache.popitem(last=False)
    return flood


# ---------------------------------------------------------------------------
# The tick


def _lookup(sorted_cells, owners, cells):
    """Owner index of each cell (``-1`` when absent) from a sorted cell array."""
    cells = np.asarray(cells, dtype=np.int64)
    if not len(sorted_cells) or not len(cells):
        return np.full(len(cells), -1, dtype=np.int64)
    at = np.minimum(np.searchsorted(sorted_cells, cells), len(sorted_cells) - 1)
    return np.where(sorted_cells[at] == cells, owners[at], -1)


def _ceil_div(a, b):
    return -((-a) // b)


def _split(total, weights, keys):
    """Divide integer ``total`` in proportion to integer ``weights`` (largest remainder, ties by key)."""
    weights = [int(w) for w in weights]
    whole = sum(weights)
    if total == 0 or whole == 0:
        return [0] * len(weights)
    shares = [total * w // whole for w in weights]
    rest = total - sum(shares)
    order = sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % whole), keys[i]))
    for i in order[:rest]:
        shares[i] += 1
    return shares


def _load(engine, fluid):
    """Cells, quanta and the loaded tuple (for the in-place write-back) of the ``fluid`` dict."""
    from . import surgical_world_state as world_state
    store = world_state.resident(engine)
    loaded = store.load(fluid)
    if loaded is None:
        cells, quanta, residual = _quantize(fluid)
        return cells, quanta, residual, None
    cells, values = loaded[0], loaded[1]
    quanta = np.maximum(np.rint(values * SCALE), 0.)
    exact = quanta / SCALE
    residual = math.fsum((values - exact).tolist()) if not np.array_equal(values, exact) else 0.
    return cells, quanta.astype(np.int64), residual, loaded


def _store(engine, fluid, loaded, cells, quanta):
    from . import surgical_world_state as world_state
    values = quanta / SCALE
    if loaded is not None:
        world_state.resident(engine).store(fluid, loaded, cells, values)
    else:
        fluid.clear()
        fluid.update(zip(map(str, cells.tolist()), values.tolist()))


def tick(engine, dt):
    """One world tick of the law (called from ``tick_fields`` after the sources)."""
    state = engine.state
    law = state[FIELD]
    capacity_q = law['capacityQ']
    ledger = law['ledger']
    fluid = state['fluid']
    _counters['ticks'] += 1
    law['ticks'] += 1
    container = law.get('containerRevision') == CONTAINER_REVISION
    if not fluid and not law['bodies'] and not any(law['inflow'].values()):
        if container:
            _book_v4(state, law, 0, 0, 0, 0)
        state['debrisMm3'] = sum(state['debris'].values())
        return

    geo = geometry(engine)
    occupancy = engine.occupancy()
    # 1. Ingest the dict: quanta per cell and what the writers did since the last tick.
    cells, quanta, residual, loaded = _load(engine, fluid)
    if residual:
        law['quantizationResidualMm3'] += residual
    bodies = law['bodies']
    n_origin = len(bodies) + 1          # the last origin is liquid outside every body
    if bodies:
        body_cells = np.concatenate([np.asarray(b['cells'], dtype=np.int64) for b in bodies])
        body_index = np.repeat(np.arange(len(bodies), dtype=np.int64), [len(b['cells']) for b in bodies])
        order = np.argsort(body_cells, kind='stable')
        body_cells, body_index = body_cells[order], body_index[order]
    else:
        body_cells = body_index = np.zeros(0, dtype=np.int64)
    origin = _lookup(body_cells, body_index, cells)
    origin[origin < 0] = n_origin - 1
    current = np.zeros(n_origin, dtype=np.int64)
    np.add.at(current, origin, quanta)
    inflow = {}
    blood_cells = np.asarray(sorted(map(int, law['inflow']['blood'])), dtype=np.int64)
    local_blood = {int(c): int(round(v * SCALE)) for c, v in law['inflow']['blood'].items()} \
        if law.get('transportRevision') == TRANSIENT_REVISION else None
    for kind in (INFLOW_KINDS_4 if container else INFLOW_KINDS):
        rows = law['inflow'][kind]
        per = np.zeros(n_origin, dtype=np.int64)
        if rows:
            in_cells = np.fromiter(map(int, rows), dtype=np.int64, count=len(rows))
            amounts = np.rint(np.fromiter(rows.values(), dtype=np.float64, count=len(rows)) * SCALE).astype(np.int64)
            owners = _lookup(body_cells, body_index, in_cells)
            owners[owners < 0] = n_origin - 1
            np.add.at(per, owners, amounts)
            law['inflow'][kind] = {}
        inflow[kind] = per
    blood_after = [0] * n_origin
    losses = gains = 0
    for o in range(n_origin):
        old_v = int(bodies[o]['volumeQ']) if o < len(bodies) else 0
        old_b = int(bodies[o]['bloodQ']) if o < len(bodies) else 0
        in_b, in_i = int(inflow['blood'][o]), int(inflow['irrigant'][o])
        if container:
            in_b += int(inflow['ooze'][o])
        available = old_v + in_b + in_i
        removal = available - int(current[o])
        if container:
            losses += max(removal, 0); gains += max(-removal, 0)
        if removal < 0:
            ledger['unattributedInQ'] += -removal
            available += -removal
            removal = 0
        blood_available = old_b + in_b
        removed_blood = _ceil_div(removal * blood_available, available) if available else 0
        blood_after[o] = blood_available - removed_blood
        ledger['bloodInQ'] += in_b; ledger['irrigantInQ'] += in_i
        ledger['removedQ'] += removal; ledger['removedBloodQ'] += removed_blood

    if container:
        ins = {'woundQ': int(inflow['blood'].sum()), 'oozeQ': int(inflow['ooze'].sum()),
               'irrigationQ': int(inflow['irrigant'].sum())}
        _book_v4(state, law, losses, gains, len(cells), ins)
    # 2. Liquid in cells that are no longer free moves to the first free face neighbour.
    if container:
        from .surgical_fluid_container import ContainerLookup
        lookup = ContainerLookup(engine, occupancy, object_cells(engine), geo, capacity_q)
    else:
        lookup = FreeLookup(engine, occupancy, object_cells(engine))
    keep = quanta > 0
    cells, quanta, origin = cells[keep], quanta[keep], origin[keep]
    if len(cells):
        occupied = ~lookup.many(cells)
        if occupied.any():
            X, Y, Z = geo.shape
            moved_cells, moved_q, moved_o = [], [], []
            for c, n, o in zip(cells[occupied].tolist(), quanta[occupied].tolist(), origin[occupied].tolist()):
                i, rest = divmod(c, Y * Z); j, k = divmod(rest, Z)
                options = [m for m, ok in ((c - Y * Z, i > 0), (c + Y * Z, i < X - 1), (c - Z, j > 0),
                                           (c + Z, j < Y - 1), (c - 1, k > 0), (c + 1, k < Z - 1)) if ok]
                free = [m for m, ok in zip(options, lookup.many(options).tolist()) if ok]
                if free:
                    moved_cells.append(free[0]); moved_q.append(n); moved_o.append(o)
                else:
                    share = _ceil_div(n * blood_after[o], int(current[o])) if current[o] else 0
                    blood_after[o] -= share; current[o] -= n
                    ledger['displacedOutQ'] += n; ledger['displacedOutBloodQ'] += share
                    if container:
                        law['ledgerV4']['out']['displacedQ'] += n
                    state['fluidEscapedMm3'] += n / SCALE
            stay = ~occupied
            cells = np.concatenate([cells[stay], np.asarray(moved_cells, np.int64)])
            quanta = np.concatenate([quanta[stay], np.asarray(moved_q, np.int64)])
            origin = np.concatenate([origin[stay], np.asarray(moved_o, np.int64)])

    # 3. Components, equilibria and settling.
    if not len(cells):
        law['bodies'] = []
        fluid.clear()
        if container:
            _check_v4(state, law, 0)
        state['debrisMm3'] = sum(state['debris'].values())
        return
    unknown_before = law['ledgerV4']['out'].get('unknownSpaceQ', 0) if container else 0
    new_cells, new_q, records, spilled, spilled_blood = _settle(
        engine, geo, lookup, cells, quanta, origin, blood_after, current, bodies, capacity_q, dt, law,
        inflow['blood'], blood_cells, local_blood)
    ledger['spilledQ'] += spilled; ledger['spilledBloodQ'] += spilled_blood
    if spilled:
        state['fluidEscapedMm3'] += spilled / SCALE
    law['bodies'] = records
    _store(engine, fluid, loaded, new_cells, new_q)
    if container:
        # Revision 5 books liquid lost to an enclosed unlabelled space apart from spill (``_settle``).
        law['ledgerV4']['out']['spilledQ'] += spilled - (law['ledgerV4']['out'].get('unknownSpaceQ', 0) - unknown_before)
        _check_v4(state, law, int(new_q.sum()))
    state['debrisMm3'] = sum(state['debris'].values())


def _diagnose(law, row):
    law['diagnosticCount'] += 1
    law['diagnostics'].append({'tick': law['ticks'], **row})
    del law['diagnostics'][:-DIAGNOSTICS_KEPT]


def _book_v4(state, law, losses, gains, touched, ins):
    """Revision 4: book this interval's changes by kind and reconcile with the instruments' own counters.

    ``losses``/``gains`` are the quanta that left/entered the dict beyond the
    noted inflows (rev 2's per-body removal, split by sign). Suction notes its
    removal (``note_removal``); CUSA aspiration and CUSA irrigation are read
    from the CUSA's own counters. What the kinds do not explain, beyond the
    rounding bound of one quantum per loaded cell plus one per counter, is
    booked as unattributed and recorded as a diagnostic.
    """
    v4 = law['ledgerV4']
    if ins:
        for kind, amount in ins.items():
            v4['in'][kind] += amount
    counters = _instrument_counters(state)
    last = law['instrumentCounters']
    suction = law['noted'].get('suctionMm3', 0.)
    cusa_out = counters['cusaFluidAspiratedMm3'] - last['cusaFluidAspiratedMm3']
    cusa_in = counters['cusaIrrigationDepositedMm3'] - last['cusaIrrigationDepositedMm3']
    removed = counters['fluidRemovedMm3'] - last['fluidRemovedMm3']
    if abs(removed - (suction + cusa_out)) > 1e-9 * max(1., abs(removed)):
        _diagnose(law, {'kind': 'instrument-counter-mismatch', 'fluidRemovedMm3': removed,
                        'suctionNotedMm3': suction, 'cusaAspiratedMm3': cusa_out})
    law['instrumentCounters'] = counters
    law['noted'] = {'suctionMm3': 0.}
    s_q, c_q, i_q = (int(round(v * SCALE)) for v in (suction, cusa_out, cusa_in))
    v4['out']['suctionQ'] += s_q; v4['out']['cusaAspirationQ'] += c_q; v4['in']['cusaIrrigationQ'] += i_q
    residual = (losses - gains) - (s_q + c_q - i_q)      # positive: an unexplained loss
    tolerance = touched + 3
    law['conservation']['roundingToleranceQ'] = max(law['conservation']['roundingToleranceQ'], tolerance)
    if abs(residual) <= tolerance:
        v4['out' if residual > 0 else 'in']['roundingQ'] += abs(residual)
    else:
        v4['out' if residual > 0 else 'in']['unattributedQ'] += abs(residual)
        _diagnose(law, {'kind': 'unattributed-loss' if residual > 0 else 'unattributed-gain',
                        'quanta': abs(residual), 'mm3': abs(residual) / SCALE})


def _check_v4(state, law, held_q):
    """Revision 4: held == initial + sources - sinks, every tick, in exact quanta (a violation is a diagnostic)."""
    v4 = law['ledgerV4']
    expected = v4['initialQ'] + sum(v4['in'].values()) - sum(v4['out'].values())
    check = law['conservation']
    check['checkedTicks'] += 1
    if held_q != expected or held_q != sum(int(b['volumeQ']) for b in law['bodies']):
        check['violations'] += 1
        _diagnose(law, {'kind': 'conservation', 'heldQ': held_q, 'expectedQ': expected})


def ledger_v4(engine):
    """Revision 4 ledger by kind in mm^3 (non-negative quantities), or None for other revisions."""
    law = engine.state.get(FIELD)
    if law is None or law.get('containerRevision') != CONTAINER_REVISION:
        return None
    v4 = law['ledgerV4']
    return {'initialMm3': v4['initialQ'] / SCALE,
            'inMm3': {k: v / SCALE for k, v in v4['in'].items()},
            'outMm3': {k: v / SCALE for k, v in v4['out'].items()},
            'heldMm3': sum(b['volumeQ'] for b in law['bodies']) / SCALE,
            'conservation': dict(law['conservation']), 'diagnosticCount': law['diagnosticCount'],
            'diagnostics': [dict(d) for d in law['diagnostics']],
            **({'unknownSpace': _unknown_space_rows(engine, law),
                'closedOverflowMm3': law.get('closedOverflowQ', 0) / SCALE} if finite_boundary(engine.state) else {})}


def _unknown_space_rows(engine, law):
    _, components, _, sizes = _pocket_index(engine)
    return {'capacity': law.get('unknownSpaceCapacity', UNKNOWN_SPACE_CAPACITY), 'trueCapacity': 'UNKNOWN',
            'components': {name: {'fillMm3': fill / SCALE,
                                  'capacityMm3': int(sizes[components[int(name)]]) * law['capacityQ'] / SCALE}
                           for name, fill in sorted((law.get('unknownSpaceFillQ') or {}).items())}}


def _drain(geo, lookup, cells, exterior=None, pockets=None):
    """Steepest-descent destination of every cell of ``cells`` (sorted unique, all free).

    One vectorised step per cell (the lowest strictly lower free face
    neighbour, ties by cell), pointer jumping through the set, and a scalar
    descent for the few paths that leave it. A cell on the grid border is its
    own destination (an outlet). The same rule as ``_descend``.
    """
    X, Y, Z = geo.shape
    n = len(cells)
    i = cells // (Y * Z); j = cells // Z % Y; k = cells % Z
    offsets = np.array([-Y * Z, Y * Z, -Z, Z, -1, 1], dtype=np.int64)
    inside = np.column_stack([i > 0, i < X - 1, j > 0, j < Y - 1, k > 0, k < Z - 1])
    border = ~inside.all(axis=1)
    if exterior is not None:
        border |= exterior[cells]
    neighbours = np.where(inside, cells[:, None] + offsets[None, :], cells[:, None])
    # Revision 4: the container's key heights (open bottom + t/2), the same rule as ``_descend``.
    key_heights = getattr(lookup, 'key_heights', geo.heights)
    heights = key_heights(cells)
    nh = key_heights(neighbours.ravel()).reshape(n, 6)
    free = lookup.many(neighbours.ravel()).reshape(n, 6)
    if pockets is not None:
        # Stop on the known side of a pocket. The flood computes how much is exported through that face.
        free &= ~pockets[neighbours]
    links = getattr(lookup, 'links', None)
    if links is not None:
        free &= links(cells, neighbours)
    # Lower, or level within EPS and a smaller cell (the same rule as ``_descend``): a flat drains to one point.
    lower = inside & free & ((nh < heights[:, None] - EPS)
                             | ((nh <= heights[:, None] + EPS) & (neighbours < cells[:, None])))
    key_h = np.where(lower, nh, np.inf)
    best_h = key_h.min(axis=1)
    tie = lower & (key_h == best_h[:, None])
    best = np.where(tie, neighbours, np.iinfo(np.int64).max).min(axis=1)
    has = lower.any(axis=1) & ~border
    step = np.where(has, best, cells)
    at = np.minimum(np.searchsorted(cells, step), n - 1)
    in_set = cells[at] == step
    pointer = np.where(has & in_set, at, np.arange(n))
    for _ in range(64):
        nxt = pointer[pointer]
        if np.array_equal(nxt, pointer):
            break
        pointer = nxt
    dest = cells[pointer].copy()
    # Paths that step out of the set continue by scalar descent from the first outside cell.
    leaving = np.flatnonzero(has & ~in_set)
    if len(leaving):
        free_at = lookup.scalar()
        if pockets is not None:
            known_free_at = free_at

            def free_at(cell):
                return not pockets[cell] and known_free_at(cell)
        memo = {}
        for r in leaving.tolist():
            start = int(step[r])
            if start not in memo:
                memo[start] = _descend(geo, start, free_at, exterior, getattr(lookup, 'link', None),
                                       lookup.key_height() if hasattr(lookup, 'key_height') else None)[0]
        exits = np.asarray([memo[int(step[r])] for r in leaving.tolist()], dtype=np.int64)
        resolved = dict(zip(leaving.tolist(), exits.tolist()))
        # A cell whose path ends at a leaving cell takes that cell's continuation.
        terminal = pointer
        dest = np.asarray([resolved.get(int(t), int(cells[t])) for t in terminal.tolist()], dtype=np.int64)
    return dest


def _components(geo, cells, lookup=None):
    """6-connected components of ``cells`` (sorted unique): component index per cell and the count."""
    if lookup is not None and getattr(lookup, 'partial', None):
        return _linked_components(geo, cells, lookup)
    from scipy import ndimage
    X, Y, Z = geo.shape
    i = cells // (Y * Z); j = cells // Z % Y; k = cells % Z
    lo = np.array([i.min(), j.min(), k.min()]); hi = np.array([i.max(), j.max(), k.max()])
    dims = tuple(int(n) for n in hi - lo + 1)
    local = ((i - lo[0]) * dims[1] + (j - lo[1])) * dims[2] + (k - lo[2])
    mask = np.zeros(dims, dtype=bool)
    mask.ravel()[local] = True
    labels, count = ndimage.label(mask)
    return labels.ravel()[local] - 1, count


def _linked_components(geo, cells, lookup):
    """Revision 4: components joined only across faces open on both sides, labelled in order of first cell."""
    if getattr(lookup, 'reference', True):
        return _linked_components_reference(geo, cells, lookup)
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    X, Y, Z = geo.shape
    n = len(cells)
    if not n:
        return np.zeros(0, dtype=np.int64), 0
    i = cells // (Y * Z); j = cells // Z % Y; k = cells % Z
    offsets = np.array([-Y * Z, Y * Z, -Z, Z, -1, 1], dtype=np.int64)
    inside = np.column_stack([i > 0, i < X - 1, j > 0, j < Y - 1, k > 0, k < Z - 1])
    neighbours = np.where(inside, cells[:, None] + offsets[None, :], cells[:, None])
    open_ = lookup.links(cells, neighbours)
    rows, cols = [], []
    for q in (1, 3, 5):
        at = np.minimum(np.searchsorted(cells, neighbours[:, q]), n - 1)
        edge = inside[:, q] & (cells[at] == neighbours[:, q]) & open_[:, q]
        rows.append(np.flatnonzero(edge)); cols.append(at[edge])
    rows, cols = np.concatenate(rows), np.concatenate(cols)
    graph = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n, n))
    count, labels = connected_components(graph, directed=False)
    # The reference numbers components by their first cell (the union-find root is the smallest row).
    first = np.full(count, n, dtype=np.int64)
    np.minimum.at(first, labels, np.arange(n))
    rank = np.empty(count, dtype=np.int64)
    rank[np.argsort(first, kind='stable')] = np.arange(count)
    return rank[labels].astype(np.int64), int(count)


def _linked_components_reference(geo, cells, lookup):
    """Revision 4: components joined only across faces open on both sides (union-find, in cell order)."""
    X, Y, Z = geo.shape
    n = len(cells)
    parent = np.arange(n)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    index = {int(c): r for r, c in enumerate(cells.tolist())}
    for r, c in enumerate(cells.tolist()):
        i, rest = divmod(c, Y * Z); j, k = divmod(rest, Z)
        for m, ok in ((c + Y * Z, i < X - 1), (c + Z, j < Y - 1), (c + 1, k < Z - 1)):
            q = index.get(m) if ok else None
            if q is not None and lookup.link(c, m):
                a, b = find(r), find(q)
                if a != b:
                    parent[max(a, b)] = min(a, b)
    roots = np.asarray([find(r) for r in range(n)])
    _, labels = np.unique(roots, return_inverse=True)
    return labels.astype(np.int64), int(labels.max()) + 1 if n else 0


def _finite_equilibrium(engine, geo, lookup, seed, volume, exterior, pockets, law, reserved):
    """Solve with successive finite outlets. Reserve only the equilibrium share for each outlet.

    Earlier groups reserve room first in seed order. Reservations are recomputed if groups merge,
    and only the quanta actually transferred during settling are written to the ledger.
    """
    from .surgical_effects import _neighbors
    from .surgical_fluid_container import ContainerLookup, solve as solve_container
    capacity_q = law['capacityQ']
    fills = law['unknownSpaceFillQ']
    sinks, walled = [], []
    active = lookup

    def reserve(outlet, offered):
        name, size = unknown_space_component(engine, outlet)
        room = size * capacity_q - fills.get(name, 0) - reserved.get(name, 0)
        taken = min(offered, room)
        if taken:
            sinks.append((name, taken))
            reserved[name] = reserved.get(name, 0) + taken
        if offered > taken:
            walled.append(name)
        return taken

    if pockets[seed]:
        # The source itself is in an unknown component. Once its upper bound is reached, only
        # open labelled space on the receiving side can hold the rest.
        volume -= reserve(seed, volume)
        neighbours = [n for n in _neighbors(engine, seed)
                      if not exterior[n] and lookup.link(seed, n) and lookup.scalar()(n)]
        if not volume or not neighbours:
            empty = np.zeros(0, np.int64)
            return (empty, empty, volume + sum(q for _, q in sinks), None, None), None, sinks, bool(volume)
        seed = min(neighbours, key=lambda n: (lookup.key_heights([n])[0], n))

    while True:
        if walled:
            cells = np.concatenate([_unknown_space_cells(engine, name) for name in walled])
            active = ContainerLookup(engine, lookup.occupancy, np.union1d(lookup.blocked, cells), geo, capacity_q)
        need = volume
        while True:
            flood = _flood_for(engine, geo, active, seed, need, capacity_q, exterior=exterior, container=True,
                               walled=tuple(walled) if walled else None)
            solution = solve_container(flood, volume, geo, active, capacity_q)
            if solution is not None:
                break
            need = max(need * 2, flood.needs * 2 + capacity_q * 64)
        t_cells, t_q, spill, level, sub_level = solution
        outlet = flood.outlet
        if spill and outlet is not None and pockets[outlet]:
            taken = reserve(outlet, spill)
            if taken < spill:
                volume -= taken
                continue
            spill = 0
        return (t_cells, t_q, spill + sum(q for _, q in sinks), level, sub_level), flood, sinks, flood.end == 'closed'


def _settle(engine, geo, lookup, cells, quanta, origin, blood_after, current, bodies, capacity_q, dt, law,
            blood_inflow, blood_cells, local_blood):
    local = law.get('transportRevision') == TRANSIENT_REVISION
    container = law.get('containerRevision') == CONTAINER_REVISION
    exterior = transient.prepare(engine) if local else None
    bounded = container and bounded_law(engine.state)
    finite = bounded and finite_boundary(engine.state)
    drain_stop = exterior
    if bounded:
        # Revision 5: floods stop at any label-0 cell (the known field's boundary); a descent falls through
        # border-connected background and stops in an enclosed unlabelled space (its own destination).
        exterior, drain_stop = boundary_masks(engine)
    unique, inverse = np.unique(cells, return_inverse=True)
    per_cell = np.zeros(len(unique), dtype=np.int64)
    np.add.at(per_cell, inverse, quanta)
    memo = None
    if container and not local and not getattr(lookup, 'reference', True):
        # Revision 4: components and drainage are functions of the wet cells and the container only; while
        # both are unchanged (a pool at rest, or rising inside its cells) the last tick's answer stands.
        drain_key = (lookup.key, finite)
        memo = engine.__dict__.get('_fluid_settle_memo')
        if (memo is not None and memo[0] == drain_key and memo[1] is lookup.found and memo[2] == geo.key
                and np.array_equal(memo[3], unique)):
            comp_of_cell, count = memo[4], memo[5]
        else:
            memo = None
            comp_of_cell, count = _components(geo, unique, lookup)
    else:
        comp_of_cell, count = _components(geo, unique, lookup if container else None)
    n_origin = len(current)
    pair_q = np.zeros(count * n_origin, dtype=np.int64)
    np.add.at(pair_q, comp_of_cell[inverse] * n_origin + origin, quanta)
    pair_q = pair_q.reshape(count, n_origin)
    comp_volume = pair_q.sum(axis=1)
    comp_first = np.full(count, np.iinfo(np.int64).max, dtype=np.int64)
    np.minimum.at(comp_first, comp_of_cell, unique)
    comp_blood = [0] * count
    for o in range(n_origin):
        rows = np.flatnonzero(pair_q[:, o])
        if not len(rows):
            continue
        if len(rows) == 1:
            comp_blood[int(rows[0])] += blood_after[o]
            continue
        weights = pair_q[rows, o].tolist()
        keys = comp_first[rows].tolist()
        assigned = [0] * len(rows)
        if local_blood and o == n_origin - 1:
            # Fresh blood outside all old bodies enters through its own cells.
            # Spatially separate inlet pools keep separate compositions until their wet faces meet.
            attributed = np.zeros(count, dtype=np.int64)
            for i, cell in enumerate(cells.tolist()):
                if origin[i] == o and cell in local_blood:
                    attributed[comp_of_cell[inverse[i]]] += min(int(quanta[i]), local_blood[cell])
            traced = np.minimum(attributed[rows], weights).tolist()
            assigned = _split(min(blood_after[o], sum(traced)), traced, keys)
        remaining = _split(blood_after[o] - sum(assigned), [v-a for v,a in zip(weights, assigned)], keys)
        for r, part in zip(rows.tolist(), [a+b for a,b in zip(assigned, remaining)]):
            comp_blood[r] += part
    # Drainage: each cell's liquid settles in the basin its steepest descent reaches. A
    # component split between basins (a sheet over a ridge) divides there; its blood
    # divides by volume. Parts that drain to the same point pour together.
    if memo is not None:
        dest = memo[6]
    else:
        dest = _drain(geo, lookup, unique, drain_stop, drain_stop if finite else None)
        if container and not local and not getattr(lookup, 'reference', True):
            engine.__dict__['_fluid_settle_memo'] = (drain_key, lookup.found, geo.key, unique, comp_of_cell, count, dest)
    # Cells draining to a wet cell of their own component are one pool: they pour together from
    # the lowest such destination. Only drainage that leaves the component divides it.
    at = np.minimum(np.searchsorted(unique, dest), len(unique) - 1)
    inside = (unique[at] == dest) & (comp_of_cell[at] == comp_of_cell)
    if local:
        ranked = np.lexsort((dest, geo.heights(dest), comp_of_cell))
        first = np.concatenate([[True], comp_of_cell[ranked][1:] != comp_of_cell[ranked][:-1]])
        lowest = np.empty(count, dtype=np.int64)
        lowest[comp_of_cell[ranked[first]]] = dest[ranked[first]]
        dest = lowest[comp_of_cell]
    elif inside.any():
        rows = np.flatnonzero(inside)
        dz = lookup.key_heights(dest[rows]) if container else geo.heights(dest[rows])
        order = rows[np.lexsort((dest[rows], dz, comp_of_cell[rows]))]
        first = np.concatenate([[True], comp_of_cell[order][1:] != comp_of_cell[order][:-1]])
        lowest = np.full(count, -1, dtype=np.int64)
        lowest[comp_of_cell[order[first]]] = dest[order[first]]
        dest = np.where(inside, lowest[comp_of_cell], dest)
    part_keys, part_of_cell = np.unique(comp_of_cell.astype(np.int64) * (1 << 32) + np.searchsorted(np.unique(dest), dest),
                                        return_inverse=True)
    n_parts = len(part_keys)
    part_comp = np.zeros(n_parts, dtype=np.int64); part_comp[part_of_cell] = comp_of_cell
    part_seed = np.zeros(n_parts, dtype=np.int64); part_seed[part_of_cell] = dest
    part_volume = np.zeros(n_parts, dtype=np.int64); np.add.at(part_volume, part_of_cell, per_cell)
    part_first = np.full(n_parts, np.iinfo(np.int64).max, dtype=np.int64); np.minimum.at(part_first, part_of_cell, unique)
    part_blood = [0] * n_parts
    for c in range(count):
        rows = np.flatnonzero(part_comp == c)
        if len(rows) == 1:
            part_blood[int(rows[0])] = comp_blood[c]
        else:
            for r, share in zip(rows.tolist(), _split(comp_blood[c], part_volume[rows].tolist(), part_first[rows].tolist())):
                part_blood[r] = share
    part_pair = np.zeros(n_parts * n_origin, dtype=np.int64)
    np.add.at(part_pair, part_of_cell[inverse] * n_origin + origin, quanta)
    comp_of_cell, count, comp_volume, comp_blood = part_of_cell, n_parts, part_volume, part_blood
    pair_q = part_pair.reshape(n_parts, n_origin)
    if local:
        # The transient law mixes bodies only after their occupied faces meet.
        groups = sorted((seed, [part]) for part, seed in enumerate(part_seed.tolist()))
    else:
        gathered = {}
        for part, seed in enumerate(part_seed.tolist()):
            gathered.setdefault(seed, []).append(part)
        groups = sorted(gathered.items())
    # Groups merge while one body's equilibrium reaches another's liquid or equilibrium.
    while True:
        solutions = []
        floods = []
        finite_sinks, finite_closed, reserved_space = {}, set(), {}
        for g, (seed, members) in enumerate(groups):
            volume = int(comp_volume[members].sum())
            if finite and (not exterior[seed] or drain_stop[seed]):
                solution, flood, sinks, closed = _finite_equilibrium(
                    engine, geo, lookup, seed, volume, exterior, drain_stop, law, reserved_space)
                solutions.append(solution)
                floods.append(flood)
                if sinks:
                    finite_sinks[g] = sinks
                if closed:
                    finite_closed.add(g)
                continue
            if geo.on_border([seed])[0] or (exterior is not None and exterior[seed]):
                # The liquid runs off the grid border (off the head): it all leaves the field.
                solutions.append((np.zeros(0, np.int64), np.zeros(0, np.int64), volume, None, None))
                floods.append(None)
                continue
            need = volume
            while True:
                flood = _flood_for(engine, geo, lookup, seed, need, capacity_q, local, exterior, container)
                if container:
                    from .surgical_fluid_container import solve as solve_container
                    solution = solve_container(flood, volume, geo, lookup, capacity_q)
                else:
                    solution = solve(flood, volume, geo, capacity_q)
                if solution is not None:
                    break
                need = max(need * 2, flood.needs * 2 + capacity_q * 64)
            solutions.append(solution)
            floods.append(flood)
        merged = None if local else _merge(groups, solutions, comp_of_cell, unique, count)
        if merged is None:
            break
        groups = merged
    group_of_comp = np.zeros(count, dtype=np.int64)
    for g, (_, members) in enumerate(groups):
        group_of_comp[members] = g
    # Blood noted this tick, per group: each origin's inflow goes with the bulk of that origin's liquid.
    group_blood_in = [0] * len(groups)
    for o in np.flatnonzero(np.asarray(blood_inflow)).tolist():
        if pair_q[:, o].any():
            group_blood_in[int(group_of_comp[int(np.argmax(pair_q[:, o]))])] += int(blood_inflow[o])
    # Where blood entered each group this tick (the deposit cells; renderers draw fresh blood there).
    group_inflow_cells = [[] for _ in groups]
    if len(blood_cells):
        at = np.minimum(np.searchsorted(unique, blood_cells), len(unique) - 1)
        hit = unique[at] == blood_cells
        for c, g in zip(blood_cells[hit].tolist(), group_of_comp[comp_of_cell[at[hit]]].tolist()):
            group_inflow_cells[g].append(c)
    if local_blood is not None:
        group_blood_in = [sum(local_blood.get(c, 0) for c in group) for group in group_inflow_cells]
    # Dynamics toward each group's equilibrium.
    alpha = -math.expm1(-dt / law['settlingTimeSeconds'])
    if local:
        face_seconds = geo.max_axis_mm / law['transportSpeedMmPerSecond']
        elapsed = law['transportTimeCarrySeconds'] + dt
        passes = math.floor(elapsed / face_seconds + 1e-10)
        law['transportTimeCarrySeconds'] = max(0., elapsed - passes * face_seconds)
        face_alpha = -math.expm1(-face_seconds / law['settlingTimeSeconds'])
    cell_group = group_of_comp[comp_of_cell]
    out_cells, out_q, candidates = [], [], []
    spilled_total = spilled_blood_total = 0
    reserved = set(unique.tolist()) if local else None
    for g, ((seed, members), (t_cells, t_q, spill, level, sub_level)) in enumerate(zip(groups, solutions)):
        mine = cell_group == g
        c_cells = unique[mine]; c_q = per_cell[mine]
        if local:
            own = set(c_cells.tolist())
            moved_cells, moved_q, spilled = transient.settle(geo, lookup, floods[g], exterior, c_cells, c_q, t_cells,
                                                             t_q, spill, capacity_q, passes, face_alpha, reserved - own,
                                                             EPS, DESCENT_LIMIT)
            all_cells = np.union1d(moved_cells, t_cells)
            new = np.zeros(len(all_cells), dtype=np.int64)
            new[np.searchsorted(all_cells, moved_cells)] = moved_q
            tgt = np.zeros(len(all_cells), dtype=np.int64)
            tgt[np.searchsorted(all_cells, t_cells)] = t_q
            reserved.update(moved_cells.tolist())
        else:
            all_cells = np.union1d(c_cells, t_cells)
            cur = np.zeros(len(all_cells), dtype=np.int64)
            cur[np.searchsorted(all_cells, c_cells)] = c_q
            tgt = np.zeros(len(all_cells), dtype=np.int64)
            tgt[np.searchsorted(all_cells, t_cells)] = t_q
            diff = cur - tgt
            # Revision 4: each cell's own capacity (the open fraction of the cell).
            caps = lookup.capacities(all_cells) if container else capacity_q
            # ceil: any surplus moves by at least one quantum, so no stranded film remains.
            if finite and drain_stop[seed]:
                # A direct deposit into unknown space is only a transfer, with zero visible capacity.
                caps = np.where(drain_stop[all_cells], 0, caps)
            give = np.where(diff > 0, np.maximum(np.ceil(alpha * diff).astype(np.int64), cur - caps), 0)
            give = np.minimum(np.maximum(give, 0), np.maximum(diff, 0))
            pool = int(give.sum())
            deficit = np.maximum(-diff, 0)
            new = cur - give
            spilled = 0
            if pool:
                receivers = np.flatnonzero(deficit)
                sinks = finite_sinks.get(g, ())
                if sinks:
                    pocket_caps = [q for _, q in sinks]
                    other = int(spill) - sum(pocket_caps)
                    weights = deficit[receivers].tolist() + pocket_caps + [other]
                    keys = all_cells[receivers].tolist() + list(range(-len(sinks) - 1, 0))
                    shares = _split(pool, weights, keys)
                    new[receivers] += np.asarray(shares[:len(receivers)], dtype=np.int64)
                    for (name, _), taken in zip(sinks, shares[len(receivers):-1]):
                        if taken:
                            fills = law['unknownSpaceFillQ']
                            fills[name] = fills.get(name, 0) + taken
                            law['ledgerV4']['out']['unknownSpaceQ'] += taken
                    spilled = sum(shares[len(receivers):])
                    closed_spill = shares[-1]
                else:
                    shares = _split(pool, deficit[receivers].tolist() + [int(spill)], all_cells[receivers].tolist() + [-1])
                    new[receivers] += np.asarray(shares[:-1], dtype=np.int64)
                    closed_spill = spilled = shares[-1]
        if bounded and not finite and spilled:
            where = int(seed) if floods[g] is None else getattr(floods[g], 'outlet', None)
            if where is not None and drain_stop[where]:
                law['ledgerV4']['out']['unknownSpaceQ'] += int(spilled)
        volume = int(comp_volume[members].sum())
        blood = sum(comp_blood[m] for m in members)
        spilled_blood = _ceil_div(spilled * blood, volume) if volume else 0
        volume -= spilled; blood -= spilled_blood
        spilled_total += spilled; spilled_blood_total += spilled_blood
        if container and spilled:
            closed = g in finite_closed if finite else floods[g] is not None and floods[g].end == 'closed'
            if closed:
                # A sealed region's capacity overflow is a numerical clamp, separated from physical outflow.
                clamp = closed_spill if finite else spilled
                if clamp:
                    law['closedOverflowQ'] = law.get('closedOverflowQ', 0) + int(clamp)
        keep = new > 0
        cap_all = lookup.capacities(all_cells) if container else capacity_q
        if int(new.sum()) != volume or (new > cap_all).any() or (new < 0).any():
            raise RuntimeError('FLUID_LAW_INVARIANT')
        out_cells.append(all_cells[keep]); out_q.append(new[keep])
        if volume <= 0:
            continue
        wet = all_cells[keep]
        frac = new[keep] / (cap_all[keep] if container else capacity_q)
        partial = (frac >= .01) & (frac <= .99)       # the surface layer, without films of fresh deposits
        surface = (geo.heights(wet[partial]) + (frac[partial] - .5) * geo.thickness) if partial.any() else np.zeros(0)
        candidates.append((volume, pair_q[members].sum(axis=0)[:len(bodies)], {
            'cells': wet.tolist(), 'volumeQ': volume, 'bloodQ': blood, 'seedCell': int(seed),
            'levelMm': None if level is None or not math.isfinite(level) else float(level),
            'subLevelMm': None if sub_level is None else float(sub_level),
            'surfaceSpreadMm': float(surface.max() - surface.min()) if len(surface) else 0.,
            'spilledQ': int(spilled), 'equilibriumGapQ': int(np.abs(new - tgt).sum() // 2),
            'bloodInflowMm3PerSecond': group_blood_in[g] / SCALE / dt if dt else 0.,
            'bloodInflowCells': group_inflow_cells[g]}))
    # Body identity: the old body that contributed most of a group's liquid keeps its id.
    claimed, records = set(), []
    for volume, contrib, record in sorted(candidates, key=lambda row: (-row[0], row[2]['seedCell'])):
        ranked = sorted((i for i in range(len(contrib)) if contrib[i] > 0), key=lambda i: (-int(contrib[i]), bodies[i]['id']))
        identity = next((bodies[i]['id'] for i in ranked if bodies[i]['id'] not in claimed), None)
        if identity is None:
            identity = law['nextBodyId']; law['nextBodyId'] += 1
        claimed.add(identity)
        records.append({'id': identity, **record})
    records.sort(key=lambda r: r['id'])
    new_cells = np.concatenate(out_cells)
    new_q = np.concatenate(out_q)
    order = np.argsort(new_cells, kind='stable')
    new_cells, new_q = new_cells[order], new_q[order]
    if len(new_cells) > 1 and (new_cells[1:] == new_cells[:-1]).any():
        raise RuntimeError('FLUID_LAW_BODIES_OVERLAP')
    return new_cells, new_q, records, spilled_total, spilled_blood_total


def _merge(groups, solutions, comp_of_cell, unique, count):
    """Groups merged when one equilibrium reaches another group's liquid or equilibrium; None if stable.

    The group whose equilibrium reached the other's liquid pours the union (its
    spill fills the other's basin on top of the liquid already there); groups
    whose equilibria overlap pour from the first group's seed.
    """
    group_of_comp = np.zeros(count, dtype=np.int64)
    for g, (_, members) in enumerate(groups):
        group_of_comp[members] = g
    cell_group = group_of_comp[comp_of_cell]
    parent = list(range(len(groups)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    changed = False
    for g, solution in enumerate(solutions):
        hit = _lookup(unique, cell_group, solution[0])
        for h in np.unique(hit[hit >= 0]).tolist():
            if find(h) != find(g):
                a, b = find(g), find(h)
                parent[b] = a
                changed = True
    targets = [solution[0] for solution in solutions]
    if len(targets) > 1:
        cells = np.concatenate(targets)
        owner = np.repeat(np.arange(len(targets)), [len(t) for t in targets])
        order = np.lexsort((owner, cells))
        cells, owner = cells[order], owner[order]
        same = np.flatnonzero(cells[1:] == cells[:-1])
        for x in same.tolist():
            a, b = find(int(owner[x])), find(int(owner[x + 1]))
            if a != b:
                parent[b] = a
                changed = True
    if not changed:
        return None
    merged = {}
    for g in range(len(groups)):
        merged.setdefault(find(g), []).append(g)
    return [(groups[root][0], sorted(m for g in members for m in groups[g][1])) for root, members in sorted(merged.items())]


# ---------------------------------------------------------------------------
# Readers


def body_share_by_cell(engine):
    """Blood share of the body holding each wet cell: (sorted cells, shares) or None without the law."""
    law = engine.state.get(FIELD)
    if law is None:
        return None
    cells, shares = [], []
    for body in law['bodies']:
        share = body['bloodQ'] / body['volumeQ'] if body['volumeQ'] else 0.
        cells.extend(body['cells']); shares.extend([share] * len(body['cells']))
    cells = np.asarray(cells, dtype=np.int64)
    shares = np.asarray(shares, dtype=float)
    order = np.argsort(cells, kind='stable')
    return cells[order], shares[order]


def share_of_cells(engine, cells):
    """Per-cell blood share for ``cells`` (0 where no body holds the cell), or None without the law."""
    table = body_share_by_cell(engine)
    if table is None:
        return None
    sorted_cells, shares = table
    cells = np.asarray(cells, dtype=np.int64)
    if not len(sorted_cells) or not len(cells):
        return np.zeros(len(cells))
    at = np.minimum(np.searchsorted(sorted_cells, cells), len(sorted_cells) - 1)
    return np.where(sorted_cells[at] == cells, shares[at], 0.)


def view(engine):
    """``fluidBodiesV2``: per-body records for drawing (simulator state; see the module docstring)."""
    law = engine.state.get(FIELD)
    if law is None:
        return {}
    geo = geometry(engine)
    capacity_q = law['capacityQ']
    bodies = []
    occupancy = engine.occupancy()
    fluid = engine.state['fluid']
    from .surgical_occupancy import values_many
    X, Y, Z = geo.shape
    offsets = np.array([-Y * Z, Y * Z, -Z, Z, -1, 1], dtype=np.int64)
    for body in law['bodies']:
        cells = np.asarray(body['cells'], dtype=np.int64)
        fill = np.asarray([fluid.get(str(c), 0.) for c in cells.tolist()]) * SCALE / capacity_q
        surface = cells[(fill > 0.) & (fill < 1.)]
        contact = []
        if len(surface):
            i = surface // (Y * Z); j = surface // Z % Y; k = surface % Z
            inside = np.column_stack([i > 0, i < X - 1, j > 0, j < Y - 1, k > 0, k < Z - 1])
            around = np.where(inside, surface[:, None] + offsets, surface[:, None])
            solid = (np.asarray(values_many(occupancy, around.ravel())).reshape(around.shape) != 0) & inside
            contact = surface[solid.any(axis=1)].tolist()
        body = {**body, 'contactLineCells': contact}
        bodies.append({'id': body['id'], 'cells': body['cells'][:], 'volumeMm3': body['volumeQ'] / SCALE,
                       'bloodShare': body['bloodQ'] / body['volumeQ'] if body['volumeQ'] else 0.,
                       # A body adopted at the declaration has no level or flow record until the
                       # first world tick solves it; the view then reports them as not yet known.
                       'levelMm': body.get('levelMm'), 'subLevelMm': body.get('subLevelMm'),
                       'surfaceSpreadMm': body.get('surfaceSpreadMm'), 'seedCell': body.get('seedCell'),
                       'bloodInflowMm3PerSecond': body.get('bloodInflowMm3PerSecond', 0.),
                       'bloodInflowCells': list(body.get('bloodInflowCells', ())),
                       'contactLineCells': body['contactLineCells'],
                       'settled': ('equilibriumGapQ' in body
                                   and body['equilibriumGapQ'] * 1000 <= body['volumeQ'])})
    ledger = law['ledger']
    result = {'fluidBodiesV2': {
        'revision': REVISION, 'frame': 'physical-RAS-mm', 'upRasUnit': geo.up.tolist(),
        'levelMeaning': 'free-surface height along upRasUnit (mm, up . x in physical RAS) of the body\'s '
                        'equilibrium; cells of the body hold quanta/capacity of a voxel, the surface layer partly',
        'cellCapacityMm3': capacity_q / SCALE, 'cellVerticalExtentMm': geo.thickness,
        'bodies': bodies,
        'spilledMm3': ledger['spilledQ'] / SCALE,
        'audience': 'simulator state (display and teaching); blood share is a modelled mixture, not a measurement',
        'notModelled': descriptor(engine)['notModelled']}}
    if law.get('containerRevision') == CONTAINER_REVISION:
        from . import surgical_fluid_container as container
        from . import surgical_removal_field as rf
        record = result['fluidBodiesV2']
        field = rf.state(engine)
        n = field['declaration']['subSamplesPerAxis'] if field is not None else 1
        lookup = container.ContainerLookup(engine, occupancy, object_cells(engine), geo, capacity_q)
        record.update(containerRevision=CONTAINER_REVISION, subSamplesPerAxis=n,
                      levelMeaning=record['levelMeaning'] + '; revision 4: a cell holds its open (non-material) '
                      'sub-samples only (body.container), filled from its lowest open sub-sample')
        for out, body in zip(record['bodies'], law['bodies']):
            out['container'] = container.export_body(lookup, geo, body, capacity_q, n)
        record['ledgerV4'] = ledger_v4(engine)
        if finite_boundary(engine.state):
            record['boundaryRevision'] = FINITE_BOUNDARY_REVISION
            record['spilledMm3'] = record['ledgerV4']['outMm3']['spilledQ']
    return result
