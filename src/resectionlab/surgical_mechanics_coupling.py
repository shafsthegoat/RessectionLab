"""Coupling seam of tissue mechanics revision 4: other structures in the same solve.

A structure owner (vessel rods, membrane sheets) declares its structure with a
replayed action that calls :func:`declare`. Every world tick revision 4 imports
the declared module, asks it for a :class:`Block` (auxiliary nodes, their own
stiffness and right-hand side, and penalty :class:`Tie` couplings to host Hex8
points), assembles every block into the one monolithic system and hands back
the solved auxiliary displacement and the tie forces through the module's
``mechanics_commit``. Assembly order is the sorted structure name. Each
structure keeps its own state field; the host never writes it.

The contract is ``testcases/outputs/engine-continuation-20261203/contracts/
MECHANICS-COUPLING-SEAM.md`` (git-ignored working copy) and the "Coupling
seam" part of docs/surgical-physics-v2.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import importlib
import re

import numpy as np
from scipy import sparse

SCHEMA = 'resectionlab.mechanics-coupling.v1'
FIELD = 'tissueMechanicsV3'
_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')
_MODULE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$')


@dataclass(frozen=True)
class Tie:
    """Isotropic penalty tie of auxiliary node ``node`` to a host point."""
    node: int
    element_id: int
    weights: tuple
    stiffness_n_per_mm: float
    scale_by_retained: bool = True
    tag: str = ''


@dataclass
class Block:
    """One structure's contribution for one world tick (units mm, N)."""
    rest_ras: np.ndarray
    displacement: np.ndarray
    stiffness: object
    rhs: np.ndarray
    ties: list = field(default_factory=list)
    fixed: np.ndarray | None = None
    internal_force: object = None

    def check(self):
        k = len(self.rest_ras)
        if (np.shape(self.rest_ras) != (k, 3) or np.shape(self.displacement) != (k, 3)
                or self.stiffness.shape != (3 * k, 3 * k) or np.shape(self.rhs) != (3 * k,)
                or self.fixed is not None and np.shape(self.fixed) != (k,)):
            raise ValueError('MECHANICS_COUPLING_BLOCK_SHAPE')
        if not (np.isfinite(self.displacement).all() and np.isfinite(self.rhs).all()):
            raise ValueError('MECHANICS_COUPLING_BLOCK_NOT_FINITE')
        for tie in self.ties:
            w = np.asarray(tie.weights, float)
            if (not 0 <= tie.node < k or w.shape != (8,) or not np.isfinite(w).all()
                    or abs(w.sum() - 1.) > 1e-9 or not tie.stiffness_n_per_mm > 0.):
                raise ValueError('MECHANICS_COUPLING_TIE_INVALID')
        return k


class HostView:
    """Read-only facts about the current Hex8 patch for coupled structures."""

    def __init__(self, scene, model, data, displacement, dt, fraction):
        self.scene = scene
        self.dt = float(dt)
        self.element_ids = np.asarray(data['globalElementIds'], np.int64)
        self._order = np.argsort(self.element_ids, kind='stable')
        self._sorted = self.element_ids[self._order]
        self.element_nodes = model.elements
        self.element_fraction = np.asarray(fraction, float)
        self.node_rest_ras = model.nodes + data['centre_mm']
        self.host_displacement = np.asarray(displacement, float).reshape(-1, 3)
        self._data = data
        # Lagged polar rotation of each element (e, 3, 3), identical to the host's corotation.
        self.element_rotation = None

    def element_rows(self, ids):
        """Row of each global element id in this patch, -1 where absent."""
        ids = np.asarray(ids, np.int64)
        rows = np.full(ids.shape, -1, np.int64)
        if not len(self._sorted):
            return rows
        at = np.searchsorted(self._sorted, ids).clip(0, len(self._sorted) - 1)
        hit = self._sorted[at] == ids
        rows[hit] = self._order[at[hit]]
        return rows

    def locate(self, points_ras):
        """(global element ids, trilinear weights (m, 8)) of points; id -1 outside retained elements."""
        from .surgical_tissue_mechanics_v3 import _corner_weights
        d = self._data
        points = np.asarray(points_ras, float).reshape(-1, 3)
        index = points @ self.scene.inverse[:3, :3].T + self.scene.inverse[:3, 3]
        rel = (index - d['origin'] + .5) / d['s']
        e_ijk = np.floor(rel).astype(np.int64)
        inside = np.all((e_ijk >= 0) & (e_ijk < d['blocks']), axis=1)
        rows = np.full(len(points), -1, np.int64)
        rows[inside] = d['element_index'][tuple(e_ijk[inside].T)]
        ids = np.where(rows >= 0, self.element_ids[rows.clip(0)], -1)
        return ids, _corner_weights(rel - e_ijk)


