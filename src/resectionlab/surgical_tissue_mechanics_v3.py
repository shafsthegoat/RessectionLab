"""Tissue mechanics revision 3: a corotational, near-incompressible, viscoelastic hex continuum.

Core numerics (this part has no engine dependency and is what the analytic
controls in ``tests/test_surgical_tissue_mechanics_v3.py`` exercise):

* Element: trilinear hex8 on a structured block of ``s x s x s`` source cells
  (the scene's own affine, so oblique grids are exact parallelepipeds).
  Deviatoric part fully integrated (2x2x2 Gauss), volumetric part by mean
  dilatation (one volume-averaged divergence per element, i.e. B-bar for a
  parallelepiped), which does not lock as Poisson's ratio approaches 0.5.
* Kinematics: element-wise corotation (polar rotation of the centre
  deformation gradient, lagged by one world tick), so rigid rotation carries no
  strain energy and retraction/sag rotations do not produce spurious stress.
  Strains themselves are small-strain in the rotated frame (see limits).
* Material: shear modulus ``mu`` and bulk modulus ``kappa`` per element as the
  volume average of its source cells (removed or partly removed cells contribute
  only their remaining fraction), plus one deviatoric Maxwell branch:
  instantaneous shear ``mu + mu1``, equilibrium ``mu``, relaxation time ``tau``.
* Time: quasi-static backward Euler at the world clock's period, without inertia.
* Solve: preconditioned conjugate gradients, warm-started from the previous
  tick, preconditioned by a sparse LU factor of a nearby matrix (unrotated,
  element stiffness quantised to powers of two, current holds and supports).
  The factor is a pure function of its key, which is a pure function of the
  state, so a restored snapshot reproduces the same bits as a continuous run.

Engine coupling is in the second half of the module.
"""
from __future__ import annotations

from itertools import product
import base64
import copy
import hashlib
import math
from threading import Lock

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu

from . import reference_paths
from .core import immutable_array

CORNERS = immutable_array(list(product((0, 1), repeat=3)), np.int64)
_VOIGT_SHEAR = immutable_array(np.diag([2., 2., 2., 1., 1., 1.]), np.float64)
_M = immutable_array([1., 1., 1., 0., 0., 0.], np.float64)
FIELD = 'tissueMechanicsV3'
REVISION = 3
SCHEMA = 'resectionlab.tissue-mechanics.v3'
CUT_BOUNDARY_FIELD = 'cutBoundaryTransportV1'
CUT_BOUNDARY_SCHEMA = 'resectionlab.cut-boundary-transport.v1'
CUT_BOUNDARY_REVISION = 1
_SOFT = ('soft_tissue', 'brain', 'tumor')
_BARRIERS = ('bone', 'vessel', 'unknown', 'membrane', 'dura')
_MAX_ELEMENTS = 4096
_MAX_SOURCE_CELLS = 32768
_LAW = {
    'brainShearPa': 600., 'tumorShearPa': 1200., 'poissonRatio': .48,
    'maxwellShearRatio': .5, 'relaxationSeconds': .25,
    'foundationNPerMmPerMm3': .00002, 'maximumDisplacementMm': 3.,
    'maximumCorotatedStrain': .3, 'volumeRatioBounds': [.75, 1.25],
}


# --------------------------------------------------------------------------- element

def shape_gradients(edges, point):
    """Physical gradients (8, 3) of the trilinear shape functions at a reference point."""
    signs = 2 * CORNERS - 1
    d = np.empty((8, 3))
    for axis in range(3):
        others = [j for j in range(3) if j != axis]
        d[:, axis] = signs[:, axis] * np.prod(1 + signs[:, others] * np.asarray(point, float)[others], axis=1) / 8.
    return d @ np.linalg.inv(np.asarray(edges, float) / 2.)


def _b_matrix(g):
    b = np.zeros((6, 24))
    for node, (x, y, z) in enumerate(g):
        c = 3 * node
        b[0, c] = x; b[1, c + 1] = y; b[2, c + 2] = z
        b[3, c:c + 2] = [y, x]
        b[4, c + 1:c + 3] = [z, y]
        b[5, [c, c + 2]] = [z, x]
    return b


def reference_element(edges):
    """Unit-modulus deviatoric and mean-dilatation stiffness matrices (24 by 24).

    Multiplying by modulus in N/mm² gives stiffness in N/mm.
    """
    edges = np.asarray(edges, float)
    volume = abs(float(np.linalg.det(edges)))
    weight = volume / 8.
    d_dev = _VOIGT_SHEAR - (2. / 3.) * np.outer(_M, _M)
    k_dev = np.zeros((24, 24))
    gauss = []
    for point in product((-1 / math.sqrt(3.), 1 / math.sqrt(3.)), repeat=3):
        g = shape_gradients(edges, point)
        gauss.append(g)
        b = _b_matrix(g)
        k_dev += b.T @ d_dev @ b * weight
    centre = shape_gradients(edges, (0., 0., 0.))
    divergence = centre.ravel()  # d(div u)/du for node-major dofs, volume average for a parallelepiped
    k_vol = volume * np.outer(divergence, divergence)
    return dict(k_dev=k_dev, k_vol=k_vol, centre=centre, gauss=np.asarray(gauss), volume=volume, edges=edges)


def lame_to_bulk(mu, nu):
    return 2. * mu * (1. + nu) / (3. * (1. - 2. * nu))


# --------------------------------------------------------------------------- grid model

class GridModel:
    """Hex8 elements on a structured grid of nodes; elements listed by node ids.

    ``nodes`` (n, 3) rest positions in mm; ``elements`` (e, 8) node indices in
    CORNERS order; ``mu``/``kappa``/``mu1`` per element in N/mm^2; ``fixed``
    boolean per node (all three components clamped).
    """

    def __init__(self, ref, nodes, elements, mu, kappa, mu1=None, tau=None, fixed=None):
        self.ref = ref
        self.nodes = np.ascontiguousarray(nodes, float)
        self.elements = np.ascontiguousarray(elements, np.int64)
        self.n = len(self.nodes)
        self.mu = np.asarray(mu, float).copy()
        self.kappa = np.asarray(kappa, float).copy()
        self.mu1 = np.zeros(len(self.elements)) if mu1 is None else np.asarray(mu1, float).copy()
        self.tau = tau
        fixed = np.zeros(self.n, bool) if fixed is None else np.asarray(fixed, bool)
        self.fixed = np.repeat(fixed[:, None], 3, axis=1) if fixed.ndim == 1 else fixed.copy()
        dofs = (3 * self.elements[:, :, None] + np.arange(3)).reshape(-1, 24)
        self.element_dofs = dofs
        e = len(self.elements)
        self._scatter = sparse.csr_matrix((np.ones(e * 24), (dofs.ravel(), np.arange(e * 24))), shape=(3 * self.n, e * 24))
        self._kk = np.ascontiguousarray(np.hstack([ref['k_dev'], ref['k_vol']]))
        rest = self.nodes[self.elements]
        self._rest_local = rest - rest.mean(axis=1, keepdims=True)

    # rotations ---------------------------------------------------------------
    def rotations(self, u):
        """Polar rotation of each element's centre deformation gradient (e, 3, 3)."""
        local = u.reshape(-1, 3)[self.elements]
        f = np.eye(3) + np.einsum('eai,aj->eij', local, self.ref['centre'])
        w, _, vt = np.linalg.svd(f)
        r = w @ vt
        flip = np.linalg.det(r) < 0
        if flip.any():
            w = w.copy(); w[flip, :, 2] *= -1; r = w @ vt
        return r

    # operators ---------------------------------------------------------------
    def coefficients(self, gamma=0.):
        return self.mu + gamma * self.mu1, self.kappa

    def apply(self, x, rot, mu, kappa):
        """y = sum_e R_e (mu_e Kdev + kappa_e Kvol) R_e^T x_e (x, y flat, 3n)."""
        local = x.reshape(-1, 3)[self.elements]                       # (e, 8, 3)
        if rot is not None:
            local = np.einsum('eji,eaj->eai', rot, local)              # R^T x
        t = local.reshape(-1, 24) @ self._kk                           # (e, 48)
        t = mu[:, None] * t[:, :24] + kappa[:, None] * t[:, 24:]
        if rot is not None:
            t = np.einsum('eij,eaj->eai', rot, t.reshape(-1, 8, 3)).reshape(-1, 24)
        return self._scatter @ t.ravel()

    def rotation_load(self, rot, mu, kappa):
        """sum_e R_e K_e (X_e - R_e^T X_e): the corotational right-hand side (3n)."""
        x = self._rest_local
        back = np.einsum('eji,eaj->eai', rot, x)
        d = (x - back).reshape(-1, 24) @ self._kk
        d = mu[:, None] * d[:, :24] + kappa[:, None] * d[:, 24:]
        d = np.einsum('eij,eaj->eai', rot, d.reshape(-1, 8, 3)).reshape(-1, 24)
        return self._scatter @ d.ravel()

    def assemble(self, mu, kappa):
        """Unrotated global stiffness, CSR (3n x 3n)."""
        e = len(self.elements)
        vals = (mu[:, None, None] * self.ref['k_dev'] + kappa[:, None, None] * self.ref['k_vol']).ravel()
        rows = np.repeat(self.element_dofs, 24, axis=1).ravel()
        cols = np.tile(self.element_dofs, (1, 24)).ravel()
        return sparse.coo_matrix((vals, (rows, cols)), shape=(3 * self.n, 3 * self.n)).tocsr()

    def energy(self, u, rot, mu, kappa):
        """Corotational strain energy sum_e 1/2 d_e^T K_e d_e, d_e = R^T(X+u) - X (local)."""
        x = self._rest_local + u.reshape(-1, 3)[self.elements] - u.reshape(-1, 3)[self.elements].mean(axis=1, keepdims=True)
        d = np.einsum('eji,eaj->eai', rot, x) - self._rest_local
        d = d.reshape(-1, 24)
        t = d @ self._kk
        return float(0.5 * np.sum(d * (mu[:, None] * t[:, :24] + kappa[:, None] * t[:, 24:])))

    def strains(self, u, rot):
        """Rotated-frame small strain at element centres (e, 3, 3)."""
        local = u.reshape(-1, 3)[self.elements] - u.reshape(-1, 3)[self.elements].mean(axis=1, keepdims=True)
        x = self._rest_local + local
        d = np.einsum('eji,eaj->eai', rot, x) - self._rest_local
        g = np.einsum('eai,aj->eij', d, self.ref['centre'])
        return (g + g.transpose(0, 2, 1)) / 2.

    def corotated(self, u, rot):
        """Material-frame displacement of each corner, with translation factored out."""
        local = u.reshape(-1, 3)[self.elements]
        current = self._rest_local + local - local.mean(axis=1, keepdims=True)
        return np.einsum('eji,eaj->eai', rot, current) - self._rest_local

    def memory_load(self, history, rot):
        stress = history.reshape(-1, 24) @ self.ref['k_dev']
        forces = self.mu1[:, None, None] * stress.reshape(-1, 8, 3)
        return self._scatter @ np.einsum('eij,eaj->eai', rot, forces).ravel()


