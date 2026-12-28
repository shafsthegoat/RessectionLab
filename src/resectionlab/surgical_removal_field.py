"""Opt-in sub-cell removal and contact field for the selective CUSA (``removalFieldV1``).

What it answers: where the ultrasonic aspirator has actually taken tissue, at a
resolution finer than the 1 mm source cells, so that the cavity wall, the tip
contact and the removed-volume ledgers come from the same geometry.

* Source cells stay the identity carriers (labels, tract and vessel
  memberships, provenance). Each source cell the tip has partly taken keeps an
  exact integer bitmask of its remaining sub-samples (``n`` per axis, ``n**3``
  per cell). Untouched cells are absent from the field and count as full.
* A cell enters the legacy ``removed`` list exactly when its last sub-sample
  goes, so occupancy, injury, bleeding, fluid, assessment and display keep
  their whole-cell consumers. Fractional removal is reported additively.
* Removal law: per substep the tip sphere (the V4 ``TIP_RADIUS_MM``) swept from
  its previous to its current position, grown by the declared fragmentation
  margin, takes eligible sub-samples nearest the swept axis first. The capacity
  is the V4 capacity of that substep; a sub-sample of tissue kind ``k`` costs
  ``(voxel / n**3) / relativeRate[k]`` of it, the V4 whole-cell law at
  sub-sample granularity. Capacity left over that cannot pay for the next
  sub-sample is carried exactly to the next substep.
* Selectivity is V4's: only V4-fragmentable kinds are carved, by the owning
  cell's kind. Vessel walls and membranes keep V4's dwell dose and whole-cell
  failure, and the other materials are untouched by the field.
* Contact under this model filters the raster contacts: a partly taken cell
  touches a capsule only when one of its remaining sub-cubes lies within the
  capsule radius. Untouched cells keep their whole cell box (the raster test).
  The CUSA tip uses this test directly; the engine applies the same test
  (``refine_contacts``) to every capsule of ``touched``/``touched_many`` while
  the field is enabled (``surgical_engine``), so every instrument body, the
  CUSA shaft and placed objects see a partly taken cell only where tissue
  remains. Consumers that read occupancy or the ``removed`` list directly
  (rather than capsule contact) still see the whole cell until it is emptied.

The raster geometry uses elementwise IEEE arithmetic in a fixed order.
Tissue mechanics cut-boundary revision 1 optionally transports retained
sub-cubes by source owner. Capsule contact tests their tetrahedral support
near the edited cut. CUSA tests the mapped centres from its first cut in
the V3 domain. Allocation remains exact rational arithmetic. The field lives
under ``state['cusaV4']['removalFieldV1']``.
"""
from __future__ import annotations

import bisect
import copy
from contextlib import contextmanager
from contextvars import ContextVar
from fractions import Fraction
from functools import lru_cache
import math

import numpy as np

from . import reference_paths
from .surgical_material_native import FIELD_KERNELS, FIELD_REFERENCE, MaterialField, _FieldRows
from .surgical_occupancy import values_many

PROPERTY = 'removalFieldV1'
SCHEMA = 'resectionlab.removal-field.v1'
STATE_SCHEMA = 'resectionlab.removal-field-state.v1'
REVISION = 1
ASSUMED = 'assumed-research'
WORD_BITS = 32
SUBSAMPLE_CHOICES = (2, 4, 8)
BIT_ORDER = ('sub-sample k = (a*n + b)*n + c for offsets a, b, c along voxel axes i, j, k; '
             'bit k is bit k % 32 of word k // 32 (least significant first); a set bit is remaining tissue')

# (value, provenance); the declaration may override values only.
PARAMETERS = {
    # Numerical resolution, chosen from the analytic convergence table in
    # docs/cusa-contact-model.md (volume and wall error against cost).
    'subSamplesPerAxis': (4, 'numerical-convergence'),
    # Depth beyond the 1.5 mm tip sphere that one fragmentation reaches.
    # Ultrasonic tips fragment tissue drawn against the tip face; the depth is
    # not measured here. Must exceed half a sub-cube diagonal so the tissue the
    # tip touches is always within reach. The reach applies per substep, so it
    # also caps the advance into solid tissue at about (margin - half a
    # sub-cube) per 0.1 s substep; 0.5 mm keeps that cap (3.75 mm/s) above the
    # capacity-limited advance into tumour core (40 mm3/s / (pi 2^2 mm2) =
    # 3.2 mm/s), so the V4 rate, not the substep geometry, limits debulking.
    'fragmentationMarginMm': (.5, ASSUMED),
}
LIMITS = (
    'The source segmentation is still 1 mm cells: untouched tissue keeps its cell-box surface and raster contact.',
    'The fragmentation margin is an assumed research value; no device or tissue measurement sets it.',
    'Only the selective CUSA carves sub-samples; other instruments, suction, injury and spared-structure '
    'failure still remove whole cells. Every capsule contact (touched/touched_many: instrument bodies and '
    'shafts, placed objects) sees a partly taken cell only through its remaining sub-cubes; consumers that '
    'read occupancy or the removed list directly see it as occupying its whole cell until it is emptied.',
    'Fluid, debris, ooze and bleeding consumers see a cell only when it is emptied; carved space inside a '
    'partly taken cell holds no fluid.',
    'A partly taken cell moves rigidly with its raster cell under brain shift, holds and local deformation.',
    'Spatial cells shared by several source cells carve each owner at the same location.',
)

_frames = {}
_tract_tables = {}
# RESECTIONLAB_REFERENCE_PATHS name: recompute the edited cut-owner patch on every query.
PATCH_MEMO = 'cut-owner-patch-memo'


REVISION_2 = 2
# pia-clipped-v3: the v2 carve front with collision against the drawn zero set (defined with cusaTipRevision 3).
MATERIAL_BOUNDARIES = (None, 'pia-clipped-v1', 'pia-clipped-v2', 'pia-clipped-v3')
# Revision 2 (opt-in): the flat-faced CUSA tip law (surgical_cusa_flat_tip) and,
# optionally, the pia-clipped material boundary (surgical_material_boundary).
# (value, provenance); the declaration may override values only.
PARAMETERS_2 = {
    'subSamplesPerAxis': (4, 'numerical-convergence'),
    # Kept for the display contract; revision 2 has no numerical reach margin.
    'fragmentationMarginMm': (0., 'none: removal needs material within the tip stand-off zone'),
    'cusaTipRevision': (2, 'declared law version'),
    'materialBoundary': (None, 'declared law version'),
    # Published 36 kHz neurosurgical microtips: 1.14 and 1.57 mm inner diameter,
    # another at 1.9 mm (FDA GUDID device records). 1.57 mm is the middle one.
    'tipInnerDiameterMm': (1.57, 'sourced: published microtip inner diameters 1.14-1.9 mm (FDA GUDID)'),
    # The catalogue profile cusa_flat_tip fixes the outer diameter; no outer
    # diameter is taken from a device record.
    'tipOuterDiameterMm': (2., ASSUMED),
    # Up to 0.355 mm tip stroke at 23 kHz (Integra CUSA Excel technical brief);
    # the stand-off is this stroke times the amplitude setting (mapping assumed).
    'tipStrokeMm': (.355, 'sourced: up to 0.355 mm stroke at 23 kHz (Integra CUSA Excel technical brief)'),
    # Depth compliant tissue is drawn into the mouth at full aspiration; scaled
    # linearly by the aspiration setting. Bond and Cimino (1996) describe suction
    # drawing tissue into contact; no depth is measured there.
    'suctionDrawMm': (.5, ASSUMED),
    # Display band around edits exported to the viewer (materialBoundaryV1).
    'bandMm': (2., 'display contract'),
}
# Optional revision 2 fields, never defaulted into a declaration (absent = original law).
OPTIONAL_2 = {
    # The material the opt-in Frazier aperture acquisition tests
    # (surgical_suction_acquisition): 'material-boundary-v1' reads the
    # pia-clipped material the renderer draws instead of raw sub-sample boxes.
    'suctionAcquisitionMaterial': 'declared law version',
    # pia-clipped-v3 only: the label boundary (surgical_label_boundary), material where the registered pia and
    # a constrained surface net of the labels agree, and displaced exposure bodies vacant at rest.
    'labelBoundary': 'declared law version',
}
# cusaTipRevision 2: the solid flat cylinder; 3: the open annular tube (surgical_cusa_flat_tip).
CUSA_TIP_REVISIONS = (2, 3)
SUCTION_ACQUISITION_MATERIALS = ('material-boundary-v1',)
FLAT_TIP_OUTER_DIAMETER_MM = 2.
INNER_DIAMETER_RANGE_MM = (1.14, 1.9)
STROKE_LIMIT_MM = .355
SUCTION_DRAW_LIMIT_MM = .5


def default_declaration(revision=REVISION):
    if revision == REVISION_2:
        return {'schema': SCHEMA, 'revision': REVISION_2,
                **{name: value for name, (value, _) in PARAMETERS_2.items()},
                'provenance': {'kind': ASSUMED, 'description':
                               'Sub-cell removal with the flat-faced CUSA tip law; stroke and tip bore sourced, '
                               'outer diameter, amplitude mapping and suction draw assumed.'}}
    return {'schema': SCHEMA, 'revision': REVISION,
            **{name: value for name, (value, _) in PARAMETERS.items()},
            'provenance': {'kind': ASSUMED, 'description':
                           'Sub-cell CUSA removal field; resolution numerical, fragmentation margin assumed.'}}


