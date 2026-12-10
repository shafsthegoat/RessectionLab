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
             'poissonRatio', 'modulusScale', 'recentre')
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


def configure(engine, payload):
    from . import surgical_world_clock as clock

    upgrade = _revision3_upgrade(engine)
    if not clock.enabled(engine):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_STEPPING_REVISION_2')
    if not 10 <= engine.state[clock.FIELD]['rateHz'] <= 100:
        raise ValueError('TISSUE_MECHANICS_REQUIRES_10_TO_100_HZ_WORLD_CLOCK')
    if any(name in engine.scene.properties for name in ('brainContinuumV1', 'gliomaMaterialsV1', 'mechanicalExposureV1')):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_COMPATIBLE_BRAIN_PROFILE')
    if upgrade is None and (engine.state.get('deformation') or engine.state['deformationModel']['velocities']):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE')
    origin, blocks, s = _validate(engine, payload)
    if 'frazierContactRevision' in payload:
        from . import surgical_frazier_contact as frazier
        frazier.validate(engine, payload.get('cutBoundaryRevision'), payload['frazierContactRevision'])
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
            **{key: payload[key] for key in ('cutBoundaryRevision', 'frazierContactRevision', 'passiveContactRevision')
               if key in payload}}


def initial_state(payload, origin, blocks):
    """The revision-4 state written by ``configure`` (also used to fork controlled comparisons)."""
    declaration = copy.deepcopy(payload)
    declaration['centerRasMm'] = [float(x) for x in payload['centerRasMm']]
    declaration['halfWidthMm'] = float(payload['halfWidthMm'])
    law = copy.deepcopy(_LAW)
    law['poissonRatio'] = float(payload.get('poissonRatio', law['poissonRatio']))
    law['modulusScale'] = float(payload.get('modulusScale', 1.))
    return {'schema': SCHEMA, 'declaration': declaration,
            'originIndex': np.asarray(origin).tolist(), 'elementCounts': np.asarray(blocks).tolist(),
            'material': law, 'history': {}, 'lastTick': None, 'coupled': {}, 'recentres': 0, 'publishedBox': None,
            'exposure': {'schema': EXPOSURE_SCHEMA, 'peakTensile': 0., 'peakCompressive': 0., 'peakShear': 0.,
                         'doseStrainSeconds': {}, 'contused': [], 'tears': [], 'unattributedCells': 0}}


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


def build(engine):
    """Revision-4 model and bookkeeping, cached on the committed ledgers."""
    from . import surgical_deformation_v2 as lattice
    from . import surgical_removal_field as removal
    from . import reference_paths

    box = v3._box(engine)
    origin, blocks, s, source_ids, material, offsets = box
    host_cells = coupled_host_cells(engine)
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
    omitted = frozenset(c for c in engine.state['removed'] if c in offsets)
    omitted |= frozenset(c for c in lattice.rigid_cells(engine) if c in offsets)
    blocked = lattice._blocked(engine) if reference_paths.use_reference('hex-cut-edges') else lattice._blocked_view(engine)
    cuts = tuple(sorted(edge for edge in blocked if edge[0] in offsets and edge[1] in offsets))
    field = removal.state(engine)
    n = field['declaration']['subSamplesPerAxis'] if field is not None else 1
    holes = (() if field is None else tuple(sorted((int(c), tuple(words)) for c, words in field['cells'].items()
                                                 if int(c) in offsets and int(c) not in omitted)))
    law = engine.state[FIELD]['material']
    key = (omitted, cuts, n, holes, json.dumps(law, sort_keys=True), host_cells)
    previous = engine.__dict__.get('_tissue_v4_model')
    if previous is not None and previous[0] is box and previous[1] == key:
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
    face_links = tuple(np.take(face, np.arange(1, blocks[axis]), axis=axis) for axis, face in enumerate(faces))
    model, data = v3.build_domain(scene, origin, blocks, s, cell_mu=mu, cell_kappa=v3.lame_to_bulk(mu, nu),
                                  cell_mu1=np.zeros_like(mu), rigid=np.zeros(volume.shape, bool), tau=None,
                                  clamp_box=False, face_links=face_links)
    edges = np.asarray(scene.affine, float)[:3, :3] * s
    element_volume = model.ref['volume']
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
            attached = face[tuple(elements.T)]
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
    count = len(cells)
    interpolation = sparse.csr_matrix((weights.ravel(), (np.repeat(np.arange(count), 8), model.elements[element].ravel())),
                                      shape=(count, model.n))
    gids = global_element_ids(scene.shape, origin, s, data['element_ijk'])
    data.update(cells=cells, rows={int(c): row for row, c in enumerate(cells)}, indices=indices,
                volumes=volume[tuple(local_ijk.T)], interpolation=interpolation, cellElement=element,
                cellMu=cell_mu_full[tuple(local_ijk.T)],
                foundation=np.zeros(3 * model.n), sourceBonds=v3._source_bonds(source_faces, volume),
                globalElementIds=gids, elementIds=[str(int(k)) for k in gids], centreRas=centre_ras,
                hostTissueCells=host_cells)
    engine._tissue_v4_model = box, key, model, data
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


