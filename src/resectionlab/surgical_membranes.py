"""Tensioned membranes for dura and arachnoid (``membraneRevision`` 1).

Core numerics (no engine dependency; analytic controls in
``tests/test_surgical_membranes.py``):

* Element: constant-strain triangle in 3-D. The deformation gradient ``F``
  (3 x 2) maps the element's stress-free 2-D frame to the current positions.
  Green-Lagrange strain ``E = (F^T F - I)/2`` is rotation invariant.
* Material: St Venant-Kirchhoff in plane stress, energy per stress-free area
  ``t [mu tr(E^2) + lam/2 tr(E)^2]`` with ``lam = 2 mu nu / (1 - nu)``.
* In-situ tension: each element's stress-free frame is the in-situ frame
  divided by an in-situ pre-stretch (isotropic or per element), so the
  in-situ state carries membrane tension and an opening releases it.
* Bending: an optional small hinge term ``k_b/2 (phi - phi0)^2`` per interior
  edge (dihedral angle ``phi``), stabilising a slack membrane.
* Unilateral contact: frictionless penalty against a plane or a set of
  points with normals (``gap = (x - p).n``; only ``gap < 0`` pushes).
* Ties: central zero-rest-length penalty springs to host points (the same
  form as the vessel ties), for arachnoid trabeculae.
* Opening: deleting elements along a cut removes their energy and frees
  the new edges; ``release`` reports the released elastic energy.

Solve: Newton with energy line search (``solve_static``); through the Hex8
seam, one lagged linearisation per world tick (``linearise``).
"""
from __future__ import annotations

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve

from . import reference_paths

FIELD = 'membranesV1'
REVISION = 1
SCHEMA = 'resectionlab.membranes.v1'

MATERIAL = {
    'dura': {
        'youngModulusMPa': 68.1, 'tensileStrengthMPa': 7.3, 'strainAtMaximumForce': .144,
        'thicknessMm': .5, 'poissonRatio': .45, 'inSituPrestretch': 1.01, 'hingeNmmPerRad': 1e-3,
        'provenance': {
            'youngModulusMPa': 'sourced: pooled native cranial dura 68.1 MPa, ultimate tensile strength 7.3 MPa, '
                               'strain at maximum force 14.4 % (Zwirner et al. 2022 systematic review and '
                               'meta-analysis, PMC9132839); fresh temporal dura 70 +/- 44 MPa (Zwirner et al. 2019, '
                               'Sci Rep 9:16655)',
            'thicknessMm': 'assumed-research: adult cranial dura is a few tenths of a millimetre to about 1 mm',
            'poissonRatio': 'assumed-research', 'inSituPrestretch': 'assumed-research: the incised dural edge '
                            'retracts, so the in-situ dura is under some tension; the magnitude is not measured',
            'hingeNmmPerRad': 'assumed-research stabilisation, small against membrane tension'}},
    'arachnoid': {
        'youngModulusMPa': 1., 'thicknessMm': .05, 'poissonRatio': .45, 'inSituPrestretch': 1.01,
        'hingeNmmPerRad': 0., 'trabecularTractionModulusKPa': 12.6, 'subarachnoidGapMm': .3,
        'provenance': {
            'youngModulusMPa': 'assumed-research: no in-plane arachnoid modulus adopted; ovine pia-arachnoid '
                               'tension tests exist (Natividad et al. 2020) but were not used for a value',
            'thicknessMm': 'assumed-research', 'inSituPrestretch': 'assumed-research',
            'trabecularTractionModulusKPa': 'sourced: human in situ pia-arachnoid complex normal traction modulus '
                                            '12.6 +/- 4.8 kPa (Benko et al. 2021, Acta Biomater, PubMed 34020233)',
            'subarachnoidGapMm': 'assumed-research: thickness that converts the traction modulus to a tie '
                                 'stiffness per area (k/A = E_n / gap)'}},
}


def plane_stress_lame(young, nu):
    mu = young / (2. * (1. + nu))
    return mu, 2. * mu * nu / (1. - nu)


