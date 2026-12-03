"""Embedded vessel rods coupled reciprocally to the Hex8 continuum (``embeddedVesselRevision`` 1).

Core numerics (no engine dependency; exercised by the analytic controls in
``tests/test_surgical_embedded_vessels.py``):

* A vessel is a chain of centreline nodes (about every 0.5 mm) in physical
  millimetres. Element ``i`` joins nodes ``i`` and ``i + 1``.
* Axial element: a corotational two-point bar. Its energy depends only on the
  current length, ``EA / (2 L0) (l - L0)^2``, with ``L0 = L_in_situ / lambda``
  the stress-free length of an in-situ pre-stretch ``lambda``. Tension is
  ``N = EA (l / L0 - 1)``.
* Bending: a hinge at each interior node, ``EI / (2 lbar) (theta - theta0)^2``
  with ``theta`` the turning angle between the two adjacent elements. Both
  terms depend only on lengths and angles, so they are objective.
* Ties: each node ``i`` is tied to its host point ``q_i`` (element id and eight
  trilinear weights of the host continuum) by a CENTRAL zero-rest-length
  penalty spring, energy ``k_i / 2 |q_i - x_i|^2``. The force acts along the line
  joining the two points, equally and oppositely on the rod node and on the
  host nodes through the same weights, so it carries no couple. ``k_i`` is a
  per-length penalty times the node's tributary length times the host's
  retained fraction; an emptied host drops the tie.
* In-situ support: a curved, pre-stretched vessel in situ needs a lateral
  support ``g_i`` from the surrounding tissue to hold its shape. It is the
  rod's own internal force at the in-situ configuration, carried by the tie,
  scaled by the host's retained fraction and rotated with the host's local
  rotation (lagged), so a rigid rotation remains force free. The Hex8 rest
  state is stress free and is taken to include the tissue pre-stress that
  balances ``g_i``: ``g_i`` is therefore not applied to the host. Every
  incremental tie force is reciprocal.
* Solve: Newton with an energy line search on the monolithic system
  ``[host; rod]`` (``solve_static``), or, through the Hex8 coupling seam, one
  linearisation per world tick (``linearise``): tangent and internal force at
  the lagged configuration, like the continuum's lagged corotation.

Engine coupling is in the second half of the module.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve

FIELD = 'embeddedVesselsV1'
REVISION = 1
SCHEMA = 'resectionlab.embedded-vessels.v1'

# Every value is labelled. 'sourced' values come from the cited measurement,
# often in another species or vessel class; none is a patient measurement.
MATERIAL = {
    'artery': {
        'tangentModulusMPa': .65, 'inSituAxialStretch': 1.12, 'failureStretchFromInSitu': 1.61,
        'provenance': {
            'tangentModulusMPa': 'sourced: ovine middle cerebral artery, axial tangent stiffness at the in vivo '
                                 'stretch 0.65 +/- 0.13 MPa (Bell, Sullivan and Monson 2015, Front Bioeng '
                                 'Biotechnol 3:2, doi 10.3389/fbioe.2015.00002)',
            'inSituAxialStretch': 'sourced: ovine MCA in vivo axial stretch 1.12 +/- 0.04 (same study)',
            'failureStretchFromInSitu': 'sourced: ovine MCA axial failure stretch 1.61 +/- 0.15 times the in vivo '
                                        'length (same study)'}},
    'vein': {
        'tangentModulusMPa': .16, 'inSituAxialStretch': 1.05, 'failureStretchFromInSitu': 2.2,
        'provenance': {
            'tangentModulusMPa': 'assumed-research: the arterial value divided by 4, after Monson et al. 2003 '
                                 '(J Biomech Eng 125:288, doi 10.1115/1.1554412): fresh human cortical arteries '
                                 'carried about twice the failure stress of veins at about half the stretch',
            'inSituAxialStretch': 'assumed-research: no cerebral venous in situ stretch measurement found',
            'failureStretchFromInSitu': 'assumed-research: twice the arterial failure strain (Monson et al. 2003 ratio)'}},
    'uncertain': {
        'tangentModulusMPa': .65, 'inSituAxialStretch': 1.12, 'failureStretchFromInSitu': 1.61,
        'provenance': {'all': 'assumed-research: an unclassified angiographic vessel takes the arterial values, '
                              'which fail at the smaller stretch'}},
}
LAW = {
    'nodeSpacingMm': .5,
    'wallThicknessToLumenRadius': .15,
    'tieNPerMmPerMm': .02,
    'patchMarginMm': 2.,
    'netWeightNPerMm3': (1060. - 1007.) * 9.81e-9,
    'provenance': {
        'wallThicknessToLumenRadius': 'assumed-research (the existing section profile value)',
        'tieNPerMmPerMm': 'assumed-research numerical embedding penalty: about 10 to 30 times the Hex8 nodal '
                          'stiffness of brain at 600 Pa shear on 2 mm elements, so the host continuum, not the '
                          'tie, carries the compliance; sensitivity is reported',
        'netWeightNPerMm3': 'sourced densities: blood 1060 kg/m3, cerebrospinal fluid 1007 kg/m3 (textbook '
                            'values); the net weight of a blood-filled vessel in CSF is negligible',
    },
}


def section_rigidity(radius, thickness_ratio, modulus):
    """Annular axial (EA, N) and bending (EI, N mm^2) rigidity; modulus in MPa = N/mm^2."""
    outer = radius * (1. + thickness_ratio)
    return (modulus * np.pi * (outer ** 2 - radius ** 2),
            modulus * np.pi / 4. * (outer ** 4 - radius ** 4))


# --------------------------------------------------------------------------- rod element

class Rod:
    """One centreline chain. ``rest`` (m, 3) in-situ positions, mm.

    ``ea`` per element (m-1), ``ei`` per element (averaged at the hinges),
    ``prestretch`` per element (in-situ length over stress-free length).
    """

    def __init__(self, rest, ea, ei, prestretch=1.):
        self.rest = np.ascontiguousarray(rest, float)
        m = len(self.rest)
        if m < 2:
            raise ValueError('EMBEDDED_VESSEL_ROD_NEEDS_TWO_NODES')
        self.m = m
        self.ea = np.broadcast_to(np.asarray(ea, float), (m - 1,)).copy()
        ei = np.broadcast_to(np.asarray(ei, float), (m - 1,))
        self.length = np.linalg.norm(np.diff(self.rest, axis=0), axis=1)
        if np.any(self.length <= 1e-9):
            raise ValueError('EMBEDDED_VESSEL_ROD_COINCIDENT_NODES')
        self.prestretch = np.broadcast_to(np.asarray(prestretch, float), (m - 1,)).copy()
        self.free_length = self.length / self.prestretch
        self.hinge_ei = (ei[:-1] + ei[1:]) / 2.
        self.hinge_length = (self.length[:-1] + self.length[1:]) / 2.
        self.theta0 = _turning(self.rest)
        self.tributary = np.zeros(m)
        self.tributary[:-1] += self.length / 2.
        self.tributary[1:] += self.length / 2.

    # axial ---------------------------------------------------------------------
    def stretch(self, x):
        """Element length over stress-free length."""
        return np.linalg.norm(np.diff(x, axis=0), axis=1) / self.free_length

    def tension(self, x):
        return self.ea * (self.stretch(x) - 1.)

    def axial(self, x):
        d = np.diff(x, axis=0)
        l = np.linalg.norm(d, axis=1)
        e = d / l[:, None]
        n = self.ea * (l / self.free_length - 1.)
        energy = float(np.sum(self.ea / (2. * self.free_length) * (l - self.free_length) ** 2))
        grad = np.zeros_like(x)
        f = n[:, None] * e
        grad[:-1] -= f
        grad[1:] += f
        outer = np.einsum('ei,ej->eij', e, e)
        k = (self.ea / self.free_length)[:, None, None] * outer \
            + (n / l)[:, None, None] * (np.eye(3)[None] - outer)
        blocks = np.zeros((len(l), 6, 6))
        blocks[:, :3, :3] = k; blocks[:, 3:, 3:] = k
        blocks[:, :3, 3:] = -k; blocks[:, 3:, :3] = -k
        return energy, grad, blocks

    # bending -------------------------------------------------------------------
    def bending(self, x):
        if self.m < 3:
            return 0., np.zeros_like(x), np.zeros((0, 9, 9))
        c = self.hinge_ei / self.hinge_length
        triples = np.stack([x[:-2], x[1:-1], x[2:]], axis=1).reshape(-1, 9)
        theta, hinge = _hinge_gradient(triples, self.theta0, c)
        energy = float(np.sum(.5 * c * (theta - self.theta0) ** 2))
        grad = np.zeros_like(x)
        hinge3 = hinge.reshape(-1, 3, 3)
        for k in range(3):
            grad[k:self.m - 2 + k] += hinge3[:, k]
        # Hessian by central differences of the analytic hinge gradient, made
        # symmetric (a Newton tangent only; the residual is the exact gradient).
        step = 1e-6
        blocks = np.empty((len(c), 9, 9))
        for j in range(9):
            delta = np.zeros(9); delta[j] = step
            blocks[:, :, j] = (_hinge_gradient(triples + delta, self.theta0, c)[1]
                               - _hinge_gradient(triples - delta, self.theta0, c)[1]) / (2 * step)
        return energy, grad, .5 * (blocks + blocks.transpose(0, 2, 1))

    def internal(self, x):
        ea, ga, ka = self.axial(x)
        eb, gb, kb = self.bending(x)
        return ea + eb, ga + gb, ka, kb

    def tangent(self, ka, kb, projected=False):
        """Sparse (3m x 3m) tangent; ``projected`` keeps each element block's positive part only."""
        m = self.m
        if projected:
            ka, kb = _positive(ka), _positive(kb)
        rows, cols, vals = [], [], []
        e = np.arange(m - 1)
        dofs = (3 * np.stack([e, e + 1], axis=1)[:, :, None] + np.arange(3)).reshape(-1, 6)
        rows.append(np.repeat(dofs, 6, axis=1).ravel()); cols.append(np.tile(dofs, (1, 6)).ravel())
        vals.append(ka.ravel())
        if len(kb):
            h = np.arange(m - 2)
            dofs = (3 * np.stack([h, h + 1, h + 2], axis=1)[:, :, None] + np.arange(3)).reshape(-1, 9)
            rows.append(np.repeat(dofs, 9, axis=1).ravel()); cols.append(np.tile(dofs, (1, 9)).ravel())
            vals.append(kb.ravel())
        return sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                                 shape=(3 * m, 3 * m)).tocsr()


