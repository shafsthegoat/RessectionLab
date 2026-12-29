"""Opt-in cortical veins traced on a contrast scan, placed on an operative working grid.

A ``resectionlab.vein-estimate.v1`` file records what one reader could trace on the
acquired scan: per branch a centreline with a diameter at every station, the
measurement's resolution, the point where the branch meets the dural sinus, and what
could not be traced. ``place`` turns it into working-grid cells, one region per
branch, and accounts for every cell it displaces.

The veins are an estimate, not reviewed anatomy, and their depth is the model's: the
builder's assumed epidural plane moves the modelled dura (and the brain estimate lies)
deeper than the scan's vein, so each station is moved along the grid's outward axis to
lie under the modelled dura, resting on the modelled brain surface where the gap is
wider than the vein. The move is recorded per station. A branch crosses the dura only
between its first station and the sinus it was seen to enter. Bone, scalp and vessels
the scene already holds are never replaced. Scenes without the declaration never call
this module.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from scipy import ndimage

SCHEMA = 'resectionlab.vein-estimate.v1'
PROPERTY = 'corticalVeinEstimateV1'
PROVENANCE = 'estimated venous anatomy'
ROLE = 'vein'
KIND, COLOUR = 'vein', '#6f5c86'
# The dura and the brain surface are looked for this far from a station along the outward axis.
COLUMN_REACH_MM = 8.
# A branch joins the scene's sinus only if the scene holds vessel cells this close to where the scan shows it enter.
SINUS_REACH_MM = 4.
BRAIN = ('cortex', 'white', 'deep', 'cerebellum', 'brainstem', 'tumour_rim', 'tumour_core')
SOLID = ('cortical_bone', 'cancellous_bone', 'skin', 'subcutaneous', 'extracranial')
VESSELS = ('vein', 'artery', 'angiography_vessel')
FACES = ndimage.generate_binary_structure(3, 1)


def _finite(values, shape=None):
    array = np.asarray(values, float)
    if not np.isfinite(array).all() or (shape is not None and array.shape != shape):
        raise ValueError('VEIN_ESTIMATE_INVALID: finite coordinates and diameters are required')
    return array


def validate(record, *, host_case_hash=None):
    """The checked record; every branch is one reader's estimate with a stated resolution."""
    if not isinstance(record, dict) or record.get('schema') != SCHEMA or record.get('provenance') != PROVENANCE:
        raise ValueError(f'VEIN_ESTIMATE_INVALID: a {SCHEMA} record with provenance "{PROVENANCE}" is required')
    if host_case_hash is not None and record.get('hostCaseHash') != host_case_hash:
        raise ValueError('VEIN_ESTIMATE_OTHER_HOST: the veins were traced for another head')
    if (type(record.get('readers')) is not int or record['readers'] < 1
            or not float(record.get('resolutionMm') or 0.) > 0.
            or not float(record.get('positionUncertaintyMm') or 0.) > 0.
            or not isinstance(record.get('omitted'), list)):
        raise ValueError('VEIN_ESTIMATE_INVALID: readers, resolution, position uncertainty and omissions are required')
    branches = record.get('branches')
    if not isinstance(branches, list) or not branches:
        raise ValueError('VEIN_ESTIMATE_INVALID: no branch')
    if len({row.get('id') for row in branches}) != len(branches) or len({row.get('name') for row in branches}) != len(branches):
        raise ValueError('VEIN_ESTIMATE_INVALID: branch ids and names must differ')
    for row in branches:
        if not row.get('id') or 'vein' not in str(row.get('name', '')).lower():
            raise ValueError('VEIN_ESTIMATE_INVALID: a branch needs an id and a name that says it is a vein')
        points = _finite(row['stationsRasMm'])
        diameters = _finite(row['diameterMm'], (len(points),))
        _finite(row['sinusEntryRasMm'], (3,))
        if points.ndim != 2 or points.shape[1] != 3 or len(points) < 2 or np.any(diameters <= 0.):
            raise ValueError('VEIN_ESTIMATE_INVALID: a branch needs two or more stations with positive diameters')
        if np.any(np.linalg.norm(np.diff(points, axis=0), axis=1) > 3.):
            raise ValueError('VEIN_ESTIMATE_INVALID: stations more than 3 mm apart leave an untraced gap')
    return record


