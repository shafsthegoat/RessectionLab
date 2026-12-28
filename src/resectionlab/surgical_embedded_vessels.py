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

from . import reference_paths

FIELD = 'embeddedVesselsV1'
REVISION = 1
SCHEMA = 'resectionlab.embedded-vessels.v1'
CONTACTS_REFERENCE = 'vessel-contacts-all-capsules'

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

    def _axial_first_order(self, x):
        d = np.diff(x, axis=0)
        l = np.linalg.norm(d, axis=1)
        e = d / l[:, None]
        n = self.ea * (l / self.free_length - 1.)
        grad = np.zeros_like(x)
        f = n[:, None] * e
        grad[:-1] -= f
        grad[1:] += f
        return l, e, n, grad

    def axial(self, x):
        l, e, n, grad = self._axial_first_order(x)
        energy = float(np.sum(self.ea / (2. * self.free_length) * (l - self.free_length) ** 2))
        outer = np.einsum('ei,ej->eij', e, e)
        k = (self.ea / self.free_length)[:, None, None] * outer \
            + (n / l)[:, None, None] * (np.eye(3)[None] - outer)
        blocks = np.zeros((len(l), 6, 6))
        blocks[:, :3, :3] = k; blocks[:, 3:, 3:] = k
        blocks[:, :3, 3:] = -k; blocks[:, 3:, :3] = -k
        return energy, grad, blocks

    # bending -------------------------------------------------------------------
    def _bending_first_order(self, x):
        c = self.hinge_ei / self.hinge_length
        triples = np.stack([x[:-2], x[1:-1], x[2:]], axis=1).reshape(-1, 9)
        theta, hinge = _hinge_gradient(triples, self.theta0, c)
        grad = np.zeros_like(x)
        hinge3 = hinge.reshape(-1, 3, 3)
        for k in range(3):
            grad[k:self.m - 2 + k] += hinge3[:, k]
        return c, triples, theta, grad

    def bending(self, x):
        if self.m < 3:
            return 0., np.zeros_like(x), np.zeros((0, 9, 9))
        c, triples, theta, grad = self._bending_first_order(x)
        energy = float(np.sum(.5 * c * (theta - self.theta0) ** 2))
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

    def gradient(self, x):
        """The internal force of :meth:`internal` (the same operations), without the tangent."""
        ga = self._axial_first_order(x)[3]
        gb = self._bending_first_order(x)[3] if self.m >= 3 else np.zeros_like(x)
        return ga + gb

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


# --------------------------------------------------------------------------- engine coupling
#
# Declared by the replayed ``configure`` action field ``embeddedVessels``
# (``default_declaration``) on a tissue-mechanics revision-4 engine with
# ``vesselLumenV1``. The declared lumen paths become embedded rods over the part
# of each path inside the patch (plus a margin) at declaration time; their nodes
# outside the current patch are held. Through the Hex8 seam, every world tick:
# ``mechanics_block`` linearises the rods (tangent refreshed only after 0.05 mm
# of motion, so the host's keyed factor is reused), adds the in-situ support,
# the tool-wall contact penalty and the ties; ``mechanics_commit`` stores the
# solved node displacement and drives the existing consequence laws.

TANGENT_REFRESH_MM = .05
CONTACT_N_PER_MM = .18        # assumed-research: the existing rod contact stiffness (surgical_vessel_rods)
REGULARISATION_N_PER_MM = 1e-6  # numerical: keeps a slack, untied span non-singular; negligible against ties
# The seam hands this provider its tie report as arrays (surgical_mechanics_coupling.commit).
MECHANICS_REPORT_ARRAYS = True
ROD_SPLIT_REVISION = 1  # opt-in: a lumen cut splits the rod into two free-ended stumps (``rodSplitRevision``)
_KIND = {'artery': 'artery', 'vein': 'vein'}


def enabled(engine):
    return FIELD in engine.state


def default_declaration(paths, *, tie_n_per_mm_per_mm=None, margin_mm=None, rod_split_revision=None):
    return {'revision': REVISION, 'paths': sorted(str(p) for p in paths),
            **({'tieNPerMmPerMm': float(tie_n_per_mm_per_mm)} if tie_n_per_mm_per_mm is not None else {}),
            **({'marginMm': float(margin_mm)} if margin_mm is not None else {}),
            **({'rodSplitRevision': rod_split_revision} if rod_split_revision is not None else {})}


def _sections(engine):
    return {s.row['id']: s for s in engine.scene._vessel_lumen_sections}


def _box_index(engine):
    from . import surgical_tissue_mechanics_v3 as v3
    state = engine.state[v3.FIELD]
    s = state['declaration']['cellsPerElement']
    origin = np.asarray(state['originIndex'], float)
    return origin - .5, origin - .5 + s * np.asarray(state['elementCounts'], float)


def _index(engine, points):
    return np.asarray(points, float) @ engine.scene.inverse[:3, :3].T + engine.scene.inverse[:3, 3]


def _stations(points):
    return np.concatenate([[0.], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])


