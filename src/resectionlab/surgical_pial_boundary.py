"""Source pial triangles shared by retained-tissue contact and Rehearse.

The embedded surface is a source-model estimate. The working lattice still
owns tissue identities and the cavity ledger. Open, unsupported and cut
surface neighbourhoods keep the ordinary material contacts.
"""
from __future__ import annotations

import base64
import functools
import time
import hashlib
import zlib

import numpy as np
from scipy import sparse
from scipy.spatial import cKDTree

from . import reference_paths
from .core import array_digest, semantic_digest
from .surgical_vessel_surface import _candidates, _triangle_distances

PROPERTY = 'sourcePialBoundaryV1'
SCHEMA = 'resectionlab.source-pial-boundary.v1'
TRANSPORT = 'source-cell-trilinear-v1'
MAX_VERTICES = 400_000
MAX_TRIANGLES = 800_000
SUPPORT_MM = 4.
INTERIOR_SUPPORT_MM = .75
EPSILON_MM = 1e-6
_ARRAYS = {'positions': ('<f4', 3), 'triangles': ('<u4', 3), 'ownerCells': ('<i4', 1)}
_ROLES = frozenset(('cortex', 'cerebellum', 'brainstem', 'white', 'deep', 'tumour_rim', 'tumour_core'))


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _array_bytes(values, name):
    return np.ascontiguousarray(values, dtype=_ARRAYS[name][0]).tobytes()


def _grid_digest(scene):
    return semantic_digest([list(scene.shape), scene.affine.tolist(), array_digest(scene.labels)])


def _regions(scene, host):
    roles = {layer['name']: layer['role'] for layer in host.get('layers', ())}
    return sorted(r['id'] for r in scene.regions
                  if roles.get(r['name']) in _ROLES and r['material'] in ('soft_tissue', 'tumor'))


def declaration(asset, scene):
    """Embed and hash the exact source-companion arrays for self-contained replay."""
    from .surgical_host_rehearsal import PROPERTY as HOST
    header = asset['header']
    row = next((row for row in header['surfaces'] if row['name'] == 'pial'), None)
    grid = header['workingGrid']
    host = scene.properties.get(HOST, {})
    if (row is None or 'workingGridRegistration' not in row or not host
            or header['operativeCaseHash'] != scene.source.get('caseHash')
            or header['hostCaseHash'] != host.get('hostCaseHash')
            or grid['shape'] != list(scene.shape)
            or not np.allclose(grid['affine'], scene.affine, atol=1e-7, rtol=0)):
        raise ValueError('SOURCE_PIAL_BOUNDARY_UNKNOWN: registered source pia for this rehearsal is required')
    arrays, digests = {}, {}
    for name in _ARRAYS:
        values = _array_bytes(asset['arrays'][row['arrays'][name]], name)
        digests[name] = _digest(values)
        arrays[name] = base64.b64encode(zlib.compress(values, 3)).decode('ascii')
    return {'schema': SCHEMA, 'transport': TRANSPORT, 'frame': 'RAS+', 'units': 'mm',
            'sourceCaseHash': header['operativeCaseHash'], 'sourceHostCaseHash': header['hostCaseHash'],
            'sourceEvidence': row['provenance']['origin'], 'sourceSha256': row['provenance']['sha256'],
            'workingGridDigest': _grid_digest(scene),
            'regions': _regions(scene, host), 'vertices': row['vertices'], 'triangles': row['triangles'],
            'digests': digests, 'arrays': arrays}