def _positive(blocks):
    if not len(blocks):
        return blocks
    values, vectors = np.linalg.eigh(blocks)
    return np.einsum('hij,hj,hkj->hik', vectors, np.maximum(values, 0.), vectors)


def _turning(x):
    if len(x) < 3:
        return np.zeros(0)
    d = np.diff(x, axis=0)
    a, b = d[:-1], d[1:]
    return np.arctan2(np.linalg.norm(np.cross(a, b), axis=1), np.einsum('ij,ij->i', a, b))


def _hinge_gradient(triples, theta0, c):
    """Turning angle (h,) and the gradient (h, 9) of c/2 (theta - theta0)^2 over (x_{i-1}, x_i, x_{i+1})."""
    p = triples.reshape(-1, 3, 3)
    theta, g = _turning_gradient(p.reshape(-1, 3), stride=True)
    return theta, ((c * (theta - theta0))[:, None, None] * g).reshape(-1, 9)


def _turning_gradient(x, stride=False):
    """Turning angle at each interior node and its gradient w.r.t. (x_{i-1}, x_i, x_{i+1}): (h,), (h, 3, 3)."""
    if stride:  # independent triples, stacked as (3h, 3)
        p = x.reshape(-1, 3, 3)
        a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 1]
    else:
        d = np.diff(x, axis=0)
        a, b = d[:-1], d[1:]
    la = np.linalg.norm(a, axis=1); lb = np.linalg.norm(b, axis=1)
    ta = a / la[:, None]; tb = b / lb[:, None]
    cos = np.einsum('ij,ij->i', ta, tb)
    sin = np.linalg.norm(np.cross(ta, tb), axis=1)
    theta = np.arctan2(sin, cos)
    # d theta = -(1/sin) d cos; d cos/da = (tb - cos ta)/|a|.
    # At sin -> 0 the gradient direction is undefined and its size bounded; the
    # energy (theta - theta0)^2 uses it only through the product with delta.
    safe = np.where(sin > 1e-12, sin, 1.)
    da = -(tb - cos[:, None] * ta) / (la * safe)[:, None]
    db = -(ta - cos[:, None] * tb) / (lb * safe)[:, None]
    da[sin <= 1e-12] = 0.
    db[sin <= 1e-12] = 0.
    g = np.stack([-da, da - db, db], axis=1)
    return theta, g


