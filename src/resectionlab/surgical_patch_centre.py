"""Where a local tissue-mechanics patch is centred on an opened host scene, and when its declaration carries a
static legacy lattice, by rule.

On an opening that opts in to the registered-pia rule, intersect the
lesion-facing column with trusted pia inside the declared dural field.
Earlier openings use the following rules in order:

1. the case's cortical-contact landmark (``corticalContactRasMm`` of the host-rehearsal landmarks), when given;
2. otherwise the centre of the exposed field: the centroid of the dura flap's source cells (rest positions, so a
   reflected flap does not move it), walked inward along the declared outward axis of the host entry
   (``hostRehearsalV1.entry.outwardRasUnit``) in 0.25 mm steps, at most 40 mm, to the first brain-owned cell
   (a host layer of role cortex, white or deep, or a tumour region);
3. otherwise None: the centre is UNKNOWN. A tool pose is never used.

The rule reads only the scene (labels, regions, affine and the declared properties) and the optional landmarks,
so the bridge can publish the same centre the scripts declare. It changes no state.

Static legacy lattice (``staticLatticeRevision: 1`` of Hex8 revision 4): the option is sent only when the plain
revision-4 declaration would meet a legacy lattice at rest that no resting revision-3 patch owns (displacement or
velocity entries, every velocity exactly zero). Otherwise it is not sent: an opt-in declaration that carries nothing
would still change the recorded declaration, and states that need no carrying (a revision-3 upgrade, an untouched
lattice) keep their existing declarations and replays unchanged.
"""
from __future__ import annotations

import numpy as np

BRAIN_ROLES = ('cortex', 'white', 'deep')
STEP_MM = .25
REACH_MM = 40.
LANDMARK = 'cortical-contact landmark'
EXPOSED_FIELD = 'centre of the exposed field (cortex under the dural opening)'
REGISTERED_PIA = 'registered pia within the dural opening'


def flap_centre(scene):
    """Centroid (RAS mm) of the dura flap's source cells, or None when the scene declares no dura flap."""
    exposure = scene.properties.get('operativeExposureV1') or {}
    cells = ((exposure.get('bodies') or {}).get('dura') or {}).get('cells')
    if not cells:
        return None
    return [float(v) for v in scene.points(np.asarray(cells, np.int64)).mean(axis=0)]


def brain_region_ids(scene):
    host = scene.properties.get('hostRehearsalV1') or {}
    roles = {row['name']: row.get('role') for row in host.get('layers', [])}
    return {int(r['id']) for r in scene.regions if roles.get(r['name']) in BRAIN_ROLES or r.get('material') == 'tumor'}


def exposed_cortex(scene, start):
    """First brain-owned point on the line from ``start`` inward along the entry's outward axis, or None."""
    host = scene.properties.get('hostRehearsalV1') or {}
    outward = (host.get('entry') or {}).get('outwardRasUnit')
    if outward is None or start is None:
        return None
    brain = brain_region_ids(scene)
    inverse = np.linalg.inv(np.asarray(scene.affine, float))
    shape = np.asarray(scene.shape)
    outward = np.asarray(outward, float)
    for depth in np.arange(0., REACH_MM + STEP_MM, STEP_MM):
        point = np.asarray(start, float) - depth * outward
        index = np.rint(inverse[:3, :3] @ point + inverse[:3, 3]).astype(int)
        if np.all(index >= 0) and np.all(index < shape) and int(scene.labels[tuple(index)]) in brain:
            return [float(v) for v in point]
    return None


SITE_DEPTH_MM = 8.


def _site_offsets(pitch):
    return sorted(((i, j) for i in range(-3, 4) for j in range(-3, 4)),
                  key=lambda pair: np.linalg.norm(pitch[:2] * pair))


def _ray_hits(origin, outward, triangles):
    """Intersect one origin or one per triangle. Retain unsupported hits for occlusion."""
    edges = triangles[:, 1:] - triangles[:, :1]
    normals = np.cross(edges[:, 0], edges[:, 1])
    area = np.linalg.norm(normals, axis=1)
    projection = normals @ outward
    usable = np.flatnonzero(np.abs(projection) > 1e-10)
    if not len(usable):
        return None
    if origin.ndim == 2:
        origin = origin[usable]
    relative = origin - triangles[usable, 0]
    depth = -np.einsum('ij,ij->i', normals[usable], relative) / projection[usable]
    hit = origin + depth[:, None] * outward
    offset = hit - triangles[usable, 0]
    a, b = edges[usable, 0], edges[usable, 1]
    aa = np.einsum('ij,ij->i', a, a)
    ab = np.einsum('ij,ij->i', a, b)
    bb = np.einsum('ij,ij->i', b, b)
    ap = np.einsum('ij,ij->i', a, offset)
    bp = np.einsum('ij,ij->i', b, offset)
    denominator = aa * bb - ab ** 2
    u, v = (bb * ap - ab * bp) / denominator, (aa * bp - ab * ap) / denominator
    inside = np.flatnonzero((u >= -1e-8) & (v >= -1e-8) & (u + v <= 1. + 1e-8))
    if not len(inside):
        return None
    faces = usable[inside]
    return faces, depth[inside], hit[inside], normals[faces] / area[faces, None], projection[faces]