def parameter_sources(revision=REVISION):
    table = PARAMETERS_2 if revision == REVISION_2 else PARAMETERS
    return {name: source for name, (_, source) in table.items()}


def _number(result, name, low, high, *, low_open=False):
    value = result[name]
    if (type(value) not in (int, float) or not math.isfinite(value) or value > high
            or value < low or (low_open and value == low)):
        raise ValueError('INVALID_REMOVAL_FIELD:' + name)
    result[name] = float(value)


def _validate_revision_2(declaration):
    defaults = default_declaration(REVISION_2)
    if (not isinstance(declaration, dict) or set(declaration) - set(defaults) - set(OPTIONAL_2)
            or declaration.get('schema') != SCHEMA or declaration.get('cusaTipRevision') not in CUSA_TIP_REVISIONS):
        raise ValueError('REMOVAL_FIELD_DECLARATION_INVALID: revision 2 requires cusaTipRevision 2 or 3 and known fields')
    result = {**defaults, **copy.deepcopy(declaration)}
    provenance = result['provenance']
    if (not isinstance(provenance, dict) or provenance.get('kind') != ASSUMED
            or not str(provenance.get('description', '')).strip()):
        raise ValueError('EXPLICIT_ASSUMED_RESEARCH_REMOVAL_FIELD_PROVENANCE_REQUIRED')
    n = result['subSamplesPerAxis']
    if type(n) is not int or n not in SUBSAMPLE_CHOICES:
        raise ValueError('INVALID_REMOVAL_FIELD:subSamplesPerAxis')
    if result['materialBoundary'] not in MATERIAL_BOUNDARIES:
        raise ValueError('INVALID_REMOVAL_FIELD:materialBoundary')
    if result['cusaTipRevision'] == 3 and result['materialBoundary'] == 'pia-clipped-v2':
        # The v2 carve front records the signed distance to the solid tool body; the
        # revision 3 tube has an open bore, so that front is not defined for it.
        raise ValueError('INVALID_REMOVAL_FIELD:cusaTipRevision 3 is not defined with pia-clipped-v2')
    if result['materialBoundary'] == 'pia-clipped-v3' and result['cusaTipRevision'] != 3:
        # The v3 front is the swept fragmentation region of the open annular tube.
        raise ValueError('INVALID_REMOVAL_FIELD:pia-clipped-v3 is defined with cusaTipRevision 3')
    if 'suctionAcquisitionMaterial' in result and (
            result['suctionAcquisitionMaterial'] not in SUCTION_ACQUISITION_MATERIALS
            or result['materialBoundary'] not in ('pia-clipped-v1', 'pia-clipped-v3')):
        raise ValueError('INVALID_REMOVAL_FIELD:suctionAcquisitionMaterial requires materialBoundary pia-clipped-v1 or -v3')
    if 'labelBoundary' in result:
        if result['materialBoundary'] != 'pia-clipped-v3':
            raise ValueError('INVALID_REMOVAL_FIELD:labelBoundary requires materialBoundary pia-clipped-v3')
        from . import surgical_label_boundary as label_boundary
        result['labelBoundary'] = label_boundary.validate(result['labelBoundary'])
    _number(result, 'fragmentationMarginMm', 0., 0.)
    _number(result, 'tipOuterDiameterMm', FLAT_TIP_OUTER_DIAMETER_MM, FLAT_TIP_OUTER_DIAMETER_MM)
    _number(result, 'tipInnerDiameterMm', *INNER_DIAMETER_RANGE_MM)
    _number(result, 'tipStrokeMm', 0., STROKE_LIMIT_MM, low_open=True)
    _number(result, 'suctionDrawMm', 0., SUCTION_DRAW_LIMIT_MM)
    _number(result, 'bandMm', 0., 8., low_open=True)
    return result


def validate(declaration, spacing=(1., 1., 1.)):
    """Merge a declaration onto the defaults and check it; returns the merged declaration."""
    if isinstance(declaration, dict) and declaration.get('revision') == REVISION_2:
        return _validate_revision_2(declaration)
    defaults = default_declaration()
    if (not isinstance(declaration, dict) or set(declaration) - set(defaults)
            or declaration.get('schema') != SCHEMA or declaration.get('revision') != REVISION):
        raise ValueError('REMOVAL_FIELD_DECLARATION_INVALID: schema, revision 1 and known fields required')
    result = {**defaults, **copy.deepcopy(declaration)}
    provenance = result['provenance']
    if (not isinstance(provenance, dict) or provenance.get('kind') != ASSUMED
            or not str(provenance.get('description', '')).strip()):
        raise ValueError('EXPLICIT_ASSUMED_RESEARCH_REMOVAL_FIELD_PROVENANCE_REQUIRED')
    n = result['subSamplesPerAxis']
    if type(n) is not int or n not in SUBSAMPLE_CHOICES:
        raise ValueError('INVALID_REMOVAL_FIELD:subSamplesPerAxis')
    margin = result['fragmentationMarginMm']
    if type(margin) not in (int, float) or not math.isfinite(margin):
        raise ValueError('INVALID_REMOVAL_FIELD:fragmentationMarginMm')
    result['fragmentationMarginMm'] = margin = float(margin)
    half_diagonal = .5 * math.sqrt(sum((float(s) / n) ** 2 for s in spacing))
    if not half_diagonal < margin <= 2.:
        raise ValueError('INVALID_REMOVAL_FIELD:fragmentationMarginMm must exceed half a sub-cube diagonal '
                         'and be at most 2 mm')
    return result


def state(engine):
    """The field state, or None when the model is not enabled."""
    cusa = engine.state.get('cusaV4')
    field = cusa.get(PROPERTY) if type(cusa) is dict else None
    if type(field) is not dict or reference_paths.use_reference(FIELD_REFERENCE):
        return field
    if engine.__dict__.get('_material_store_rejected') is field:
        return field
    from .surgical_engine import SurgicalEngine
    if type(engine) is not SurgicalEngine or engine.__dict__.get('_resident') is not None:
        return field
    try:
        result = _adopt_field(field, math.prod(engine.scene.shape))
    except (ValueError, KeyError, TypeError, OverflowError):
        engine.__dict__['_material_store_rejected'] = field
        from .surgical_material_native import note_field_fallback
        note_field_fallback('unsupported-graph')
        return field
    cusa[PROPERTY] = result
    return result


def _adopt_field(field, limit):
    cells, emptied = field['cells'], field['emptied']
    front = field.get('uncutDistance', {})
    if type(cells) is not dict or type(emptied) is not list or type(front) is not dict:
        raise TypeError('expected builtin material containers')
    seen = {id(cells), id(front), id(emptied)}
    if len(seen) != 3:
        raise ValueError('aliased material containers')
    for row in (*cells.values(), *front.values()):
        if type(row) is not list or id(row) in seen:
            raise ValueError('aliased or unsupported material row')
        seen.add(id(row))
    return MaterialField(field, limit)


def state_for_export(state):
    """Substitute exact ordered JSON for the typed material field at an encoding boundary."""
    cusa = state.get('cusaV4')
    exported = cusa_for_export(cusa)
    return state if exported is cusa else {**state, 'cusaV4': exported}


def cusa_for_export(cusa):
    field = cusa.get(PROPERTY) if type(cusa) is dict else None
    return {**cusa, PROPERTY: field.json_view()} if type(field) is MaterialField else cusa


def enabled(engine):
    return state(engine) is not None


def revision(engine):
    """1 or 2 for an enabled field, else None."""
    field = state(engine)
    return None if field is None else field['revision']


def material_boundary(engine):
    """The declared material boundary of a revision 2 field ('pia-clipped-v1', '-v2' or '-v3'), else None."""
    field = state(engine)
    return field['declaration'].get('materialBoundary') if field is not None and field['revision'] == 2 else None


def _new_state(declaration):
    return {'schema': STATE_SCHEMA, 'revision': declaration['revision'], 'declaration': declaration,
            'cells': {}, 'emptied': [], 'removedSubSamples': 0, 'removedByLabel': {}, 'removedByTract': {},
            'reconciledSubSamples': 0, 'reconciledCells': 0, 'carryExact': [0, 1], 'carryMm3': 0.,
            'convertedPendingMm3': 0.}


def _untouched(field):
    return (not field['cells'] and not field['emptied'] and not field['removedSubSamples']
            and not field['reconciledCells'] and field['carryExact'] == [0, 1])