def quantise(scale):
    """Power-of-two level of a positive stiffness scale (preconditioner key)."""
    return np.exp2(np.floor(np.log2(np.maximum(scale, 1e-300))))


class Solver:
    """Fixed-structure PCG with a keyed LU preconditioner (deterministic given its inputs)."""

    def __init__(self, model, springs=None, *, tol=1e-9, max_iter=60):
        self.model = model
        self.tol = tol
        self.max_iter = max_iter
        self.springs = springs  # sparse (3n x 3n) symmetric PSD, or None
        self._key = None
        self._lu = None
        self._lock = Lock()
        self.factorizations = 0

    def _precondition(self, mu, kappa):
        m = self.model
        qm, qk = quantise(mu), quantise(kappa)
        free = ~m.fixed.ravel()
        digest = hashlib.sha256()
        for part in (qm, qk, free, m.elements):
            digest.update(np.ascontiguousarray(part).tobytes())
        if self.springs is not None:
            s = self.springs.tocsr(); s.sort_indices()
            for part in (s.indptr, s.indices, s.data):
                digest.update(np.ascontiguousarray(part).tobytes())
        key = digest.hexdigest()
        if key != self._key:
            a = m.assemble(qm, qk)
            if self.springs is not None:
                a = a + self.springs
            a = a.tocsc()[free][:, free].tocsc()
            self._lu = splu(a, permc_spec='COLAMD', options=dict(SymmetricMode=True))
            self._key = key
            self._free = free
            self.factorizations += 1
        return self._lu, self._free

    def solve(self, rot, mu, kappa, rhs, x0):
        """PCG on free dofs; returns (x, iterations, relative residual)."""
        if self.model.fixed.all():
            return x0.copy(), 0, 0.
        lu, free = self._precondition(mu, kappa)
        m = self.model

        def full_op(full):
            y = m.apply(full, rot, mu, kappa)
            if self.springs is not None:
                y = y + self.springs @ full
            return y

        def op(v):
            full = np.zeros(3 * m.n); full[free] = v
            return full_op(full)[free]

        # Prescribed values on fixed dofs come from x0 (zero for clamped supports).
        x = x0[free].copy()
        r = (rhs - full_op(x0))[free]
        norm_b = float(np.linalg.norm(rhs[free] - full_op(np.where(free, 0., x0))[free])) or 1.
        z = lu.solve(r)
        p = z.copy(); rz = float(r @ z)
        it = 0
        res = float(np.linalg.norm(r)) / norm_b
        while res > self.tol and it < self.max_iter:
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
            z = lu.solve(r)
            rz_new = float(r @ z)
            p = z + (rz_new / rz) * p; rz = rz_new
        full = np.zeros(3 * m.n); full[free] = x; full[~free] = x0[~free]
        return full, it, res


def step(model, solver, u, z, external, h, *, rot=None, passive_pairs=()):
    """One quasi-static backward-Euler tick of the corotational SLS. Returns (u, z, info)."""
    gamma = 0. if model.tau is None else model.tau / (model.tau + h)
    if rot is None:
        rot = model.rotations(u)
    mu, kappa = model.coefficients(gamma)
    rhs = external + model.rotation_load(rot, mu, kappa)
    if gamma:
        rhs = rhs + gamma * model.memory_load(z, rot)
    u_new, iterations, residual = solver.solve(rot, mu, kappa, rhs, u)
    info = {'iterations': iterations, 'residual': residual}
    if passive_pairs:
        from . import surgical_passive_contact as passive
        u_new, reaction = passive.project(solver, passive_pairs, u, u_new, rot, mu, kappa)
        info['passiveReactions'] = reaction
    if model.tau is not None:
        z = gamma * z + (1. - gamma) * model.corotated(u_new, rot)
    return u_new, z, info


# --------------------------------------------------------------------------- domain on the source grid

def _half_counts(width, spacing, cells_per_element):
    # Ignore a single rounding unit at exact multiples of physical spacing.
    return np.ceil(np.nextafter(width / spacing / cells_per_element, -np.inf))


def domain_frame(scene, centre_index, half_width_mm, cells_per_element):
    """Origin cell index and element counts of a box aligned with the source grid."""
    s = int(cells_per_element)
    spacing = np.linalg.norm(np.asarray(scene.affine, float)[:3, :3], axis=0)
    half = _half_counts(half_width_mm, spacing, s).astype(int)
    centre = np.rint(np.asarray(centre_index, float)).astype(int)
    origin = centre - half * s
    return origin, 2 * half


def cell_block(array, origin, size, fill):
    """array[origin:origin+size] with ``fill`` outside the grid (3-D)."""
    out = np.full(tuple(size), fill, dtype=array.dtype)
    lo = np.maximum(origin, 0); hi = np.minimum(origin + size, array.shape)
    if np.all(hi > lo):
        out[tuple(slice(a - o, b - o) for a, b, o in zip(lo, hi, origin))] = array[tuple(slice(a, b) for a, b in zip(lo, hi))]
    return out


