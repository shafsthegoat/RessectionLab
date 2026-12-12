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

Speed (identical results). A provider may hand its ties as a :class:`TieSet`
(arrays, the same semantics as a list of :class:`Tie`) and declare
``MECHANICS_REPORT_ARRAYS = True`` to receive the tie report as arrays.
``assemble`` then builds the same COO entries in the same order with array
operations and keeps the assembled matrix while its exact inputs (block
matrices, tie arrays, host rows, element nodes and retained fractions) are
unchanged byte for byte. ``RESECTIONLAB_REFERENCE_PATHS=coupling-assemble``
selects the original per-tie loops.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import importlib
import re

import numpy as np
from scipy import sparse

from . import reference_paths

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
        if isinstance(self.ties, TieSet) and not reference_paths.use_reference('coupling-assemble'):
            self.ties.check(k)
            return k
        for tie in self.ties:
            w = np.asarray(tie.weights, float)
            if (not 0 <= tie.node < k or w.shape != (8,) or not np.isfinite(w).all()
                    or abs(w.sum() - 1.) > 1e-9 or not tie.stiffness_n_per_mm > 0.):
                raise ValueError('MECHANICS_COUPLING_TIE_INVALID')
        return k


def _frozen(values, dtype):
    array = np.array(values, dtype=dtype)  # a private copy
    array.flags.writeable = False
    return array


class TieSet:
    """Isotropic penalty ties of one block as arrays: element ``i`` is ``Tie(node[i], element_id[i],
    tuple(weights[i]), stiffness[i], scale_by_retained[i], tags[i])``.

    Immutable. ``tags`` may be given lazily as ``tag_fn(i)``; iteration yields :class:`Tie` objects.
    """

    def __init__(self, nodes, element_ids, weights, stiffness, scale_by_retained, tags=None, tag_fn=None):
        self.nodes = _frozen(nodes, np.int64).reshape(-1)
        count = len(self.nodes)
        self.element_ids = _frozen(element_ids, np.int64).reshape(count)
        self.weights = _frozen(weights, float).reshape(count, -1) if count else _frozen(np.zeros((0, 8)), float)
        self.stiffness = _frozen(stiffness, float).reshape(count)
        self.scale_by_retained = _frozen(np.broadcast_to(np.asarray(scale_by_retained, bool), (count,)), bool)
        self._tags = None if tags is None else list(tags)
        self._tag_fn = tag_fn
        self._ties = None
        self._checked = None
        self.key = b''.join(a.tobytes() for a in (self.nodes, self.element_ids, self.weights, self.stiffness,
                                                  self.scale_by_retained)) + repr(self.weights.shape).encode()

    def __len__(self):
        return len(self.nodes)

    @property
    def tags(self):
        if self._tags is None:
            self._tags = [self._tag_fn(i) for i in range(len(self.nodes))] if self._tag_fn else [''] * len(self.nodes)
        return self._tags

    def __iter__(self):
        if self._ties is None:
            tags = self.tags
            self._ties = [Tie(int(node), int(element), tuple(float(w) for w in weights), float(k), bool(scale), tag)
                          for node, element, weights, k, scale, tag in zip(
                              self.nodes, self.element_ids, self.weights, self.stiffness, self.scale_by_retained, tags,
                              strict=True)]
        return iter(self._ties)

    def check(self, k):
        """The checks of :meth:`Block.check` on every tie, vectorised (same tolerance)."""
        if self._checked == k:
            return
        w = self.weights
        if len(self.nodes) and (np.any((self.nodes < 0) | (self.nodes >= k)) or w.shape[1] != 8
                                or not np.isfinite(w).all() or np.any(np.abs(w.sum(axis=1) - 1.) > 1e-9)
                                or not np.all(self.stiffness > 0.)):
            raise ValueError('MECHANICS_COUPLING_TIE_INVALID')
        self._checked = k