class Membrane:
    """CST membrane. ``rest`` (n, 3) in-situ positions (mm), ``triangles`` (e, 3)."""

    def __init__(self, rest, triangles, *, young, nu, thickness, prestretch=1., hinge=0.):
        self.rest = np.ascontiguousarray(rest, float)
        self.n = len(self.rest)
        self.triangles = np.ascontiguousarray(triangles, np.int64)
        e = len(self.triangles)
        self.mu, self.lam = plane_stress_lame(float(young), float(nu))
        self.thickness = float(thickness)
        self.prestretch = np.broadcast_to(np.asarray(prestretch, float), (e,)).copy()
        p = self.rest[self.triangles]
        e1 = p[:, 1] - p[:, 0]
        e2 = p[:, 2] - p[:, 0]
        normal = np.cross(e1, e2)
        area = np.linalg.norm(normal, axis=1) / 2.
        if np.any(area <= 1e-14):
            raise ValueError('MEMBRANE_DEGENERATE_TRIANGLE')
        u = e1 / np.linalg.norm(e1, axis=1)[:, None]
        v = np.cross(normal / (2 * area)[:, None], u)
        dm = np.stack([np.stack([np.einsum('ij,ij->i', e1, u), np.einsum('ij,ij->i', e2, u)], axis=1),
                       np.stack([np.zeros(e), np.einsum('ij,ij->i', e2, v)], axis=1)], axis=1)  # (e, 2, 2)
        dm = dm / self.prestretch[:, None, None]
        self.area0 = np.abs(np.linalg.det(dm)) / 2.  # stress-free area
        self.g = np.linalg.inv(dm)
        self.alive = np.ones(e, bool)
        self.hinge = float(hinge)
        self._hinges()

    def _hinges(self):
        edges = {}
        for t, tri in enumerate(self.triangles):
            if not self.alive[t]:
                continue
            for k in range(3):
                a, b, c = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
                edges.setdefault((min(a, b), max(a, b)), []).append((t, c))
        quads = [(a, b, faces[0][1], faces[1][1]) for (a, b), faces in sorted(edges.items()) if len(faces) == 2]
        self.quads = np.asarray(quads, np.int64).reshape(-1, 4)
        self.phi0 = _dihedral(self.rest, self.quads) if len(self.quads) else np.zeros(0)
        boundary = sorted(edge for edge, faces in edges.items() if len(faces) == 1)
        self.boundary_edges = np.asarray(boundary, np.int64).reshape(-1, 2)

    def open(self, elements):
        """Delete elements (a cut). Returns the stored elastic energy they carried at ``x`` = rest."""
        elements = np.unique(np.asarray(elements, np.int64))
        self.alive[elements] = False
        phi = None
        if len(self.quads):
            # Keep the rest angle of surviving hinges.
            old = {tuple(q[:2]): angle for q, angle in zip(self.quads.tolist(), self.phi0)}
            self._hinges()
            phi = np.array([old.get(tuple(q[:2]), 0.) for q in self.quads.tolist()])
            self.phi0 = phi
        else:
            self._hinges()

    # elements ------------------------------------------------------------------
    def deformation(self, x):
        p = x[self.triangles]
        ds = np.stack([p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]], axis=2)  # (e, 3, 2)
        return ds @ self.g

    def strain(self, x):
        f = self.deformation(x)
        return .5 * (np.einsum('eki,ekj->eij', f, f) - np.eye(2))

    def stress(self, e):
        """Second Piola-Kirchhoff stress (e, 2, 2), N/mm^2."""
        tr = e[:, 0, 0] + e[:, 1, 1]
        return 2. * self.mu * e + self.lam * tr[:, None, None] * np.eye(2)

    def element_energy(self, x):
        e = self.strain(x)
        tr = e[:, 0, 0] + e[:, 1, 1]
        w = self.mu * np.einsum('eij,eij->e', e, e) + .5 * self.lam * tr ** 2
        return self.thickness * self.area0 * w * self.alive

    def tension(self, x):
        """In-plane membrane force per current length, mean of the principal values (N/mm)."""
        f = self.deformation(x)
        s = self.stress(self.strain(x))
        j = np.linalg.norm(np.cross(f[:, :, 0], f[:, :, 1]), axis=1)
        sigma = np.einsum('eia,eab,ejb->eij', f, s, f) / j[:, None, None]
        return self.thickness * j * np.trace(sigma, axis1=1, axis2=2) / 2.

    def _first_order(self, x):
        alive = self.alive
        f = self.deformation(x)
        e = .5 * (np.einsum('eki,ekj->eij', f, f) - np.eye(2))
        s = self.stress(e)
        scale = (self.thickness * self.area0 * alive)[:, None, None]
        tr = e[:, 0, 0] + e[:, 1, 1]
        energy = float(np.sum(scale[:, 0, 0] * (self.mu * np.einsum('eij,eij->e', e, e) + .5 * self.lam * tr ** 2)))
        h = scale * (f @ s @ self.g.transpose(0, 2, 1))  # dW/dDs (e, 3, 2)
        grad = np.zeros_like(x)
        np.add.at(grad, self.triangles[:, 1], h[:, :, 0])
        np.add.at(grad, self.triangles[:, 2], h[:, :, 1])
        np.add.at(grad, self.triangles[:, 0], -h[:, :, 0] - h[:, :, 1])
        return f, s, scale, energy, grad

    def gradient(self, x):
        """The internal force of :meth:`internal` (the same operations), without the tangent."""
        _, _, _, _, grad = self._first_order(x)
        if self.hinge and len(self.quads):
            grad += _hinge_terms(x, self.quads, self.phi0, self.hinge)[1]
        return grad

    def internal(self, x):
        f, s, scale, energy, grad = self._first_order(x)
        # Exact element Hessian over Ds by its 6 directional derivatives.
        k6 = np.empty((len(f), 6, 6))
        for col in range(6):
            dds = np.zeros((3, 2)); dds[col % 3, col // 3] = 1.
            df = dds @ self.g                                                     # (e, 3, 2)
            de = .5 * (np.einsum('eki,ekj->eij', df, f) + np.einsum('eki,ekj->eij', f, df))
            ds_ = self.stress(de)
            dp = df @ s + f @ ds_
            dh = scale * (dp @ self.g.transpose(0, 2, 1))
            k6[:, :, col] = dh.transpose(0, 2, 1).reshape(-1, 6)
        t = np.array([[-1., -1.], [1., 0.], [0., 1.]])                            # node <- Ds columns
        k9 = np.einsum('ac,ecidj,bd->eaibj', t, k6.reshape(-1, 2, 3, 2, 3), t).reshape(-1, 9, 9)
        if self.hinge and len(self.quads):
            eb, gb, kb = _hinge_terms(x, self.quads, self.phi0, self.hinge)
            energy += eb
            grad += gb
        else:
            kb = None
        return energy, grad, k9, kb

    def tangent(self, k9, kb, projected=False):
        n = self.n
        if projected:
            k9 = _positive(k9)
        dofs = (3 * self.triangles[:, :, None] + np.arange(3)).reshape(-1, 9)
        rows = [np.repeat(dofs, 9, axis=1).ravel()]
        cols = [np.tile(dofs, (1, 9)).ravel()]
        vals = [k9.ravel()]
        if kb is not None:
            qd = (3 * self.quads[:, :, None] + np.arange(3)).reshape(-1, 12)
            rows.append(np.repeat(qd, 12, axis=1).ravel()); cols.append(np.tile(qd, (1, 12)).ravel())
            vals.append(kb.ravel())
        return sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                                 shape=(3 * n, 3 * n)).tocsr()


