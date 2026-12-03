"""Finite distal contact for the Frazier with the transported cut wall.

The operative capsule remains the broad phase. Only known retained cut solids
entirely outside the swept front plane can clear its fictitious distal dome.
The 1.5 mm radial envelope, all other instrument parts, and unresolved or
protected material keep the existing contact checks.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from . import surgical_removal_field as removal
from .surgical_tool_profiles import frazier_suction_mouth

REVISION = 1
REACH_MM = .25  # Assumed short range of tissue capture by vacuum at the open mouth.
_EPSILON_MM = 1e-6


def validate(engine, cut_revision, revision):
    from . import surgical_suction_traction as suction
    from .surgical_tissue_mechanics_v3 import CUT_BOUNDARY_REVISION

    if type(revision) is not int or revision != REVISION:
        raise ValueError('INVALID_FRAZIER_CONTACT_REVISION')
    if (cut_revision != CUT_BOUNDARY_REVISION or not engine._operative or not suction.enabled(engine)
            or suction.profile(engine)['schema'] != suction.SCHEMA):
        raise ValueError('FRAZIER_CONTACT_REQUIRES_OPERATIVE_CUT_TRANSPORT_AND_SUCTION_V2')


def enabled(engine, slot):
    return (slot['instrument'] == 'frazier_suction' and engine.state.get('tissueMechanicsV3', {})
            .get('declaration', {}).get('frazierContactRevision') == REVISION)


def _front_sweep(start, end):
    first, last = np.asarray(start['position']), np.asarray(end['position'])
    mouth = frazier_suction_mouth()
    mouth_end = np.asarray(mouth.end)
    q0, q1 = start['quaternion'], end['quaternion']
    if np.array_equal(q0, q1):
        mid = Rotation.from_quat(q0)
        turn = 0.
    else:
        rotations = Rotation.from_quat([q0, q1])
        turn = 2. * math.sin((rotations[1] * rotations[0].inv()).magnitude() / 4.)
        mid = Slerp([0., 1.], rotations)(.5)
    centre = (first + last) * .5 + mid.apply(mouth_end)
    axis = mid.apply(mouth_end - mouth.start)
    move = np.linalg.norm(last - first) * .5 + turn * np.linalg.norm(mouth_end)
    return centre, axis / np.linalg.norm(axis), move, turn


def refine_working(engine, contacts, capsule, start, end):
    """Keep each known cut owner if any retained tetrahedron could reach the tool."""
    if not contacts:
        return contacts
    a, b, radius, _ = capsule
    field = removal.state(engine)
    transport, _, near = removal._cut_transport(engine, field, a, b, radius)
    if not len(near):
        return contacts
    labels = engine.scene.labels.ravel()
    protected = engine._protected_ids
    candidates = np.array([c for c in np.intersect1d(near, list(contacts)) if c not in protected
                           and engine.by_label[int(labels[c])]['material'] in ('soft_tissue', 'brain', 'tumor')])
    if not len(candidates):
        return contacts
    protected = evidence_overlaps(engine)
    candidates = np.array([c for c in candidates if c not in protected], dtype=np.int64)
    frame = removal._frame(engine, field['declaration']['subSamplesPerAxis'])
    centre, axis, move, turn = _front_sweep(start, end)
    resolved, possible = set(), set()
    padded = radius + _EPSILON_MM
    for known, owners, boxes in removal._retained_boxes(transport, frame, field, candidates):
        resolved.update(known.tolist())
        relative = boxes - centre
        front = relative @ axis - turn * np.linalg.norm(relative, axis=2)
        # concavity makes the minimum of this lower bound occur at a corner;
        # every point inside the tetrahedron then stays ahead of the end plane.
        in_slab = (front <= move + _EPSILON_MM).any(axis=1)
        boxes, owners = boxes[in_slab], owners[in_slab]
        if not len(boxes):
            continue
        low, high = boxes.min(axis=1), boxes.max(axis=1)
        bound = np.linalg.norm(high - low, axis=1) * .5
        close = removal.segment_distance_squared((low + high) * .5, a, b) <= (padded + bound) ** 2
        boxes, owners = boxes[close], owners[close]
        if not len(boxes):
            continue
        tetrahedra = boxes[:, removal._TETRAHEDRA].reshape(-1, 4, 3)
        hit = removal._tetrahedron_contact(a, b, tetrahedra, padded).reshape(-1, 6).any(axis=1)
        possible.update(owners[hit].tolist())
    cleared = resolved - possible
    if cleared and 'sourcePialBoundaryV1' in engine.state:
        from .surgical_pial_boundary import refine_contacts

        # An independently supported pial hit is outside this cut-wall law.
        cleared.difference_update(refine_contacts(engine, a, b, radius, []))
    return [c for c in contacts if c not in cleared] if cleared else contacts


def evidence_overlaps(engine):
    from .surgical_pial_boundary import _overlaps, _surface

    if 'sourcePialBoundaryV1' in engine.state:
        return _surface(engine.scene).overlaps
    cached = engine.__dict__.get('_frazier_evidence_overlaps')
    if cached is None or cached[0] is not engine.scene:
        cached = engine._frazier_evidence_overlaps = engine.scene, _overlaps(engine.scene)
    return cached[1]


def stationary_working(engine, tool, parameters, pose):
    from .surgical_motion import envelopes

    return {cell for capsule in envelopes(tool, parameters, pose['position'], pose['quaternion'])
            if capsule[3] != 'shaft'
            for cell in refine_working(engine, engine.touched(*capsule[:3]), capsule, pose, pose)}