def history(state, model, data):
    count = len(state['material']['prony'])
    u = np.zeros((model.n, 3))
    z = np.zeros((count, len(model.elements), 8, 3))
    for row, key in enumerate(data['elementIds']):
        value = state['history'].get(key)
        if value is not None:
            u[model.elements[row]] = value[0]
            for branch in range(count):
                z[branch, row] = value[1 + branch]
    return u.ravel(), z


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
        if not free.any():
            return x0.copy(), 0, 0.
        lu, keep = self._factor(mu, kappa, structural)
        free_in_keep = free[keep]

        def op(v):
            full = np.zeros(self.size); full[free] = v
            return self.operator(full, rot, mu, kappa)[free]

        def precondition(v):
            part = np.zeros(int(keep.sum())); part[free_in_keep] = v
            return lu.solve(part)[free_in_keep]

        x = x0[free].copy()
        r = (rhs - self.operator(x0, rot, mu, kappa))[free]
        fixed_part = np.where(free, 0., x0)
        norm_b = float(np.linalg.norm((rhs - self.operator(fixed_part, rot, mu, kappa))[free])) or 1.
        res = float(np.linalg.norm(r)) / norm_b
        it = 0
        if res > self.tol:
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
    if any(c not in data['rows'] for c in cells):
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
        return 'blocked-by-hold'
    state['originIndex'] = origin.tolist()
    state['recentres'] += 1
    return 'recentred'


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


def limit_violations(law, model, u, stopped_nodes):
    """(nodes over the displacement bound, elements outside strain/volume bounds) among moving nodes."""
    nodes = u.reshape(-1, 3)
    displacement = np.linalg.norm(nodes, axis=1) > law['maximumDisplacementMm']
    elements = np.zeros(len(model.elements), bool)
    moving = ~stopped_nodes[model.elements].all(axis=1)
    if moving.any():
        defect = np.einsum('eai,gaj->egij', nodes[model.elements[moving]], model.ref['gauss'])
        lo, hi = law['volumeRatioBounds']
        if not v3._certifies_local_strain(defect, float(lo), float(hi), float(law['maximumCorotatedStrain'])):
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
    if active_hand is not None:
        return active_hand
    holds = sorted(hand for hand, hold in engine.state['holds'].items() if 'target' in hold)
    if holds:
        return holds[0]
    return sorted(contact_hands)[0] if contact_hands else None


def _publish(engine, state, model, data, u, z, previous_box):
    corner_offsets = u.reshape(-1, 3)[model.elements]
    source_displacement = data['interpolation'] @ u.reshape(-1, 3)
    keep = corner_offsets.any(axis=(1, 2)) | z.any(axis=(0, 2, 3))
    state['history'] = {data['elementIds'][i]: [corner_offsets[i].tolist(), *[memory[i].tolist() for memory in z]]
                        for i in np.flatnonzero(keep)}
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
        for key in keys[owned]:
            del deformation[str(int(key))]
    for i in np.flatnonzero(source_displacement.any(axis=1)):
        deformation[str(int(data['cells'][i]))] = source_displacement[i].tolist()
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
        exposure['tears'].append({'slot': key, 'cells': len(cells), 'tensileStrain': tears[key],
                                  'timeSeconds': float(engine.state['elapsedSeconds'])})
        from . import surgical_suction_traction as suction
        if key in engine.state.get(suction.PROPERTY, {}).get('holds', {}):
            load = (state.get('lastTick') or {}).get('holds', {}).get(key, {}).get('magnitudeN', 0.)
            suction._release(engine, key, 'tissue-tensile-limit', float(load))
        else:
            del engine.state['holds'][key]
            engine.state['slots'][key]['grip'] = []
    if torn:
        report['tornHolds'] = torn
    return report