def _positive(blocks):
    if not len(blocks):
        return blocks
    values, vectors = np.linalg.eigh(.5 * (blocks + blocks.transpose(0, 2, 1)))
    return np.einsum('hij,hj,hkj->hik', vectors, np.maximum(values, 0.), vectors)


def _dihedral(x, quads):
    """Signed dihedral angle across edge (a, b) between triangles (a, b, c) and (b, a, d)."""
    a, b, c, d = (x[quads[:, k]] for k in range(4))
    edge = b - a
    n1 = np.cross(edge, c - a)
    n2 = np.cross(d - a, edge)
    unit = edge / np.linalg.norm(edge, axis=1)[:, None]
    return np.arctan2(np.einsum('ij,ij->i', np.cross(n1, n2), unit), np.einsum('ij,ij->i', n1, n2))


def _hinge_terms(x, quads, phi0, k):
    """Energy, gradient and Gauss-Newton tangent of k/2 (phi - phi0)^2 (gradient by central differences)."""
    phi = _dihedral(x, quads)
    energy = float(np.sum(.5 * k * (phi - phi0) ** 2))
    step = 1e-7
    g = np.empty((len(quads), 12))
    for j in range(12):
        node, axis = divmod(j, 3)
        plus = x[quads[:, node]].copy(); plus[:, axis] += step
        minus = x[quads[:, node]].copy(); minus[:, axis] -= step
        points = [x[quads[:, q]] for q in range(4)]
        points[node] = plus
        p_plus = _dihedral_points(*points)
        points[node] = minus
        p_minus = _dihedral_points(*points)
        g[:, j] = (p_plus - p_minus) / (2 * step)
    coefficient = k * (phi - phi0)
    grad = np.zeros_like(x)
    for node in range(4):
        np.add.at(grad, quads[:, node], coefficient[:, None] * g[:, 3 * node:3 * node + 3])
    return energy, grad, k * np.einsum('hi,hj->hij', g, g)


def _dihedral_points(a, b, c, d):
    edge = b - a
    n1 = np.cross(edge, c - a)
    n2 = np.cross(d - a, edge)
    unit = edge / np.linalg.norm(edge, axis=1)[:, None]
    return np.arctan2(np.einsum('ij,ij->i', np.cross(n1, n2), unit), np.einsum('ij,ij->i', n1, n2))


