"""Finite distal contact for the Frazier with the transported cut wall.

Revision 1: the operative capsule remains the broad phase. Only known retained
cut solids entirely outside the swept front plane can clear its fictitious
distal dome. The 1.5 mm radial envelope, all other instrument parts, and
unresolved or protected material keep the existing contact checks.

Revision 2 (opt-in, needs ``tubeContactRevision`` 1): the tip is its exact open
tube, the drawn annulus of ``frazier_suction_mouth`` (mouth plane, outer radius,
bore), not the dome. The tube law of ``surgical_passive_contact`` stops it
against retained tissue, and ``surgical_suction_acquisition`` captures on the
state of the aperture (``tube_working`` gives the contact cells it reports).
"""
from __future__ import annotations

import math

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from . import surgical_removal_field as removal
from .surgical_tool_profiles import frazier_suction_mouth

REVISION = 1
OPEN_TUBE_REVISION = 2
REVISIONS = (REVISION, OPEN_TUBE_REVISION)
REACH_MM = .25  # Assumed short range of tissue capture by vacuum at the open mouth.
_EPSILON_MM = 1e-6


def validate(engine, cut_revision, revision, *, tube=False):
    """``tube``: the declaration also carries ``tubeContactRevision`` (the revision-3 path has no tube law)."""
    from . import surgical_suction_traction as suction
    from .surgical_tissue_mechanics_v3 import CUT_BOUNDARY_REVISION

    if type(revision) is not int or revision not in REVISIONS:
        raise ValueError('INVALID_FRAZIER_CONTACT_REVISION')
    if revision == OPEN_TUBE_REVISION and not tube:
        raise ValueError('FRAZIER_CONTACT_REVISION_2_REQUIRES_TUBE_CONTACT')
    if (cut_revision != CUT_BOUNDARY_REVISION or not engine._operative or not suction.enabled(engine)
            or suction.profile(engine)['schema'] != suction.SCHEMA):
        raise ValueError('FRAZIER_CONTACT_REQUIRES_OPERATIVE_CUT_TRANSPORT_AND_SUCTION_V2')


def revision(engine):
    """The declared ``frazierContactRevision`` of the tissue mechanics, or None."""
    return engine.state.get('tissueMechanicsV3', {}).get('declaration', {}).get('frazierContactRevision')


def enabled(engine, slot):
    """The capture reach (and its cut-wall contact) applies: revision 1 or 2."""
    return slot['instrument'] == 'frazier_suction' and revision(engine) in REVISIONS


def exact_tube(engine, slot):
    """The slot is a Frazier whose tip is its exact open tube (revision 2)."""
    return slot['instrument'] == 'frazier_suction' and revision(engine) == OPEN_TUBE_REVISION


def open_tube(position, quaternion):
    """The exact open tube at a Frazier tool pose: ``(face, axis, outer, length, bore, open depth)``.

    The same cylinder tuple as ``surgical_passive_contact._cylinder_depth``. The mouth plane is
    ``frazier_suction_mouth().end``, the axis runs from the lumen's rear end to it (into tissue),
    and the lumen is open for its whole length (what the renderer draws as the annulus).
    """
    mouth = frazier_suction_mouth()
    pose = Rotation.from_quat(quaternion)
    direction = np.subtract(mouth.end, mouth.start).astype(float)
    length = float(np.linalg.norm(direction))
    face = np.asarray(position, float) + pose.apply(np.asarray(mouth.end, float))
    return face, pose.apply(direction / length), mouth.outer_radius_mm, length, mouth.inner_radius_mm, length


def remember_motion(slot, pose):
    """Keep the accepted segment's origin for witnesses at its endpoint after deformation or restore."""
    begin = {'position': list(slot['position']), 'quaternion': list(slot['quaternion'])}
    end = {key: [float(v) for v in pose[key]] for key in ('position', 'quaternion')}
    if begin != end:
        slot['frazierTubeMotionV1'] = {'from': begin, 'to': end}


