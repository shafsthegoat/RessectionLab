"""Batched rest-surface search for Sandbox Bring. Clearance always runs on the live world.

Each requested point gives several rings of anchors at different heights along the corridor.
The reference takes the first registered site for each anchor. The native index shortlists
triangle/ray pairs in source columns. All hit, reach and vessel tests use RAS+ millimetres.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from . import physics_world, surgical_patch_centre as centre, surgical_pial_boundary as pial
from .surgical_patch_centre import SITE_DEPTH_MM


def _in_cover(points, direction, centres, extent):
    """Membership in the same sphere union as surgical_vessel_surface._candidates.

    Only the nearest sample along each segment is needed. A face just beyond the end can
    still be in the cover and occlude a deeper hit. Apply the depth limit *after* selection.
    """
    start = points - direction * SITE_DEPTH_MM
    delta = (points + direction * SITE_DEPTH_MM) - start
    lengths = np.linalg.norm(delta, axis=1)
    steps = np.maximum(1, np.ceil(lengths / max(.5, extent)))
    along = np.einsum('ij,ij->i', centres - start, delta) / np.einsum('ij,ij->i', delta, delta)
    nearest = np.clip(np.rint(along * steps), 0, steps)
    sample = start + (nearest / steps)[:, None] * delta
    return np.linalg.norm(centres - sample, axis=1) <= np.hypot(extent, lengths / (2 * steps)) + 1e-7


class _Index:
    """Immutable geometry for one registered surface. There is no saved hand, pose or result."""

    def __init__(self, native, scene, surface, opening, vessels, outward, key):
        self.key = key
        self.source_vessels = vessels
        flap = np.column_stack(np.unravel_index(opening, scene.shape)[:2])
        self.columns = native.SiteIndex(surface.ijk, surface.faces, flap, *scene.shape[:2])
        pitch = np.linalg.norm(scene.affine[:3, :3], axis=0)
        self.direction = scene.affine[:3, 2] / pitch[2]
        self.offsets = np.asarray(centre._site_offsets(pitch))
        # An upper bound on the axial distance from an anchor to any centre in the cover.
        radius = np.hypot(surface.extent, max(.5, surface.extent) / 2)
        self.half_width = np.linalg.norm(scene.inverse[2, :3]) * (SITE_DEPTH_MM + radius + 1e-6)
        self.vessels = cKDTree(vessels - np.outer(vessels @ outward, outward))

    def hits(self, scene, surface, anchors):
        # A matrix-vector multiply per anchor retains the scalar rounding at half-cell ties.
        origins = (scene.inverse[:3, :3] @ anchors[:, :, None])[:, :, 0] + scene.inverse[:3, 3]
        # Only the first nonempty ray is needed when it passes all exact checks. Revisit
        # rejected rays' anchors with every offset, then restore the original anchor order.
        pending = np.arange(len(anchors))
        found = np.zeros(len(anchors), dtype=bool)
        sites, normals = np.empty_like(anchors), np.empty_like(anchors)
        for first_only in (True, False):
            pairs = self.columns.pairs(origins[pending], self.offsets, self.half_width, first_only)
            if not len(pairs):
                break
            result = self._select(scene, surface, anchors[pending], pairs)
            if result is not None:
                rows, points, directions = result
                ids = pending[rows]
                sites[ids], normals[ids], found[ids] = points, directions, True
            if first_only:
                # No face on any ray means there is nothing to retry.
                offered = np.unique(pairs[:, 0] // len(self.offsets))
                pending = offered[~found[offered]]
                if not len(pending):
                    break
        return (sites[found], normals[found]) if found.any() else None

    def _select(self, scene, surface, anchors, pairs):
        ray, face = pairs.T
        axes = scene.affine[:3, :3]
        shift = self.offsets[ray % len(self.offsets)]
        points = anchors[ray // len(self.offsets)] + shift[:, :1] * axes[:, 0] + shift[:, 1:] * axes[:, 1]
        hits = centre._ray_hits(points, self.direction, surface.rest[surface.faces[face]])
        if hits is None:
            return None
        rows, depth, sites, normals, projection = hits
        ray, face, points = ray[rows], face[rows], points[rows]
        near = np.flatnonzero(_in_cover(points, self.direction, surface.tree.data[face], surface.extent))
        if not len(near):
            return None
        # Outermost first, then the lower source face id on a tie, as in sorted(_candidates).
        order = near[np.lexsort((face[near], -depth[near], ray[near]))]
        first = order[np.r_[True, np.diff(ray[order]) != 0]]
        delta = sites[first] - points[first]
        distance = np.abs(delta @ self.direction)
        # Scalar dot and norm reductions can round differently at hard cut-offs.
        for i in np.flatnonzero(np.abs(distance - SITE_DEPTH_MM) < 1e-10):
            distance[i] = abs(delta[i] @ self.direction)
        allowed = surface.trusted[face[first]] & (projection[first] > 0.) & (distance <= SITE_DEPTH_MM)
        valid = first[allowed]
        if not len(valid):
            return None
        # Rays were numbered in anchor order, then by the reference's pitch-sorted offsets.
        chosen = valid[np.r_[True, np.diff(ray[valid] // len(self.offsets)) != 0]]
        return ray[chosen] // len(self.offsets), sites[chosen], normals[chosen]

    def vessel_counts(self, sites, vessels, outward):
        # The disk only shortlists. Reapply the strict cylinder test to the original points.
        near = self.vessels.query_ball_point(sites - np.outer(sites @ outward, outward), 4.5 + 1e-6)
        rows = np.repeat(np.arange(len(sites)), list(map(len, near)))
        rel = vessels[np.asarray([i for group in near for i in group], dtype=int)] - sites[rows]
        height = rel @ outward
        lateral = np.linalg.norm(rel - np.outer(height, outward), axis=1)
        inside = (lateral < 4.5) & (height > -1.) & (height < 40.)
        return np.bincount(rows[inside], minlength=len(sites))


def indexed_sites(scene, point, outward, e1, e2, vessels, opening, lifts, radii):
    """Return candidates in scalar order, [] for no sites, or None to use the scalar search."""
    native = physics_world.module()
    if not hasattr(native, 'SiteIndex'):
        return None
    surface = pial._surface(scene)
    index = getattr(surface, '_working_site_index', None)
    # _surface checks the pial binding. Only reuse the index with the same opening, frame,
    # axis and vessel array, without re-encoding unrelated scene metadata on every query.
    key = (tuple(opening), scene.shape, scene.affine.tobytes(), scene.inverse.tobytes(), tuple(outward))
    if index is not None and (index.key != key or index.source_vessels is not vessels):
        return None
    try:
        if index is None:
            scene.require_cache_source()
            # Keep extreme transforms on the original world-space tree. Publish the index only
            # after construction: overlapping readers can each safely finish a cold build.
            if np.linalg.cond(scene.affine[:3, :3]) > 100 or np.max(np.abs(scene.affine)) > 1e6:
                return None
            index = _Index(native, scene, surface, opening, vessels, outward, key)
            surface._working_site_index = index
        radius, degrees = np.array([(r, d) for r in radii for d in ((0,) if r == 0 else range(0, 360, 30))]).T
        angle = np.radians(degrees)[:, None]
        ring = radius[:, None] * (np.cos(angle) * e1 + np.sin(angle) * e2)
        anchors = np.concatenate([point + lift * outward + ring for lift in lifts])
        hits = index.hits(scene, surface, anchors)
    except OverflowError:
        # A valid but very wide or dense surface may exceed the bounded index or batch.
        return None
    if hits is None:
        return []
    sites, normals = hits
    offset = sites - point
    reach = np.linalg.norm(offset - np.outer(offset @ outward, outward), axis=1)
    for i in np.flatnonzero(np.abs(reach - radii[-1]) < 1e-10):
        reach[i] = np.linalg.norm(offset[i] - (offset[i] @ outward) * outward)
    keep = reach <= radii[-1]
    sites, normals = sites[keep], normals[keep]
    if not len(sites):
        return []
    # A site outside reach must not suppress a later site rounding to the same tenth of a mm.
    _, ids = np.unique(np.round(sites, 1), axis=0, return_index=True)
    ids.sort()
    counts = index.vessel_counts(sites[ids], vessels, outward)
    return [dict(site=sites[i], normal=normals[i], veins=int(count)) for i, count in zip(ids, counts)]