class HostView:
    """Read-only facts about the current Hex8 patch for coupled structures.

    On a fracture patch (``fractureRevision``: the build data has ``pieceKeys``) element ids are the
    unique piece ids (``pieceElementIds``: a whole block keeps its global id, a piece of a split block
    is negative) and :meth:`locate` hosts a point in the piece that holds its sub-sample; a point in a
    cut gap has no host. Without fracture every value is the one of the whole-block patch.
    """

    def __init__(self, scene, model, data, displacement, dt, fraction):
        self.scene = scene
        self.dt = float(dt)
        self.element_ids = np.asarray(data.get('pieceElementIds', data['globalElementIds']), np.int64)
        self._order = np.argsort(self.element_ids, kind='stable')
        self._sorted = self.element_ids[self._order]
        self.element_nodes = model.elements
        self.element_fraction = np.asarray(fraction, float)
        self.node_rest_ras = model.nodes + data['centre_mm']
        self.host_displacement = np.asarray(displacement, float).reshape(-1, 3)
        self._data = data
        # Lagged polar rotation of each element (e, 3, 3), identical to the host's corotation.
        self.element_rotation = None
        self._patch_key = None

    @property
    def patch_key(self):
        """Exact key of everything :meth:`locate` and :meth:`element_rows` read (scene, box, element map)."""
        if self._patch_key is None:
            d = self._data
            parts = [np.asarray(d['origin']), np.asarray(d['s']), np.asarray(d['blocks']),
                     np.asarray(d['element_index']), self.element_ids, np.asarray(self.scene.inverse)]
            if 'pieceKey' in d:
                parts.append(np.frombuffer(d['pieceKey'], np.uint8))
            self._patch_key = (self.scene.identity,) + tuple((a.dtype.str, a.shape, a.tobytes()) for a in parts)
        return self._patch_key

    @property
    def piece_base(self):
        """m^3 of the piece id code ``-(gid * m^3 + anchor + 1)`` on a fracture patch, else None."""
        labels = self._data.get('pieceLabels')
        return next(iter(labels.values())).shape[0] ** 3 if labels else None

    def block_ids(self, ids):
        """Global block id of each element id (a piece id decoded to its block; -1 stays -1)."""
        ids = np.asarray(ids, np.int64)
        base = self.piece_base
        if base is None:
            return ids
        return np.where(ids < -1, (-ids - 1) // base, ids)

    def element_rows(self, ids):
        """Row of each element id (global, or piece id on a fracture patch) in this patch, -1 where absent."""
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
        if 'pieceKeys' in d:
            from .surgical_tissue_mechanics_v3 import split_piece_rows, split_tables
            rows[inside] = split_piece_rows(split_tables(d), rows[inside], (rel - e_ijk)[inside], void='none')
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


def _arrays_path(blocks):
    return (not reference_paths.use_reference('coupling-assemble')
            and all(isinstance(block.ties, TieSet) for _, _, block in blocks))


def assemble(host, blocks, offset):
    """Block-diagonal structure stiffness, ties and right-hand side over the extended unknowns.

    ``offset`` is the number of host unknowns (3n). Returns (matrix (N, N) CSR,
    rhs (N - offset,), initial (N - offset,), fixed mask (N - offset,), ties) where
    ``ties`` lists (name, tie, host row or -1, scaled stiffness, release reason).
    The matrix may be shared with later calls: callers must not modify it.
    """
    if not _arrays_path(blocks):
        return _assemble_reference(host, blocks, offset)
    rhs, initial, fixed = [], [], []
    for _, _, block in blocks:
        rhs.append(np.asarray(block.rhs, float)); initial.append(np.asarray(block.displacement, float).ravel())
        mask = np.zeros(len(block.rest_ras), bool) if block.fixed is None else np.asarray(block.fixed, bool)
        fixed.append(np.repeat(mask, 3))
    matrix, ties = _assembled(host, blocks, offset)

    def cat(parts):
        return np.concatenate(parts) if parts else np.zeros(0)
    return matrix, cat(rhs), cat(initial), cat(fixed).astype(bool), ties


class _TieRows(list):
    """The ``ties`` list of :func:`assemble`, with the per-block arrays :func:`commit` reads."""
    arrays = ()


_assembled_cache = [None]  # (key, matrix, ties) of the last assembly: a pure function of the key


def _stiffness_key(stiffness):
    if sparse.issparse(stiffness) and stiffness.format == 'csr':
        parts = (stiffness.indptr, stiffness.indices, stiffness.data)
    else:
        coo = sparse.coo_matrix(stiffness)
        parts = (coo.row, coo.col, coo.data)
    return (stiffness.shape,) + tuple((a.dtype.str, a.tobytes()) for a in parts)


def _assembled(host, blocks, offset):
    """(matrix, ties) of :func:`_assemble_reference`, from the same COO entries in the same order."""
    tie_rows = []
    key = [offset]
    for name, _, block in blocks:
        ties = block.ties
        rows = host.element_rows(ties.element_ids)
        at = rows.clip(0)
        fraction = np.asarray(host.element_fraction, float)[at] if len(rows) else np.zeros(0)
        nodes = np.asarray(host.element_nodes)[at] if len(rows) else np.zeros((0, 8), np.int64)
        tie_rows.append((rows, fraction, nodes))
        key.append((name, len(block.rest_ras), _stiffness_key(block.stiffness), ties.key, rows.tobytes(),
                    fraction.tobytes(), nodes.dtype.str, nodes.tobytes()))
    key = tuple(key)
    cached = _assembled_cache[0]
    if cached is not None and cached[0] == key:
        return cached[1], cached[2]
    sizes = [3 * len(block.rest_ras) for _, _, block in blocks]
    total = offset + sum(sizes)
    rows_coo, cols_coo, vals = [], [], []
    out = _TieRows()
    arrays = []
    start = offset
    for (name, _, block), size, (rows, fraction, nodes) in zip(blocks, sizes, tie_rows, strict=True):
        stiffness = sparse.coo_matrix(block.stiffness)
        rows_coo.append(stiffness.row + start); cols_coo.append(stiffness.col + start); vals.append(stiffness.data)
        ties = block.ties
        k = ties.stiffness.copy()
        absent = rows < 0
        emptied = ~absent & (fraction <= 0.)
        scaled = ~absent & ~emptied & ties.scale_by_retained
        k[scaled] = k[scaled] * fraction[scaled]
        active = ~absent & ~emptied
        reasons = np.where(absent, 'host-absent', np.where(emptied, 'host-emptied', ''))
        for tie, row, stiffness_k, reason in zip(ties, rows.tolist(), k.tolist(), reasons.tolist(), strict=True):
            out.append((name, tie, row, stiffness_k, reason or None, start))
        if active.any():
            w = ties.weights[active]
            host_nodes = nodes[active]
            aux = start + 3 * ties.nodes[active]
            index = np.empty((len(w), 3, 9), np.result_type(host_nodes.dtype, np.int64))
            for d in range(3):
                index[:, d, :8] = 3 * host_nodes + d
                index[:, d, 8] = aux + d
            coefficient = np.concatenate([-w, np.ones((len(w), 1))], axis=1)
            outer = k[active][:, None, None] * (coefficient[:, :, None] * coefficient[:, None, :])
            rows_coo.append(np.repeat(index, 9, axis=2).ravel())
            cols_coo.append(np.tile(index, (1, 1, 9)).ravel())
            vals.append(np.broadcast_to(outer[:, None], (len(w), 3, 9, 9)).ravel())
        arrays.append((rows, k, active, nodes))
        start += size
    if rows_coo:
        matrix = sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows_coo), np.concatenate(cols_coo))),
                                   shape=(total, total)).tocsr()
    else:
        matrix = sparse.csr_matrix((total, total))
    for part in (matrix.data, matrix.indices, matrix.indptr):
        part.flags.writeable = False
    out.arrays = tuple(arrays)
    _assembled_cache[0] = key, matrix, out
    return matrix, out


