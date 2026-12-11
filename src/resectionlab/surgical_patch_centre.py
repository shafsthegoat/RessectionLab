"""Where a local tissue-mechanics patch is centred on an opened host scene, and when its declaration carries a
static legacy lattice, by rule.

The rule, in order:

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


def patch_centre(scene, landmarks=None):
    """``(centre RAS mm, source)`` by the rule above, or ``(None, None)`` when the centre is UNKNOWN."""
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
    centre, source = patch_centre(scene, landmarks)
    extra = {} if engine is None else {'staticLattice': 'needed' if static_lattice_needed(engine) else 'not-needed'}
    if centre is None:
        return {'status': 'UNKNOWN', 'centreRasMm': None, 'source': None,
                'reason': 'no cortical-contact landmark and no dura flap with brain under it on the entry axis', **extra}
    return {'status': 'declared-by-rule', 'centreRasMm': centre, 'source': source, **extra}