class Contact:
    """Frictionless unilateral penalty contact of membrane nodes against oriented points."""

    def __init__(self, nodes, points, normals, stiffness):
        self.nodes = np.asarray(nodes, np.int64)
        self.points = np.asarray(points, float)
        self.normals = np.asarray(normals, float) / np.linalg.norm(normals, axis=1)[:, None]
        self.stiffness = np.broadcast_to(np.asarray(stiffness, float), (len(self.nodes),)).copy()

    def terms(self, x):
        gap = np.einsum('ij,ij->i', x[self.nodes] - self.points, self.normals)
        active = gap < 0.
        k = self.stiffness * active
        energy = float(np.sum(.5 * k * gap ** 2))
        grad = np.zeros_like(x)
        np.add.at(grad, self.nodes, (k * gap)[:, None] * self.normals)
        blocks = k[:, None, None] * np.einsum('ni,nj->nij', self.normals, self.normals)
        return energy, grad, blocks, gap

    def tangent(self, blocks, n):
        dofs = (3 * self.nodes[:, None] + np.arange(3))
        return sparse.coo_matrix((blocks.ravel(), (np.repeat(dofs, 3, axis=1).ravel(), np.tile(dofs, (1, 3)).ravel())),
                                 shape=(3 * n, 3 * n)).tocsr()


def solve_static(membrane, *, fixed=None, prescribed=None, load=None, contact=None, ties=None, x0=None,
                 tol=1e-9, max_iter=80):
    """Equilibrium positions (n, 3) of the membrane; ``fixed`` (n,) or (n, 3) held at ``prescribed`` positions.

    ``ties`` = (nodes, target points (k, 3), stiffness (k,)): central zero-rest-length springs to
    prescribed host points (a kinematic host; the Hex8 seam assembles the reciprocal form).
    Nodes of no surviving element are held where they are.
    """
    n = membrane.n
    fixed_mask = np.zeros((n, 3), bool)
    if fixed is not None:
        fixed = np.asarray(fixed, bool)
        fixed_mask = np.repeat(fixed[:, None], 3, axis=1) if fixed.ndim == 1 else fixed.copy()
    used = np.zeros(n, bool)
    used[membrane.triangles[membrane.alive].ravel()] = True
    fixed_mask[~used] = True
    if ties is not None:
        tie_nodes, tie_targets, tie_k = (np.asarray(ties[0], np.int64), np.asarray(ties[1], float),
                                         np.asarray(ties[2], float))
        tie_dofs = (3 * tie_nodes[:, None] + np.arange(3)).ravel()
        tie_matrix = sparse.coo_matrix((np.repeat(tie_k, 3), (tie_dofs, tie_dofs)), shape=(3 * n, 3 * n)).tocsr()
    free = ~fixed_mask.ravel()
    x = membrane.rest.copy() if x0 is None else np.asarray(x0, float).copy()
    if prescribed is not None:
        x[fixed_mask] = np.asarray(prescribed, float)[fixed_mask]
    f = np.zeros(3 * n) if load is None else np.asarray(load, float).ravel()

    def evaluate(x):
        energy, grad, k9, kb = membrane.internal(x)
        energy -= float(f @ x.ravel())
        grad = grad.ravel() - f
        kc = None
        if ties is not None:
            gap = x[tie_nodes] - tie_targets
            energy += float(np.sum(.5 * tie_k * np.einsum('ij,ij->i', gap, gap)))
            tie_grad = np.zeros_like(x)
            np.add.at(tie_grad, tie_nodes, tie_k[:, None] * gap)
            grad = grad + tie_grad.ravel()
        if contact is not None:
            ec, gc, kc, _ = contact.terms(x)
            energy += ec
            grad = grad + gc.ravel()
        return energy, grad, k9, kb, kc

    energy, grad, k9, kb, kc = evaluate(x)
    scale = max(1e-6, float(np.linalg.norm(f)), float(np.abs(grad).max()))
    res = float(np.linalg.norm(grad[free]))
    it = 0
    while res > tol * scale and it < max_iter:
        for projected in (False, True):
            k = membrane.tangent(k9, kb, projected)
            if kc is not None:
                k = k + contact.tangent(kc, n)
            if ties is not None:
                k = k + tie_matrix
            a = k[free][:, free].tocsc()
            step = np.zeros(3 * n)
            with np.errstate(all='ignore'):
                step[free] = -spsolve(a, grad[free])
            if np.isfinite(step).all() and float(grad @ step) < 0:
                break
        alpha = 1.
        for _ in range(40):
            trial = x + alpha * step.reshape(-1, 3)
            values = evaluate(trial)
            # Energy descent, or (near the roundoff floor of the energy) a halved residual.
            if (values[0] <= energy + 1e-4 * alpha * float(grad @ step) or alpha < 1e-8
                    or np.linalg.norm(values[1][free]) < .5 * res):
                break
            alpha *= .5
        x = trial
        energy, grad, k9, kb, kc = values
        it += 1
        res = float(np.linalg.norm(grad[free]))
    if not np.isfinite(x).all() or res > tol * scale:
        raise ValueError('MEMBRANE_SOLVE_DID_NOT_CONVERGE')
    out = {'x': x, 'iterations': it, 'residual': res, 'energy': float(membrane.element_energy(x).sum()),
           'reactions': grad.reshape(-1, 3)}
    if ties is not None:
        out['tieForces'] = tie_k[:, None] * (tie_targets - x[tie_nodes])
    return out