def commit(engine, host, blocks, ties, solution, offset, stopped):
    """Hand each structure its solved displacement and tie report.

    A provider with ``MECHANICS_REPORT_ARRAYS = True`` receives ``report['tieArrays']`` (``nodes``,
    ``tied`` mask, ``forceN`` (t, 3), ``tieSet``) instead of the per-tie ``report['ties']`` dicts.
    """
    if not _arrays_path(blocks) or not isinstance(ties, _TieRows) or len(ties.arrays) != len(blocks):
        return _commit_reference(engine, host, blocks, ties, solution, offset, stopped)
    start = offset
    host_u = solution[:offset].reshape(-1, 3)
    for (name, provider, block), (rows, k, active, nodes) in zip(blocks, ties.arrays, strict=True):
        count = len(block.rest_ras)
        aux = solution[start:start + 3 * count].reshape(count, 3)
        stopped_nodes = np.flatnonzero(stopped[start:start + 3 * count:3]).tolist() if stopped is not None else []
        tie_set = block.ties
        forces = np.zeros((len(tie_set), 3))
        if active.any():
            host_point = np.matmul(tie_set.weights[active][:, None, :], host_u[nodes[active]])[:, 0, :]
            forces[active] = (-k[active])[:, None] * (aux[tie_set.nodes[active]] - host_point)
        if getattr(provider, 'MECHANICS_REPORT_ARRAYS', False):
            report = {'stoppedNodes': stopped_nodes, 'tieArrays': {'nodes': tie_set.nodes, 'tied': active,
                                                                   'forceN': forces, 'tieSet': tie_set}}
        else:
            entries = []
            for tie, row, tied, force in zip(tie_set, rows.tolist(), active.tolist(), forces.tolist(), strict=True):
                entry = {'tag': tie.tag, 'node': tie.node, 'elementId': int(tie.element_id)}
                if tied:
                    entry.update(status='tied', forceN=force)
                else:
                    entry.update(status='released', reason='host-absent' if row < 0 else 'host-emptied',
                                 forceN=[0., 0., 0.])
                entries.append(entry)
            report = {'ties': entries, 'stoppedNodes': stopped_nodes}
        provider.mechanics_commit(engine, host, block, aux.copy(), report)
        start += 3 * count


def _assemble_reference(host, blocks, offset):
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


def _commit_reference(engine, host, blocks, ties, solution, offset, stopped):
    """The original per-tie report (``RESECTIONLAB_REFERENCE_PATHS=coupling-assemble``)."""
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