def load(path, *, host_case_hash=None):
    return validate(json.loads(Path(path).read_text()), host_case_hash=host_case_hash)


def _dense(points, values, step):
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    at = np.linspace(0., arc[-1], max(2, int(math.ceil(arc[-1] / step)) + 1))
    return np.column_stack([np.interp(at, arc, points[:, a]) for a in range(3)]), np.interp(at, arc, values)


def _tube(shape, points, radii):
    """Cells whose centre lies in the tube, and a face-connected thread along its centreline."""
    tube, thread = np.zeros(shape, bool), np.zeros(shape, bool)
    last = None
    for point, radius in zip(points, radii):
        low = np.maximum(np.floor(point - radius).astype(int), 0)
        high = np.minimum(np.ceil(point + radius).astype(int) + 1, shape)
        window = tuple(slice(a, b) for a, b in zip(low, high))
        ijk = np.ogrid[window]
        tube[window] |= sum((axis - c) ** 2 for axis, c in zip(ijk, point)) <= radius ** 2
        cell = np.rint(point).astype(int)
        if np.any(cell < 0) or np.any(cell >= shape):
            raise ValueError('VEIN_ESTIMATE_OUTSIDE_GRID')
        if last is not None:
            step = last.copy()
            for axis in range(3):
                while step[axis] != cell[axis]:
                    step[axis] += int(np.sign(cell[axis] - step[axis]))
                    thread[tuple(step)] = True
        thread[tuple(cell)] = True
        last = cell
    return tube, thread


def _column(mask, i, j, k, reach):
    """Cells of ``mask`` in one column within ``reach`` of k."""
    low = max(0, int(k) - reach)
    return low + np.flatnonzero(mask[i, j, low:int(k) + reach + 1])


