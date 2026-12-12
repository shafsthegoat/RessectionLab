"""Opt-in research split of the stock inactive CUSA guard and injury footprints.

The full conservative guard and active treatment envelope still adjudicate
their existing safety and treatment roles. The exposed registered cortex can
establish an exterior bounded hardware sweep for the injury ledger.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from . import surgical_cusa_v4 as cusa
from . import surgical_injury as injury
from . import surgical_pial_boundary as pial
from .surgical_tool_profiles import PROFILE_INDEX, profile_segments

FIELD = 'cusaPassiveContactRevision'
REVISION = 1
BODY_RADIUS = cusa.SHAFT_RADIUS_MM


def supported(engine):
    return (engine._operative and engine._operative_tool_revision == 3 and cusa.enabled(engine)
            and pial.PROPERTY in engine.state and injury.converting(engine))


def configure(engine, revision):
    if type(revision) is not int or revision != REVISION:
        raise ValueError('INVALID_CUSA_PASSIVE_CONTACT_REVISION')
    if FIELD in engine.state:
        raise ValueError('CUSA_PASSIVE_CONTACT_ALREADY_CONFIGURED')
    if not supported(engine):
        raise ValueError('CUSA_PASSIVE_CONTACT_REQUIRES_REGISTERED_OPERATIVE_CUSA_V4_INJURY_MODE')
    engine.state[FIELD] = revision
    return {'kind': 'cusa_passive_contact_enabled', 'revision': revision}


def rim_bound(start, end):
    """All orientations of stock rim at accepted origin fit this sweep bound."""
    start, end = np.asarray(start), np.asarray(end)
    return (start + end) * .5, BODY_RADIUS + float(np.linalg.norm(start - end)) * .5


def cortical_labels(engine):
    roles = engine.scene.properties['hostRehearsalV1']['layers']
    cortex = {row['name'] for row in roles if row['role'] == 'cortex'}
    return {label for label, row in engine.by_label.items() if row['name'] in cortex and row['material'] == 'soft_tissue'}


def support_planes_clear(origin, radius, patches):
    normal = np.cross(patches[:, 1] - patches[:, 0], patches[:, 2] - patches[:, 0])
    lengths = np.linalg.norm(normal, axis=1)
    separation = np.einsum('ij,ij->i', origin - patches[:, 0], normal)
    return bool(len(patches) and np.all(lengths > 1e-10)
                and np.all(separation > (radius + pial.EPSILON_MM) * lengths))


def whole_rim_exterior(engine, start, end, surface, edits, cortex):
    # Both clearance proofs use the existing conservative hardware query.
    # The outer 0.5 mm radius encloses the complete annulus in every orientation.
    cover = engine.cells(start, end, BODY_RADIUS)
    if len(engine.occupancy().material_ids(cover)) or len(engine.touched(start, end, BODY_RADIUS)):
        return False
    origin, swept = rim_bound(start, end)
    if not pial._within_grid(origin[None], engine.scene, swept):
        return False
    projection = pial._motion_result(engine, surface)
    shift_bound = projection.bound if isinstance(projection, pial._PackedMotion) else projection[3]
    indices = pial._candidates(surface.tree, origin, origin, swept + pial.SUPPORT_MM + .75,
                              surface.extent + shift_bound)
    if not len(indices):
        return False
    tree = None
    if edits:
        cached = getattr(engine, '_source_pial_edits', None)
        if cached is None or cached[0] != edits:
            cached = engine._source_pial_edits = edits, cKDTree(engine.scene.points(edits))
        tree = cached[1]
    if tree is not None and tree.query(origin)[0] <= 2.5 + shift_bound + swept:
        return False
    faces, triangles, trusted = pial._cached_face_witnesses(engine, surface, projection, indices, edits, tree,
                                                           shift_bound)
    near = pial._side_witnesses(origin, triangles, trusted, swept, 1, pial.SUPPORT_MM)
    if not len(near):
        # The radius bounds all possible rim orientations and the complete
        # translation. Require the entire bound to lie outside each supporting
        # oriented face plane. The original side heuristic remains unchanged.
        distances, _ = pial._triangle_distances(origin, origin, triangles)
        closest = float(distances.min(initial=np.inf))
        close_faces = distances <= closest + .75
        if swept + pial.EPSILON_MM < closest <= swept + pial.SUPPORT_MM and trusted[close_faces].all():
            # Every face incident to a nearest edge or vertex also shares
            # that distance. Include all ties and the registered .02 mm
            # witness tolerance. Farther triangles still bound distance and
            # trust, without extending their planes beyond their own faces.
            supports = distances <= closest + .02
            if support_planes_clear(origin, swept, triangles[supports]):
                near = np.flatnonzero(supports)
    if not len(near):
        return False
    labels = engine.scene.labels.ravel()
    owners = set(map(int, surface.owners[faces[near]].ravel()))
    return bool(owners) and all(cell >= 0 and int(labels[cell]) in cortex
                                and cell not in engine._protected_ids and cell not in surface.overlaps
                                for cell in owners)


def effect_only_receivers(engine, params, working_cells, shaft_cells, start, end):
    """Return only cortical memberships proved outside the inactive hardware."""
    if (not working_cells or not supported(engine) or params.get('operativeToolProfileV1') != PROFILE_INDEX['cusa']
            or params.get('radiusMm') != cusa.TIP_RADIUS_MM
            or params.get('shaftRadiusMm', BODY_RADIUS) != BODY_RADIUS):
        return set()
    distal = [row for row in profile_segments(PROFILE_INDEX['cusa'], 0.) if row[4] == 'shaft']
    if len(distal) != 1 or distal[0][1] != (0,0,0) or distal[0][2] != BODY_RADIUS:
        return set()
    cortex = cortical_labels(engine)
    surface = pial._surface(engine.scene)
    edits = pial._recent_edits(engine, surface)
    if not cortex or not whole_rim_exterior(engine, start, end, surface, edits, cortex):
        return set()
    labels = engine.scene.labels.ravel()
    blocked = set(engine._protected_ids) | surface.overlaps | set(edits) | set(shaft_cells)
    blocked.update(engine.__dict__.get('_operative_body_for_cell', ()))
    blocked.update(c for hold in engine.state['holds'].values() for c in hold['cells'])
    return {c for c in set(working_cells) - blocked if int(labels[c]) in cortex}
