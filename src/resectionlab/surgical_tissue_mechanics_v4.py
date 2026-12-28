"""Tissue mechanics revision 4: a supported, locally admitted, coupled Hex8 patch.

Revision 4 keeps revision 3's element (corotational trilinear Hex8, 2x2x2
deviatoric Gauss integration, mean dilatation, polar rotation lagged one
tick, quasi-static backward Euler at the world period) and changes what the
patch is attached to and how it is admitted:

* Support: no clamped box and no volumetric foundation. Nodes where retained
  tissue crosses a patch face get an isotropic far-field (Robin) spring
  ``k = c * mu * A / r`` (``A`` tributary face area, ``r`` distance from the
  patch centre, ``c`` = ``robinCoefficient``), the Dirichlet-to-Neumann
  stiffness of a 1/r far field. Element faces against bone or dura get a
  normal-only (frictionless sliding) penalty. Components with neither are
  held where they are and reported.
* Gravity once: no body force inside the patch. Gravity is represented only by
  the declared brain-shift scenario map, which the transport composes as in
  revision 3. Patient-specific shift and CSF loss remain UNKNOWN.
* Local admission: a node that would leave the displacement bound, an element
  that would leave the strain or volume bounds, and source cells that would
  cross bone, dura, vessel, membrane or unknown cells stop only the nodes
  involved (held at their last accepted displacement); the rest of the field
  is re-solved. Every stop is reported in ``lastTick['admission']``.
* Re-centring: when the load centroid (hold targets and inserted tool tips)
  leaves the inner half of the patch, the box moves by whole elements and
  element history transfers by a global element id.
* Materials: per tissue class from the case labels (grey, white, tumour) with
  sourced moduli, selectable Poisson ratio and a two-branch Prony series.
* Tip contact: the passive dissector contact uses a Hertz near field added to
  the finite-element far field with the mesh's own surface compliance removed
  (``surgical_passive_contact.project_compliant``).
* Strain consequences: an exposure ledger and the existing injury ledger
  (contusion from compressive/shear strain-time, tearing at held patches).
* Coupling seam: other structures join the same monolithic solve through
  ``surgical_mechanics_coupling``.

The state field stays ``tissueMechanicsV3`` (with ``declaration.revision`` 4) so
that existing readers of the patch (cut transport, removal field, Frazier
contact, suction) keep working.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from threading import Lock

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu

from . import surgical_tissue_mechanics_v3 as v3
from . import surgical_mechanics_coupling as seam

FIELD = v3.FIELD
REVISION = 4
SCHEMA = 'resectionlab.tissue-mechanics.v4'
EXPOSURE_SCHEMA = 'resectionlab.tissue-strain-exposure.v1'
_BARRIERS = v3._BARRIERS
_SLIDING = ('bone', 'dura')
_OPTIONAL = ('cutBoundaryRevision', 'frazierContactRevision', 'passiveContactRevision',
             'poissonRatio', 'modulusScale', 'recentre', 'persistenceRevision', 'fractureRevision',
             'multiPatchRevision', 'tubeContactRevision', 'staticLatticeRevision', 'shiftMembershipRevision',
             'backgroundShiftRevision')
PERSISTENCE_REVISION = 1
MULTI_PATCH_REVISION = 1
FRACTURE_REVISION = 1
# Revision 2 adds fragments, debris, aspiration of free tissue and tears that cut the torn boundary.
FRACTURE_REVISIONS = (1, 2)
_MAX_ADMISSION_ROUNDS = 64

# Every number carries its provenance. "sourced" values cite a measurement;
# "assumed-research" values are engineering choices with the cited range.
_LAW = {
    # Young's modulus by intraoperative indentation (PMC11339078): healthy
    # 866 +/- 279 Pa, glioma 1,038 +/- 732 Pa. Read as the equilibrium modulus.
    'youngsModulusPa': {'grey': 866., 'white': 842., 'tumour': 1038.},
    'poissonRatio': .495,
    # Two Prony branches [shear modulus / equilibrium shear modulus, seconds].
    'prony': [[1., .3], [.5, 20.]],
    'robinCoefficient': 1.5,
    'slidingPenaltyRatio': 100.,
    'modulusScale': 1.,
    'maximumDisplacementMm': 3., 'maximumCorotatedStrain': .3, 'volumeRatioBounds': [.75, 1.25],
    # Bain and Meaney 2000 (J Biomech Eng 122:615) Lagrangian strain thresholds
    # for white-matter injury: morphological 0.21 (range 0.14-0.34),
    # electrophysiological 0.18 (0.13-0.28). Used as assumed-research.
    'tensileTearStrain': .34, 'contusionStrain': .21, 'contusionDoseStrainSeconds': .05,
}
PROVENANCE = {
    'youngsModulusPa.grey': 'sourced: healthy cortex 866 +/- 279 Pa, intraoperative indentation (PMC11339078)',
    'youngsModulusPa.white': ('derived: 866 Pa x 0.35/0.36, the unconditioned white/grey shear ratio of '
                              'Budday et al. 2017 (J Mech Behav Biomed Mater 74:463)'),
    'youngsModulusPa.tumour': 'sourced: glioma 1,038 +/- 732 Pa, intraoperative indentation (PMC11339078)',
    'poissonRatio': 'assumed-research: near-incompressible brain, 0.45-0.499 selectable',
    'prony': ('assumed-research: fast 0.3 s and slow 20 s branches, total relaxation 60 % of the instantaneous '
              'shear modulus; Budday et al. 2017 report pronounced relaxation over seconds to minutes '
              '(time constants not reproduced here)'),
    'robinCoefficient': ('calibrated: k = c mu A / r with c = 1.5, the most size-invariant of c = 0.5-3 for a '
                         'quarter half-space indentation (reaction within 0.7 %, surface displacement at r = 4 mm '
                         'within 4 % of a 24 mm box for 6-18 mm boxes)'),
    'slidingPenaltyRatio': 'assumed-research: frictionless normal support at bone and dura faces',
    'maximumDisplacementMm': 'numerical admission bound', 'maximumCorotatedStrain': 'numerical admission bound',
    'volumeRatioBounds': 'numerical admission bound',
    'tensileTearStrain': ('assumed-research: tearing at a held patch at 0.34, the liberal (upper) morphological '
                          'threshold of Bain and Meaney 2000 (range 0.14-0.34); evaluated on the larger of the '
                          'held elements\' tensile strain and the nominal mouth stress / Young\'s modulus'),
    'contusionStrain': ('assumed-research: Bain and Meaney 2000 morphological optimum 0.21 applied to '
                        'compression and to the maximum shear strain'),
    'contusionDoseStrainSeconds': 'assumed-research: strain-seconds above threshold before contusion',
}


def tissue_class(region):
    if region['material'] == 'tumor':
        return 'tumour'
    return 'white' if 'white' in region['name'].lower() else 'grey'


# --------------------------------------------------------------------------- declaration

def default_declaration(center_ras_mm, *, half_width_mm=6., cells_per_element=1, **optional):
    if set(optional) - set(_OPTIONAL):
        raise TypeError('unknown revision-4 option')
    return {'revision': REVISION, 'centerRasMm': [float(x) for x in center_ras_mm],
            'halfWidthMm': half_width_mm, 'cellsPerElement': cells_per_element,
            **{key: optional[key] for key in _OPTIONAL if key in optional}}


def _validate(engine, payload):
    required = {'revision', 'centerRasMm', 'halfWidthMm', 'cellsPerElement'}
    if (type(payload) is not dict or not required <= set(payload) or set(payload) - required - set(_OPTIONAL)
            or type(payload['revision']) is not int or payload['revision'] != REVISION):
        raise ValueError('INVALID_TISSUE_MECHANICS_DECLARATION')
    if 'cutBoundaryRevision' in payload and (type(payload['cutBoundaryRevision']) is not int
                                             or payload['cutBoundaryRevision'] != v3.CUT_BOUNDARY_REVISION):
        raise ValueError('INVALID_CUT_BOUNDARY_TRANSPORT_REVISION')
    nu = payload.get('poissonRatio', _LAW['poissonRatio'])
    scale = payload.get('modulusScale', 1.)
    if (type(nu) is not float or not .45 <= nu <= .499 or type(scale) not in (int, float)
            or not math.isfinite(scale) or not .25 <= scale <= 4.
            or type(payload.get('recentre', True)) is not bool):
        raise ValueError('INVALID_TISSUE_MECHANICS_MATERIAL')
    if 'staticLatticeRevision' in payload and (type(payload['staticLatticeRevision']) is not int
                                               or payload['staticLatticeRevision'] != STATIC_LATTICE_REVISION):
        raise ValueError('INVALID_TISSUE_STATIC_LATTICE_REVISION')
    if 'persistenceRevision' in payload and (type(payload['persistenceRevision']) is not int
                                             or payload['persistenceRevision'] != PERSISTENCE_REVISION):
        raise ValueError('INVALID_TISSUE_PERSISTENCE_REVISION')
    if 'fractureRevision' in payload and (type(payload['fractureRevision']) is not int
                                          or payload['fractureRevision'] not in FRACTURE_REVISIONS):
        raise ValueError('INVALID_TISSUE_FRACTURE_REVISION')
    if 'multiPatchRevision' in payload:
        if type(payload['multiPatchRevision']) is not int or payload['multiPatchRevision'] != MULTI_PATCH_REVISION:
            raise ValueError('INVALID_TISSUE_MULTI_PATCH_REVISION')
        # The patches exchange only through the dormant store and the face anchor of persistence 1.
        if 'persistenceRevision' not in payload or payload.get('recentre', True) is False:
            raise ValueError('TISSUE_MULTI_PATCH_REQUIRES_PERSISTENCE_AND_RECENTRE')
    if 'tubeContactRevision' in payload:
        from . import surgical_passive_contact as passive
        passive.validate_tube_contact(payload['tubeContactRevision'])
    if 'shiftMembershipRevision' in payload and (
            type(payload['shiftMembershipRevision']) is not int or payload['shiftMembershipRevision'] != 1):
        raise ValueError('INVALID_SHIFT_MEMBERSHIP_REVISION')
    if 'backgroundShiftRevision' in payload:
        from . import surgical_pial_boundary as pial
        from . import surgical_removal_field as removal

        version = payload['backgroundShiftRevision']
        if type(version) is not int or version != v3.BACKGROUND_SHIFT_REVISION:
            raise ValueError('INVALID_BACKGROUND_SHIFT_REVISION')
        if ('cutBoundaryRevision' not in payload or pial.PROPERTY not in engine.state
                or removal.material_boundary(engine) is None):
            raise ValueError('BACKGROUND_SHIFT_REQUIRES_PIA_AND_MATERIAL_TRANSPORT')
    frame_payload = {key: payload[key] for key in required}
    frame_payload['revision'] = v3.REVISION
    return v3._frame(engine, frame_payload)


def _revision3_upgrade(engine):
    """The revision-3 patch a revision-4 declaration may replace, or None.

    Allowed only at rest (the engine already requires both tools withdrawn and
    no holds): revision 3 owns every published ``deformation`` entry and the
    lattice carries no velocity. Its local displacement (posture weight counted
    a second time, Maxwell memory) is dropped; posture stays in the brain-shift
    map. The dropped amount is recorded in the new state.
    """
    held = engine.state.get(FIELD)
    if held is None:
        return None
    if held['declaration'].get('revision') != v3.REVISION:
        raise ValueError('TISSUE_MECHANICS_ALREADY_CONFIGURED')
    if engine.state['holds'] or engine.state['deformationModel']['velocities']:
        raise ValueError('TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE')
    origin = np.asarray(held['originIndex']); s = held['declaration']['cellsPerElement']
    hi = origin + s * np.asarray(held['elementCounts'])
    deformation = engine.state.get('deformation') or {}
    cells = np.fromiter((int(k) for k in deformation), np.int64, len(deformation))
    ijk = np.column_stack(np.unravel_index(cells, engine.scene.shape)) if len(cells) else np.zeros((0, 3), np.int64)
    if not np.all((ijk >= origin) & (ijk < hi)):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE')
    dropped = max((math.sqrt(sum(x * x for x in v)) for v in deformation.values()), default=0.)
    return {'revision': v3.REVISION, 'declaration': copy.deepcopy(held['declaration']),
            'droppedCells': len(deformation), 'droppedMaxDisplacementMm': float(dropped)}


STATIC_LATTICE_REVISION = 1
STATIC_LATTICE_RULE = ('the legacy lattice at rest (every velocity exactly zero, no holds, tools withdrawn) holds its '
                       'displacement in equilibrium with its constant loads (the declared posture weight); revision 4 '
                       'does not tick that lattice, so each displaced cell keeps its value unchanged, outside the '
                       'patch domain, and no revision-4 publication or dormant record writes it')


def static_lattice(engine, payload):
    """The displaced lattice a declaration with ``staticLatticeRevision: 1`` carries, or a refusal.

    Called when no revision-3 patch owns the displacement. Returns the record stored in the state
    (``staticLattice``); raises ``TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE`` when the lattice moves and
    ``TISSUE_MECHANICS_STATIC_LATTICE_INSIDE_PATCH`` when a carried cell lies in the declared box.
    """
    value = payload.get('staticLatticeRevision')
    if type(value) is not int or value != STATIC_LATTICE_REVISION:
        raise ValueError('INVALID_TISSUE_STATIC_LATTICE_REVISION')
    model = engine.state['deformationModel']
    if engine.state['holds'] or any(any(float(x) != 0. for x in v) for v in model['velocities'].values()):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE')
    deformation = engine.state.get('deformation') or {}
    cells = sorted(int(k) for k in deformation)
    if cells:
        origin, blocks, s = _validate(engine, payload)
        ijk = np.column_stack(np.unravel_index(np.asarray(cells, np.int64), engine.scene.shape))
        lo = np.asarray(origin); hi = lo + s * np.asarray(blocks)
        if np.any(np.all((ijk >= lo - 1) & (ijk < hi + 1), axis=1)):     # the box and its one-cell halo
            raise ValueError('TISSUE_MECHANICS_STATIC_LATTICE_INSIDE_PATCH')
    values = np.asarray([deformation[str(c)] for c in cells], float).reshape(-1, 3)
    return {'revision': STATIC_LATTICE_REVISION, 'rule': STATIC_LATTICE_RULE, 'cells': cells,
            'maxDisplacementMm': float(np.linalg.norm(values, axis=1).max(initial=0.)),
            'meanDisplacementRasMm': values.mean(axis=0).tolist() if len(values) else [0., 0., 0.],
            'zeroVelocityNodes': len(model['velocities']),
            'posture': (engine.state.get('patientPosition') or {}).get('preset')}


_carried_memo = None    # run-time memo (cells list, frozenset); lower-case: not fingerprinted


def _carried(engine):
    """Cells of a static legacy lattice carried by ``staticLatticeRevision: 1`` (empty without it)."""
    global _carried_memo
    record = engine.state[FIELD].get('staticLattice')
    if not record or not record['cells']:
        return frozenset()
    if _carried_memo is None or _carried_memo[0] is not record['cells']:
        _carried_memo = (record['cells'], frozenset(record['cells']))
    return _carried_memo[1]


def configure(engine, payload):
    from . import surgical_world_clock as clock

    upgrade = _revision3_upgrade(engine)
    static = None
    if 'staticLatticeRevision' in payload and upgrade is None:
        static = static_lattice(engine, payload)
    if not clock.enabled(engine):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_STEPPING_REVISION_2')
    if not 10 <= engine.state[clock.FIELD]['rateHz'] <= 100:
        raise ValueError('TISSUE_MECHANICS_REQUIRES_10_TO_100_HZ_WORLD_CLOCK')
    if any(name in engine.scene.properties for name in ('brainContinuumV1', 'gliomaMaterialsV1', 'mechanicalExposureV1')):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_COMPATIBLE_BRAIN_PROFILE')
    if (upgrade is None and static is None
            and (engine.state.get('deformation') or engine.state['deformationModel']['velocities'])):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE')
    origin, blocks, s = _validate(engine, payload)
    if 'frazierContactRevision' in payload:
        from . import surgical_frazier_contact as frazier
        frazier.validate(engine, payload.get('cutBoundaryRevision'), payload['frazierContactRevision'],
                         tube='tubeContactRevision' in payload)
    if 'passiveContactRevision' in payload:
        from . import surgical_passive_contact as passive
        passive.validate(engine, payload['passiveContactRevision'])
    if payload.get('cutBoundaryRevision') is not None:
        from . import surgical_removal_field as removal
        field = removal.state(engine)
        if field is None:
            raise ValueError('CUT_BOUNDARY_TRANSPORT_REQUIRES_REMOVAL_FIELD')
        # A transport already declared under revision 3 has bound every carved sub-sample.
        carried = upgrade is not None and upgrade['declaration'].get('cutBoundaryRevision') == payload['cutBoundaryRevision']
        if field['removedSubSamples'] and not carried:
            raise ValueError('CUT_BOUNDARY_TRANSPORT_REQUIRES_UNCARVED_REMOVAL_FIELD')
    if upgrade is not None:
        for key in [k for k in engine.__dict__ if k.startswith(('_tissue_v3', '_tissue_v4', '_cut_boundary_transport'))]:
            del engine.__dict__[key]
        engine.state['deformation'] = {}
    engine.state[FIELD] = initial_state(payload, origin, blocks)
    if upgrade is not None:
        engine.state[FIELD]['upgradedFrom'] = upgrade
    if static is not None:
        engine.state[FIELD]['staticLattice'] = static
    # Warm the derived calibration before the first tick. Original revision-4 declarations
    # predate surfaceGreen in the hashed material. The later revision-3 upgrade always
    # stored it, as did standalone declarations in recordings from that same build.
    material = engine.state[FIELD]['material']
    distances, values = surface_green(material['poissonRatio'])
    if upgrade is not None or engine.__dict__.get('_replaying_stored_surface_green', False):
        material['surfaceGreen'] = [distances.tolist(), values.tolist()]
    model, data = build(engine)
    if not len(model.elements):
        raise ValueError('TISSUE_MECHANICS_DOMAIN_HAS_NO_RETAINED_TISSUE')
    return {'kind': 'tissue_mechanics_enabled', 'revision': REVISION, 'retainedElements': len(model.elements),
            'supportedNodes': int((data['robinMuArea'] > 0).sum()), 'sourceCells': len(data['cells']),
            **({'upgradedFromRevision': 3, 'droppedMaxDisplacementMm': upgrade['droppedMaxDisplacementMm']}
               if upgrade is not None else {}),
            **({'staticLatticeCells': len(static['cells']), 'staticLatticeMaxDisplacementMm': static['maxDisplacementMm']}
               if static is not None else {}),
            **{key: payload[key] for key in ('cutBoundaryRevision', 'frazierContactRevision', 'passiveContactRevision',
                                             'backgroundShiftRevision')
               if key in payload}}


def initial_state(payload, origin, blocks):
    """The revision-4 state written by ``configure`` (also used to fork controlled comparisons)."""
    declaration = copy.deepcopy(payload)
    declaration['centerRasMm'] = [float(x) for x in payload['centerRasMm']]
    declaration['halfWidthMm'] = float(payload['halfWidthMm'])
    law = copy.deepcopy(_LAW)
    law['poissonRatio'] = float(payload.get('poissonRatio', law['poissonRatio']))
    law['modulusScale'] = float(payload.get('modulusScale', 1.))
    state = {'schema': SCHEMA, 'declaration': declaration,
             'originIndex': np.asarray(origin).tolist(), 'elementCounts': np.asarray(blocks).tolist(),
             'material': law, 'history': {}, 'lastTick': None, 'coupled': {}, 'recentres': 0, 'publishedBox': None,
             'exposure': {'schema': EXPOSURE_SCHEMA, 'peakTensile': 0., 'peakCompressive': 0., 'peakShear': 0.,
                          'doseStrainSeconds': {}, 'contused': [], 'tears': [], 'unattributedCells': 0}}
    if 'persistenceRevision' in payload:
        state['persistence'] = initial_persistence(law)
    if 'fractureRevision' in payload:
        state['fracture'] = {'schema': FRACTURE_SCHEMA, 'revision': payload['fractureRevision'],
                             'minimumLigamentSubSamplePairs': _MINIMUM_LIGAMENT_PAIRS}
        if payload['fractureRevision'] >= 2:
            state['fracture'].update(initial_fragments())
    if 'multiPatchRevision' in payload:
        state['multiPatch'] = initial_multi_patch(blocks)
    if 'tubeContactRevision' in payload:
        from . import surgical_passive_contact as passive
        state['tubeContact'] = passive.initial_tube_contact(payload['tubeContactRevision'])
    return state


def enabled(engine):
    state = engine.state.get(FIELD)
    return state is not None and state['declaration'].get('revision') == REVISION


def parameter_provenance():
    return dict(PROVENANCE)


# --------------------------------------------------------------------------- patch model

def global_element_ids(shape, origin, s, element_ijk):
    low = np.asarray(origin) + s * np.asarray(element_ijk).reshape(-1, 3)
    x, y, z = (int(v) + 2 * s for v in shape)
    return ((low[:, 0] + s) * y + (low[:, 1] + s)) * z + (low[:, 2] + s)


def _gammas(law, dt):
    return [tau / (tau + dt) for _, tau in law['prony']]


def _class_moduli(engine, labels, law):
    """Young's modulus (Pa) per halo cell from the case labels; zero where not soft."""
    table = np.zeros(int(labels.max(initial=0)) + 1)
    for label, region in engine.by_label.items():
        if region['material'] in v3._SOFT and label < len(table):
            table[label] = law['youngsModulusPa'][tissue_class(region)]
    return table[labels] * law['modulusScale']


