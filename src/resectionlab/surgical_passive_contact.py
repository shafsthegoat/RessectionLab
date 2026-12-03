"""Unilateral normal response of supported blunt tips on registered pia.

The stock dissector's rounded distal cap supplies a compressive normal
load through supported intact pia. Contact, motion, injury and removal
guards retain their own checked geometry.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from . import surgical_pial_boundary as pial
from .surgical_tool_profiles import PROFILE_INDEX, profile_segments

REVISION = 1
_EPSILON_MM = 1e-6
_SOFT = frozenset(('soft_tissue', 'brain', 'tumor'))


@dataclass(frozen=True)
class NormalWitnesses:
    faces: np.ndarray
    weights: np.ndarray
    normals: np.ndarray
    penetration: np.ndarray


def _posed_patch(engine, center, radius):
    if pial.PROPERTY not in engine.state:
        return None
    surface = pial._surface(engine.scene)
    projection = pial._motion_result(engine, surface)
    packed = isinstance(projection, pial._PackedMotion)
    bound = projection.bound if packed else projection[3]
    indices = pial._candidates(surface.tree, center, center, radius, surface.extent + bound)
    if not len(indices):
        return None
    edits = pial._recent_edits(engine, surface)
    edit_tree = None
    if edits:
        cached = getattr(engine, '_source_pial_edits', None)
        if cached is None or cached[0] != edits:
            cached = engine._source_pial_edits = edits, cKDTree(engine.scene.points(edits))
        edit_tree = cached[1]
    faces, triangles, trusted = pial._cached_face_witnesses(engine, surface, projection, indices, edits,
                                                           edit_tree, bound)
    if edit_tree is not None:
        # Contact close to recent removal or detached material is assigned to
        # the cut law. The intact surface must never be reintroduced there.
        distance, _ = edit_tree.query(center)
        if distance <= 2.5 + bound + radius:
            return None
    return surface, faces, triangles, trusted


def _material_is_supported(engine, surface, center, radius):
    labels = engine.scene.labels.ravel()
    return all(engine.by_label[int(labels[c])]['material'] in _SOFT
               and c not in engine._protected_ids and c not in surface.overlaps
               for c in engine.touched(center, center, radius))


def _blunt_frame(slot):
    start, end, radius, _, _ = next(part for part in profile_segments(PROFILE_INDEX['dissector'], 0.)
                                    if part[4] == 'blunt-hook')
    pose = Rotation.from_quat(slot['quaternion'])
    center = np.asarray(slot['position']) + pose.apply(end)
    axis = pose.apply(np.subtract(end, start))
    return center, axis / np.linalg.norm(axis), radius


def blunt_contact(engine, slot, maximum_depth_mm):
    """Nearest witnesses on the spherical distal cap of the modeled blunt hook."""
    center, axis, radius = _blunt_frame(slot)
    reach = radius + maximum_depth_mm
    posed = _posed_patch(engine, center, reach)
    if posed is None:
        return None
    surface, faces, triangles, trusted = posed
    distance, inward, points = pial._triangle_distances(center, center, triangles, with_points=True)
    if np.any((distance <= reach) & ~trusted):
        return None
    nearest = float(distance.min())
    if nearest > reach or nearest < radius - maximum_depth_mm:
        return None
    # Only the closest part of the blunt cap can supply point constraints.
    # Adjacent triangles may share that closest feature.
    near = (distance <= nearest + _EPSILON_MM) & (inward @ axis >= 0.)
    if not np.any(near) or not _material_is_supported(engine, surface, center, radius):
        return None
    inward, selected = inward[near], triangles[near]
    d = distance[near]
    normal = np.cross(selected[:, 1] - selected[:, 0], selected[:, 2] - selected[:, 0])
    exterior = np.einsum('ij,ij->i', normal, inward) < 0.
    if not exterior.all() or np.any(d <= _EPSILON_MM):
        return None
    # Edge witnesses use the radial normal of the rounded tool. The pial
    # winding above confirms tissue stays on the same side of the interface.
    barycentric = []
    for triangle, point in zip(selected, points[near], strict=True):
        uv = np.linalg.lstsq((triangle[1:] - triangle[0]).T, point - triangle[0], rcond=1e-12)[0]
        barycentric.append([1. - uv.sum(), uv[0], uv[1]])
    weights = np.maximum(np.asarray(barycentric), 0.)
    weights /= weights.sum(axis=1, keepdims=True)
    return NormalWitnesses(faces[near], weights, -inward / d[:, None], radius - d)


def validate(engine, revision):
    if type(revision) is not int or revision != REVISION:
        raise ValueError('INVALID_PASSIVE_CONTACT_REVISION')
    if not engine._operative or pial.PROPERTY not in engine.state:
        raise ValueError('PASSIVE_CONTACT_REQUIRES_REGISTERED_OPERATIVE_PIA')


def _node_contact_rows(engine, model, data, contacts):
    """Transpose the actual pial projection so virtual work is preserved."""
    surface = pial._surface(engine.scene)
    vertices = contacts.faces.ravel()
    rows = np.searchsorted(surface.motion_vertices, vertices)
    if np.any(rows >= len(surface.motion_vertices)) or np.any(surface.motion_vertices[rows] != vertices):
        return None
    motion = surface.motion_weights[rows].tocsr()
    columns = np.unique(motion.indices)
    source = surface.motion_cells[columns]
    blocked = set(engine.state['removed']) | engine._protected_ids | surface.overlaps
    blocked.update(c for hold in engine.state['holds'].values() for c in hold['cells'])
    # Coarse occupancy may miss supported pia extending outside its carrier.
    # A pial witness then still requires its explicit owners and all weights
    # to resolve to retained, unprotected cells in this mechanical domain.
    receivers = np.union1d(surface.owners[vertices], source)
    if not len(source) or any(int(c) not in data['rows'] or c in blocked for c in receivers):
        return None
    if any(data['volumes'][data['rows'][int(c)]] != 1. for c in receivers):
        return None
    source_rows = [data['rows'][int(c)] for c in source]
    node_weights = (motion[:, columns] @ data['interpolation'][source_rows]).toarray()
    weights = np.einsum('rf,rfn->rn', contacts.weights, node_weights.reshape(len(contacts.faces), 3, model.n))
    jacobian = (-contacts.normals[:, None, :] * weights[:, :, None]).reshape(len(weights), 3 * model.n)
    free = ~model.fixed.ravel()
    if not np.all(np.any(jacobian[:, free] != 0., axis=1)):
        return None
    return jacobian


def constraints(engine, model, data, active_hand):
    """Return the posed small-displacement normal constraints, if supported."""
    state = engine.state['tissueMechanicsV3']
    bound = state['material']['maximumCorotatedStrain'] * float(engine.scene.spacing.min())
    pairs = []
    for hand, slot in sorted(engine.state['slots'].items()):
        if (hand == active_hand or slot['instrument'] != 'dissector'
                or not slot['inserted'] or slot['active']):
            continue
        contacts = blunt_contact(engine, slot, bound)
        if contacts is None:
            continue
        jacobian = _node_contact_rows(engine, model, data, contacts)
        if jacobian is not None:
            pairs.append((hand, contacts, jacobian))
    return pairs


_MAX_ACTIVE_SET_UPDATES = 12
_FORCE_ROUNDING_N = 1e-10


def project(solver, pairs, previous, free, rot, mu, kappa):
    """Solve the small dual contact problem on top of the existing Hex tangent."""
    matrix = np.concatenate([jacobian for _, _, jacobian in pairs])
    per_point = np.concatenate([contacts.penetration for _, contacts, _ in pairs])
    demand = per_point + matrix @ (previous - free)
    active, responses = [], {}
    full = free
    multiplier = np.empty(0)
    for _ in range(_MAX_ACTIVE_SET_UPDATES + 1):
        missing = demand - matrix @ (full - free)
        worst = int(np.argmax(missing))
        if missing[worst] <= _EPSILON_MM:
            reactions = np.zeros(len(matrix))
            reactions[active] = multiplier
            stats = {}
            offset = 0
            for hand, contact, _ in pairs:
                count = len(contact.penetration)
                section = reactions[offset:offset + count]
                if np.any(section):
                    force = contact.normals.T @ section
                    stats[hand] = {'forceOnInstrumentRasN': force.tolist(),
                                   'magnitudeN': float(np.linalg.norm(force)),
                                   'sampleCount': int(np.count_nonzero(section)),
                                   'maximumPenetrationBeforeTickMm': max(0., float(contact.penetration.max()))}
                offset += count
            return full, stats
        if worst in active:
            break
        if worst not in responses:
            result, _, residual = solver.solve(rot, mu, kappa, matrix[worst], np.zeros_like(previous))
            if residual > solver.tol or not np.isfinite(result).all():
                break
            responses[worst] = result
        active.append(worst)
        while active:
            compliance = np.column_stack([responses[i] for i in active])
            schur = matrix[active] @ compliance
            multiplier = np.linalg.lstsq(schur, demand[active], rcond=1e-10)[0]
            least = int(np.argmin(multiplier))
            if multiplier[least] >= -_FORCE_ROUNDING_N:
                multiplier = np.maximum(multiplier, 0.)
                full = free + compliance @ multiplier
                break
            del active[least]
        if not active:
            full = free
            multiplier = np.empty(0)
    # An unresolved tangent never changes geometric admission or applies load.
    return free, None