def declare(engine, name, module):
    """Register a coupled structure by name and provider module (call from a replayed action)."""
    state = engine.state.get(FIELD)
    if state is None or state['declaration'].get('revision') != 4:
        raise ValueError('MECHANICS_COUPLING_REQUIRES_TISSUE_MECHANICS_REVISION_4')
    if type(name) is not str or not _NAME.match(name) or type(module) is not str or not _MODULE.match(module):
        raise ValueError('MECHANICS_COUPLING_INVALID_DECLARATION')
    if name in engine.state and name != FIELD and not isinstance(engine.state[name], (dict, list)):
        raise ValueError('MECHANICS_COUPLING_INVALID_DECLARATION')
    provider = importlib.import_module(module)
    if not callable(getattr(provider, 'mechanics_block', None)) or not callable(getattr(provider, 'mechanics_commit', None)):
        raise ValueError('MECHANICS_COUPLING_PROVIDER_INCOMPLETE')
    coupled = state.setdefault('coupled', {})
    if name in coupled:
        raise ValueError('MECHANICS_COUPLING_ALREADY_DECLARED')
    coupled[name] = {'module': module}
    return {'kind': 'mechanics_structure_coupled', 'name': name, 'schema': SCHEMA}


def retire(engine, name):
    coupled = engine.state.get(FIELD, {}).get('coupled', {})
    if name not in coupled:
        raise ValueError('MECHANICS_COUPLING_NOT_DECLARED')
    del coupled[name]
    return {'kind': 'mechanics_structure_retired', 'name': name}


def gather(engine, host):
    """[(name, provider, block)] in sorted name order, blocks validated."""
    rows = []
    for name, entry in sorted(engine.state[FIELD].get('coupled', {}).items()):
        provider = importlib.import_module(entry['module'])
        block = provider.mechanics_block(engine, host)
        if block is None:
            continue
        block.check()
        rows.append((name, provider, block))
    return rows


def assemble(host, blocks, offset):
    """Block-diagonal structure stiffness, ties and right-hand side over the extended unknowns.

    ``offset`` is the number of host unknowns (3n). Returns (matrix (N, N) CSR,
    rhs (N - offset,), initial (N - offset,), fixed mask (N - offset,), ties) where
    ``ties`` lists (name, tie, host row or -1, scaled stiffness, release reason).
    """
    sizes = [3 * len(block.rest_ras) for _, _, block in blocks]
    total = offset + sum(sizes)
    rows, cols, vals = [], [], []
    rhs, initial, fixed, ties = [], [], [], []
    start = offset
    for (name, _, block), size in zip(blocks, sizes, strict=True):
        stiffness = sparse.coo_matrix(block.stiffness)
        rows.append(stiffness.row + start); cols.append(stiffness.col + start); vals.append(stiffness.data)
        rhs.append(np.asarray(block.rhs, float)); initial.append(np.asarray(block.displacement, float).ravel())
        mask = np.zeros(len(block.rest_ras), bool) if block.fixed is None else np.asarray(block.fixed, bool)
        fixed.append(np.repeat(mask, 3))
        tie_rows = host.element_rows([tie.element_id for tie in block.ties])
        for tie, row in zip(block.ties, tie_rows, strict=True):
            k = float(tie.stiffness_n_per_mm)
            reason = None
            if row < 0:
                reason = 'host-absent'
            else:
                fraction = float(host.element_fraction[row])
                if fraction <= 0.:
                    reason = 'host-emptied'
                elif tie.scale_by_retained:
                    k *= fraction
            ties.append((name, tie, int(row), k, reason, start))
            if reason is not None:
                continue
            w = np.asarray(tie.weights, float)
            nodes = host.element_nodes[row]
            # g = [-w_i e_d at host node i, +e_d at aux node]; K += k g g^T for d = x, y, z.
            for d in range(3):
                index = np.concatenate([3 * nodes + d, [start + 3 * tie.node + d]])
                coefficient = np.concatenate([-w, [1.]])
                rows.append(np.repeat(index, len(index))); cols.append(np.tile(index, len(index)))
                vals.append(k * np.outer(coefficient, coefficient).ravel())
        start += size
    if rows:
        matrix = sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                                   shape=(total, total)).tocsr()
    else:
        matrix = sparse.csr_matrix((total, total))
    def cat(parts):
        return np.concatenate(parts) if parts else np.zeros(0)
    return matrix, cat(rhs), cat(initial), cat(fixed).astype(bool), ties


def commit(engine, host, blocks, ties, solution, offset, stopped):
    """Hand each structure its solved displacement and tie report."""
    start = offset
    host_u = solution[:offset].reshape(-1, 3)
    for name, provider, block in blocks:
        k = len(block.rest_ras)
        aux = solution[start:start + 3 * k].reshape(k, 3)
        report = {'ties': [], 'stoppedNodes': np.flatnonzero(stopped[start:start + 3 * k:3]).tolist()
                  if stopped is not None else []}
        for owner, tie, row, stiffness, reason, base in ties:
            if owner != name:
                continue
            entry = {'tag': tie.tag, 'node': tie.node, 'elementId': int(tie.element_id)}
            if reason is not None:
                entry.update(status='released', reason=reason, forceN=[0., 0., 0.])
            else:
                host_point = np.asarray(tie.weights, float) @ host_u[host.element_nodes[row]]
                force = -stiffness * (aux[tie.node] - host_point)
                entry.update(status='tied', forceN=force.tolist())
            report['ties'].append(entry)
        provider.mechanics_commit(engine, host, block, aux.copy(), report)
        start += 3 * k