def _ray_surface(origin, outward, triangles, trusted):
    """Return the outermost supported, outward-facing hit of a line through the local surface."""
    hits = _ray_hits(origin, outward, triangles)
    if hits is None:
        return None
    faces, depth, points, normals, projection = hits
    first = max(range(len(depth)), key=lambda i: depth[i])
    if not trusted[faces[first]] or projection[first] <= 0.:
        return None
    return points[first], normals[first]


def registered_sites(scene, landmarks=None, *, engine=None):
    """Trusted pial contact sites ordered from the lesion-facing dural column outward.

    These sites describe a registered model interface. The operator still checks
    full-tool motion and material support through the engine.
    """
    from . import surgical_pial_boundary as pial

    anchor = (landmarks or {}).get('corticalContactRasMm')
    if anchor is None:
        anchor = exposed_cortex(scene, flap_centre(scene))
    exposure = scene.properties.get('operativeExposureV1') or {}
    opening = ((exposure.get('bodies') or {}).get('dura') or {}).get('cells')
    if anchor is None or pial.PROPERTY not in scene.properties or not opening:
        return
    anchor = np.asarray(anchor, float)
    surface = pial._surface(scene)
    axes = np.asarray(scene.affine, float)[:3, :3]
    pitch = np.linalg.norm(axes, axis=0)
    outward = axes[:, 2] / pitch[2]
    # Use source columns that actually belong to the authored dural flap.
    flap = set(zip(*np.unravel_index(opening, scene.shape)[:2]))
    origin = np.rint(scene.inverse[:3, :3] @ anchor + scene.inverse[:3, 3]).astype(int)
    offsets = _site_offsets(pitch)
    projection = pial._motion_result(engine, surface) if engine is not None else None
    bound = (projection.bound if isinstance(projection, pial._PackedMotion) else projection[3]
             if projection is not None else 0.)
    for i, j in offsets:
        if (origin[0] + i, origin[1] + j) not in flap:
            continue
        point = anchor + i * axes[:, 0] + j * axes[:, 1]
        near = pial._candidates(surface.tree, point - outward * SITE_DEPTH_MM, point + outward * SITE_DEPTH_MM,
                                surface.extent + bound, 0.)
        if not len(near):
            continue
        if projection is None:
            triangles, trusted = surface.rest[surface.faces[near]], surface.trusted[near]
        else:
            _, triangles, trusted = pial._cached_face_witnesses(engine, surface, projection, near, (), None, bound)
        site = _ray_surface(point, outward, triangles, trusted)
        if site is not None and abs((site[0] - point) @ outward) <= SITE_DEPTH_MM:
            yield site


def patch_centre(scene, landmarks=None):
    """``(centre RAS mm, source)`` by the rule above, or ``(None, None)`` when the centre is UNKNOWN."""
    if (landmarks or {}).get('patchSiteRule') == 'registered-pia-v1':
        site = next(registered_sites(scene, landmarks), None)
        return (site[0].tolist(), REGISTERED_PIA) if site is not None else (None, None)
    if landmarks and landmarks.get('corticalContactRasMm') is not None:
        return [float(v) for v in landmarks['corticalContactRasMm']], LANDMARK
    centre = exposed_cortex(scene, flap_centre(scene))
    return (centre, EXPOSED_FIELD) if centre is not None else (None, None)


def static_lattice_needed(engine):
    """True when the revision-4 declaration must carry a legacy lattice at rest (``staticLatticeRevision: 1``).

    That is: the lattice holds displacement or velocity entries, every velocity is exactly zero, there are no holds,
    and no resting revision-3 patch owns the displacement. A moving lattice, or a revision-3 patch whose
    displacement reaches outside its box, is not a static lattice (False; the declaration is refused as before).
    """
    from . import surgical_tissue_mechanics_v4 as v4
    model = engine.state['deformationModel']
    deformation = engine.state.get('deformation') or {}
    if not deformation and not model['velocities']:
        return False
    if engine.state['holds'] or any(float(x) != 0. for v in model['velocities'].values() for x in v):
        return False
    try:
        return v4._revision3_upgrade(engine) is None
    except ValueError:
        return False


def publication(scene, landmarks=None, engine=None):
    """The record a bridge publishes: the centre, its source, and UNKNOWN stated as such.

    With ``engine``, ``staticLattice`` says whether the tissue declaration must carry the static legacy lattice
    (``needed``/``not-needed``).
    """
    from .surgical_operative_exposure import PREPARED_PROPERTY
    from .surgical_tissue_mechanics_v4 import FIELD

    declared = (engine.state.get(FIELD) or {}).get('declaration') if engine is not None else None
    if PREPARED_PROPERTY in scene.properties and declared and declared.get('centerRasMm') is not None:
        centre, source = list(declared['centerRasMm']), 'recorded tissue mechanics centre'
    else:
        centre, source = patch_centre(scene, landmarks)
    extra = {} if engine is None else {'staticLattice': 'needed' if static_lattice_needed(engine) else 'not-needed'}
    if centre is None:
        return {'status': 'UNKNOWN', 'centreRasMm': None, 'source': None,
                'reason': ('no supported registered pia within the dural opening'
                           if (landmarks or {}).get('patchSiteRule') == 'registered-pia-v1' else
                           'no cortical-contact landmark and no dura flap with brain under it on the entry axis'),
                **extra}
    return {'status': 'declared-by-rule', 'centreRasMm': centre, 'source': source, **extra}
