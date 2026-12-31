"""Rigid, straight access to a set of RAS+ points on an immutable Sandbox start.

A row is a capsule or a coaxial flat-ended tube from the instrument catalogue.
In the frame looking down the shaft, each retained sample has a fixed x,y.
Its first intercept is the upper surface of the row at that x,y, minus its z.
No travel step, tissue dynamics, path planning or patient inference.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from . import physics_clearance as clearance
from .surface_agreement import BITS, OFFSETS, unit


@dataclass
class Obstacles:
    centres: np.ndarray  # stationary and posed centres, each in exactly one place
    masks: np.ndarray  # 4^3 samples, in native bit order
    group: np.ndarray  # one fixed structure or one shell of a vessel
    posed: np.ndarray
    offsets: np.ndarray

    @classmethod
    def from_grid(cls, grid, groups):
        """Each (keys, masks, moved centres or None) is tested just once across variants."""
        centres, occupied, indices, posed = [], [], [], []
        for index, (keys, masks, moved) in enumerate(groups):
            centres.append(grid.ras(keys) if moved is None else moved)
            occupied.append(masks)
            indices.append(np.full(len(keys), index, np.int32))
            posed.append(np.full(len(keys), moved is not None, bool))
        return cls(np.vstack(centres), np.concatenate(occupied), np.concatenate(indices),
                   np.concatenate(posed), OFFSETS @ grid.affine[:3, :3].T)


def _frame(axis):
    x = unit(np.cross(axis, [0., 1., 0.] if abs(axis[1]) < .99 else [1., 0., 0.]))
    return np.column_stack((x, np.cross(axis, x), axis))


def _contact_solids(scene, instrument, pose, aperture):
    """Native contact replaces the working capsule cover when it has an exact tube or suction mouth."""
    from . import physics_world

    native = physics_world.module()
    if native is None:
        raise ValueError('Build the native physics module before measuring the contact solid.')
    return native.tool_solids(scene, instrument, pose, aperture)


def _rows(scene, instrument, pose, aperture, working_space):
    if working_space:
        # Only the historical standing study used the working-space
        # comparator for stationary material. Ignore its zero-radius rim.
        solid = scene.posed_tool(instrument, pose, aperture)
        return [(r[:3], r[3:6], r[6], False) for r in clearance._tool_solid(solid) if r[6] > 0]
    return [(np.asarray(r['a']), np.asarray(r['b']), r['radius'], r['tube'])
            for r in _contact_solids(scene, instrument, pose, aperture)]


def _intercepts(points, a, b, radius, flat, standing):
    """Return back distances at first touch and the part responsible, per sample.

    For an oblique capsule, maximise z along the segment plus the circular
    cap height. In the projected frame, x lies along the segment and y is
    normal to it. The unconstrained maximum has centre x + u_z sqrt(r²-y²)
    where u is the 3D segment unit vector. Clamp to include both round ends.
    """
    x, y, z = np.moveaxis(points - a, -1, 0)
    v = b - a
    lateral = np.hypot(v[0], v[1])
    axial = lateral < 1e-9
    if axial:
        distance2 = x*x + y*y
        cap_z = b[2]
    else:
        along = (x*v[0] + y*v[1]) / lateral
        perp2 = ((x*v[1] - y*v[0]) / lateral)**2
        slack = np.sqrt(np.maximum(0., radius**2 - perp2))
        t = np.clip((along + slack * v[2] / np.linalg.norm(v)) / lateral, 0., 1.)
        distance2 = perp2 + (along - t*lateral)**2
        cap_z = a[2] + t*v[2]
    front = cap_z if flat else cap_z + np.sqrt(np.maximum(0., radius**2 - distance2))
    back = front - points[..., 2]
    inside = (distance2 <= radius**2) & (back >= 0.)
    if standing:
        # This answers whether the tool fits *at the point*, not on the way.
        if flat:
            inside &= z >= 0.
            part_z = points[..., 2]
        elif axial:
            inside &= distance2 + np.minimum(z, 0.)**2 <= radius**2
            part_z = np.clip(points[..., 2], a[2], b[2])
        else:
            t = np.clip(((points-a) @ v) / (v @ v), 0., 1.)
            d = points-a-t[..., None]*v
            inside &= np.sum(d*d, axis=-1) <= radius**2
            part_z = a[2] + t*v[2]
    else:
        part_z = front
    return np.where(inside, back, -np.inf), part_z >= -clearance.TIP_MM


def _test_pairs(sites, cells, projected, offsets, targets, obstacles, a, b, radius, flat,
                standing, best, at_tip, interrupted):
    """Bound the temporary expansion into retained subcells. Resolve ties deterministically."""
    for start in range(0, len(cells), 4096):
        if interrupted():
            raise InterruptedError('Reach comparison closed')
        k, i = cells[start:start+4096], sites[start:start+4096]
        g = obstacles.group[k]
        delta = projected[k] - targets[i]
        could_win = b[2] + radius - delta[:, 2] - offsets[:, 2].min() >= best[g, i]
        k, i, g, delta = k[could_win], i[could_win], g[could_win], delta[could_win]
        if not len(k):
            continue
        points = delta[:, None] + offsets
        back, tip = _intercepts(points, a, b, radius, flat, standing)
        back[((obstacles.masks[k, None] >> BITS) & 1) == 0] = -np.inf
        first = back.max(axis=1)
        np.maximum.at(best, (g, i), first)
        winners = np.flatnonzero((first == best[g, i]) & np.isfinite(first))
        if len(winners):
            tip = np.broadcast_to(tip, back.shape)
            at_tip[g[winners], i[winners]] = tip[winners, back[winners].argmax(axis=1)]


def contacts(obstacles, n_groups, scene, instrument, targets, axis, roll, aperture, *,
             standing=False, interrupted=lambda: False):
    """Per obstacle group and target, mm short at first rigid contact, or -inf.

    The normal test starts in air beyond the most proximal obstacle. The
    December standing check uses its recorded 0.7 mm route allowance, thin
    probe floor and 0.01 mm saved coordinates for the posed-flap comparison.
    """
    q = clearance.quaternion_about(axis, roll)
    pose = dict(position=[0., 0., 0.], quaternion=q.tolist())
    frame = _frame(axis)
    projected = obstacles.centres @ frame
    offsets = obstacles.offsets @ frame
    span = float(np.linalg.norm(offsets, axis=1).max())
    best = np.full((n_groups, len(targets)), -np.inf)
    at_tip = np.zeros(best.shape, bool)
    for moved in ([False, True] if standing else [None]):
        rows = _rows(scene, instrument, pose, aperture, working_space=standing and not moved)
        if not rows:
            raise ValueError('This instrument has no registered solid')
        uvz = (targets.round(2) if moved else targets) @ frame
        tree = cKDTree(uvz[:, :2])
        low, high = uvz.min(axis=0), uvz.max(axis=0)
        for start, end, radius, flat in rows:
            if interrupted():
                raise InterruptedError('Reach comparison closed')
            a, b = start @ frame, end @ frame
            if flat and np.linalg.norm(b[:2] - a[:2]) > 1e-7:
                raise ValueError('A non-axial flat tube cannot be swept')
            if b[2] < a[2]:
                a, b = b, a
            if standing:
                allowance = clearance.ROUTE_PENETRATION_MM
                floor = 0. if moved else min(radius, clearance.FREEDOM_PROBE_MM)
                radius = max(radius - allowance, floor)
                if flat:
                    a[2] += allowance
                    b[2] -= allowance
                if radius <= 0 or b[2] < a[2]:
                    continue
            reach = radius + span
            keep = projected[:, 2] <= high[2] + b[2] + reach
            if standing:
                keep &= (projected[:, 2] >= low[2] + a[2] - reach) & (obstacles.posed == moved)
            for j in (0, 1):
                keep &= projected[:, j] >= low[j] + min(a[j], b[j]) - reach
                keep &= projected[:, j] <= high[j] + max(a[j], b[j]) + reach
            ids = np.flatnonzero(keep)
            if not len(ids):
                continue
            # Broad phase in the plane normal to the approach. Nearest cells
            # from outside first so a known earlier stop can prune later ones.
            ids = ids[np.argsort(projected[ids, 2], kind='stable')]
            middle = (a[:2] + b[:2]) / 2
            reach += np.linalg.norm(a[:2] - middle)
            for first in range(0, len(ids), 8192):
                candidates = ids[first:first+8192]
                centres = projected[candidates, :2] - middle
                pairs = cKDTree(centres).sparse_distance_matrix(tree, reach, output_type='coo_matrix')
                if pairs.nnz:
                    _test_pairs(pairs.col, candidates[pairs.row], projected, offsets, uvz, obstacles,
                                a, b, radius, flat, standing, best, at_tip, interrupted)
    return best, at_tip, q