def configure(engine, declaration):
    """Enable the field on an engine (the scene declaration or a future configure action).

    Requires the selective CUSA. Pending whole-cell V4 progress cannot be
    expressed as sub-samples and is moved to the discarded-capacity ledger.
    Returns the event a configure action would record.
    """
    from . import surgical_cusa_v4 as cusa_v4
    if not cusa_v4.enabled(engine):
        raise ValueError('REMOVAL_FIELD_REQUIRES_CUSA_V4')
    if cusa_v4.PROPERTY not in engine.state:
        cusa_v4.initialize(engine)
    merged = validate(declaration, engine.scene.spacing)
    _frame(engine, merged['subSamplesPerAxis'])
    host = engine.state[cusa_v4.PROPERTY]
    upgraded = None
    if PROPERTY in host:
        held = host[PROPERTY]
        if held['declaration'] != merged:
            # A revision 2 declaration may replace a revision 1 field that has
            # not carved anything yet; every other change of law is refused.
            if not (merged['revision'] == REVISION_2 and held['revision'] == REVISION and _untouched(held)):
                raise ValueError('REMOVAL_FIELD_ALREADY_CONFIGURED')
            upgraded = held['declaration']
        else:
            return {'kind': 'removal_field_enabled', 'revision': merged['revision'], 'unchanged': True}
    if merged['revision'] == REVISION_2:
        return _configure_revision_2(engine, host, merged, upgraded)
    field = _new_state(merged)
    pending = math.fsum(host['progressMm3'].values())
    if host['progressMm3']:
        host['discardedCapacityMm3'] += pending
        field['convertedPendingMm3'] = pending
        host['progressMm3'].clear()
        host['progressExact'].clear()
        host['contactSeconds'].clear()
    host[PROPERTY] = field
    state(engine)
    return {'kind': 'removal_field_enabled', 'revision': REVISION,
            'subSamplesPerAxis': merged['subSamplesPerAxis'],
            'fragmentationMarginMm': merged['fragmentationMarginMm'], 'discardedPendingMm3': pending}


def _configure_revision_2(engine, host, merged, upgraded):
    """Revision 2: the flat CUSA tip law and, optionally, the pia-clipped material boundary."""
    if merged['materialBoundary'] is not None:
        from . import surgical_material_boundary as boundary
        boundary.require_supported(engine)
    field = _new_state(merged)
    pending = math.fsum(host['progressMm3'].values())
    if host['progressMm3']:
        host['discardedCapacityMm3'] += pending
        field['convertedPendingMm3'] = pending
        host['progressMm3'].clear()
        host['progressExact'].clear()
        host['contactSeconds'].clear()
    if merged['materialBoundary'] is not None:
        field['materialBoundaryV1'] = boundary.initial_record(engine, merged)
    host[PROPERTY] = field
    state(engine)
    event = {'kind': 'removal_field_enabled', 'revision': REVISION_2, 'subSamplesPerAxis': merged['subSamplesPerAxis'],
             'cusaTipRevision': merged['cusaTipRevision'], 'materialBoundary': merged['materialBoundary'], 'discardedPendingMm3': pending}
    if upgraded is not None:
        event['replacedRevision1'] = True
    return event


def initialize(engine):
    """Called by cusa_v4.initialize: a scene declaration enables the field once."""
    declaration = engine.scene.properties.get(PROPERTY)
    if declaration is None or PROPERTY in engine.state['cusaV4']:
        return
    configure(engine, declaration)


class _Frame:
    """Per-scene constants: grid transform, sub-sample offsets and bit layout."""

    def __init__(self, scene, n):
        affine = np.asarray(scene.affine, dtype=float)
        spacing = np.asarray(scene.spacing, dtype=float)
        linear = affine[:3, :3] / spacing
        if not np.allclose(linear.T @ linear, np.eye(3), atol=1e-9) or not np.allclose(
                np.sqrt(np.sum(affine[:3, :3] ** 2, axis=0)), spacing, rtol=1e-9, atol=0):
            raise ValueError('REMOVAL_FIELD_ORTHOGONAL_GRID_REQUIRED')
        self.n, self.count = n, n ** 3
        self.shape = tuple(int(v) for v in scene.shape)
        self.affine = affine
        self.rest_tetra_det = float(np.linalg.det(affine[:3, :3])) / n ** 3
        self.inverse = [[float(v) for v in row] for row in np.linalg.inv(affine)[:3]]
        self.spacing = [float(v) for v in spacing]
        axis = (np.arange(n, dtype=float) + .5) / n - .5
        offsets = np.stack(np.meshgrid(axis, axis, axis, indexing='ij'), -1).reshape(-1, 3)
        self.offsets = offsets
        self.scaled_offsets = offsets * spacing
        self.half = [s * .5 / n for s in self.spacing]
        self.words = (self.count + WORD_BITS - 1) // WORD_BITS
        full = np.zeros(self.words * WORD_BITS, dtype=bool)
        full[:self.count] = True
        self.full_words = _pack(full, self.words)
        self.strides = np.array([self.shape[1] * self.shape[2], self.shape[2], 1], dtype=np.int64)

    def scaled_point(self, point):
        """A RAS point in voxel coordinates scaled to millimetres along each grid axis."""
        x0, x1, x2 = (float(v) for v in point)
        inv, s = self.inverse, self.spacing
        return tuple(((inv[i][0] * x0 + inv[i][1] * x1) + inv[i][2] * x2 + inv[i][3]) * s[i] for i in range(3))

    def bases(self, spatial):
        """Scaled voxel coordinates of the given flat raster cells, shape (k, 3)."""
        spatial = np.asarray(spatial, dtype=np.int64)
        index = np.stack(np.unravel_index(spatial, self.shape), -1).astype(float)
        return index * np.asarray(self.spacing)

    def samples(self, spatial):
        """Scaled sub-sample centres of the given raster cells, shape (k, n**3, 3)."""
        return self.bases(spatial)[:, None, :] + self.scaled_offsets[None]

    def to_ras(self, scaled):
        """Scaled voxel coordinates back to RAS millimetres (display and analysis only)."""
        voxel = np.asarray(scaled, dtype=float) / np.asarray(self.spacing)
        return voxel @ self.affine[:3, :3].T + self.affine[:3, 3]


def _frame(engine, n):
    key = (engine.scene.identity, n)
    frame = _frames.get(key)
    if frame is None:
        frame = _frames[key] = _Frame(engine.scene, n)
        if len(_frames) > 16:
            _frames.pop(next(iter(_frames)))
    return frame


def _pack(bits, words):
    padded = np.zeros(words * WORD_BITS, dtype=bool)
    padded[:bits.size] = bits
    return [int(v) for v in np.packbits(padded, bitorder='little').view('<u4').tolist()]


def _unpack(words, count):
    raw = np.asarray(words, dtype='<u4').view(np.uint8)
    return np.unpackbits(raw, bitorder='little')[:count].astype(bool)


def _masks(frame, cells, sources):
    """Remaining-sub-sample masks (k, n**3) for source cells; absent cells are full."""
    if type(cells) is _FieldRows and not reference_paths.use_reference(FIELD_KERNELS):
        return cells.store.gather(np.ascontiguousarray(sources, dtype=np.int64), True, False)[0]
    result = np.ones((len(sources), frame.count), dtype=bool)
    for row, source in enumerate(sources):
        words = cells.get(str(source))
        if words is not None:
            result[row] = _unpack(words, frame.count)
    return result


def segment_distance_squared(points, a, b):
    """Squared distance from scaled points (..., 3) to the segment a-b, elementwise in a fixed order."""
    a0, a1, a2 = a
    d0, d1, d2 = b[0] - a0, b[1] - a1, b[2] - a2
    denominator = (d0 * d0 + d1 * d1) + d2 * d2
    x0, x1, x2 = points[..., 0] - a0, points[..., 1] - a1, points[..., 2] - a2
    if denominator > 0.:
        t = np.clip(((x0 * d0 + x1 * d1) + x2 * d2) / denominator, 0., 1.)
        x0, x1, x2 = x0 - t * d0, x1 - t * d1, x2 - t * d2
    return (x0 * x0 + x1 * x1) + x2 * x2


def box_distance_squared(centres, point, half):
    """Squared distance from a scaled point to axis-aligned sub-cubes at scaled centres."""
    q0 = np.maximum(np.abs(centres[..., 0] - point[0]) - half[0], 0.)
    q1 = np.maximum(np.abs(centres[..., 1] - point[1]) - half[1], 0.)
    q2 = np.maximum(np.abs(centres[..., 2] - point[2]) - half[2], 0.)
    return (q0 * q0 + q1 * q1) + q2 * q2


def _pairs(engine, cover):
    """Every (raster cell, source) pair of the current raster in cover order."""
    cover = np.asarray(cover, dtype=np.int64)
    if not cover.size:
        return [], []
    occupancy = engine.occupancy()
    values = values_many(occupancy, cover).tolist()
    spatial, sources = [], []
    for cell, owners in zip(cover.tolist(), _cell_owners(occupancy, cover.tolist(), values)):
        for owner in owners:
            spatial.append(cell)
            sources.append(int(owner))
    return spatial, sources


def _owners(engine, cover):
    """(spatial, source) pairs in cover order, each source once at its first location (carving)."""
    spatial, sources, seen = [], [], set()
    for cell, owner in zip(*_pairs(engine, cover)):
        if owner not in seen:
            seen.add(owner)
            spatial.append(cell)
            sources.append(owner)
    return spatial, sources