def tick(engine, dt, *, active_hand=None):
    """Solve and publish one world period under revision 4."""
    from . import surgical_suction_traction as suction

    state = engine.state[FIELD]
    previous_box = state['publishedBox']
    moved = recentre(engine, state)
    model, data = build(engine)
    rows = data['rows']
    for hand, hold in list(engine.state['holds'].items()):
        if 'target' in hold:
            hold['cells'] = [c for c in hold['cells'] if c in rows]
            if not hold['cells'] and hand not in engine.state.get(suction.PROPERTY, {}).get('holds', {}):
                del engine.state['holds'][hand]
    law = state['material']
    old, z = history(state, model, data)
    n3 = 3 * model.n
    tick_report = {'sourceCells': len(rows), 'retainedElements': len(model.elements),
                   'supportedNodes': int((data['robinMuArea'] > 0).sum()),
                   'slidingDofs': int(data['sliding'].nnz), 'floatingNodes': int(data['floating'].sum()),
                   'retainedVolumeMm3': float(data['volumes'].sum() * engine.scene.voxel_mm3),
                   'recentre': moved, 'originIndex': list(state['originIndex']),
                   'elasticEnergyNmm': 0., 'maxNeighborDisplacementRatio': 0., 'acceptedIncrementFraction': 1.}
    if not len(model.elements):
        _publish(engine, state, model, data, old, z, previous_box)
        state['lastTick'] = {**tick_report, 'iterations': 0, 'relativeResidual': 0.}
        return
    rot = model.rotations(old)
    mu_eff, rhs_host, gammas = equilibrium_terms(model, law, z, rot, dt)
    scale = 1. + sum(g * ratio for g, (ratio, _) in zip(gammas, law['prony'], strict=True))
    robin = law['robinCoefficient'] * scale * data['robinMuArea'] / data['robinDistance']
    host_extra = sparse.diags(np.repeat(robin, 3), format='csr') + scale * data['sliding']
    springs = np.zeros(len(data['cells']))
    force = np.zeros((len(data['cells']), 3))
    for hand, hold in sorted(engine.state['holds'].items()):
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
    host = seam.HostView(engine.scene, model, data, old, dt, data['elementFraction'])
    host.element_rotation = rot
    blocks = seam.gather(engine, host)
    coupling, aux_rhs, aux_initial, aux_fixed, ties = seam.assemble(host, blocks, n3)
    size = coupling.shape[0]
    extra = sparse.block_diag((host_extra, sparse.csr_matrix((size - n3,) * 2)), format='csr') + coupling
    rhs = np.concatenate([rhs_host + load, aux_rhs])
    start = np.concatenate([old, aux_initial])
    passive_pairs, contact_status = (), {}
    if 'passiveContactRevision' in state['declaration']:
        from . import surgical_passive_contact as passive
        passive_pairs, contact_status = passive.constraints_revision4(engine, model, data, active_hand, size)
    quiet = (not passive_pairs and not blocks and not np.any(load) and not springs.any()
             and not np.any(old) and not np.any(z))
    stopped_nodes = data['floating'].copy()
    structural = np.concatenate([np.repeat(data['floating'], 3), aux_fixed])
    admission = {'rounds': 0, 'displacementNodes': 0, 'limitElements': 0, 'obstacleCells': 0}
    iterations, residual = 0, 0.
    contact = {}
    if quiet:
        solution = start
    else:
        solver = _solver(engine, model, extra)
        old_cells = mapping @ old.reshape(-1, 3)
        with solver._lock:
            while True:
                stopped = np.concatenate([np.repeat(stopped_nodes, 3), aux_fixed])
                try:
                    solution, it, residual = solver.solve(rot, mu_eff, model.kappa, rhs, start, stopped, structural)
                except (RuntimeError, np.linalg.LinAlgError) as error:
                    raise ValueError('TISSUE_MECHANICS_SOLVE_DID_NOT_CONVERGE') from error
                iterations += it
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
    u = solution[:n3]
    memory = update_memory(model, z, u, rot, gammas)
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
    if contact_status or contact:
        tick_report['passiveContact'] = {hand: {**contact_status.get(hand, {}), **contact.get(hand, {})}
                                         for hand in sorted(set(contact_status) | set(contact))}
    holds = {}
    for hand, hold in sorted(engine.state['holds'].items()):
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