def _face_nodes(element_ijk, element_index, node_flat, links):
    """Join corners across supported faces only. Corner and edge contact alone transmit no load."""
    occurrences = np.arange(len(element_ijk) * 8).reshape(-1, 8)
    pairs = []
    for axis, link in enumerate(links):
        left = np.argwhere(link)
        right = left.copy()
        right[:, axis] += 1
        a = element_index[tuple(left.T)]
        b = element_index[tuple(right.T)]
        present = (a >= 0) & (b >= 0)
        pairs.append((occurrences[a[present]][:, CORNERS[:, axis] == 1].ravel(),
                      occurrences[b[present]][:, CORNERS[:, axis] == 0].ravel()))
    rows, cols = [np.concatenate(part) for part in zip(*pairs, strict=True)]
    n = len(node_flat)
    adjacency = sparse.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    count, identities = connected_components(adjacency, directed=False)
    representatives = np.full(count, n)
    np.minimum.at(representatives, identities, np.arange(n))
    sides = np.zeros(count, dtype=np.uint16)
    np.bitwise_or.at(sides, identities, 1 << np.tile(np.arange(8), len(element_ijk)))
    return node_flat[representatives], identities, sides


def build_domain(scene, origin, blocks, s, *, cell_mu, cell_kappa, cell_mu1, rigid, tau,
                 clamp_box=True, face_links=None):
    """Hex8 grid model over the box; per-cell moduli (N/mm^2, zero = void) and a rigid-cell mask.

    ``cell_*`` and ``rigid`` are arrays over the box's cells (shape blocks*s).
    Returns (model, info) where info carries the element/node bookkeeping.
    """
    blocks = np.asarray(blocks, int)
    def per_element(field):
        return field.reshape(blocks[0], s, blocks[1], s, blocks[2], s).sum(axis=(1, 3, 5)) / s ** 3
    mu = per_element(cell_mu); kappa = per_element(cell_kappa); mu1 = per_element(cell_mu1)
    rigid_e = rigid.reshape(blocks[0], s, blocks[1], s, blocks[2], s).any(axis=(1, 3, 5))
    present = (mu > 0) | rigid_e
    deformable = mu > 0
    element_ijk = np.argwhere(deformable)
    element_index = np.full(blocks, -1, np.int64)
    element_index[tuple(element_ijk.T)] = np.arange(len(element_ijk))
    corner_ijk = (element_ijk[:, None, :] + CORNERS[None]).reshape(-1, 3)
    node_shape = blocks + 1
    flat = np.ravel_multi_index(corner_ijk.T, node_shape)
    if face_links is None:
        node_ids, inverse = np.unique(flat, return_inverse=True)
        sides = np.zeros(len(node_ids), dtype=np.uint16)
        np.bitwise_or.at(sides, inverse, 1 << np.tile(np.arange(8), len(element_ijk)))
    else:
        node_ids, inverse, sides = _face_nodes(element_ijk, element_index, flat, face_links)
    elements = inverse.reshape(-1, 8)
    node_ijk = np.column_stack(np.unravel_index(node_ids, node_shape))
    affine = np.asarray(scene.affine, float)
    index_pos = origin + s * node_ijk - .5
    nodes = index_pos @ affine[:3, :3].T + affine[:3, 3]
    fixed = np.zeros(len(node_ids), bool)
    if clamp_box:
        fixed |= np.any((node_ijk == 0) | (node_ijk == blocks), axis=1)
    rigid_ijk = np.argwhere(rigid_e)
    if len(rigid_ijk):
        rigid_nodes = np.unique(np.ravel_multi_index((rigid_ijk[:, None, :] + CORNERS[None]).reshape(-1, 3).T, node_shape))
        fixed |= np.isin(node_ids, rigid_nodes)
    ref = reference_element(affine[:3, :3] * s)
    e_mu = mu[deformable]; e_kappa = kappa[deformable]; e_mu1 = mu1[deformable]
    centre = nodes.mean(axis=0) if len(nodes) else np.zeros(3)
    model = GridModel(ref, nodes - centre, elements, e_mu, e_kappa, e_mu1, tau, fixed)
    info = dict(element_ijk=element_ijk, element_index=element_index, node_ids=node_ids, node_shape=node_shape,
                origin=np.asarray(origin), blocks=blocks, s=s, centre_mm=centre, present=present, sides=sides)
    return model, info


def cell_interpolation(info, cell_index):
    """Element id and the 8 trilinear weights of source cells (index coordinates, (m, 3))."""
    s = info['s']
    rel = np.asarray(cell_index) - info['origin']
    e_ijk = rel // s
    inside = np.all((e_ijk >= 0) & (e_ijk < info['blocks']), axis=1)
    element = np.full(len(rel), -1, np.int64)
    element[inside] = info['element_index'][tuple(e_ijk[inside].T)]
    t = (rel - e_ijk * s + .5) / s
    return element, _corner_weights(t)


def _corner_weights(t):
    w = np.ones((len(t), 8))
    for a in range(3):
        w *= np.where(CORNERS[None, :, a] == 1, t[:, None, a], 1 - t[:, None, a])
    return w


# --------------------------------------------------------------------------- engine coupling

def default_declaration(center_ras_mm, *, half_width_mm=6., cells_per_element=1, cut_boundary_revision=None,
                        frazier_contact_revision=None, passive_contact_revision=None):
    return {'revision': REVISION, 'centerRasMm': [float(x) for x in center_ras_mm],
            'halfWidthMm': half_width_mm, 'cellsPerElement': cells_per_element,
            **({'cutBoundaryRevision': cut_boundary_revision} if cut_boundary_revision is not None else {}),
            **({'frazierContactRevision': frazier_contact_revision} if frazier_contact_revision is not None else {}),
            **({'passiveContactRevision': passive_contact_revision} if passive_contact_revision is not None else {})}


def _frame(engine, payload):
    if (type(payload) is not dict or set(payload) - {'cutBoundaryRevision', 'frazierContactRevision', 'passiveContactRevision'}
            != set(default_declaration([0., 0., 0.]))
            or type(payload['revision']) is not int or payload['revision'] != REVISION):
        raise ValueError('INVALID_TISSUE_MECHANICS_DECLARATION')
    if 'cutBoundaryRevision' in payload and (type(payload['cutBoundaryRevision']) is not int
                                             or payload['cutBoundaryRevision'] != CUT_BOUNDARY_REVISION):
        raise ValueError('INVALID_CUT_BOUNDARY_TRANSPORT_REVISION')
    center = payload['centerRasMm']
    width = payload['halfWidthMm']
    s = payload['cellsPerElement']
    if (type(center) is not list or len(center) != 3
            or any(type(x) not in (float, int) or not math.isfinite(x) for x in center)
            or type(width) not in (float, int) or not math.isfinite(width) or not 1. <= width <= 20.
            or type(s) is not int or s not in (1, 2, 4)):
        raise ValueError('INVALID_TISSUE_MECHANICS_DOMAIN')
    scene = engine.scene
    index = scene.inverse[:3, :3] @ center + scene.inverse[:3, 3]
    if np.any(index < -.5) or np.any(index >= np.asarray(scene.shape) - .5):
        raise ValueError('TISSUE_MECHANICS_CENTER_OUTSIDE_SOURCE')
    blocks_float = 2 * _half_counts(width, scene.spacing, s)
    count = np.prod(blocks_float)
    if count > _MAX_ELEMENTS or count * s ** 3 > _MAX_SOURCE_CELLS:
        raise ValueError('TISSUE_MECHANICS_DOMAIN_TOO_LARGE')
    origin, blocks = domain_frame(scene, index, width, s)
    return origin, blocks, s