def _cell_owners(occupancy, cells, values):
    """Source owners of each raster cell, the same sets ``material_ids`` reports for that cell.

    The scenario-shift occupancy is read through its member map directly; its
    merged ``memberships`` property is rebuilt per occupancy and is not needed.
    """
    from .surgical_brain_shift import ShiftedOccupancy
    if type(occupancy) is ShiftedOccupancy:
        overrides, moved, cleared = occupancy._overrides, occupancy.moved, occupancy.cleared
        members = occupancy._shift.members
        result = []
        for cell, value in zip(cells, values):
            if cell in overrides:
                result.append(tuple(overrides[cell]))
            elif cell in moved:
                result.append((value - 1,))
            elif cell in members:
                result.append(tuple(c for c in members[cell] if c not in cleared))
            else:
                result.append((value - 1,) if value else ())
        return result
    memberships = getattr(occupancy, 'memberships', None) or {}
    return [tuple(memberships[cell]) if cell in memberships else ((value - 1,) if value else ())
            for cell, value in zip(cells, values)]


SPARED_CODE = -2


def _kind_table(engine):
    """Label -> index into cusa_v4.FRAGMENTABLE, SPARED_CODE for V4 spared kinds, else -1 (cached per profile)."""
    from . import surgical_cusa_v4 as cusa_v4
    p = cusa_v4.profile(engine)
    cached = engine.__dict__.get('_removal_field_kinds')
    if cached is not None and cached[0] is p and cached[1] is engine.scene:
        return cached[2]
    size = max([int(r['id']) for r in engine.scene.regions] + [0]) + 1
    table = np.full(size, -1, dtype=np.int64)
    for region in engine.scene.regions:
        kind = cusa_v4._region_kind(p, region)
        if kind in cusa_v4.FRAGMENTABLE:
            table[int(region['id'])] = cusa_v4.FRAGMENTABLE.index(kind)
        elif kind in cusa_v4.SPARED:
            table[int(region['id'])] = SPARED_CODE
    engine.__dict__['_removal_field_kinds'] = (p, engine.scene, table)
    return table


def spared_cells(engine, cells):
    """The V4 spared-kind (vessel, dura, membrane) cells among ``cells``, in their given order."""
    cells = [int(cell) for cell in cells]
    if not cells:
        return []
    codes = _kind_table(engine)[engine.scene.labels.ravel()[np.asarray(cells, dtype=np.int64)]]
    return [cell for cell, code in zip(cells, codes.tolist()) if code == SPARED_CODE]


def _tract_table(engine):
    """(tract id, sorted member cells) for every declared tract, or None without functional mapping."""
    from . import surgical_functional_mapping as mapping
    scene = engine.scene
    if mapping.PROPERTY not in scene.properties:
        return None
    table = _tract_tables.get(scene.identity)
    if table is None:
        rows, _, _ = mapping._membership(scene)
        table = tuple((str(row['id']), np.unique(np.asarray(row['cells'], dtype=np.int64))) for row in rows)
        _tract_tables[scene.identity] = table
        if len(_tract_tables) > 8:
            _tract_tables.pop(next(iter(_tract_tables)))
    return table


class Plan:
    """Eligible sub-samples of one substep, computed before any state changes."""

    def __init__(self, start, end, sources, spatial, kinds, masks, eligible, distance, points=None,
                 raster_protected=()):
        self.start, self.end = start, end
        self.sources, self.spatial, self.kinds = sources, spatial, kinds
        self.masks, self.eligible, self.distance = masks, eligible, distance
        self.points = points
        self.raster_protected = frozenset(raster_protected)

    @property
    def cells(self):
        return {int(c) for c, row in zip(self.sources.tolist(), self.eligible) if row.any()}


def plan(engine, start, end):
    """Sub-samples the swept tip (+ margin) reaches this substep; reads state only."""
    from . import surgical_cusa_v4 as cusa_v4
    field = state(engine)
    declaration = field['declaration']
    frame = _frame(engine, declaration['subSamplesPerAxis'])
    radius = cusa_v4.TIP_RADIUS_MM + declaration['fragmentationMarginMm']
    start = np.asarray(start, dtype=float)
    end = np.asarray(end, dtype=float)
    cover = np.sort(np.asarray(engine.cells(start, end, radius), dtype=np.int64))
    spatial, sources = _owners(engine, cover)
    transport, patch, near = _cut_transport(engine, field, start, end, radius, edited_only=False)
    missing = []
    if len(near):
        # Query the rest owners too. A shifted sub-cube may reach a tip
        # without any of its old raster carriers intersecting the capsule.
        missing = sorted(set(near.tolist()).difference(sources))
        sources.extend(missing)
        spatial.extend(missing)
    labels = engine.scene.labels.ravel()
    table = _kind_table(engine)
    sources = np.asarray(sources, dtype=np.int64)
    spatial = np.asarray(spatial, dtype=np.int64)
    kinds = table[labels[sources]] if sources.size else np.empty(0, dtype=np.int64)
    keep = kinds >= 0
    if 'sourcePialBoundaryV1' in engine.state and np.any(keep):
        # The intact pial surface can establish that a source-cell carrier
        # along this sweep is exterior. After a cut the remaining sub-samples
        # still own carving, including near the pial/cavity join.
        from .surgical_pial_boundary import refine_contacts
        touched = refine_contacts(engine, start, end, radius, sources.tolist(), cover)
        keep &= np.isin(sources, touched)
    sources, spatial, kinds = sources[keep], spatial[keep], kinds[keep]
    a, b = frame.scaled_point(start), frame.scaled_point(end)
    points = frame.samples(spatial)
    distance = segment_distance_squared(points, a, b)
    masks = _masks(frame, field['cells'], sources.tolist())
    raster_protected = []
    if len(patch):
        guard = getattr(engine, '_protected_ids', ())
        if guard:
            guarded = np.isin(sources, list(guard)) & ~np.isin(sources, missing)
            raster_protected = sources[guarded][(masks[guarded] & (distance[guarded] <= radius ** 2)).any(axis=1)]
        sorter = np.argsort(sources)
        inverse = np.asarray(frame.inverse)
        # A new source without an admitted world map cannot carve. A folded
        # carrier cannot carve through either its mapped or rounded geometry.
        distance[np.isin(sources, missing)] = np.inf
        tracked = sources[np.isin(sources, patch)]
        for supported, owners, boxes, bits, invalid in _retained_boxes(
                transport, frame, field, tracked, with_sample_ids=True, with_invalid_ids=True):
            blocked = np.concatenate((supported, invalid))
            distance[sorter[np.searchsorted(sources, blocked, sorter=sorter)]] = np.inf
            rows = sorter[np.searchsorted(sources, owners, sorter=sorter)]
            # The sample centre lies on the common 0–7 diagonal. Its midpoint
            # is part of the same piecewise-linear support used for contact.
            moved = (boxes[:, 0] + boxes[:, 7]) * .5
            distance[rows, bits] = segment_distance_squared(moved, start, end)
            points[rows, bits] = (moved @ inverse[:, :3].T + inverse[:, 3]) * frame.spacing
    eligible = masks & (distance <= radius * radius)
    return Plan(start, end, sources, spatial, kinds, masks, eligible, distance, points if len(patch) else None,
                raster_protected)