def witness_origin(slot, position, quaternion, origin):
    pose = {'position': list(position), 'quaternion': list(quaternion)}
    if origin is not None and (list(origin['position']) != pose['position']
                               or list(origin['quaternion']) != pose['quaternion']):
        return origin
    motion = slot.get('frazierTubeMotionV1')
    return motion['from'] if motion is not None and motion['to'] == pose else None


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


def _box_hits(centres, axes, face, axis, z0, z1, inner, outer):
    """Section of a raster box against a finite annular cylinder."""
    from . import surgical_material_boundary as boundary
    from .surgical_suction_acquisition import _UNIT_CORNERS

    u, v = boundary.basis(axis)
    frame = np.column_stack((u, v, axis))
    corners = (_UNIT_CORNERS @ axes) @ frame
    return np.array([boundary._section_meets(*box.T.tolist(), z0, z1, inner, outer)
                     for box in (centres - face)[:, None, :] @ frame + corners], dtype=bool)


def tube_working(engine, pose):
    """Retained source owners in the metal and aperture, respectively, at the proposed pose."""
    from . import surgical_cusa_flat_tip as flat_tip, surgical_material_boundary as boundary

    face, axis, outer, length, bore, depth = open_tube(pose['position'], pose['quaternion'])
    rear, front = face - length * axis, face + REACH_MM * axis
    if boundary.polytope_law(engine):
        polys = boundary.polytopes(engine, rear, front, outer)
        metal = boundary.tube_touch(polys, face, axis, -length, 0., bore, outer)
        aperture = boundary.tube_touch(polys, face, axis, -depth, REACH_MM, 0., bore)
        return set(polys.owners[metal].tolist()), set(polys.owners[aperture].tolist())
    if removal.state(engine) is not None:
        samples = flat_tip.gather(engine, rear, front, outer + _EPSILON_MM)
        metal = flat_tip.annulus_gap(samples.centres, face, axis, bore, outer, length)
        aperture = flat_tip.cylinder_gap(samples.centres, front, axis, bore, depth + REACH_MM)
        return (set(samples.sources[metal <= samples.rho + _EPSILON_MM].tolist()),
                set(samples.sources[aperture <= samples.rho + _EPSILON_MM].tolist()))

    from .surgical_suction_acquisition import current_solids
    axes = engine.scene.affine[:3, :3].T
    solids = current_solids(engine, (rear + front) / 2., outer + (length + REACH_MM) / 2., axes)
    if not solids:
        return set(), set()
    ids, centres, _ = zip(*solids, strict=True)
    centres = np.asarray(centres)
    metal = _box_hits(centres, axes, face, axis, -length, 0., bore, outer)
    aperture = _box_hits(centres, axes, face, axis, -depth, REACH_MM, 0., bore)
    owners = engine.occupancy()

    def accepted(mask):
        return {int(cell) for cell, hit in zip(ids, mask, strict=True) if hit and cell >= 0} | {
            int(owner) for cell, hit in zip(ids, mask, strict=True) if hit and cell < 0
            for owner in owners.material_ids([-cell - 1])}

    return accepted(metal), accepted(aperture)


def uptake_cells(engine, position, quaternion):
    """Raster cells intersecting the tube's outer cylinder or the bore's reach disc, including void."""
    face, axis, outer, length, bore, _ = open_tube(position, quaternion)
    ids = np.asarray(engine.cells(face - length * axis, face + REACH_MM * axis, outer), dtype=np.int64)
    if not len(ids):
        return []
    centres = engine.scene.points(ids)
    axes = engine.scene.affine[:3, :3].T
    cylinder = _box_hits(centres, axes, face, axis, -length, 0., 0., outer)
    inlet = _box_hits(centres, axes, face, axis, 0., REACH_MM, 0., bore)
    return sorted(ids[cylinder | inlet].tolist())


def stationary_working(engine, tool, parameters, pose):
    from .surgical_motion import envelopes

    if revision(engine) == OPEN_TUBE_REVISION:
        metal, aperture = tube_working(engine, pose)
        return metal | aperture
    return {cell for capsule in envelopes(tool, parameters, pose['position'], pose['quaternion'])
            if capsule[3] != 'shaft'
            for cell in refine_working(engine, engine.touched(*capsule[:3]), capsule, pose, pose)}