def place(record, role, shape, affine):
    """Cells of each branch on the working grid: ``(masks by branch id, receipt)``; ``role`` is not changed."""
    affine = np.asarray(affine, float)
    inverse = np.linalg.inv(affine)
    spacing = float(np.linalg.norm(affine[:3, 0]))
    to_grid = lambda points: np.asarray(points, float) @ inverse[:3, :3].T + inverse[:3, 3]
    to_ras = lambda ijk: np.asarray(ijk, float) @ affine[:3, :3].T + affine[:3, 3]
    absent = np.zeros(shape, bool)
    anywhere = lambda names: np.any([role.get(name, absent) for name in names], axis=0)
    dura, brain, solid, vessels = role['dura'], anywhere(BRAIN), anywhere(SOLID), anywhere(VESSELS)
    reach = int(round(COLUMN_REACH_MM / spacing))
    masks, rows, taken = {}, [], np.zeros(shape, bool)
    for branch in record['branches']:
        source, diameters = to_grid(branch['stationsRasMm']), np.asarray(branch['diameterMm'], float) / spacing
        points, widths = _dense(source, diameters, .25)
        if np.any(np.rint(points) < 2) or np.any(np.rint(points) >= np.array(shape) - 2):
            raise ValueError('VEIN_ESTIMATE_OUTSIDE_GRID: ' + str(branch['id']))
        radii = widths / 2.
        under, rest = np.full(len(points), np.nan), np.full(len(points), np.nan)
        for n, (point, radius) in enumerate(zip(points, radii)):
            ci, cj, ck = np.rint(point).astype(int)
            wide = int(math.floor(radius))
            floors = [cells.min() for a in range(-wide, wide + 1) for b in range(-wide, wide + 1)
                      if a * a + b * b <= radius * radius for cells in [_column(dura, ci + a, cj + b, ck, reach)] if len(cells)]
            if floors:
                # The dura steps with the grid: the vein follows its middle depth over the vein's width.
                level = float(np.median(floors))
                under[n] = level - .5 - radius
                top = _column(brain, ci, cj, ck, reach)
                top = top[top < level]
                if len(top):
                    rest[n] = top.max() + .5 + radius
        known = np.isfinite(under)
        if not known.any():
            raise ValueError('VEIN_ESTIMATE_NOT_UNDER_MODELLED_DURA: ' + str(branch['id']))
        at = np.arange(len(points))
        under = np.interp(at, at[known], under[known])
        resting = np.where(np.isfinite(rest), np.minimum(rest, under), under)
        # Smoothed over 2 mm along the vessel; never above the underside of the dura.
        depth = np.minimum(ndimage.uniform_filter1d(resting, 9, mode='nearest'), under)
        placed = np.column_stack((points[:, :2], depth))
        tube, thread = _tube(shape, placed, radii)
        i, j, k = np.ogrid[:shape[0], :shape[1], :shape[2]]
        near = np.zeros(shape, bool)
        for a, b, c in np.unique(np.rint(placed).astype(int), axis=0):
            near[max(a - 3, 0):a + 4, max(b - 3, 0):b + 4, max(c - reach, 0):c + reach + 1] = True
        floor = np.where((dura & near).any(axis=2), np.argmax(dura & near, axis=2), shape[2])[:, :, None]
        blocked = solid | vessels | taken
        cells = (tube | thread) & ~blocked & ~dura & (k < floor)
        # The branch reaches the sinus where the scan shows it entering; only here may it cross the dura.
        entry = to_grid(branch['sinusEntryRasMm'])
        distance, nearest = ndimage.distance_transform_edt(~vessels, return_indices=True)
        start = np.rint(entry).astype(int)
        gap = float(distance[tuple(start)]) * spacing
        joins = gap <= SINUS_REACH_MM
        crossing = np.zeros(shape, bool)
        if joins:
            target = np.array([nearest[a][tuple(start)] for a in range(3)], float)
            ends = [placed[0], entry] if np.any(np.rint(target) == np.rint(entry)) and gap == 0. else [placed[0], entry, target]
            line, width = _dense(np.array(ends), np.full(len(ends), widths[0]), .25)
            tube, thread = _tube(shape, line, width / 2.)
            crossing = (tube | thread) & ~blocked & ~cells
            cells |= crossing
        parts, count = ndimage.label(cells, FACES)
        sizes = np.bincount(parts.ravel())[1:]
        if not count:
            raise ValueError('VEIN_ESTIMATE_NO_CELLS: ' + str(branch['id']))
        whole = parts == int(sizes.argmax()) + 1
        # Loose cells cut off by a dural or bony step are left out; a branch that falls apart is refused.
        if whole.sum() < .95 * cells.sum():
            raise ValueError(f'VEIN_ESTIMATE_BRANCH_IN_PIECES: {branch["id"]} {sizes.tolist()}')
        # Two branches seen entering at one point share their last cells: the second joins the first beside the sinus.
        around = ndimage.binary_dilation(whole, FACES)
        meets = (['sinus'] if (around & vessels).any() else []) + [
            name for name, mask in masks.items() if (around & mask).any()]
        if joins and not meets:
            raise ValueError('VEIN_ESTIMATE_SINUS_NOT_REACHED: ' + str(branch['id']))
        taken |= whole
        masks[branch['id']] = whole
        station = np.array([int(np.argmin(np.linalg.norm(points - p, axis=1))) for p in source])
        rows.append({
            'id': branch['id'], 'name': branch['name'], 'cells': int(whole.sum()),
            'looseCellsLeftOut': int(cells.sum() - whole.sum()), 'joinsSinus': bool(joins),
            'meets': meets, 'sinusGapMm': round(gap, 2), 'sinusCrossingCells': int((crossing & whole).sum()),
            'displacedCells': {name: int((whole & mask).sum()) for name, mask in sorted(role.items())
                               if name not in VESSELS and (whole & mask).any()},
            'placedRasMm': np.round(to_ras(placed[station]), 3).tolist(),
            'inwardShiftMm': np.round((source[:, 2] - depth[station]) * spacing, 2).tolist()})
        rows[-1]['displacedCells']['unlabelled space'] = int(whole.sum() - (
            whole & np.any([mask for name, mask in role.items() if name != 'air'], axis=0)).sum())
    return masks, {'method': __doc__.split('\n\n')[2].replace('\n', ' '), 'branches': rows}


def declaration(record, receipt):
    """The scene property: what was read on the scan and where the model put it."""
    placed = {row['id']: row for row in receipt['branches']}
    return {**{key: value for key, value in record.items() if key != 'branches'}, 'placement': receipt['method'],
            'branches': [{**row, 'placement': {key: value for key, value in placed[row['id']].items()
                                               if key not in ('id', 'name')}} for row in record['branches']]}