def _barrier_labels(engine, labels, materials):
    flag = np.zeros(int(labels.max(initial=0)) + 1, bool)
    for label, region in engine.by_label.items():
        if region['material'] in materials and label < len(flag):
            flag[label] = True
    return flag[labels]


def removal_field(engine):
    """The sub-cell removal field the patch reads (one seam, so controls can supply a carved field)."""
    from . import surgical_removal_field as removal
    return removal.state(engine)


def build(engine):
    """Revision-4 model and bookkeeping, cached on the committed ledgers."""
    from . import surgical_deformation_v2 as lattice
    from . import reference_paths
    from .surgical_material_native import MaterialField

    box = v3._box(engine)
    origin, blocks, s, source_ids, material, offsets = box
    host_cells = coupled_host_cells(engine)
    removed = engine.state['removed']
    rigid, carried = lattice.rigid_cells(engine), _carried(engine)
    blocked = lattice._blocked(engine) if reference_paths.use_reference('hex-cut-edges') else lattice._blocked_view(engine)
    field = removal_field(engine)
    n = field['declaration']['subSamplesPerAxis'] if field is not None else 1
    fragments = _fragment_masks(engine)
    if fragments and engine.state[FIELD]['fracture']['ledger']['subSamplesPerAxis'] != n:
        raise ValueError('TISSUE_FRAGMENT_SUB_SAMPLE_RESOLUTION_CHANGED')
    law = engine.state[FIELD]['material']
    background_phase = v3.background_shift_phase(engine.state[FIELD])
    law_key = json.dumps(law, sort_keys=True)
    if background_phase is not None:
        law_key = law_key, background_phase
    previous = engine.__dict__.get('_tissue_v4_model')

    # Cut transport and contact can ask repeatedly for the same Hex8 model
    # between edits. The owned masks carry an exact content stamp across forks.
    # The legacy dict has mutable word lists and always rebuilds the usual key.
    inputs = None
    if (not reference_paths.use_reference('hex-build-inputs') and type(removed) is list
            and (field is None or type(field) is MaterialField)):
        stamp = None if field is None else (type(field.store), field.store.stamp)
        inputs = (host_cells, rigid, carried, blocked, n, stamp, fragments, law_key)
        cached = engine.__dict__.get('_tissue_v4_build_inputs')
        if (previous is not None and previous[0] is box and cached is not None
                and cached[0] is previous and cached[1] == inputs and removed == cached[2]):
            return previous[2:]

    host_local = {}
    if host_cells:
        material = material.copy(); offsets = dict(offsets)
        ijk = np.column_stack(np.unravel_index(np.asarray(sorted(host_cells), np.int64), engine.scene.shape))
        local = ijk - origin + 1
        for cell, index in zip(sorted(host_cells), local, strict=True):
            index = tuple(int(v) for v in index)
            if np.all((np.asarray(index) >= 1) & (np.asarray(index) <= blocks * s)):
                if material[index] == 0:
                    material[index] = 1
                    host_local[cell] = index
                offsets[cell] = index
    omitted = frozenset(c for c in removed if c in offsets)
    omitted |= frozenset(c for c in rigid if c in offsets)
    omitted |= frozenset(c for c in carried if c in offsets)   # staticLatticeRevision: outside the domain
    cuts = tuple(sorted(edge for edge in blocked if edge[0] in offsets and edge[1] in offsets))
    holes = (() if field is None else tuple(sorted((int(c), tuple(words)) for c, words in field['cells'].items()
                                                 if int(c) in offsets and int(c) not in omitted)))
    frozen = frozenset()
    if fragments:
        # Fracture revision 2: detached material leaves the elastic patch (it is a free body).
        omitted, holes, frozen = _without_fragments(fragments, omitted, holes, offsets, n)
    key = (omitted, cuts, n, holes, law_key, host_cells)
    if previous is not None and previous[0] is box and previous[1] == key:
        if inputs is not None:
            engine._tissue_v4_build_inputs = previous, inputs, removed[:]
        return previous[2:]
    scene = engine.scene
    halo_shape = blocks * s + 2
    labels = v3.cell_block(scene.labels, origin - 1, halo_shape, 0)
    fraction = (material != 0).astype(float)
    for c in omitted:
        fraction[offsets[c]] = 0.
    for c, words in holes:
        fraction[offsets[c]] = sum(word.bit_count() for word in words) / n ** 3
    inside = np.s_[1:-1, 1:-1, 1:-1]
    volume = fraction[inside]
    nu = law['poissonRatio']
    young_halo = _class_moduli(engine, labels, law)
    for index in host_local.values():
        young_halo[index] = law['youngsModulusPa']['grey'] * law['modulusScale']
    young = young_halo[inside]
    cell_mu_full = np.where(material[inside] != 0, young / (2. * (1. + nu)), 0.) * 1e-6
    mu = cell_mu_full * volume
    source_faces = v3._connected_faces(fraction, holes, cuts, offsets, n)
    faces = v3._element_faces(source_faces, blocks, s)
    fracture = 'fracture' in engine.state[FIELD]
    if fracture:
        model, data = _piece_domain(engine, origin, blocks, s, fraction, holes, cuts, offsets, n, cell_mu_full, nu,
                                    faces, _barrier_labels(engine, labels, _SLIDING))
    else:
        face_links = tuple(np.take(face, np.arange(1, blocks[axis]), axis=axis) for axis, face in enumerate(faces))
        model, data = v3.build_domain(scene, origin, blocks, s, cell_mu=mu, cell_kappa=v3.lame_to_bulk(mu, nu),
                                      cell_mu1=np.zeros_like(mu), rigid=np.zeros(volume.shape, bool), tau=None,
                                      clamp_box=False, face_links=face_links)
    edges = np.asarray(scene.affine, float)[:3, :3] * s
    element_volume = model.ref['volume']
    if not fracture:
        fraction_e = (volume.reshape(blocks[0], s, blocks[1], s, blocks[2], s).sum(axis=(1, 3, 5)) / s ** 3)
        data['elementFraction'] = fraction_e[tuple(data['element_ijk'].T)]
    # Far-field (Robin) support on retained cut faces of the box.
    node_ras = model.nodes + data['centre_mm']
    centre_index = origin + s * blocks / 2. - .5
    centre_ras = scene.affine[:3, :3] @ centre_index + scene.affine[:3, 3]
    robin = np.zeros(model.n)
    for axis, face in enumerate(faces):
        others = [a for a in range(3) if a != axis]
        area = float(np.linalg.norm(np.cross(edges[:, others[0]], edges[:, others[1]])))
        for side in (0, 1):
            boundary = data['element_ijk'][:, axis] == side * (blocks[axis] - 1)
            elements = data['element_ijk'][boundary].copy()
            elements[:, axis] = side * blocks[axis]
            attached = data['pieceSupport'][axis][side][boundary] if fracture else face[tuple(elements.T)]
            rows = np.flatnonzero(boundary)[attached]
            nodes = model.elements[rows][:, v3.CORNERS[:, axis] == side]
            np.add.at(robin, nodes.ravel(), np.repeat(model.mu[rows] * area / 4., 4))
    distance = np.maximum(np.linalg.norm(node_ras - centre_ras, axis=1), float(np.linalg.norm(edges, axis=0).max()))
    data['robinMuArea'] = robin
    data['robinDistance'] = distance
    # Frictionless sliding support where element faces meet bone or dura.
    barrier = _barrier_labels(engine, labels, _SLIDING)
    rows_s, cols_s, vals_s = [], [], []
    for axis in range(3):
        others = [a for a in range(3) if a != axis]
        normal = np.cross(edges[:, others[0]], edges[:, others[1]])
        area = float(np.linalg.norm(normal))
        normal = normal / area
        height = float(element_volume / area)
        for side in (0, 1):
            neighbour = np.roll(barrier, 1 if side == 0 else -1, axis=axis)[inside]
            layer = neighbour.reshape(blocks[0], s, blocks[1], s, blocks[2], s)
            layer = np.take(layer, [0 if side == 0 else s - 1], axis=2 * axis + 1)
            touching = layer.any(axis=(1, 3, 5))
            hit = touching[tuple(data['element_ijk'].T)]
            if fracture:
                hit &= data['pieceTouch'][axis][side]
            for row in np.flatnonzero(hit):
                k = law['slidingPenaltyRatio'] * model.mu[row] * area / height / 4.
                block = k * np.outer(normal, normal)
                for node in model.elements[row][v3.CORNERS[:, axis] == side]:
                    index = 3 * node + np.arange(3)
                    rows_s.append(np.repeat(index, 3)); cols_s.append(np.tile(index, 3)); vals_s.append(block.ravel())
    shape = (3 * model.n, 3 * model.n)
    data['sliding'] = (sparse.coo_matrix((np.concatenate(vals_s), (np.concatenate(rows_s), np.concatenate(cols_s))),
                                         shape=shape).tocsr() if rows_s else sparse.csr_matrix(shape))
    slid = np.zeros(model.n, bool)
    if rows_s:
        slid[np.unique(np.concatenate(rows_s)) // 3] = True
    # Components without far-field or sliding support are held and reported.
    if len(model.elements):
        star = np.repeat(model.elements[:, :1], 7, axis=1).ravel()
        adjacency = sparse.coo_matrix((np.ones(len(star)), (star, model.elements[:, 1:].ravel())),
                                      shape=(model.n, model.n))
        count, component = connected_components(adjacency, directed=False)
        supported = np.zeros(count, bool)
        supported[component[(robin > 0) | slid]] = True
        data['floating'] = ~supported[component]
    else:
        data['floating'] = np.zeros(0, bool)
    local_ijk = np.argwhere(volume > 0)
    cells = source_ids[inside][tuple(local_ijk.T)]
    indices = local_ijk + origin
    element, weights = v3.cell_interpolation(data, indices)
    if fracture:
        element = _piece_owners(data, local_ijk, element)
    count = len(cells)
    interpolation = sparse.csr_matrix((weights.ravel(), (np.repeat(np.arange(count), 8), model.elements[element].ravel())),
                                      shape=(count, model.n))
    gids = global_element_ids(scene.shape, origin, s, data['element_ijk'])
    data.update(cells=cells, rows={int(c): row for row, c in enumerate(cells)}, indices=indices,
                volumes=volume[tuple(local_ijk.T)], interpolation=interpolation, cellElement=element,
                cellMu=cell_mu_full[tuple(local_ijk.T)],
                foundation=np.zeros(3 * model.n), sourceBonds=v3._source_bonds(source_faces, volume),
                globalElementIds=gids, elementIds=data['pieceKeys'] if fracture else [str(int(k)) for k in gids],
                centreRas=centre_ras, hostTissueCells=host_cells)
    if fragments:
        data['fragmentCells'] = frozen
    if background_phase is not None:
        data['backgroundShiftPhase'] = background_phase
    engine._tissue_v4_model = built = box, key, model, data
    if inputs is not None:
        engine._tissue_v4_build_inputs = built, inputs, removed[:]
    return model, data


def coupled_host_cells(engine):
    """Source cells that coupled structures declare as host soft tissue (embedded vessel walls).

    A provider may define ``mechanics_host_cells(engine) -> iterable of int``,
    a pure function of committed state. Those cells enter the patch as grey
    matter and are not obstacles for local admission.
    """
    import importlib
    cells = set()
    for _, entry in sorted(engine.state[FIELD].get('coupled', {}).items()):
        provider = importlib.import_module(entry['module'])
        method = getattr(provider, 'mechanics_host_cells', None)
        if method is not None:
            cells.update(int(c) for c in method(engine))
    cells.difference_update(engine.state['removed'])
    return frozenset(cells)


def branch_moduli(model, law):
    return [ratio * model.mu for ratio, _ in law['prony']]


_history_memo = None    # run-time memo (mapping, model, data, entries, u, z); lower-case: not fingerprinted


def history_cached(state, model, data):
    """``history`` once per published mapping (read-only arrays).

    The solver replaces the whole mapping at each publication and seeds this memo with exactly what
    ``history`` would rebuild from it (``_seed_history``); while the mapping, its size, the model and
    the build data are the same objects the memo holds. Multiple patches rebuild (their mappings are
    updated in place when tissue changes patch).
    """
    global _history_memo
    from . import reference_paths
    if reference_paths.use_reference('hex-history-rebuild'):
        return history(state, model, data)
    mapping = state['history']
    memo = _history_memo
    if (memo is not None and memo[0] is mapping and memo[1] is model and memo[2] is data
            and memo[3] == len(mapping) and 'multiPatch' not in state):
        return memo[4], memo[5]
    u, z = history(state, model, data)
    u.flags.writeable = False
    z.flags.writeable = False
    _history_memo = (mapping, model, data, len(mapping), u, z)
    return u, z


def _forget_history():
    global _history_memo
    _history_memo = None


def _seed_history(state, model, data, u, z, keep):
    """After a publication: ``history``'s arrays from the published rows, without the rebuild.

    Rows not kept read as positive zeros, as ``history`` gives them; a piece without an entry
    inherits one, so pieces (and multiple patches) are left to rebuild.
    """
    global _history_memo
    if 'pieceKeys' in data or 'multiPatch' in state:
        _history_memo = None
        return
    nodes = u.reshape(-1, 3)
    offsets = np.zeros((model.n, 3))
    offsets[model.elements[keep]] = nodes[model.elements[keep]]
    memory = np.zeros_like(z)
    memory[:, keep] = z[:, keep]
    offsets = offsets.ravel()
    offsets.flags.writeable = False
    memory.flags.writeable = False
    _history_memo = (state['history'], model, data, len(state['history']), offsets, memory)


def history(state, model, data):
    count = len(state['material']['prony'])
    u = np.zeros((model.n, 3))
    z = np.zeros((count, len(model.elements), 8, 3))
    inherited = {} if 'pieceKeys' in data else None
    for row, key in enumerate(data['elementIds']):
        value = state['history'].get(key)
        if value is None and inherited is not None:
            value = _inherited_history(state['history'], data, row, key, inherited)
        if value is not None:
            u[model.elements[row]] = value[0]
            for branch in range(count):
                z[branch, row] = value[1 + branch]
    return u.ravel(), z


# --------------------------------------------------------------------------- fracture revision 1: sub-cell topology
#
# Under ``fractureRevision: 1`` each Hex8 block is split into pieces: the 6-connected components of
# its retained sub-samples ((s n)^3 per block), where two sub-samples across a cut cell face are not
# connected. Every piece is its own element with its own eight corners. Pieces of neighbouring blocks
# share the four nodes of their common face only when at least ``minimumLigamentSubSamplePairs``
# facing sub-sample pairs are retained on both sides and not cut (the numerical floor: one
# sub-sample face, (h / n)^2; corner or edge contact never links). A piece's moduli are its mean
# full-tissue modulus times its stiffness fraction: per axis, the extent fraction times the harmonic
# mean of the retained area fraction of its slabs across that axis (slabs in series, parallel within
# a slab), minimum over the three axes. It equals the volume fraction for a slab-shaped piece and is
# never above it, so a thin ligament is as compliant as its cross-section, not its volume.


def _cell_mask(entry, n):
    if entry is True:
        return np.ones((n, n, n), bool)
    from .surgical_removal_field import _unpack
    return _unpack(entry, n ** 3).reshape((n,) * 3)


_piece_cache = {}
_PIECE_CACHE_LIMIT = 65536


def element_pieces(s, n, cells_key, cut_key):
    """Pieces of one block (pure, memoised).

    ``cells_key``: per cell of the block in C order, None (void), True (whole) or the removal-field
    words of its remaining sub-samples. ``cut_key``: internal cut faces as (axis, i, j, k) of the low
    cell. Returns (labels (m, m, m) int64 with -1 for void, voxels per piece, stiffness fraction per
    piece, anchor (lowest flat sub-sample index) per piece), pieces ordered by anchor.
    """
    key = (s, n, cells_key, cut_key)
    cached = _piece_cache.get(key)
    if cached is not None:
        return cached
    m = s * n
    grid = np.zeros((m, m, m), bool)
    for flat, entry in enumerate(cells_key):
        if entry is not None:
            c = np.unravel_index(flat, (s, s, s))
            grid[tuple(slice(v * n, (v + 1) * n) for v in c)] = _cell_mask(entry, n)
    index = np.full((m, m, m), -1, np.int64)
    count = int(grid.sum())
    index[grid] = np.arange(count)
    rows, cols = [], []
    for axis in range(3):
        blocked = np.zeros(tuple(m - 1 if a == axis else m for a in range(3)), bool)
        for cut_axis, *low in cut_key:
            if cut_axis != axis:
                continue
            region = [slice(v * n, (v + 1) * n) for v in low]
            region[axis] = low[axis] * n + n - 1
            blocked[tuple(region)] = True
        a = np.take(index, np.arange(m - 1), axis=axis)
        b = np.take(index, np.arange(1, m), axis=axis)
        valid = (a >= 0) & (b >= 0) & ~blocked
        rows.append(a[valid]); cols.append(b[valid])
    rows = np.concatenate(rows); cols = np.concatenate(cols)
    graph = sparse.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(count, count))
    pieces, component = connected_components(graph, directed=False) if count else (0, np.zeros(0, np.int64))
    anchors = np.full(pieces, count, np.int64)
    np.minimum.at(anchors, component, np.arange(count))
    order = np.argsort(anchors, kind='stable')
    rank = np.empty(pieces, np.int64); rank[order] = np.arange(pieces)
    labels = np.full((m, m, m), -1, np.int64)
    labels[grid] = rank[component]
    flat_voxels = np.flatnonzero(grid.ravel())
    voxels = np.bincount(labels[grid], minlength=pieces)
    stiffness = np.ones(pieces)
    for piece in range(pieces):
        mask = labels == piece
        for axis in range(3):
            area = mask.sum(axis=tuple(a for a in range(3) if a != axis)) / float(m * m)
            span = area[area > 0]
            stiffness[piece] = min(stiffness[piece], len(span) / m * len(span) / float(np.sum(1. / span)))
    result = (labels, voxels, stiffness, flat_voxels[anchors[order]])
    for array in result:
        array.setflags(write=False)
    if len(_piece_cache) >= _PIECE_CACHE_LIMIT:
        _piece_cache.clear()
    _piece_cache[key] = result
    return result


def _layer(array, axis, side):
    return np.take(array, 0 if side == 0 else array.shape[axis] - 1, axis=axis)


def _face_pairs(left, right, cut, floor):
    """Linked (left label, right label) pairs across one face layer (m x m arrays)."""
    valid = (left >= 0) & (right >= 0) & ~cut
    if not valid.any():
        return []
    pairs, counts = np.unique(np.stack([left[valid], right[valid]]), axis=1, return_counts=True)
    return [(int(a), int(b)) for (a, b), c in zip(pairs.T, counts, strict=True) if c >= floor]