def configure(engine, payload):
    from . import surgical_tissue_mechanics_v4 as hex4
    from . import surgical_mechanics_coupling as seam
    from . import surgical_vessel_lumen as lumen

    if FIELD in engine.state:
        raise ValueError('EMBEDDED_VESSELS_ALREADY_CONFIGURED')
    if not hex4.enabled(engine):
        raise ValueError('EMBEDDED_VESSELS_REQUIRE_TISSUE_MECHANICS_REVISION_4')
    if not lumen.enabled(engine):
        raise ValueError('EMBEDDED_VESSELS_REQUIRE_VESSEL_LUMEN')
    if (type(payload) is not dict or not {'revision', 'paths'} <= set(payload)
            or set(payload) - {'revision', 'paths', 'tieNPerMmPerMm', 'marginMm', 'rodSplitRevision'}
            or type(payload['revision']) is not int or payload['revision'] != REVISION
            or type(payload['paths']) is not list or not 1 <= len(payload['paths']) <= 32
            or any(type(p) is not str for p in payload['paths']) or len(set(payload['paths'])) != len(payload['paths'])):
        raise ValueError('INVALID_EMBEDDED_VESSELS_DECLARATION')
    tie = payload.get('tieNPerMmPerMm', LAW['tieNPerMmPerMm'])
    margin = payload.get('marginMm', LAW['patchMarginMm'])
    if (type(tie) not in (int, float) or not 1e-4 <= tie <= 1. or type(margin) not in (int, float)
            or not 0. <= margin <= 6.):
        raise ValueError('INVALID_EMBEDDED_VESSELS_DECLARATION')
    split = payload.get('rodSplitRevision')
    if 'rodSplitRevision' in payload and (type(split) is not int or split != ROD_SPLIT_REVISION):
        raise ValueError('INVALID_EMBEDDED_VESSELS_DECLARATION')
    sections = _sections(engine)
    cuts = engine.state[lumen.PROPERTY]['cuts']
    lo, hi = _box_index(engine)
    spacing = float(np.min(engine.scene.spacing))
    paths = {}
    for name in sorted(payload['paths']):
        section = sections.get(name)
        if section is None:
            raise ValueError('EMBEDDED_VESSELS_UNKNOWN_PATH')
        if name in cuts or name in engine.state[lumen.PROPERTY].get('lateralBreaches', {}):
            raise ValueError('EMBEDDED_VESSELS_PATH_ALREADY_OPENED')
        stations = _stations(section.points)
        index = _index(engine, section.points)
        grow = margin / spacing
        inside = np.all((index >= lo - grow) & (index <= hi + grow), axis=1)
        if not inside.any():
            raise ValueError('EMBEDDED_VESSELS_PATH_OUTSIDE_PATCH')
        a = max(0., float(stations[inside].min()) - margin)
        b = min(float(stations[-1]), float(stations[inside].max()) + margin)
        if b - a < 2 * LAW['nodeSpacingMm']:
            raise ValueError('EMBEDDED_VESSELS_PATH_TOO_SHORT_IN_PATCH')
        count = int(math.ceil((b - a) / LAW['nodeSpacingMm'])) + 1
        paths[name] = {'arcMm': [a, b], 'kind': _KIND.get(section.row['kind'], 'uncertain'),
                       'displacement': [[0., 0., 0.]] * count, 'tangentAtMm': None,
                       'contactDoseNs': 0., 'peakStretchFromInSitu': 1., 'wound': None}
    declaration = {'revision': REVISION, 'paths': sorted(paths), 'tieNPerMmPerMm': float(tie), 'marginMm': float(margin)}
    if split is not None:
        declaration['rodSplitRevision'] = split
    engine.state[FIELD] = {'schema': SCHEMA, 'declaration': declaration,
                           'paths': paths, 'lastTick': None}
    seam.declare(engine, FIELD, __name__)
    return {'kind': 'embedded_vessels_enabled', 'revision': REVISION,
            'paths': {name: {'nodes': len(row['displacement']), 'arcMm': row['arcMm'], 'kind': row['kind']}
                      for name, row in paths.items()}}


class _PathGeometry:
    def __init__(self, engine, name, row, tie_per_mm, kind=None, cut_ends=()):
        section = _sections(engine)[name]
        kind = row['kind'] if kind is None else kind
        a, b = row['arcMm']
        count = len(row['displacement'])
        stations = _stations(section.points)
        self.section = section
        self.node_stations = np.linspace(a, b, count)
        self.rest = np.column_stack([np.interp(self.node_stations, stations, section.points[:, k]) for k in range(3)])
        self.radius = np.interp(self.node_stations, stations, section.radii)
        material = MATERIAL[kind]
        wall = float(section.row['wallThicknessMm'])
        mean_radius = (self.radius[:-1] + self.radius[1:]) / 2.
        ea, ei = section_rigidity(mean_radius, wall / mean_radius, material['tangentModulusMPa'])
        self.rod = Rod(self.rest, ea, ei, material['inSituAxialStretch'])
        self.support = in_situ_support(self.rod)
        # Ends held by the box/arc rule; a cut end (rodSplitRevision) is free and has no in-situ support,
        # so the stump retracts by its own axial law.
        self.cut_ends = tuple(cut_ends)
        self.arc_ends = [end for end in (0, -1) if end % count not in {c % count for c in cut_ends}]
        if cut_ends:
            self.support[list(cut_ends)] = 0.
        self.tie_stiffness = tie_per_mm * self.rod.tributary
        self.outer = self.radius + wall
        self.failure = material['failureStretchFromInSitu']
        # Resident per-tick results, each keyed on the exact bytes of what it reads (see mechanics_block).
        self.resident = {}


def _rods(state):
    """(key, path name, path row, rod row) of every rod in order: a whole path is one rod (key = name, rod
    row = path row); a path split at a lumen cut (rodSplitRevision) is two, ``name#0`` and ``name#1``."""
    for name, row in sorted(state['paths'].items()):
        segments = row.get('segments')
        if segments is None:
            yield name, name, row, row
        else:
            for i, segment in enumerate(segments):
                yield f'{name}#{i}', name, row, segment


def _cut_ends(row, rod_row):
    """Node indices of a rod's free cut ends: the last node of the first segment, the first of the second."""
    if rod_row is row:
        return ()
    return (-1,) if rod_row is row['segments'][0] else (0,)


def _geometry(engine):
    state = engine.state[FIELD]
    key = (id(engine.scene), tuple((key, tuple(rod_row['arcMm']), len(rod_row['displacement']), row['kind'])
                                   for key, _, row, rod_row in _rods(state)),
           state['declaration']['tieNPerMmPerMm'])
    cached = engine.__dict__.get('_embedded_vessel_geometry')
    if cached is not None and cached[0] == key:
        return cached[1]
    geometry = {key: _PathGeometry(engine, name, rod_row, state['declaration']['tieNPerMmPerMm'], row['kind'],
                                   _cut_ends(row, rod_row))
                for key, name, row, rod_row in _rods(state)}
    engine._embedded_vessel_geometry = key, geometry
    return geometry