def carve(engine, sweep, available, *, unlimited=False):
    """Take eligible sub-samples nearest the swept axis first within ``available`` capacity.

    ``available`` is the substep's exact V4 capacity (a Fraction). Returns
    (emptied cells, spent capacity, unused capacity, summary). ``unlimited``
    (analysis and convergence only) takes every eligible sub-sample at no cost.
    """
    from . import surgical_cusa_v4 as cusa_v4
    field = state(engine)
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    p = cusa_v4.profile(engine)
    carry = Fraction(*field['carryExact'])
    available = Fraction(available) + carry
    rows, columns = np.nonzero(sweep.eligible)
    volume = Fraction.from_float(float(engine.scene.voxel_mm3)) / frame.count
    summary = {'candidateSubSamples': int(rows.size), 'carvedSubSamples': 0, 'budgetLimited': False}
    if not rows.size:
        field['carryExact'], field['carryMm3'] = [0, 1], 0.
        engine.__dict__['_removal_field_last'] = None
        return [], Fraction(0), available, {**summary, 'carvedMm3': 0., 'carvedExact': Fraction(0)}
    order = np.lexsort((columns, sweep.sources[rows], sweep.distance[rows, columns]))
    rows, columns = rows[order], columns[order]
    if unlimited:
        taken, spent, remaining = rows.size, Fraction(0), available
    else:
        kinds = sweep.kinds[rows]
        costs = [volume / Fraction.from_float(float(p['relativeRate'][kind])) for kind in cusa_v4.FRAGMENTABLE]
        boundaries = np.flatnonzero(np.diff(kinds)) + 1
        starts = [0, *boundaries.tolist()]
        ends = [*boundaries.tolist(), int(rows.size)]
        remaining, taken = available, 0
        for first, last in zip(starts, ends):
            cost = costs[int(kinds[first])]
            take = min(last - first, remaining // cost)
            remaining -= take * cost
            taken = first + take
            if take < last - first:
                summary['budgetLimited'] = True
                break
        spent = available - remaining
    front = getattr(sweep, 'front', None)
    if front is not None and taken:
        # pia-clipped-v2: the front plane lies midway between the last taken and
        # the first untaken sub-sample (allocation order); the whole zone when all are taken.
        ordered = sweep.distance[rows, columns]
        reached = front['depth'] if taken == rows.size else .5 * (float(ordered[taken - 1]) + float(ordered[taken]))
    rows, columns = rows[:taken], columns[:taken]
    carved = Fraction(int(taken)) * volume
    if summary['budgetLimited']:
        field['carryExact'], field['carryMm3'] = [remaining.numerator, remaining.denominator], float(remaining)
        unused = Fraction(0)
    else:
        field['carryExact'], field['carryMm3'] = [0, 1], 0.
        unused = remaining
    emptied = []
    labels = engine.scene.labels.ravel()
    per_cell = {}
    if taken:
        engine.__dict__['_material_epoch'] = engine.__dict__.get('_material_epoch', 0) + 1
        masks = sweep.masks
        masks[rows, columns] = False
        sweep.eligible[rows, columns] = False
        touched_rows = np.unique(rows)
        counts = np.bincount(rows, minlength=len(sweep.sources))
        cells = field['cells']
        by_label = field['removedByLabel']
        stored = type(field) is MaterialField and field.write_masks(sweep.sources, masks, touched_rows)
        for row in touched_rows.tolist():
            source = int(sweep.sources[row])
            name = str(source)
            per_cell[source] = int(counts[row])
            label = str(int(labels[source]))
            by_label[label] = by_label.get(label, 0) + int(counts[row])
            if masks[row].any():
                if not stored:
                    cells[name] = _pack(masks[row], frame.words)
            else:
                emptied.append(source)
                if not stored:
                    cells.pop(name, None)
                    bisect.insort(field['emptied'], source)
        field['removedSubSamples'] += int(taken)
        if '_wall_journal' in engine.__dict__:
            from . import surgical_material_boundary as boundary
            boundary._note_wall(engine, per_cell, boundary.MASK)
            boundary._note_wall(engine, emptied, boundary.EMPTIED)
        if front is not None:
            from .surgical_material_boundary import record_front
            record_front(engine, sweep, rows, columns, min(reached, front['depth']))
        tracts = _tract_table(engine)
        if tracts is not None:
            sources = np.asarray(sorted(per_cell), dtype=np.int64)
            amounts = np.asarray([per_cell[c] for c in sorted(per_cell)], dtype=np.int64)
            for tract, members in tracts:
                if not members.size:
                    continue
                index = np.minimum(np.searchsorted(members, sources), members.size - 1)
                hit = members[index] == sources
                if hit.any():
                    field['removedByTract'][tract] = field['removedByTract'].get(tract, 0) + int(amounts[hit].sum())
    points = np.empty((0, 3))
    if taken:
        samples = frame.samples(sweep.spatial[rows]) if sweep.points is None else sweep.points[rows]
        points = samples[np.arange(rows.size), columns]
    engine.__dict__['_removal_field_last'] = {
        'start': sweep.start, 'end': sweep.end, 'frame': frame,
        'points': points,
        'distanceSquared': sweep.distance[rows, columns], 'sources': sweep.sources[rows]}
    summary.update(carvedSubSamples=int(taken), carvedMm3=float(carved), carvedExact=carved,
                   cells=len(per_cell))
    return sorted(emptied), spent, unused, summary


def reconcile(engine, removed):
    """Cells another mechanism removed whole: their remaining sub-samples leave the field."""
    field = state(engine)
    if field is None or not field['cells']:
        return
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    engine.__dict__['_material_epoch'] = engine.__dict__.get('_material_epoch', 0) + 1
    dropped = [name for name in field['cells'] if int(name) in removed]
    for name in dropped:
        field['reconciledSubSamples'] += int(_unpack(field['cells'].pop(name), frame.count).sum())
        field['reconciledCells'] += 1
        # pia-clipped-v2: a cell removed whole keeps no carve front.
        field.get('uncutDistance', {}).pop(name, None)
    if dropped and '_wall_journal' in engine.__dict__:
        from . import surgical_material_boundary as boundary
        boundary._note_wall(engine, dropped, boundary.DROPPED)


def remove_sub_samples(engine, sub_samples):
    """Take a given set of retained sub-samples of given cells (fragment aspiration), exactly.

    ``sub_samples`` maps a source cell (int or str) to its sub-samples to take: a boolean mask of
    ``n**3`` in the field's bit order or the field's packed words. Every requested sub-sample must
    be retained material now (a cell not yet edited holds its initial material: all ``n**3``, or the
    pia-clipped initial mask under a material boundary); otherwise nothing changes and ValueError is
    raised. The ledgers move as under ``carve``: packed masks, ``emptied``, ``removedSubSamples``,
    ``removedByLabel`` and ``removedByTract``. Under a front law (pia-clipped-v2/-v3) the taken
    sub-samples' phi_uncut is set to -127 (the clamp), so the retained bits stay ``phi_uncut > 0``
    and the drawn wall lies between taken and retained sub-samples. No capacity is spent and no
    carry or ``_removal_field_last`` changes. Returns (emptied cells, sorted; summary). As with
    ``carve``, the caller removes the emptied cells from the engine (``engine.state['removed']``).
    """
    field = state(engine)
    if field is None:
        raise ValueError('REMOVAL_FIELD_NOT_CONFIGURED')
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    removed = set(engine.state['removed'])
    sources = sorted({int(cell) for cell in sub_samples})
    requests = []
    for source in sources:
        value = sub_samples[source] if source in sub_samples else sub_samples[str(source)]
        value = np.asarray(value)
        take = value.astype(bool) if value.dtype == bool else _unpack(value.tolist(), frame.count)
        if take.shape != (frame.count,):
            raise ValueError('REMOVAL_FIELD_SUBSAMPLE_MASK_SHAPE')
        requests.append(take)
    if not sources:
        return [], {'removedSubSamples': 0, 'cells': 0}
    if removed.intersection(sources) or set(field['emptied']).intersection(sources):
        raise ValueError('REMOVAL_FIELD_SUBSAMPLE_CELL_REMOVED')
    labels = engine.scene.labels.ravel()
    if any(int(labels[source]) == 0 for source in sources):
        raise ValueError('REMOVAL_FIELD_SUBSAMPLE_NOT_RETAINED')
    present = _masks(frame, field['cells'], sources)
    untouched = [row for row, source in enumerate(sources) if str(source) not in field['cells']]
    if untouched and material_boundary(engine) is not None:
        from .surgical_material_boundary import initial_masks
        present[untouched] = initial_masks(engine, [sources[row] for row in untouched])
    take = np.asarray(requests)
    if np.any(take & ~present):
        raise ValueError('REMOVAL_FIELD_SUBSAMPLE_NOT_RETAINED')
    emptied, per_cell = [], {}
    engine.__dict__['_material_epoch'] = engine.__dict__.get('_material_epoch', 0) + 1
    stored = False
    masks = None
    if type(field) is MaterialField:
        masks = present & ~take
        stored = field.write_masks(sources, masks, np.flatnonzero(take.any(axis=1)))
    for row, source in enumerate(sources):
        count = int(take[row].sum())
        if not count:
            continue
        per_cell[source] = count
        key = str(int(labels[source]))
        field['removedByLabel'][key] = field['removedByLabel'].get(key, 0) + count
        mask = masks[row] if masks is not None else present[row] & ~take[row]
        if mask.any():
            if not stored:
                field['cells'][str(source)] = _pack(mask, frame.words)
        else:
            emptied.append(source)
            if not stored:
                field['cells'].pop(str(source), None)
                bisect.insort(field['emptied'], source)
    total = sum(per_cell.values())
    field['removedSubSamples'] += total
    tracts = _tract_table(engine)
    if tracts is not None and per_cell:
        cells = np.asarray(sorted(per_cell), dtype=np.int64)
        amounts = np.asarray([per_cell[c] for c in sorted(per_cell)], dtype=np.int64)
        for tract, members in tracts:
            if not members.size:
                continue
            index = np.minimum(np.searchsorted(members, cells), members.size - 1)
            hit = members[index] == cells
            if hit.any():
                field['removedByTract'][tract] = field['removedByTract'].get(tract, 0) + int(amounts[hit].sum())
    from . import surgical_material_boundary as boundary
    boundary._note_wall(engine, per_cell, boundary.MASK)
    boundary._note_wall(engine, emptied, boundary.EMPTIED)
    if per_cell and boundary._front_field(field):
        rows = [row for row, source in enumerate(sources) if source in per_cell]
        values = boundary.uncut_values(field, [sources[row] for row in rows], frame.count)
        values[take[rows]] = -127
        stored = field.setdefault(boundary.UNCUT, {})
        # Emptied cells keep their front too: check_front reads them as edited cells with no retained bit.
        if type(field) is MaterialField:
            field.write_front([sources[row] for row in rows], values)
        else:
            for row, source in enumerate(sources[row] for row in rows):
                stored[str(source)] = boundary._uncut_words(values[row])
        boundary._note_wall(engine, per_cell, boundary.UNCUT_ROW)
    return sorted(emptied), {'removedSubSamples': total, 'cells': len(per_cell)}


_SEARCH_STEPS = 48
_GOLDEN = (math.sqrt(5.) - 1.) / 2.

# Vertex order matches the field's ijk bit layout. All retained sub-cubes use
# the same split, so connected faces agree even after a non-affine map.
_CORNERS = np.array([[i, j, k] for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)])
_TETRAHEDRA = np.array([[0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7],
                       [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]])
_TETRA_REST_SIGNS = np.array([-1, 1, 1, -1, -1, 1])
_TETRAHEDRON_FACES = np.array([[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]])