def _piece_domain(engine, origin, blocks, s, fraction, holes, cuts, offsets, n, cell_mu_full, nu, faces, barrier):
    """Revision-4 Hex8 model with one element per piece (fracture revision 1)."""
    scene = engine.scene
    floor = engine.state[FIELD]['fracture']['minimumLigamentSubSamplePairs']
    inside = np.s_[1:-1, 1:-1, 1:-1]
    m = s * n
    halo_shape = fraction.shape
    words = {offsets[c]: w for c, w in holes}
    cut_face = [np.zeros(halo_shape, bool) for _ in range(3)]
    for first, second in cuts:
        low, high = offsets[first], offsets[second]
        difference = np.subtract(high, low)
        if np.abs(difference).sum() == 1:
            axis = int(np.flatnonzero(difference)[0])
            cut_face[axis][low if difference[axis] > 0 else high] = True
    volume = fraction[inside]
    def per_block(field, how):
        return how(field.reshape(blocks[0], s, blocks[1], s, blocks[2], s), axis=(1, 3, 5))
    present = per_block(volume > 0, np.any)
    simple = per_block(volume == 1., np.all)
    for axis in range(3):
        position = np.arange(blocks[axis] * s) % s < s - 1
        internal = cut_face[axis][inside] & np.expand_dims(position, [a for a in range(3) if a != axis])
        simple &= ~per_block(internal, np.any)
    simple &= present
    mean_mu = per_block(cell_mu_full * volume, np.sum) / s ** 3

    def cells_of(block):
        low = 1 + s * np.asarray(block)
        return [tuple(int(v) for v in low + c) for c in np.ndindex(s, s, s)]

    def key_of(block):
        cells_key, cut_key = [], []
        for c, h in zip(np.ndindex(s, s, s), cells_of(block), strict=True):
            if fraction[h] <= 0.:
                cells_key.append(None)
            elif h in words and fraction[h] < 1.:
                cells_key.append(tuple(words[h]))
            else:
                cells_key.append(True)
            for axis in range(3):
                if c[axis] < s - 1 and cut_face[axis][h]:
                    cut_key.append((axis, *c))
        return tuple(cells_key), tuple(cut_key)

    # Pieces per present block, in block C order then anchor order.
    block_ijk = np.argwhere(present)
    piece_rows = {}
    pieces = {}
    element_ijk, mu, frac, keys, labels_of = [], [], [], [], {}   # labels_of: gid -> block of a split block
    shape = scene.shape
    gids = global_element_ids(shape, origin, s, block_ijk)
    for block, gid in zip(map(tuple, block_ijk), gids.tolist(), strict=True):
        if simple[block]:
            piece_rows[block] = [len(element_ijk)]
            element_ijk.append(block); mu.append(mean_mu[block]); frac.append(1.); keys.append(str(gid))
            continue
        labels, voxels, stiffness, anchors = element_pieces(s, n, *key_of(block))
        pieces[block] = labels
        modulus = np.repeat(np.repeat(np.repeat(
            cell_mu_full[tuple(slice(s * v, s * v + s) for v in block)], n, 0), n, 1), n, 2)
        sums = np.bincount(labels[labels >= 0], weights=modulus[labels >= 0], minlength=len(voxels))
        piece_rows[block] = list(range(len(element_ijk), len(element_ijk) + len(voxels)))
        labels_of[gid] = block
        for piece in range(len(voxels)):
            element_ijk.append(block)
            mu.append(stiffness[piece] * sums[piece] / voxels[piece])
            frac.append(voxels[piece] / m ** 3)
            keys.append(str(gid) if len(voxels) == 1 else f'{gid}:{int(anchors[piece])}')
    count = len(element_ijk)
    element_ijk = np.asarray(element_ijk, np.int64).reshape(-1, 3)
    mu = np.asarray(mu, float)
    element_index = np.full(blocks, -1, np.int64)
    for block, rows in piece_rows.items():
        if len(rows) == 1:
            element_index[block] = rows[0]
        else:
            sizes = np.bincount(pieces[block][pieces[block] >= 0])
            element_index[block] = rows[int(np.argmax(sizes))]

    def block_layer(block, axis, side):
        if block in pieces:
            return _layer(pieces[block], axis, side)
        return np.zeros((m, m), np.int64)

    def cut_layer(block, axis):
        """Cut flags (m x m) across the high face of ``block`` along ``axis``."""
        low = 1 + s * np.asarray(block)
        region = [slice(v, v + s) for v in low]
        region[axis] = low[axis] + s - 1
        flags = cut_face[axis][tuple(region)]
        return np.repeat(np.repeat(flags, n, 0), n, 1)

    # Face links: whole blocks on both sides follow the source-face rule (vectorised); a pair with a
    # split or partial block is resolved sub-sample by sub-sample.
    links = []          # (low rows, high rows, axis)
    whole = simple.copy()
    for axis in range(3):
        low = [slice(None)] * 3; high = [slice(None)] * 3
        low[axis] = slice(0, -1); high[axis] = slice(1, None)
        interior = np.take(faces[axis], np.arange(1, blocks[axis]), axis=axis)
        pairs = np.argwhere(whole[tuple(low)] & whole[tuple(high)] & interior)
        step = np.eye(3, dtype=np.int64)[axis]
        links.append((element_index[tuple(pairs.T)], element_index[tuple((pairs + step).T)], axis))
    single = []
    for block in sorted(pieces):
        for axis in range(3):
            step = np.eye(3, dtype=np.int64)[axis]
            for lower, upper in ((block, tuple(np.add(block, step))), (tuple(np.subtract(block, step)), block)):
                if not (0 <= lower[axis] and upper[axis] < blocks[axis]) or lower not in piece_rows or upper not in piece_rows:
                    continue
                if lower in pieces and upper in pieces and lower != block:
                    continue            # a pair of partial blocks is resolved once, from its lower block
                for x, y in _face_pairs(block_layer(lower, axis, 1), block_layer(upper, axis, 0),
                                        cut_layer(lower, axis), floor):
                    single.append((piece_rows[lower][x], piece_rows[upper][y], axis))
    for axis in range(3):
        chosen = [(x, y) for x, y, a in single if a == axis]
        if chosen:
            x, y = np.asarray(chosen, np.int64).T
            links.append((x, y, axis))

    # Support of box faces: a piece is attached when it is linked to retained tissue beyond the face.
    support = [[np.zeros(count, bool), np.zeros(count, bool)] for _ in range(3)]
    for axis in range(3):
        for side in (0, 1):
            plane = 0 if side == 0 else blocks[axis] - 1
            boundary = block_ijk[block_ijk[:, axis] == plane]
            outer = boundary.copy(); outer[:, axis] = side * blocks[axis]
            plain = whole[tuple(boundary.T)]
            support[axis][side][element_index[tuple(boundary[plain].T)]] = faces[axis][tuple(outer[plain].T)]
            for block in map(tuple, boundary[~plain]):
                low = 1 + s * np.asarray(block)
                halo = np.zeros((m, m), np.int64) - 1
                cut = np.zeros((m, m), bool)
                others = [a for a in range(3) if a != axis]
                for u, v in np.ndindex(s, s):
                    h = list(low); h[others[0]] += u; h[others[1]] += v
                    h[axis] = 0 if side == 0 else halo_shape[axis] - 1
                    h = tuple(h)
                    near = list(h); near[axis] = 1 if side == 0 else halo_shape[axis] - 2
                    tile = np.s_[u * n:(u + 1) * n, v * n:(v + 1) * n]
                    if fraction[h] > 0.:
                        entry = tuple(words[h]) if h in words and fraction[h] < 1. else True
                        halo[tile] = np.where(_layer(_cell_mask(entry, n), axis, 1 - side), 0, -1)
                    cut[tile] = cut_face[axis][h if side == 0 else tuple(near)]
                for x, _ in _face_pairs(block_layer(block, axis, side), halo, cut, floor):
                    support[axis][side][piece_rows[block][x]] = True

    # Sliding contact: a piece touches a bone or dura face only where its own sub-samples reach it.
    touch = [[np.ones(count, bool), np.ones(count, bool)] for _ in range(3)]
    for block, labels in pieces.items():
        low = 1 + s * np.asarray(block)
        for axis in range(3):
            others = [a for a in range(3) if a != axis]
            for side in (0, 1):
                region = [slice(v, v + s) for v in low]
                region[axis] = (low[axis] - 1) if side == 0 else (low[axis] + s)
                flags = barrier[tuple(region)]
                flags = np.repeat(np.repeat(flags, n, 0), n, 1)
                layer = _layer(labels, axis, side)
                for piece, row in enumerate(piece_rows[block]):
                    touch[axis][side][row] = bool(np.any((layer == piece) & flags))

    # Nodes: corners joined across linked faces only.
    node_shape = blocks + 1
    corner_ijk = (element_ijk[:, None, :] + v3.CORNERS[None]).reshape(-1, 3)
    node_flat = np.ravel_multi_index(corner_ijk.T, node_shape) if count else np.zeros(0, np.int64)
    occurrences = np.arange(count * 8).reshape(-1, 8)
    rows_l, cols_l = [np.zeros(0, np.int64)], [np.zeros(0, np.int64)]
    for lower, upper, axis in links:
        rows_l.append(occurrences[lower][:, v3.CORNERS[:, axis] == 1].ravel())
        cols_l.append(occurrences[upper][:, v3.CORNERS[:, axis] == 0].ravel())
    rows_l = np.concatenate(rows_l); cols_l = np.concatenate(cols_l)
    total = count * 8
    adjacency = sparse.coo_matrix((np.ones(len(rows_l)), (rows_l, cols_l)), shape=(total, total)).tocsr()
    groups, identities = connected_components(adjacency, directed=False) if total else (0, np.zeros(0, np.int64))
    representatives = np.full(groups, total)
    np.minimum.at(representatives, identities, np.arange(total))
    sides = np.zeros(groups, dtype=np.uint16)
    np.bitwise_or.at(sides, identities, 1 << np.tile(np.arange(8), count))
    node_ids = node_flat[representatives] if count else np.zeros(0, np.int64)
    elements = identities.reshape(-1, 8)
    node_ijk = np.column_stack(np.unravel_index(node_ids, node_shape))
    affine = np.asarray(scene.affine, float)
    nodes = (origin + s * node_ijk - .5) @ affine[:3, :3].T + affine[:3, 3]
    ref = v3.reference_element(affine[:3, :3] * s)
    centre = nodes.mean(axis=0) if len(nodes) else np.zeros(3)
    model = v3.GridModel(ref, nodes - centre, elements, mu, v3.lame_to_bulk(mu, nu), np.zeros(count), None,
                         np.zeros(len(nodes), bool))
    data = dict(element_ijk=element_ijk, element_index=element_index, node_ids=node_ids, node_shape=node_shape,
                origin=np.asarray(origin), blocks=blocks, s=s, centre_mm=centre, present=present, sides=sides,
                elementFraction=np.asarray(frac, float), pieceKeys=keys, pieceKept=np.array([':' in key for key in keys], bool), pieceLabels=pieces, pieceGid=labels_of,
                pieceRows=piece_rows, pieceSupport=support, pieceTouch=touch,
                fracture={'splitBlocks': sum(len(r) > 1 for r in piece_rows.values()),
                          'pieces': count, 'blocks': len(piece_rows),
                          'faceLinks': int(sum(len(lower) for lower, _, _ in links))})
    # For coupled hosts (HostView): unique int64 ids per piece, and an exact key of the piece labels
    # of split blocks (what a position lookup reads besides ``element_index``).
    ids, _ = v3.piece_element_ids(data)
    data['pieceElementIds'] = np.asarray(ids, np.int64)
    digest = hashlib.sha256()
    for block in sorted(b for b, r in piece_rows.items() if len(r) > 1):
        digest.update(np.asarray(block, np.int64).tobytes() + np.asarray(piece_rows[block], np.int64).tobytes())
        digest.update(np.ascontiguousarray(pieces[block], np.int64).tobytes())
    data['pieceKey'] = digest.digest()
    return model, data