def configure(engine, payload):
    """Install a replayed local domain on a quiescent revision-2 engine."""
    from . import surgical_world_clock as clock

    if type(payload) is dict and type(payload.get('revision')) is int and payload['revision'] == 4:
        from . import surgical_tissue_mechanics_v4 as revision4
        return revision4.configure(engine, payload)

    if FIELD in engine.state:
        raise ValueError('TISSUE_MECHANICS_ALREADY_CONFIGURED')
    if not clock.enabled(engine):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_STEPPING_REVISION_2')
    if not 10 <= engine.state[clock.FIELD]['rateHz'] <= 100:
        raise ValueError('TISSUE_MECHANICS_REQUIRES_10_TO_100_HZ_WORLD_CLOCK')
    if any(name in engine.scene.properties for name in ('brainContinuumV1', 'gliomaMaterialsV1', 'mechanicalExposureV1')):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_COMPATIBLE_BRAIN_PROFILE')
    if (engine.state.get('deformation') or engine.state['deformationModel']['velocities']):
        raise ValueError('TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE')
    origin, blocks, s = _frame(engine, payload)
    cut_boundary_revision = payload.get('cutBoundaryRevision')
    frazier_contact_revision = payload.get('frazierContactRevision')
    passive_contact_revision = payload.get('passiveContactRevision')
    if 'frazierContactRevision' in payload:
        from . import surgical_frazier_contact as frazier
        frazier.validate(engine, cut_boundary_revision, frazier_contact_revision)
    if 'passiveContactRevision' in payload:
        from . import surgical_passive_contact as passive
        passive.validate(engine, passive_contact_revision)
    if cut_boundary_revision is not None:
        from . import surgical_removal_field as removal
        field = removal.state(engine)
        if field is None:
            raise ValueError('CUT_BOUNDARY_TRANSPORT_REQUIRES_REMOVAL_FIELD')
        if field['removedSubSamples']:
            raise ValueError('CUT_BOUNDARY_TRANSPORT_REQUIRES_UNCARVED_REMOVAL_FIELD')
    state = {'schema': SCHEMA, 'declaration': default_declaration(
                 [float(x) for x in payload['centerRasMm']], half_width_mm=float(payload['halfWidthMm']),
                 cells_per_element=s, cut_boundary_revision=cut_boundary_revision,
                 frazier_contact_revision=frazier_contact_revision, passive_contact_revision=passive_contact_revision),
             'originIndex': origin.tolist(), 'elementCounts': blocks.tolist(),
             'material': copy.deepcopy(_LAW), 'history': {}, 'lastTick': None}
    engine.state[FIELD] = state
    model, data = _model(engine)
    if not len(model.elements):
        raise ValueError('TISSUE_MECHANICS_DOMAIN_HAS_NO_RETAINED_TISSUE')
    return {'kind': 'tissue_mechanics_enabled', 'revision': REVISION,
            'retainedElements': len(model.elements), 'supportedNodes': int(model.fixed[:, 0].sum()),
            'sourceCells': len(data['cells']),
            **({'cutBoundaryRevision': cut_boundary_revision} if cut_boundary_revision is not None else {}),
            **({'frazierContactRevision': frazier_contact_revision} if frazier_contact_revision is not None else {}),
            **({'passiveContactRevision': passive_contact_revision} if passive_contact_revision is not None else {})}


def descriptor(engine):
    return {'model': FIELD, 'schema': SCHEMA, 'parameterSource': 'assumed-research',
            **copy.deepcopy({key: value for key, value in engine.state[FIELD].items() if key != 'history'})}


def _box(engine):
    """Immutable scene inputs in the domain and its one-source-cell support halo."""
    state = engine.state[FIELD]
    key = (id(engine.scene), tuple(state['originIndex']), tuple(state['elementCounts']),
           state['declaration']['cellsPerElement'])
    old = engine.__dict__.get('_tissue_v3_box')
    if old is not None and old[0] == key:
        return old[1]
    _, origin_tuple, block_tuple, s = key
    scene = engine.scene
    origin = np.asarray(origin_tuple)
    blocks = np.asarray(block_tuple)
    halo_shape = blocks * s + 2
    ijk = np.indices(halo_shape).reshape(3, -1).T + origin - 1
    inside = np.all((ijk >= 0) & (ijk < scene.shape), axis=1)
    source_ids = np.full(len(ijk), -1, dtype=np.int64)
    source_ids[inside] = np.ravel_multi_index(ijk[inside].T, scene.shape)
    source_ids = source_ids.reshape(halo_shape)
    labels = cell_block(scene.labels, origin - 1, halo_shape, 0)
    material = np.zeros_like(labels, dtype=np.int8)
    shift = engine.__dict__.get('_brain_shift')
    intracranial_ids = set(shift['regionIds']) if shift is not None else set(engine.by_label)
    for label, region in engine.by_label.items():
        if label in intracranial_ids and region['material'] in _SOFT:
            material[labels == label] = 2 if region['material'] == 'tumor' else 1
    operative_owners = engine.__dict__.get('_operative_body_for_cell')
    if operative_owners is not None:
        for index in zip(*np.nonzero(material)):
            if int(source_ids[index]) in operative_owners:
                material[index] = 0
    offsets = {int(source_ids[index]): index for index in zip(*np.nonzero(material))}
    box = origin, blocks, s, source_ids, material, offsets
    engine._tissue_v3_box = key, box
    return box


def _connected_faces(fraction, holes, cuts, offsets, n):
    """Load paths require opposed retained source faces and an intact source bond."""
    faces = []
    for axis in range(3):
        left = [slice(None)] * 3
        right = left.copy()
        left[axis], right[axis] = slice(None, -1), slice(1, None)
        faces.append((fraction[tuple(left)] > 0) & (fraction[tuple(right)] > 0))
    if holes:
        from .surgical_removal_field import _unpack

        masks = {offsets[cell]: _unpack(words, n ** 3).reshape((n,) * 3) for cell, words in holes}
        full = np.ones((n,) * 3, bool)
        for index in masks:
            for axis in range(3):
                for shift in (-1, 1):
                    neighbor = list(index)
                    neighbor[axis] += shift
                    neighbor = tuple(neighbor)
                    low, high = (neighbor, index) if shift < 0 else (index, neighbor)
                    if low[axis] < 0 or high[axis] >= fraction.shape[axis] or not faces[axis][low]:
                        continue
                    a = np.take(masks.get(low, full), -1, axis=axis)
                    b = np.take(masks.get(high, full), 0, axis=axis)
                    faces[axis][low] = bool(np.any(a & b))
    for first, second in cuts:
        low, high = offsets[first], offsets[second]
        difference = np.subtract(high, low)
        if np.abs(difference).sum() == 1:
            axis = int(np.flatnonzero(difference)[0])
            faces[axis][low if difference[axis] > 0 else high] = False
    return faces


def _element_faces(faces, blocks, s):
    """Reduce source interfaces to hex faces, including both outer supports."""
    result = []
    for axis, face in enumerate(faces):
        crop = [slice(1, -1)] * 3
        crop[axis] = slice(None, None, s)
        plane = np.moveaxis(face[tuple(crop)], axis, 0)
        b1, b2 = np.delete(blocks, axis)
        planes = plane.reshape(blocks[axis] + 1, b1, s, b2, s).any(axis=(2, 4))
        result.append(np.moveaxis(planes, 0, axis))
    return result


def _source_bonds(faces, volume):
    """Pairs of retained source rows, used for the ordinary neighbor metric."""
    index = np.full(volume.shape, -1, dtype=np.int64)
    retained = volume > 0
    index[retained] = np.arange(retained.sum())
    bonds = []
    for axis, face in enumerate(faces):
        left = [slice(None)] * 3
        right = left.copy()
        left[axis], right[axis] = slice(None, -1), slice(1, None)
        linked = face[1:-1, 1:-1, 1:-1]
        bonds.append((index[tuple(left)][linked], index[tuple(right)][linked]))
    return bonds


def _revision4(engine):
    return engine.state[FIELD]['declaration']['revision'] == 4