def _source_indices(shape, sources):
    return np.column_stack(np.unravel_index(sources, shape))


def _cut_owner_patch(engine, field, edited_only):
    from . import surgical_tissue_mechanics_v3 as mechanics

    transport = mechanics.cut_transport(engine)
    if transport is None or not len(transport.owner_ids):
        return None, np.empty(0, dtype=np.int64)
    patch = np.asarray(transport.owner_ids)
    if edited_only:
        from scipy.spatial import cKDTree

        shape = engine.scene.shape
        edits = [*map(int, field['cells']), *field['emptied']]
        key = (engine.scene, tuple(edits))
        # The admitted patch is a function of the transport's owner ids and the
        # edited cells alone: reuse it while both are the same (the transport
        # object is replaced, never mutated, when the mechanics state changes).
        memo = engine.__dict__.get('_cut_owner_patch_memo')
        if (memo is not None and memo[0] is transport and memo[1] is transport.owner_ids and memo[2] == key
                and not reference_paths.use_reference(PATCH_MEMO)):
            return transport, memo[3]
        previous = getattr(engine, '_cut_transport_edits', None)
        if previous is None or previous[0] != key:
            previous = engine._cut_transport_edits = key, cKDTree(_source_indices(shape, edits))
        distance, _ = previous[1].query(_source_indices(shape, patch), p=np.inf, distance_upper_bound=1.0000001)
        patch = patch[np.isfinite(distance)]
        patch.flags.writeable = False
        engine.__dict__['_cut_owner_patch_memo'] = (transport, transport.owner_ids, key, patch)
    return transport, patch


def _cut_transport(engine, field, a, b, radius, *, edited_only=True):
    """Admit retained V3 owners. Every capsule checks its own motion-expanded cover."""
    from . import surgical_tissue_mechanics_v3 as mechanics

    if not mechanics.cut_transport_enabled(engine) or (edited_only and not (field['cells'] or field['emptied'])):
        empty = np.empty(0, dtype=np.int64)
        return None, empty, empty
    pin = engine.__dict__.get('_occupancy_pin')
    if (edited_only and pin is not None and pin.state is engine.state
            and not reference_paths.use_reference('cut-owner-patch')):
        # Topology, positions and removed sub-samples are constant until the
        # end of this query scope or its first call to injury admission.
        if pin.edited_cut is None:
            pin.edited_cut = _cut_owner_patch(engine, field, True)
        transport, patch = pin.edited_cut
    else:
        transport, patch = _cut_owner_patch(engine, field, edited_only)
    if not len(patch):
        return transport, patch, patch
    reach = radius + transport.motion_bound_mm + 1e-6
    if not reference_paths.use_reference('cut-transport-reject'):
        # A cell of the capsule's full-cell cover lies within the reach plus its half diagonal (box distance <=
        # reach; ambiguous cells are decided against reach + eps). When no patch cell centre is that close, the
        # intersection is empty and the cover (a new radius each tick, so never cached) is not built.
        grid = engine.grid
        memo = engine.__dict__.get('_cut_patch_centres')
        if memo is None or memo[0] is not patch:
            centres = grid.voxel_to_world(np.column_stack(np.unravel_index(patch, grid.shape)))
            memo = engine.__dict__['_cut_patch_centres'] = (patch, centres)
        from .geometry import point_segment_distances
        if np.all(point_segment_distances(memo[1], a, b) > reach + grid._cell_radius_mm + 1e-3):
            return transport, patch, np.empty(0, dtype=np.int64)
    cover = engine.cells(a, b, reach)
    if (len(cover) > 1 and not reference_paths.use_reference('cut-transport-sorted-cover')
            and bool(np.all(cover[1:] > cover[:-1]))):
        # A capsule cover is strictly increasing: the sorted unique patch cells found in it are the intersection.
        owners = np.unique(patch)
        position = np.minimum(np.searchsorted(cover, owners), len(cover) - 1)
        return transport, patch, owners[cover[position] == owners]
    return transport, patch, np.intersect1d(patch, cover)


def _transport_points(transport, owners, points):
    """Evaluate points grouped by owner, including a separate finite-value proof."""
    count = math.prod(points.shape[1:-1])
    world, support = transport.points_ras(np.repeat(owners, count), points.reshape(-1, 3))
    available = support.reshape(len(owners), count).all(axis=1)
    finite = np.isfinite(world).reshape(len(owners), -1).all(axis=1)
    return world.reshape(points.shape), available, finite


def _tetrahedron_contact(a, b, tetrahedra, radius):
    """Capsule overlap with solid tetrahedra, including entirely interior segments."""
    from .surgical_vessel_surface import _triangle_distances

    root = tetrahedra[:, 0]
    first, second, third = (tetrahedra[:, 1:] - root[:, None]).transpose(1, 0, 2)
    crosses = np.array([np.cross(second, third), np.cross(third, first), np.cross(first, second)])
    determinant = np.einsum('ij,ij->i', first, crosses[0])
    # A degenerate carrier offers no reliable exterior witness.
    touching = np.abs(determinant) <= 1e-15
    safe = np.where(touching, 1., determinant)
    for point in (a, b):
        weights = np.einsum('kij,ij->ki', crosses, point - root) / safe
        touching |= (weights >= -1e-10).all(axis=0) & (weights.sum(axis=0) <= 1. + 1e-10)
    outside = np.flatnonzero(~touching)
    triangles = tetrahedra[outside][:, _TETRAHEDRON_FACES].reshape(-1, 3, 3)
    distances, _ = _triangle_distances(a, b, triangles)
    touching[outside] = (distances.reshape(-1, 4) <= radius).any(axis=1)
    return touching


@lru_cache(maxsize=len(SUBSAMPLE_CHOICES))
def _corner_lattice(n):
    lattice = np.indices((n + 1,) * 3).reshape(3, -1).T / n - .5
    origins = np.indices((n,) * 3).reshape(3, -1).T
    corners = origins[:, None] + (_CORNERS + 1) // 2
    indices = np.ravel_multi_index(corners.transpose(2, 0, 1), (n + 1,) * 3)
    return lattice, indices


def _valid_box_orientation(corners, rest_det):
    """Check the signed volume of every fixed tetrahedron in a retained box."""
    tetrahedra = corners[:, _TETRAHEDRA]
    first, second, third = (tetrahedra[:, :, 1:] - tetrahedra[:, :, :1]).transpose(2, 0, 1, 3)
    signed = np.einsum('...i,...i->...', first, np.cross(second, third))
    return (signed / (rest_det * _TETRA_REST_SIGNS) > 1e-9).all(axis=1)


def _retained_boxes(transport, frame, field, sources, *, with_sample_ids=False, with_invalid_ids=False):
    """Batches of admitted source IDs and oriented boxes, optionally with bit and invalid-owner IDs."""
    lattice, box_corners = _corner_lattice(frame.n)
    # Bound intermediate arrays independently of the shaft length and mask count.
    for start in range(0, len(sources), 24):
        group = sources[start:start + 24]
        source_corners = _source_indices(frame.shape, group)[:, None] + lattice
        mapped, available, finite = _transport_points(transport, group, source_corners)
        supported = available & finite
        keep = _masks(frame, field['cells'], group.tolist()) & supported[:, None]
        owners, boxes = np.nonzero(keep)
        corners = mapped[owners[:, None], box_corners[boxes]]
        invalid = available & ~finite
        invalid[owners[~_valid_box_orientation(corners, frame.rest_tetra_det)]] = True
        supported &= ~invalid
        valid = ~invalid[owners]
        batch = group[supported], group[owners[valid]], corners[valid]
        if with_sample_ids:
            batch = (*batch, boxes[valid])
        yield (*batch, group[invalid]) if with_invalid_ids else batch


_pose_box_scope = ContextVar('surgical_cut_prepared_pose', default=None)
_POSE_COVER_CACHE_SIZE = 4
_POSE_COVER_MAX_BOXES = 4096


@contextmanager
def prepared_pose_query(engine):
    """Reuse transported boxes only within one stock, read-only pose search."""
    from .surgical_world_state import unchanged_world

    with unchanged_world(engine):
        pin = engine.__dict__.get('_occupancy_pin')
        if pin is None or pin.state is not engine.state:
            yield
            return
        token = _pose_box_scope.set((engine, pin, {}))
        try:
            yield
        finally:
            _pose_box_scope.reset(token)


def _pose_boxes(engine):
    scope = _pose_box_scope.get()
    if scope is not None and not reference_paths.use_reference('cusa-prepared-pose'):
        owner, pin, cache = scope
        if owner is engine and pin.state is engine.state and pin is engine.__dict__.get('_occupancy_pin'):
            return cache
    return None


def _transport_box_geometry(transport, frame, field, sources):
    """Pair retained boxes with their query-independent bounding spheres."""
    for supported, owners, corners, invalid in _retained_boxes(
            transport, frame, field, sources, with_invalid_ids=True):
        low, high = corners.min(axis=1), corners.max(axis=1)
        diagonal = np.linalg.norm(high - low, axis=1) * .5
        yield supported, owners, corners, invalid, (low + high) * .5, diagonal