def linearise(membrane, x):
    """Seam form at the lagged positions ``x``: (PSD tangent 3n x 3n, internal force 3n)."""
    _, grad, k9, kb = membrane.internal(np.asarray(x, float))
    return membrane.tangent(k9, kb, projected=True), grad.ravel()



# --------------------------------------------------------------------------- engine coupling: arachnoid
#
# The physical arachnoid record (``membranes`` configure field, revision 1):
# the registered source pial triangles within ``radiusMm`` of a centre, as a
# thin tensioned sheet whose every interior node is tied by a trabecular
# penalty tie to the host continuum 0.5 mm beneath it (the pia is bonded to
# the cortex; the ties span the subarachnoid space). Nodes on the patch rim are
# held (the sheet continues beyond). The display surface of
# ``surgical_source_surfaces._arachnoid`` stays the visual; this record carries
# the mechanics and the opening state. Opening (``cut``) deletes the triangles
# a cut path crosses, together with the ties of nodes left without a triangle,
# and releases tension. Dura is not coupled here yet (see the limits in
# docs/surgical-physics-v2.md).

TIE_DEPTH_MM = .5
REGULARISATION_N_PER_MM = 1e-6
TANGENT_REFRESH_MM = .05
# The seam hands this provider its tie report as arrays (surgical_mechanics_coupling.commit).
MECHANICS_REPORT_ARRAYS = True


def default_declaration(center_ras_mm, radius_mm=4.):
    return {'revision': REVISION, 'arachnoid': {'centerRasMm': [float(v) for v in center_ras_mm],
                                                'radiusMm': float(radius_mm)}}


def configure(engine, payload):
    """Engine declaration of ``membraneRevision`` 1 (the ``membranes`` configure field)."""
    from . import surgical_tissue_mechanics_v4 as hex4
    from . import surgical_mechanics_coupling as seam
    from . import surgical_pial_boundary as pial

    if FIELD in engine.state:
        raise ValueError('MEMBRANES_ALREADY_CONFIGURED')
    if not hex4.enabled(engine):
        raise ValueError('MEMBRANES_REQUIRE_TISSUE_MECHANICS_REVISION_4')
    if pial.PROPERTY not in engine.scene.properties:
        raise ValueError('MEMBRANES_REQUIRE_SOURCE_PIAL_BOUNDARY')
    arachnoid = payload.get('arachnoid') if type(payload) is dict else None
    if (type(payload) is not dict or set(payload) != {'revision', 'arachnoid'} or payload['revision'] != REVISION
            or type(arachnoid) is not dict or set(arachnoid) != {'centerRasMm', 'radiusMm'}
            or type(arachnoid['centerRasMm']) is not list or len(arachnoid['centerRasMm']) != 3
            or any(type(v) not in (int, float) or not np.isfinite(v) for v in arachnoid['centerRasMm'])
            or type(arachnoid['radiusMm']) not in (int, float) or not 1. <= arachnoid['radiusMm'] <= 10.):
        raise ValueError('INVALID_MEMBRANES_DECLARATION')
    engine.state[FIELD] = {'schema': SCHEMA, 'declaration': {'revision': REVISION, 'arachnoid': {
        'centerRasMm': [float(v) for v in arachnoid['centerRasMm']], 'radiusMm': float(arachnoid['radiusMm'])}},
        'arachnoid': {'displacement': None, 'tangentAtMm': None, 'openedTriangles': [], 'lastTick': None}}
    geometry = _arachnoid_geometry(engine)
    if len(geometry.membrane.triangles) < 4:
        del engine.state[FIELD]
        raise ValueError('MEMBRANES_NO_PIAL_SURFACE_AT_CENTRE')
    engine.state[FIELD]['arachnoid']['displacement'] = [[0., 0., 0.]] * geometry.membrane.n
    seam.declare(engine, FIELD, __name__)
    return {'kind': 'membranes_enabled', 'revision': REVISION,
            'arachnoid': {'nodes': geometry.membrane.n, 'triangles': len(geometry.membrane.triangles),
                          'heldNodes': int(geometry.held.sum())}}