# --------------------------------------------------------------------------- ties

class Ties:
    """Central zero-rest-length ties from rod nodes to host trilinear points.

    ``host_nodes`` (m, 8) host node ids, ``weights`` (m, 8), ``stiffness`` (m,)
    in N/mm (0 = no tie). At rest ``sum_a w_a X_a`` equals the rod node.
    """

    def __init__(self, host_nodes, weights, stiffness, host_count):
        self.host_nodes = np.asarray(host_nodes, np.int64)
        self.weights = np.asarray(weights, float)
        self.stiffness = np.asarray(stiffness, float)
        self.host_count = int(host_count)
        m = len(self.stiffness)
        rows = np.repeat(np.arange(m), 8)
        self.w = sparse.csr_matrix((self.weights.ravel(), (rows, self.host_nodes.ravel())),
                                   shape=(m, self.host_count))

    def gaps(self, u_host, d_rod):
        """Host point minus rod node displacement (m, 3); equal to the current position gap."""
        return self.w @ u_host.reshape(-1, 3) - d_rod.reshape(-1, 3)

    def forces(self, u_host, d_rod):
        """Force each tie exerts on its rod node (m, 3) (the host point receives the opposite)."""
        return self.stiffness[:, None] * self.gaps(u_host, d_rod)

    def matrix(self):
        """Stiffness over [host (3n); rod (3m)]: C^T diag(k) C with C = [W, -I] per component."""
        m = len(self.stiffness)
        c = sparse.hstack([self.w, -sparse.identity(m, format='csr')], format='csr')
        k = c.T @ sparse.diags(self.stiffness) @ c
        return sparse.kron(k, np.eye(3), format='csr')

    def host_load(self, rod_forces):
        """Reciprocal host nodal forces (n, 3) of the rod-node tie forces."""
        return -(self.w.T @ rod_forces)