def _transport_contacts(transport, frame, field, sources, a, b, radius, *, prepared=None):
    """Known-contact and successfully mapped source sets, in physical RAS millimeters."""
    result, resolved = set(), set()
    radius_padded = radius + 1e-6
    groups = _transport_box_geometry(transport, frame, field, sources)
    if prepared is not None and sources.size:
        # Retain the original batching and arithmetic for each ordered cover.
        # Transport evaluation on a differently shaped batch can round differently.
        key = id(transport), frame, sources.tobytes()
        cached = prepared.get(key)
        if (cached is None and len(prepared) < _POSE_COVER_CACHE_SIZE
                and len(sources) * frame.count <= _POSE_COVER_MAX_BOXES):
            cached = prepared[key] = transport, tuple(groups)
        if cached is not None and cached[0] is transport:
            groups = cached[1]
    for supported, owners, corners, invalid, centres, diagonal in groups:
        resolved.update(supported.tolist())
        # A failed orientation check provides no exterior witness.
        result.update(invalid.tolist())
        close = segment_distance_squared(centres, a, b) <= (radius_padded + diagonal) ** 2
        candidates, boxes = owners[close], corners[close]
        corners_touch = (segment_distance_squared(boxes, a, b) <= radius_padded ** 2).any(axis=1)
        result.update(candidates[corners_touch].tolist())
        need_faces = np.flatnonzero(~np.isin(candidates, list(result)))
        for start in range(0, len(need_faces), 128):
            subset = need_faces[start:start + 128]
            tetrahedra = boxes[subset][:, _TETRAHEDRA].reshape(-1, 4, 3)
            touched = _tetrahedron_contact(a, b, tetrahedra, radius_padded).reshape(-1, 6).any(axis=1)
            result.update(candidates[subset[touched]].tolist())
    return result, resolved


def segment_box_distance_squared(centres, a, b, half):
    """Squared distance from the segment a-b to sub-cubes at scaled centres (fixed-step golden search).

    The squared distance from a point moving along a segment to a convex box
    is convex in the segment parameter, so a fixed number of golden-section
    steps converges to its minimum; every operation is elementwise.
    """
    if a == b:
        return box_distance_squared(centres, a, half)
    direction = (b[0] - a[0], b[1] - a[1], b[2] - a[2])

    def at(t):
        return box_distance_squared(centres, (a[0] + t * direction[0], a[1] + t * direction[1],
                                              a[2] + t * direction[2]), half)

    low = np.zeros(centres.shape[:-1])
    high = np.ones(centres.shape[:-1])
    for _ in range(_SEARCH_STEPS):
        first = high - _GOLDEN * (high - low)
        second = low + _GOLDEN * (high - low)
        better = at(first) <= at(second)
        high = np.where(better, second, high)
        low = np.where(better, low, first)
    return np.minimum(np.minimum(at(low), at(high)), np.minimum(at(np.zeros_like(low)), at(np.ones_like(low))))


class _Remaining:
    """Remaining sub-cube centres of the partly taken sources found in a cover, grouped by source."""

    def __init__(self, engine, frame, cover):
        partial = state(engine)['cells']
        spatial, sources = _pairs(engine, cover)
        chosen = [(cell, source) for cell, source in zip(spatial, sources) if str(source) in partial]
        self.rows = {}
        if not chosen:
            self.centres = np.empty((0, 3))
            self.owner = np.empty(0, dtype=np.int64)
            return
        masks = np.stack([_unpack(partial[str(source)], frame.count) for _, source in chosen])
        centres = frame.samples([cell for cell, _ in chosen])
        self.centres = centres[masks]
        counts = masks.sum(axis=1)
        self.owner = np.repeat(np.asarray([source for _, source in chosen], dtype=np.int64), counts)
        for source in {source for _, source in chosen}:
            self.rows[source] = True

    def far(self, candidates, distance_squared, limit):
        """Candidates none of whose remaining sub-cubes is within ``limit`` (squared distances given)."""
        near = set(self.owner[distance_squared <= limit].tolist())
        return {cell for cell in candidates if cell in self.rows and cell not in near}


def _raster_contacts(engine, a, b, radius, ids):
    """Drop partly taken cells none of whose remaining sub-cubes lies within ``radius`` of segment a-b.

    ``ids`` are raster contacts of that capsule (cell boxes); untouched cells
    and every other cell pass unchanged, so the field never adds a contact. A
    source drawn in several raster cells is tested at every location in reach;
    a partly taken contact with no raster location in reach keeps its raster
    contact (conservative). This is the CUSA tip test; ``SurgicalEngine.touched``
    and ``touched_many`` apply it to every capsule while the field is enabled.
    """
    field = state(engine)
    partial = field['cells']
    candidates = [int(cell) for cell in ids if str(cell) in partial]
    if not candidates:
        return ids
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    remaining = _Remaining(engine, frame, np.sort(np.asarray(engine.cells(a, b, radius), dtype=np.int64)))
    keep = np.isin(remaining.owner, candidates)
    distance = np.full(remaining.owner.size, np.inf)
    distance[keep] = segment_box_distance_squared(remaining.centres[keep], frame.scaled_point(a),
                                                  frame.scaled_point(b), frame.half)
    dropped = remaining.far(candidates, distance, float(radius) * float(radius))
    if not dropped:
        return ids
    return [cell for cell in ids if int(cell) not in dropped]


def refine_contacts(engine, a, b, radius, ids):
    """Retained-cut contact in the declared frame, with the raster guard as fallback."""
    field = state(engine)
    transport, patch, near = _cut_transport(engine, field, a, b, radius)
    legacy = _raster_contacts(engine, a, b, radius, ids)
    if not len(patch):
        return legacy
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    confirmed, resolved = _transport_contacts(transport, frame, field, near, np.asarray(a, float),
                                               np.asarray(b, float), radius, prepared=_pose_boxes(engine))
    # A retained patch owner outside the expanded rest cover cannot reach the
    # capsule. Never use this to erase an independent protected membership.
    legacy_set = set(legacy)
    replaced = legacy_set.intersection(patch).difference(near).union(resolved)
    protected = legacy_set.intersection(getattr(engine, '_protected_ids', ()))
    replaced_legacy = np.asarray(sorted(legacy_set.intersection(replaced)), dtype=np.int64)
    if replaced_legacy.size:
        for _, tract in _tract_table(engine) or ():
            positions = np.searchsorted(tract, replaced_legacy)
            valid = positions < tract.size
            protected.update(replaced_legacy[valid][tract[positions[valid]] == replaced_legacy[valid]].tolist())
    combined = legacy_set.difference(replaced).union(confirmed, protected)
    return sorted(combined) if combined != legacy_set else legacy


def point_refiner(engine, start, end, radius):
    """``refine_contacts`` for spheres centred on the segment start-end, prepared once.

    Every point the contact search evaluates lies on that segment, so the
    capsule cover holds every raster cell any of those spheres reaches; owners
    and remaining sub-cubes are gathered once (the state is unchanged meanwhile).
    """
    from . import surgical_tissue_mechanics_v3 as mechanics

    field = state(engine)
    if mechanics.cut_transport_enabled(engine):
        # Engine.touched already used the continuous support. A second,
        # stationary raster refinement could reject one of its new contacts.
        return lambda point, ids: ids
    if not field['cells']:
        return lambda point, ids: ids
    partial = field['cells']
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    limit = float(radius) * float(radius)
    prepared = []

    def refine(point, ids):
        if not any(str(cell) in partial for cell in ids):
            return ids
        if not prepared:  # gathered at the first point that touches a partly taken cell
            prepared.append(_Remaining(engine, frame, np.sort(np.asarray(engine.cells(start, end, radius),
                                                                         dtype=np.int64))))
        remaining = prepared[0]
        candidates = [int(cell) for cell in ids if int(cell) in remaining.rows]
        if not candidates:
            return ids
        distance = box_distance_squared(remaining.centres, frame.scaled_point(point), frame.half)
        dropped = remaining.far(candidates, distance, limit)
        return [cell for cell in ids if int(cell) not in dropped] if dropped else ids
    return refine


def partial_contacts(engine, point, ids):
    """The CUSA tip sphere at ``point`` against remaining sub-cubes (see refine_contacts)."""
    from . import surgical_cusa_v4 as cusa_v4
    return refine_contacts(engine, point, point, cusa_v4.TIP_RADIUS_MM, ids)


def sub_volume_mm3(engine):
    field = state(engine)
    return float(engine.scene.voxel_mm3) / field['declaration']['subSamplesPerAxis'] ** 3


def partial_removed_sub_samples(engine):
    """Sub-samples taken from cells that are still partly present."""
    field = state(engine)
    count = field['declaration']['subSamplesPerAxis'] ** 3
    if material_boundary(engine) is not None:
        # The pia-clipped initial mask, not n**3, is a boundary cell's starting material.
        from .surgical_material_boundary import initial_counts
        names = sorted(field['cells'], key=int)
        initial = initial_counts(engine, [int(name) for name in names]).tolist()
        return sum(start - sum(int(w).bit_count() for w in field['cells'][name]) for name, start in zip(names, initial))
    return sum(count - sum(int(w).bit_count() for w in words) for words in field['cells'].values())