def _piece_owners(data, local_ijk, element):
    """Owning piece of each retained cell of a split block: the piece holding most of its sub-samples."""
    split = {block for block, rows in data['pieceRows'].items() if len(rows) > 1}
    if not split:
        return element
    s = data['s']
    owner = element.copy()
    for row, cell in enumerate(local_ijk):
        block = tuple(int(v) for v in np.asarray(cell) // s)
        if block not in split:
            continue
        labels = data['pieceLabels'][block]
        n = labels.shape[0] // s
        c = np.asarray(cell) - s * np.asarray(block)
        tile = labels[tuple(slice(v * n, (v + 1) * n) for v in c)]
        counts = np.bincount(tile[tile >= 0], minlength=len(data['pieceRows'][block]))
        if counts.any():
            owner[row] = data['pieceRows'][block][int(np.argmax(counts))]
    return owner


def _inherited_history(store, data, row, key, index):
    """History of a piece whose key changed (fracture revision 1): its block's previous entry.

    A block that splits keeps one entry per piece (key ``gid:anchor``); a new piece inherits the
    previous piece whose anchor sub-sample it now holds, else the unsplit block's entry, else the
    previous piece with the lowest anchor. At a split every new piece had the parent's corners and
    memory, so this is exact there.
    """
    if not index:
        for name in store:
            index.setdefault(int(name.split(':', 1)[0]), []).append(name)
        index[None] = True
    gid = int(key.split(':', 1)[0])
    candidates = sorted((name for name in index.get(gid, ()) if name != key),
                        key=lambda name: -1 if ':' not in name else int(name.split(':', 1)[1]))
    if not candidates:
        return None
    block = data['pieceGid'].get(gid)
    if block is not None:
        labels = data['pieceLabels'][block].ravel()
        label = data['pieceRows'][block].index(row)
        for name in candidates:
            if ':' in name and labels[int(name.split(':', 1)[1])] == label:
                return store[name]
    return store[candidates[0]]


# --------------------------------------------------------------------------- fragments (fracture revision 2)

FRAGMENT_SCHEMA = 'resectionlab.tissue-fragment.v1'
_DEBRIS_THRESHOLD_MM3 = .5
_NON_SUPPORTING_MATERIALS = ('fluid',)


def initial_fragments():
    """Fracture revision 2 ledgers. Parameters are declared in the state with their provenance."""
    return {'debrisThresholdMm3': _DEBRIS_THRESHOLD_MM3,
            'parameterProvenance': {
                'debrisThresholdMm3': 'assumed-research: a fragment at or below this volume is debris',
                'gravitySupport': ('assumed-research: a fragment rests when retained material or a resting fragment '
                                   'lies one sub-sample below it along gravity and its frozen gap there is at most '
                                   'one sub-sample'),
                'aspiration': 'assumed-research: a fragment within the active suction reach is aspirated whole',
                'tearBoundary': ('assumed-research: a tear at a hold cuts every face between the held patch and '
                                 'retained tissue')},
            'motion': 'frozen-at-detachment: settling under gravity is not simulated',
            'fragments': {}, 'aspirated': [], 'tears': [], 'created': 0,
            'ledger': {'subSamplesPerAxis': None, 'detachedSubSamples': 0, 'aspiratedSubSamples': 0,
                       'removedByOtherSubSamples': 0}}


def fragments_enabled(engine):
    state = engine.state.get(FIELD)
    return (state is not None and state['declaration'].get('revision') == REVISION
            and state.get('fracture', {}).get('revision', 0) >= 2)


def _fragment_masks(engine):
    """Union of the live fragments' sub-sample words, by source cell."""
    if not fragments_enabled(engine):
        return {}
    masks = {}
    for record in engine.state[FIELD]['fracture']['fragments'].values():
        for cell, words in record['subSamples'].items():
            prior = masks.get(int(cell))
            masks[int(cell)] = tuple(words) if prior is None else tuple(a | b for a, b in zip(prior, words))
    return masks


def _full_words(n):
    from .surgical_removal_field import _pack
    return tuple(int(w) for w in _pack(np.ones(n ** 3, bool), (n ** 3 + 31) // 32))


def _without_fragments(fragments, omitted, holes, offsets, n):
    """Patch material without the fragments' sub-samples; cells left empty join ``omitted``.

    Returns (omitted, holes, frozen): ``frozen`` are the cells whose published displacement is the
    fragment's own (wholly detached in the box, or any fragment cell outside it).
    """
    remaining = dict(holes)
    full = _full_words(n)
    gone = set()
    for cell, words in fragments.items():
        if cell not in offsets or cell in omitted:
            continue
        rest = tuple(int(a) & ~int(b) for a, b in zip(remaining.get(cell, full), words))
        if any(rest):
            remaining[cell] = rest
        else:
            remaining.pop(cell, None)
            gone.add(cell)
    frozen = frozenset(gone) | frozenset(c for c in fragments if c not in offsets)
    return omitted | frozenset(gone), tuple(sorted(remaining.items())), frozen


def _piece_order(key):
    gid, _, anchor = key.partition(':')
    return int(gid), int(anchor) if anchor else -1


def _element_sub_samples(engine, data, row, n):
    """(source cell, n x n x n mask) of each cell an element (piece) holds."""
    s = data['s']
    block = tuple(int(v) for v in data['element_ijk'][row])
    labels = data['pieceLabels'].get(block)
    piece = data['pieceRows'][block].index(row) if labels is not None else None
    low = np.asarray(data['origin']) + s * np.asarray(block)
    shape = np.asarray(engine.scene.shape)
    for c in np.ndindex(s, s, s):
        ijk = low + np.asarray(c)
        if np.any(ijk < 0) or np.any(ijk >= shape):
            continue
        if labels is None:
            tile = np.ones((n, n, n), bool)
        else:
            tile = labels[c[0] * n:(c[0] + 1) * n, c[1] * n:(c[1] + 1) * n, c[2] * n:(c[2] + 1) * n] == piece
        if tile.any():
            yield int(np.ravel_multi_index(ijk, engine.scene.shape)), tile


def piece_cell_counts(engine, data, row):
    """{source cell: retained sub-samples of element ``row`` in that cell}, and n^3 (fracture patches).

    For coupled hosts: the share of a cell's material that belongs to one piece of a split block.
    A whole (unsplit, uncarved) block counts n^3 in each of its in-grid cells.
    """
    field = removal_field(engine)
    n = field['declaration']['subSamplesPerAxis'] if field is not None else 1
    return {cell: int(tile.sum()) for cell, tile in _element_sub_samples(engine, data, row, n)}, n ** 3


def _present_words(engine, field, cell, removed, full):
    """Current material words of one source cell (fragments included), or None when it has none."""
    if not engine.scene.labels.flat[cell] or _contains(removed, cell):
        return None
    if field is not None:
        words = field['cells'].get(str(cell))
        if words is not None:
            return tuple(int(w) for w in words)
    return full


def _contains(sorted_list, value):
    from bisect import bisect_left
    i = bisect_left(sorted_list, value)
    return i < len(sorted_list) and sorted_list[i] == value


def _reconcile_fragments(engine, state):
    """Fragment sub-samples another mechanism removed (CUSA, whole-cell removal) leave the fragment."""
    fracture = state['fracture']
    fragments = fracture['fragments']
    if not fragments:
        return 0
    field = removal_field(engine)
    n = fracture['ledger']['subSamplesPerAxis']
    full = _full_words(n)
    removed = engine.state['removed']
    lost = 0
    for fid in sorted(fragments):
        record = fragments[fid]
        changed = False
        for cell in sorted(record['subSamples'], key=int):
            words = record['subSamples'][cell]
            present = _present_words(engine, field, int(cell), removed, full)
            kept = [0] * len(words) if present is None else [int(a) & int(b) for a, b in zip(words, present)]
            if kept != list(words):
                lost += sum(int(w).bit_count() for w in words) - sum(w.bit_count() for w in kept)
                changed = True
                if any(kept):
                    record['subSamples'][cell] = kept
                else:
                    del record['subSamples'][cell]
        if changed:
            _fragment_measures(engine, record, n)
            if not record['subSamples']:
                del fragments[fid]
    fracture['ledger']['removedByOtherSubSamples'] += lost
    return lost


def _fragment_measures(engine, record, n):
    """Volume, region, tumour and tract content of a fragment from its sub-sample words."""
    from . import surgical_removal_field as rf
    unit = float(engine.scene.voxel_mm3) / n ** 3
    labels = engine.scene.labels.ravel()
    counts = {int(cell): sum(int(w).bit_count() for w in words) for cell, words in record['subSamples'].items()}
    regions, tumour = {}, 0
    for cell, count in counts.items():
        region = engine.by_label.get(int(labels[cell]))
        name = region['name'] if region is not None else 'unlabelled'
        regions[name] = regions.get(name, 0) + count
        if region is not None and region.get('target'):
            tumour += count
    record['subSampleCount'] = int(sum(counts.values()))
    record['volumeMm3'] = record['subSampleCount'] * unit
    record['kind'] = 'debris' if record['volumeMm3'] <= engine.state[FIELD]['fracture']['debrisThresholdMm3'] \
        else 'free-body'
    record['regionsMm3'] = {name: value * unit for name, value in sorted(regions.items())}
    record['tumourMm3'] = tumour * unit
    tracts = rf._tract_table(engine)
    if tracts is None:
        record['tractsMm3'] = None
        record['tractEvidence'] = 'UNKNOWN: no functional mapping declared'
    else:
        cells = np.asarray(sorted(counts), np.int64)
        amounts = np.asarray([counts[c] for c in sorted(counts)], np.int64)
        result = {}
        for tract, members in tracts:
            if members.size:
                index = np.minimum(np.searchsorted(members, cells), members.size - 1)
                hit = members[index] == cells
                if hit.any():
                    result[tract] = float(amounts[hit].sum() * unit)
        record['tractsMm3'] = result
        record.pop('tractEvidence', None)


def _detach_fragments(engine, state, model, data, active_hand):
    """Components with no far-field, sliding, hold or coupled-host support become fragment records."""
    from . import surgical_removal_field as rf

    fracture = state['fracture']
    floating = data['floating']
    star = np.repeat(model.elements[:, :1], 7, axis=1).ravel()
    adjacency = sparse.coo_matrix((np.ones(len(star)), (star, model.elements[:, 1:].ravel())),
                                  shape=(model.n, model.n))
    _, component = connected_components(adjacency, directed=False)
    element_component = component[model.elements[:, 0]]
    candidates = np.unique(element_component[floating[model.elements[:, 0]]])
    supported = set()
    rows = data['rows']
    for hold in engine.state['holds'].values():
        if 'target' in hold:
            held = [rows[c] for c in hold['cells'] if c in rows]
            supported |= set(element_component[data['cellElement'][held]].tolist())
    hosts = [rows[c] for c in data['hostTissueCells'] if c in rows]
    supported |= set(element_component[data['cellElement'][hosts]].tolist())
    groups = []
    for comp in candidates.tolist():
        if comp in supported:
            continue
        members = np.flatnonzero(element_component == comp)
        groups.append((min((data['elementIds'][r] for r in members), key=_piece_order), members))
    if not groups:
        return []
    field = removal_field(engine)
    n = field['declaration']['subSamplesPerAxis'] if field is not None else 1
    ledger = fracture['ledger']
    if ledger['subSamplesPerAxis'] is None:
        ledger['subSamplesPerAxis'] = n
    elif ledger['subSamplesPerAxis'] != n:
        raise ValueError('TISSUE_FRAGMENT_SUB_SAMPLE_RESOLUTION_CHANGED')
    old, _ = history(state, model, data)
    corners = old.reshape(-1, 3)
    from .surgical_passive_contact import moving_hands
    moving = sorted(moving_hands(active_hand))
    cause = fracture.pop('pendingCause', None) or {'kind': 'separation', 'slot': moving[0] if moving else None}
    words_count = (n ** 3 + 31) // 32
    created = []
    for first, members in sorted(groups, key=lambda group: _piece_order(group[0])):
        masks = {}
        for row in members.tolist():
            for cell, tile in _element_sub_samples(engine, data, row, n):
                masks[cell] = tile if cell not in masks else masks[cell] | tile
        weights = data['elementFraction'][members]
        displacement = (corners[model.elements[members]].mean(axis=1) * weights[:, None]).sum(axis=0) / weights.sum()
        fid = f"frag-{fracture['created']}:{first}"
        fracture['created'] += 1
        record = {'schema': FRAGMENT_SCHEMA, 'id': fid, 'cause': dict(cause), 'actionIndex': len(engine.actions),
                  'timeSeconds': float(engine.state['elapsedSeconds']), 'worldSeconds': _world_time(engine),
                  'subSamplesPerAxis': n,
                  'subSamples': {str(c): [int(w) for w in rf._pack(masks[c].ravel(), words_count)]
                                 for c in sorted(masks)},
                  'displacementMm': displacement.tolist(), 'motion': 'frozen'}
        _fragment_measures(engine, record, n)
        ledger['detachedSubSamples'] += record['subSampleCount']
        fracture['fragments'][fid] = record
        created.append(fid)
    return created


def fragment_support(engine, state):
    """Gravity support of every live fragment (fixed point over fragments resting on fragments)."""
    from . import surgical_position as position
    from . import surgical_removal_field as rf

    fracture = state['fracture']
    fragments = fracture['fragments']
    if not fragments:
        return
    gravity = position.gravity_forces_n(engine, [0])[0]
    if not np.any(gravity):
        for record in fragments.values():
            record['gravity'] = {'supported': None, 'evidence': 'UNKNOWN: no patient position declared'}
        return
    down = gravity / np.linalg.norm(gravity)
    n = fracture['ledger']['subSamplesPerAxis']
    scene = engine.scene
    h = float(np.min(scene.spacing)) / n
    step = np.linalg.solve(np.asarray(scene.affine, float)[:3, :3], down * h)
    shape = np.asarray(scene.shape)
    q = np.indices((n, n, n)).reshape(3, -1).T
    owner = {}
    points = {}
    for fid in sorted(fragments):
        cells, bits = [], []
        for cell, words in fragments[fid]['subSamples'].items():
            on = np.flatnonzero(rf._unpack(words, n ** 3))
            cells.append(np.full(len(on), int(cell))); bits.append(on)
        cells = np.concatenate(cells); bits = np.concatenate(bits)
        owner.update(dict.fromkeys(zip(cells.tolist(), bits.tolist()), fid))
        points[fid] = (cells, bits)
    field = removal_field(engine)
    full = _full_words(n)
    removed = engine.state['removed']
    deformation = engine.state['deformation']
    material = {}

    def present(cell):
        if cell not in material:
            label = int(scene.labels.flat[cell])
            words = _present_words(engine, field, cell, removed, full)
            solid = label and engine.by_label[label]['material'] not in _NON_SUPPORTING_MATERIALS
            material[cell] = rf._unpack(words, n ** 3) if words is not None and solid else np.zeros(n ** 3, bool)
        return material[cell]
    contacts = {}
    for fid, (cells, bits) in points.items():
        ijk = np.column_stack(np.unravel_index(cells, scene.shape))
        below = ijk - .5 + (q[bits] + .5) / n + step
        cell_ijk = np.rint(below).astype(np.int64)
        sub = np.floor((below - cell_ijk + .5) * n).astype(np.int64).clip(0, n - 1)
        inside = np.all((cell_ijk >= 0) & (cell_ijk < shape), axis=1)
        rows = []
        for (target, bit) in zip(np.ravel_multi_index(cell_ijk[inside].T, scene.shape).tolist(),
                                 ((sub[inside, 0] * n + sub[inside, 1]) * n + sub[inside, 2]).tolist()):
            other = owner.get((target, bit))
            if other == fid:
                continue
            if other is not None:
                rows.append((other, np.asarray(fragments[other]['displacementMm'])))
            elif present(target)[bit]:
                rows.append((None, np.asarray(deformation.get(str(target), (0., 0., 0.)), float)))
        contacts[fid] = rows
    resting = {}
    changed = True
    while changed:
        changed = False
        for fid, rows in contacts.items():
            if fid in resting:
                continue
            own = np.asarray(fragments[fid]['displacementMm'])
            gaps = [float(np.dot(own - support, -down)) for other, support in rows
                    if other is None or other in resting]
            close = [gap for gap in gaps if gap <= h + 1e-12]
            if close:
                resting[fid] = ('retained' if any(other is None for other, _ in rows) else 'fragment', min(close))
                changed = True
    for fid, record in fragments.items():
        row = resting.get(fid)
        record['gravity'] = {'supported': row is not None, 'directionRas': down.tolist(),
                             'contactSubSamples': len(contacts[fid]),
                             'restsOn': row[0] if row else None, 'gapMm': row[1] if row else None,
                             'reachMm': h}


def fragment_report(state, created):
    fracture = state['fracture']
    fragments = fracture['fragments']
    unsupported = sorted(fid for fid, r in fragments.items() if (r.get('gravity') or {}).get('supported') is False)
    unknown = sorted(fid for fid, r in fragments.items() if (r.get('gravity') or {}).get('supported') is None)
    return {'live': len(fragments), 'debris': sum(r['kind'] == 'debris' for r in fragments.values()),
            'freeBodies': sum(r['kind'] == 'free-body' for r in fragments.values()),
            'created': created, 'aspirated': len(fracture['aspirated']),
            # Frozen fragments with nothing below them are reported, never silently left in the air.
            'unsupportedFrozen': unsupported, 'gravityUnknown': unknown,
            'ledger': dict(fracture['ledger'])}


def check_fragment_conservation(engine):
    """Exact sub-sample ledger: detached = live + aspirated + removed by another mechanism."""
    fracture = engine.state[FIELD]['fracture']
    ledger = fracture['ledger']
    live = 0
    for record in fracture['fragments'].values():
        count = sum(int(w).bit_count() for words in record['subSamples'].values() for w in words)
        if count != record['subSampleCount'] or not count:
            raise AssertionError('TISSUE_FRAGMENT_RECORD_COUNT_MISMATCH')
        live += count
    if live + ledger['aspiratedSubSamples'] + ledger['removedByOtherSubSamples'] != ledger['detachedSubSamples']:
        raise AssertionError('TISSUE_FRAGMENT_CONSERVATION_VIOLATED')
    if sum(row['subSampleCount'] for row in fracture['aspirated']) != ledger['aspiratedSubSamples']:
        raise AssertionError('TISSUE_FRAGMENT_ASPIRATION_LEDGER_MISMATCH')
    return {'live': live, **ledger}


def aspirate_fragments(engine, hand, point_ras, reach_mm):
    """Active suction takes the fragments within its reach (fracture revision 2).

    ``point_ras`` and ``reach_mm`` are the suction opening (the Frazier mouth, or the CUSA aperture
    when its owner calls this). A fragment that holds all remaining material of each of its cells
    leaves through the whole-cell removal ledger (the removal field reconciles those cells at the end
    of the step). A fragment that shares a cell with retained tissue leaves through the removal
    field's exact sub-sample removal: only its own sub-samples are taken, the retained ones of the
    same cells stay, and cells it empties join the removed ledger. Without a removal field (no
    sub-sample ledger) such a fragment stays and the refusal is recorded once.
    """
    from . import surgical_removal_field as rf

    if not fragments_enabled(engine):
        return []
    state = engine.state[FIELD]
    fracture = state['fracture']
    fragments = fracture['fragments']
    if not fragments:
        return []
    _reconcile_fragments(engine, state)      # bits another mechanism took since the tick leave first
    n = fracture['ledger']['subSamplesPerAxis']
    scene = engine.scene
    affine = np.asarray(scene.affine, float)
    field = removal_field(engine)
    full = _full_words(n)
    q = np.indices((n, n, n)).reshape(3, -1).T
    point = np.asarray(point_ras, float)
    events = []
    for fid in sorted(fragments):
        record = fragments[fid]
        cells, bits = [], []
        for cell, words in record['subSamples'].items():
            on = np.flatnonzero(rf._unpack(words, n ** 3))
            cells.append(np.full(len(on), int(cell))); bits.append(on)
        cells = np.concatenate(cells); bits = np.concatenate(bits)
        index = np.column_stack(np.unravel_index(cells, scene.shape)) - .5 + (q[bits] + .5) / n
        ras = index @ affine[:3, :3].T + affine[:3, 3] + np.asarray(record['displacementMm'])
        if float(np.linalg.norm(ras - point, axis=1).min()) > reach_mm:
            continue
        removed = engine.state['removed']
        exclusive = all(tuple(int(w) for w in words) == _present_words(engine, field, int(cell), removed, full)
                        for cell, words in record['subSamples'].items())
        route = None
        if not exclusive:
            if rf.state(engine) is None:
                if record.get('aspiration') != 'blocked':
                    record['aspiration'] = 'blocked'
                    events.append({'kind': 'fragment_aspiration_blocked', 'slot': hand, 'fragmentId': fid,
                                   'reasonCode': 'FRAGMENT_SHARES_A_CELL_WITH_RETAINED_TISSUE'})
                continue
            emptied, summary = rf.remove_sub_samples(
                engine, {int(cell): [int(w) for w in words] for cell, words in record['subSamples'].items()})
            if summary['removedSubSamples'] != record['subSampleCount']:
                raise AssertionError('TISSUE_FRAGMENT_SUB_SAMPLE_REMOVAL_MISMATCH')
            whole = emptied
            route = {'route': 'sub-samples', 'emptiedCells': len(emptied), 'sharedCells': summary['cells'] - len(emptied)}
        else:
            whole = sorted(int(cell) for cell in record['subSamples'])
        engine.state['removed'] = sorted(set(engine.state['removed']).union(whole))
        for cell in whole:
            engine.state['deformation'].pop(str(cell), None)
        fracture['ledger']['aspiratedSubSamples'] += record['subSampleCount']
        fracture['aspirated'].append({'id': fid, 'kind': record['kind'], 'subSampleCount': record['subSampleCount'],
                                      'volumeMm3': record['volumeMm3'], 'tumourMm3': record['tumourMm3'],
                                      'slot': hand, 'timeSeconds': float(engine.state['elapsedSeconds']),
                                      'cause': record['cause'], **(route or {})})
        del fragments[fid]
        events.append({'kind': 'fragment_aspirated', 'slot': hand, 'fragmentId': fid, 'fragmentKind': record['kind'],
                       'volumeMm3': record['volumeMm3']})
    return events


def tear_boundary(engine, slot, cells, cause, transmitted_n):
    """A tear at a hold (fracture revision 2) cuts every face between the torn patch and retained tissue.

    The faces join the shared cut ledger (``cutEdges``), so the next build separates the patch and
    every reader of that ledger (lattice, contact, membranes) sees the same surface. Returns the
    tear record, or None when fracture revision 2 is not declared.
    """
    if not fragments_enabled(engine):
        return None
    shape = engine.scene.shape
    members = {int(c) for c in cells}
    removed = engine.state['removed']
    labels = engine.scene.labels
    faces = set()
    for cell in sorted(members):
        ijk = np.unravel_index(cell, shape)
        for axis in range(3):
            for sign in (-1, 1):
                other = list(ijk); other[axis] += sign
                if not 0 <= other[axis] < shape[axis]:
                    continue
                neighbour = int(np.ravel_multi_index(other, shape))
                if neighbour in members or not labels.flat[neighbour] or _contains(removed, neighbour):
                    continue
                faces.add((min(cell, neighbour), max(cell, neighbour)))
    before = {tuple(e) for e in engine.state.get('cutEdges', [])}
    engine.state['cutEdges'] = [list(e) for e in sorted(before | faces)]
    fracture = engine.state[FIELD]['fracture']
    record = {'slot': slot, 'cause': cause, 'cells': len(members), 'cutFaces': len(faces - before),
              'transmittedBeforeN': float(transmitted_n), 'timeSeconds': float(engine.state['elapsedSeconds']),
              'worldSeconds': _world_time(engine)}
    fracture['tears'].append(record)
    fracture['pendingCause'] = {'kind': 'tear', 'slot': slot, 'cause': cause}
    return record


# --------------------------------------------------------------------------- solver

class CoupledSolver:
    """PCG over host Hex8 and coupled unknowns with a keyed sparse LU preconditioner.

    ``extra`` (N x N) carries supports, hold springs, coupled blocks and ties.
    Dofs in ``stopped`` keep their ``x0`` value; the preconditioner is the
    unconstrained factor restricted to the remaining dofs (still SPD), so a
    local stop never refactorises.
    """

    def __init__(self, model, extra, *, tol=1e-8, max_iter=200):
        self.model = model
        self.extra = extra.tocsr()
        self.size = self.extra.shape[0]
        self.host = 3 * model.n
        self.tol = tol
        self.max_iter = max_iter
        self._key = None
        self._lu = None
        self._lock = Lock()
        self.factorizations = 0
        # Diagnostic counters (every call, main and contact-compliance solves); never hashed.
        self.solves = 0
        self.pcg_iterations = 0

    def operator(self, x, rot, mu, kappa):
        y = self.extra @ x
        y[:self.host] += self.model.apply(x[:self.host], rot, mu, kappa)
        return y

    def _factor(self, mu, kappa, structural):
        qm, qk = v3.quantise(mu), v3.quantise(kappa)
        digest = hashlib.sha256()
        extra = self.extra.copy(); extra.sort_indices()
        for part in (qm, qk, self.model.elements, extra.indptr, extra.indices, extra.data, structural):
            digest.update(np.ascontiguousarray(part).tobytes())
        key = digest.hexdigest()
        if key != self._key:
            host = self.model.assemble(qm, qk)
            padded = sparse.block_diag((host, sparse.csr_matrix((self.size - self.host,) * 2)), format='csr')
            keep = ~structural
            a = (padded + extra).tocsc()[keep][:, keep].tocsc()
            diagonal = np.abs(a.diagonal())
            shift = np.where(diagonal > 0., 0., max(float(diagonal.max(initial=0.)), 1e-12))
            a = (a + sparse.diags(shift)).tocsc()
            self._lu = splu(a, permc_spec='COLAMD', options=dict(SymmetricMode=True))
            self._keep = keep
            self._key = key
            self.factorizations += 1
        return self._lu, self._keep

    def solve(self, rot, mu, kappa, rhs, x0, stopped=None, structural=None):
        """PCG with ``stopped`` dofs held at ``x0``.

        ``structural`` (a subset of ``stopped`` that rarely changes: supports
        of controls, floating components, fixed coupled nodes) is removed from
        the factor; the remaining stops are projected out of the same factor.
        """
        stopped = np.zeros(self.size, bool) if stopped is None else np.asarray(stopped, bool)
        structural = stopped if structural is None else np.asarray(structural, bool) & stopped
        free = ~stopped
        self.solves += 1
        if not free.any():
            return x0.copy(), 0, 0.
        from . import reference_paths
        if reference_paths.use_reference('hex-factor-eager'):
            self._factor(mu, kappa, structural)   # the replaced path: key and factor before the residual check

        def op(v):
            full = np.zeros(self.size); full[free] = v
            return self.operator(full, rot, mu, kappa)[free]

        x = x0[free].copy()
        r = (rhs - self.operator(x0, rot, mu, kappa))[free]
        fixed_part = np.where(free, 0., x0)
        norm_b = float(np.linalg.norm((rhs - self.operator(fixed_part, rot, mu, kappa))[free])) or 1.
        res = float(np.linalg.norm(r)) / norm_b
        it = 0
        if res > self.tol:
            # The preconditioner is needed only when PCG iterates; a tick already within tolerance at x0
            # neither hashes the key nor factors. The factor is a pure function of its key, so a later
            # factorisation of the same key gives the same bits.
            lu, keep = self._factor(mu, kappa, structural)
            free_in_keep = free[keep]

            def precondition(v):
                part = np.zeros(int(keep.sum())); part[free_in_keep] = v
                return lu.solve(part)[free_in_keep]

            z = precondition(r)
            p = z.copy(); rz = float(r @ z)
            while it < self.max_iter:
                ap = op(p)
                curvature = float(p @ ap)
                if not math.isfinite(curvature) or curvature <= 0 or rz <= 0:
                    raise ValueError('TISSUE_MECHANICS_SOLVE_DID_NOT_CONVERGE')
                alpha = rz / curvature
                x += alpha * p; r -= alpha * ap
                it += 1
                res = float(np.linalg.norm(r)) / norm_b
                if res <= self.tol:
                    break
                z = precondition(r)
                rz_new = float(r @ z)
                p = z + (rz_new / rz) * p; rz = rz_new
        self.pcg_iterations += it
        full = x0.copy(); full[free] = x
        return full, it, res


def memory_load(model, z, rot, coefficient):
    stress = z.reshape(-1, 24) @ model.ref['k_dev']
    forces = coefficient[:, None, None] * stress.reshape(-1, 8, 3)
    return model._scatter @ np.einsum('eij,eaj->eai', rot, forces).ravel()


def equilibrium_terms(model, law, z, rot, dt):
    """Effective shear modulus and the corotational/memory right-hand side of one tick."""
    gammas = _gammas(law, dt)
    branches = branch_moduli(model, law)
    mu = model.mu + sum(g * b for g, b in zip(gammas, branches, strict=True))
    rhs = model.rotation_load(rot, mu, model.kappa)
    for g, b, memory in zip(gammas, branches, z, strict=True):
        rhs = rhs + g * memory_load(model, memory, rot, b)
    return mu, rhs, gammas


def update_memory(model, z, u, rot, gammas):
    corotated = model.corotated(u, rot)
    return np.stack([g * memory + (1. - g) * corotated for g, memory in zip(gammas, z, strict=True)])


# --------------------------------------------------------------------------- tip-scale surface compliance

_surface_green_cache = {}


def surface_green(nu):
    """FE surface Green's function of a unit-modulus, unit-spacing half-space (normal load at a node).

    Returns (distances, compliance) in units of 1/(mu h): the normal surface
    displacement at a node at that distance (in element widths) from a unit
    normal point load. Computed once per Poisson ratio on a 16 x 16 x 8 block
    with the revision-4 far-field support, by a direct sparse solve.
    """
    key = float(nu)
    cached = _surface_green_cache.get(key)
    if cached is not None:
        return cached
    n = (16, 16, 8)
    model, ijk = unit_block(n, 1., origin=(-8., -8., -8.), mu=1., kappa=v3.lame_to_bulk(1., nu))
    top = ijk[:, 2] == n[2]
    centre = np.flatnonzero(top & (ijk[:, 0] == 8) & (ijk[:, 1] == 8))[0]
    springs = robin_springs(model, ijk, n, model.nodes[centre], faces=('x0', 'x1', 'y0', 'y1', 'z0'))
    a = (model.assemble(model.mu, model.kappa) + springs).tocsc()
    load = np.zeros(3 * model.n); load[3 * centre + 2] = -1.
    u = splu(a, permc_spec='COLAMD').solve(load).reshape(-1, 3)
    samples = {}
    for node in np.flatnonzero(top):
        d = float(np.linalg.norm(model.nodes[node, :2] - model.nodes[centre, :2]))
        if d <= 4. + 1e-9:
            samples.setdefault(round(d, 9), []).append(-u[node, 2])
    distances = np.array(sorted(samples))
    values = np.array([float(np.mean(samples[d])) for d in distances])
    result = (distances, np.round(values, 12))
    _surface_green_cache[key] = result
    return result


def mesh_compliance(nu, mu, spacing, node_positions, node_weights, *, calibration=None):
    """FE half-space compliance (mm/N) of a normal load spread over nodes with ``node_weights``."""
    distances, values = surface_green(nu) if calibration is None else calibration
    positions = np.asarray(node_positions, float)
    w = np.asarray(node_weights, float)
    d = np.linalg.norm(positions[:, None] - positions[None], axis=2) / spacing
    far = (1. - nu) / (2. * math.pi * np.maximum(d, 1e-12))
    g = np.where(d <= distances[-1], np.interp(d, distances, values), far)
    return float(w @ g @ w) / (mu * spacing)


def hertz_force(e_star, radius, depth):
    return 4. / 3. * e_star * math.sqrt(radius) * max(depth, 0.) ** 1.5


def hertz_depth(e_star, radius, force):
    return (3. * max(force, 0.) / (4. * e_star * math.sqrt(radius))) ** (2. / 3.)


def compliant_contact_force(demand, compliance, mesh, e_star, radius):
    """Force F >= 0 with hertz_depth(F) + max(compliance - mesh, 0) F = demand (monotone; bisection)."""
    if demand <= 0.:
        return 0.
    extra = max(compliance - mesh, 0.)
    high = hertz_force(e_star, radius, demand)
    low = 0.
    for _ in range(200):
        mid = .5 * (low + high)
        if hertz_depth(e_star, radius, mid) + extra * mid > demand:
            high = mid
        else:
            low = mid
        if high - low <= 1e-15 * max(high, 1e-30):
            break
    return .5 * (low + high)


# --------------------------------------------------------------------------- synthetic blocks (controls)

def unit_block(n, h, origin=(0., 0., 0.), mu=600e-6, kappa=None, nu=.495):
    """Structured block model of n=(nx, ny, nz) elements of edge h (controls and calibration)."""
    nx, ny, nz = n
    ii, jj, kk = np.meshgrid(np.arange(nx + 1), np.arange(ny + 1), np.arange(nz + 1), indexing='ij')
    ijk = np.column_stack([ii.ravel(), jj.ravel(), kk.ravel()])
    nodes = ijk * h + np.asarray(origin, float)
    e = np.argwhere(np.ones((nx, ny, nz), bool))
    def nid(a):
        return (a[:, 0] * (ny + 1) + a[:, 1]) * (nz + 1) + a[:, 2]
    elements = np.stack([nid(e + c) for c in v3.CORNERS], axis=1)
    kappa = v3.lame_to_bulk(mu, nu) if kappa is None else kappa
    model = v3.GridModel(v3.reference_element(np.eye(3) * h), nodes, elements,
                         np.full(len(elements), mu), np.full(len(elements), kappa))
    return model, ijk


def robin_springs(model, ijk, n, centre, *, faces, coefficient=1.5):
    """Isotropic k = c mu A / r on the named outer faces (x0, x1, y0, y1, z0, z1) of a unit block."""
    h = float(model.ref['edges'][0, 0])
    area = np.zeros(model.n)
    for name in faces:
        axis = 'xyz'.index(name[0])
        value = 0 if name[1] == '0' else n[axis]
        on = ijk[:, axis] == value
        interior = np.ones(model.n)
        for other in range(3):
            if other != axis:
                interior *= np.where((ijk[:, other] == 0) | (ijk[:, other] == n[other]), .5, 1.)
        area[on] += h * h * interior[on]
    r = np.maximum(np.linalg.norm(model.nodes - centre, axis=1), h)
    k = coefficient * float(model.mu.mean()) * area / r
    return sparse.diags(np.repeat(k, 3), format='csr')


# --------------------------------------------------------------------------- holds

def _hand_of(engine, hold):
    return next((hand for hand, value in engine.state['holds'].items() if value is hold), None)


def suction_hold_stiffness(e_pa, nu, radius_mm):
    """Rigid flat circular punch on a half-space: k = 2 a E / (1 - nu^2) (N/mm for E in N/mm^2)."""
    return 2. * radius_mm * (e_pa * 1e-6) / (1. - nu * nu)


def hold_targets(engine, hold):
    """Per-cell hold spring stiffness (N/mm) and target displacement (mm) under revision 4.

    A Frazier hold is a rigid flat punch of the stock mouth's inner radius:
    its total stiffness is derived from the held tissue modulus instead of a
    fixed per-cell spring; it is shared by the held cells by retained volume.
    Other holds keep the shared per-cell hold spring. The 3 mm displacement
    clamp of revision 3 is not applied to targets (node admission bounds the
    field instead); the shared force cap still bounds each spring's drive.
    """
    from . import surgical_deformation_v2 as lattice
    from . import surgical_suction_traction as suction

    _, data = build(engine)
    law = engine.state[FIELD]['material']
    cells = hold['cells']
    rows = [data['rows'].get(c) for c in cells]
    fractions = np.array([1. if row is None else float(data['volumes'][row]) for row in rows])
    settings = lattice._settings(engine)
    hand = _hand_of(engine, hold)
    if hand is not None and engine.state['slots'][hand]['instrument'] == suction.INSTRUMENT and cells:
        from .surgical_tool_profiles import frazier_suction_mouth
        nu = law['poissonRatio']
        mu = np.array([float(data['cellMu'][row]) if row is not None else 0. for row in rows])
        young = float(np.mean(mu)) * 2. * (1. + nu) * 1e6
        total = suction_hold_stiffness(young, nu, frazier_suction_mouth().inner_radius_mm)
        springs = total * fractions / len(cells)
    else:
        springs = settings['holdStiffnessNPerMm'] * fractions
    delta = np.subtract(hold['target'], hold['origin'])
    compensation = suction.hold_shift_compensation(engine, hold)
    targets = np.broadcast_to(delta, (len(cells), 3)).copy()
    for row, c in enumerate(cells):
        targets[row] += hold['baseDisplacements'].get(str(c), [0., 0., 0.])
        if c in compensation:
            targets[row] += compensation[c]
    limit = settings['maxForceN'] / np.maximum(springs, 1e-15)
    targets *= np.minimum(1., limit / np.maximum(np.linalg.norm(targets, axis=1), 1e-15))[:, None]
    return springs, targets


def _box_contains(state, cells, shape, origin=None, margin=0):
    """All cells inside the box, ``margin`` source cells clear of its faces."""
    origin = np.asarray(state['originIndex'] if origin is None else origin)
    size = np.asarray(state['elementCounts']) * state['declaration']['cellsPerElement']
    if not cells:
        return True
    ijk = np.column_stack(np.unravel_index(np.asarray(sorted(cells), np.int64), shape))
    return bool(np.all((ijk >= origin + margin) & (ijk < origin + size - margin)))


def _shift_to(engine, state, point_ras):
    """Whole-element origin shift that centres the box on ``point_ras`` (index units)."""
    s = state['declaration']['cellsPerElement']
    origin = np.asarray(state['originIndex'])
    blocks = np.asarray(state['elementCounts'])
    index = engine.scene.inverse[:3, :3] @ np.asarray(point_ras, float) + engine.scene.inverse[:3, 3]
    offset = index - (origin + s * blocks / 2. - .5)
    return offset, origin + s * np.rint(offset / s).astype(np.int64)


def begin_hold(engine, hand, cells, position):
    from . import surgical_deformation_v2 as lattice

    state = engine.state[FIELD]
    removed = set(engine.state['removed'])
    held = {c for key, hold in engine.state['holds'].items() if key != hand for c in hold['cells']}
    cells = [c for c in sorted(set(cells) - removed) if lattice._material(engine, c) in v3._SOFT]
    if not cells:
        return
    if (held | lattice.rigid_cells(engine)).intersection(cells):
        raise ValueError('MATERIAL_ALREADY_HELD')
    _, data = build(engine)
    if any(c not in data['rows'] for c in cells) and 'multiPatch' not in state:
        # (multiPatchRevision 1 places a patch around the new hold at the next tick.)
        _, origin = _shift_to(engine, state, position)
        keep = sorted(held | set(cells))
        if not state['declaration'].get('recentre', True) or not _box_contains(state, keep, engine.scene.shape, origin):
            raise ValueError('TISSUE_MECHANICS_HOLD_OUTSIDE_DOMAIN')
        state['originIndex'] = origin.tolist()
        state['recentres'] += 1
        _, data = build(engine)
        if any(c not in data['rows'] for c in cells):
            raise ValueError('TISSUE_MECHANICS_HOLD_OUTSIDE_DOMAIN')
    position = lattice._position(position).tolist()
    engine.state['holds'][hand] = {'cells': cells, 'origin': position, 'target': position[:], 'offset': [0, 0, 0],
        'baseDisplacements': {str(c): engine.state['deformation'].get(str(c), [0., 0., 0.])[:] for c in cells}}


def can_carry_hold(engine, hand, cells, position):
    """Check the same support that a seated Frazier hold would obtain, before attaching it."""
    _, data = build(engine)
    if 'multiPatch' not in engine.state[FIELD] and all(c in data['rows'] for c in cells):
        return True
    trial = engine._transition_clone()
    state = trial.state[FIELD]
    try:
        begin_hold(trial, hand, cells, position)
        if 'multiPatch' in state:
            arrangement = _arrange(trial, state)
            if hand in arrangement['secondaryHolds']:
                _swap_patch(trial, state)
        _, data = build(trial)
    except ValueError as error:
        if str(error) in ('TISSUE_MECHANICS_HOLD_OUTSIDE_DOMAIN', 'TISSUE_MULTI_PATCH_HOLDS_DO_NOT_FIT_ONE_PATCH',
                          'MATERIAL_ALREADY_HELD'):
            return False
        raise
    return all(c in data['rows'] for c in cells)


# --------------------------------------------------------------------------- re-centring

_TISSUE_REACH_CELLS = 2


def _near_tissue(engine, point):
    """Retained soft tissue within two source cells of ``point`` (a tool that can load the patch)."""
    scene = engine.scene
    index = np.rint(scene.inverse[:3, :3] @ np.asarray(point, float) + scene.inverse[:3, 3]).astype(np.int64)
    lo = np.maximum(index - _TISSUE_REACH_CELLS, 0)
    hi = np.minimum(index + _TISSUE_REACH_CELLS + 1, scene.shape)
    if np.any(hi <= lo):
        return False
    labels = scene.labels[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
    soft = [label for label, region in engine.by_label.items() if region['material'] in v3._SOFT]
    hit = np.isin(labels, soft)
    if not hit.any():
        return False
    removed = set(engine.state['removed'])
    cells = np.ravel_multi_index((np.argwhere(hit) + lo).T, scene.shape)
    return any(int(c) not in removed for c in cells)


def load_centroid(engine):
    """Mean of the held patches (one point each) and of inserted tool tips within reach of retained tissue."""
    points = [engine.scene.points(hold['cells']).mean(axis=0) for _, hold in sorted(engine.state['holds'].items())
              if 'target' in hold and hold['cells']]
    points += [slot['position'] for hand, slot in sorted(engine.state['slots'].items())
               if slot['inserted'] and hand not in engine.state['holds'] and _near_tissue(engine, slot['position'])]
    return np.mean(np.asarray(points, float), axis=0) if points else None


def recentre(engine, state):
    """Move the box by whole elements when the load centroid leaves its inner half."""
    if not state['declaration'].get('recentre', True):
        return None
    point = load_centroid(engine)
    if point is None:
        return None
    offset, origin = _shift_to(engine, state, point)
    quarter = state['declaration']['cellsPerElement'] * np.asarray(state['elementCounts']) / 4.
    if np.all(np.abs(offset) <= quarter) or np.array_equal(origin, state['originIndex']):
        return None
    held = sorted({c for hold in engine.state['holds'].values() for c in hold['cells']})
    # Holds keep one element of tissue between them and the far-field support.
    if not _box_contains(state, held, engine.scene.shape, origin, state['declaration']['cellsPerElement']):
        if 'persistence' not in state:
            return 'blocked-by-hold'
        # Persistence revision 1: move as far toward the load as the retained holds allow, so the
        # box covers the held region and as much of the working region as fits.
        origin = _clamp_to_holds(engine, state, origin, held)
        if origin is None or np.array_equal(origin, state['originIndex']):
            return 'blocked-by-hold'
        state['originIndex'] = origin.tolist()
        state['recentres'] += 1
        return 'recentred-toward-hold'
    state['originIndex'] = origin.tolist()
    state['recentres'] += 1
    return 'recentred'


def _clamp_to_holds(engine, state, target, held):
    """The whole-element origin closest to ``target`` that keeps every held cell one element inside."""
    s = state['declaration']['cellsPerElement']
    current = np.asarray(state['originIndex'], np.int64)
    size = np.asarray(state['elementCounts']) * s
    ijk = np.column_stack(np.unravel_index(np.asarray(held, np.int64), engine.scene.shape))
    lower = ijk.max(axis=0) + s + 1 - size
    upper = ijk.min(axis=0) - s
    k_min = -((current - lower) // s)          # ceil((lower - current) / s)
    k_max = (upper - current) // s
    if np.any(k_min > k_max):
        return None
    k = np.clip((np.asarray(target, np.int64) - current) // s, k_min, k_max)
    return current + s * k


# --------------------------------------------------------------------------- persistence (persistenceRevision 1)
#
# Elements that leave the box are kept in a dormant store keyed by their global element id (the
# material identity of the source-grid block) with the simulated time they went dormant. Their
# published ``deformation`` entries stay. While dormant they are unloaded (holds always stay in the
# box) and relax by the patch's own two-branch solid: with zero external load the branch memories
# obey dq_i/dt = (e - q_i) / tau_i with e = sum_j r_j q_j / (1 + sum_j r_j), whose exact propagator
# is applied in closed form on re-entry; the published displacement follows the same modes.

PERSISTENCE_SCHEMA = 'resectionlab.tissue-persistence.v1'
FRACTURE_SCHEMA = 'resectionlab.tissue-fracture.v1'
# Numerical floor, not a physical threshold: a dormant record whose displacement and branch memories
# are all below 1 nm is dropped (its cells are then at rest to within 1 nm).
_DORMANT_FLOOR_MM = 1e-6
# Publication cadence of dormant displacement. A record is republished every tick while its fast
# free-recovery mode is still significant (``youngSeconds`` = 5 fast retardation times, the fast term
# then below 1 %), then once per simulated second in a slice chosen by its global element id, so no
# tick scans the store.
_DORMANT_REFRESH_SECONDS = 1.
_YOUNG_BUCKET = 'young'
_MINIMUM_LIGAMENT_PAIRS = 1
CORNER_OFFSETS = v3.CORNERS


def initial_persistence(law):
    rates, _ = free_recovery_modes(law)
    return {'schema': PERSISTENCE_SCHEMA, 'revision': PERSISTENCE_REVISION, 'floorMm': _DORMANT_FLOOR_MM,
            'refreshSeconds': _DORMANT_REFRESH_SECONDS, 'youngSeconds': float(5. / -rates.min()),
            'freeRecoveryRatesPerSecond': rates.tolist(), 'buckets': {}, 'dormantElements': 0,
            'dormantCells': 0, 'left': 0, 'entered': 0, 'pruned': 0, 'dropped': 0}


def _world_time(engine, ticks_ahead=0):
    """Simulated time of the world clock's tick boundary ``ticks + ticks_ahead``."""
    from . import surgical_world_clock as clock
    c = engine.state[clock.FIELD]
    return float(c['originSeconds'] + (c['ticks'] + ticks_ahead) / c['rateHz'])


def _refresh_ticks(engine, store):
    from . import surgical_world_clock as clock
    return max(1, int(round(engine.state[clock.FIELD]['rateHz'] * store['refreshSeconds'])))


_free_recovery_cache = {}


def free_recovery_modes(law):
    """Rates (1/s, ascending) and spectral projectors (b, b, b) of the unloaded Prony solid.

    dq_i/dt = (e - q_i) / tau_i, e = sum_j r_j q_j / (1 + sum_j r_j). With R = diag(r),
    T = diag(tau): A = (R T)^-1 S, S = r r^T / (1 + sum r) - R symmetric negative definite, so A has
    real negative eigenvalues; with W = (R T)^1/2 and M = W^-1 S W^-1 = V L V^T the propagator is
    exp(A t) = sum_m exp(l_m t) W^-1 v_m v_m^T W.
    """
    key = json.dumps(law['prony'])
    cached = _free_recovery_cache.get(key)
    if cached is not None:
        return cached
    ratios = np.array([r for r, _ in law['prony']], float)
    taus = np.array([t for _, t in law['prony']], float)
    if not np.all(ratios > 0.) or not np.all(taus > 0.):
        raise ValueError('TISSUE_PERSISTENCE_REQUIRES_POSITIVE_PRONY_BRANCHES')
    weight = np.sqrt(ratios * taus)
    s_matrix = np.outer(ratios, ratios) / (1. + ratios.sum()) - np.diag(ratios)
    rates, vectors = np.linalg.eigh(s_matrix / np.outer(weight, weight))
    projectors = np.stack([np.outer(v / weight, v * weight) for v in vectors.T])
    _free_recovery_cache[key] = rates, projectors
    return rates, projectors


def free_recovery(law, seconds):
    """Exact propagator (b x b) of the branch memories over ``seconds``: q(t) = P q(0)."""
    rates, projectors = free_recovery_modes(law)
    return np.tensordot(np.exp(rates * float(seconds)), projectors, 1)


def _gid_low(shape, s, gid):
    """Source-index low corner of the block with global element id ``gid``."""
    y, z = int(shape[1]) + 2 * s, int(shape[2]) + 2 * s
    return np.array([gid // (y * z) - s, (gid // z) % y - s, gid % z - s], np.int64)


def _element_cells(shape, s, gid):
    low = _gid_low(shape, s, gid)
    ijk = (np.indices((s, s, s)).reshape(3, -1).T + low)
    ijk = ijk[np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)]
    return [int(c) for c in np.ravel_multi_index(ijk.T, shape)] if len(ijk) else []


def displacement_modes(law, entries):
    """Modal amplitudes a_m of the displacement factor f(t) = sum_m a_m exp(l_m t), f(0) = 1.

    The record's displacement (corner offsets and published cells) scales with the elastic strain
    its memories sustain in free recovery, e(t) = sum_j r_j q_j(t) / (1 + sum r), projected on e(0).
    A record without sustained strain (tissue carried rigidly by its neighbours) follows the slowest
    mode.
    """
    rates, projectors = free_recovery_modes(law)
    ratios = np.array([r for r, _ in law['prony']], float)
    memories = [np.asarray(entries[key][1:], float) for key in sorted(entries)]
    e0 = np.concatenate([np.tensordot(ratios, z, 1).ravel() for z in memories])
    norm = float(e0 @ e0)
    if norm <= (1e-3 * _DORMANT_FLOOR_MM) ** 2:
        return [0.] * (len(rates) - 1) + [1.]
    amplitudes = []
    for projector in projectors:
        em = np.concatenate([np.tensordot(ratios @ projector, z, 1).ravel() for z in memories])
        amplitudes.append(float(em @ e0) / norm)
    return amplitudes


def _factor(law, record, seconds):
    rates, _ = free_recovery_modes(law)
    return float(sum(a * math.exp(float(rate) * seconds) for a, rate in zip(record['modes'], rates, strict=True)))


def dormant_entry(value):
    """A history entry [corners, *branch memories] as one flat list (compact dormant storage)."""
    return [float(x) for x in np.asarray(value, float).ravel()]


def _entry_arrays(flat):
    array = np.asarray(flat, float).reshape(-1, 8, 3)
    return array[0], array[1:]


def _published(record):
    return np.asarray(record['published'], float).reshape(-1, 3)


def decayed_record(law, record, seconds):
    """(history entries, displacement factor, peak magnitude) of a dormant record after ``seconds``."""
    keys = sorted(record['entries'])
    propagator = None if seconds == 0. else free_recovery(law, seconds)
    factor = 1. if seconds == 0. else _factor(law, record, seconds)
    entries, peak = {}, 0.
    for key in keys:
        u, z = _entry_arrays(record['entries'][key])
        if propagator is not None:
            u = factor * u
            z = np.einsum('ij,j...->i...', propagator, z)
        entries[key] = [u.tolist(), *[branch.tolist() for branch in z]]
        peak = max(peak, float(np.abs(u).max(initial=0.)), float(np.abs(z).max(initial=0.)))
    if record['cells']:
        peak = max(peak, abs(factor) * float(np.abs(_published(record)).max()))
    return entries, factor, peak


def _write_published(deformation, record, factor):
    for cell, d0 in zip(record['cells'], _published(record), strict=True):
        deformation[str(cell)] = [factor * float(x) for x in d0]


def _box_gids(engine, state):
    s = state['declaration']['cellsPerElement']
    blocks = np.asarray(state['elementCounts'])
    ijk = np.indices(blocks).reshape(3, -1).T
    return global_element_ids(engine.scene.shape, state['originIndex'], s, ijk)


def _editable_bucket(store, name, edited):
    """The bucket ``name`` for editing: copy-on-write once per call site pass (``edited`` set).

    Contract relied on by state digests and transition copies: a bucket dict, once bound in the
    store, is never mutated in place. A change binds a new dict under the same name; records are
    never mutated after creation and move between buckets as the same objects.
    """
    if name not in edited:
        store['buckets'][name] = dict(store['buckets'].get(name, {}))
        edited.add(name)
    return store['buckets'][name]


def _pop_record(store, gid, period, edited):
    for name in (_YOUNG_BUCKET, str(gid % period)):
        bucket = store['buckets'].get(name)
        if not bucket or str(gid) not in bucket:
            continue
        bucket = _editable_bucket(store, name, edited)
        record = bucket.pop(str(gid))
        if record is not None:
            if not bucket:
                del store['buckets'][name]
                edited.discard(name)
            store['dormantElements'] -= 1
            store['dormantCells'] -= len(record['cells'])
            return record
    return None


def dormant_record(state, gid, period):
    """The dormant record of a global element id, or None (read-only)."""
    store = state.get('persistence')
    if store is None:
        return None
    for name in (_YOUNG_BUCKET, str(gid % period)):
        record = store['buckets'].get(name, {}).get(str(gid))
        if record is not None:
            return record
    return None


def persistence_transfer(engine, state, data):
    """On a box move: elements that left go dormant; dormant elements back in the box are restored.

    Runs only when the box moved since the last publication, and costs the box plus the active
    history (never the dormant store).
    """
    store = state['persistence']
    box = [list(state['originIndex']), list(state['elementCounts'])]
    if state['publishedBox'] is None or state['publishedBox'] == box:
        return None
    shape = engine.scene.shape
    s = state['declaration']['cellsPerElement']
    law = state['material']
    now = _world_time(engine)
    period = _refresh_ticks(engine, store)
    origin = np.asarray(state['originIndex'])
    size = np.asarray(state['elementCounts']) * s
    current = set(data['elementIds'])
    leaving = {}
    for key in state['history']:
        if key in current:
            continue
        gid = int(key.split(':', 1)[0])
        low = _gid_low(shape, s, gid)
        if np.all((low >= origin) & (low < origin + size)):
            continue            # material removed inside the box: dropped as before
        leaving.setdefault(gid, []).append(key)
    deformation = engine.state['deformation']
    carried = _carried(engine)
    report = {'left': 0, 'entered': 0, 'dropped': 0}
    edited = set()
    young = _editable_bucket(store, _YOUNG_BUCKET, edited) if leaving else None
    for gid in sorted(leaving):
        entries = {key: state['history'][key] for key in sorted(leaving[gid])}
        cells = [c for c in _element_cells(shape, s, gid) if str(c) in deformation and c not in carried]
        young[str(gid)] = {'sinceSeconds': now, 'modes': displacement_modes(law, entries),
                           'entries': {key: dormant_entry(value) for key, value in entries.items()},
                           'cells': cells, 'published': [float(x) for c in cells for x in deformation[str(c)]]}
        store['dormantElements'] += 1
        store['dormantCells'] += len(cells)
        report['left'] += 1
    present = set(int(g) for g in data['globalElementIds'])
    for gid in sorted(int(g) for g in _box_gids(engine, state)):
        record = _pop_record(store, gid, period, edited)
        if record is None:
            continue
        if gid not in present:
            report['dropped'] += 1          # its material was removed while dormant
            continue
        entries, _, _ = decayed_record(law, record, now - record['sinceSeconds'])
        state['history'].update(entries)
        _forget_history()               # the mapping changed in place
        report['entered'] += 1
    for key in report:
        store[key] += report[key]
    return report


def persistence_refresh(engine, state):
    """Publish the young records and one cadence slice of the store at the end of this tick.

    Records older than ``youngSeconds`` move to their cadence slice; a record below the floor is
    pruned with its published cells.
    """
    from . import surgical_world_clock as clock

    store = state['persistence']
    period = _refresh_ticks(engine, store)
    law = state['material']
    end = _world_time(engine, 1)
    deformation = engine.state['deformation']
    report = {'refreshed': 0, 'pruned': 0}
    edited = set()
    young = store['buckets'].get(_YOUNG_BUCKET)
    if young:
        aged = []
        for gid in sorted(young, key=int):
            record = young[gid]
            age = end - record['sinceSeconds']
            _write_published(deformation, record, _factor(law, record, age))
            report['refreshed'] += 1
            if age >= store['youngSeconds']:
                aged.append(gid)
        if aged:
            young = _editable_bucket(store, _YOUNG_BUCKET, edited)
            for gid in aged:
                _editable_bucket(store, str(int(gid) % period), edited)[gid] = young.pop(gid)
            if not young:
                del store['buckets'][_YOUNG_BUCKET]
    name = str(engine.state[clock.FIELD]['ticks'] % period)
    bucket = store['buckets'].get(name)
    if not bucket:
        return report
    for gid in sorted(bucket, key=int):
        record = bucket[gid]
        _, factor, peak = decayed_record(law, record, end - record['sinceSeconds'])
        if peak < store['floorMm']:
            for cell in record['cells']:
                deformation.pop(str(cell), None)
            bucket = _editable_bucket(store, name, edited)
            del bucket[gid]
            store['dormantElements'] -= 1
            store['dormantCells'] -= len(record['cells'])
            report['pruned'] += 1
            continue
        _write_published(deformation, record, factor)
        report['refreshed'] += 1
    if not bucket:
        del store['buckets'][name]
    store['pruned'] += report['pruned']
    return report


def robin_anchor(engine, data):
    """Persisted displacement of the dormant tissue at each far-field-supported node, or None.

    Under persistence revision 1 the far-field spring of a box face is a Robin transmission
    condition toward the displacement trace of the dormant tissue just outside the box: the mean of
    the stored corner value of each dormant element sharing the node, at the record's current
    free-recovery factor. The neighbour's traction trace is not included (it would need the dormant
    layer's solve). With no dormant element at a node its anchor is zero, the revision-4 support.
    """
    state = engine.state[FIELD]
    store = state['persistence']
    # multiPatchRevision 1: the other resident patch's last published corner trace, by element id.
    neighbour = engine.__dict__.get('_tissue_neighbour_trace')
    if store['dormantElements'] == 0 and not neighbour:
        return None
    halo = data.get('robinHalo')
    if halo is None:
        s = data['s']
        shape = engine.scene.shape
        nodes = np.flatnonzero(data['robinMuArea'] > 0)
        node_ijk = np.column_stack(np.unravel_index(data['node_ids'][nodes], data['node_shape']))
        corner = data['origin'] + s * node_ijk
        low, high = data['origin'], data['origin'] + s * data['blocks']
        rows, gids, corners = [], [], []
        y, z = int(shape[1]) + 2 * s, int(shape[2]) + 2 * s
        for slot, offset in enumerate(CORNER_OFFSETS):
            element = corner - s * offset
            outside = np.any((element < low) | (element >= high), axis=1)
            ids = ((element[:, 0] + s) * y + (element[:, 1] + s)) * z + (element[:, 2] + s)
            rows.append(np.flatnonzero(outside)); gids.append(ids[outside]); corners.append(np.full(outside.sum(), slot))
        halo = data['robinHalo'] = (nodes, np.concatenate(rows), np.concatenate(gids), np.concatenate(corners))
    nodes, rows, gids, corners = halo
    period = _refresh_ticks(engine, store)
    now = _world_time(engine)
    law = state['material']
    total = np.zeros((len(nodes), 3))
    count = np.zeros(len(nodes))
    factors = {}
    for row, gid, slot in zip(rows.tolist(), gids.tolist(), corners.tolist()):
        record = dormant_record(state, gid, period)
        if record is None:
            trace = neighbour.get(gid) if neighbour else None
            if trace is not None:
                total[row] += trace[3 * slot:3 * slot + 3]
                count[row] += 1
            continue
        factor = factors.get(gid)
        if factor is None:
            factor = factors[gid] = _factor(law, record, now - record['sinceSeconds'])
        entries = record['entries']
        flat = entries[min(entries)]
        total[row] += factor * np.asarray(flat[3 * slot:3 * slot + 3], float)
        count[row] += 1
    if not count.any():
        return None
    anchor = np.zeros((len(data['node_ids']), 3))
    anchor[nodes] = total / np.maximum(count, 1)[:, None]
    return anchor


def _box_cell_keys(engine, state):
    """String keys of every in-grid source cell of the current box (cached per box)."""
    s = state['declaration']['cellsPerElement']
    key = (id(engine.scene), tuple(state['originIndex']), tuple(state['elementCounts']), s)
    cached = engine.__dict__.get('_tissue_v4_box_keys')
    if cached is not None and cached[0] == key:
        return cached[1]
    origin = np.asarray(state['originIndex'])
    ijk = np.indices(np.asarray(state['elementCounts']) * s).reshape(3, -1).T + origin
    ijk = ijk[np.all((ijk >= 0) & (ijk < np.asarray(engine.scene.shape)), axis=1)]
    keys = set(str(int(c)) for c in np.ravel_multi_index(ijk.T, engine.scene.shape)) if len(ijk) else set()
    engine._tissue_v4_box_keys = key, keys
    return keys


def _persistence_report(engine, state, transfer):
    store = state['persistence']
    report = {**persistence_refresh(engine, state), **(transfer or {}),
              'dormantElements': store['dormantElements'], 'dormantCells': store['dormantCells']}
    element_mm3 = engine.scene.voxel_mm3 * state['declaration']['cellsPerElement'] ** 3
    # Stored numbers per mm^3 of dormant tissue: 24 corner values for the displacement and for each
    # branch memory, plus three per published cell.
    branches = len(state['material']['prony'])
    report['dormantFloatsPerMm3'] = ((24. * (1 + branches) + 4. * store['dormantCells'] / store['dormantElements'])
                                     / element_mm3 if store['dormantElements'] else 0.)
    return report


def _publish_persistent(engine, state, model, data, u, z):
    """Publication under persistence revision 1: the box owns only its own cells.

    Cells outside the box keep their entries (dormant tissue, or another writer's), so no scan of
    the whole displacement ledger is needed.
    """
    corner_offsets = u.reshape(-1, 3)[model.elements]
    source_displacement = data['interpolation'] @ u.reshape(-1, 3)
    keep = corner_offsets.any(axis=(1, 2)) | z.any(axis=(0, 2, 3))
    if 'pieceKeys' in data:
        keep |= data['pieceKept']      # a missing piece entry then always means a new piece
    state['history'] = _history_rows(data, corner_offsets, z, keep)
    _seed_history(state, model, data, u, z, keep)
    deformation = engine.state['deformation']
    owned = deformation.keys() & _box_cell_keys(engine, state)
    if data.get('fragmentCells'):
        owned -= {str(c) for c in data['fragmentCells']}      # detached tissue keeps its frozen place
    if _carried(engine):
        owned -= {str(c) for c in _carried(engine)}           # staticLatticeRevision: not this writer's
    for key in owned:
        del deformation[key]
    _write_displacements(deformation, data, source_displacement)
    state['publishedBox'] = [list(state['originIndex']), list(state['elementCounts'])]
    return source_displacement


# --------------------------------------------------------------------------- local admission

def _barrier_table(engine):
    cached = engine.__dict__.get('_tissue_v4_barriers')
    if cached is not None and cached[0] is engine.scene:
        return cached[1]
    labels = engine.scene.labels
    table = np.zeros(int(labels.max(initial=0)) + 1, bool)
    for label, region in engine.by_label.items():
        if region['material'] in _BARRIERS and label < len(table):
            table[label] = True
    engine._tissue_v4_barriers = engine.scene, table
    return table


def crossing_rows(engine, data, old_cells, new_cells, rows=None):
    """Boolean per source row: its sampled path enters a barrier owner or leaves the grid."""
    from . import surgical_brain_shift as shift
    from .surgical_occupancy import values_many

    count = len(data['cells'])
    bad = np.zeros(count, bool)
    candidates = np.arange(count) if rows is None else np.asarray(rows)
    moved_any = np.any(new_cells[candidates] != old_cells[candidates], axis=1)
    candidates = candidates[moved_any]
    if not len(candidates):
        return bad
    base = data['indices'][candidates].astype(float)
    scenario = shift.active_map(engine)
    if scenario is not None:
        base = base + scenario.displacement_vox(data['cells'][candidates])
    inverse = engine.scene.inverse[:3, :3].T
    old = old_cells[candidates]; new = new_cells[candidates]
    start = np.rint(base + old @ inverse).astype(np.int64)
    shape = np.asarray(engine.scene.shape)
    table = _barrier_table(engine)
    labels = engine.scene.labels.ravel()
    exempt = data.get('hostTissueCells', frozenset())
    for alpha in (.25, .5, .75, 1.):
        end = np.rint(base + (old + alpha * (new - old)) @ inverse).astype(np.int64)
        moved = np.flatnonzero(np.any(end != start, axis=1) & ~bad[candidates])
        if not len(moved):
            continue
        points = end[moved]
        outside = np.any((points < 0) | (points >= shape), axis=1)
        bad[candidates[moved[outside]]] = True
        moved, points = moved[~outside], points[~outside]
        if not len(moved):
            continue
        owners = np.asarray(values_many(engine.occupancy(), np.ravel_multi_index(points.T, shape)), np.int64)
        occupied = owners > 0
        hit = np.zeros(len(moved), bool)
        hit[occupied] = table[labels[owners[occupied] - 1]]
        if exempt:
            hit &= ~np.isin(owners - 1, list(exempt))
        bad[candidates[moved[hit]]] = True
    return bad


def _certified_elements(defect, lo, hi, strain):
    """Per element (axis 0 of ``defect``), ``v3._certifies_local_strain`` of that element's Gauss points."""
    if defect.dtype != np.float64 or not all(math.isfinite(value) for value in (lo, hi, strain)):
        return np.zeros(len(defect), bool)
    with np.errstate(over='ignore', invalid='ignore', under='ignore'):
        norm_squared = np.einsum('egij,egij->eg', defect, defect).max(axis=1, initial=0.)
    certified = (norm_squared >= 0.) & (norm_squared < .25 ** 2)
    radius = np.sqrt(np.where(certified, norm_squared, 0.)) * (1. + v3._CERTIFICATE_ROUNDING) + v3._CERTIFICATE_ROUNDING
    margin = v3._CERTIFICATE_GUARD_MARGIN
    return certified & (radius + margin < strain) & (lo + margin < (1. - radius) ** 3) & ((1. + radius) ** 3 < hi - margin)


def limit_violations(law, model, u, stopped_nodes):
    """(nodes over the displacement bound, elements outside strain/volume bounds) among moving nodes."""
    nodes = u.reshape(-1, 3)
    displacement = np.linalg.norm(nodes, axis=1) > law['maximumDisplacementMm']
    elements = np.zeros(len(model.elements), bool)
    moving = ~stopped_nodes[model.elements].all(axis=1)
    if moving.any():
        from . import reference_paths
        defect = np.einsum('eai,gaj->egij', nodes[model.elements[moving]], model.ref['gauss'])
        lo, hi = law['volumeRatioBounds']
        lo, hi, strain = float(lo), float(hi), float(law['maximumCorotatedStrain'])
        if v3._certifies_local_strain(defect, lo, hi, strain):
            pass
        elif not reference_paths.use_reference('hex-strain-batch-certificate'):
            # The same certificate element by element: a certified element passes every check, so
            # only the others are measured (det and SVD act on each matrix of a stack alone).
            open_rows = np.flatnonzero(~_certified_elements(defect, lo, hi, strain))
            if len(open_rows):
                gradient = np.eye(3) + defect[open_rows]
                determinant = np.linalg.det(gradient)
                stretch = np.linalg.svd(gradient, compute_uv=False)
                bad = (((determinant < lo) | (determinant > hi)).any(axis=1)
                       | (np.abs(stretch - 1.) > strain).any(axis=(1, 2)))
                elements[np.flatnonzero(moving)[open_rows[bad]]] = True
        else:
            gradient = np.eye(3) + defect
            determinant = np.linalg.det(gradient)
            stretch = np.linalg.svd(gradient, compute_uv=False)
            bad = (((determinant < lo) | (determinant > hi)).any(axis=1)
                   | (np.abs(stretch - 1.) > law['maximumCorotatedStrain']).any(axis=(1, 2)))
            elements[np.flatnonzero(moving)[bad]] = True
    return displacement & ~stopped_nodes, elements


# --------------------------------------------------------------------------- tick

def _solver(engine, model, extra):
    """One solver per model; the keyed factor is reused while supports, holds and ties are unchanged."""
    extra = extra.tocsr(); extra.sort_indices()
    cached = engine.__dict__.get('_tissue_v4_solver')
    if cached is not None and cached[0] is model and cached[1].size == extra.shape[0]:
        solver = cached[1]
        solver.extra = extra
        return solver
    solver = CoupledSolver(model, extra, tol=1e-8, max_iter=200)
    engine._tissue_v4_solver = model, solver
    return solver


def _responsible_hand(engine, active_hand, contact_hands):
    """One hand answers for strain consequences: the moving hand (the first in slot order when a quantum
    carries two), else the first holding hand, else the first hand in contact."""
    from .surgical_passive_contact import moving_hands
    moving = moving_hands(active_hand)
    if moving:
        return sorted(moving)[0]
    holds = sorted(hand for hand, hold in engine.state['holds'].items() if 'target' in hold)
    if holds:
        return holds[0]
    return sorted(contact_hands)[0] if contact_hands else None


def _history_rows(data, corner_offsets, z, keep):
    """The published ``history`` mapping: kept rows, in row order (one ``tolist`` per array)."""
    from . import reference_paths
    rows = np.flatnonzero(keep)
    if reference_paths.use_reference('hex-publish-rows'):
        return {data['elementIds'][i]: [corner_offsets[i].tolist(), *[memory[i].tolist() for memory in z]]
                for i in rows}
    ids = data['elementIds']
    corners = corner_offsets[rows].tolist()
    memories = [memory[rows].tolist() for memory in z]
    return {ids[i]: [corner, *branch] for i, corner, *branch in zip(rows, corners, *memories, strict=True)}


def _write_displacements(deformation, data, source_displacement):
    """Moved source cells into the displacement ledger, in row order (one ``tolist``)."""
    from . import reference_paths
    rows = np.flatnonzero(source_displacement.any(axis=1))
    if reference_paths.use_reference('hex-publish-rows'):
        for i in rows:
            deformation[str(int(data['cells'][i]))] = source_displacement[i].tolist()
        return
    cells = np.asarray(data['cells'])[rows].tolist()
    deformation.update(zip(map(str, cells), source_displacement[rows].tolist(), strict=True))


def _publish(engine, state, model, data, u, z, previous_box):
    corner_offsets = u.reshape(-1, 3)[model.elements]
    source_displacement = data['interpolation'] @ u.reshape(-1, 3)
    keep = corner_offsets.any(axis=(1, 2)) | z.any(axis=(0, 2, 3))
    if 'pieceKeys' in data:
        keep |= data['pieceKept']      # a missing piece entry then always means a new piece
    state['history'] = _history_rows(data, corner_offsets, z, keep)
    _seed_history(state, model, data, u, z, keep)
    deformation = engine.state['deformation']
    shape = engine.scene.shape
    boxes = [box for box in (previous_box, [state['originIndex'], state['elementCounts']]) if box is not None]
    if deformation and boxes:
        keys = np.fromiter((int(k) for k in deformation), np.int64, len(deformation))
        ijk = np.column_stack(np.unravel_index(keys, shape))
        s = state['declaration']['cellsPerElement']
        owned = np.zeros(len(keys), bool)
        for origin, counts in boxes:
            origin = np.asarray(origin); size = np.asarray(counts) * s
            owned |= np.all((ijk >= origin) & (ijk < origin + size), axis=1)
        if data.get('fragmentCells'):
            owned &= ~np.isin(keys, np.fromiter(data['fragmentCells'], np.int64))
        if _carried(engine):
            owned &= ~np.isin(keys, np.fromiter(_carried(engine), np.int64))
        for key in keys[owned]:
            del deformation[str(int(key))]
    _write_displacements(deformation, data, source_displacement)
    state['publishedBox'] = [list(state['originIndex']), list(state['elementCounts'])]
    return source_displacement


def _strain_consequences(engine, state, model, data, u, rot, dt, hand):
    """Exposure ledger; contusion (strain-time) and tearing at holds through the injury ledger."""
    from . import surgical_injury as injury

    law = state['material']
    exposure = state['exposure']
    if not len(model.elements):
        return {}
    strain = model.strains(u, rot)
    principal = np.linalg.eigvalsh(strain)
    tensile = principal[:, 2]
    compressive = np.maximum(-principal[:, 0], 0.)
    shear = (principal[:, 2] - principal[:, 0]) / 2.
    exposure['peakTensile'] = max(exposure['peakTensile'], float(tensile.max(initial=0.)))
    exposure['peakCompressive'] = max(exposure['peakCompressive'], float(compressive.max(initial=0.)))
    exposure['peakShear'] = max(exposure['peakShear'], float(shear.max(initial=0.)))
    report = {'maxTensileStrain': float(tensile.max(initial=0.)), 'maxCompressiveStrain': float(compressive.max(initial=0.)),
              'maxShearStrain': float(shear.max(initial=0.))}
    measure = np.maximum(compressive, shear)
    over = measure > law['contusionStrain']
    if over.any():
        dose = exposure['doseStrainSeconds']
        rows = np.flatnonzero(over[data['cellElement']])
        newly = []
        for row in rows:
            cell = str(int(data['cells'][row]))
            value = dose.get(cell, 0.) + dt * float(measure[data['cellElement'][row]] - law['contusionStrain'])
            dose[cell] = value
            if value >= law['contusionDoseStrainSeconds'] and int(cell) not in exposure['contused']:
                newly.append(int(cell))
        if newly:
            if hand is None:
                exposure['unattributedCells'] += len(newly)
                exposure['contused'] = sorted(set(exposure['contused']) | set(newly))
            elif injury.converting(engine):
                injury.strain_contusion(engine, 'MECHANICAL_STRAIN_CONTUSION: compressive or shear strain-time '
                                        'exceeded the assumed threshold', hand, newly)
                exposure['contused'] = sorted(set(exposure['contused']) | set(newly))
            else:
                raise ValueError('MECHANICAL_STRAIN_CONTUSION: compressive or shear strain-time exceeded '
                                 'the assumed threshold')
        report['contusionCells'] = len(newly)
    tears, near = {}, {}
    for key, hold in sorted(engine.state['holds'].items()):
        if 'target' not in hold:
            continue
        rows = [data['rows'][c] for c in hold['cells'] if c in data['rows']]
        if not rows:
            continue
        peak = float(tensile[data['cellElement'][rows]].max())
        reaction = (state.get('lastTick') or {}).get('holds', {}).get(key)
        from . import surgical_suction_traction as suction
        if reaction is not None and engine.state['slots'][key]['instrument'] == suction.INSTRUMENT:
            # Nominal stress under the rigid mouth over the held Young's modulus: the near
            # field the element strain cannot resolve.
            from .surgical_tool_profiles import frazier_suction_mouth
            radius = frazier_suction_mouth().inner_radius_mm
            young = float(np.mean(data['cellMu'][rows])) * 2. * (1. + law['poissonRatio'])
            near[key] = reaction['magnitudeN'] / (math.pi * radius ** 2) / young
            peak = max(peak, near[key])
        tears[key] = peak
    exposure['peakHeldTensile'] = max(exposure.get('peakHeldTensile', 0.), max(tears.values(), default=0.))
    report['heldNearFieldStrain'] = near
    torn = [key for key, peak in tears.items() if peak > law['tensileTearStrain']]
    report['heldTensileStrain'] = tears
    for key in torn:
        cells = list(engine.state['holds'][key]['cells'])
        if not injury.converting(engine):
            raise ValueError('MECHANICAL_TENSILE_STRAIN: held patch exceeded the assumed tear strain')
        injury.tear(engine, 'MECHANICAL_TENSILE_STRAIN: held patch exceeded the assumed tear strain',
                    key, cells, 'strain-tear:' + key)
        reaction = (state.get('lastTick') or {}).get('holds', {}).get(key, {}).get('magnitudeN', 0.)
        tear_boundary(engine, key, cells, 'strain-tear', reaction)
        exposure['tears'].append({'slot': key, 'cells': len(cells), 'tensileStrain': tears[key],
                                  'timeSeconds': float(engine.state['elapsedSeconds'])})
        from . import surgical_suction_traction as suction
        if key in engine.state.get(suction.PROPERTY, {}).get('holds', {}):
            load = (state.get('lastTick') or {}).get('holds', {}).get(key, {}).get('magnitudeN', 0.)
            release = suction._release(engine, key, 'tissue-tensile-limit', float(load))
            from .surgical_frazier_contact import exact_tube
            if exact_tube(engine, engine.state['slots'][key]):
                # The clock drains this receipt in suction.after_tick; the ledger already owns the release.
                engine.__dict__.setdefault('_frazier_tensile_releases', []).append(release)
        else:
            del engine.state['holds'][key]
            engine.state['slots'][key]['grip'] = []
    if torn:
        report['tornHolds'] = torn
    return report

# --------------------------------------------------------------------------- two resident patches (multiPatchRevision 1)
#
# A retained hold pins the primary patch (the box of ``state``); an active tool elsewhere gets a
# second patch of the declared size that follows it. Each patch is solved on its own, one after the
# other, every tick. They exchange only traces: every box face is a Robin transmission condition
# toward the displacement of the tissue just outside it, which is a dormant record (persistence 1)
# or, under this revision, the other patch's last published corner trace (one solve lagged).
# Element histories move between patches and the dormant store by global element id, so a merge
# (the boxes touch and their bounding box fits the element budget) and a later split keep every
# resident history exactly. Holds, coupled structures (vessel and membrane blocks), the cut
# transport and the node field belong to the primary patch only.

MULTI_PATCH_SCHEMA = 'resectionlab.tissue-multi-patch.v1'
_PATCH_KEYS = ('originIndex', 'elementCounts', 'history', 'publishedBox', 'recentres', 'lastTick')
_PATCH_CACHE_PREFIXES = ('_tissue_v3', '_tissue_v4', '_cut_boundary_transport')
_SHARED_PATCH_CACHES = ('_tissue_v4_barriers',)


def initial_multi_patch(blocks):
    return {'schema': MULTI_PATCH_SCHEMA, 'revision': MULTI_PATCH_REVISION,
            'baseElementCounts': np.asarray(blocks).tolist(), 'mode': 'single', 'secondary': None,
            'counts': {'spawned': 0, 'merged': 0, 'split': 0, 'promoted': 0, 'retired': 0, 'separated': 0,
                       'roles-exchanged': 0},
            'scope': {'exchange': 'Robin face anchor toward dormant records and the other patch\'s published '
                                  'corner trace, one solve lagged; no implicit coupling between the patches',
                      'primaryOnly': ['holds', 'coupledStructures', 'cutTransport', 'nodeField']}}


def _index(engine, point):
    return engine.scene.inverse[:3, :3] @ np.asarray(point, float) + engine.scene.inverse[:3, 3]


def _patch_box(record, published=False):
    origin, counts = (record['publishedBox'] if published and record['publishedBox'] is not None
                      else (record['originIndex'], record['elementCounts']))
    return np.asarray(origin, np.int64), np.asarray(counts, np.int64)


def _same_box(a, b):
    return np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


def _centred_box(engine, lattice, counts, s, point):
    """The box of ``counts`` elements on the element lattice through ``lattice`` centred on ``point``."""
    offset = _index(engine, point) - (lattice + s * counts / 2. - .5)
    return lattice + s * np.rint(offset / s).astype(np.int64), counts.copy()


def _in_inner_half(engine, box, s, point):
    offset = _index(engine, point) - (box[0] + s * box[1] / 2. - .5)
    return bool(np.all(np.abs(offset) <= s * box[1] / 4.))


def _point_inside(engine, box, s, point):
    index = _index(engine, point)
    return bool(np.all((index >= box[0] - .5) & (index < box[0] + s * box[1] - .5)))


def _contains_box(outer, inner, s):
    return bool(np.all(outer[0] <= inner[0]) and np.all(inner[0] + s * inner[1] <= outer[0] + s * outer[1]))


def _touch(a, b, s):
    """Closed boxes share at least a face, edge or corner (or overlap)."""
    return bool(np.all(a[0] <= b[0] + s * b[1]) and np.all(b[0] <= a[0] + s * a[1]))


def _overlap(a, b, s):
    return bool(np.all(a[0] < b[0] + s * b[1]) and np.all(b[0] < a[0] + s * a[1]))


def _union(a, b, s):
    low = np.minimum(a[0], b[0])
    high = np.maximum(a[0] + s * a[1], b[0] + s * b[1])
    return low, (high - low) // s


def _fits(box, s):
    count = int(np.prod(box[1]))
    return count <= v3._MAX_ELEMENTS and count * s ** 3 <= v3._MAX_SOURCE_CELLS


def _separate(hold_box, tool_box, s):
    """The tool box moved along its axis of largest separation until it only shares a face."""
    centre = lambda box: box[0] + s * box[1] / 2.  # noqa: E731
    gap = centre(tool_box) - centre(hold_box)
    axis = int(np.argmax(np.abs(gap)))
    origin = tool_box[0].copy()
    if gap[axis] >= 0:
        origin[axis] = hold_box[0][axis] + s * hold_box[1][axis]
    else:
        origin[axis] = hold_box[0][axis] - s * tool_box[1][axis]
    return origin, tool_box[1].copy()


def _cells_inside(box, ijk, s):
    """Every cell index row of ``ijk`` lies one element inside ``box`` (holds keep tissue to the support)."""
    return bool(len(ijk) == 0 or np.all((ijk >= box[0] + s) & (ijk < box[0] + s * box[1] - s)))


def _anchored_box(engine, candidates, lattice, base, s, ijk, point, avoid=None):
    """The base-size box around ``point`` keeping every held cell of ``ijk`` one element inside.

    A resident box of ``candidates`` (either patch, so a change of role does not move a box) is kept
    while ``point`` stays in its inner half and the holds stay inside (the same hysteresis as the
    single-box recentre); ``avoid`` is a box it must differ from. None when no such box exists.
    """
    for current in candidates:
        if (current is not None and np.array_equal(current[1], base) and _in_inner_half(engine, current, s, point)
                and _cells_inside(current, ijk, s) and (avoid is None or not _overlap(current, avoid, s))):
            return current
    target = _centred_box(engine, lattice, base, s, point)[0]
    if not len(ijk):
        return target, base.copy()
    size = s * base
    lower = ijk.max(axis=0) + s + 1 - size
    upper = ijk.min(axis=0) - s
    k_min = -((lattice - lower) // s)
    k_max = (upper - lattice) // s
    if np.any(k_min > k_max):
        return None
    k = np.clip((target - lattice) // s, k_min, k_max)
    return lattice + s * k, base.copy()


def _groups(engine, state, primary, second):
    """(holds, held indices, primary hold hands, other hold hands, tool tips).

    The primary is pinned by the retained holds inside its box; every other hold and every inserted
    tool tip near retained tissue (not holding) is the working load of the second patch. When no
    hold is left in the primary, the holds of the second patch (or the first hand) become primary.
    """
    shape = engine.scene.shape
    s = state['declaration']['cellsPerElement']
    holds = {hand: hold['cells'] for hand, hold in sorted(engine.state['holds'].items())
             if 'target' in hold and hold['cells']}
    ijk = {hand: np.column_stack(np.unravel_index(np.asarray(cells, np.int64), shape)) for hand, cells in holds.items()}

    def inside(box, hand):
        return bool(np.all((ijk[hand] >= box[0]) & (ijk[hand] < box[0] + s * box[1])))
    pinned = [hand for hand in holds if inside(primary, hand)]
    if not pinned and holds:
        pinned = [hand for hand in holds if second is not None and inside(second, hand)] or [sorted(holds)[0]]
    others = [hand for hand in holds if hand not in pinned]
    tools = [np.asarray(slot['position'], float) for hand, slot in sorted(engine.state['slots'].items())
             if slot['inserted'] and hand not in engine.state['holds'] and _near_tissue(engine, slot['position'])]
    return holds, ijk, pinned, others, tools


def _arrange(engine, state):
    """Choose the resident boxes for this tick and move histories to them. Returns a report."""
    mp = state['multiPatch']
    s = state['declaration']['cellsPerElement']
    base = np.asarray(mp['baseElementCounts'], np.int64)
    current = _patch_box(state)
    published = _patch_box(state, published=True)
    second = _patch_box(mp['secondary'], published=True) if mp['secondary'] is not None else None
    lattice = current[0]
    holds, ijk, pinned, others, tools = _groups(engine, state, current, second)

    def stack(hands):
        return np.concatenate([ijk[h] for h in hands]) if hands else np.zeros((0, 3), np.int64)

    def centroid(hands):
        return np.mean([engine.scene.points(holds[h]).mean(axis=0) for h in hands], axis=0)
    work = [centroid([h]) for h in others] + tools
    work_point = np.mean(work, axis=0) if work else None
    if not pinned:
        if work_point is None:
            boxes, event = [current], 'unloaded'
        else:
            boxes = [_anchored_box(engine, (second, current), lattice, base, s, stack([]), work_point)]
            event = 'promoted' if second is not None else 'following-tool'
    else:
        hold_box = _anchored_box(engine, (current, second), lattice, base, s, stack(pinned), centroid(pinned))
        if hold_box is None:
            raise ValueError('TISSUE_MULTI_PATCH_HOLDS_DO_NOT_FIT_ONE_PATCH')
        if work_point is None or (all(_point_inside(engine, hold_box, s, p) for p in work)
                                  and _cells_inside(hold_box, stack(others), s)):
            boxes, event = [hold_box], 'pinned-to-hold'
        else:
            tool_box = _anchored_box(engine, (second, current), lattice, base, s, stack(others), work_point,
                                     avoid=hold_box)
            if tool_box is None:
                raise ValueError('TISSUE_MULTI_PATCH_HOLDS_DO_NOT_FIT_ONE_PATCH')
            merged = second is None and not np.array_equal(current[1], base)
            if (merged and _contains_box(current, hold_box, s) and _cells_inside(current, stack(others), s)
                    and _contains_box(current, _centred_box(engine, lattice, base, s, work_point), s)):
                boxes, event = [current], 'merged'
            elif _touch(hold_box, tool_box, s):
                union = _union(hold_box, tool_box, s)
                if _fits(union, s):
                    boxes, event = [union], 'merged'
                else:
                    moved = _separate(hold_box, tool_box, s)
                    if not _cells_inside(moved, stack(others), s):
                        raise ValueError('TISSUE_MULTI_PATCH_HOLDS_DO_NOT_FIT_ONE_PATCH')
                    boxes, event = [hold_box, moved], 'separated'
            else:
                boxes, event = [hold_box, tool_box], 'split'
    if len(boxes) == 2 and second is not None and _same_box(boxes[0], second):
        event = 'roles-exchanged'       # the retained hold is now in the former working patch
    before = 'split' if second is not None else ('merged' if not np.array_equal(published[1], base) else 'single')
    after = 'split' if len(boxes) == 2 else ('merged' if not np.array_equal(boxes[0][1], base) else 'single')
    moved = _reassign(engine, state, boxes)
    counts = mp['counts']
    if before != 'split' and after == 'split':
        counts['split' if before == 'merged' else 'spawned'] += 1
    elif after == 'merged' and before != 'merged':
        counts['merged'] += 1
    elif before == 'split' and after == 'single':
        counts['promoted' if event == 'promoted' else 'retired'] += 1
    if event in ('separated', 'roles-exchanged'):
        counts[event] += 1
    mp['mode'] = after
    return {'event': event, 'mode': after, 'patches': moved,
            'primaryHolds': sorted(holds) if len(boxes) == 1 else sorted(pinned),
            'secondaryHolds': sorted(others) if len(boxes) == 2 else []}


def _reassign(engine, state, boxes):
    """Give each box the resident histories of its elements, retire the rest, restore dormant ones.

    Returns per box 'kept' or 'moved'. Histories are moved, never recomputed; dormant records
    re-enter with the exact closed-form propagation of persistence revision 1.
    """
    mp = state['multiPatch']
    records = [state] + ([mp['secondary']] if mp['secondary'] is not None else [])
    published = [_patch_box(r, published=True) for r in records]
    if len(boxes) == len(records) and all(_same_box(a, b) for a, b in zip(boxes, published, strict=True)):
        for record, box in zip(records, boxes, strict=True):
            record['originIndex'], record['elementCounts'] = box[0].tolist(), box[1].tolist()
        return ['kept'] * len(boxes)
    shape = engine.scene.shape
    s = state['declaration']['cellsPerElement']
    law = state['material']
    store = state['persistence']
    now = _world_time(engine)
    period = _refresh_ticks(engine, store)
    histories = [{} for _ in boxes]
    leaving = {}
    for record in records:
        for key, value in record['history'].items():
            gid = int(key.split(':', 1)[0])
            low = _gid_low(shape, s, gid)
            owner = next((i for i, (origin, counts) in enumerate(boxes)
                          if np.all((low >= origin) & (low < origin + s * counts))), None)
            if owner is None:
                leaving.setdefault(gid, {})[key] = value
            else:
                histories[owner][key] = value
    deformation = engine.state['deformation']
    carried = _carried(engine)
    edited = set()
    young = _editable_bucket(store, _YOUNG_BUCKET, edited) if leaving else None
    for gid in sorted(leaving):
        entries = {key: leaving[gid][key] for key in sorted(leaving[gid])}
        cells = [c for c in _element_cells(shape, s, gid) if str(c) in deformation and c not in carried]
        young[str(gid)] = {'sinceSeconds': now, 'modes': displacement_modes(law, entries),
                           'entries': {key: dormant_entry(value) for key, value in entries.items()},
                           'cells': cells, 'published': [float(x) for c in cells for x in deformation[str(c)]]}
        store['dormantElements'] += 1
        store['dormantCells'] += len(cells)
    entered = 0
    for history, (origin, counts) in zip(histories, boxes, strict=True):
        present = {int(key.split(':', 1)[0]) for key in history}
        ids = global_element_ids(shape, origin, s, np.indices(counts).reshape(3, -1).T)
        for gid in sorted(int(g) for g in ids):
            if gid in present:
                continue
            record = _pop_record(store, gid, period, edited)
            if record is None:
                continue
            entries, _, _ = decayed_record(law, record, now - record['sinceSeconds'])
            history.update(entries)
            entered += 1
    store['left'] += len(leaving)
    store['entered'] += entered
    report = []
    for i, (box, history) in enumerate(zip(boxes, histories, strict=True)):
        if i == 0:
            record = state
        else:
            record = mp['secondary']
            if record is None:
                record = mp['secondary'] = {'originIndex': None, 'elementCounts': None, 'history': {},
                                            'publishedBox': None, 'recentres': 0, 'lastTick': None}
        old = _patch_box(record, published=True) if record['originIndex'] is not None else None
        moved = old is None or not _same_box(old, box)
        record['originIndex'], record['elementCounts'] = box[0].tolist(), box[1].tolist()
        record['history'] = history
        record['publishedBox'] = [box[0].tolist(), box[1].tolist()]
        if moved:
            record['recentres'] += 1
        report.append('moved' if moved else 'kept')
    if len(boxes) == 1:
        mp['secondary'] = None
    return report


def _corner_trace(history):
    """{global element id: 24 corner displacements} of a patch history (first piece of each element)."""
    trace = {}
    for key in sorted(history):
        gid = int(key.split(':', 1)[0])
        if gid not in trace:
            trace[gid] = np.asarray(history[key][0], float).ravel()
    return trace


def _swap_patch(engine, state):
    """Exchange the primary patch with the second patch: their state keys and their engine caches."""
    other = state['multiPatch']['secondary']
    for key in _PATCH_KEYS:
        state[key], other[key] = other[key], state[key]
    parked = engine.__dict__.get('_multi_patch_caches') or {}
    current = {key: value for key, value in engine.__dict__.items()
               if key.startswith(_PATCH_CACHE_PREFIXES) and key not in _SHARED_PATCH_CACHES}
    for key in current:
        del engine.__dict__[key]
    engine.__dict__.update(parked)
    engine._multi_patch_caches = current


def multi_patch_tick(engine, dt, *, active_hand=None):
    """multiPatchRevision 1: arrange the resident patches, then solve the primary and the second patch."""
    state = engine.state[FIELD]
    arrangement = _arrange(engine, state)
    mp = state['multiPatch']
    second = mp['secondary']
    report = {}
    try:
        engine._tissue_neighbour_trace = _corner_trace(second['history']) if second is not None else None
        report['primary'] = _tick(engine, dt, active_hand=active_hand, moved=arrangement['event'], arranged=True,
                                  hands=arrangement['primaryHolds'])
        if second is not None:
            engine._tissue_neighbour_trace = _corner_trace(state['history'])
            _swap_patch(engine, state)
            try:
                report['secondary'] = _tick(engine, dt, active_hand=active_hand, moved=arrangement['event'],
                                            arranged=True, primary=False, hands=arrangement['secondaryHolds'])
            finally:
                _swap_patch(engine, state)
    finally:
        engine._tissue_neighbour_trace = None
    state['lastTick']['solve'] = report['primary']
    summary = {'mode': mp['mode'], 'arrangement': arrangement, 'secondary': None}
    if second is not None:
        tick = second['lastTick']
        tick['solve'] = report['secondary']
        summary['secondary'] = {key: tick.get(key) for key in ('originIndex', 'retainedElements', 'iterations',
                                                                'maxDisplacementMm', 'elasticEnergyNmm')}
        summary['secondary']['elementCounts'] = second['elementCounts']
    state['lastTick']['multiPatch'] = summary
    engine._hex8_solve_report = report


def tick(engine, dt, *, active_hand=None):
    """Solve and publish one world period under revision 4."""
    engine.__dict__.pop('_frazier_tensile_releases', None)
    if 'multiPatch' in engine.state[FIELD]:
        return multi_patch_tick(engine, dt, active_hand=active_hand)
    engine._hex8_solve_report = _tick(engine, dt, active_hand=active_hand)


def _patch_holds(engine, hands):
    return [(hand, hold) for hand, hold in sorted(engine.state['holds'].items()) if hands is None or hand in hands]


def _tick(engine, dt, *, active_hand=None, moved=None, arranged=False, primary=True, hands=None):
    """One patch solve; returns the (unhashed) solve diagnostic.

    ``arranged``: the multi-patch arrangement already placed the box (``moved`` is its report).
    ``primary``: False for the second patch of multiPatchRevision 1, which carries no coupled
    structures and leaves the dormant refresh to the primary. ``hands``: the holds this patch
    carries (None: every hold, the single-patch law).
    """
    from . import surgical_suction_traction as suction

    state = engine.state[FIELD]
    previous_box = state['publishedBox']
    if not arranged:
        moved = recentre(engine, state)
    model, data = build(engine)
    created, fragments_on = [], fragments_enabled(engine)
    if fragments_on:
        if _reconcile_fragments(engine, state):
            model, data = build(engine)
        if len(model.elements) and data['floating'].any():
            created = _detach_fragments(engine, state, model, data, active_hand)
            if created:
                model, data = build(engine)
        state['fracture'].pop('pendingCause', None)
    persistent = 'persistence' in state
    transfer = persistence_transfer(engine, state, data) if persistent else None
    rows = data['rows']
    for hand, hold in _patch_holds(engine, hands):
        if 'target' in hold:
            hold['cells'] = [c for c in hold['cells'] if c in rows]
            if not hold['cells'] and hand not in engine.state.get(suction.PROPERTY, {}).get('holds', {}):
                del engine.state['holds'][hand]
    law = state['material']
    old, z = history_cached(state, model, data)
    n3 = 3 * model.n
    tick_report = {'sourceCells': len(rows), 'retainedElements': len(model.elements),
                   'supportedNodes': int((data['robinMuArea'] > 0).sum()),
                   'slidingDofs': int(data['sliding'].nnz), 'floatingNodes': int(data['floating'].sum()),
                   'retainedVolumeMm3': float(data['volumes'].sum() * engine.scene.voxel_mm3),
                   'recentre': moved, 'originIndex': list(state['originIndex']),
                   'elasticEnergyNmm': 0., 'maxNeighborDisplacementRatio': 0., 'acceptedIncrementFraction': 1.}
    if 'fracture' in data:
        tick_report['fracture'] = dict(data['fracture'])
    if fragments_on:
        fragment_support(engine, state)
        tick_report['fragments'] = fragment_report(state, created)
    if not len(model.elements):
        if persistent:
            _publish_persistent(engine, state, model, data, old, z)
            tick_report['persistence'] = (_persistence_report(engine, state, transfer) if primary else
                                          {'dormantElements': state['persistence']['dormantElements']})
        else:
            _publish(engine, state, model, data, old, z, previous_box)
        state['lastTick'] = {**tick_report, 'iterations': 0, 'relativeResidual': 0.}
        return {'status': 'no-retained-tissue', 'pcgIterations': 0, 'mainSolves': 0, 'contactSolves': 0,
                'contactPcgIterations': 0, 'loads': {}}
    rot = model.rotations(old)
    mu_eff, rhs_host, gammas = equilibrium_terms(model, law, z, rot, dt)
    scale = 1. + sum(g * ratio for g, (ratio, _) in zip(gammas, law['prony'], strict=True))
    robin = law['robinCoefficient'] * scale * data['robinMuArea'] / data['robinDistance']
    host_extra = sparse.diags(np.repeat(robin, 3), format='csr') + scale * data['sliding']
    springs = np.zeros(len(data['cells']))
    force = np.zeros((len(data['cells']), 3))
    for hand, hold in _patch_holds(engine, hands):
        if 'target' not in hold:
            continue
        stiffness, targets = hold_targets(engine, hold)
        hold_rows = [rows[c] for c in hold['cells']]
        springs[hold_rows] += stiffness
        force[hold_rows] += stiffness[:, None] * targets
    mapping = data['interpolation']
    if springs.any():
        host_extra = host_extra + sparse.kron(mapping.T @ mapping.multiply(springs[:, None]), np.eye(3), format='csr')
    load = (mapping.T @ force).ravel()
    anchor = None
    if persistent:
        anchor = robin_anchor(engine, data)
        if anchor is not None:
            load = load + (robin[:, None] * anchor).ravel()
    host = seam.HostView(engine.scene, model, data, old, dt, data['elementFraction'])
    host.element_rotation = rot
    blocks = seam.gather(engine, host) if primary else []
    coupling, aux_rhs, aux_initial, aux_fixed, ties = seam.assemble(host, blocks, n3)
    size = coupling.shape[0]
    extra = sparse.block_diag((host_extra, sparse.csr_matrix((size - n3,) * 2)), format='csr') + coupling
    rhs = np.concatenate([rhs_host + load, aux_rhs])
    start = np.concatenate([old, aux_initial])
    passive_pairs, contact_status = (), {}
    if 'passiveContactRevision' in state['declaration']:
        from . import surgical_passive_contact as passive
        passive_pairs, contact_status = passive.constraints_revision4(engine, model, data, active_hand, size)
    if 'tubeContactRevision' in state['declaration']:
        from . import surgical_passive_contact as passive
        tube_pairs, tube_status = passive.tube_constraints_revision4(engine, model, data, size, old)
        passive_pairs = tuple(passive_pairs) + tuple(tube_pairs)
        contact_status = {**contact_status, **tube_status}
    quiet = (not passive_pairs and not blocks and not np.any(load) and not springs.any()
             and not np.any(old) and not np.any(z))
    stopped_nodes = data['floating'].copy()
    structural = np.concatenate([np.repeat(data['floating'], 3), aux_fixed])
    admission = {'rounds': 0, 'displacementNodes': 0, 'limitElements': 0, 'obstacleCells': 0}
    iterations, residual = 0, 0.
    contact = {}
    diagnostic = {'status': 'skipped-unloaded' if quiet else 'solved', 'pcgIterations': 0, 'mainSolves': 0,
                  'contactSolves': 0, 'contactPcgIterations': 0,
                  'loads': {'holdSprings': int(springs.astype(bool).sum()), 'faceAnchor': anchor is not None and bool(np.any(anchor)),
                            'coupledStructures': len(blocks), 'passiveContacts': len(passive_pairs),
                            'history': bool(np.any(old) or np.any(z))}}
    if quiet:
        solution = start
    else:
        solver = _solver(engine, model, extra)
        old_cells = mapping @ old.reshape(-1, 3)
        with solver._lock:
            before = solver.solves, solver.pcg_iterations
            while True:
                stopped = np.concatenate([np.repeat(stopped_nodes, 3), aux_fixed])
                try:
                    solution, it, residual = solver.solve(rot, mu_eff, model.kappa, rhs, start, stopped, structural)
                except (RuntimeError, np.linalg.LinAlgError) as error:
                    raise ValueError('TISSUE_MECHANICS_SOLVE_DID_NOT_CONVERGE') from error
                iterations += it
                diagnostic['mainSolves'] += 1
                if not np.isfinite(solution).all() or not math.isfinite(residual) or residual > solver.tol:
                    raise ValueError('TISSUE_MECHANICS_SOLVE_DID_NOT_CONVERGE')
                if passive_pairs:
                    from . import surgical_passive_contact as passive
                    solution, contact = passive.project_compliant(engine, solver, passive_pairs, start, solution,
                                                                  rot, mu_eff, model.kappa, stopped, data, law,
                                                                  model, scale, structural)
                u = solution[:n3]
                over_nodes, over_elements = limit_violations(law, model, u, stopped_nodes)
                crossing = crossing_rows(engine, data, old_cells, mapping @ u.reshape(-1, 3))
                bad = over_nodes.copy()
                if over_elements.any():
                    bad[np.unique(model.elements[over_elements])] = True
                if crossing.any():
                    bad[np.unique(mapping[np.flatnonzero(crossing)].indices)] = True
                bad &= ~stopped_nodes
                if not bad.any():
                    break
                admission['rounds'] += 1
                admission['displacementNodes'] += int(over_nodes.sum())
                admission['limitElements'] += int(over_elements.sum())
                admission['obstacleCells'] += int(crossing.sum())
                if admission['rounds'] > 8:
                    bad[np.unique(model.elements[bad[model.elements].any(axis=1)])] = True
                    bad &= ~stopped_nodes
                stopped_nodes |= bad
                if admission['rounds'] > _MAX_ADMISSION_ROUNDS + model.n:
                    raise ValueError('TISSUE_MECHANICS_ADMISSION_DID_NOT_TERMINATE')
            diagnostic['pcgIterations'] = iterations
            diagnostic['contactSolves'] = solver.solves - before[0] - diagnostic['mainSolves']
            diagnostic['contactPcgIterations'] = solver.pcg_iterations - before[1] - iterations
    u = solution[:n3]
    memory = update_memory(model, z, u, rot, gammas)
    if persistent:
        source_displacement = _publish_persistent(engine, state, model, data, u, memory)
        tick_report['persistence'] = (_persistence_report(engine, state, transfer) if primary else
                                      {'dormantElements': state['persistence']['dormantElements']})
    else:
        source_displacement = _publish(engine, state, model, data, u, memory, previous_box)
    seam.commit(engine, host, blocks, ties, solution, n3,
                np.concatenate([np.repeat(stopped_nodes, 3), aux_fixed]))
    rotations = model.rotations(u)
    energy = model.energy(u, rotations, model.mu, model.kappa)
    neighbor_ratio = max(float(np.linalg.norm(source_displacement[a] - source_displacement[b], axis=1).max(initial=0.)
                               / spacing) for (a, b), spacing in zip(data['sourceBonds'], engine.scene.spacing, strict=True))
    admission['stoppedNodes'] = int(stopped_nodes.sum() - data['floating'].sum())
    tick_report.update(iterations=iterations, relativeResidual=residual, acceptedIncrementFraction=1.,
                       elasticEnergyNmm=energy, maxNeighborDisplacementRatio=neighbor_ratio,
                       maxDisplacementMm=float(np.linalg.norm(u.reshape(-1, 3), axis=1).max(initial=0.)),
                       admission=admission, coupledStructures=len(blocks),
                       coupledTies=sum(reason is None for _, _, _, _, reason, _ in ties))
    if 'tubeContactRevision' in state['declaration']:
        for hand, row in passive.tube_post_solve(engine, model, data, u, contact_status).items():
            contact_status[hand] = {**contact_status[hand], **row}
    if contact_status or contact:
        tick_report['passiveContact'] = {hand: {**contact_status.get(hand, {}), **contact.get(hand, {})}
                                         for hand in sorted(set(contact_status) | set(contact))}
    if contact and state['declaration'].get('tubeContactRevision') == 2:
        passive.book_tube_load_dose(engine, passive_pairs, contact, contact_status, dt)
    holds = {}
    for hand, hold in _patch_holds(engine, hands):
        if 'target' not in hold or not hold['cells']:
            continue
        stiffness, targets = hold_targets(engine, hold)
        current = source_displacement[[rows[c] for c in hold['cells']]]
        reaction = (stiffness[:, None] * (targets - current)).sum(axis=0)
        holds[hand] = {'reactionN': reaction.tolist(), 'magnitudeN': float(np.linalg.norm(reaction)),
                       'stiffnessNPerMm': float(stiffness.sum()),
                       'heldDisplacementMm': current.mean(axis=0).tolist()}
    if holds:
        tick_report['holds'] = holds
    state['lastTick'] = tick_report
    hand = _responsible_hand(engine, active_hand, [h for h, row in contact.items() if row.get('forceN')])
    tick_report['strain'] = _strain_consequences(engine, state, model, data, u, rotations, dt, hand)
    return diagnostic


# --------------------------------------------------------------------------- transport for renderer and contact

NODE_FIELD_SCHEMA = 'resectionlab.hex8-node-field.v1'


def node_field(engine):
    """Compact per-node displacement of the current patch (local continuum, without the scenario shift).

    ``nodeIndex`` is the global node id ``((i+s)*(Y+2s)+(j+s))*(Z+2s)+(k+s)`` of the node's
    source-index corner ``origin + s * node_ijk`` (the same frame as global element ids).
    Corners of separated (cut) sides share a node id but keep their own value; they are listed
    once per side in ``separatedNodeIndex`` order and must be read through the per-element map.
    """
    model, data = build(engine)
    state = engine.state[FIELD]
    u, _ = history(state, model, data)
    u = u.reshape(-1, 3)
    s = data['s']
    node_ijk = np.column_stack(np.unravel_index(data['node_ids'], data['node_shape']))
    ids = global_element_ids(engine.scene.shape, data['origin'], s, node_ijk)
    unique, counts = np.unique(ids, return_counts=True)
    separated = set(unique[counts > 1].tolist())
    return {'schema': NODE_FIELD_SCHEMA, 'sceneId': engine.scene.identity, 'cellsPerElement': s,
            'originIndex': list(state['originIndex']), 'elementCounts': list(state['elementCounts']),
            'nodeIndex': ids.tolist(), 'displacementMm': np.round(u, 9).ravel().tolist(),
            'separatedNodeIndex': sorted(separated)}


def displacement_at(engine, points_ras, owners=None):
    """Local continuum displacement (mm) at RAS points by the one Hex8 map; NaN outside the patch.

    With ``owners`` (source cell ids) a point is interpolated inside its owner's element, which
    resolves coincident separated corners at cuts; without, inside the retained element that
    contains it.
    """
    model, data = build(engine)
    u, _ = history(engine.state[FIELD], model, data)
    corners = u.reshape(-1, 3)[model.elements]
    points = np.asarray(points_ras, float).reshape(-1, 3)
    index = points @ engine.scene.inverse[:3, :3].T + engine.scene.inverse[:3, 3]
    rel = (index - data['origin'] + .5) / data['s']
    if owners is None:
        e_ijk = np.floor(rel).astype(np.int64)
    else:
        owner_index = np.column_stack(np.unravel_index(np.asarray(owners, np.int64), engine.scene.shape))
        e_ijk = (owner_index - data['origin']) // data['s']
    inside = np.all((e_ijk >= 0) & (e_ijk < data['blocks']), axis=1)
    rows = np.full(len(points), -1, np.int64)
    rows[inside] = data['element_index'][tuple(e_ijk[inside].T)]
    result = np.full((len(points), 3), np.nan)
    hit = rows >= 0
    t = np.clip(rel[hit] - e_ijk[hit], 0., 1.)
    result[hit] = np.einsum('nc,ncd->nd', v3._corner_weights(t), corners[rows[hit]])
    return result