def _model(engine):
    """Material and topology derived from the current engine ledgers."""
    from . import surgical_deformation_v2 as lattice

    if _revision4(engine):
        from . import surgical_tissue_mechanics_v4 as revision4
        return revision4.build(engine)
    from . import surgical_removal_field as removal

    box = _box(engine)
    origin, blocks, s, source_ids, material, offsets = box
    omitted = frozenset(c for c in engine.state['removed'] if c in offsets)
    omitted |= frozenset(c for c in lattice.rigid_cells(engine) if c in offsets)
    blocked = lattice._blocked(engine) if reference_paths.use_reference('hex-cut-edges') else lattice._blocked_view(engine)
    cuts = tuple(sorted(edge for edge in blocked if edge[0] in offsets and edge[1] in offsets))
    field = removal.state(engine)
    n = field['declaration']['subSamplesPerAxis'] if field is not None else 1
    holes = (() if field is None else tuple(sorted((int(c), tuple(words)) for c, words in field['cells'].items()
                                                 if int(c) in offsets and int(c) not in omitted)))
    law = engine.state[FIELD]['material']
    key = (omitted, cuts, n, holes, law['brainShearPa'], law['tumorShearPa'], law['poissonRatio'],
           law['maxwellShearRatio'], law['relaxationSeconds'], law['foundationNPerMmPerMm3'])
    previous = engine.__dict__.get('_tissue_v3_model')
    if previous is not None and previous[0] is box and previous[1] == key:
        return previous[2:]
    fraction = (material != 0).astype(float)
    for c in omitted:
        fraction[offsets[c]] = 0.
    for c, words in holes:
        fraction[offsets[c]] = sum(word.bit_count() for word in words) / n ** 3
    inside = np.s_[1:-1, 1:-1, 1:-1]
    volume = fraction[inside]
    mu = np.where(material[inside] == 2, law['tumorShearPa'], law['brainShearPa']) * 1e-6 * volume
    source_faces = _connected_faces(fraction, holes, cuts, offsets, n)
    faces = _element_faces(source_faces, blocks, s)
    face_links = tuple(np.take(face, np.arange(1, blocks[axis]), axis=axis) for axis, face in enumerate(faces))
    model, data = build_domain(engine.scene, origin, blocks, s, cell_mu=mu,
                               cell_kappa=lame_to_bulk(mu, law['poissonRatio']),
                               cell_mu1=law['maxwellShearRatio'] * mu, rigid=np.zeros(volume.shape, bool),
                               tau=law['relaxationSeconds'], clamp_box=False, face_links=face_links)
    for axis, face in enumerate(faces):
        for side in (0, 1):
            boundary = (data['element_ijk'][:, axis] == side * (blocks[axis] - 1))
            elements = data['element_ijk'][boundary].copy()
            elements[:, axis] = side * blocks[axis]
            attached = face[tuple(elements.T)]
            nodes = model.elements[boundary][attached][:, CORNERS[:, axis] == side]
            model.fixed[nodes] = True
    local_ijk = np.argwhere(volume > 0)
    cells = source_ids[inside][tuple(local_ijk.T)]
    indices = local_ijk + origin
    element, weights = cell_interpolation(data, indices)
    nodes = model.elements[element]
    count = len(cells)
    interpolation = sparse.csr_matrix((weights.ravel(), (np.repeat(np.arange(count), 8), nodes.ravel())),
                                       shape=(count, model.n))
    cell_volume = volume[tuple(local_ijk.T)] * engine.scene.voxel_mm3
    foundation = np.repeat(interpolation.T @ cell_volume, 3) * law['foundationNPerMmPerMm3']
    data.update(cells=cells, rows={int(c): row for row, c in enumerate(cells)}, indices=indices,
                volumes=volume[tuple(local_ijk.T)], interpolation=interpolation, foundation=foundation,
                sourceBonds=_source_bonds(source_faces, volume),
                elementIds=[str(k) for k in np.ravel_multi_index(data['element_ijk'].T, blocks)])
    engine._tissue_v3_model = box, key, model, data
    return model, data


def begin_hold(engine, hand, cells, position):
    """Keep the shared hold contract and refuse contacts outside the declared patch."""
    from . import surgical_deformation_v2 as lattice

    if _revision4(engine):
        from . import surgical_tissue_mechanics_v4 as revision4
        return revision4.begin_hold(engine, hand, cells, position)

    _, data = _model(engine)
    removed = set(engine.state['removed'])
    held = {c for key, hold in engine.state['holds'].items() if key != hand for c in hold['cells']}
    cells = [c for c in sorted(set(cells) - removed) if lattice._material(engine, c) in _SOFT]
    if not cells:
        return
    if (held | lattice.rigid_cells(engine)).intersection(cells):
        raise ValueError('MATERIAL_ALREADY_HELD')
    if any(c not in data['rows'] for c in cells):
        raise ValueError('TISSUE_MECHANICS_HOLD_OUTSIDE_DOMAIN')
    position = lattice._position(position).tolist()
    engine.state['holds'][hand] = {'cells': cells, 'origin': position, 'target': position[:], 'offset': [0, 0, 0],
        'baseDisplacements': {str(c): engine.state['deformation'].get(str(c), [0., 0., 0.])[:] for c in cells}}


def hold_targets(engine, hold):
    """The same bounded drive used in the assembled spring and suction readout."""
    from . import surgical_deformation_v2 as lattice

    if _revision4(engine):
        from . import surgical_tissue_mechanics_v4 as revision4
        return revision4.hold_targets(engine, hold)
    from . import surgical_removal_field as removal
    from . import surgical_suction_traction as suction

    cells = hold['cells']
    delta = np.subtract(hold['target'], hold['origin'])
    compensation = suction.hold_shift_compensation(engine, hold)
    settings = lattice._settings(engine)
    stiffness = settings['holdStiffnessNPerMm']
    limit = min(engine.state[FIELD]['material']['maximumDisplacementMm'],
                settings['maxForceN'] / stiffness)
    targets = np.broadcast_to(delta, (len(cells), 3)).copy()
    for row, c in enumerate(cells):
        targets[row] += hold['baseDisplacements'].get(str(c), [0., 0., 0.])
        if c in compensation:
            targets[row] += compensation[c]
    targets *= np.minimum(1., limit / np.maximum(np.linalg.norm(targets, axis=1), 1e-15))[:, None]
    springs = np.full(len(cells), stiffness)
    field = removal.state(engine)
    if field is not None:
        count = field['declaration']['subSamplesPerAxis'] ** 3
        for row, c in enumerate(cells):
            words = field['cells'].get(str(c))
            if words is not None:
                springs[row] *= sum(word.bit_count() for word in words) / count
    return springs, targets


def _history(state, model, data):
    """Transfer by stable source element and its corners after support changes."""
    if state['declaration']['revision'] == 4:
        from . import surgical_tissue_mechanics_v4 as revision4
        u, _ = revision4.history_cached(state, model, data)   # once per publication (read-only)
        return u, None
    u = np.zeros((model.n, 3))
    z = np.zeros((len(model.elements), 8, 3))
    for row, key in enumerate(data['elementIds']):
        value = state['history'].get(key)
        if value is not None:
            saved, z[row] = value
            u[model.elements[row]] = saved
    u[model.fixed] = 0.
    return u.ravel(), z


def cut_transport_enabled(engine):
    state = engine.state.get(FIELD)
    return state is not None and state['declaration'].get('cutBoundaryRevision') == CUT_BOUNDARY_REVISION


def _scenario_corner_offsets(shift, index, shape):
    """Sample one scenario vector at each geometric node from adjacent source centres."""
    base = np.floor(index).astype(np.int64)
    adjacent = base[:, None, :] + CORNERS[None, :, :]
    valid = np.all((adjacent >= 0) & (adjacent < shape), axis=2)
    vectors = np.zeros_like(adjacent, dtype=float)
    vectors[valid] = shift.displacement_mm(np.ravel_multi_index(adjacent[valid].T, shape))
    return np.einsum('nc,ncd->nd', _corner_weights(index - base), vectors)


BACKGROUND_SHIFT_REVISION = 1
# Three 20-bit coordinates fit in an int64 key in lexicographic order.
_BACKGROUND_NODE_SIDE = 1 << 20
_BACKGROUND_NODE_BIAS = _BACKGROUND_NODE_SIDE // 2
_BACKGROUND_NODE_SHAPE = (_BACKGROUND_NODE_SIDE,) * 3
_BACKGROUND_NODE_STRIDES = np.array((_BACKGROUND_NODE_SIDE ** 2, _BACKGROUND_NODE_SIDE, 1), dtype=np.int64)
_BACKGROUND_CORNER_KEYS = CORNERS @ _BACKGROUND_NODE_STRIDES


def background_shift_phase(state):
    """Index phase of the declared Hex8 lattice, invariant under whole-element recentering."""
    declaration = state.get('declaration', {})
    if declaration.get('revision') != 4 or declaration.get('backgroundShiftRevision') != BACKGROUND_SHIFT_REVISION:
        return None
    return tuple(int(i) % declaration['cellsPerElement'] for i in state['originIndex'])


def _background_shift_nodes(low, reference):
    # Leave room for the upper corner. Out-of-range and nonfinite queries keep
    # the original floating-point node construction.
    bias = _BACKGROUND_NODE_BIAS
    if reference or not (-bias <= low.min() and low.max() < bias - 1):
        nodes = low[:, None, :] + CORNERS
        return np.unique(nodes.reshape(-1, 3), axis=0, return_inverse=True)

    coordinates = low.astype(np.int64)
    coordinates += bias
    base = coordinates @ _BACKGROUND_NODE_STRIDES
    keys = base[:, None] + _BACKGROUND_CORNER_KEYS
    unique, rows = np.unique(keys.ravel(), return_inverse=True)
    nodes = np.stack(np.unravel_index(unique, _BACKGROUND_NODE_SHAPE), axis=-1, dtype=float)
    nodes -= bias
    return nodes, rows