def check_conservation(engine):
    """Exact integer conservation of the field ledgers; returns the totals or raises."""
    field = state(engine)
    if material_boundary(engine) is not None:
        from .surgical_material_boundary import check_conservation as check_material
        return check_material(engine)
    count = field['declaration']['subSamplesPerAxis'] ** 3
    partial = partial_removed_sub_samples(engine)
    by_label = sum(field['removedByLabel'].values())
    whole = count * (len(field['emptied']) + field['reconciledCells'])
    if by_label != field['removedSubSamples']:
        raise AssertionError('REMOVAL_FIELD_LABEL_LEDGER_MISMATCH')
    if partial + whole - field['reconciledSubSamples'] != field['removedSubSamples']:
        raise AssertionError('REMOVAL_FIELD_CONSERVATION_VIOLATED')
    if any(not 0 < sum(int(w).bit_count() for w in words) < count for words in field['cells'].values()):
        raise AssertionError('REMOVAL_FIELD_PARTIAL_MASK_INVALID')
    return {'removedSubSamples': field['removedSubSamples'], 'partialRemoved': partial, 'wholeCells': whole}


def metrics(engine):
    field = state(engine)
    unit = sub_volume_mm3(engine)
    names = {str(r['id']): r['name'] for r in engine.scene.regions}
    target = {str(r['id']) for r in engine.scene.regions if r.get('target')}
    tracts = _tract_table(engine)
    return {'removalFieldV1RemovedMm3': field['removedSubSamples'] * unit,
            'removalFieldV1PartialCells': len(field['cells']),
            'removalFieldV1PartialRemovedMm3': partial_removed_sub_samples(engine) * unit,
            'removalFieldV1EmptiedCells': len(field['emptied']),
            'removalFieldV1RemovedByLabelMm3': {names.get(k, k): v * unit for k, v in field['removedByLabel'].items()},
            'removalFieldV1TargetRemovedMm3': sum(v for k, v in field['removedByLabel'].items() if k in target) * unit,
            'removalFieldV1NonTargetRemovedMm3': sum(v for k, v in field['removedByLabel'].items()
                                                     if k not in target) * unit,
            'removalFieldV1RemovedByTractMm3': ({k: v * unit for k, v in field['removedByTract'].items()}
                                                if tracts is not None else 'unknown'),
            'removalFieldV1ReconciledMm3': field['reconciledSubSamples'] * unit,
            'removalFieldV1CarryMm3': field['carryMm3']}


def descriptor(engine):
    field = state(engine)
    if field['revision'] == REVISION_2:
        return {'schema': SCHEMA, 'revision': REVISION_2, 'declaration': copy.deepcopy(field['declaration']),
                'sources': parameter_sources(REVISION_2), 'bitOrder': BIT_ORDER, 'wordBits': WORD_BITS,
                'law': 'flat-faced CUSA tip: V4 capacity per substep; a sub-sample of kind k costs '
                       '(voxel/n^3)/relativeRate[k]; only material in the zone 0 <= z <= stroke*amplitude + '
                       'suctionDraw*aspiration ahead of the face and within the outer radius, nearest the face first',
                'limits': list(LIMITS[2:])}
    return {'schema': SCHEMA, 'revision': REVISION, 'declaration': copy.deepcopy(field['declaration']),
            'sources': parameter_sources(), 'bitOrder': BIT_ORDER, 'wordBits': WORD_BITS,
            'law': 'V4 capacity per substep; a sub-sample of kind k costs (voxel/n^3)/relativeRate[k]; '
                   'nearest the swept tip axis first within tip radius plus fragmentation margin',
            'limits': list(LIMITS)}


def locations(engine, sources):
    """Current raster cell of each source cell (None when it is not in the raster), display only."""
    occupancy = np.asarray(values_many(engine.occupancy(), np.arange(engine.scene.labels.size, dtype=np.int64)))
    present = np.flatnonzero(occupancy)
    owner_to_cell = dict(zip((occupancy[present] - 1).tolist(), present.tolist()))
    for cell, owners in (getattr(engine.occupancy(), 'memberships', None) or {}).items():
        for owner in owners:
            owner_to_cell.setdefault(int(owner), int(cell))
    return {int(s): owner_to_cell.get(int(s)) for s in sources}


def export(engine):
    """Renderer and frozen-bundle form of the sparse field (see docs/cusa-contact-model.md)."""
    field = state(engine)
    declaration = field['declaration']
    frame = _frame(engine, declaration['subSamplesPerAxis'])
    labels = engine.scene.labels.ravel()
    names = sorted(field['cells'], key=int)
    where = locations(engine, [int(n) for n in names])
    return {'schema': SCHEMA + '/export', 'subSamplesPerAxis': declaration['subSamplesPerAxis'],
            'wordBits': WORD_BITS, 'bitOrder': BIT_ORDER, 'affine': frame.affine.tolist(), 'shape': list(frame.shape),
            'subSampleVolumeMm3': sub_volume_mm3(engine),
            'cells': [[int(n), where[int(n)], int(labels[int(n)]), list(field['cells'][n])] for n in names],
            'emptied': list(field['emptied'])}


def _region(engine, frame, margin):
    field = state(engine)
    touched = [int(n) for n in field['cells']] + list(field['emptied'])
    if not touched:
        return None
    index = np.stack(np.unravel_index(np.asarray(touched, dtype=np.int64), frame.shape), -1)
    lo = np.maximum(index.min(0) - margin, 0)
    hi = np.minimum(index.max(0) + margin + 1, frame.shape)
    return lo, hi


def fine_occupancy(engine, lo, hi):
    """Sub-sample occupancy (any labelled material) of raster box [lo, hi) and its owner cells."""
    field = state(engine)
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    box = tuple(int(h - l) for l, h in zip(lo, hi))
    grid = np.stack(np.meshgrid(*[np.arange(l, h) for l, h in zip(lo, hi)], indexing='ij'), -1).reshape(-1, 3)
    flat = np.ravel_multi_index(grid.T, frame.shape)
    occupancy = engine.occupancy()
    owners = np.asarray(values_many(occupancy, flat)).reshape(box)
    solid = owners > 0
    fine = np.repeat(np.repeat(np.repeat(solid, n, 0), n, 1), n, 2)
    partial = field['cells']
    for position in np.argwhere(solid):
        source = int(owners[tuple(position)]) - 1
        words = partial.get(str(source))
        if words is not None:
            block = tuple(slice(int(v) * n, int(v) * n + n) for v in position)
            fine[block] = _unpack(words, frame.count).reshape(n, n, n)
    return fine, owners


def wall_surface(engine, *, region=None, margin=3, smoothing=.6):
    """Cavity wall extracted from the field (signed distance on the sub-sample lattice, marching cubes).

    Returns RAS vertices, faces, the owning source cell and label of each
    vertex (nearest remaining sub-sample), and the signed distance of each
    vertex to the field's own collision surface (the union of remaining
    sub-cubes and untouched cell boxes; positive in the cavity).
    """
    from scipy import ndimage
    from scipy.spatial import cKDTree
    from skimage import measure
    field = state(engine)
    frame = _frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    if region is None:
        region = _region(engine, frame, margin)
        if region is None:
            return None
    lo, hi = (np.asarray(v, dtype=np.int64) for v in region)
    fine, owners = fine_occupancy(engine, lo, hi)
    step = np.asarray(frame.spacing) / n
    inside = ndimage.distance_transform_edt(fine, sampling=step)
    outside = ndimage.distance_transform_edt(~fine, sampling=step)
    half = .5 * float(step.min())
    phi = np.where(fine, half - inside, outside - half)
    if smoothing:
        phi = ndimage.gaussian_filter(phi, smoothing)
    if not (phi.min() < 0 < phi.max()):
        return None
    verts, faces, _, _ = measure.marching_cubes(phi, 0.)
    voxel = lo + (verts + .5) / n - .5
    scaled = voxel * np.asarray(frame.spacing)
    # Collision distance: exact box distance to the nearest sub-cube of the other phase.
    centres_solid = np.argwhere(fine)
    centres_empty = np.argwhere(~fine)
    signed = np.empty(len(verts))
    containing = np.floor(verts + .5).astype(np.int64)
    containing = np.clip(containing, 0, np.asarray(fine.shape) - 1)
    in_solid = fine[tuple(containing.T)]
    for phase, centres, sign in ((False, centres_solid, 1.), (True, centres_empty, -1.)):
        rows = np.flatnonzero(in_solid == phase)
        if not rows.size or not centres.size:
            signed[rows] = np.nan
            continue
        tree = cKDTree(centres * step)
        k = min(16, len(centres))
        _, nearest = tree.query(verts[rows] * step, k=k)
        nearest = nearest.reshape(len(rows), k)
        q = np.maximum(np.abs(verts[rows][:, None, :] - centres[nearest]) - .5, 0.) * step
        signed[rows] = sign * np.sqrt(np.min(np.sum(q * q, axis=2), axis=1))
    tree = cKDTree(centres_solid * step)
    _, nearest = tree.query(verts * step)
    owner_coarse = centres_solid[nearest] // n
    owner = owners[tuple(owner_coarse.T)] - 1
    labels = engine.scene.labels.ravel()
    return {'verticesRas': frame.to_ras(scaled), 'faces': faces.astype(np.int32), 'ownerCell': owner.astype(np.int64),
            'label': labels[owner].astype(np.int32), 'collisionSignedMm': signed, 'region': [lo.tolist(), hi.tolist()]}