class _ArachnoidGeometry:
    def __init__(self, engine, declaration):
        arrays = engine.scene._source_pial_arrays
        positions = np.asarray(arrays[0], float)
        triangles = np.asarray(arrays[1], np.int64)
        centre = np.asarray(declaration['centerRasMm'], float)
        radius = declaration['radiusMm']
        near = np.linalg.norm(positions - centre, axis=1) <= radius
        keep = near[triangles].all(axis=1)
        used = np.unique(triangles[keep])
        index = np.full(len(positions), -1, np.int64)
        index[used] = np.arange(len(used))
        self.rest = positions[used]
        tris = index[triangles[keep]]
        m = MATERIAL['arachnoid']
        self.membrane = Membrane(self.rest, tris, young=m['youngModulusMPa'], nu=m['poissonRatio'],
                                 thickness=m['thicknessMm'], prestretch=m['inSituPrestretch'])
        self.support = self.membrane.internal(self.rest)[1]
        normals = np.zeros_like(self.rest)
        p = self.rest[tris]
        face = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        area = np.zeros(len(self.rest))
        for k in range(3):
            np.add.at(normals, tris[:, k], face)
            np.add.at(area, tris[:, k], np.linalg.norm(face, axis=1) / 6.)
        self.normals = normals / np.maximum(np.linalg.norm(normals, axis=1), 1e-12)[:, None]
        self.area = area
        self.held = np.zeros(len(self.rest), bool)
        self.held[np.unique(self.membrane.boundary_edges)] = True
        per_area = m['trabecularTractionModulusKPa'] * 1e-3 / m['subarachnoidGapMm']
        self.tie_stiffness = per_area * area
        # Resident per-tick results, each keyed on the exact bytes of what it reads (see mechanics_block).
        self.resident = {}


def _arachnoid_geometry(engine):
    state = engine.state[FIELD]
    key = (id(engine.scene), repr(state['declaration']))
    cached = engine.__dict__.get('_membrane_geometry')
    if cached is not None and cached[0] == key:
        geometry = cached[1]
    else:
        geometry = _ArachnoidGeometry(engine, state['declaration']['arachnoid'])
        engine._membrane_geometry = key, geometry
    opened = state['arachnoid']['openedTriangles']
    geometry.membrane.alive[:] = True
    if opened:
        geometry.membrane.alive[np.asarray(opened, np.int64)] = False
    return geometry


def _tie_points(geometry, membrane_normals_sign=1.):
    """Host points: the pia beneath each node, ``TIE_DEPTH_MM`` against the outward surface normal."""
    return geometry.rest - TIE_DEPTH_MM * geometry.normals * membrane_normals_sign


def _outward_sign(engine, geometry):
    """+1 if the stored triangle normals point out of the brain (away from host tissue)."""
    probe = geometry.rest + TIE_DEPTH_MM * geometry.normals
    index = np.rint(probe @ engine.scene.inverse[:3, :3].T + engine.scene.inverse[:3, 3]).astype(np.int64)
    index = np.clip(index, 0, np.asarray(engine.scene.shape) - 1)
    labels = engine.scene.labels[tuple(index.T)]
    soft = np.isin(labels, [label for label, r in engine.by_label.items() if r['material'] in ('soft_tissue', 'tumor')])
    return -1. if soft.mean() > .5 else 1.