class BackgroundShift:
    """The scenario at Hex8 lattice nodes, extended over the scene in rest index coordinates."""

    def __init__(self, shape, phase, stride, shift):
        self.shape, self.phase, self.stride, self.shift = shape, phase, stride, shift

    @property
    def motion_bound_mm(self):
        return float(getattr(self.shift, 'scale', 0.))

    def displacement_mm(self, index):
        index = np.asarray(index, dtype=None if isinstance(index, np.ndarray) else float).reshape(-1, 3)
        if self.shift is None:
            return np.zeros_like(np.asarray(index, dtype=float))
        result = np.empty_like(index, dtype=float)
        zero = np.asarray(self.phase) - .5
        reference = reference_paths.use_reference('hex-background-shift-projection')
        # Convert to double precision within each batch, including when the
        # registered cortex supplies float32 coordinates.
        for start in range(0, len(index), 8192):
            batch = slice(start, start + 8192)
            rel = np.array(index[batch], dtype=float, copy=True)
            rel -= zero
            rel /= self.stride
            low = np.floor(rel)
            unique, rows = _background_shift_nodes(low, reference)
            offsets = _scenario_corner_offsets(self.shift, zero + self.stride * unique, self.shape)
            result[batch] = np.einsum('nc,ncd->nd', _corner_weights(rel - low), offsets[rows.reshape(-1, 8)])
        return result


def background_shift(engine, shift):
    """The shared scene-fixed scenario field of the opt-in cut transport."""
    state = engine.state.get(FIELD, {})
    phase = background_shift_phase(state)
    if phase is None:
        return None
    shape, stride = engine.scene.shape, state['declaration']['cellsPerElement']
    cached = getattr(engine, '_hex_background_shift', None)
    if (cached is None or cached.shift is not shift or cached.shape != shape
            or cached.phase != phase or cached.stride != stride):
        cached = engine._hex_background_shift = BackgroundShift(shape, phase, stride, shift)
    return cached


def piece_element_ids(data):
    """Unique int64 element ids of a fracture patch: the global id of a whole block and
    -(gid * m^3 + anchor + 1) for a piece of a split block. Returns (ids, m^3 or None)."""
    base = next(iter(data['pieceLabels'].values())).shape[0] ** 3 if data['pieceLabels'] else None
    ids = []
    for key in data['pieceKeys']:
        gid, _, anchor = key.partition(':')
        ids.append(int(gid) if not anchor else -(int(gid) * base + int(anchor) + 1))
    return ids, base


def split_tables(data):
    """Per element row: index of its split block (-1 if whole), the stacked piece labels and rows.

    None when no block is split. Cached in ``data`` (a build's bookkeeping is immutable).
    """
    if '_splitTables' in data:
        return data['_splitTables']
    split = sorted(block for block, rows in data['pieceRows'].items() if len(rows) > 1)
    result = None
    if split:
        block_of_row = np.full(len(data['pieceKeys']), -1, np.int64)
        widest = max(len(data['pieceRows'][block]) for block in split)
        labels = np.stack([data['pieceLabels'][block] for block in split])
        rows = np.full((len(split), widest), -1, np.int64)
        for b, block in enumerate(split):
            rows[b, :len(data['pieceRows'][block])] = data['pieceRows'][block]
            block_of_row[data['pieceRows'][block]] = b
        for array in (block_of_row, labels, rows):
            array.setflags(write=False)
        result = block_of_row, labels, rows
    data['_splitTables'] = result
    return result


def split_piece_rows(tables, elements, t, *, void='keep'):
    """Piece of a split block that holds each point, from its block coordinates ``t`` in [0, 1].

    ``elements`` are element rows from the block lookup (``element_index``: the largest piece, or the
    cell's majority piece). The sub-sample containing the point decides. A point on a sub-sample face
    looks at both sides (all 8 neighbouring sub-samples within 1e-9 of a block coordinate) and keeps
    the given piece when that piece is among them, else takes the first retained one in corner order.
    A point whose neighbouring sub-samples are all removed keeps the given row (``void='keep'``) or
    gets -1 (``void='none'``). Rows of whole blocks are returned unchanged.
    """
    elements = np.asarray(elements, np.int64)
    if tables is None or not len(elements):
        return elements
    block_of_row, labels, rows = tables
    b = np.where(elements >= 0, block_of_row[elements.clip(0)], -1)
    chosen = np.flatnonzero(b >= 0)
    if not len(chosen):
        return elements
    m = labels.shape[1]
    x = np.asarray(t, float)[chosen] * m
    low = np.floor(x - 1e-9).astype(np.int64).clip(0, m - 1)
    high = np.floor(x + 1e-9).astype(np.int64).clip(0, m - 1)
    result = elements.copy()
    owner_label = np.full(len(chosen), -1, np.int64)
    for k in range(rows.shape[1]):
        owner_label[rows[b[chosen], k] == elements[chosen]] = k
    first = np.full(len(chosen), -1, np.int64)
    keep = np.zeros(len(chosen), bool)
    for corner in CORNERS:
        q = np.where(corner[None, :] == 1, high, low)
        label = labels[b[chosen], q[:, 0], q[:, 1], q[:, 2]]
        first = np.where((first < 0) & (label >= 0), label, first)
        keep |= (label >= 0) & (label == owner_label)
    move = ~keep & (first >= 0)
    result[chosen[move]] = rows[b[chosen[move]], first[move]]
    if void == 'none':
        result[chosen[~keep & (first < 0)]] = -1
    return result


class CutBoundaryTransport:
    """Owner-selected Hex8 map from continuous source indices to world RAS mm.

    Shared mechanical corners use the same displacement. Coincident corners
    on separated sides retain their separate local degrees of freedom.
    """

    def __init__(self, scene, model, data, local, shift, *, background=None):
        self.affine = immutable_array(scene.affine, np.float64)
        self.origin = immutable_array(data['origin'], np.int64)
        self.blocks = immutable_array(data['blocks'], np.int64)
        self.cells_per_element = data['s']
        self.owner_ids = immutable_array(data['cells'], np.int64)
        self.piece_index_base = None
        self._split = None
        if 'pieceKeys' in data:
            # Revision-4 fracture: one element per piece of a block. A cell's owner is the piece
            # holding most of its sub-samples; points are resolved by position (``piece_elements``).
            owner_elements = np.asarray(data['cellElement'], np.int64)
            self.element_ids = immutable_array(self._piece_ids(data), np.int64)
            self._split = split_tables(data)
        else:
            owner_ijk = (data['indices'] - self.origin) // self.cells_per_element
            owner_elements = data['element_index'][tuple(owner_ijk.T)]
            self.element_ids = immutable_array(data['elementIds'], np.int64)
        self.owner_elements = immutable_array(owner_elements, np.int64)
        self.element_low = immutable_array(self.origin + self.cells_per_element * data['element_ijk'] - .5, np.float64)
        phase = data.get('backgroundShiftPhase')
        self.background = background
        if self.background is None and phase is not None:
            self.background = BackgroundShift(scene.shape, phase, self.cells_per_element, shift)
        self.local_corners = immutable_array(local[model.elements], np.float64) if self.background is not None else None
        if shift is not None:
            node_ijk = np.column_stack(np.unravel_index(data['node_ids'], data['node_shape']))
            rest = self.origin + self.cells_per_element * node_ijk - .5
            local = local + _scenario_corner_offsets(shift, rest, scene.shape)
        self.corners = immutable_array(local[model.elements], np.float64)
        self.motion_bound_mm = float(np.linalg.norm(self.corners, axis=-1).max(initial=0.))
        if self.background is not None:
            self.motion_bound_mm = max(self.motion_bound_mm, self.background.motion_bound_mm)

    def _piece_ids(self, data):
        """Integer element ids: the global id of a whole block, -(gid * m^3 + anchor + 1) for a piece."""
        ids, self.piece_index_base = piece_element_ids(data)
        return ids

    def piece_elements(self, elements, t):
        """Piece of a split block that holds each point (see :func:`split_piece_rows`, void='keep')."""
        return split_piece_rows(self._split, elements, t, void='keep')

    def points_ras(self, owners, points_index):
        """Return RAS points and a mask of supported owner/position pairs.

        A caller retains its own fallback for missing owners and for points
        outside an owner's closed element. No extrapolation is applied.
        """
        index = np.asarray(points_index, dtype=float)
        owners = np.asarray(owners, dtype=np.int64)
        if owners.ndim != 1 or index.shape != (len(owners), 3):
            raise ValueError('Expected one owner for each source index point')
        ras = index @ self.affine[:3, :3].T + self.affine[:3, 3]
        supported = np.zeros(len(owners), dtype=bool)
        if not len(self.owner_ids):
            return ras, supported
        rows = np.searchsorted(self.owner_ids, owners).clip(0, len(self.owner_ids) - 1)
        matched = np.flatnonzero(self.owner_ids[rows] == owners)
        elements = self.owner_elements[rows[matched]]
        t = (index[matched] - self.element_low[elements]) / self.cells_per_element
        inside = np.all((t >= 0.) & (t <= 1.), axis=1)
        if self._split is not None:
            elements = self.piece_elements(elements, t)
        accepted = matched[inside]
        ras[accepted] += np.einsum('nc,ncd->nd', _corner_weights(t[inside]), self.corners[elements[inside]])
        supported[accepted] = True
        return ras, supported


