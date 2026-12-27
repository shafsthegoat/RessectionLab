"""Unilateral normal response of supported blunt tips on registered pia.

The stock dissector's rounded distal cap supplies a compressive normal
load through supported intact pia. Contact, motion, injury and removal
guards retain their own checked geometry.
"""
from __future__ import annotations

from dataclasses import dataclass

import contextlib
import functools
import json

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation, Slerp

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


def moving_hands(active_hand):
    """The hands under their own motion law: None, one hand, or a set of hands (a quantum may carry two)."""
    if active_hand is None:
        return frozenset()
    if isinstance(active_hand, str):
        return frozenset((active_hand,))
    return frozenset(active_hand)


def constraints(engine, model, data, active_hand):
    """Return the posed small-displacement normal constraints, if supported."""
    state = engine.state['tissueMechanicsV3']
    bound = state['material']['maximumCorotatedStrain'] * float(engine.scene.spacing.min())
    pairs = []
    moving = moving_hands(active_hand)
    for hand, slot in sorted(engine.state['slots'].items()):
        if (hand in moving or slot['instrument'] != 'dissector'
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


# --------------------------------------------------------------------------- tissue mechanics revision 4
# Revision 4 records why a supported tip supplies no load instead of
# returning silently, accepts partly removed receivers (their stiffness is
# already scaled by retained volume), admits indentation up to the full cap
# radius and resolves the tip scale with a Hertz near field (see
# ``project_compliant``). Revision 3 above is unchanged.

def _posed_patch_status(engine, center, radius):
    if pial.PROPERTY not in engine.state:
        return None, 'no-registered-pia'
    surface = pial._surface(engine.scene)
    projection = pial._motion_result(engine, surface)
    packed = isinstance(projection, pial._PackedMotion)
    bound = projection.bound if packed else projection[3]
    indices = pial._candidates(surface.tree, center, center, radius, surface.extent + bound)
    if not len(indices):
        return None, 'no-contact'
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
        distance, _ = edit_tree.query(center)
        if distance <= 2.5 + bound + radius:
            return None, 'cut-wall-law'
    return (surface, faces, triangles, trusted), None


def blunt_contact_status(engine, slot):
    """(witnesses or None, reason, cap radius) for the dissector cap; indentation up to the cap radius."""
    center, axis, radius = _blunt_frame(slot)
    maximum_depth_mm = radius
    reach = radius + maximum_depth_mm
    posed, reason = _posed_patch_status(engine, center, reach)
    if posed is None:
        return None, reason, radius
    surface, faces, triangles, trusted = posed
    distance, inward, points = pial._triangle_distances(center, center, triangles, with_points=True)
    if np.any((distance <= reach) & ~trusted):
        return None, 'untrusted-pia', radius
    nearest = float(distance.min())
    if nearest > reach:
        return None, 'no-contact', radius
    if nearest < radius - maximum_depth_mm:
        return None, 'depth-exceeds-cap', radius
    near = (distance <= nearest + _EPSILON_MM) & (inward @ axis >= 0.)
    if not np.any(near):
        return None, 'no-contact', radius
    if not _material_is_supported(engine, surface, center, radius):
        return None, 'unsupported-material', radius
    inward, selected = inward[near], triangles[near]
    d = distance[near]
    normal = np.cross(selected[:, 1] - selected[:, 0], selected[:, 2] - selected[:, 0])
    exterior = np.einsum('ij,ij->i', normal, inward) < 0.
    if not exterior.all() or np.any(d <= _EPSILON_MM):
        return None, 'interior-witness', radius
    barycentric = []
    for triangle, point in zip(selected, points[near], strict=True):
        uv = np.linalg.lstsq((triangle[1:] - triangle[0]).T, point - triangle[0], rcond=1e-12)[0]
        barycentric.append([1. - uv.sum(), uv[0], uv[1]])
    weights = np.maximum(np.asarray(barycentric), 0.)
    weights /= weights.sum(axis=1, keepdims=True)
    return NormalWitnesses(faces[near], weights, -inward / d[:, None], radius - d), None, radius


def _retained_pial_rows(engine, vertices):
    from . import surgical_material_boundary as boundary
    from . import surgical_tissue_mechanics_v3 as hex8

    # Use the committed transport even at zero local displacement. The pia
    # can skip applying that zero offset, but its derivative still carries load.
    transport = hex8.cut_transport(engine)
    if transport is None or transport.background is None or not len(transport.owner_ids):
        return None
    rows, owners, elements, weights = pial.retained_hex_binding(
        engine.scene, boundary.table(engine), transport, tuple(engine.state['removed']))
    positions = np.searchsorted(rows, vertices)
    if np.any(positions >= len(rows)) or np.any(rows[positions] != vertices) or np.any(elements[positions] < 0):
        return None
    return owners[positions], elements[positions], weights[positions]


def _node_rows_revision4(engine, model, data, contacts, size):
    surface = pial._surface(engine.scene)
    vertices = contacts.faces.ravel()
    rows = np.searchsorted(surface.motion_vertices, vertices)
    if np.any(rows >= len(surface.motion_vertices)) or np.any(surface.motion_vertices[rows] != vertices):
        return None, 'witness-without-motion-weights'
    motion = surface.motion_weights[rows].tocsr()
    columns = np.unique(motion.indices)
    source = surface.motion_cells[columns]
    receivers = np.union1d(surface.owners[vertices], source)
    registered = 'backgroundShiftPhase' in data
    retained = _retained_pial_rows(engine, vertices) if registered else None
    if retained is not None:
        # Keep the registered owner and source stencil checks and apply the
        # same guards to any neighbour that actually receives the load.
        receivers = np.union1d(receivers, retained[0])
    if not len(source) or any(int(c) not in data['rows'] for c in receivers):
        return None, 'receiver-outside-patch'
    blocked = set(engine.state['removed']) | engine._protected_ids | surface.overlaps
    blocked.update(c for hold in engine.state['holds'].values() for c in hold['cells'])
    if any(c in blocked for c in receivers):
        return None, 'receiver-removed-protected-or-held'
    receiver_rows = np.array([data['rows'][int(c)] for c in receivers])
    if np.any(data['volumes'][receiver_rows] <= 0.):
        return None, 'receiver-emptied'
    if registered:
        if retained is None:
            return None, 'receiver-unsupported'
        _, elements, corner_weights = retained
        # Background shift is fixed during the local solve. Transpose only
        # the local Hex8 displacement of the exact retained piece at each vertex.
        node_weights = np.zeros((len(vertices), model.n))
        np.put_along_axis(node_weights, model.elements[elements], corner_weights, axis=1)
    else:
        source_rows = [data['rows'][int(c)] for c in source]
        node_weights = (motion[:, columns] @ data['interpolation'][source_rows]).toarray()
    weights = np.einsum('rf,rfn->rn', contacts.weights, node_weights.reshape(len(contacts.faces), 3, model.n))
    if not np.all(np.any(weights[:, ~data['floating']] != 0., axis=1)):
        return None, 'receiver-unsupported'
    jacobian = np.zeros((len(weights), size))
    jacobian[:, :3 * model.n] = (-contacts.normals[:, None, :] * weights[:, :, None]).reshape(len(weights), 3 * model.n)
    return (jacobian, weights, receiver_rows), None


def constraints_revision4(engine, model, data, active_hand, size):
    """Supported cap contacts and an explicit status for every inserted dissector."""
    pairs, status = [], {}
    moving = moving_hands(active_hand)
    for hand, slot in sorted(engine.state['slots'].items()):
        if slot['instrument'] != 'dissector' or not slot['inserted']:
            continue
        if hand in moving:
            status[hand] = {'status': 'moving-hand-motion-law'}
            continue
        if slot['active']:
            status[hand] = {'status': 'active-tool-law'}
            continue
        contacts, reason, radius = blunt_contact_status(engine, slot)
        if contacts is None:
            status[hand] = {'status': reason}
            continue
        rows, reason = _node_rows_revision4(engine, model, data, contacts, size)
        if rows is None:
            status[hand] = {'status': reason, 'maximumPenetrationBeforeTickMm': float(contacts.penetration.max())}
            continue
        jacobian, weights, receiver_rows = rows
        pairs.append((hand, contacts, jacobian, weights, receiver_rows, radius))
        status[hand] = {'status': 'supported', 'maximumPenetrationBeforeTickMm': float(contacts.penetration.max())}
    return pairs, status


def project_compliant(engine, solver, pairs, previous, free, rot, mu, kappa, stopped, data, law, model, scale,
                      structural=None):
    """Hertz near field in series with the finite-element far field, per supported tip.

    For each tip the witnesses are averaged into one normal row ``j``. The
    demanded inward surface motion ``d`` is met by a force ``F`` with
    ``hertz_depth(F) + (j K^-1 j^T - c_mesh) F = d``: ``c_mesh`` is the
    mesh's own surface compliance for the same nodal load on a half-space,
    which the analytic near field replaces. Tips are resolved one after the
    other (their mutual coupling enters through the updated displacement).
    """
    from . import surgical_tissue_mechanics_v4 as revision4

    full = free.copy()
    results = {}
    nu = law['poissonRatio']
    spacing = float(np.cbrt(model.ref['volume']))
    for hand, contacts, jacobian, weights, receiver_rows, radius in pairs:
        row = jacobian.mean(axis=0)
        row[stopped] = 0.
        node_weights = np.abs(weights).mean(axis=0)
        demand = float(contacts.penetration.max()) + float(row @ (previous - full))
        response, _, residual = solver.solve(rot, mu, kappa, row, np.zeros_like(full), stopped, structural)
        if residual > solver.tol or not np.isfinite(response).all():
            raise ValueError('TISSUE_MECHANICS_SOLVE_DID_NOT_CONVERGE')
        compliance = float(row @ response)
        mu_contact = float(np.mean(data['cellMu'][receiver_rows])) * scale
        e_star = 2. * mu_contact * (1. + nu) / (1. - nu * nu)
        nodes = np.flatnonzero(node_weights > 0.)
        mesh = revision4.mesh_compliance(nu, mu_contact, spacing, model.nodes[nodes], node_weights[nodes],
                                         calibration=law.get('surfaceGreen'))
        force = revision4.compliant_contact_force(demand, compliance, mesh, e_star, radius)
        full = full + force * response
        normal = contacts.normals.mean(axis=0)
        normal = normal / np.linalg.norm(normal)
        depth = revision4.hertz_depth(e_star, radius, force)
        contact_radius = float(np.sqrt(radius * depth))
        row = {'forceN': force, 'forceOnInstrumentRasN': (normal * force).tolist(),
               'demandMm': demand, 'feComplianceMmPerN': compliance, 'meshSurfaceComplianceMmPerN': mesh,
               'hertzDepthMm': depth, 'contactRadiusMm': contact_radius,
               'meanContactStrain': .2 * contact_radius / radius, 'sampleCount': len(contacts.penetration)}
        if hand in results:
            # A second row of the same tool (the opposite wall of a corridor, tubeContactRevision):
            # reported beside the first; the force on the instrument is the sum of both reactions.
            first = results[hand]
            row = {**first, 'opposingWall': row,
                   'forceOnInstrumentRasN': (np.asarray(first['forceOnInstrumentRasN']) + normal * force).tolist()}
        results[hand] = row
    return full, results


# --------------------------------------------------------------------------- tube wall indentation
#
# ``tubeContactRevision: 1`` of tissue mechanics revision 4 (an engineering law). The side of a CUSA
# or Frazier tube (the capsules of ``surgical_cusa_flat_tip.contact_parts``) and, while the tool is
# off, its face indent retained tissue instead of meeting a rigid stop. Retained material is the
# removal field's drawn sub-samples (pia-clipped under a material boundary; the cut walls of the
# carved cavity), each at its position transported by the patch (piece-aware cut transport). A
# material point inside a capsule is a witness with penetration r - distance and the radial normal.
# The witnesses of one tool form one normal row of the existing revision-4 law: the Hertz near
# field of the capsule radius in series with the finite-element far field (``project_compliant``).
# The indentation limit is the passive law's own (indentation up to the contacting radius); no
# force or strain limit is declared by that law, so none is invented (UNKNOWN). Motion that would
# indent deeper stops at the limit (``admit_tube_pose``, the seam for the contact stop).

TUBE_CONTACT_REVISION = 1
TUBE_CONTACT_SCHEMA = 'resectionlab.tube-contact.v1'
TUBE_CONTACT_REVISIONS = (1, 2)
TUBE_CONTACT_SCHEMA_2 = 'resectionlab.tube-contact.v2'
TUBE_TOOLS = ('cusa', 'frazier_suction')
# Revision 2: instruments that keep a law of their own on tissue while switched off (blades, scissors, the dissector
# and the elevator, the bone cutters); every other instrument is blunt while not active.
OWN_LAW_EFFECTS = frozenset(('remove', 'incise', 'transect', 'kerf', 'sheet_cut', 'dissect', 'elevate'))
_TUBE_OPPOSED_COSINE = .5        # witnesses facing away from the deepest one belong to another wall
_TUBE_FACE_MARGIN_MM = .5        # active tools: the face law owns material this close to the face
_TUBE_RESTING_TOLERANCE = .1     # sub-samples: numerical tolerance of a resting tube over the limit
TUBE_LAW = {
    'indentationLimit': ('the contacting radius less one sub-sample: as the passive law (indentation up to the cap '
                         'radius), the tool axis may not reach retained material; every point inside retained '
                         'material has a sub-sample centre within 0.87 sub-sample, so an axis inside it always '
                         'exceeds the limit'),
    'forceLimitN': None, 'strainLimit': None,
    'limitsEvidence': 'UNKNOWN: the passive law declares no force or strain limit; none is invented',
    'nearField': 'Hertz sphere of the capsule radius (a cylinder side is approximated by a sphere)',
    'activeFace': 'an active tool keeps its face law: material within 0.5 mm behind the face is excluded',
    'restingTolerance': ('a tenth of a sub-sample: a numerical tolerance, not a physical threshold, by which the '
                         'solved wall may exceed the limit at a resting tube before the post-deformation guard '
                         'applies (small enough that an axis inside retained material still exceeds it); each use '
                         'is reported in the tick'),
    'provenance': 'engineering law; no calibration of tube-on-cortex indentation',
}
# What revision 2 adds to the law of revision 1 (``TUBE_LAW`` stays its text).
TUBE_LAW_2 = {
    'bluntInstruments': ('every inserted instrument that is not switched on, except those with a law of their own on '
                         'tissue (effects remove, incise, transect, kerf, sheet_cut, dissect, elevate; the CUSA and '
                         'the Frazier are tubes): the working capsules of its profile indent the patch as the tube '
                         'does; its shaft keeps the shaft guards'),
    'inactiveCusaFace': ('a switched-off flat CUSA tip has no aperture law: material ahead of its face or in the band '
                         'of the limit behind it at the start of a motion is pressed axially by the whole face (the '
                         'open bore included); material deeper in the bore at that start stays the aperture law\'s'),
    'outsideThePatch': ('a blunt switched-off tip meeting retained tissue the patch does not carry (outside the box, '
                        'a membrane cell, beyond the limit) is refused as in guarded mode, never traversed'),
    'vesselEstimates': ('in injury mode a vessel estimate (material vessel) that a blunt switched-off tip newly meets is '
                        'compliant contact (working part or shaft, on the way in or out): it is neither refused nor torn and stays in place (the vessel model keeps '
                        'it); each newly met vessel cell takes dt x the blunt contact force (forceN) as contusion dose, '
                        'the dose path of a blunt contact without its travel. Retained tissue of the patch below it is '
                        'indented by the tube law. A contact that also meets other tissue the patch does not carry is '
                        'refused whole; guarded mode refuses vessel contact as before'),
    'injuryDose': ('in injury mode every witness cell of a supported row takes dt x the solved reaction (both walls) '
                   'as contusion dose, the dose path of a blunt contact without its travel: nothing is lacerated or '
                   'removed by the contact'),
    'appliedCusa': ('a CUSA under an apply control (energised for that control, as the engine\'s own activity of the '
                    'step has it) is switched on for this law during the control and its tick, as an activated one: '
                    'its face keeps the fragmentation law (material within 0.5 mm behind the face is the face\'s), it '
                    'is not a blunt switched-off tip and has no closed face; its side wall and shaft keep the tube law '
                    '(amended December 13, late: a held Space energises without a persistent activation, and the '
                    'closed face then stopped the energised face at the contact limit)'),
}


def initial_tube_contact(revision=TUBE_CONTACT_REVISION):
    import copy
    if revision == TUBE_CONTACT_REVISION:
        return {'schema': TUBE_CONTACT_SCHEMA, 'revision': TUBE_CONTACT_REVISION, 'law': copy.deepcopy(TUBE_LAW),
                'limitStops': 0}
    return {'schema': TUBE_CONTACT_SCHEMA_2, 'revision': revision, 'law': {**copy.deepcopy(TUBE_LAW), **TUBE_LAW_2},
            'limitStops': 0}


def tube_contact_enabled(engine):
    from . import surgical_tissue_mechanics_v4 as revision4
    return revision4.enabled(engine) and 'tubeContactRevision' in engine.state[revision4.FIELD]['declaration']


def tube_revision(engine):
    """The declared ``tubeContactRevision`` (None without it)."""
    from . import surgical_tissue_mechanics_v4 as revision4
    if not revision4.enabled(engine):
        return None
    return engine.state[revision4.FIELD]['declaration'].get('tubeContactRevision')


def validate_tube_contact(revision):
    if type(revision) is not int or revision not in TUBE_CONTACT_REVISIONS:
        raise ValueError('INVALID_TUBE_CONTACT_REVISION')


def applied_cusa_law(engine):
    """Whether the state's tube law records ``appliedCusa`` (revision 2 as amended; states prepared before the
    amendment keep the law they recorded, so their recordings replay unchanged)."""
    if tube_revision(engine) != 2:
        return False
    from . import surgical_tissue_mechanics_v4 as revision4
    return 'appliedCusa' in ((engine.state[revision4.FIELD].get('tubeContact') or {}).get('law') or {})


@contextlib.contextmanager
def applying(engine, controls):
    """Revision 2 (``appliedCusa``): the hands of ``controls`` under an ``apply`` control are switched on for the tube
    law while the control and its tick run (nesting keeps the outer set)."""
    hands = frozenset(c['slot'] for c in controls if c.get('operation') == 'apply')
    prior = engine.__dict__.get('_applying_hands')
    if not hands or (prior is not None and hands <= prior) or not applied_cusa_law(engine):
        yield
        return
    engine.__dict__['_applying_hands'] = hands | (prior or frozenset())
    try:
        yield
    finally:
        if prior is None:
            engine.__dict__.pop('_applying_hands', None)
        else:
            engine.__dict__['_applying_hands'] = prior


def switched_on(engine, slot):
    """The slot's persistent activation, or (revision 2, ``appliedCusa``) a CUSA under an apply control."""
    if slot['active']:
        return True
    hands = engine.__dict__.get('_applying_hands')
    if not hands or slot['instrument'] != 'cusa':
        return False
    slots = engine.state['slots']
    return any(slots.get(hand) is slot or slots.get(hand) == slot for hand in hands)


def blunt_inactive(engine, slot):
    """Revision 2: an inserted, switched-off instrument without a law of its own on tissue (tubes included)."""
    if slot['active'] or not slot['inserted'] or tube_revision(engine) != 2 or switched_on(engine, slot):
        return False
    return slot['instrument'] in TUBE_TOOLS or engine.tools[slot['instrument']]['effect'] not in OWN_LAW_EFFECTS


def tube_slot(engine, slot):
    """Whether the tube law covers this slot: an inserted CUSA or Frazier; under revision 2 also a blunt
    switched-off instrument (``blunt_inactive``)."""
    if not slot['inserted']:
        return False
    return slot['instrument'] in TUBE_TOOLS or blunt_inactive(engine, slot)


def standing_contacts(engine, slot):
    """Revision 2: the retained cells the working cover of a blunt switched-off slot touches at its own pose.

    A motion is refused only on tissue it newly meets: what the tip already rests against (tissue moved onto it by
    brain shift or another load, a released hold, a body the exposure law lets it touch) does not block it, so the
    hand can always move off or back out. Empty for any other slot.
    """
    if not blunt_inactive(engine, slot):
        return frozenset()
    from . import surgical_cusa_flat_tip as flat_tip
    position, quaternion = slot['position'], slot['quaternion']
    if slot['instrument'] == 'cusa' and flat_tip.enabled(engine) and (
            engine.parameters(slot).get('operativeToolProfileV1') == flat_tip.profile_index()):
        return frozenset(int(c) for c in flat_tip.pose_contacts(engine, position, quaternion))
    parts = _tube_geometry(engine, slot, position, quaternion)[0] if slot['instrument'] not in TUBE_TOOLS else [
        part for part in flat_tip.contact_parts(engine, slot, position, quaternion) if part[3] != 'shaft']
    cells = set()
    for a, b, radius, _ in parts:
        cells.update(int(c) for c in engine.touched(np.asarray(a, float), np.asarray(b, float), radius))
    return frozenset(cells)


def retracting(slot, position, quaternion):
    """Revision 2: a pure translation back along the instrument's own axis (within about 8 degrees): the instrument
    leaves through the space it came in by, so tissue it meets on the way out does not block it."""
    if not np.allclose(slot['quaternion'], quaternion):
        return False
    move = np.asarray(position, float) - np.asarray(slot['position'], float)
    length = float(np.linalg.norm(move))
    axis = Rotation.from_quat(slot['quaternion']).apply([0., 0., 1.])
    return length > 0. and float(move @ axis) <= -.99 * length


def _closed_face(engine, slot):
    """Revision 2: a switched-off CUSA presses with its whole face (no aperture law while off)."""
    return slot['instrument'] == 'cusa' and not switched_on(engine, slot) and tube_revision(engine) == 2


def _tube_pose(slot, position, quaternion):
    position = np.asarray(slot['position'] if position is None else position, float)
    quaternion = slot['quaternion'] if quaternion is None else quaternion
    return position, list(quaternion), Rotation.from_quat(quaternion).apply([0., 0., 1.])


def _retained_points(engine, cells):
    """(owner cell per point, continuous source index per point) of the retained sub-samples."""
    from . import surgical_removal_field as removal
    field = removal.state(engine)
    shape = engine.scene.shape
    n = field['declaration']['subSamplesPerAxis'] if field is not None else 1
    q = np.indices((n, n, n)).reshape(3, -1).T
    offsets = (q + .5) / n - .5
    if field is not None:
        masks = removal._masks(removal._frame(engine, n), field['cells'], cells)
        untouched = [row for row, c in enumerate(cells) if str(c) not in field['cells']]
        if untouched and removal.material_boundary(engine) is not None:
            from .surgical_material_boundary import initial_masks
            masks[untouched] = initial_masks(engine, [cells[row] for row in untouched])
    else:
        masks = np.ones((len(cells), 1), bool)
    ijk = np.column_stack(np.unravel_index(np.asarray(cells, np.int64), shape))
    rows, bits = np.nonzero(masks)
    return np.asarray(cells, np.int64)[rows], ijk[rows] + offsets[bits], 1. / n


def _transport_points(transport, owners, index):
    """Deformed RAS, element row and corner weights of each point (piece-aware); unsupported dropped."""
    ras = index @ transport.affine[:3, :3].T + transport.affine[:3, 3]
    rows = np.searchsorted(transport.owner_ids, owners).clip(0, max(len(transport.owner_ids) - 1, 0))
    keep = (transport.owner_ids[rows] == owners) if len(transport.owner_ids) else np.zeros(len(owners), bool)
    elements = transport.owner_elements[rows[keep]]
    t = (index[keep] - transport.element_low[elements]) / transport.cells_per_element
    inside = np.all((t >= 0.) & (t <= 1.), axis=1)
    elements, t = elements[inside], t[inside]
    if transport._split is not None:
        elements = transport.piece_elements(elements, t)
    valid = elements >= 0
    elements, t = elements[valid], t[valid]
    selected = np.flatnonzero(keep)[inside][valid]
    from .surgical_tissue_mechanics_v3 import _corner_weights
    weights = _corner_weights(t)
    return selected, ras[selected] + np.einsum('nc,ncd->nd', weights, transport.corners[elements]), elements, weights


def _segment_distance(points, a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    length = float(d @ d)
    s = np.zeros(len(points)) if length <= 0. else np.clip((points - a) @ d / length, 0., 1.)
    closest = a + s[:, None] * d
    gap = points - closest
    return np.linalg.norm(gap, axis=1), gap


def _tube_geometry(engine, slot, position, quaternion):
    """(capsules, cylinder): the contact geometry of the tube at a pose.

    Generated tools and the Frazier: the capsules of ``surgical_cusa_flat_tip.contact_parts``.
    The Frazier under ``frazierContactRevision`` 2: its 'shaft' capsule and its open tube as one cylinder
    (``surgical_frazier_contact.open_tube``). The operative flat CUSA tip (removal field revision 2):
    its 'shaft' capsules and the exact distal tube as one cylinder ``(face, axis, outer radius, length, open-bore radius, open depth)``
    (the tip law's own dimensions; the open tube of tip revision 3 has no metal inside its bore),
    in place of the 'working' cover capsules, whose small ring radius is not the tube's.
    """
    from . import surgical_cusa_flat_tip as flat_tip
    from . import surgical_frazier_contact as frazier
    parts = flat_tip.contact_parts(engine, slot, position, quaternion)
    if slot['instrument'] not in TUBE_TOOLS:
        # Revision 2, a blunt switched-off instrument: the working cover the engine tests (the profile's working
        # capsules; a non-operative scene without the revised tool mechanics tests the tip sphere of radiusMm).
        # Its shaft keeps the shaft guards.
        tool = engine.tools[slot['instrument']]
        if not getattr(engine, '_operative', False) and not (
                engine.state.get('toolMechanicsRevision') in (1, 2)
                and tool['effect'] not in ('remove', 'suction', 'irrigate', 'probe')):
            tip = np.asarray(position, float)
            return [(tip, tip, float(engine.parameters(slot)['radiusMm']), 'working')], None
        return [part for part in parts if part[3] != 'shaft'], None
    if frazier.exact_tube(engine, slot):
        # frazierContactRevision 2: the exact open tube (mouth plane, outer radius, open bore) replaces
        # the 'working' capsule, whose dome reaches 1.5 mm past the mouth.
        return [part for part in parts if part[3] == 'shaft'], frazier.open_tube(position, quaternion)
    params = engine.parameters(slot)
    if not (slot['instrument'] == 'cusa' and flat_tip.enabled(engine)
            and params.get('operativeToolProfileV1') == flat_tip.profile_index()):
        return parts, None
    bore = flat_tip.inner_radius(engine) if flat_tip.open_bore(engine) else 0.
    depth = flat_tip.bore_open_depth(engine) if bore else 0.
    cylinder = (np.asarray(position, float), flat_tip.axis_of(quaternion), flat_tip.outer_radius(engine),
                flat_tip.exact_length(engine), bore, depth)
    return [part for part in parts if part[3] == 'shaft'], cylinder


def _bore(points, cylinder):
    """(z, radial vector, r, in-bore) of points relative to the distal tube."""
    face, axis, _, _, bore, open_depth = cylinder
    x = points - face
    z = x @ axis
    radial = x - z[:, None] * axis
    r = np.linalg.norm(radial, axis=1)
    return z, radial, r, (r < bore) & (z <= 0.) & (z > -open_depth)


def _cylinder_depth(points, cylinder, origin=None):
    """Penetration and normal (toward the tool) of points in the distal tube; -inf outside it.

    Material in the open bore entered through the aperture and is the aperture law's; it is not wall
    contact. With ``origin`` (the tube at the start of the motion), material that is in the bore now
    but was neither in it nor ahead of the face then has crossed the metal wall: its depth is the
    solid tube's (outer radius less its distance from the axis), so the limit sees it.
    """
    face, axis, radius, length, bore, open_depth = cylinder
    z, radial, r, in_bore = _bore(points, cylinder)
    if origin is not None and in_bore.any():
        z0, _, _, was_in_bore = _bore(points, origin)
        in_bore &= was_in_bore | (z0 > 0.)
    side = radius - r
    front = -z
    inside = (z <= 0.) & (z >= -length) & (side > 0.) & ~in_bore
    depth = np.where(inside, np.minimum(side, front), -np.inf)
    outward = np.divide(radial, r[:, None], out=np.zeros_like(radial), where=r[:, None] > 1e-9)
    normal = np.where((side <= front)[:, None], -outward, -axis[None, :])
    return depth, normal


def _closed_face_depth(points, cylinder, origin=None, *, band):
    """Revision 2, a switched-off flat CUSA tip: the whole face presses material axially.

    Material over the open bore within ``band`` (the limit) behind the face at the start of the motion
    (``origin``; the current pose without one), or ahead of it then, is face contact with axial depth;
    material deeper in the bore at that start entered through the aperture and stays the aperture law's.
    The metal annulus keeps revision 1's depth (the nearer of side and front).
    """
    face, axis, radius, length, bore, _ = cylinder
    z, radial, r, _ = _bore(points, cylinder)
    front = -z
    start = front if origin is None else -_bore(points, origin)[0]
    side = radius - r
    disc = r < bore
    inside = (z <= 0.) & (z >= -length) & (side > 0.) & ~(disc & (start > band))
    axial = disc | (front < side)
    depth = np.where(inside, np.where(disc, front, np.minimum(side, front)), -np.inf)
    outward = np.divide(radial, r[:, None], out=np.zeros_like(radial), where=r[:, None] > 1e-9)
    return depth, np.where(axial[:, None], -axis[None, :], -outward)


def _frazier_cylinder_depth(points, cylinder, origin=None):
    """An annular punch at the face and radial indentation at the side wall."""
    face, axis, outer, length, bore, _ = cylinder
    z, radial, r, in_bore = _bore(points, cylinder)
    rim = (r >= bore) & (r < outer)
    axial = rim
    if origin is not None:
        z0, _, r0, was_in_bore = _bore(points, origin)
        in_bore &= was_in_bore | (z0 > 0.)
        origin_face, origin_axis = origin[:2]
        # Evaluate the plane advance directly, also for a rotating tube. A pure sideways
        # translation has zero axial advance and keeps the radial wall response.
        advance = (points - origin_face) @ (origin_axis - axis) + (face - origin_face) @ axis
        advancing_on_rim = (r0 >= bore) & (r0 < outer) & (z0 >= -length) & (advance > 0.)
        axial = rim & ((z0 > 0.) | advancing_on_rim)
    side = outer - r
    inside = (z <= 0.) & (z >= -length) & (side > 0.) & ~in_bore
    radial_normal = np.divide(-radial, r[:, None], out=np.zeros_like(radial), where=r[:, None] > 1e-9)
    return np.where(inside, np.where(axial, -z, side), -np.inf), np.where(axial[:, None], -axis, radial_normal)


def _tube_cells(engine, data, parts, margin, cylinder=None):
    """Retained, unheld soft cells of the patch within reach of the tube's capsules (and its distal cylinder)."""
    from . import reference_paths
    if reference_paths.use_reference('tube-cells-batch'):
        return _tube_cells_reference(engine, data, parts, margin, cylinder)
    queries = []
    if cylinder is not None:
        face, axis, radius, length = cylinder[:4]
        queries.append((face - length * axis, face, radius + margin + .5))
    for a, b, radius, _ in parts:
        queries.append((np.asarray(a, float), np.asarray(b, float), radius + margin + .5))
    patch = _patch_cell_array(data)
    if not queries or not len(patch):
        return []
    centres = _patch_centres(engine, data)
    half = .5 * float(np.linalg.norm(np.asarray(engine.scene.affine, float)[:3, :3], axis=0).sum())
    found = []
    for query in queries:
        # The full-cell cover of a capsule holds only cells whose centre lies within its radius plus half a cell
        # diagonal: a query no patch centre is that near covers no patch cell (a long shaft far from the patch).
        if float(_segment_distance(centres, query[0], query[1])[0].min()) > query[2] + half + 1e-3:
            continue
        cover = np.asarray(engine.cells(*query), np.int64).ravel()
        found.append(cover[_sorted_member(cover, patch)])
    if not found:
        return []
    found = np.unique(np.concatenate(found))
    if not len(found):
        return []
    removed = set(engine.state['removed'])
    held = {c for hold in engine.state['holds'].values() for c in hold['cells']}
    labels = engine.scene.labels.ravel()
    return [c for c in found.tolist() if c not in removed and c not in held
            and engine.by_label.get(int(labels[c]), {}).get('material') in _SOFT]


_patch_cells_memo = None  # run-time memo (data, sorted patch cells); lower-case: not fingerprinted


def _patch_cell_array(data):
    """The patch's cells (``data['rows']``) as a sorted int64 array, once per patch build."""
    global _patch_cells_memo
    if _patch_cells_memo is None or _patch_cells_memo[0] is not data:
        _patch_cells_memo = (data, np.sort(np.fromiter((int(c) for c in data['rows']), np.int64)))
    return _patch_cells_memo[1]


def _patch_centres(engine, data):
    """RAS centres of ``_patch_cell_array(data)``, once per patch build."""
    global _patch_cells_memo
    _patch_cell_array(data)
    if len(_patch_cells_memo) < 3:
        _patch_cells_memo = _patch_cells_memo + (engine.scene.points(_patch_cells_memo[1]),)
    return _patch_cells_memo[2]


def _sorted_member(values, table):
    """Membership of each value in the sorted array ``table``."""
    at = np.searchsorted(table, values).clip(0, max(len(table) - 1, 0))
    return table[at] == values


def _tube_cells_reference(engine, data, parts, margin, cylinder=None):
    candidates = set()
    if cylinder is not None:
        face, axis, radius, length = cylinder[:4]
        candidates.update(int(c) for c in engine.cells(face - length * axis, face, radius + margin + .5))
    for a, b, radius, _ in parts:
        candidates.update(int(c) for c in engine.cells(np.asarray(a, float), np.asarray(b, float), radius + margin + .5))
    removed = set(engine.state['removed'])
    held = {c for hold in engine.state['holds'].values() for c in hold['cells']}
    labels = engine.scene.labels.ravel()
    return sorted(c for c in candidates if c in data['rows'] and c not in removed and c not in held
                  and engine.by_label.get(int(labels[c]), {}).get('material') in _SOFT)


def _reach_segments(parts, cylinder):
    """(a, b, radius) of every capsule and of the distal cylinder (its axis segment from ``face - length axis``)."""
    segments = [(np.asarray(a, float), np.asarray(b, float), float(radius)) for a, b, radius, _ in parts]
    if cylinder is not None:
        face, axis, radius, length = cylinder[:4]
        segments.append((np.asarray(face, float) - length * np.asarray(axis, float), np.asarray(face, float), float(radius)))
    return segments


def _near_points(points, parts, cylinder, slack):
    """Points within a segment's radius plus ``slack`` (per point) of any capsule or the distal cylinder's axis."""
    near = np.zeros(len(points), bool)
    for a, b, radius in _reach_segments(parts, cylinder):
        near |= _segment_distance(points, a, b)[0] < radius + slack + 1e-3
    return near


def _owner_motion(transport, owners):
    """(mean corner displacement, bound) per point of its owner's element: the transported position of a point
    in its owner's element is its rest position plus a convex combination of the element's corner displacements,
    so it lies within the bound (the largest corner's distance from the mean) of rest + mean. Points of an owner
    the transport does not carry, and every point when blocks are split into pieces, take zero and the
    transport's motion bound (its largest corner displacement)."""
    shift = np.zeros((len(owners), 3))
    spread = np.full(len(owners), float(transport.motion_bound_mm))
    if transport._split is not None or not len(transport.owner_ids) or not len(owners):
        return shift, spread
    rows = np.searchsorted(transport.owner_ids, owners).clip(0, len(transport.owner_ids) - 1)
    carried = transport.owner_ids[rows] == owners
    corners = transport.corners[transport.owner_elements[rows[carried]]]
    mean = corners.mean(axis=1)
    shift[carried] = mean
    spread[carried] = np.linalg.norm(corners - mean[:, None, :], axis=-1).max(axis=1)
    return shift, spread


def _within_reach(engine, transport, cells, parts, cylinder):
    """An exact reject (``tube-witness-reject``): the cells, in order, whose retained points can reach the tube.

    A positive depth of every depth law needs the point within the capsule radius of its segment (the cylinder:
    of the segment from ``face - length axis`` to ``face``). A retained sub-sample lies within half a cell diagonal
    of its cell's centre, and is moved by its owner's element (``_owner_motion``). A cell whose moved centre is
    farther than radius + half diagonal + bound from every segment has no point that could be a witness, and
    dropping it leaves every witness and its order unchanged; the points are then filtered the same way
    (without the half diagonal).
    """
    half = .5 * float(np.linalg.norm(np.asarray(engine.scene.affine, float)[:3, :3], axis=0).sum())
    owners = np.asarray(cells, np.int64)
    shift, spread = _owner_motion(transport, owners)
    keep = _near_points(engine.scene.points(owners) + shift, parts, cylinder, half + spread)
    return [c for c, k in zip(cells, keep.tolist()) if k]


def tube_witnesses(engine, slot, model, data, transport, position=None, quaternion=None, origin=None):
    """Witnesses of the tube's capsules in retained tissue of the patch, or (None, reason).

    ``origin``: the pose ``{'position', 'quaternion'}`` the motion starts from (wall crossing of the
    open bore, ``_cylinder_depth``). A pure function of the transport, the pose, the tool and the
    retained material: repeated asks within one publication (admission, refusals, post-solve
    report, shaft recheck, the next tick's constraints) are answered once (read-only arrays).
    """
    global _witness_memo
    position, quaternion, axis = _tube_pose(slot, position, quaternion)
    from . import reference_paths
    if reference_paths.use_reference('tube-witness-rebuild'):
        return _tube_witnesses(engine, slot, model, data, transport, position, quaternion,
                               *_witness_geometry(engine, slot, position, quaternion, origin))
    if reference_paths.use_reference('tube-witness-geometry-key'):
        # The geometry and the effective start pose are functions of the key (the requested start pose and the
        # Frazier's recorded tube motion included).
        key = (_witness_key(engine, slot, position, quaternion, origin), repr(slot.get('frazierTubeMotionV1')))
        geometry = None
    else:
        # Keyed on what the depth laws read: the tube's geometry at the pose, its position and axis (the active
        # face margin), and the start pose's cylinder. Poses that differ only below the resolution of that
        # geometry (a quaternion component of 1e-17) share one answer.
        origin, geometry = _witness_geometry(engine, slot, position, quaternion, origin)
        start = None
        if origin is not None:
            from . import surgical_frazier_contact as frazier
            start = _tube_geometry(engine, slot, origin['position'], origin['quaternion'])[1]
            if not frazier.exact_tube(engine, slot) and _signature(start) == _signature(geometry[1]):
                # A start through the same cylinder as the pose: the bore law (_cylinder_depth) keeps what is in
                # the bore and the closed face (_closed_face_depth) measures its band from the face, exactly what
                # no start gives. The Frazier's rim law reads the advance and keeps the start.
                origin = start = None
        key = ('geometry', _witness_base(engine, slot), _signature(geometry), np.asarray(position, float).tobytes(),
               np.asarray(axis, float).tobytes(), _signature(start))
    if _witness_memo is None or not _same_transport(_witness_memo, transport, data):
        _witness_memo = (transport, {}, data)
    elif _witness_memo[0] is not transport:
        _witness_memo = (transport, _witness_memo[1], data)
    entries = _witness_memo[1]
    if key in entries:
        return _memo_hit(entries, key)
    _memo_room(entries)
    if geometry is None:
        origin, geometry = _witness_geometry(engine, slot, position, quaternion, origin)
    result = _tube_witnesses(engine, slot, model, data, transport, position, quaternion, origin, geometry)
    for group in (result[0], (result[0] or {}).get('opposite')):
        for value in (group or {}).values():
            if isinstance(value, np.ndarray):
                value.flags.writeable = False
    entries[key] = result
    return result


_MEMO_SIZE = 48


def _memo_hit(entries, key):
    """An answer of the witness memo, made the most recent (``tube-witness-transport``: least recently used out)."""
    from . import reference_paths
    if not reference_paths.use_reference('tube-witness-transport'):
        entries[key] = entries.pop(key)
    return entries[key]


def _memo_room(entries):
    """Room for one more answer: the least recently used goes (the reference path clears all beyond 16)."""
    from . import reference_paths
    if reference_paths.use_reference('tube-witness-transport'):
        if len(entries) > 16:
            entries.clear()
        return
    while len(entries) >= _MEMO_SIZE:
        entries.pop(next(iter(entries)))


def _signature(value):
    """Exact bytes of a tube geometry (capsules and cylinder; arrays and floats), hashable."""
    if value is None:
        return None
    if isinstance(value, (tuple, list)):
        return tuple(_signature(v) for v in value)
    if isinstance(value, str):
        return value
    return np.asarray(value, float).tobytes()


def _same_transport(memo, transport, data):
    """Whether the memo's answers hold for ``transport``: the same object, or (``tube-witness-transport``) one of
    the same patch build whose corner displacements and motion bound are equal (what the witnesses, the tube cells
    and the compliant cells read of it; the owner tables and pieces come from the patch build)."""
    old = memo[0]
    if old is transport:
        return True
    from . import reference_paths
    if reference_paths.use_reference('tube-witness-transport') or len(memo) < 3 or memo[2] is not data:
        return False
    return (old.motion_bound_mm == transport.motion_bound_mm and (old._split is None) == (transport._split is None)
            and np.array_equal(old.affine, transport.affine) and np.array_equal(old.corners, transport.corners))


def _witness_geometry(engine, slot, position, quaternion, origin):
    """(origin, geometry): the tube's geometry at the pose and the start pose its depth law reads."""
    geometry = _tube_geometry(engine, slot, position, quaternion)
    if geometry[1] is None or not geometry[1][4]:
        origin = None       # the start pose matters only for the open bore (wall crossing)
    else:
        from . import surgical_frazier_contact as frazier
        if frazier.exact_tube(engine, slot):
            origin = frazier.witness_origin(slot, position, quaternion, origin)
    return origin, geometry


def _tube_witnesses(engine, slot, model, data, transport, position, quaternion, origin, geometry):
    from . import surgical_frazier_contact as frazier
    exact_frazier = frazier.exact_tube(engine, slot)
    position, quaternion, axis = _tube_pose(slot, position, quaternion)
    parts, cylinder = geometry
    cells = _tube_cells(engine, data, parts, transport.motion_bound_mm, cylinder)
    if not cells:
        return None, 'clear'
    from . import reference_paths
    reject = not reference_paths.use_reference('tube-witness-reject')
    if reject:
        cells = _within_reach(engine, transport, cells, parts, cylinder)
        if not cells:
            return None, 'clear'
    owners, index, step = _retained_points(engine, cells)
    if reject:
        shift, spread = _owner_motion(transport, owners)
        near = _near_points(index @ transport.affine[:3, :3].T + transport.affine[:3, 3] + shift, parts, cylinder,
                            spread)
        owners, index = owners[near], index[near]
    if exact_frazier:
        step *= float(np.min(engine.scene.spacing))
    selected, points, elements, weights = _transport_points(transport, owners, index)
    if not len(points):
        return None, 'clear'
    depth = np.full(len(points), -np.inf)
    normal = np.zeros((len(points), 3))
    radius_of = np.zeros(len(points))
    for a, b, radius, _ in parts:
        distance, gap = _segment_distance(points, a, b)
        better = (radius - distance > depth) & (distance > 1e-9)
        depth[better] = radius - distance[better]
        normal[better] = -gap[better] / distance[better, None]     # from the material point toward the axis
        radius_of[better] = radius
    if cylinder is not None:
        start = None
        if origin is not None:
            start = _tube_geometry(engine, slot, origin['position'], origin['quaternion'])[1]
        if exact_frazier:
            depth_law = _frazier_cylinder_depth
        elif _closed_face(engine, slot):
            depth_law = functools.partial(_closed_face_depth, band=cylinder[2] - step)
        else:
            depth_law = _cylinder_depth
        tube_depth, tube_normal = depth_law(points, cylinder, start)
        better = tube_depth > depth
        depth[better], normal[better], radius_of[better] = tube_depth[better], tube_normal[better], cylinder[2]
    inside = depth > 0.
    # The face margin is the CUSA's removal face; the Frazier of frazierContactRevision 2 has none (its tube is the law's).
    if switched_on(engine, slot) and not exact_frazier:
        inside &= (points - position) @ axis < -_TUBE_FACE_MARGIN_MM
    if not inside.any():
        return None, 'clear'
    deepest = int(np.argmax(np.where(inside, depth, -np.inf)))
    cosine = normal @ normal[deepest]
    facing = inside & (cosine >= _TUBE_OPPOSED_COSINE)
    # The opposite wall of a corridor (normals within the same cone about the reverse direction) is a
    # second row of the same law; witnesses in neither cone (a side wall) stay counted, not loaded.
    opposite = inside & (cosine <= -_TUBE_OPPOSED_COSINE)

    def group(rows):
        return {'cells': owners[selected][rows], 'elements': elements[rows], 'weights': weights[rows],
                'normals': normal[rows], 'penetration': depth[rows],
                'radius': float(radius_of[rows[np.argmax(depth[rows])]])}
    rows, back = np.flatnonzero(facing), np.flatnonzero(opposite)
    limiting = deepest
    if exact_frazier:
        # A shaft and rim can witness different radii in the same pose.
        limiting = int(np.argmax(np.where(inside, depth - radius_of, -np.inf)))
    return {**group(rows), 'radius': float(radius_of[deepest]),
            'opposite': group(back) if len(back) else None,
            'opposed': int(inside.sum() - len(rows) - len(back)), 'subSampleMm': step,
            'deepestMm': float(depth[limiting]), 'limitMm': float(radius_of[limiting] - step)}, 'contact'


def _patch_offsets(state, model, data):
    """The patch's node offsets as ``history`` rebuilds them (``history_cached``: once per publication)."""
    from . import surgical_tissue_mechanics_v4 as revision4
    return revision4.history_cached(state, model, data)[0]


_transport_memo = None    # run-time memo (offsets, model, data, shift, transport); lower-case: not fingerprinted
_witness_memo = None      # run-time memo (transport, {key: witnesses}); lower-case: not fingerprinted


def _tube_transport(engine, model, data, offsets):
    """The cut transport of the patch for ``offsets`` (one per offsets array, model, data and shift)."""
    global _transport_memo
    from .surgical_brain_shift import active_map
    from .surgical_tissue_mechanics_v3 import CutBoundaryTransport
    from . import reference_paths
    shift = active_map(engine)
    memo = _transport_memo
    if not reference_paths.use_reference('tube-witness-rebuild') and memo is not None and memo[1] is model and memo[2] is data and memo[3] is shift:
        if memo[0] is offsets:
            return memo[4]
        if not reference_paths.use_reference('tube-witness-transport') and np.array_equal(memo[5], offsets):
            # The same offsets in another array (a step's state clone): the same transport.
            _transport_memo = (offsets,) + memo[1:]
            return memo[4]
    transport = CutBoundaryTransport(engine.scene, model, data, np.asarray(offsets, float).reshape(-1, 3), shift)
    _transport_memo = (offsets, model, data, shift, transport, np.array(offsets, float, copy=True))
    return transport


def _witness_key(engine, slot, position, quaternion, origin):
    """Everything besides the transport that the witnesses read: the pose, the tool, the retained material."""
    instrument, active, inserted, revision, parameters, material, holds = _witness_base(engine, slot)
    pose = (tuple(float(x) for x in position), tuple(float(x) for x in quaternion))
    start = None if origin is None else (tuple(float(x) for x in origin['position']),
                                         tuple(float(x) for x in origin['quaternion']))
    return (instrument, active, inserted, revision, parameters, pose, start, material, holds)


def _witness_base(engine, slot):
    """The tool and the retained material (the witness key without the pose)."""
    from . import surgical_removal_field as rf
    from . import surgical_frazier_contact as frazier
    field = rf.state(engine)
    material = (None if field is None else (field['removedSubSamples'], len(field['cells'])), len(engine.state['removed']))
    holds = tuple((key, tuple(hold['cells'])) for key, hold in sorted(engine.state['holds'].items()))
    return (slot['instrument'], switched_on(engine, slot), bool(slot['inserted']), frazier.revision(engine),
            json.dumps(slot.get('parameters', {}), sort_keys=True), material, holds)


def _tube_rows(model, data, witness, size):
    nodes = model.elements[witness['elements']]
    weights = np.zeros((len(nodes), model.n))
    np.put_along_axis(weights, nodes, witness['weights'], axis=1)
    if not np.all(np.any(weights[:, ~data['floating']] != 0., axis=1)):
        return None
    jacobian = np.zeros((len(weights), size))
    jacobian[:, :3 * model.n] = (-witness['normals'][:, None, :] * weights[:, :, None]).reshape(len(weights), -1)
    receiver_rows = np.array(sorted({data['rows'][int(c)] for c in witness['cells']}))
    return jacobian, weights, receiver_rows


def tube_constraints_revision4(engine, model, data, size, offsets):
    """Supported tube-wall contacts of every inserted CUSA or Frazier, with an explicit status."""
    pairs, status = [], {}
    transport = None
    for hand, slot in sorted(engine.state['slots'].items()):
        if not tube_slot(engine, slot):
            continue
        if transport is None:
            transport = _tube_transport(engine, model, data, offsets)
        witness, reason = tube_witnesses(engine, slot, model, data, transport)
        if witness is None:
            status[hand] = {'status': 'tube-' + reason}
            continue
        rows = _tube_rows(model, data, witness, size)
        if rows is None:
            status[hand] = {'status': 'tube-receiver-unsupported'}
            continue
        jacobian, weights, receiver_rows = rows
        contacts = NormalWitnesses(witness['cells'], witness['weights'], witness['normals'], witness['penetration'])
        pairs.append((hand, contacts, jacobian, weights, receiver_rows, witness['radius']))
        status[hand] = {'status': 'tube-supported', 'maximumPenetrationBeforeTickMm': float(witness['penetration'].max()),
                        'witnesses': len(witness['penetration']), 'opposedWitnesses': witness['opposed'],
                        'capsuleRadiusMm': witness['radius']}
        back = witness['opposite']
        rows = _tube_rows(model, data, back, size) if back is not None else None
        if rows is not None:
            jacobian, weights, receiver_rows = rows
            contacts = NormalWitnesses(back['cells'], back['weights'], back['normals'], back['penetration'])
            pairs.append((hand, contacts, jacobian, weights, receiver_rows, back['radius']))
            status[hand]['oppositeWallWitnesses'] = len(back['penetration'])
        elif back is not None:
            status[hand]['oppositeWallStatus'] = 'tube-receiver-unsupported'
    return pairs, status


def _tube_depth(engine, slot, model, data, transport, position, quaternion, origin=None):
    """Deepest indentation of any retained point (either side of the axis) and the witnesses."""
    witness, _ = tube_witnesses(engine, slot, model, data, transport, position, quaternion, origin)
    if witness is None:
        return 0., None
    return witness['deepestMm'], witness


def admit_tube_pose(engine, hand, position, quaternion, *, previous=None):
    """Seam for the moving hand's contact stop under ``tubeContactRevision: 1``.

    Given the moving slot ``hand``, its proposed pose and the retained tissue it meets, return
    ``{'position', 'quaternion', 'status', 'depthMm', 'limitMm', 'forceN', 'events', ...}``: the admitted
    pose (the proposal when its deepest tube indentation, measured against the wall as the patch
    last left it, is within the limit; otherwise the last pose along ``previous`` -> proposal that
    is within it, found by bisection; ``previous`` itself when it already exceeds the limit), the
    Hertz near-field force at that depth against the current wall (``forceN``; not a bound: the
    wall moves during the next solve), the last solved equilibrium reaction of this hand
    (``lastTickForceN``, from ``lastTick.passiveContact``), and the events to book. None when the
    law does not apply (no declaration, not a tube, or no tissue of the patch in reach): the caller
    keeps its own law.
    """
    from . import surgical_frazier_contact as frazier, surgical_tissue_mechanics_v4 as revision4
    if not tube_contact_enabled(engine):
        return None
    slot = engine.state['slots'][hand]
    if not tube_slot(engine, slot):
        return None
    state = engine.state[revision4.FIELD]
    model, data = revision4.build(engine)
    if not len(model.elements):
        return None
    transport = _tube_transport(engine, model, data, _patch_offsets(state, model, data))
    origin = None if previous is None else {'position': previous['position'], 'quaternion': previous['quaternion']}
    depth, witness = _tube_depth(engine, slot, model, data, transport, position, quaternion, origin)
    position = [float(x) for x in position]
    quaternion = [float(x) for x in quaternion]
    limit = witness['limitMm'] if witness is not None else None
    status, events = 'clear' if witness is None else 'indenting', []
    if witness is not None and depth > limit:
        status = 'stopped-at-limit'
        if previous is None:
            raise ValueError('TUBE_CONTACT_STOP_REQUIRES_PREVIOUS_POSE')
        start, q0 = np.asarray(previous['position'], float), previous['quaternion']
        end, q1 = np.asarray(position, float), quaternion
        slerp = None if np.allclose(q0, q1) else Slerp([0., 1.], Rotation.from_quat([q0, q1]))

        def pose(s):
            return (start + s * (end - start)).tolist(), (list(q0) if slerp is None else slerp(s).as_quat().tolist())
        first, first_witness = _tube_depth(engine, slot, model, data, transport, *pose(0.), origin)
        if (first_witness is not None and first > first_witness['limitMm'] and tube_revision(engine) == 2
                and _backing_out(first_witness, start, q0, end, q1)):
            # Revision 2: from a pose already beyond the limit (a released hold, tissue moved by another load) a
            # motion away from the pressed tissue is admitted, so the hand can always back out.
            status = 'relieving'
        elif first_witness is not None and first > first_witness['limitMm']:
            status, position, quaternion = 'held-at-previous', list(map(float, start)), list(map(float, q0))
            depth, witness = first, first_witness
        else:
            low, high = 0., 1.
            for _ in range(20):
                mid = .5 * (low + high)
                d, w = _tube_depth(engine, slot, model, data, transport, *pose(mid), origin)
                if w is not None and d > w['limitMm']:
                    high = mid
                else:
                    low = mid
            position, quaternion = pose(low)
            depth, witness = _tube_depth(engine, slot, model, data, transport, position, quaternion, origin)
            depth = depth if witness is not None else 0.
        limit = witness['limitMm'] if witness is not None else limit
    force = 0.
    if witness is not None and depth > 0.:
        law = state['material']
        nu = law['poissonRatio']
        mu = float(np.mean(data['cellMu'][[data['rows'][int(c)] for c in witness['cells']]]))
        e_star = 2. * mu * (1. + nu) / (1. - nu * nu)
        radius = (witness['limitMm'] + witness['subSampleMm'] if frazier.exact_tube(engine, slot)
                  else witness['radius'])
        force = revision4.hertz_force(e_star, radius, depth)
    if status in ('stopped-at-limit', 'held-at-previous'):
        state['tubeContact']['limitStops'] += 1
        events.append({'kind': 'tube_contact_limit', 'slot': hand, 'depthMm': depth, 'limitMm': limit,
                       'nearFieldForceN': force, 'cells': len(set(witness['cells'].tolist())) if witness else 0})
    return {'position': position, 'quaternion': quaternion, 'status': status, 'depthMm': depth, 'limitMm': limit,
            'forceN': force, 'forceKind': 'hertz-near-field-at-current-wall',
            'lastTickForceN': ((state.get('lastTick') or {}).get('passiveContact') or {}).get(hand, {}).get('forceN'),
            'events': events}


def _backing_out(witness, start, q0, end, q1):
    """Revision 2: a pure translation that does not move into the pressed tissue (its component along the mean
    contact normal, from the tissue toward the tool, is not negative). The deepest sample is no measure of this once
    the axis is inside material, where it saturates at the radius."""
    if not np.allclose(q0, q1):
        return False
    normal = np.asarray(witness['normals'], float).mean(axis=0)
    size = float(np.linalg.norm(normal))
    if size <= 1e-9:
        return False
    return float((np.asarray(end, float) - np.asarray(start, float)) @ normal) / size >= -_EPSILON_MM


def tube_compliant_cells(engine, hand, position=None, quaternion=None):
    """Cells the tube of ``hand`` may overlap at a pose without a collision, under ``tubeContactRevision``.

    For the contact refusals of the moving hand and the post-deformation shaft recheck: while the
    tube's deepest indentation at the pose is within the limit, the retained soft cells of the patch
    in reach of its capsules are in compliant contact (the patch solve carries them), not a
    collision (up to the resting tolerance: an admitted pose is within the limit, or is the resting
    pose that the last solve may have left within the tolerance beyond it). An active tool's face keeps its own law: cells reaching within the face margin are
    not exempt. Empty without the declaration, for other tools, or beyond the limit (the existing
    guards then apply unchanged).
    """
    from . import surgical_cusa_flat_tip as flat_tip
    from . import surgical_frazier_contact as frazier
    from . import surgical_tissue_mechanics_v4 as revision4
    if not tube_contact_enabled(engine):
        return frozenset()
    slot = engine.state['slots'].get(hand)
    if slot is None or not tube_slot(engine, slot):
        return frozenset()
    model, data = revision4.build(engine)
    if not len(model.elements):
        return frozenset()
    transport = _tube_transport(engine, model, data, _patch_offsets(engine.state[revision4.FIELD], model, data))
    position, quaternion, axis = _tube_pose(slot, position, quaternion)
    origin = slot if frazier.exact_tube(engine, slot) else None
    from . import reference_paths
    if reference_paths.use_reference('tube-compliant-memo'):
        return _tube_compliant_cells(engine, slot, model, data, transport, position, quaternion, axis, origin)
    # One answer per transport (patch, offsets, shift), pose, slot pose, tool and retained material: the
    # refusals, the shaft recheck and the post-deformation recheck of one tick ask for the same set.
    global _witness_memo
    key = ('compliant', _witness_key(engine, slot, position, quaternion, origin),
           tuple(float(x) for x in slot['position']), tuple(float(x) for x in slot['quaternion']),
           tube_revision(engine))
    if _witness_memo is None or not _same_transport(_witness_memo, transport, data):
        _witness_memo = (transport, {}, data)
    elif _witness_memo[0] is not transport:
        _witness_memo = (transport, _witness_memo[1], data)
    entries = _witness_memo[1]
    if key in entries:
        return _memo_hit(entries, key)
    _memo_room(entries)
    entries[key] = _tube_compliant_cells(engine, slot, model, data, transport, position, quaternion, axis, origin)
    return entries[key]


def _tube_compliant_cells(engine, slot, model, data, transport, position, quaternion, axis, origin):
    from . import surgical_frazier_contact as frazier
    witness, _ = tube_witnesses(engine, slot, model, data, transport, position, quaternion, origin)
    tolerance = _TUBE_RESTING_TOLERANCE * witness['subSampleMm'] if witness is not None else 0.
    if witness is not None and witness['deepestMm'] > witness['limitMm'] + tolerance + _EPSILON_MM:
        if tube_revision(engine) != 2:
            return frozenset()
        # Revision 2: beyond the limit only while backing out from the slot's own pose.
        resting, _ = tube_witnesses(engine, slot, model, data, transport, None, None, origin)
        if resting is None or not _backing_out(resting, slot['position'], slot['quaternion'], position, quaternion):
            return frozenset()
    parts, cylinder = _tube_geometry(engine, slot, position, quaternion)
    cells = _tube_cells(engine, data, parts, transport.motion_bound_mm, cylinder)
    if tube_revision(engine) == 2:
        # The engine's working cover of a motion is the swept capsule (radius inflated by the travel): every carried
        # cell within the travel of the tube at the start (the slot's pose) or end of the motion is compliant contact
        # while the end pose is within the limit, not a collision.
        start = np.asarray(slot['position'], float)
        turn = (Rotation.from_quat(quaternion) * Rotation.from_quat(slot['quaternion']).inv()).magnitude()
        travel = float(np.linalg.norm(position - start)) + 40. * float(turn)
        if travel > 0.:
            from . import reference_paths
            reach = transport.motion_bound_mm + travel
            if reference_paths.use_reference('tube-compliant-memo'):
                before = _tube_geometry(engine, slot, start, slot['quaternion'])
                cells = sorted(set(cells)
                               | set(_tube_cells(engine, data, parts, reach, cylinder))
                               | set(_tube_cells(engine, data, before[0], reach, before[1])))
            else:
                # The same gather is not asked twice: a travel below the resolution of the margin (quaternion
                # noise) leaves the swept query equal to the one above, and a starting geometry equal to the
                # pose's (the slot's own pose) leaves its query equal to the swept one.
                swept = cells if reach == transport.motion_bound_mm else _tube_cells(engine, data, parts, reach, cylinder)
                before = _tube_geometry(engine, slot, start, slot['quaternion'])
                if _signature(before) != _signature((parts, cylinder)):
                    swept = set(swept) | set(_tube_cells(engine, data, before[0], reach, before[1]))
                cells = sorted(set(cells) | set(swept))
    if switched_on(engine, slot) and cells and slot['instrument'] in TUBE_TOOLS and not frazier.exact_tube(engine, slot):
        centres = engine.scene.points(cells)
        reach = .5 * float(np.linalg.norm(engine.scene.spacing))
        cells = [c for c, x in zip(cells, centres, strict=True) if (x - position) @ axis < -_TUBE_FACE_MARGIN_MM - reach]
    return frozenset(cells)


def tube_contact_cells(engine, hand):
    """``tube_compliant_cells`` at the resting pose of ``hand`` (the post-deformation shaft recheck)."""
    return tube_compliant_cells(engine, hand)


def tube_post_solve(engine, model, data, solution, status):
    """Deepest indentation of each supported tube against the wall the solve just produced.

    The admitted pose was checked against the wall before the tick; the solve may move retained
    material further into the tube (the near-field share, other loads, recovery). The report
    states it, and whether the resting tolerance (a numerical tolerance) is in use.
    """
    from . import surgical_tissue_mechanics_v4 as revision4
    out = {}
    hands = [hand for hand, row in status.items() if row.get('status') == 'tube-supported']
    if not hands:
        return out
    # The publication has seeded history_cached with exactly these offsets (the solved nodes).
    transport = _tube_transport(engine, model, data, _patch_offsets(engine.state[revision4.FIELD], model, data))
    for hand in hands:
        witness, _ = tube_witnesses(engine, engine.state['slots'][hand], model, data, transport)
        if witness is None:
            out[hand] = {'postSolveDepthMm': 0.}
            continue
        over = witness['deepestMm'] - witness['limitMm']
        out[hand] = {'postSolveDepthMm': witness['deepestMm'], 'limitMm': witness['limitMm'],
                     'restingToleranceInUse': bool(0. < over <= _TUBE_RESTING_TOLERANCE * witness['subSampleMm']),
                     'beyondRestingTolerance': bool(over > _TUBE_RESTING_TOLERANCE * witness['subSampleMm'])}
    return out


def tube_limited_pose(engine, hand, start, requested, quaternion):
    """The powered flat tip's contact stop with its side carried by the tube law, or None for the full stop.

    Under ``tubeContactRevision`` only the first ``_TUBE_FACE_MARGIN_MM`` behind the face stops the
    tube (the face law's own region); the side behind it indents compliant tissue. That holds only
    while every retained cell the metal then overlaps outside that front band is tissue the patch
    carries (retained, unheld, soft, a patch cell) and the deepest indentation is within the limit
    and its resting tolerance; otherwise (tissue outside the patch, beyond the limit) None, and the
    caller keeps the full stop of the tip law.
    """
    from . import surgical_cusa_flat_tip as flat_tip
    from . import surgical_tissue_mechanics_v4 as revision4
    if not tube_contact_enabled(engine):
        return None
    slot = engine.state['slots'].get(hand)
    if slot is None or slot['instrument'] != 'cusa' or not slot['inserted']:
        return None
    pose, front = flat_tip.contact_limited_pose(engine, start, requested, quaternion, stop_length=_TUBE_FACE_MARGIN_MM)
    overlapped = set(flat_tip.pose_contacts(engine, pose, quaternion)) - set(front)
    if not overlapped:
        return pose, front
    model, data = revision4.build(engine)
    if not len(model.elements):
        return None
    transport = _tube_transport(engine, model, data, _patch_offsets(engine.state[revision4.FIELD], model, data))
    parts, cylinder = _tube_geometry(engine, slot, pose, quaternion)
    if overlapped - set(_tube_cells(engine, data, parts, transport.motion_bound_mm, cylinder)):
        return None
    witness, _ = tube_witnesses(engine, slot, model, data, transport, pose, quaternion,
                                {'position': [float(x) for x in start], 'quaternion': quaternion})
    if witness is not None and witness['deepestMm'] > witness['limitMm'] + _TUBE_RESTING_TOLERANCE * witness['subSampleMm'] + _EPSILON_MM:
        return None
    return pose, front


def book_tube_load_dose(engine, pairs, contact, status, dt):
    """Revision 2, injury mode: each witness cell of a supported tube row takes ``dt`` x the solved reaction of its
    hand (both walls) as contusion dose (``surgical_injury.load_dose``); no travel, so nothing is torn or removed."""
    from . import surgical_injury as injury
    if not injury.converting(engine):
        return
    for hand, row in sorted(contact.items()):
        if (status.get(hand) or {}).get('status') != 'tube-supported':
            continue
        force = float(row.get('forceN') or 0.) + float((row.get('opposingWall') or {}).get('forceN') or 0.)
        cells = sorted({int(c) for pair in pairs if pair[0] == hand for c in pair[1].faces})
        if force > 0. and cells:
            injury.load_dose(engine, hand, cells, force, dt)
