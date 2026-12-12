"""Display-only description of the free liquid: gravity direction and per-pool free-surface level.

Nothing here changes engine state or state identities. The field is built from
the engine's whole fluid inventory, including liquid the operator cannot see,
so it is published under ``displayFieldPoolsV1`` for drawing and teaching only.
It is not an operator observation and no operator or driver may read it. A pool
is a 6-connected set of cells holding liquid. Its free-surface level is the
highest liquid centre along the upward direction (opposite gravity), offset by
the filled fraction of that top cell. Mixed fluid; its blood fraction is unknown.
"""
from __future__ import annotations

from collections import OrderedDict
import numpy as np

from . import reference_paths

MAX_POOL_CELLS = 20000
KEY = 'displayFieldPoolsV1'
_view_memo = OrderedDict()


def view(engine, identity):
    """The display field for one state identity (computed once per state)."""
    if 'patientPosition' not in engine.state:
        return {}
    key = (engine.scene.identity, identity)
    if key not in _view_memo:
        from .surgical_fluid_hydrostatic import view as fluid_bodies
        # ``fluidBodiesV2`` (fluid law revision 2 only): per-body records for drawing level pools.
        _view_memo[key] = {KEY: _pools(engine), **fluid_bodies(engine)}
        while len(_view_memo) > 8:
            _view_memo.popitem(last=False)
    else:
        _view_memo.move_to_end(key)
    import copy
    return copy.deepcopy(_view_memo[key])


def _pools(engine):
    from .surgical_position import describe_position
    gravity = np.asarray(describe_position(engine.state['patientPosition'])['gravityRasMPerS2'], dtype=float)
    unit = gravity / np.linalg.norm(gravity)
    result = {'gravityRasUnit': unit.tolist(), 'frame': 'physical-RAS-mm', 'audience': 'display-only',
              'provenance': 'engine fluid inventory, including liquid outside the operator view; '
                            'not an operator observation'}
    fluid = {int(k): float(v) for k, v in engine.state['fluid'].items() if v > 0.}
    if not fluid or len(fluid) > MAX_POOL_CELLS:
        return {**result, 'pools': [], 'truncated': len(fluid) > MAX_POOL_CELLS}
    scene = engine.scene
    cells = np.asarray(sorted(fluid), dtype=np.int64)
    ijk = np.column_stack(np.unravel_index(cells, scene.shape))
    components = (_components_reference if reference_paths.use_reference('field-pool-connectivity') else
                  _components)(cells, ijk, scene.shape)
    up = -unit
    points = scene.points(cells)
    height = points @ up
    voxel = float(scene.voxel_mm3)
    pools = {}
    # Keep pool insertion order, floating-point sums and top-cell ties in ascending
    # source-cell order, independently of how the connected components are numbered.
    for n, (cell, component) in enumerate(zip(cells, components)):
        row = pools.setdefault(component, {'cells': 0, 'volumeMm3': 0., 'top': n})
        row['cells'] += 1
        row['volumeMm3'] += fluid[int(cell)]
        if height[n] > height[row['top']]:
            row['top'] = n
    out = []
    half = .5 * float(np.abs(scene.affine[:3, :3].T @ up).sum())  # half a cell along the upward unit
    for row in sorted(pools.values(), key=lambda r: -r['volumeMm3']):
        top = row['top']
        fill = min(1., fluid[int(cells[top])] / voxel)
        level = float(height[top] - half + 2. * half * fill)
        out.append({'cells': row['cells'], 'volumeMm3': row['volumeMm3'],
                    'topCellRasMm': points[top].tolist(), 'freeSurfaceHeightMm': level})
    return {**result, 'heightMeaning': 'mm along the upward unit (opposite gravity) from the RAS origin',
            'pools': out}


def _components(cells, ijk, shape):
    """Find the wet cells sharing each positive face, keeping the graph sparse."""
    from scipy import sparse

    starts, stops = [], []
    for axis, stride in enumerate((shape[1] * shape[2], shape[2], 1)):
        source = np.flatnonzero(ijk[:, axis] + 1 < shape[axis])
        target = cells[source] + stride
        index = np.searchsorted(cells, target).clip(max=len(cells) - 1)
        adjacent = cells[index] == target
        starts.append(source[adjacent])
        stops.append(index[adjacent])
    rows, cols = np.concatenate(starts), np.concatenate(stops)
    graph = sparse.csr_matrix((np.ones(len(rows), dtype=bool), (rows, cols)),
                              shape=(len(cells), len(cells)))
    return sparse.csgraph.connected_components(graph, directed=False)[1].tolist()


def _components_reference(cells, ijk, shape):
    index = {int(c): n for n, c in enumerate(cells)}
    parent = list(range(len(cells)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for axis in range(3):
        moved = ijk.copy()
        moved[:, axis] += 1
        inside = moved[:, axis] < shape[axis]
        for n in np.flatnonzero(inside):
            other = index.get(int(np.ravel_multi_index(moved[n], shape)))
            if other is not None:
                a, b = find(n), find(other)
                if a != b:
                    parent[a] = b
    return [find(n) for n in range(len(cells))]