def cut_transport(engine):
    """Current committed owner map, including topology edits since the last tick."""
    from .surgical_brain_shift import active_map

    if not cut_transport_enabled(engine):
        return None
    state = engine.state[FIELD]
    model, data = _model(engine)
    shift = active_map(engine)
    history = state['history']  # The solver replaces the complete mapping after each tick.
    cached = engine.__dict__.get('_cut_boundary_transport')
    if cached is not None and cached[0] is model and cached[1] is history and cached[2] is shift:
        return cached[3]
    offsets, _ = _history(state, model, data)
    result = CutBoundaryTransport(engine.scene, model, data, offsets.reshape(-1, 3), shift,
                                  background=background_shift(engine, shift))
    engine._cut_boundary_transport = model, history, shift, result
    return result


def cut_boundary_transport_view(engine):
    """Replay-derived transport coefficients, shared with cut-boundary contact."""
    map_ = cut_transport(engine)
    if map_ is None:
        return None
    ids, extra = map_.element_ids, {}
    if map_.background is not None:
        # Persistent mechanics keys are scene-global. The packet indexes the current box, even after recentering.
        ijk = ((map_.element_low + .5 - map_.origin) / map_.cells_per_element).astype(np.int64)
        ids = np.ravel_multi_index(ijk.T, tuple(map_.blocks))
        extra['backgroundShift'] = _wall_background_view(engine, map_.background)
        if map_._split is not None:
            _, labels, rows = map_._split
            base = map_.piece_index_base
            split = map_.element_ids < 0
            ids[split] = -(ids[split] * base + (-map_.element_ids[split] - 1) % base + 1)
            extra['splitBlocks'] = [[ids[row[row >= 0]].tolist(), _transport_base64(label, '<i2')]
                                    for row, label in zip(rows, labels, strict=True)]
    return {'schema': CUT_BOUNDARY_SCHEMA, 'sceneId': engine.scene.identity,
            'originIndex': map_.origin.tolist(), 'elementCounts': map_.blocks.tolist(),
            'cellsPerElement': map_.cells_per_element, 'motionBoundMm': map_.motion_bound_mm,
            # Fracture revision 1 only: split pieces carry ids -(gid * base + anchor + 1).
            **({'pieceIndexBase': map_.piece_index_base} if map_.piece_index_base is not None else {}),
            **extra,
            'owners': np.column_stack((map_.owner_ids, ids[map_.owner_elements])).tolist(),
            'elements': [[int(key), offsets.ravel().tolist()]
                         for key, offsets in zip(ids, map_.corners, strict=True)]}


def _transport_base64(values, dtype):
    return base64.b64encode(np.asarray(values, dtype=dtype).tobytes()).decode('ascii')


def _wall_background_view(engine, background):
    """Nonzero scene-fixed Hex8 nodes needed by the wall and its raster collar, in RAS mm."""
    from . import surgical_label_boundary as label_boundary
    from . import surgical_removal_field as removal

    phase, stride, shape = np.asarray(background.phase), background.stride, np.asarray(background.shape)
    field = removal.state(engine)
    header = {'revision': BACKGROUND_SHIFT_REVISION, 'phaseIndex': phase.tolist(),
              'subSamplesPerAxis': field['declaration']['subSamplesPerAxis']}
    if background.shift is None:
        return {**header, 'nodesLE': ''}
    boxes = []

    def add_box(cells, padding):
        if len(cells):
            ijk = np.column_stack(np.unravel_index(cells, shape))
            boxes.append((tuple(np.maximum(ijk.min(axis=0) - padding, 0)),
                          tuple(np.minimum(ijk.max(axis=0) + padding, shape - 1))))

    edits = [*map(int, field['cells']), *field['emptied'], *engine.state['removed']]
    # Band rows, the one-cell vacant skin, and the renderer's shell around the rows.
    padding = np.ceil(field['declaration']['bandMm'] / engine.scene.spacing).astype(int) + 2
    add_box(edits, padding)
    if label_boundary.declaration(engine) is not None:
        # Any exposure body may supply label-wall rows. Its source extent is scene-fixed.
        from .surgical_exposure_geometry import PROPERTY
        for body in engine.scene.properties.get(PROPERTY, {}).get('bodies', {}).values():
            add_box(body['cells'], 2)

    key = tuple(boxes)
    cached = getattr(engine, '_wall_background_view', None)
    if cached is not None and cached[0] is background and cached[1] == key:
        return cached[2]

    # Number nodes from the first coarse node at or below the scene's closed low face.
    origin = phase - np.where(phase > 0, stride, 0)
    counts = (shape - origin + stride - 1) // stride + 1
    nodes = []
    for low, high in boxes:
        first = (np.asarray(low) - origin) // stride
        last = (np.asarray(high) + 1 - origin + stride - 1) // stride
        grid = np.meshgrid(*(np.arange(a, b + 1) for a, b in zip(first, last, strict=True)), indexing='ij')
        nodes.append(np.ravel_multi_index(tuple(grid), counts).ravel())
    rows = []
    if nodes:
        ids = np.unique(np.concatenate(nodes))
        dtype = np.dtype([('id', '<u4'), ('ras', '<f8', (3,))])
        for start in range(0, len(ids), 8192):
            batch = ids[start:start + 8192]
            ijk = np.column_stack(np.unravel_index(batch, counts))
            vectors = _scenario_corner_offsets(background.shift, origin + stride * ijk - .5, background.shape)
            moving = np.any(vectors != 0., axis=1)
            record = np.empty(int(moving.sum()), dtype)
            record['id'], record['ras'] = batch[moving], vectors[moving]
            rows.append(record.tobytes())
    packet = {**header, 'nodesLE': base64.b64encode(b''.join(rows)).decode('ascii')}
    engine._wall_background_view = background, key, packet
    return packet


def _solve(engine, model, data, u, z, dt, *, passive_pairs=()):
    from . import surgical_position as position

    mapping = data['interpolation']
    weights = data['volumes']
    force = position.gravity_forces_n(engine, data['cells']) * weights[:, None]
    springs = np.zeros(len(data['cells']))
    for hold in engine.state['holds'].values():
        if 'target' not in hold:
            continue
        stiffness, targets = hold_targets(engine, hold)
        rows = [data['rows'][c] for c in hold['cells']]
        springs[rows] += stiffness
        force[rows] += stiffness[:, None] * targets
    load = (mapping.T @ force).ravel()
    if not passive_pairs and not np.any(load) and not np.any(u) and not np.any(z):
        return u, z, {'iterations': 0, 'residual': 0.}
    cached = engine.__dict__.get('_tissue_v3_solver')
    key = springs.tobytes()
    if cached is not None and cached[0] is model and cached[1] == key:
        solver = cached[2]
    else:
        contact = mapping.T @ mapping.multiply(springs[:, None])
        matrix = sparse.diags(data['foundation'], format='csr') + sparse.kron(contact, np.eye(3), format='csr')
        solver = Solver(model, matrix, tol=1e-8, max_iter=120)
        engine._tissue_v3_solver = model, key, solver
    # A cloned engine can reuse the same pure factor, including during rollback.
    with solver._lock:
        try:
            solved, history, info = step(model, solver, u, z, load, dt, passive_pairs=passive_pairs)
        except (RuntimeError, np.linalg.LinAlgError) as error:
            raise ValueError('TISSUE_MECHANICS_SOLVE_DID_NOT_CONVERGE') from error
    if (not np.isfinite(solved).all() or not np.isfinite(history).all()
            or not math.isfinite(info['residual']) or info['residual'] > solver.tol):
        raise ValueError('TISSUE_MECHANICS_SOLVE_DID_NOT_CONVERGE')
    return solved, history, info