def mechanics_block(engine, host):
    """The arachnoid's seam block: lagged tangent, internal force, in-situ support and trabecular ties.

    Each tick reuses what its exact inputs leave unchanged: the projected tangent (keyed on the open
    triangles and the bytes of ``tangentAtMm``), the internal force (open triangles and displacement),
    the in-situ support (open triangles), the outward side (scene and soft labels) and the located
    ties (the host patch key). ``RESECTIONLAB_REFERENCE_PATHS=membrane-block`` recomputes everything.
    """
    if reference_paths.use_reference('membrane-block'):
        return _mechanics_block_reference(engine, host)
    from . import surgical_mechanics_coupling as seam

    state = engine.state[FIELD]['arachnoid']
    geometry = _arachnoid_geometry(engine)
    membrane = geometry.membrane
    resident = geometry.resident
    alive = membrane.alive.tobytes()
    d = np.asarray(state['displacement'], float)
    at = d if state['tangentAtMm'] is None else np.asarray(state['tangentAtMm'], float)
    d_key, at_key = d.tobytes(), at.tobytes()
    tangent = resident.get('tangent')
    if tangent is None or tangent[0] != (alive, at_key):
        _, grad_at, k9, kb = membrane.internal(membrane.rest + at)
        k_at = membrane.tangent(k9, kb, projected=True)
        k_reg = (k_at + REGULARISATION_N_PER_MM * sparse.identity(3 * membrane.n, format='csr')).tocsr()
        tangent = resident['tangent'] = (alive, at_key), k_at, k_reg, grad_at.ravel()
    _, k_at, k_reg, grad_at = tangent
    if d_key == at_key:
        f_int = grad_at
    else:
        force = resident.get('force')
        if force is None or force[0] != (alive, d_key):
            force = resident['force'] = (alive, d_key), membrane.gradient(membrane.rest + d).ravel()
        f_int = force[1]
    sheet = resident.get('sheet')
    if sheet is None or sheet[0] != alive:
        used = np.zeros(membrane.n, bool)
        used[membrane.triangles[membrane.alive].ravel()] = True
        sheet = resident['sheet'] = alive, used, membrane.gradient(membrane.rest)
    _, used, alive_support = sheet
    soft = tuple(sorted(label for label, r in engine.by_label.items() if r['material'] in ('soft_tissue', 'tumor')))
    side = resident.get('side')
    if side is None or side[0] != (engine.scene.identity, soft):
        sign = _outward_sign(engine, geometry)
        side = resident['side'] = (engine.scene.identity, soft), sign, _tie_points(geometry, sign)
    _, sign, points = side
    located_row = resident.get('located')
    if located_row is None or located_row[0] != (host.patch_key, sign):
        ids, weights = host.locate(points)
        located_row = resident['located'] = (host.patch_key, sign), ids, weights, host.element_rows(ids)
    _, ids, weights, rows = located_row
    located = rows >= 0
    rotation = np.broadcast_to(np.eye(3), (membrane.n, 3, 3)).copy()
    if host.element_rotation is not None:
        rotation[located] = host.element_rotation[rows[located]]
    support = np.where(used[:, None], np.einsum('nij,nj->ni', rotation, alive_support), 0.)
    held = geometry.held | ~used
    load = support.ravel() + k_at @ d.ravel() - f_int
    load = load + REGULARISATION_N_PER_MM * d.ravel()
    tie_row = resident.get('ties')
    if tie_row is None or tie_row[0] != (host.patch_key, sign, alive):
        nodes = np.flatnonzero(located & ~held & (geometry.tie_stiffness > 0.))
        ties = seam.TieSet(nodes, ids[nodes], weights[nodes], geometry.tie_stiffness[nodes], True,
                           tag_fn=lambda i, nodes=nodes: f'arachnoid:{int(nodes[i])}')
        tie_row = resident['ties'] = (host.patch_key, sign, alive), ties
    return seam.Block(membrane.rest.copy(), d, k_reg, load, tie_row[1], held)


def mechanics_commit(engine, host, block, displacement, report):
    if reference_paths.use_reference('membrane-block'):
        return _mechanics_commit_reference(engine, host, block, displacement, report)
    state = engine.state[FIELD]['arachnoid']
    geometry = _arachnoid_geometry(engine)
    membrane = geometry.membrane
    d = np.asarray(displacement, float)
    state['displacement'] = d.tolist()
    at = None if state['tangentAtMm'] is None else np.asarray(state['tangentAtMm'], float)
    if at is None or np.abs(d - at).max() > TANGENT_REFRESH_MM:
        state['tangentAtMm'] = d.tolist()
    alive = membrane.alive
    key = (alive.tobytes(), d.tobytes())
    measures = geometry.resident.get('measures')
    if measures is None or measures[0] != key:
        x = membrane.rest + d
        tension = membrane.tension(x)
        measures = geometry.resident['measures'] = (
            key, float(tension[alive].mean()) if alive.any() else 0., float(membrane.element_energy(x).sum()),
            float(np.linalg.norm(d, axis=1).max(initial=0.)))
    _, mean_tension, energy, max_displacement = measures
    if 'tieArrays' in report:
        arrays = report['tieArrays']
        forces = arrays['forceN'][arrays['tied']].reshape(-1, 3)
    else:
        forces = np.array([e['forceN'] for e in report['ties'] if e['status'] == 'tied']).reshape(-1, 3)
    state['lastTick'] = {'aliveTriangles': int(alive.sum()), 'openedTriangles': len(state['openedTriangles']),
                         'tiedNodes': int(len(forces)),
                         'maxTieForceN': float(np.linalg.norm(forces, axis=1).max(initial=0.)),
                         'meanTensionNPerMm': mean_tension, 'elasticEnergyNmm': energy,
                         'maxDisplacementMm': max_displacement}