def _read_array(value, digest, name, count):
    dtype, width = _ARRAYS[name]
    length = 4 * count * width
    # Bound expanded bytes and reject a second stream, trailing data and a
    # stream which runs past the declared array size.
    if not isinstance(value, str) or len(value) > (length * 4 // 3 + 16_384):
        raise ValueError('SOURCE_PIAL_BOUNDARY_INVALID: encoded ' + name)
    codec = zlib.decompressobj()
    raw = codec.decompress(base64.b64decode(value, validate=True), length + 1)
    if len(raw) != length or not codec.eof or codec.unused_data or _digest(raw) != digest:
        raise ValueError('SOURCE_PIAL_BOUNDARY_INVALID: digest or extent of ' + name)
    return np.frombuffer(raw, dtype=dtype).reshape((-1, width) if width > 1 else (-1,))


def validate(scene):
    """An explicit declaration is accepted only with its embedded matching evidence."""
    if PROPERTY not in scene.properties:
        return
    from .surgical_host_rehearsal import PROPERTY as HOST
    declared = scene.properties[PROPERTY]
    host = scene.properties.get(HOST, {})
    if (not scene.properties.get('operativeExposureV1') or not isinstance(declared, dict)
            or declared.get('schema') != SCHEMA or declared.get('transport') != TRANSPORT
            or declared.get('frame') != 'RAS+' or declared.get('units') != 'mm'
            or declared.get('sourceEvidence') not in ('estimated', 'acquired')
            or not host.get('hostCaseHash') or declared.get('sourceHostCaseHash') != host['hostCaseHash']
            or not _valid_hash(declared.get('sourceCaseHash'), prefix='sha256:')
            or declared.get('sourceCaseHash') != scene.source.get('sourcePialBoundaryBaseCaseHash')
            or not _valid_hash(declared.get('sourceSha256')) or declared.get('workingGridDigest') != _grid_digest(scene)
            or not _valid_count(declared.get('vertices'), MAX_VERTICES)
            or not _valid_count(declared.get('triangles'), MAX_TRIANGLES)
            or not declared.get('regions') or declared['regions'] != _regions(scene, host)
            or any(type(region) is not int for region in declared['regions'])
            or not all(isinstance(declared.get(field), dict) and set(declared[field]) == set(_ARRAYS)
                       for field in ('arrays', 'digests'))):
        raise ValueError('SOURCE_PIAL_BOUNDARY_UNKNOWN: this scene lacks a supported source-pia declaration')
    try:
        positions, faces, owners = (
            _read_array(declared['arrays'][name], declared['digests'][name], name,
                        declared['triangles'] if name == 'triangles' else declared['vertices'])
            for name in _ARRAYS)
    except (ValueError, zlib.error) as error:
        raise ValueError('SOURCE_PIAL_BOUNDARY_INVALID: embedded source arrays are damaged') from error
    if (not np.isfinite(positions).all() or int(faces.max()) >= len(positions)
            or int(owners.min()) < -1 or int(owners.max()) >= scene.labels.size):
        raise ValueError('SOURCE_PIAL_BOUNDARY_INVALID: invalid source positions, triangles or owners')
    scene._source_pial_arrays = positions, faces, owners


def _valid_hash(value, *, prefix=''):
    return isinstance(value, str) and value.startswith(prefix) and len(value) == len(prefix) + 64 and all(
        c in '0123456789abcdef' for c in value[len(prefix):])


def _valid_count(value, maximum):
    return type(value) is int and 0 < value <= maximum


def initialize(engine):
    declared = engine.scene.properties[PROPERTY]
    engine.state[PROPERTY] = {key: value.copy() if isinstance(value, (dict, list)) else value
                              for key, value in declared.items() if key != 'arrays'}


def bind(scene):
    arrays = scene._source_pial_arrays
    encoded = scene.properties[PROPERTY]['arrays']
    scene._source_pial_proof = (scene.identity, arrays,
                                tuple((array.shape, array.dtype.str, array.strides) for array in arrays),
                                tuple(encoded.items()))


def require_binding(scene):
    proof = getattr(scene, '_source_pial_proof', None)
    arrays = getattr(scene, '_source_pial_arrays', None)
    declared = scene.properties.get(PROPERTY)
    encoded = declared.get('arrays') if isinstance(declared, dict) else None
    if (proof is None or scene.identity != proof[0] or arrays is not proof[1]
            or not isinstance(encoded, dict) or len(encoded) != len(proof[3])
            or any(encoded.get(name) is not value for name, value in proof[3])
            or any(array.flags.writeable or (array.shape, array.dtype.str, array.strides) != expected
                   for array, expected in zip(arrays, proof[2]))):
        raise ValueError('Source pial contact binding changed')
    prepared = getattr(scene, '_source_pial_surface', None)
    if prepared is not None and getattr(scene, '_source_pial_surface_proof', None) is not prepared:
        raise ValueError('Source pial contact geometry changed')


class PialSurface:
    def __init__(self, scene):
        points, faces, owners = scene._source_pial_arrays
        self.regions = frozenset(scene.properties[PROPERTY]['regions'])
        self.owners, self.faces = owners, faces
        self.inverse_linear = scene.inverse[:3, :3].T
        self.affine = scene.affine
        self.ijk = (points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype('<f4')
        self.rest = self.ijk @ scene.affine[:3, :3].T + scene.affine[:3, 3]
        means = self.rest[faces].mean(axis=1)
        self.tree = cKDTree(means)
        self.extent = float(np.linalg.norm(self.rest[faces] - means[:, None, :], axis=2).max())
        supported = (owners >= 0) & np.isin(scene.labels.ravel()[owners.clip(0)], list(self.regions))
        # A locally open, inconsistently oriented or branched surface has no
        # reliable inside/outside witness. Keep these triangles in the tree
        # so nearby unsupported geometry prevents exterior filtering.
        count = len(faces)
        directed = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        source = np.minimum(*directed.T).astype(np.uint64) * len(points) + np.maximum(*directed.T)
        indices = np.argsort(source, kind='stable')
        keys = source[indices]
        bounds = np.r_[0, np.flatnonzero(keys[1:] != keys[:-1]) + 1, len(keys)]
        pair_rows = bounds[:-1][np.diff(bounds) == 2]
        pair = indices[pair_rows[:, None] + [0, 1]]
        pair = pair[np.all(directed[pair[:, 0]] == directed[pair[:, 1]][:, ::-1], axis=1)]
        good = np.zeros(len(directed), bool)
        good[pair.ravel()] = True
        self.trusted = supported[faces].all(axis=1) & good.reshape(3, count).all(axis=0)
        self.motion_cells, self.motion_weights, self.motion_vertices = self._bind_motion(scene, supported)
        corners = np.array([[i, j, k] for i in (-.5, .5) for j in (-.5, .5) for k in (-.5, .5)])
        self.cell_radius = float(np.linalg.norm(corners @ scene.affine[:3, :3].T, axis=1).max())
        self.overlaps = _overlaps(scene)

    @functools.cached_property
    def motion_columns(self):
        # Only the sparse projection needs the reverse source-cell lookup.
        return self.motion_weights.tocsc()

    def _bind_motion(self, scene, supported):
        vertices = np.flatnonzero(supported)
        ijk = self.ijk[vertices].astype(float)
        base = np.floor(ijk).astype(int)
        fraction = ijk - base
        shape = np.asarray(scene.shape)
        corners = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
        points = base[:, None, :] + corners
        cells = np.ravel_multi_index(np.clip(points, 0, shape - 1).transpose(2, 0, 1), scene.shape)
        weights = np.prod(np.where(corners, fraction[:, None, :], 1. - fraction[:, None, :]), axis=2)
        weights *= np.all((points >= 0) & (points < shape), axis=2)
        weights *= np.isin(scene.labels.ravel()[cells], list(self.regions))
        total = weights.sum(axis=1)
        unmatched = total <= 1e-12
        cells[unmatched, 0] = self.owners[vertices[unmatched]]
        weights[unmatched, 0] = 1.
        weights /= weights.sum(axis=1)[:, None]
        used = weights.ravel() > 0
        unique, rows = np.unique(cells.ravel()[used], return_inverse=True)
        weights = sparse.csr_matrix((weights.ravel()[used], (np.repeat(np.arange(len(cells)), 8)[used], rows.ravel())),
                                    shape=(len(vertices), len(unique)))
        return unique, weights, vertices


def _overlaps(scene):
    from . import surgical_functional_mapping as mapping
    from .surgical_vessel_bleeding import cells_from_runs
    cells = {cell for row in scene.properties.get('functionalEvidence', ()) for cell in row.get('cells', ())}
    for runs in scene.properties.get('hostTractMembershipV1', {}).get('regions', {}).values():
        cells.update(cells_from_runs(runs))
    if mapping.PROPERTY in scene.properties:
        rows, _, _ = mapping._membership(scene)
        for row in rows:
            cells.update(map(int, row['cells']))
    return frozenset(cells)


def _surface(scene):
    require_binding(scene)
    if not hasattr(scene, '_source_pial_surface'):
        scene._source_pial_surface = PialSurface(scene)
        scene._source_pial_surface_proof = scene._source_pial_surface
    return scene._source_pial_surface


@functools.lru_cache(maxsize=3)
def _shift_offsets(shift, surface):
    from .surgical_tissue_mechanics_v3 import BackgroundShift

    if isinstance(shift, BackgroundShift):
        result = shift.displacement_mm(surface.ijk[surface.motion_vertices])
    else:
        result = surface.motion_weights @ shift.displacement_mm(surface.motion_cells)
    result.setflags(write=False)
    return result


def _motion_reference(engine, surface, shift, field):
    """Original full-vertex gather and projection, kept for differential runs."""
    local = tuple(sorted((int(cell), tuple(delta)) for cell, delta in field.items()))
    cached = getattr(engine, '_source_pial_motion', None)
    if cached is not None and cached[0] is shift and cached[1] == local:
        return cached[2]
    xyz, ijk, changed, bound = surface.rest, surface.ijk, np.empty(0, dtype=int), 0.
    if len(surface.motion_cells) and (shift is not None or local):
        moved = _shift_offsets(shift, surface) if shift is not None else np.zeros((len(surface.motion_vertices), 3))
        if local:
            ids, offsets = zip(*local)
            rows = np.searchsorted(surface.motion_cells, ids).clip(0, len(surface.motion_cells) - 1)
            matching = surface.motion_cells[rows] == ids
            if matching.any():
                moved = moved + surface.motion_weights[:, rows[matching]] @ np.asarray(offsets)[matching]
        scene = engine.scene
        new = (surface.ijk[surface.motion_vertices] + moved @ scene.inverse[:3, :3].T).astype('<f4')
        mask = np.any(new != surface.ijk[surface.motion_vertices], axis=1)
        changed = surface.motion_vertices[mask]
        if len(changed):
            ijk, xyz = ijk.copy(), xyz.copy()
            ijk[changed] = new[mask]
            xyz[changed] = ijk[changed] @ scene.affine[:3, :3].T + scene.affine[:3, 3]
            bound = float(np.linalg.norm(xyz[changed] - surface.rest[changed], axis=1).max())
    result = xyz, ijk, changed, bound
    engine._source_pial_motion = shift, local, result
    return result


@functools.lru_cache(maxsize=3)
def _shifted_voxels(shift, surface):
    rest = surface.ijk[surface.motion_vertices]
    current = (rest + _shift_offsets(shift, surface) @ surface.inverse_linear).astype('<f4')
    rows = np.flatnonzero(np.any(current != rest, axis=1))
    current.setflags(write=False)
    rows.setflags(write=False)
    return current, rows


_SETTLED_BOUND_ROWS = 2048


@functools.lru_cache(maxsize=3)
def _settled_bound_candidates(shift, surface):
    """Remember a bounded set of the largest shift-only row displacements."""
    shifted, rows = _shifted_voxels(shift, surface)
    rest = surface.rest[surface.motion_vertices[rows]]
    moved = shifted[rows] @ surface.affine[:3, :3].T
    moved += surface.affine[:3, 3]
    distances = np.linalg.norm(moved - rest, axis=1)
    if not np.isfinite(distances).all():
        return None
    count = min(_SETTLED_BOUND_ROWS, len(distances))
    rows = np.argpartition(distances, len(distances) - count)[-count:]
    upper = distances[rows]
    rows.setflags(write=False)
    upper.setflags(write=False)
    return rows, upper


def _bound_for_unchanged_membership(shift, surface, vertices, xyz, changed):
    prepared = _settled_bound_candidates(shift, surface)
    if prepared is None:
        return None
    rows, distances = prepared
    untouched = ~np.isin(rows, changed)
    if not untouched.any():
        return None
    # The full affine product still has its original layout and order.
    # Any surviving top row dominates every row outside the shortlist.
    local = np.linalg.norm(xyz[changed] - surface.rest[vertices[changed]], axis=1).max(initial=0.)
    if not np.isfinite(local):
        return None
    return float(max(distances[untouched].max(), local))


def _settled_rows(rows, affected, moving):
    """Splice overrides into the sorted shift-only IDs without sorting the frame."""
    positions = np.searchsorted(rows, affected)
    present = positions < len(rows)
    present[present] = rows[positions[present]] == affected[present]
    removed = positions[present & ~moving]
    added = affected[~present & moving]
    if len(removed):
        keep = np.ones(len(rows), dtype=bool)
        keep[removed] = False
        rows = rows[keep]
    if not len(added):
        return rows
    insertion = np.searchsorted(rows, added) + np.arange(len(added))
    retained = np.ones(len(rows) + len(added), dtype=bool)
    retained[insertion] = False
    merged = np.empty(len(retained), dtype=rows.dtype)
    merged[retained] = rows
    merged[insertion] = added
    return merged


class _PackedMotion:
    """Owned moved rows. Rest rows stay bound to the shared source surface."""
    __slots__ = ('vertices', 'ijk', 'xyz', 'bound')

    def __init__(self, vertices, ijk, xyz, bound):
        for rows in (vertices, ijk, xyz):
            rows.setflags(write=False)
        self.vertices, self.ijk, self.xyz, self.bound = vertices, ijk, xyz, bound

    def faces(self, surface, indices):
        points = surface.rest[indices]
        positions = np.searchsorted(self.vertices, indices)
        present = positions < len(self.vertices)
        present[present] = self.vertices[positions[present]] == indices[present]
        points[present] = self.xyz[positions[present]]
        return points

    def materialize(self, surface):
        xyz, ijk = surface.rest.copy(), surface.ijk.copy()
        xyz[self.vertices] = self.xyz
        ijk[self.vertices] = self.ijk
        return xyz, ijk, self.vertices.copy(), self.bound


def _sparse_projection(engine, surface, shift, field, *, packed=False):
    xyz, ijk = surface.rest, surface.ijk
    if not len(surface.motion_cells) or not (field or shift is not None):
        return xyz, ijk, np.empty(0, dtype=int), 0.

    merge_settled = shift is not None and not reference_paths.use_reference('pial-shift-row-merge')
    overrides = None
    settled_rows = None
    if shift is not None:
        shifted, rows = _shifted_voxels(shift, surface)
        settled_rows = rows
        if not merge_settled:
            new = shifted[rows]
    else:
        rows, new = np.empty(0, dtype=int), np.empty((0, 3), dtype='<f4')

    if field:
        ids, offsets = zip(*sorted((int(cell), delta) for cell, delta in field.items()))
        columns = np.searchsorted(surface.motion_cells, ids).clip(0, len(surface.motion_cells) - 1)
        matching = surface.motion_cells[columns] == ids
        if matching.any():
            columns = columns[matching]
            affected = np.unique(surface.motion_columns[:, columns].indices)
            # Keep the reference CSR operation and accumulation order on
            # each changed vertex. Other rows use the settled shift alone.
            moved = surface.motion_weights[affected][:, columns] @ np.asarray(offsets)[matching]
            if shift is not None:
                moved = _shift_offsets(shift, surface)[affected] + moved
            rest = surface.ijk[surface.motion_vertices[affected]]
            projected = rest + moved @ surface.inverse_linear
            target = projected.astype('<f4')
            # Changing the matrix batch size can change floating-point
            # summation order. Retry with the original batch at float32 ties.
            direction = np.where(projected > target, np.float32(np.inf), np.float32(-np.inf))
            neighbor = np.nextafter(target, direction).astype(np.float64)
            middle = (target.astype(np.float64) + neighbor) * .5
            error = (np.abs(rest) + np.abs(moved) @ np.abs(surface.inverse_linear)) * (16 * np.finfo(float).eps)
            if np.any(np.abs(projected - middle) <= error):
                return _motion_reference(engine, surface, shift, field)
            if merge_settled:
                moving = np.any(target != rest, axis=1)
                rows = _settled_rows(rows, affected, moving)
                overrides = affected[moving], target[moving]
            elif shift is not None:
                rows = np.union1d(rows, affected)
                new = shifted[rows]
                new[np.searchsorted(rows, affected)] = target
            else:
                rows, new = affected, target

    vertices = surface.motion_vertices[rows]
    changed = np.empty(0, dtype=np.intp)
    if merge_settled:
        new = shifted[rows]
        if overrides is not None:
            ids, target = overrides
            changed = np.searchsorted(rows, ids)
            new[changed] = target
    else:
        mask = np.any(new != surface.ijk[vertices], axis=1)
        vertices, new = vertices[mask], new[mask]
    if not len(vertices):
        return xyz, ijk, vertices, 0.
    scene = engine.scene
    if packed:
        # `new` has the same contiguous float32 rows in the same order as
        # the dense IJK gather. Keep the original full-size affine product.
        moved_xyz = new @ scene.affine[:3, :3].T
        moved_xyz += scene.affine[:3, 3]
        bound = None
        if (merge_settled and rows is settled_rows and scene.affine is surface.affine
                and not scene.affine.flags.writeable and not reference_paths.use_reference('pial-settled-bound')):
            bound = _bound_for_unchanged_membership(shift, surface, vertices, moved_xyz, changed)
        if bound is None:
            bound = float(np.linalg.norm(moved_xyz - surface.rest[vertices], axis=1).max())
        return _PackedMotion(vertices, new, moved_xyz, bound)
    xyz, ijk = xyz.copy(), ijk.copy()
    ijk[vertices] = new
    xyz[vertices] = ijk[vertices] @ scene.affine[:3, :3].T + scene.affine[:3, 3]
    bound = float(np.linalg.norm(xyz[vertices] - surface.rest[vertices], axis=1).max())
    return xyz, ijk, vertices, bound


def _motion_result(engine, surface):
    from .surgical_removal_field import material_boundary
    if material_boundary(engine) is not None:
        # Removal field revision 2 with the material boundary: one transport (see _single_transport).
        return _single_transport(engine, surface, _base_motion_result(engine, surface))
    return _base_motion_result(engine, surface)


def prepare_episode_projection(engine):
    """Warm the scene table for the patch present at episode admission."""
    from . import surgical_material_boundary as boundary
    from . import surgical_removal_field as removal
    from . import surgical_tissue_mechanics_v3 as mechanics

    if PROPERTY not in engine.state or removal.material_boundary(engine) is None:
        return
    transport = mechanics.cut_transport(engine)
    if transport is not None and len(transport.owner_ids):
        table = boundary.table(engine)
        table.prepare(transport.owner_ids.tolist())
        if not reference_paths.use_reference('episode-pial-binding'):
            _transport_binding(engine.scene, table, transport.owner_ids, tuple(engine.state['removed']),
                               registered=getattr(transport, 'background', None) is not None)


def _patch_transport(engine):
    from . import surgical_tissue_mechanics_v3 as mechanics

    transport = mechanics.cut_transport(engine)
    if transport is None or not len(transport.owner_ids):
        return None
    if (getattr(transport, 'background', None) is not None and not engine.state.get('deformation')
            and not transport.local_corners.any()):
        return None
    return transport


def _single_transport(engine, surface, base):
    """Move pial vertices inside the cut-boundary patch by the same Hex8 map as the material.

    Under the original law, each vertex is bound to the retained owner cell that contains
    its rest point, else of the nearest retained neighbour (26-neighbourhood,
    nearest cell centre first, then cell id); removed and exterior cells never
    contribute. The element's trilinear map is evaluated (extrapolated for a
    neighbour) at the vertex's rest index coordinate. The opt-in background
    law keeps scenario motion fixed at the vertex and adds the selected
    retained piece's local motion there or at its closest supported point.
    """
    from . import surgical_material_boundary as boundary
    transport = _patch_transport(engine)
    if transport is None:
        return base
    table = boundary.table(engine)
    removed_ids = tuple(engine.state['removed'])
    cached = engine.__dict__.get('_source_pial_single_transport')
    # Projection and transport contain arrays and are replaced when their geometry changes.
    if (cached is not None and cached[0] is base and cached[1] is transport
            and cached[2] is table and cached[3] == removed_ids):
        return cached[4]
    rows, moved = _transport_voxels(engine.scene, table, transport, removed_ids)
    result = base
    if len(rows):
        xyz, ijk, changed, _ = base.materialize(surface) if isinstance(base, _PackedMotion) else base
        affine = transport.affine
        xyz, ijk = np.array(xyz, dtype=float, copy=True), np.array(ijk, copy=True)
        ijk[rows] = moved
        xyz[rows] = ijk[rows] @ affine[:3, :3].T + affine[:3, 3]
        changed = np.union1d(np.asarray(changed, dtype=np.int64),
                             rows[np.any(moved != surface.ijk[rows], axis=1)])
        changed = changed[np.any(ijk[changed] != surface.ijk[changed], axis=1)]
        bound = float(np.linalg.norm(xyz[changed] - surface.rest[changed], axis=1).max(initial=0.))
        result = xyz, ijk, changed, bound
    engine._source_pial_single_transport = base, transport, table, removed_ids, result
    return result


def _transport_voxels(scene, table, transport, removed_ids, timings=None):
    from .surgical_tissue_mechanics_v3 import _corner_weights

    background = getattr(transport, 'background', None)
    if background is not None:
        rows, _, elements, weights = retained_hex_binding(scene, table, transport, removed_ids, timings)
        surface = table.surface
        base_rows = np.searchsorted(surface.motion_vertices, rows)
        offsets = np.zeros((len(rows), 3))
        supported = elements >= 0
        offsets[supported] = np.einsum('nc,ncd->nd', weights[supported], transport.local_corners[elements[supported]])
        moving = offsets.any(axis=1)
        if background.shift is None:
            moved = surface.ijk[rows]
        else:
            moved = _shifted_voxels(background, surface)[0][base_rows]
            offsets[moving] += _shift_offsets(background, surface)[base_rows[moving]]
        moved[moving] = (surface.ijk[rows[moving]] + offsets[moving] @ surface.inverse_linear).astype('<f4')
        return rows, moved

    owners = np.asarray(transport.owner_ids, dtype=np.int64)
    started = time.perf_counter() if timings is not None else None
    rows, position = _transport_binding(scene, table, owners, removed_ids, timings)
    if timings is not None:
        timings['pialBinding'] = (time.perf_counter() - started) * 1e3
    rest = table.surface.ijk[rows].astype(float)
    if not len(rows):
        return rows, rest.astype('<f4')
    elements = transport.owner_elements[position]
    t = (rest - transport.element_low[elements]) / transport.cells_per_element
    affine = transport.affine
    world = rest @ affine[:3, :3].T + affine[:3, 3]
    world += np.einsum('nc,ncd->nd', _corner_weights(t), transport.corners[elements])
    moved = ((world - affine[:3, 3]) @ np.linalg.inv(affine[:3, :3]).T).astype('<f4')
    return rows, moved


def episode_position_layers(engine, surface, timings=None):
    """Exact voxel positions of the base projection and the patch that replaces it."""
    from . import surgical_material_boundary as boundary
    from . import surgical_removal_field as removal

    started = time.perf_counter() if timings is not None else None
    base = _base_motion_result(engine, surface)
    if isinstance(base, _PackedMotion):
        vertices, voxels = base.vertices, base.ijk
    else:
        vertices = base[2]
        voxels = base[1][vertices]
    if timings is not None:
        timings['pialBaseMotion'] = (time.perf_counter() - started) * 1e3
    if removal.material_boundary(engine) is None:
        return vertices, voxels, None
    started = time.perf_counter() if timings is not None else None
    transport = _patch_transport(engine)
    if timings is not None:
        timings['pialCutTransport'] = (time.perf_counter() - started) * 1e3
    if transport is None:
        return vertices, voxels, None
    patch = _transport_voxels(engine.scene, boundary.table(engine), transport, tuple(engine.state['removed']), timings)
    return vertices, voxels, patch


def episode_positions(engine, surface):
    """The pial projection's exact voxel rows, with no dense materialization or RAS bound for display."""
    vertices, voxels, patch = episode_position_layers(engine, surface)
    if patch is None:
        return vertices, voxels
    rows, moved = patch
    if not len(rows):
        return vertices, voxels
    changed = np.union1d(vertices, rows[np.any(moved != surface.ijk[rows], axis=1)])
    target = surface.ijk[changed]
    target[np.searchsorted(changed, vertices)] = voxels
    select = np.isin(rows, changed, assume_unique=True)
    target[np.searchsorted(changed, rows[select])] = moved[select]
    keep = np.any(target != surface.ijk[changed], axis=1)
    return changed[keep], target[keep]


def retained_hex_binding(scene, table, transport, removed_ids, timings=None):
    """Registered vertex, retained owner, actual piece row and local Hex8 weights.

    The scenario acts at the vertex itself. Local motion can follow a retained
    neighbour at the closest point of its closed source cell; voids between
    split pieces get no local displacement.
    """
    from .surgical_tissue_mechanics_v3 import _corner_weights, split_piece_rows

    started = time.perf_counter() if timings is not None else None
    rows, positions = _transport_binding(scene, table, transport.owner_ids, removed_ids, timings, registered=True)
    if timings is not None:
        timings['pialBinding'] = (time.perf_counter() - started) * 1e3
    owners = transport.owner_ids[positions]
    centers = np.column_stack(np.unravel_index(owners, scene.shape))
    points = np.clip(table.surface.ijk[rows].astype(float), centers - .5, centers + .5)
    elements = transport.owner_elements[positions]
    t = (points - transport.element_low[elements]) / transport.cells_per_element
    elements = split_piece_rows(transport._split, elements, t, void='none')
    return rows, owners, elements, _corner_weights(t)


def _transport_binding(scene, table, owners, removed_ids, timings=None, *, registered=False):
    """Select exact retained owners in rest space, independent of corner motion."""
    reuse = not reference_paths.use_reference('episode-pial-binding')
    held = getattr(table, 'pial_transport_binding', None) if reuse else None
    if held is not None and held[1] == removed_ids and held[3] == registered and np.array_equal(held[0], owners):
        return held[2]
    shape = np.asarray(scene.shape)
    owner_index = np.column_stack(np.unravel_index(owners, scene.shape))
    low, high = owner_index.min(axis=0) - 1.5, owner_index.max(axis=0) + 1.5
    rest = table.surface.ijk.astype(float)
    rows = np.flatnonzero(np.all((rest >= low) & (rest <= high), axis=1))
    if registered:
        rows = np.intersect1d(rows, table.surface.motion_vertices, assume_unique=True)
        rows = rows[~np.isin(table.surface.owners[rows], removed_ids)]
    result = rows, np.empty(0, np.int64)
    if len(rows):
        removed = set(removed_ids)
        sources = owners.tolist()
        started = time.perf_counter() if timings is not None else None
        _, masks, _ = table.info(sources)
        if timings is not None:
            timings['pialStaticTable'] = (time.perf_counter() - started) * 1e3
        retained = {cell for cell, alive in zip(sources, masks.any(axis=1).tolist(), strict=True)
                    if alive and cell not in removed}
        steps = np.array([[i, j, k] for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)])
        chosen = np.full(len(rows), -1, dtype=np.int64)
        base_cells = np.rint(rest[rows]).astype(np.int64)
        for n, (point, cell) in enumerate(zip(rest[rows], base_cells, strict=True)):
            if registered:
                owner = int(table.surface.owners[rows[n]])
                if owner in retained and np.all(np.abs(point - np.unravel_index(owner, shape)) <= .5):
                    chosen[n] = owner
                    continue
            candidates = cell + steps
            valid = np.all((candidates >= 0) & (candidates < shape), axis=1)
            candidates = candidates[valid]
            flat = np.ravel_multi_index(candidates.T, scene.shape)
            order = np.lexsort((flat, np.sum((candidates - point) ** 2, axis=1)))
            for source in flat[order].tolist():
                if source in retained:
                    chosen[n] = source
                    break
        bound_rows = chosen >= 0
        result = rows[bound_rows], np.searchsorted(owners, chosen[bound_rows])
    if reuse:
        table.pial_transport_binding = owners.copy(), removed_ids, result, registered
    return result


def _base_motion_result(engine, surface):
    pin = engine.__dict__.get('_occupancy_pin')
    if (pin is None or pin.state is not engine.state
            or any(reference_paths.use_reference(name) for name in (
                'pial-world-pin', 'pial-motion', 'pial-packed-frame', 'pial-shift-row-merge',
                'pial-settled-bound'))):
        return _derive_motion_result(engine, surface)
    memo = pin.pial_motion
    if memo is None or memo[0] is not surface:
        memo = pin.pial_motion = surface, _derive_motion_result(engine, surface)
    return memo[1]


def _derive_motion_result(engine, surface):
    from .surgical_brain_shift import active_map
    from .surgical_exposure_geometry import local_deformation
    from .surgical_tissue_mechanics_v3 import background_shift
    shift = active_map(engine)
    if shift is not None:
        shift = background_shift(engine, shift) or shift
    field = local_deformation(engine) or {}
    if reference_paths.use_reference('pial-motion') or len(field) > max(1024, len(surface.motion_cells) // 8):
        return _motion_reference(engine, surface, shift, field)
    reference_bound = reference_paths.use_reference('pial-settled-bound')
    cached = getattr(engine, '_source_pial_sparse_motion', None)
    if cached is not None and cached[0] is shift and cached[3] == reference_bound:
        try:
            if cached[1] == field:
                return cached[2]
        except ValueError:
            # An exploratory caller may supply NumPy vectors instead of the
            # engine's JSON lists. Recompute when equality is ambiguous.
            pass
    packed = shift is not None and not reference_paths.use_reference('pial-packed-frame')
    result = _sparse_projection(engine, surface, shift, field, packed=packed)
    engine._source_pial_sparse_motion = shift, {cell: list(delta) for cell, delta in field.items()}, result, reference_bound
    return result


def _motion(engine, surface):
    """Materialized motion for differential verification."""
    projection = _motion_result(engine, surface)
    return projection.materialize(surface) if isinstance(projection, _PackedMotion) else projection


def view(engine):
    """Sparse absolute float32 voxel positions of the authoritative pial vertices."""
    surface = _surface(engine.scene)
    projection = _motion_result(engine, surface)
    cached = getattr(engine, '_source_pial_view', None)
    if cached is not None and cached[0] is projection:
        return cached[1].copy()
    if isinstance(projection, _PackedMotion):
        voxels, changed = projection.ijk, projection.vertices
    else:
        _, ijk, changed, _ = projection
        voxels = ijk[changed]
    motion = np.empty((len(changed), 4), dtype='<u4')
    motion[:, 0] = changed
    motion[:, 1:] = voxels.view('<u4')
    # The same content can be admitted on a new tool state; no state id is
    # needed for the immutable, atomic view field and its per-scene binding.
    result = {'schema': SCHEMA, 'positionsSha256': engine.state[PROPERTY]['digests']['positions'],
              'trianglesSha256': engine.state[PROPERTY]['digests']['triangles'],
              'ownersSha256': engine.state[PROPERTY]['digests']['ownerCells'],
              'positionsByVertexLE': base64.b64encode(motion).decode('ascii')}
    engine._source_pial_view = projection, result
    return result.copy()


def _recent_edits(engine, surface):
    from .surgical_removal_field import state as removal_state
    removal = removal_state(engine) or {}
    state = engine.state
    edits = set(state['removed']) | {int(i) for i in removal.get('cells', ())}
    for hold in [*state['holds'].values(), *state.get('detachedFragments', ())]:
        if any(hold.get('offset', ())):
            edits.update(hold.get('cells', ()))
    labels = engine.scene.labels.ravel()
    return tuple(sorted(i for i in edits if int(labels[i]) in surface.regions))


def _side_witnesses(point, triangles, trusted, radius, side, support):
    distances, difference = _triangle_distances(point, point, triangles)
    nearest = float(distances.min())
    if not radius + EPSILON_MM < nearest <= radius + support:
        return np.empty(0, dtype=int)
    witnesses = distances <= nearest + .02
    if not trusted[distances <= nearest + .75].all():
        return np.empty(0, dtype=int)
    tri = triangles[witnesses]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    sizes = np.linalg.norm(normals, axis=1)
    outward = -np.einsum('ij,ij->i', normals, difference[witnesses])
    if np.all(sizes > 1e-10) and np.all(side * outward >= .97 * sizes * distances[witnesses]):
        return np.flatnonzero(witnesses)
    return np.empty(0, dtype=int)


def _within_grid(points, scene, radius):
    voxels = points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]
    margin = 1. + radius * np.linalg.norm(scene.inverse[:3, :3], axis=1)
    return bool(np.all(voxels >= margin) and np.all(voxels <= np.asarray(scene.shape) - 1. - margin))


def _exterior_cell(center, a, b, radius, cell_radius, triangles, trusted, scene):
    # A cell's circumscribed sphere conservatively bounds the only part of
    # the tool axis from which this raster contact could originate.
    axis = b - a
    length = np.linalg.norm(axis)
    if length > EPSILON_MM:
        axis /= length
        origin = float((center - a) @ axis)
        perpendicular = np.linalg.norm(center - (a + origin * axis))
        reach = (radius + cell_radius) ** 2 - perpendicular ** 2
        if reach <= 0:
            return False
        extent = np.sqrt(reach)
        low, high = max(0., origin - extent), min(length, origin + extent)
        if low > high:
            return False
        probes = a + np.array([low, .5 * (low + high), high])[:, None] * axis
    else:
        probes = a[None, :]
    if not _within_grid(probes, scene, radius):
        return False
    return all(_side_witnesses(point, triangles, trusted, radius, 1, SUPPORT_MM).size for point in probes)


_CONTACT_FACE_CACHE_SIZE = 8
_CONTACT_FACE_MAX_TRIANGLES = 4096


class _VertexEditWitnesses:
    """One immutable byte of edit proximity and ownership per source vertex."""

    def __init__(self, vertex_count):
        self.flags = bytes(vertex_count)

    def edited_faces(self, surface, faces, triangles, edits, edit_tree, shift_bound):
        flags = np.frombuffer(self.flags, dtype=np.uint8)
        unseen = flags[faces] == 0
        if unseen.any():
            vertices, first = np.unique(faces[unseen], return_index=True)
            _, near = edit_tree.query(triangles[unseen][first], distance_upper_bound=2.5 + shift_bound)
            edited = (near < len(edits)) | np.isin(surface.owners[vertices], edits)
            flags = flags.copy()
            flags[vertices] = np.where(edited, 2, 1)
            self.flags = flags.tobytes()
        return (flags[faces] == 2).any(axis=1)


def _face_geometry(surface, projection, indices):
    faces = surface.faces[indices]
    triangles = projection.faces(surface, faces) if isinstance(projection, _PackedMotion) else projection[0][faces]
    return faces, triangles


def _face_witnesses(surface, projection, indices, edits, edit_tree, shift_bound, *, vertex_edits=None, geometry=None):
    faces, triangles = _face_geometry(surface, projection, indices) if geometry is None else geometry
    trusted = surface.trusted[indices]
    if vertex_edits is not None:
        trusted &= ~vertex_edits.edited_faces(surface, faces, triangles, edits, edit_tree, shift_bound)
    elif edit_tree is not None:
        _, near = edit_tree.query(triangles.reshape(-1, 3), distance_upper_bound=2.5 + shift_bound)
        trusted &= ~(near < len(edits)).reshape(len(faces), 3).any(axis=1)
        trusted &= ~np.isin(surface.owners[faces], edits).any(axis=1)
    if shift_bound:
        rest = surface.rest[faces]
        rest_normal = np.cross(rest[:, 1] - rest[:, 0], rest[:, 2] - rest[:, 0])
        current_normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        trusted &= np.einsum('ij,ij->i', rest_normal, current_normal) > 1e-10
    return faces, triangles, trusted


def _cached_face_witnesses(engine, surface, projection, indices, edits, edit_tree, shift_bound, *, geometry=None):
    # The face rows and their vertex/owner trust depend on the registered motion
    # and edits. Only the closest point on each face depends on the current probe.
    cached = getattr(engine, '_source_pial_contact_faces', None)
    prepare_vertices = edit_tree is not None and not reference_paths.use_reference('pial-edit-vertices')
    if (cached is None or cached[0] is not surface or cached[1] is not projection
            or cached[2] is not edit_tree or (cached[4] is not None) != prepare_vertices):
        vertex_edits = _VertexEditWitnesses(len(surface.ijk)) if prepare_vertices else None
        cached = engine._source_pial_contact_faces = surface, projection, edit_tree, {}, vertex_edits
    prepared, vertex_edits = cached[3:]
    if len(indices) <= _CONTACT_FACE_MAX_TRIANGLES:
        key = indices.tobytes()
        found = prepared.get(key)
        if found is not None:
            return found
        if len(prepared) < _CONTACT_FACE_CACHE_SIZE:
            found = _face_witnesses(surface, projection, indices, edits, edit_tree, shift_bound,
                                    vertex_edits=vertex_edits, geometry=geometry)
            if len(prepared) < _CONTACT_FACE_CACHE_SIZE:
                for rows in found:
                    rows.setflags(write=False)
                prepared[key] = found
            return found
    return _face_witnesses(surface, projection, indices, edits, edit_tree, shift_bound,
                           vertex_edits=vertex_edits, geometry=geometry)


def refine_contacts(engine, a, b, radius, contacts, cover=None):
    """Refine only supported intact pia, preserving deep and protected membership."""
    scene = engine.scene
    surface = _surface(scene)
    projection = _motion_result(engine, surface)
    packed = isinstance(projection, _PackedMotion)
    shift_bound = projection.bound if packed else projection[3]
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    labels = scene.labels.ravel()
    pial_contacts = {cell for cell in contacts if int(labels[cell]) in surface.regions}
    candidates = {cell for cell in pial_contacts if cell not in engine._protected_ids and cell not in surface.overlaps}
    support = SUPPORT_MM if candidates else INTERIOR_SUPPORT_MM if not pial_contacts else 0.
    indices = _candidates(surface.tree, a, b, radius + (support + .75 if support else 0.), surface.extent + shift_bound)
    if not len(indices):
        return contacts
    # The old and edited walls meet here. Preserve their own contact laws in
    # a band at the join rather than recreating intact pia over a cut.
    edits = _recent_edits(engine, surface)
    edit_tree = None
    if edits:
        cached = getattr(engine, '_source_pial_edits', None)
        if cached is None or cached[0] != edits:
            cached = engine._source_pial_edits = (edits, cKDTree(scene.points(edits)))
        edit_tree = cached[1]
    if reference_paths.use_reference('pial-contact-face-cache'):
        faces = surface.faces[indices]
        triangles = projection.faces(surface, faces) if packed else projection[0][faces]
        distances, _, closest = _triangle_distances(a, b, triangles, with_points=True)
        trusted = surface.trusted[indices]
        if edit_tree is not None:
            cut_probes = np.concatenate((triangles, closest[:, None, :]), axis=1)
            _, near = edit_tree.query(cut_probes.reshape(-1, 3), distance_upper_bound=2.5 + shift_bound)
            trusted &= ~(near < len(edits)).reshape(len(faces), 4).any(axis=1)
            trusted &= ~np.isin(surface.owners[faces], edits).any(axis=1)
        if shift_bound:
            rest = surface.rest[faces]
            rest_normal = np.cross(rest[:, 1] - rest[:, 0], rest[:, 2] - rest[:, 0])
            current_normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
            trusted &= np.einsum('ij,ij->i', rest_normal, current_normal) > 1e-10
    else:
        if reference_paths.use_reference('pial-deferred-trust'):
            faces, triangles, trusted = _cached_face_witnesses(engine, surface, projection, indices, edits, edit_tree,
                                                              shift_bound)
            distances, _, closest = _triangle_distances(a, b, triangles, with_points=True)
        else:
            faces, triangles = _face_geometry(surface, projection, indices)
            distances, _, closest = _triangle_distances(a, b, triangles, with_points=True)
            physical = distances <= radius + EPSILON_MM
            if physical.any():
                # Only physical hits can supply owners once any face touches.
                # Side witnesses still use the full ordered cover otherwise.
                indices, faces, triangles = indices[physical], faces[physical], triangles[physical]
                distances, closest = distances[physical], closest[physical]
            faces, triangles, trusted = _cached_face_witnesses(engine, surface, projection, indices, edits, edit_tree,
                                                              shift_bound, geometry=(faces, triangles))
        if edit_tree is not None and trusted.any():
            active = np.flatnonzero(trusted)
            _, near = edit_tree.query(closest[active], distance_upper_bound=2.5 + shift_bound)
            trusted = trusted.copy()
            trusted[active] &= ~(near < len(edits))
    physical = distances <= radius + EPSILON_MM
    if physical.any():
        owners = surface.owners[faces[physical & trusted]].ravel()
        return sorted(set(contacts).union(map(int, owners))) if len(owners) else contacts
    if not pial_contacts and distances.min() <= radius + INTERIOR_SUPPORT_MM:
        # A sphere may sit just inside a supported protrusion beyond the
        # coarse raster without touching the pial wall itself.
        probes = np.array([a, b]) if np.any(a != b) else a[None, :]
        if _within_grid(probes, scene, radius):
            witnesses = [_side_witnesses(point, triangles, trusted, radius, -1, INTERIOR_SUPPORT_MM)
                         for point in probes]
            if all(row.size for row in witnesses):
                owners = surface.owners[faces[np.concatenate(witnesses)]].ravel()
                return sorted(set(contacts).union(map(int, owners)))
    candidates.difference_update(edits)
    if not candidates or distances.min() > radius + SUPPORT_MM:
        return contacts
    # Keep every contact on which any of its current raster locations has
    # an ambiguous witness. Other parts of a long shaft may be deep inside
    # tissue, even when one part passes above a supported pial surface.
    if cover is None:
        locations = {cell: [cell] for cell in candidates}
    else:
        from .surgical_removal_field import _pairs
        locations = {}
        for spatial, cell in zip(*_pairs(engine, cover)):
            if cell in candidates:
                locations.setdefault(cell, []).append(spatial)
    exterior = set()
    for cell, spatial in locations.items():
        if all(_exterior_cell(center, a, b, radius, surface.cell_radius, triangles, trusted, scene)
               for center in scene.points(spatial)):
            exterior.add(cell)
    return [cell for cell in contacts if cell not in exterior]