def _crosses_obstacle(engine, data, old, new):
    from . import surgical_brain_shift as shift
    from .surgical_occupancy import values_many

    base = data['indices']
    inverse = engine.scene.inverse[:3, :3].T
    scenario = shift.active_map(engine)
    if scenario is not None:
        base = base + scenario.displacement_vox(data['cells'])
    start = np.rint(base + old @ inverse).astype(np.int64)
    shape = engine.scene.shape
    for alpha in (.25, .5, .75, 1.):
        end = np.rint(base + (old + alpha * (new - old)) @ inverse).astype(np.int64)
        moved = end[np.any(end != start, axis=1)]
        if not len(moved):
            continue
        if np.any(moved < 0) or np.any(moved >= shape):
            return True
        locations = np.ravel_multi_index(moved.T, shape)
        owners = values_many(engine.occupancy(), locations)
        if any(engine.by_label[int(engine.scene.labels.flat[int(c) - 1])]['material'] in _BARRIERS
               for c in owners if c):
            return True
    return False


_ADMISSIBLE_DET = np.linalg.det
_ADMISSIBLE_SVD = np.linalg.svd
_CERTIFICATE_ROUNDING = 64. * np.finfo(float).eps
_CERTIFICATE_GUARD_MARGIN = 1e-8


def _certifies_local_strain(defect, lo, hi, strain):
    """Prove all volume and strain checks for a batch close to identity."""
    if (defect.dtype != np.float64
            or any(type(value) is not float or not math.isfinite(value) for value in (lo, hi, strain))):
        return False
    with np.errstate(over='ignore', invalid='ignore', under='ignore'):
        norm_squared = np.einsum('...ij,...ij->...', defect, defect).max(initial=0.)
    if not 0. <= norm_squared < .25 ** 2:
        return False
    # The Frobenius norm bounds the spectral norm. Allow for the sum of
    # squares, its square root and the rounded diagonal of I + defect.
    radius = math.sqrt(norm_squared) * (1. + _CERTIFICATE_ROUNDING) + _CERTIFICATE_ROUNDING
    # For radius < 1, I + defect connects to I without crossing a singular
    # matrix. Its positive determinant is the product of its singular values.
    # Leave a margin to every original comparison for rounding in det and SVD.
    margin = _CERTIFICATE_GUARD_MARGIN
    return (radius + margin < strain and lo + margin < (1. - radius) ** 3
            and (1. + radius) ** 3 < hi - margin)


def _admissible(engine, state, model, data, old, proposed):
    law = state['material']
    nodes = proposed.reshape(-1, 3)
    if np.linalg.norm(nodes, axis=1).max(initial=0.) > law['maximumDisplacementMm']:
        return False
    defect = np.einsum('eai,gaj->egij', nodes[model.elements], model.ref['gauss'])
    lo, hi = law['volumeRatioBounds']
    if (type(law) is not dict or reference_paths.use_reference('hex-admissible-strain')
            or np.linalg.det is not _ADMISSIBLE_DET or np.linalg.svd is not _ADMISSIBLE_SVD
            or not _certifies_local_strain(defect, lo, hi, law.get('maximumCorotatedStrain'))):
        gradient = np.eye(3) + defect
        determinant = np.linalg.det(gradient)
        if np.any((determinant < lo) | (determinant > hi)):
            return False
        if np.any(np.abs(np.linalg.svd(gradient, compute_uv=False) - 1.) > law['maximumCorotatedStrain']):
            return False
    mapping = data['interpolation']
    return not _crosses_obstacle(engine, data, mapping @ old.reshape(-1, 3), mapping @ nodes)


def tick(engine, dt, *, active_hand=None):
    """Solve and publish one world period using only committed engine state."""
    from . import surgical_suction_traction as suction

    if _revision4(engine):
        from . import surgical_tissue_mechanics_v4 as revision4
        return revision4.tick(engine, dt, active_hand=active_hand)

    state = engine.state[FIELD]
    model, data = _model(engine)
    rows = data['rows']
    for hand, hold in list(engine.state['holds'].items()):
        if 'target' in hold:
            hold['cells'] = [c for c in hold['cells'] if c in rows]
            if not hold['cells'] and hand not in engine.state.get(suction.PROPERTY, {}).get('holds', {}):
                del engine.state['holds'][hand]
    old, z = _history(state, model, data)
    passive_pairs = ()
    if 'passiveContactRevision' in state['declaration']:
        from . import surgical_passive_contact as passive
        passive_pairs = passive.constraints(engine, model, data, active_hand)
    proposed, memory, info = _solve(engine, model, data, old, z, dt, passive_pairs=passive_pairs)
    fraction = 1.
    if np.any(proposed != old) and not _admissible(engine, state, model, data, old, proposed):
        for fraction in (.5, .25, .125, .0625, 0.):
            u = old + fraction * (proposed - old)
            if not fraction or _admissible(engine, state, model, data, old, u):
                break
        proposed = u
        gamma = model.tau / (model.tau + dt)
        memory = gamma * z + (1. - gamma) * model.corotated(u, model.rotations(old))
    corner_offsets = proposed.reshape(-1, 3)[model.elements]
    source_displacement = data['interpolation'] @ proposed.reshape(-1, 3)
    if reference_paths.use_reference('hex-sparse-publication'):
        state['history'] = {key: [offsets.tolist(), saved.tolist()] for key, offsets, saved in
                            zip(data['elementIds'], corner_offsets, memory, strict=True) if np.any(offsets) or np.any(saved)}
        engine.state['deformation'] = {str(c): delta.tolist() for c, delta in
                                       zip(data['cells'], source_displacement, strict=True) if np.any(delta)}
    else:
        history_rows = np.flatnonzero(corner_offsets.any(axis=(1, 2)) | memory.any(axis=(1, 2)))
        state['history'] = {data['elementIds'][i]: [corner_offsets[i].tolist(), memory[i].tolist()] for i in history_rows}
        moved_rows = np.flatnonzero(source_displacement.any(axis=1))
        engine.state['deformation'] = {str(data['cells'][i]): source_displacement[i].tolist() for i in moved_rows}
    rotations = model.rotations(proposed)
    elastic_energy = model.energy(proposed, rotations, model.mu, model.kappa)
    elastic_memory = (model.corotated(proposed, rotations) - memory).reshape(-1, 24)
    elastic_energy += .5 * float(np.sum(model.mu1[:, None] * elastic_memory * (elastic_memory @ model.ref['k_dev'])))
    neighbor_ratio = max(float(np.linalg.norm(source_displacement[a] - source_displacement[b], axis=1).max(initial=0.)
                               / spacing) for (a, b), spacing in zip(data['sourceBonds'], engine.scene.spacing, strict=True))
    state['lastTick'] = {'sourceCells': len(rows), 'retainedElements': len(model.elements),
                         'supportedNodes': int(model.fixed[:, 0].sum()), 'iterations': info['iterations'],
                         'relativeResidual': info['residual'], 'acceptedIncrementFraction': fraction,
                         'retainedVolumeMm3': float(data['volumes'].sum() * engine.scene.voxel_mm3),
                         'elasticEnergyNmm': elastic_energy, 'maxNeighborDisplacementRatio': neighbor_ratio}
    if 'passiveReactions' in info:
        reaction = info['passiveReactions']
        if reaction is None or fraction < 1. and reaction:
            state['lastTick']['passiveContactStatus'] = 'tangent-unresolved' if reaction is None else 'increment-limited'
        elif reaction:
            state['lastTick']['passiveContactReactions'] = reaction