def _mechanics_block_reference(engine, host):
    from . import surgical_mechanics_coupling as seam

    state = engine.state[FIELD]['arachnoid']
    geometry = _arachnoid_geometry(engine)
    membrane = geometry.membrane
    d = np.asarray(state['displacement'], float)
    at = d if state['tangentAtMm'] is None else np.asarray(state['tangentAtMm'], float)
    k = linearise(membrane, membrane.rest + at)[0]
    f_int = membrane.internal(membrane.rest + d)[1].ravel()
    used = np.zeros(membrane.n, bool)
    used[membrane.triangles[membrane.alive].ravel()] = True
    sign = _outward_sign(engine, geometry)
    points = _tie_points(geometry, sign)
    ids, weights = host.locate(points)
    rows = host.element_rows(ids)
    located = rows >= 0
    rotation = np.broadcast_to(np.eye(3), (membrane.n, 3, 3)).copy()
    if host.element_rotation is not None:
        rotation[located] = host.element_rotation[rows[located]]
    alive_support = membrane.internal(membrane.rest)[1]  # in-situ support of the surviving sheet
    support = np.where(used[:, None], np.einsum('nij,nj->ni', rotation, alive_support), 0.)
    held = geometry.held | ~used
    load = support.ravel() + k @ d.ravel() - f_int
    k = k + REGULARISATION_N_PER_MM * sparse.identity(3 * membrane.n, format='csr')
    load = load + REGULARISATION_N_PER_MM * d.ravel()
    ties = [seam.Tie(int(node), int(ids[node]), tuple(float(w) for w in weights[node]),
                     float(geometry.tie_stiffness[node]), True, f'arachnoid:{int(node)}')
            for node in np.flatnonzero(located & ~held & (geometry.tie_stiffness > 0.))]
    return seam.Block(membrane.rest.copy(), d, k.tocsr(), load, ties, held)


def _mechanics_commit_reference(engine, host, block, displacement, report):
    state = engine.state[FIELD]['arachnoid']
    geometry = _arachnoid_geometry(engine)
    membrane = geometry.membrane
    d = np.asarray(displacement, float)
    state['displacement'] = d.tolist()
    at = None if state['tangentAtMm'] is None else np.asarray(state['tangentAtMm'], float)
    if at is None or np.abs(d - at).max() > TANGENT_REFRESH_MM:
        state['tangentAtMm'] = d.tolist()
    x = membrane.rest + d
    tension = membrane.tension(x)
    alive = membrane.alive
    forces = np.array([e['forceN'] for e in report['ties'] if e['status'] == 'tied']).reshape(-1, 3)
    state['lastTick'] = {'aliveTriangles': int(alive.sum()), 'openedTriangles': len(state['openedTriangles']),
                         'tiedNodes': int(len(forces)),
                         'maxTieForceN': float(np.linalg.norm(forces, axis=1).max(initial=0.)),
                         'meanTensionNPerMm': float(tension[alive].mean()) if alive.any() else 0.,
                         'elasticEnergyNmm': float(membrane.element_energy(x).sum()),
                         'maxDisplacementMm': float(np.linalg.norm(d, axis=1).max(initial=0.))}


def cut(engine, start_ras, end_ras, width_mm=.3):
    """Sharp dissection of the arachnoid along a segment: delete the triangles it crosses (opening state)."""
    state = engine.state[FIELD]['arachnoid']
    geometry = _arachnoid_geometry(engine)
    membrane = geometry.membrane
    a = np.asarray(start_ras, float); b = np.asarray(end_ras, float)
    centre = (membrane.rest + np.asarray(state['displacement'], float))[membrane.triangles].mean(axis=1)
    axis = b - a
    t = np.clip((centre - a) @ axis / max(float(axis @ axis), 1e-12), 0., 1.)
    distance = np.linalg.norm(centre - (a + t[:, None] * axis), axis=1)
    hit = np.flatnonzero((distance <= width_mm) & membrane.alive)
    state['openedTriangles'] = sorted(set(state['openedTriangles']) | set(int(i) for i in hit))
    return {'kind': 'arachnoid_opened', 'triangles': len(hit), 'openedTriangles': len(state['openedTriangles'])}


def tension_map(engine):
    """Per-triangle membrane tension (N/mm) and centres (RAS) of the current arachnoid record."""
    geometry = _arachnoid_geometry(engine)
    membrane = geometry.membrane
    x = membrane.rest + np.asarray(engine.state[FIELD]['arachnoid']['displacement'], float)
    return membrane.tension(x), x[membrane.triangles].mean(axis=1), membrane.alive.copy()


def view(engine):
    if FIELD not in engine.state:
        return None
    geometry = _arachnoid_geometry(engine)
    membrane = geometry.membrane
    state = engine.state[FIELD]['arachnoid']
    d = np.asarray(state['displacement'], float)
    return {'schema': SCHEMA, 'revision': REVISION,
            'arachnoid': {'restRasMm': membrane.rest.tolist(), 'displacementMm': d.tolist(),
                          'triangles': membrane.triangles.tolist(), 'openedTriangles': list(state['openedTriangles']),
                          'tensionNPerMm': membrane.tension(membrane.rest + d).tolist(), 'lastTick': state['lastTick']}}
