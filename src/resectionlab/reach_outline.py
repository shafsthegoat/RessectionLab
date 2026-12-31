"""Sample the modelled tumour outline and prepare independent vessel envelopes."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .reach_geometry import Obstacles
from .surface_agreement import FULL, STIFF, unit


@dataclass
class Outline:
    points: np.ndarray
    cells: np.ndarray
    info: dict


def survey_axes(axis):
    """December 25 registration. Azimuth zero leans the handle anteriorly."""
    axis = unit(axis)
    seed = np.eye(3)[1 if abs(axis[1]) < .99 else 2]
    u = unit(seed - axis * (axis @ seed))
    v = np.cross(-axis, u)
    directions = {'straight': axis}
    for tilt in [20, 40, 60]:
        for azimuth in range(0, 360, 45):
            t, a = np.radians([tilt, azimuth])
            directions[f'{tilt}/{azimuth}'] = np.cos(t)*axis - np.sin(t)*(np.cos(a)*u + np.sin(a)*v)
    return directions


def _under_opening(grid, cells, axis, labels_only):
    """Nearest-cell bone shadow, 180 half-mm steps out, starting at label centres."""
    bone = [k for k, region in grid.regions.items() if region['material'] == 'bone']
    block = np.isin(grid.labels, bone)
    if labels_only:
        block.ravel()[grid.keys] = False
    else:
        block &= grid.mask.reshape(block.shape) != 0
    # All rays start at integer lattice points. Quantise their shared offsets
    # once, except for exact half-cell ties where rounding depends on parity.
    ray = -np.arange(0., 90., .5)[:, None] * (grid.inverse[:3, :3] @ axis)
    shifts = np.unique(np.rint(ray).astype(int), axis=0)
    ijk = np.stack(np.unravel_index(cells, block.shape), -1)
    if np.any(abs(ray - np.floor(ray) - .5) < 1e-12):
        shifts = ray
    pad = np.ceil(np.max(abs(shifts), axis=0)).astype(int)
    padded = np.pad(block, [(n, n) for n in pad])
    blocked = np.zeros(len(cells), bool)
    start = ijk + pad
    if shifts.dtype.kind == 'i':
        index = np.ravel_multi_index(start.T, padded.shape)
        for step in shifts @ (np.array(padded.strides) // padded.itemsize):
            blocked |= padded.ravel()[index + step]
    else:
        for shift in shifts:
            blocked |= padded[tuple((np.rint(ijk + shift).astype(int) + pad).T)]
    return cells[~blocked]


def sample_outline(grid, *, axis=None, spacing_mm=3., labels_only=False, removed=()):
    """Greedy RAS+ separation in stable label order, including empty labelled sites as such."""
    if not np.isfinite(spacing_mm) or spacing_mm <= 0:
        raise ValueError('Use a positive outline spacing in mm')
    axis = unit(np.round(-unit(grid.affine[:3, 2]), 3) if axis is None else axis)
    rim = [k for k, region in grid.regions.items() if region['name'] == 'Tumour rim']
    if not rim:
        raise ValueError('No modelled Tumour rim label in this start')
    keep = np.isin(grid.labels.ravel(), rim)
    keep[np.asarray(list(removed), int)] = False
    cells = _under_opening(grid, np.flatnonzero(keep), axis, labels_only)
    if not len(cells):
        raise ValueError('No labelled outline below this opening. Use a prepared exposure.')
    points = grid.ras(cells)
    tree, chosen = cKDTree(points), np.ones(len(cells), bool)
    for i, point in enumerate(points):
        if not chosen[i]:
            continue
        nearby = np.asarray(tree.query_ball_point(point, spacing_mm + 1e-10))
        later = nearby[nearby > i]
        distance = np.linalg.norm(points[later] - point, axis=1)
        chosen[later[distance < spacing_mm - 1e-10]] = False
        # Keep the scalar norm and strict comparison at a 3 mm tie.
        for j in later[abs(distance-spacing_mm) <= 1e-10]:
            if np.linalg.norm(point - points[j]) < spacing_mm:
                chosen[j] = False
    info = dict(labels=rim, spacingMm=spacing_mm, corridor=axis.tolist(), underOpening=len(cells),
                boneShadow='label excluding posed bodies' if labels_only else 'retained cells excluding posed bodies',
                sampling='Cell centres, 90 mm back in 0.5 mm steps, greedy in flat label order')
    return Outline(points[chosen], cells[chosen], info)


def prepared_outline(grid, engine, *, spacing_mm=3., axis=None):
    """Preserve the registration of label-defined openings with authored flaps.

    An opening cut into an intact grid instead needs the post-edit bone mask.
    In either case the collision test always uses the retained masks.
    """
    declared = bool(engine.scene.properties.get('preparedExposureV1')) and bool(len(grid.keys))
    return sample_outline(grid, spacing_mm=spacing_mm, axis=axis, labels_only=declared,
                          removed=engine.state.get('removed', ()))


def _shells(grid, cells, sizes):
    """Grid-ball dilation/erosion in physical mm. Empty beyond the domain.

    A cell enters at just one signed radius. Growth is an independent
    hypothetical full-cell overlay, even where it would overlap another
    label. It never removes a different label. Retained cells keep all cuts.
    """
    basis = grid.affine[:3, :3]
    shape = grid.labels.shape
    extents = np.ceil(sizes[-1] * np.linalg.norm(grid.inverse[:3, :3], axis=1)).astype(int)
    if np.prod(2*extents+1) > 50000:
        raise ValueError('Vessel envelope too large for this working grid')
    delta = np.indices(2*extents+1).reshape(3, -1).T - extents
    distance = np.linalg.norm(delta @ basis.T, axis=1)
    origin = np.stack(np.unravel_index(cells, shape), -1)
    present = np.zeros(grid.labels.size, bool)
    present[cells] = True
    included = present.copy()
    interior = np.ones(len(cells), bool)
    previous = 0.
    for step, radius in enumerate(sizes):
        remaining = interior.copy()
        added = np.zeros_like(present)
        for offset in delta[(distance > previous) & (distance <= radius + 1e-8)]:
            ijk = origin + offset
            valid = ((ijk >= 0) & (ijk < shape)).all(axis=1)
            keys = np.ravel_multi_index(ijk[valid].T, shape)
            interior[~valid] = False
            interior[valid] &= present[keys]
            added[keys] = True
        yield -step, cells[remaining & ~interior]
        yield step+1, np.flatnonzero(added & ~included)
        included |= added
        previous = radius + 1e-8
    yield -len(sizes), cells[interior]


def _source(region, layers):
    raw = str(layers.get(region['name']) or region.get('provenance') or 'UNKNOWN')
    for kind in ('estimated', 'assumed', 'supplied', 'generated', 'acquired'):
        if raw.lower().startswith(kind):
            return kind
    return 'UNKNOWN'


def layers_from(properties):
    host = properties.get('hostRehearsalV1') or {}
    return {r['name']: r.get('provenance') for r in host.get('layers', [])}


@dataclass
class Envelopes:
    obstacles: Obstacles
    structures: list
    variants: list
    enabled: np.ndarray  # [variant, group] -> structure number, or zero
    has_vessels: bool


def envelopes(grid, layers, sizes=(1., 2.)):
    sizes = tuple(float(size) for size in sizes)
    if len(sizes) > 5 or not all(0 < size <= 10 for size in sizes) or tuple(sorted(set(sizes))) != sizes:
        raise ValueError('Expected up to five positive increasing vessel offsets, at most 10 mm')
    structures, variable, groups, membership = [], [], [], []
    labels = grid.labels.ravel()
    moved_labels = labels[grid.keys]
    vessel_support = []
    for k, region in sorted(grid.regions.items()):
        name, material = region['name'], region['material']
        source = _source(region, layers)
        if material in STIFF:
            cells = np.flatnonzero((labels == k) & (grid.mask != 0))
            n = len(structures) + 1
            item = dict(id=n, label=k, name=name, material=material, provenance=source, posed=False, cells=len(cells))
            structures.append(item)
            # An assumed sheet cannot supply vessel evidence. A second,
            # populated label cannot replace a missing or unverified one.
            if material == 'vessel' and source != 'assumed':
                vessel_support.append(bool(len(cells)) and source != 'UNKNOWN')
            if not len(cells):
                item['support'] = 'UNKNOWN'
            elif material == 'vessel' and source == 'estimated' and sizes:
                variable.append(n)
                counts = np.zeros(2*len(sizes)+1, np.int64)
                for level, ids in _shells(grid, cells, sizes):
                    if not len(ids):
                        continue
                    masks = grid.mask[ids] if level <= 0 else np.full(len(ids), FULL, np.uint64)
                    groups.append((ids, masks, None))
                    membership.append((n, level))
                    counts[len(sizes)+level:] += len(ids)
                item['cellsByOffset'] = counts.tolist()
            else:
                groups.append((cells, grid.mask[cells], None))
                membership.append((n, -len(sizes)))
        moved = (moved_labels == k) & (grid.moved_mask != 0)
        if moved.any():
            n = len(structures)+1
            structures.append(dict(id=n, label=k, name=name, material=material, provenance=source,
                                   posed=True, poseProvenance='assumed', cells=int(moved.sum())))
            groups.append((grid.keys[moved], grid.moved_mask[moved], grid.moved[moved]))
            membership.append((n, -len(sizes)))
    if not groups:
        raise ValueError('No retained bone, dura, vessel or flap data for a rigid comparison')
    variants = [dict(structures=[], mm=0.)]
    enabled = [[n if level <= 0 else 0 for n, level in membership]]
    for step, radius in enumerate(sizes, 1):
        for affected in [[n] for n in variable] + ([variable] if len(variable) > 1 else []):
            for sign in (-1, 1):
                variants.append(dict(structures=affected, mm=sign*radius))
                enabled.append([n if level <= (sign*step if n in affected else 0) else 0 for n, level in membership])
    supported = bool(vessel_support) and all(vessel_support)
    return Envelopes(Obstacles.from_grid(grid, groups), structures, variants, np.array(enabled, int), supported)