def in_situ_support(rod, rest_internal_grad=None):
    """Force the surrounding tissue supplies at each node to hold the in-situ shape (m, 3)."""
    if rest_internal_grad is None:
        _, rest_internal_grad, _, _ = rod.internal(rod.rest)
    return rest_internal_grad.copy()


# --------------------------------------------------------------------------- monolithic static solve

def solve_static(rod, ties, *, host_matrix, host_load=None, host_fixed=None, host_prescribed=None,
                 anchored=None, anchor_displacement=None, rod_load=None, support=None, support_rotation=None,
                 support_fraction=None, u0=None, d0=None, tol=1e-11, max_iter=60):
    """Minimise host + rod + tie energy. Returns dict(u, d, iterations, residual, tieForces).

    Host energy ``1/2 u^T K u - f.u`` with ``host_fixed`` (n, 3) dofs held at
    ``host_prescribed``; rod displacements ``d``; ``anchored`` rod nodes held at
    ``anchor_displacement``. ``support`` (m, 3) is the in-situ support, applied
    to the rod as ``fraction * R_i support_i``.
    """
    n = ties.host_count
    m = rod.m
    k_host = sparse.csr_matrix(host_matrix)
    f_host = np.zeros(3 * n) if host_load is None else np.asarray(host_load, float).ravel()
    fixed_h = np.zeros((n, 3), bool)
    if host_fixed is not None:
        host_fixed = np.asarray(host_fixed, bool)
        fixed_h = np.repeat(host_fixed[:, None], 3, axis=1) if host_fixed.ndim == 1 else host_fixed.copy()
    anchored = np.zeros(m, bool) if anchored is None else np.asarray(anchored, bool)
    fixed = np.concatenate([fixed_h.ravel(), np.repeat(anchored, 3)])
    free = ~fixed
    y = np.zeros(3 * (n + m))
    if host_prescribed is not None:
        y[:3 * n] = np.asarray(host_prescribed, float).ravel()
    if u0 is not None:
        y[:3 * n][~fixed_h.ravel()] = np.asarray(u0, float).ravel()[~fixed_h.ravel()]
    if anchor_displacement is not None:
        y[3 * n:] = np.where(np.repeat(anchored, 3), np.asarray(anchor_displacement, float).ravel(), 0.)
    if d0 is not None:
        rod_free = ~np.repeat(anchored, 3)
        y[3 * n:][rod_free] = np.asarray(d0, float).ravel()[rod_free]
    f_rod = np.zeros((m, 3)) if rod_load is None else np.asarray(rod_load, float).reshape(m, 3).copy()
    if support is not None:
        g = np.asarray(support, float)
        if support_rotation is not None:
            g = np.einsum('mij,mj->mi', support_rotation, g)
        if support_fraction is not None:
            g = g * np.asarray(support_fraction, float)[:, None]
        f_rod = f_rod + g
    f = np.concatenate([f_host, f_rod.ravel()])
    k_tie = ties.matrix()

    def evaluate(y):
        u, d = y[:3 * n], y[3 * n:]
        x = rod.rest + d.reshape(-1, 3)
        energy_rod, grad_rod, ka, kb = rod.internal(x)
        energy = .5 * float(u @ (k_host @ u)) + energy_rod + .5 * float(y @ (k_tie @ y)) - float(f @ y)
        grad = np.concatenate([k_host @ u, grad_rod.ravel()]) + k_tie @ y - f
        return energy, grad, ka, kb

    scale = max(1., float(np.linalg.norm(f)))
    energy, grad, ka, kb = evaluate(y)
    it = 0
    res = float(np.linalg.norm(grad[free]))
    while res > tol * scale and it < max_iter:
        # Exact tangent first; the element-wise positive part when that is not a descent direction.
        for projected in (False, True):
            tangent = sparse.block_diag([k_host, rod.tangent(ka, kb, projected)], format='csr') + k_tie
            a = tangent[free][:, free].tocsc()
            step = np.zeros_like(y)
            with np.errstate(all='ignore'):
                step[free] = -spsolve(a, grad[free])
            if np.isfinite(step).all() and float(grad @ step) < 0:
                break
        alpha = 1.
        for _ in range(40):
            trial = y + alpha * step
            e_trial, g_trial, ka_t, kb_t = evaluate(trial)
            # Energy descent, or (near the roundoff floor of the energy) a halved residual.
            if (e_trial <= energy + 1e-4 * alpha * float(grad @ step) or alpha < 1e-6
                    or np.linalg.norm(g_trial[free]) < .5 * res):
                break
            alpha *= .5
        y, energy, grad, ka, kb = trial, e_trial, g_trial, ka_t, kb_t
        it += 1
        res = float(np.linalg.norm(grad[free]))
    if not np.isfinite(y).all() or res > tol * scale:
        raise ValueError('EMBEDDED_VESSEL_SOLVE_DID_NOT_CONVERGE')
    u, d = y[:3 * n], y[3 * n:]
    return {'u': u.reshape(-1, 3), 'd': d.reshape(-1, 3), 'x': rod.rest + d.reshape(-1, 3), 'iterations': it,
            'residual': res, 'tieForces': ties.forces(u, d), 'energy': energy,
            'reactions': grad.reshape(-1, 3)}


def linearise(rod, d, ties=None, support_load=None):
    """Seam form at the lagged rod displacement ``d``: (tangent 3m x 3m, internal force 3m).

    A world tick solves ``K_t (d_new - d) = f_ext - f_int(d)`` together with the
    host, the tie matrix and the host's own lagged corotation.
    """
    x = rod.rest + np.asarray(d, float).reshape(-1, 3)
    _, grad, ka, kb = rod.internal(x)
    if support_load is not None:
        grad = grad - support_load
    return rod.tangent(ka, kb), grad.ravel()


def rod_moment(points, forces, about=None):
    about = np.zeros(3) if about is None else np.asarray(about, float)
    return np.cross(np.asarray(points) - about, np.asarray(forces)).sum(axis=0)