def mechanics_host_cells(engine):
    """Wall owners and source cells of the embedded paths are host soft tissue in the patch."""
    if FIELD not in engine.state:
        return ()
    sections = _sections(engine)
    cells = set()
    for name in engine.state[FIELD]['paths']:
        section = sections[name]
        cells.update(section.owners)
        cells.update(int(c) for c in section.row['sourceCells'] if c is not None)
    return sorted(cells)


def _with_pieces(engine, element_ids, host, whole):
    """Fractions of ``element_ids``: ``whole(block ids)`` for whole blocks, the piece's own share for pieces.

    Only on a fracture patch whose ids include a piece of a split block (negative id); else None.
    """
    ids = np.asarray(element_ids, np.int64)
    if host is None or host.piece_base is None or not np.any(ids < -1):
        return None
    out = whole(host.block_ids(ids))
    for i in np.flatnonzero(ids < -1):
        out[i] = _piece_fraction(engine, host, int(ids[i]))
    return out


def _piece_fraction(engine, host, element_id):
    """Retained parenchyma share of one piece of a split block (fracture patches).

    The sum over the block's in-situ parenchyma cells of the piece's sub-samples in that cell over n^3,
    divided by the block's initial parenchyma cell count; wall cells count when the piece holds some of
    their material (``surgical_tissue_mechanics_v4.piece_cell_counts``).
    """
    from . import surgical_tissue_mechanics_v3 as v3
    from . import surgical_tissue_mechanics_v4 as hex4
    row = int(host.element_rows([element_id])[0])
    counts, full = hex4.piece_cell_counts(engine, host._data, row)
    gid = int(host.block_ids([element_id])[0])
    s = engine.state[v3.FIELD]['declaration']['cellsPerElement']
    shape = np.asarray(engine.scene.shape)
    x, y, z = (int(v) + 2 * s for v in shape)
    corner = np.array([gid // (y * z) - s, (gid // z) % y - s, gid % z - s])
    cells = corner + np.indices((s, s, s)).reshape(3, -1).T
    cells = cells[np.all((cells >= 0) & (cells < shape), axis=1)]
    vessel = set(mechanics_host_cells(engine))
    soft = {label for label, region in engine.by_label.items() if region['material'] in v3._SOFT}
    initial = retained = 0.
    has_wall = False
    for cell in np.ravel_multi_index(cells.T, shape).tolist():
        if cell in vessel:
            has_wall = has_wall or counts.get(cell, 0) > 0
            continue
        if int(engine.scene.labels.flat[cell]) not in soft:
            continue
        initial += 1.
        retained += counts.get(cell, 0) / full
    return retained / initial if initial else float(has_wall)


def _parenchyma_fraction(engine, element_ids, host=None):
    """Retained share of each host element's in-situ parenchyma (soft cells that are not embedded vessel walls).

    The vessel's own wall cells are host material for the continuum but do not
    support the vessel: an element whose parenchyma is gone releases the tie
    even while the wall cells remain. A piece of a split block (fracture patch) counts its own share.
    """
    pieces = _with_pieces(engine, element_ids, host, lambda ids: _parenchyma_fraction(engine, ids))
    if pieces is not None:
        return pieces
    from . import surgical_removal_field as removal
    from . import surgical_tissue_mechanics_v3 as v3
    s = engine.state[v3.FIELD]['declaration']['cellsPerElement']
    shape = np.asarray(engine.scene.shape)
    x, y, z = (int(v) + 2 * s for v in shape)
    ids = np.asarray(element_ids, np.int64)
    low = np.column_stack([ids // (y * z) - s, (ids // z) % y - s, ids % z - s])
    vessel = set(mechanics_host_cells(engine))
    removed = set(engine.state['removed'])
    field = removal.state(engine)
    count = field['declaration']['subSamplesPerAxis'] ** 3 if field is not None else 1
    soft = {label for label, region in engine.by_label.items() if region['material'] in v3._SOFT}
    offsets = np.indices((s, s, s)).reshape(3, -1).T
    out = np.zeros(len(ids))
    for row, corner in enumerate(low):
        cells = corner + offsets
        cells = cells[np.all((cells >= 0) & (cells < shape), axis=1)]
        flat = np.ravel_multi_index(cells.T, shape)
        initial = retained = 0.
        has_wall = False
        for cell in flat.tolist():
            if cell in vessel:
                has_wall = has_wall or cell not in removed
                continue
            if int(engine.scene.labels.flat[cell]) not in soft:
                continue
            initial += 1.
            if cell in removed:
                continue
            words = field['cells'].get(str(cell)) if field is not None else None
            retained += 1. if words is None else sum(w.bit_count() for w in words) / count
        out[row] = retained / initial if initial else float(has_wall)
    return out


def _closest_parameters(p0, p1, q0, q1):
    """Closest points of segment p (scalar) to segments q (arrays): (s, t) each (m,)."""
    u = p1 - p0
    v = q1 - q0
    w = p0 - q0
    a = float(u @ u); b = v @ u; c = np.einsum('ij,ij->i', v, v); d = w @ u; e = np.einsum('ij,ij->i', v, w)
    denominator = a * c - b * b
    s = np.where(denominator > 1e-12, (b * e - c * d) / np.where(denominator > 1e-12, denominator, 1.), 0.)
    s = np.clip(s, 0., 1.)
    t = np.clip((b * s + e) / np.where(c > 1e-12, c, 1.), 0., 1.)
    s = np.clip((b * t - d) / a if a > 1e-12 else np.zeros_like(t), 0., 1.)
    return s, t


def _tool_capsules(engine):
    from . import surgical_cusa_flat_tip as flat_tip
    capsules = []
    for key, slot in sorted(engine.state['slots'].items()):
        if not slot.get('inserted'):
            continue
        for a, b, radius, part in flat_tip.contact_parts(engine, slot):
            capsules.append((key, np.asarray(a, float), np.asarray(b, float), float(radius), part))
    return capsules


def _capsule_boxes(capsules):
    if not capsules:
        return None
    a = np.asarray([row[1] for row in capsules])
    b = np.asarray([row[2] for row in capsules])
    radii = np.asarray([row[3] for row in capsules])
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    # Bounding the magnitude also bounds the error of evaluating the two clipped segment parameters.
    checked = np.all((lo >= -1e6) & (hi <= 1e6), axis=1) & (radii >= 0.) & (radii <= 1e6)
    return lo, hi, radii, checked


def _contacts(engine, geometry, x, capsules=None, boxes=None):
    """Active tool-wall contacts on the rod's current geometry: (hand, element, t, normal, depth)."""
    rows = []
    if capsules is None:
        capsules = _tool_capsules(engine)
    if not capsules:
        return rows
    if boxes is not None:
        lo, hi = x.min(axis=0), x.max(axis=0)
        outer_max = float(geometry.outer.max())
        if np.all((lo >= -1e6) & (hi <= 1e6)) and 0. <= outer_max <= 1e6:
            tool_lo, tool_hi, radii, checked = boxes
            gap = np.maximum(tool_lo - hi, lo - tool_hi)
            # One separated axis suffices. The margin encloses the rounding of interpolated points,
            # radii and norms in the checked coordinate range. Indeterminate rows keep the original test.
            far = checked & np.any(gap > (radii + outer_max + 1e-6)[:, None], axis=1)
            capsules = (row for row, omit in zip(capsules, far) if not omit)
    q0, q1 = x[:-1], x[1:]
    for hand, a, b, radius, part in capsules:
        s, t = _closest_parameters(a, b, q0, q1)
        tool_point = a + s[:, None] * (b - a)
        rod_point = q0 + t[:, None] * (q1 - q0)
        gap = rod_point - tool_point
        distance = np.linalg.norm(gap, axis=1)
        outer = (1 - t) * geometry.outer[:-1] + t * geometry.outer[1:]
        depth = radius + outer - distance
        for element in np.flatnonzero((depth > 0.) & (distance > 1e-9)):
            rows.append((hand, int(element), float(t[element]), gap[element] / distance[element], float(depth[element])))
    return rows


_vessel_ties_cache = [None]  # (key, TieSet) of the last tick: a pure function of the key
_vessel_matrix_cache = [None]  # (per-path stiffness objects, block-diagonal matrix)


def _parenchyma_cells(engine, g, element_ids):
    """Per element: (soft non-wall cells, wall cells) in the scan order of ``_parenchyma_fraction``."""
    from . import surgical_tissue_mechanics_v3 as v3
    s = engine.state[v3.FIELD]['declaration']['cellsPerElement']
    soft = tuple(sorted(label for label, region in engine.by_label.items() if region['material'] in v3._SOFT))
    vessel_cells = tuple(mechanics_host_cells(engine))
    key = (engine.scene.identity, s, soft, vessel_cells, np.asarray(element_ids, np.int64).tobytes())
    row = g.resident.get('parenchyma')
    if row is not None and row[0] == key:
        return row[1]
    shape = np.asarray(engine.scene.shape)
    x, y, z = (int(v) + 2 * s for v in shape)
    ids = np.asarray(element_ids, np.int64)
    low = np.column_stack([ids // (y * z) - s, (ids // z) % y - s, ids % z - s])
    vessel = set(vessel_cells)
    soft_set = set(soft)
    offsets = np.indices((s, s, s)).reshape(3, -1).T
    out = []
    for corner in low:
        cells = corner + offsets
        cells = cells[np.all((cells >= 0) & (cells < shape), axis=1)]
        flat = np.ravel_multi_index(cells.T, shape)
        parenchyma, walls = [], []
        for cell in flat.tolist():
            if cell in vessel:
                walls.append(cell)
            elif int(engine.scene.labels.flat[cell]) in soft_set:
                parenchyma.append(cell)
        out.append((parenchyma, walls))
    g.resident['parenchyma'] = key, out
    return out


def _parenchyma_fraction_resident(engine, g, element_ids, host=None):
    """``_parenchyma_fraction`` over the resident per-element cell lists (the same sums in the same order)."""
    pieces = _with_pieces(engine, element_ids, host, lambda ids: _parenchyma_fraction_resident(engine, g, ids))
    if pieces is not None:
        return pieces
    from . import surgical_removal_field as removal
    removed = set(engine.state['removed'])
    field = removal.state(engine)
    count = field['declaration']['subSamplesPerAxis'] ** 3 if field is not None else 1
    words_of = field['cells'] if field is not None else {}
    out = np.zeros(len(element_ids))
    for row, (parenchyma, walls) in enumerate(_parenchyma_cells(engine, g, element_ids)):
        has_wall = False
        for cell in walls:
            has_wall = has_wall or cell not in removed
        initial = retained = 0.
        for cell in parenchyma:
            initial += 1.
            if cell in removed:
                continue
            words = words_of.get(str(cell))
            retained += 1. if words is None else sum(w.bit_count() for w in words) / count
        out[row] = retained / initial if initial else float(has_wall)
    return out


def split_cut_rods(engine):
    """rodSplitRevision 1: at the first tick after a lumen cut of an embedded path, split its rod there.

    The cut station is the cut record's rest arc station. Each segment gets its own nodes at the node
    spacing with one node exactly at the cut on each side (separate degrees of freedom), the displacement
    interpolated at the new stations and the tangent anchor reset to it. A cut outside the embedded arc
    is recorded and leaves the rod whole. Returns the names split.
    """
    from . import surgical_vessel_lumen as lumen

    state = engine.state[FIELD]
    if state['declaration'].get('rodSplitRevision') != ROD_SPLIT_REVISION:
        return []
    cuts = engine.state.get(lumen.PROPERTY, {}).get('cuts', {})
    split = []
    for name, row in sorted(state['paths'].items()):
        if 'cutAtMm' in row or name not in cuts:
            continue
        station = float(cuts[name]['stationMm'])
        row['cutAtMm'] = station
        a, b = row['arcMm']
        if not a < station < b:
            continue
        d = np.asarray(row.pop('displacement'), float)
        row.pop('tangentAtMm')
        nodes = np.linspace(a, b, len(d))
        segments = []
        for lo, hi in ((a, station), (station, b)):
            count = max(2, int(math.ceil((hi - lo) / LAW['nodeSpacingMm'])) + 1)
            at = np.linspace(lo, hi, count)
            carried = np.column_stack([np.interp(at, nodes, d[:, k]) for k in range(3)]).tolist()
            wound = row['wound'] if row['wound'] is not None and lo <= row['wound']['stationMm'] <= hi else None
            segments.append({'arcMm': [lo, hi], 'displacement': carried, 'tangentAtMm': carried, 'wound': wound})
        row['segments'] = segments
        split.append(name)
    return split


def _cut_report(g, rod_row, row, d, tension):
    """Stump retraction (cut end displacement back along the rest tangent) and tension at a cut end."""
    end, inner = (-1, -2) if g.cut_ends == (-1,) else (0, 1)
    tangent = g.rod.rest[end] - g.rod.rest[inner]
    tangent = tangent / np.linalg.norm(tangent)
    return {'stumpRetractionMm': float(-(d[end] @ tangent)), 'cutEndTensionN': float(tension[end])}


def mechanics_block(engine, host):
    """The embedded rods' seam block (tangent, internal force, support, tool contact and ties).

    Reuses per path the projected tangent (keyed on the bytes of ``tangentAtMm``), the internal force
    (the bytes of the displacement), the located host points (the host patch key), the patch mask (the
    box) and the per-element parenchyma cell lists (scene, box and element ids).
    ``RESECTIONLAB_REFERENCE_PATHS=vessel-block`` recomputes everything.
    """
    if reference_paths.use_reference('vessel-block'):
        return _mechanics_block_reference(engine, host)
    from . import surgical_mechanics_coupling as seam

    split_cut_rods(engine)
    state = engine.state[FIELD]
    geometry = _geometry(engine)
    lo, hi = _box_index(engine)
    box = (lo.tobytes(), hi.tobytes())
    rests, displacements, matrices, rhs, fixed = [], [], [], [], []
    tie_parts, tie_key = [], [host.patch_key]
    offset = 0
    contacts_by_path = {}
    capsules = None if reference_paths.use_reference(CONTACTS_REFERENCE) else _tool_capsules(engine)
    boxes = _capsule_boxes(capsules)
    for name, _, _, row in _rods(state):
        g = geometry[name]
        rod = g.rod
        resident = g.resident
        d = np.asarray(row['displacement'], float)
        x = rod.rest + d
        at = d if row['tangentAtMm'] is None else np.asarray(row['tangentAtMm'], float)
        d_key, at_key = d.tobytes(), at.tobytes()
        tangent = resident.get('tangent')
        if tangent is None or tangent[0] != at_key:
            _, grad_at, ka, kb = rod.internal(rod.rest + at)
            k_at = rod.tangent(ka, kb, projected=True)
            k_reg = k_at + REGULARISATION_N_PER_MM * sparse.identity(3 * rod.m, format='csr')
            tangent = resident['tangent'] = at_key, k_at, k_reg, grad_at
        _, k, k_reg, grad_at = tangent
        if d_key == at_key:
            f_int = grad_at
        else:
            force = resident.get('force')
            if force is None or force[0] != d_key:
                force = resident['force'] = d_key, rod.gradient(x)
            f_int = force[1]
        located_row = resident.get('located')
        if located_row is None or located_row[0] != host.patch_key:
            ids, weights = host.locate(rod.rest)
            located_row = resident['located'] = host.patch_key, ids, weights, host.element_rows(ids)
        _, ids, weights, element_rows = located_row
        box_row = resident.get('box')
        if box_row is None or box_row[0] != box:
            index = _index(engine, rod.rest)
            outside = ~np.all((index >= lo) & (index < hi), axis=1)  # the locate convention: half-open box
            held = outside.copy()
            held[g.arc_ends] = True
            box_row = resident['box'] = box, held
        held = box_row[1]
        located = element_rows >= 0
        fraction = np.zeros(rod.m)
        if located.any():
            fraction[located] = _parenchyma_fraction_resident(engine, g, ids[located], host)
        rotation = np.broadcast_to(np.eye(3), (rod.m, 3, 3)).copy()
        if host.element_rotation is not None:
            rotation[located] = host.element_rotation[element_rows[located]]
        support = fraction[:, None] * np.einsum('mij,mj->mi', rotation, g.support)
        load = support.ravel() + k @ d.ravel() - f_int.ravel()
        contact_rows = _contacts(engine, g, x, capsules, boxes)
        tied = located & ~held & (g.tie_stiffness > 0.) & (fraction > 0.)
        contacts_by_path[name] = (offset, contact_rows, int(np.count_nonzero(~held & ~tied)))
        if contact_rows:
            extra = sparse.lil_matrix((3 * rod.m, 3 * rod.m))
            vector = np.zeros(3 * rod.m)
            for _, element, t, normal, depth in contact_rows:
                c = np.zeros(3 * rod.m)
                c[3 * element:3 * element + 3] = (1 - t) * normal
                c[3 * element + 3:3 * element + 6] = t * normal
                nz = np.flatnonzero(c)
                for i in nz:
                    for j in nz:
                        extra[i, j] += CONTACT_N_PER_MM * c[i] * c[j]
                vector += CONTACT_N_PER_MM * depth * c
            extra = extra.tocsr()
            k = k + extra
            load = load + extra @ d.ravel() + vector
            k = k + REGULARISATION_N_PER_MM * sparse.identity(3 * rod.m, format='csr')
        else:
            k = k_reg
        load = load + REGULARISATION_N_PER_MM * d.ravel()
        nodes = np.flatnonzero(tied)
        tie_parts.append((name, offset, nodes, ids[nodes], weights[nodes], g.tie_stiffness[nodes] * fraction[nodes]))
        tie_key.append((name, offset, nodes.tobytes(), tie_parts[-1][5].tobytes()))
        rests.append(rod.rest); displacements.append(d); matrices.append(k); rhs.append(load); fixed.append(held)
        offset += rod.m
    if not rests:
        return None
    tie_key = tuple(tie_key)
    cached = _vessel_ties_cache[0]
    if cached is not None and cached[0] == tie_key:
        ties = cached[1]
    else:
        labels = [f'{name}:{int(node)}' for name, _, nodes, _, _, _ in tie_parts for node in nodes]
        ties = seam.TieSet(np.concatenate([base + nodes for _, base, nodes, _, _, _ in tie_parts]),
                           np.concatenate([part[3] for part in tie_parts]),
                           np.concatenate([part[4] for part in tie_parts]).reshape(-1, 8),
                           np.concatenate([part[5] for part in tie_parts]), False, tags=labels)
        _vessel_ties_cache[0] = tie_key, ties
    cached = _vessel_matrix_cache[0]
    if cached is not None and len(cached[0]) == len(matrices) and all(a is b for a, b in zip(cached[0], matrices)):
        stiffness = cached[1]
    else:
        stiffness = sparse.block_diag(matrices, format='csr')
        _vessel_matrix_cache[0] = tuple(matrices), stiffness
    block = seam.Block(np.concatenate(rests), np.concatenate(displacements), stiffness,
                       np.concatenate(rhs), ties, np.concatenate(fixed))
    block.embedded_contacts = contacts_by_path
    return block


def mechanics_commit(engine, host, block, displacement, report):
    if 'tieArrays' not in report or reference_paths.use_reference('vessel-block'):
        return _mechanics_commit_reference(engine, host, block, displacement, report)
    state = engine.state[FIELD]
    geometry = _geometry(engine)
    arrays = report['tieArrays']
    tie_nodes, tie_tied, tie_forces = arrays['nodes'], arrays['tied'], arrays['forceN']
    summary = {}
    offset = 0
    for key, name, row, rod_row in _rods(state):
        g = geometry[key]
        rod = g.rod
        d = np.asarray(displacement[offset:offset + rod.m], float)
        previous = np.asarray(rod_row['displacement'], float)
        x = rod.rest + d
        rod_row['displacement'] = d.tolist()
        at = None if rod_row['tangentAtMm'] is None else np.asarray(rod_row['tangentAtMm'], float)
        if at is None or np.abs(d - at).max() > TANGENT_REFRESH_MM:
            rod_row['tangentAtMm'] = d.tolist()
        stretch = rod.stretch(x) / rod.prestretch
        tension = rod.tension(x)
        mine = (tie_nodes >= offset) & (tie_nodes < offset + rod.m)
        forces = tie_forces[mine & tie_tied].reshape(-1, 3)
        released = int(np.count_nonzero(mine & ~tie_tied))
        _, contact_rows, unsupported = block.embedded_contacts[key]
        contact_force = 0.
        for hand, element, t, normal, depth in contact_rows:
            moved = (1 - t) * (d[element] - previous[element]) + t * (d[element + 1] - previous[element + 1])
            contact_force += CONTACT_N_PER_MM * max(0., depth - float(normal @ moved))
        row['contactDoseNs'] = float(row['contactDoseNs'] + contact_force * host.dt)
        row['peakStretchFromInSitu'] = float(max(row['peakStretchFromInSitu'], stretch.max()))
        summary[key] = {'tiedNodes': int(len(forces)), 'releasedTies': released, 'unsupportedNodes': unsupported,
                         'heldNodes': int(np.count_nonzero(block.fixed[offset:offset + rod.m])),
                         'tieForceSumN': forces.sum(axis=0).tolist() if len(forces) else [0., 0., 0.],
                         'maxTieForceN': float(np.linalg.norm(forces, axis=1).max(initial=0.)),
                         'maxDisplacementMm': float(np.linalg.norm(d, axis=1).max()),
                         'maxStrainFromInSitu': float(stretch.max() - 1.), 'minStrainFromInSitu': float(stretch.min() - 1.),
                         'maxTensionN': float(tension.max()), 'minTensionN': float(tension.min()),
                         'contactForceN': float(contact_force)}
        _rod_summary(summary, key, name, row, rod_row, g, d, tension)
        _consequences(engine, name, row, g, x, stretch, contact_rows, rod_row)
        offset += rod.m
    state['lastTick'] = summary


def _rod_summary(summary, key, name, row, rod_row, g, d, tension):
    """A whole rod reports under its path name; a split path reports its stumps under ``segments``."""
    if rod_row is row:
        return
    entry = summary.pop(key)
    entry.update(_cut_report(g, rod_row, row, d, tension))
    path = summary.setdefault(name, {'cutAtMm': row['cutAtMm'], 'segments': []})
    path['segments'].append(entry)


def _mechanics_block_reference(engine, host):
    from . import surgical_mechanics_coupling as seam

    split_cut_rods(engine)
    state = engine.state[FIELD]
    geometry = _geometry(engine)
    lo, hi = _box_index(engine)
    rests, displacements, matrices, rhs, fixed, ties = [], [], [], [], [], []
    offset = 0
    contacts_by_path = {}
    for name, _, _, row in _rods(state):
        g = geometry[name]
        rod = g.rod
        d = np.asarray(row['displacement'], float)
        x = rod.rest + d
        at = d if row['tangentAtMm'] is None else np.asarray(row['tangentAtMm'], float)
        _, _, ka, kb = rod.internal(rod.rest + at)
        k = rod.tangent(ka, kb, projected=True)
        _, f_int, _, _ = rod.internal(x)
        ids, weights = host.locate(rod.rest)
        element_rows = host.element_rows(ids)
        index = _index(engine, rod.rest)
        outside = ~np.all((index >= lo) & (index < hi), axis=1)  # the locate convention: half-open box
        held = outside.copy()
        held[g.arc_ends] = True
        located = element_rows >= 0
        fraction = np.zeros(rod.m)
        if located.any():
            fraction[located] = _parenchyma_fraction(engine, ids[located], host)
        rotation = np.broadcast_to(np.eye(3), (rod.m, 3, 3)).copy()
        if host.element_rotation is not None:
            rotation[located] = host.element_rotation[element_rows[located]]
        support = fraction[:, None] * np.einsum('mij,mj->mi', rotation, g.support)
        load = support.ravel() + k @ d.ravel() - f_int.ravel()
        contact_rows = _contacts(engine, g, x)
        tied = located & ~held & (g.tie_stiffness > 0.) & (fraction > 0.)
        contacts_by_path[name] = (offset, contact_rows, int(np.count_nonzero(~held & ~tied)))
        if contact_rows:
            extra = sparse.lil_matrix((3 * rod.m, 3 * rod.m))
            vector = np.zeros(3 * rod.m)
            for _, element, t, normal, depth in contact_rows:
                c = np.zeros(3 * rod.m)
                c[3 * element:3 * element + 3] = (1 - t) * normal
                c[3 * element + 3:3 * element + 6] = t * normal
                nz = np.flatnonzero(c)
                for i in nz:
                    for j in nz:
                        extra[i, j] += CONTACT_N_PER_MM * c[i] * c[j]
                vector += CONTACT_N_PER_MM * depth * c
            extra = extra.tocsr()
            k = k + extra
            load = load + extra @ d.ravel() + vector
        k = k + REGULARISATION_N_PER_MM * sparse.identity(3 * rod.m, format='csr')
        load = load + REGULARISATION_N_PER_MM * d.ravel()
        for node in np.flatnonzero(tied):
            ties.append(seam.Tie(offset + int(node), int(ids[node]), tuple(float(w) for w in weights[node]),
                                 float(g.tie_stiffness[node] * fraction[node]), False, f'{name}:{int(node)}'))
        rests.append(rod.rest); displacements.append(d); matrices.append(k); rhs.append(load); fixed.append(held)
        offset += rod.m
    if not rests:
        return None
    block = seam.Block(np.concatenate(rests), np.concatenate(displacements), sparse.block_diag(matrices, format='csr'),
                       np.concatenate(rhs), ties, np.concatenate(fixed))
    block.embedded_contacts = contacts_by_path
    return block


def _mechanics_commit_reference(engine, host, block, displacement, report):
    state = engine.state[FIELD]
    geometry = _geometry(engine)
    tie_rows = {}
    for entry in report['ties']:
        name = entry['tag'].rsplit(':', 1)[0]
        tie_rows.setdefault(name, []).append(entry)
    summary = {}
    offset = 0
    for key, name, row, rod_row in _rods(state):
        g = geometry[key]
        rod = g.rod
        d = np.asarray(displacement[offset:offset + rod.m], float)
        previous = np.asarray(rod_row['displacement'], float)
        x = rod.rest + d
        rod_row['displacement'] = d.tolist()
        at = None if rod_row['tangentAtMm'] is None else np.asarray(rod_row['tangentAtMm'], float)
        if at is None or np.abs(d - at).max() > TANGENT_REFRESH_MM:
            rod_row['tangentAtMm'] = d.tolist()
        stretch = rod.stretch(x) / rod.prestretch
        tension = rod.tension(x)
        entries = tie_rows.get(key, [])
        forces = np.array([e['forceN'] for e in entries if e['status'] == 'tied']).reshape(-1, 3)
        released = sum(e['status'] == 'released' for e in entries)
        _, contact_rows, unsupported = block.embedded_contacts[key]
        contact_force = 0.
        for hand, element, t, normal, depth in contact_rows:
            moved = (1 - t) * (d[element] - previous[element]) + t * (d[element + 1] - previous[element + 1])
            contact_force += CONTACT_N_PER_MM * max(0., depth - float(normal @ moved))
        row['contactDoseNs'] = float(row['contactDoseNs'] + contact_force * host.dt)
        row['peakStretchFromInSitu'] = float(max(row['peakStretchFromInSitu'], stretch.max()))
        summary[key] = {'tiedNodes': int(len(forces)), 'releasedTies': int(released), 'unsupportedNodes': unsupported,
                         'heldNodes': int(np.count_nonzero(block.fixed[offset:offset + rod.m])),
                         'tieForceSumN': forces.sum(axis=0).tolist() if len(forces) else [0., 0., 0.],
                         'maxTieForceN': float(np.linalg.norm(forces, axis=1).max(initial=0.)),
                         'maxDisplacementMm': float(np.linalg.norm(d, axis=1).max()),
                         'maxStrainFromInSitu': float(stretch.max() - 1.), 'minStrainFromInSitu': float(stretch.min() - 1.),
                         'maxTensionN': float(tension.max()), 'minTensionN': float(tension.min()),
                         'contactForceN': float(contact_force)}
        _rod_summary(summary, key, name, row, rod_row, g, d, tension)
        _consequences(engine, name, row, g, x, stretch, contact_rows, rod_row)
        offset += rod.m
    state['lastTick'] = summary


def _consequences(engine, name, row, g, x, stretch, contact_rows, rod_row=None):
    """Axial strain and support into the vascular graph; over-stretch or contact dose open the existing breach.

    The contact dose is the path's; the wound is the rod's (each stump of a split path has its own).
    """
    wound_row = row if rod_row is None else rod_row
    from . import surgical_vascular_graph as graph
    from . import surgical_vessel_lumen as lumen

    section = g.section
    edge = section.row['flowEdgeId']
    arc = section.row['hydraulicArcMm']
    lengths = g.rod.length
    if edge is not None and graph.enabled(engine) and arc is not None:
        s = graph.initialize(engine)
        edge_row = s['edges'][edge]
        mid = (g.node_stations[:-1] + g.node_stations[1:]) / 2.
        inside = (mid >= arc[0]) & (mid <= arc[1])
        if edge_row['cutFace'] is None and inside.any():
            extension = np.maximum(0., stretch[inside] - 1.)
            # The existing stretch law of the graph: Poiseuille at constant lumen volume per span.
            edge_row['axialStrain'] = float(extension.max())
            edge_row['stretchResistanceRatio'] = float(lengths[inside] @ (1 + extension) ** 3 / lengths[inside].sum())
            edge_row['peakAxialStrain'] = max(edge_row.get('peakAxialStrain', 0.), edge_row['axialStrain'])
            edge_row['embeddedRodModel'] = SCHEMA
    if wound_row['wound'] is not None:
        return
    cause = None
    if stretch.max() >= g.failure:
        element = int(np.argmax(stretch))
        cause = 'axial-overstretch'
        normal = None
    else:
        profile = engine.scene.properties.get('tissuePhysicsV2', {}).get('vessel') or {}
        threshold = profile.get('mechanicalDoseNs')
        if threshold is not None and contact_rows and row['contactDoseNs'] >= threshold:
            hand, element, t, normal, depth = max(contact_rows, key=lambda r: r[4])
            cause = 'wall-contact-dose'
    if cause is None:
        return
    station = float((g.node_stations[element] + g.node_stations[element + 1]) / 2.)
    wound_row['wound'] = {'cause': cause, 'stationMm': station, 'element': element,
                          'stretchFromInSitu': float(stretch[element]), 'contactDoseNs': row['contactDoseNs'],
                          'flowStatus': 'unknown'}
    opened = _lateral_breach(engine, section, station, x, g, element, normal)
    if opened is not None:
        wound_row['wound'].update(opened)


def _lateral_breach(engine, section, station_mm, x, g, element, normal):
    """Open the existing lumen lateral breach and its graph port at a station (the blade law's record and leak)."""
    from . import surgical_vascular_graph as graph
    from . import surgical_vessel_lumen as lumen

    name = section.row['id']
    state = engine.state[lumen.PROPERTY]
    if (not section.cut_authority or name in state['cuts'] or name in state.get('lateralBreaches', {})
            or lumen._lost_wall_owners(engine, section)):
        return None
    stations = _stations(section.points)
    i = int(np.clip(np.searchsorted(stations, station_mm) - 1, 0, len(stations) - 2))
    fraction = float((station_mm - stations[i]) / max(stations[i + 1] - stations[i], 1e-12))
    tangent = x[element + 1] - x[element]
    tangent = tangent / np.linalg.norm(tangent)
    if normal is None:
        reference = np.eye(3)[int(np.argmin(np.abs(tangent)))]
        normal = np.cross(tangent, reference)
    normal = np.asarray(normal, float) - (np.asarray(normal, float) @ tangent) * tangent
    normal /= np.linalg.norm(normal)
    radius = float((1 - fraction) * section.radii[i] + fraction * section.radii[i + 1])
    thickness = float(section.row['wallThicknessMm'])
    breach = {'station': {'segmentIndex': i, 'fraction': fraction}, 'stationMm': float(station_mm),
              'tangentRasUnit': tangent.tolist(),
              'rimOffsetsMm': [(radius * normal).tolist(), ((radius + thickness) * normal).tolist()],
              'openingRadiusMm': min(lumen.BREACH_RADIUS_MM, .2 * radius)}
    centre = (1 - fraction) * section.points[i] + fraction * section.points[i + 1]
    owners = sorted(section.owners)
    breach['cell'] = owners[int(np.argmin(np.linalg.norm(engine.scene.points(owners) - centre, axis=1)))]
    if breach['cell'] in engine._protected_ids:
        from .surgical_injury import protected
        protected(engine, 'PROTECTED_STRUCTURE: embedded vessel wall injury', [breach['cell']], 'world')
    state.setdefault('lateralBreaches', {})[name] = breach
    inside, outside, opening = lumen._opening(engine, section)
    arc = section.row['hydraulicArcMm']
    margin = lumen.CUT_GAP_MM * .5 + opening
    known = arc is not None and arc[0] + margin < station_mm < arc[1] - margin and section.row['flowEdgeId'] is not None
    if known:
        upstream = lumen.axial_resistance(section.points, section.radii, arc[0], station_mm)
        downstream = lumen.axial_resistance(section.points, section.radii, station_mm, arc[1])
        effective = opening * lumen.BREACH_HYDRAULIC_RADIUS_FRACTION
        leak = math.pi * effective ** 4 / (8. * lumen.ASSUMED_VISCOSITY_PA_S * np.linalg.norm(outside - inside))
        graph.open_lateral_port(engine, section.row['flowEdgeId'], name, breach['cell'], upstream, downstream, float(leak))
    return {'sourceCell': int(breach['cell']), 'flowStatus': 'assumed-research' if known else 'unknown'}


def node_displacement_at(engine, name, stations):
    """Rod displacement interpolated at arc stations of a lumen path; None outside the embedded arc."""
    row = engine.state[FIELD]['paths'].get(name)
    if row is None:
        return None
    stations = np.asarray(stations, float)
    a, b = row['arcMm']
    inside = (stations >= a) & (stations <= b)
    out = np.zeros((len(stations), 3))
    rods = row['segments'] if 'segments' in row else [row]
    for i, rod_row in enumerate(rods):
        lo, hi = rod_row['arcMm']
        d = np.asarray(rod_row['displacement'], float)
        nodes = np.linspace(lo, hi, len(d))
        # A station exactly at a cut belongs to the first stump.
        mine = (stations <= hi) if i == 0 else (stations > lo)
        if i + 1 < len(rods):
            mine &= stations <= hi
        out[mine] = np.column_stack([np.interp(stations[mine], nodes, d[:, k]) for k in range(3)])
    return out, inside


def view(engine):
    """Additive renderer fields (see the VESSEL-MEMBRANE-FOR-RENDERER contract)."""
    if FIELD not in engine.state:
        return None
    state = engine.state[FIELD]
    geometry = _geometry(engine)
    paths = []
    for key, name, row, rod_row in _rods(state):
        g = geometry[key]
        d = np.asarray(rod_row['displacement'], float)
        x = g.rod.rest + d
        entry = {'id': name, 'kind': row['kind'], 'arcMm': list(rod_row['arcMm']),
                 'restRasMm': g.rod.rest.tolist(), 'displacementMm': d.tolist(),
                 'lumenRadiiMm': g.radius.tolist(), 'outerRadiiMm': g.outer.tolist(),
                 'strainFromInSitu': (g.rod.stretch(x) / g.rod.prestretch - 1.).tolist(),
                 'tensionN': g.rod.tension(x).tolist(),
                 'contactDoseNs': row['contactDoseNs'], 'wound': rod_row['wound']}
        if rod_row is not row:   # one entry per stump of a path split at a lumen cut (rodSplitRevision)
            entry.update(segment=key, cutAtMm=row['cutAtMm'])
        paths.append(entry)
    return {'schema': SCHEMA, 'revision': REVISION, 'frame': 'local Hex8 displacement; RAS = rest + scenario shift + '
            'displacement, as for the lumen', 'paths': paths, 'lastTick': state['lastTick']}
