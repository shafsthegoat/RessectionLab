"""Operative rehearsal anatomy on any prepared, segmented head study with a tumour layer.

The host is a prepared study whose layers declare scalp or skin, skull, brain
and a tumour, from any source: acquired, estimated, supplied or generated. This
module resamples that study once into a working grid whose +k axis is the
outward normal at the chosen entry (the head as positioned with the operative
site uppermost), adds one assumed dural layer and an assumed epidural plane
under the craniotomy, and declares the scalp, bone and dural bodies of the
opening.

The ``hostRehearsalV1`` declaration records provenance: which layers are
estimated, supplied, generated or assumed, and what stays unknown. It grants no
permission. Missing evidence is reported by name, never invented; only the dura
and the epidural plane are assumed, and they are labelled so. Subarachnoid CSF
is free space with a recorded membership, and tract bundles are named
memberships of white matter. No function, perfusion or vascular completeness is
implied. Coordinates are RAS millimetres throughout.
"""
from __future__ import annotations

import copy
import math

import numpy as np
from scipy import ndimage
from scipy.spatial.transform import Rotation

from .core import array_digest, semantic_digest

PROPERTY = 'hostRehearsalV1'
SCHEMA = 'resectionlab.host-rehearsal.v1'
PREPARED_PROPERTY = 'preparedExposureV1'
PREPARED_SCHEMA = 'resectionlab.prepared-exposure.v1'
# The opt-in intact start: the opening is authored by rule and nothing of it is performed.
INTACT_STAGE = 'intact_opening_planned'
INTACT_SCHEMA = 'resectionlab.intact-opening-plan.v1'
INTACT_LABEL = 'Intact head · opening planned, not performed · 0 opening actions'
PREPARED_STAGE = 'prepared_exposure_assumed'
SCOPE = ('Rehearsal on a prepared head study. Tissue boundaries carry their source provenance, the dura and '
         'the epidural plane are assumed, and function, perfusion and vascular completeness are unknown. '
         'Not a patient plan.')
# assumed-research: the dura is stripped from the inner table under and around
# the planned craniotomy (burr-hole dissection and the craniotome footplate)
# before the guarded cutter passes. Two 1 mm cells are the smallest plane that
# keeps the footplate clear of both the inner table and the dura where the
# inner table steps by one cell along the kerf.
EPIDURAL_PLANE_MM = 2.
# assumed-research: the two-cell plane is an annulus from 2.5 mm inside to
# 6.5 mm outside the bone flap radius, covering the burr hole, the kerf and the
# footplate.
EPIDURAL_MARGIN_MM = 6.5
EPIDURAL_INNER_MM = 2.5
# assumed-research: inside the annulus the dura is stripped from the flap's
# inner table by one 1 mm cell, as a dissector frees it before the flap is
# lifted, so dural sutures stay clear of the replaced flap (a suture sits 0.5 mm
# outside the dura with a 0.45 mm radius). The cortex moves down by that cell.
EPIDURAL_INTERIOR_MM = 1.
# The scalp flap extends this far beyond the bone flap radius.
SCALP_MARGIN_MM = 6.
# assumed-research: adult scalp is about 5-8 mm thick; the flap takes at most
# the outer 10 mm of the estimated skin and subcutaneous classes, whose
# 'subcutaneous' estimate also includes deep temporal muscle and fat.
SCALP_FLAP_DEPTH_MM = 10.
# assumed-research: a thick scalp flap is rolled back over its base rather than
# creased. The roll length is chosen so that its outer layers stay in front of
# the hinge at full reflection (bend length > thickness x angle); the dura is
# thin and folds over a short length.
SCALP_BEND_MM = 25.
# The scalp hinge lies this far beyond the bone flap radius, so the rolled-back
# scalp clears the craniotome and the opening on the hinge side.
SCALP_HINGE_MARGIN_MM = 12.
DURAL_BEND_MM = 6.
# Flap forceps grip the outer face this far inside the free rim of the flap.
GRIP_INSET_MM = 4.
# The pilot burr hole is centred this far outside the bone flap radius, so the
# 2 mm burr radius plus a cell never reaches the flap; its port is the bone
# within PORT_RADIUS_MM of the burr axis (the burr radius and half a cell).
PILOT_OFFSET_MM = 2.6
PORT_RADIUS_MM = 2.5
# The guarded cutter may widen its trough within this distance of the kerf
# ring, so the trailing guard post stays inside cut bone on a digital circle
# and the trough reaches outer bone lying below a thin flap edge.
BLADE_CORRIDOR_MM = 4.
# The guarded cutter's axis runs 1.2 mm outside the flap radius (kerf_course in
# scripts/host_rehearsal_actions.py) with a 0.75 mm cutter, so it removes bone
# whose cell lies within about 2.7 mm of the flap radius; bone 3 mm out is retained.
KERF_CLEAR_MM = 3.
# assumed-research: host rehearsals declare a faster CUSA V3 capacity than the
# 2 mm3/s default (see ``host_cusa_profile``).
HOST_CUSA_MM3_PER_SECOND = 40.

# Operative layers in ownership order; a later layer owns a shared cell.
# (name, material, display kind, colour, role, provenance); None takes the
# provenance declared by the source layers of that role.
LAYERS = (
    ('Scalp skin', 'soft_tissue', 'scalp', '#c99a8b', 'skin', None),
    ('Subcutaneous tissue and galea', 'soft_tissue', 'galea', '#b9a89c', 'subcutaneous', None),
    ('Other head tissue', 'soft_tissue', 'tissue', '#a88f84', 'extracranial', None),
    ('Skull cortical bone', 'bone', 'skull', '#d8cbb0', 'cortical_bone', None),
    ('Diploe', 'bone', 'diploe', '#a98f74', 'cancellous_bone', None),
    ('Dura (assumed)', 'membrane', 'dura', '#cdbcc2', 'dura', 'assumed'),
    ('Cerebral cortex', 'soft_tissue', 'grayMatter', '#c59a94', 'cortex', None),
    ('Cerebral white matter', 'soft_tissue', 'whiteMatter', '#d9d2bd', 'white', None),
    ('Deep gray matter', 'soft_tissue', 'grayMatter', '#b98f8a', 'deep', None),
    ('Cerebellum', 'soft_tissue', 'grayMatter', '#c0958f', 'cerebellum', None),
    ('Brainstem', 'soft_tissue', 'whiteMatter', '#cfc6b2', 'brainstem', None),
)
TUMOUR_LAYERS = (
    ('Tumour rim', 'tumor', 'tumor', '#b08a86', 'tumour_rim', None),
    ('Tumour core', 'tumor', 'tumor', '#8f6f73', 'tumour_core', None),
)
VESSEL_LAYERS = (
    ('Vein', 'vessel', 'vein', '#6f5c86', 'vein', None),
    ('Artery', 'vessel', 'artery', '#a94a4a', 'artery', None),
    ('Vessel (angiography)', 'vessel', 'artery', '#b05555', 'angiography_vessel', None),
)
_BRAIN_ROLES = ('cortex', 'white', 'deep', 'cerebellum', 'brainstem')
# Each required role and the plain name reported when the study lacks it.
REQUIRED_ANATOMY = (('skin', 'scalp or skin'), ('cortical_bone', 'skull'), ('cortex', 'cerebral cortex'),
                    ('white', 'cerebral white matter'))


def host_role(name, layer):
    """Classify one host layer by its declared kind and label. Unknown layers return None."""
    kind, label = layer.get('kind'), str(layer.get('label', name))
    if kind == 'tumor':
        return 'tumour_core' if 'core' in label.lower() else 'tumour_rim'
    if kind == 'edema':
        return 'oedema'
    if kind == 'tract':
        return 'tract'
    if kind == 'skull':
        return 'cancellous_bone' if 'Cancellous' in label else 'cortical_bone'
    if kind == 'vessels':
        if layer.get('source_modality') in {'TOF', 'MRA', 'CTA'} or 'MRA' in label or 'vesselFM' in label:
            return 'angiography_vessel'
        return 'vein' if 'Vein' in label else 'artery'
    if kind == 'brain':
        if name == 'brain':
            return None
        if 'Cerebral-Cortex' in label:
            return 'cortex'
        if 'Cerebral-White-Matter' in label or 'WM-hypointensities' in label:
            return 'white'
        if 'Cerebellum' in label:
            return 'cerebellum'
        if 'Brain-Stem' in label:
            return 'brainstem'
        return 'deep'
    if kind == 'context':
        if 'CSF' in label or 'Vent' in label:
            return 'csf'
        if 'Air' in label:
            return 'air'
        if 'Skin' in label:
            return 'skin'
        if 'Other-Tissues' in label:
            return 'subcutaneous'
        return 'extracranial'
    return None


def _unit(vector):
    vector = np.asarray(vector, dtype=float)
    norm = np.linalg.norm(vector)
    if vector.shape != (3,) or not np.isfinite(vector).all() or norm < 1e-9:
        raise ValueError('HOST_REHEARSAL_DIRECTION_REQUIRED')
    return vector / norm


def _provenance(values):
    values = sorted({str(value) for value in values if value})
    if not values:
        return 'unknown'
    return values[0] if len(values) == 1 else 'mixed: ' + ', '.join(values)


def host_roles(case, *, include_source_tracts=False):
    """Boolean host-grid masks by operative role, their source provenance and the tract bundles.

    Under a lesion that replaced host tissue in the active masks, the healthy
    source membership says which tissue it grew in.
    """
    layers = dict(case.metadata.get('anatomy_layers', {}))
    roles, tracts, sources, unclassified = {}, {}, {}, []
    for name, mask in case.compartments.items():
        layer = dict(layers.get(name, {}))
        role = host_role(name, layer)
        if role is None:
            if name != 'brain':
                unclassified.append(name)
            continue
        source_member = role in _BRAIN_ROLES or (include_source_tracts and role == 'tract')
        source = (case.source_compartments or {}).get(name, mask) if source_member else mask
        source = np.asarray(source, dtype=bool)
        sources.setdefault(role, []).append(layer.get('provenance'))
        if role == 'tract':
            tracts[str(layer.get('label', name)).split('\u00b7')[0].strip()] = source
        else:
            roles[role] = roles[role] | source if role in roles else source.copy()
    if unclassified:
        raise ValueError('HOST_REHEARSAL_UNCLASSIFIED_LAYER: ' + ', '.join(sorted(unclassified)))
    missing = [label for role, label in REQUIRED_ANATOMY if role not in roles or not roles[role].any()]
    if not any(roles.get(role, np.zeros(1, bool)).any() for role in ('tumour_rim', 'tumour_core')):
        missing.append('tumour')
    if missing:
        raise ValueError('HOST_REHEARSAL_MISSING_ANATOMY: the study declares no ' + ', '.join(missing) + ' layer')
    if 'tumour_rim' not in roles:
        # A single tumour layer is one lesion; it is drawn and counted as the rim.
        roles['tumour_rim'] = roles.pop('tumour_core')
        sources['tumour_rim'] = sources.pop('tumour_core')
    return roles, tracts, {role: _provenance(values) for role, values in sources.items()}


def plan_entry(case, roles, *, outward=None, samples=4000, minimum_superior=0.15):
    """Choose the shortest convexity corridor from the tumour centroid, or validate a supplied outward direction.

    A convexity direction has a superior component of at least ``minimum_superior``,
    which keeps the skull base, face and neck out of the search. This is a
    geometric default for rehearsal, not an approach recommendation.
    """
    affine = np.asarray(case.affine, dtype=float)
    if case.frame == 'LPS+':
        affine = np.diag([-1., -1., 1., 1.]) @ affine
    inverse = np.linalg.inv(affine)
    tumour = roles['tumour_rim'] | roles.get('tumour_core', False)
    centroid = (np.argwhere(tumour).mean(axis=0) @ affine[:3, :3].T) + affine[:3, 3]
    head = np.zeros(tumour.shape, dtype=bool)
    for name, mask in roles.items():
        if name != 'air':
            head |= mask
    head = ndimage.binary_fill_holes(head)
    step = float(np.linalg.norm(affine[:3, :3], axis=0).min()) / 2.

    def exit_length(direction):
        distance = 0.
        while distance < 200.:
            index = np.rint(inverse[:3, :3] @ (centroid + direction * distance) + inverse[:3, 3]).astype(int)
            if (index < 0).any() or (index >= head.shape).any() or not head[tuple(index)]:
                return distance
            distance += step
        return None

    if outward is not None:
        direction = _unit(outward)
        length = exit_length(direction)
        if length is None:
            raise ValueError('HOST_REHEARSAL_ENTRY_NOT_FOUND')
    else:
        rng = np.random.default_rng(20261127)
        candidates = rng.normal(size=(samples, 3))
        candidates /= np.linalg.norm(candidates, axis=1)[:, None]
        candidates = candidates[candidates[:, 2] >= minimum_superior]
        lengths = [(exit_length(d), i) for i, d in enumerate(candidates)]
        lengths = [(length, i) for length, i in lengths if length is not None]
        if not lengths:
            raise ValueError('HOST_REHEARSAL_ENTRY_NOT_FOUND')
        length, index = min(lengths)
        direction = candidates[index]
    return {'targetRasMm': centroid.tolist(), 'outwardRasUnit': direction.tolist(),
            'entryRasMm': (centroid + direction * length).tolist(), 'depthMm': float(length)}


def working_frame(entry, *, spacing_mm=1., half_width_mm=75., depth_mm=110., above_mm=56.):
    """Table-aligned working grid: +k outward, +j toward the inferior flap hinge, +i completing a right hand."""
    outward = _unit(entry['outwardRasUnit'])
    superior = np.array([0., 0., 1.])
    tangent = superior - outward * (superior @ outward)
    if np.linalg.norm(tangent) < .2:
        # At the vertex the flap base faces posteriorly instead.
        anterior = np.array([0., 1., 0.])
        tangent = anterior - outward * (anterior @ outward)
    toward_hinge = -_unit(tangent)
    lateral = np.cross(toward_hinge, outward)
    rotation = np.column_stack((lateral, toward_hinge, outward))
    shape = (int(round(2 * half_width_mm / spacing_mm)) + 1, int(round(2 * half_width_mm / spacing_mm)) + 1,
             int(round((depth_mm + above_mm) / spacing_mm)) + 1)
    centre = np.array([(shape[0] - 1) / 2., (shape[1] - 1) / 2., round(depth_mm / spacing_mm)])
    affine = np.eye(4)
    affine[:3, :3] = rotation * spacing_mm
    affine[:3, 3] = np.asarray(entry['entryRasMm'], dtype=float) - affine[:3, :3] @ centre
    return shape, affine, centre


def _resample(volume, host_affine, shape, affine, order):
    grid = np.indices(shape, dtype=np.float64).reshape(3, -1)
    transform = np.linalg.inv(host_affine) @ affine
    coordinates = transform[:3, :3] @ grid + transform[:3, 3:4]
    return ndimage.map_coordinates(volume, coordinates, order=order, mode='constant', cval=0).reshape(shape)


def fill_skull_gaps(role, shape, centre, *, radius_mm, spacing_mm, roof_mm=30.):
    """Close gaps in a thin skull estimate under the planned craniotomy.

    A column within ``radius_mm`` of the entry whose scalp lies on CSF or empty
    space with no bone between is a dropout of the bone estimate. Bone of the
    median local thickness (within 4 mm) is assigned below the scalp, taking
    only CSF or empty cells. CSF or empty pockets up to 3 mm long between bone
    cells of the calvarium are filled as well. Returns the filled mask; ``role``
    is updated.
    """
    bone = role['cortical_bone'] | role['cancellous_bone']
    scalp = role['skin'] | role['subcutaneous'] | role['extracranial']
    occupied = np.any([mask for name, mask in role.items() if name not in ('csf', 'air')], axis=0)
    floor = int(round(centre[2] - roof_mm / spacing_mm))
    ii, jj = np.ogrid[:shape[0], :shape[1]]
    zone = np.hypot(ii - centre[0], jj - centre[1]) * spacing_mm <= radius_mm
    upper = bone[:, :, floor:]
    has_bone = upper.any(axis=2)
    top = np.where(has_bone, upper.shape[2] - 1 - np.argmax(upper[:, :, ::-1], axis=2), -1)
    thickness = np.zeros(shape[:2], dtype=int)
    for a, b in zip(*np.nonzero(has_bone & zone)):
        k = top[a, b]
        while k >= 0 and upper[a, b, k]:
            k -= 1
        thickness[a, b] = top[a, b] - k
    filled = np.zeros(shape, dtype=bool)
    reach = int(round(4. / spacing_mm))
    for a, b in zip(*np.nonzero(zone & ~has_bone)):
        column = scalp[a, b, floor:]
        if not column.any():
            continue
        k = column.shape[0] - 1 - np.argmax(column[::-1])
        while k > 0 and column[k - 1]:
            k -= 1
        near = thickness[max(0, a - reach):a + reach + 1, max(0, b - reach):b + reach + 1]
        depth = int(np.median(near[near > 0])) if (near > 0).any() else 3
        for d in range(1, depth + 1):
            cell = (a, b, floor + k - d)
            if cell[2] < 0 or occupied[cell]:
                break
            filled[cell] = True
    # Pockets of CSF or empty space up to 3 mm long inside the calvarium of a
    # column (bone above and below) are diploe the estimate missed.
    longest = int(round(3. / spacing_mm))
    for a, b in zip(*np.nonzero(zone & has_bone)):
        column = upper[a, b]
        k = top[a, b]
        while k > 0:
            if column[k]:
                k -= 1
                continue
            low = k
            while low - 1 >= 0 and not column[low - 1] and k - low + 1 <= longest:
                low -= 1
            if low - 1 >= 0 and column[low - 1] and k - low + 1 <= longest and not occupied[a, b, floor + low:floor + k + 1].any():
                filled[a, b, floor + low:floor + k + 1] = True
                k = low - 1
                continue
            break
    role['cortical_bone'] = role['cortical_bone'] | filled
    role['csf'] = role['csf'] & ~filled
    return filled


def working_anatomy(case, roles, tracts, shape, affine, *, fill_centre=None, fill_radius_mm=0., assume_dura=True):
    """Sample the host once into the working grid and derive the assumed dura.

    With ``fill_centre``, gaps in the skull estimate within ``fill_radius_mm``
    are closed first (see fill_skull_gaps) and returned as the fourth value. Without ``assume_dura`` the dura is left
    empty for ``surgical_brain_surface`` (surface revision 2), which derives it after correcting the brain surface.
    """
    host_affine = np.asarray(case.affine, dtype=float)
    if case.frame == 'LPS+':
        host_affine = np.diag([-1., -1., 1., 1.]) @ host_affine
    # One categorical host volume keeps a single nearest-neighbour sample per cell.
    order = ['air', 'csf', 'extracranial', 'subcutaneous', 'skin', 'cancellous_bone', 'cortical_bone',
             'deep', 'cerebellum', 'brainstem', 'white', 'cortex', 'tumour_rim', 'tumour_core',
             'vein', 'artery', 'angiography_vessel']
    code = {name: index + 1 for index, name in enumerate(order)}
    categorical = np.zeros(case.mri.shape, dtype=np.uint8)
    for name in order:
        if name in roles:
            categorical[roles[name]] = code[name]
    sampled = _resample(categorical, host_affine, shape, affine, 0)
    role = {name: sampled == value for name, value in code.items()}
    membership = {name: _resample(mask.astype(np.uint8), host_affine, shape, affine, 0).astype(bool)
                  for name, mask in tracts.items()}
    if 'oedema' in roles:
        membership['Peritumoural oedema'] = _resample(
            roles['oedema'].astype(np.uint8), host_affine, shape, affine, 0).astype(bool)
    image = _resample(np.asarray(case.mri, dtype=np.float32), host_affine, shape, affine, 1).astype(np.float32)
    filled = np.zeros(shape, dtype=bool)
    if fill_centre is not None:
        filled = fill_skull_gaps(role, shape, fill_centre, radius_mm=fill_radius_mm,
                                 spacing_mm=float(np.linalg.norm(affine[:3, 0])))
    bone = role['cortical_bone'] | role['cancellous_bone']
    intracranial = role['csf'] | np.any([role[name] for name in _BRAIN_ROLES], axis=0)
    # The estimated CSF shell contains the meninges. Its layer against the
    # inner table is assigned to an assumed dura one cell thick.
    # Edge neighbours are included so the sheet stays face-connected where the
    # inner table steps across the grid.
    against_bone = ndimage.binary_dilation(bone, structure=ndimage.generate_binary_structure(3, 2))
    # CSF or brain estimated outside the calvarium (above the outermost bone
    # of a column near the operative site) is not intracranial.
    k = np.arange(shape[2])[None, None, :]
    upper = bone & (k >= shape[2] - 1 - int(round(80. / float(np.linalg.norm(affine[:3, 2])))))
    top = np.where(upper.any(axis=2), shape[2] - 1 - np.argmax(upper[:, :, ::-1], axis=2), -1)[:, :, None]
    role['dura'] = intracranial & against_bone & (k < top) if assume_dura else np.zeros(shape, dtype=bool)
    for name in ('csf', *_BRAIN_ROLES):
        role[name] = role[name] & ~role['dura']
    if fill_centre is not None:
        return role, membership, image, filled
    return role, membership, image


def _disc(shape, centre, radius, *, offset=0., chord=None):
    i, j = np.ogrid[:shape[0], :shape[1]]
    inside = (i - centre[0]) ** 2 + (j - centre[1] - offset) ** 2 <= radius ** 2
    if chord is not None:
        inside &= (j - centre[1] - offset) <= chord
    return inside[:, :, None]


def _horseshoe(shape, centre, radius, *, offset, hinge, axis_ij=(1., 0.), fwd_ij=(0., -1.)):
    """A flap outline: a far semicircle and straight sides running to the hinge.

    Straight sides along the grid keep each side cut parallel to the motion of
    a flap folding about its hinge, so no cell crosses its own cut.
    """
    i, j = np.ogrid[:shape[0], :shape[1]]
    if axis_ij == (1., 0.) and fwd_ij == (0., -1.):
        di, dj = i - centre[0], j - centre[1] - offset
        inside = ((di ** 2 + dj ** 2 <= radius ** 2) & (dj <= 0)) | ((np.abs(di) <= radius) & (dj > 0) & (dj <= hinge))
        return inside[:, :, None]
    ax_i, ax_j = axis_ij
    fw_i, fw_j = fwd_ij
    di = i - (centre[0] - offset * fw_i)
    dj = j - (centre[1] - offset * fw_j)
    u = di * ax_i + dj * ax_j
    h = -(di * fw_i + dj * fw_j)
    inside = ((u ** 2 + h ** 2 <= radius ** 2) & (h <= 0)) | ((np.abs(u) <= radius) & (h > 0) & (h <= hinge))
    return inside[:, :, None]


def _scalp_flap(role, shape, centre, *, spacing_mm, bone_radius_mm, scalp_margin_mm=SCALP_MARGIN_MM,
                scalp_hinge_margin_mm=SCALP_HINGE_MARGIN_MM, scalp_axis_ij=(1., 0.), scalp_fwd_ij=(0., -1.)):
    """Scalp flap footprint: the horseshoe, above the roof, outside any other tissue of its column.

    ``scalp_axis_ij``/``scalp_fwd_ij`` turn the horseshoe about the planned axis (its hinge at ``-scalp_fwd_ij``);
    the defaults are the hinge toward +j.

    Only the scalp run from the skin surface down to the first other tissue
    belongs to the flap; scalp estimated beneath bone or muscle stays.
    """
    scale = 1. / spacing_mm
    k = np.arange(shape[2])[None, None, :]
    # Deep enough that the flap never ends on a horizontal cut a vertical blade cannot make.
    roof = k >= centre[2] - 50. * scale
    other = np.zeros(shape, dtype=bool)
    for name, mask in role.items():
        if name not in ('skin', 'subcutaneous', 'csf', 'air'):
            other |= mask
    other &= roof
    top = np.where(other.any(axis=2), shape[2] - 1 - np.argmax(other[:, :, ::-1], axis=2), -1)
    # The estimated subcutaneous class also holds deep muscle and fat; only the
    # outer SCALP_FLAP_DEPTH_MM below the skin surface is raised with the flap.
    scalp = role['skin'] | role['subcutaneous']
    skin = np.where(scalp.any(axis=2), shape[2] - 1 - np.argmax(scalp[:, :, ::-1], axis=2), -1)
    floor = np.maximum(top, skin - int(round(SCALP_FLAP_DEPTH_MM * scale)))
    return roof & (k > floor[:, :, None]) & _horseshoe(
        shape, centre, (bone_radius_mm + scalp_margin_mm) * scale, offset=2. * scale,
        hinge=(bone_radius_mm + scalp_hinge_margin_mm) * scale, axis_ij=scalp_axis_ij, fwd_ij=scalp_fwd_ij)


def subgaleal_plane(role, shape, centre, *, spacing_mm, bone_radius_mm, scalp_margin_mm=SCALP_MARGIN_MM,
                    scalp_hinge_margin_mm=SCALP_HINGE_MARGIN_MM, scalp_axis_ij=(1., 0.), scalp_fwd_ij=(0., -1.),
                    deep_face=False):
    """Assumed dissection plane under the scalp flap.

    The scalp flap is elevated in the loose areolar plane before it is
    reflected: the deepest flap cell of each column becomes free space, since a
    rigid voxel flap cannot otherwise leave a 1 mm bump of the calvarial
    estimate. Over the craniotomy and its kerf (within the epidural margin of
    the bone flap) any soft tissue left between the flap and the calvarium,
    such as deep temporal muscle estimated as subcutaneous tissue, is taken as
    elevated too, so the burr and the cutter meet bone only. Returns the
    plane; ``role`` is updated in place.

    ``deep_face`` (opt-in, the intact opening) makes the plane follow the
    flap's deep face where it steps down a steep slope: retained scalp beside
    a flap cell, in a column of the flap's own footprint, lies under the
    flap's deep face (a riser of the voxel staircase), so it is in the plane
    too. Otherwise those faces would be seams inside the outline that no
    incision from the skin can reach.
    """
    flap = _scalp_flap(role, shape, centre, spacing_mm=spacing_mm, bone_radius_mm=bone_radius_mm,
                       scalp_margin_mm=scalp_margin_mm, scalp_hinge_margin_mm=scalp_hinge_margin_mm,
                       scalp_axis_ij=scalp_axis_ij, scalp_fwd_ij=scalp_fwd_ij)
    scalp = (role['skin'] | role['subcutaneous']) & flap
    present = scalp.any(axis=2)
    deepest = np.argmax(scalp, axis=2)
    plane = np.zeros(shape, dtype=bool)
    i, j = np.nonzero(present)
    plane[i, j, deepest[i, j]] = True
    soft = role['skin'] | role['subcutaneous'] | role['extracranial']
    bone = role['cortical_bone'] | role['cancellous_bone']
    ii, jj = np.ogrid[:shape[0], :shape[1]]
    over = (np.hypot(ii - centre[0], jj - centre[1]) * spacing_mm <= bone_radius_mm + EPIDURAL_MARGIN_MM) & present
    k = np.arange(shape[2])[None, None, :]
    floor = np.where(present, deepest, shape[2])[:, :, None]
    # Highest bone cell of each column near the surface: everything between it and the flap floor.
    near = bone & (k >= centre[2] - 30. / spacing_mm)
    top = np.where(near.any(axis=2), shape[2] - 1 - np.argmax(near[:, :, ::-1], axis=2), shape[2])[:, :, None]
    plane |= soft & over[:, :, None] & (k > top) & (k < floor)
    for name in ('skin', 'subcutaneous', 'extracranial'):
        role[name] = role[name] & ~plane
    if deep_face:
        raised = (role['skin'] | role['subcutaneous']) & flap
        beside = np.zeros(shape, dtype=bool)
        for axis in (0, 1):
            for step in (-1, 1):
                beside |= np.roll(raised, step, axis=axis)
        risers = beside & ~raised & (role['skin'] | role['subcutaneous']) & present[:, :, None]
        plane |= risers
        for name in ('skin', 'subcutaneous'):
            role[name] = role[name] & ~risers
    return plane


def opening_bodies(role, shape, centre, *, spacing_mm, bone_radius_mm=22., dural_margin_mm=7.,
                   scalp_margin_mm=SCALP_MARGIN_MM, scalp_hinge_margin_mm=SCALP_HINGE_MARGIN_MM, dural_hinge_mm=10.,
                   dural_axis_ij=(1., 0.), dural_fwd_ij=(0., -1.), scalp_axis_ij=(1., 0.), scalp_fwd_ij=(0., -1.)):
    """Scalp, bone and dural bodies of one circular craniotomy under a horseshoe scalp flap.

    The scalp flap and the dural flap are horseshoes whose straight bases are
    the hinges; the bone flap is a disc.
    """
    scale = 1. / spacing_mm
    roof = np.arange(shape[2])[None, None, :] >= centre[2] - 30. * scale
    bone = role['cortical_bone'] | role['cancellous_bone']
    scalp = role['skin'] | role['subcutaneous']
    # The dural flap lies inside the epidural annulus, on undisturbed cortex.
    dural_radius = (bone_radius_mm - dural_margin_mm) * scale
    members = {
        'scalp': scalp & _scalp_flap(role, shape, centre, spacing_mm=spacing_mm, bone_radius_mm=bone_radius_mm,
                                     scalp_margin_mm=scalp_margin_mm, scalp_hinge_margin_mm=scalp_hinge_margin_mm,
                                     scalp_axis_ij=scalp_axis_ij, scalp_fwd_ij=scalp_fwd_ij),
        'bone': bone & roof & _disc(shape, centre, bone_radius_mm * scale),
        'dura': role['dura'] & roof & _horseshoe(shape, centre, dural_radius, offset=0., hinge=dural_hinge_mm * scale,
                                                 axis_ij=dural_axis_ij, fwd_ij=dural_fwd_ij),
    }
    layers = {'scalp': scalp, 'bone': bone, 'dura': role['dura']}
    for name, mask in members.items():
        # A body is one face-connected piece of its layer under the opening.
        labelled, count = ndimage.label(mask, structure=ndimage.generate_binary_structure(3, 1))
        if not count:
            raise ValueError('HOST_REHEARSAL_EMPTY_BODY: ' + name)
        sizes = ndimage.sum_labels(mask, labelled, index=np.arange(1, count + 1))
        members[name] = labelled == int(np.argmax(sizes)) + 1
    return ({name: {'cells': np.flatnonzero(mask).tolist(), 'layerCells': np.flatnonzero(layers[name]).tolist()}
             for name, mask in members.items()}, members)


def scalp_bone_islands(role, shape, centre, *, radius_mm, spacing_mm, depth_mm=10., longest_mm=2.):
    """Reassign flecks of the bone estimate inside the scalp to the galea layer.

    Near the entry the working columns run along the outward normal. A run of
    at most ``longest_mm`` of bone with scalp immediately above and below it,
    within ``depth_mm`` of the skin surface, is a fleck of the bone estimate
    inside the scalp, not calvarium. It is reassigned to subcutaneous tissue and
    the mask is returned for the provenance record; ``role`` is updated in place.
    """
    bone = role['cortical_bone'] | role['cancellous_bone']
    scalp = role['skin'] | role['subcutaneous']
    islands = np.zeros(shape, dtype=bool)
    reach, longest = int(round(depth_mm / spacing_mm)), int(round(longest_mm / spacing_mm))
    ii, jj = np.ogrid[:shape[0], :shape[1]]
    i, j = np.nonzero(np.hypot(ii - centre[0], jj - centre[1]) * spacing_mm <= radius_mm)
    for a, b in zip(i, j):
        occupied = np.flatnonzero(scalp[a, b] | bone[a, b])
        if not len(occupied) or not scalp[a, b, occupied[-1]]:
            continue
        surface = occupied[-1]
        k = surface - 1
        while k > surface - reach:
            if bone[a, b, k]:
                low = k
                while low - 1 > surface - reach - longest and bone[a, b, low - 1]:
                    low -= 1
                if k - low + 1 <= longest and scalp[a, b, k + 1] and low - 1 >= 0 and scalp[a, b, low - 1]:
                    islands[a, b, low:k + 1] = True
                k = low - 1
            else:
                k -= 1
    for name in ('cortical_bone', 'cancellous_bone'):
        role[name] = role[name] & ~islands
    role['subcutaneous'] = role['subcutaneous'] | islands
    return islands


def epidural_plane(role, shape, centre, *, inner_mm, radius_mm, depth_mm, spacing_mm, interior_mm=0.):
    """Assumed stripped epidural plane under the craniotomy.

    Between ``inner_mm`` and ``radius_mm`` of the entry column (the burr hole,
    the kerf and the footplate's path) the soft intracranial cells within
    ``depth_mm`` of the locally deepest bone become free space and the dura is
    assigned to the next shell. Inside ``inner_mm`` (under the bone flap) the
    plane is ``interior_mm`` deep: the dura stripped from the inner table, so
    the sutured dura stays clear of the replaced flap. One-column dural walls
    at the outer boundary, and at the step between the two depths, keep the
    dura continuous with the dura against the inner table outside. Vessel and
    tumour cells are left as they are. Returns the plane; ``role`` is updated.
    """
    cells = int(round(depth_mm / spacing_mm))
    interior = int(round(interior_mm / spacing_mm))
    if cells <= 0:
        return np.zeros(shape, dtype=bool)
    bone = role['cortical_bone'] | role['cancellous_bone']
    i, j = np.ogrid[:shape[0], :shape[1]]
    distance = np.hypot(i - centre[0], j - centre[1]) * spacing_mm
    zone = ((distance >= inner_mm) & (distance <= radius_mm))[:, :, None]
    outer = zone & (distance > radius_mm - spacing_mm)[:, :, None]
    step = zone & (distance < inner_mm + spacing_mm)[:, :, None]
    inside = (distance < inner_mm)[:, :, None]
    disc = zone | inside
    soft = role['dura'] | role['csf'] | np.any([role[name] for name in _BRAIN_ROLES], axis=0)
    # Face steps keep the plane at ``cells`` in every column without thickening
    # it on oblique bone; the dural shell uses edge neighbours, as the dura does.
    # Where the inner table steps, the plane follows the deepest bone within the
    # reach of the cutter and its footplate (3 mm across), so neither meets a dural step.
    across = np.zeros((7, 7, 1), dtype=bool)
    across[:, :, 0] = np.hypot(*np.mgrid[-3:4, -3:4]) <= 3.
    spread = ndimage.binary_dilation(bone, across)
    face = ndimage.generate_binary_structure(3, 1)
    near = ndimage.binary_dilation(spread, face, iterations=cells) & soft & disc
    shallow = (ndimage.binary_dilation(spread, face, iterations=interior) & soft & disc if interior > 0
               else np.zeros(shape, dtype=bool))
    plane = (near & zone & ~outer & ~step) | (shallow & (inside | step))
    walls = (near & outer) | (near & step & ~shallow)
    occupied = np.where(inside, shallow, near)
    deep = (ndimage.binary_dilation(plane | bone, ndimage.generate_binary_structure(3, 2))
            & soft & (disc if interior > 0 else zone) & ~occupied)
    keep = ~disc if interior > 0 else ~zone
    role['dura'] = (role['dura'] & keep) | walls | deep
    for name in ('csf', *_BRAIN_ROLES):
        role[name] = role[name] & ~plane & ~role['dura']
    return plane


def host_cusa_profile():
    """The CUSA V3 profile declared by host rehearsals, with its assumed-research rate."""
    from .surgical_cusa_v3 import default_profile
    profile = default_profile()
    profile['capacityMm3PerSecond'] = HOST_CUSA_MM3_PER_SECOND
    profile['provenance'] = {'kind': 'assumed-research', 'description': (
        'Host rehearsal rate of 40 mm3/s. Clinical ultrasonic aspirators debulk soft glioma on the order of '
        'cm3 per minute, so the 2 mm3/s default would take about two simulated hours for a 14 cm3 lesion. '
        'Uncalibrated contact-capacity surrogate; not a device or patient calibration.')}
    return profile


def _source_class(host):
    data = host.get('data_case') or {}
    if data.get('classification'):
        return str(data['classification'])
    if host.get('is_synthetic') is True or host.get('generated') is True:
        return 'synthetic'
    return 'acquired-or-unverified'


def _rim_grip(member, shape, centre, rim_mm, spacing_mm, inset_mm=GRIP_INSET_MM, fwd_ij=(0., -1.)):
    """Highest outer cell of the flap within 2 mm of a point ``inset_mm`` inside its free rim.

    The extreme rim of a digital horseshoe can be a single column standing
    below its retained neighbours, where closed jaws would touch them. Closing
    jaws from above meet the highest nearby cell first, so the declared grip
    is that cell and the registered grip follows the declared trajectory.
    """
    if fwd_ij == (0., -1.):
        ci = int(round(centre[0]))
        cj = int(round(centre[1] - (rim_mm - inset_mm) / spacing_mm))
    else:
        ci = int(round(centre[0] + fwd_ij[0] * (rim_mm - inset_mm) / spacing_mm))
        cj = int(round(centre[1] + fwd_ij[1] * (rim_mm - inset_mm) / spacing_mm))
    reach = int(round(2. / spacing_mm))
    best = None
    for i in range(ci - reach, ci + reach + 1):
        for j in range(cj - reach, cj + reach + 1):
            if math.hypot(i - ci, j - cj) * spacing_mm > 2.:
                continue
            column = np.flatnonzero(member[i, j])
            if len(column) and (best is None or column[-1] > best[2]):
                best = (i, j, int(column[-1]))
    if best is None:
        raise ValueError('HOST_REHEARSAL_GRIP_WITHOUT_TISSUE')
    return int(np.ravel_multi_index(best, shape))


def burr_hole(role, shape, affine, centre, flap_cells, *, spacing_mm, bone_radius_mm, pilot_azimuth_deg=0.):
    """Pilot burr hole beside the bone flap, through the full local skull thickness.

    The hole is centred ``PILOT_OFFSET_MM`` outside the flap radius so the
    4 mm burr can clear beside the flap. The default bearing is lateral (+i).
    The azimuth turns that bearing toward +j. The port includes non-flap bone
    the burr can reach between the outer surface and 1 mm above the inner
    table, so the contact-limited burr can always clear what it touches.
    """
    from .geometry import GeometryScene, capsule_voxel_indices
    bone = role['cortical_bone'] | role['cancellous_bone']
    azimuth = math.radians(pilot_azimuth_deg)
    offset = (bone_radius_mm + PILOT_OFFSET_MM) / spacing_mm
    i = int(round(centre[0] + offset * math.cos(azimuth)))
    j = int(round(centre[1] + offset * math.sin(azimuth)))
    column = np.flatnonzero(bone[i, j])
    if not len(column):
        raise ValueError('HOST_REHEARSAL_PILOT_WITHOUT_BONE')
    top = bottom = int(column[-1])
    while bottom - 1 >= 0 and bone[i, j, bottom - 1]:
        bottom -= 1

    def world(k):
        return affine[:3, :3] @ np.array([i, j, k], dtype=float) + affine[:3, 3]
    cover = capsule_voxel_indices(GeometryScene(np.zeros(shape, dtype=bool), affine),
                                  world(top + 6. / spacing_mm), world(bottom + 1. / spacing_mm), PORT_RADIUS_MM)
    flap = np.zeros(shape, dtype=bool)
    flap.flat[flap_cells] = True
    keep = bone[tuple(cover.T)] & ~flap[tuple(cover.T)]
    port = np.ravel_multi_index(cover[keep].T, shape)
    return {'pilotCenterMm': world((top + bottom) / 2.).tolist(), 'portCells': sorted(map(int, port))}


def fixation_anchors(bone_body, bone, shape, affine, centre, *, spacing_mm, bone_radius_mm):
    """Two outer rim cells of the bone flap, one each side of the hinge axis, that a plate can fix.

    The engine fixes an anchor to the first retained bone cell 2, 3 or 4 mm
    along the anchor's first seam edge. On a curved calvarium the outer rim
    cells step outward into scalp, and the kerf removes bone up to about 2.7 mm
    outside the flap, so the generic anchor choice can find no retained bone.
    Each anchor here is the highest flap cell of its column whose seam
    direction reaches bone beyond the kerf (``KERF_CLEAR_MM`` outside the flap
    radius) and outside the burr-hole port, ranked as the generic choice ranks them.
    """
    flap = np.zeros(shape, dtype=bool)
    flap.flat[bone_body['cells']] = True
    port = set(bone_body['portCells'])
    first = {}
    for a, b in bone_body['seamEdges']:
        first.setdefault(int(a), int(b))
    inverse = np.linalg.inv(affine)
    best = {}
    for cell, neighbour in first.items():
        ijk = np.unravel_index(cell, shape)
        if ijk[2] != np.flatnonzero(flap[ijk[0], ijk[1]])[-1]:
            continue
        origin, stationary = (affine[:3, :3] @ np.array(np.unravel_index([cell, neighbour], shape))).T + affine[:3, 3]
        direction = stationary - origin
        for distance in (2., 3., 4.):
            index = np.rint(inverse[:3, :3] @ (origin + direction * distance) + inverse[:3, 3]).astype(int)
            if np.any(index < 0) or np.any(index >= shape):
                break
            radial = math.hypot(index[0] - centre[0], index[1] - centre[1]) * spacing_mm
            candidate = int(np.ravel_multi_index(index, shape))
            if bone[tuple(index)] and not flap[tuple(index)] and candidate not in port \
                    and radial >= bone_radius_mm + KERF_CLEAR_MM:
                side = 1 if ijk[0] > centre[0] else -1
                # As the generic rank: lateral, away from the hinge (-j), outward (+k).
                rank = side * (ijk[0] - centre[0]) - .45 * (ijk[1] - centre[1]) + .45 * ijk[2]
                if side not in best or rank > best[side][0]:
                    best[side] = (rank, cell)
                break
    if set(best) != {-1, 1}:
        raise ValueError('HOST_REHEARSAL_NO_FIXABLE_BONE_ANCHOR')
    return [best[-1][1], best[1][1]]


# The scalpel's long blade (tool profile ``scalpel_long_blade``): the point capsule's radius. A tip this far above the
# bone face clears it; the deepest seam edge of a column is crossed within it from up to twice this above the face.
_BLADE_POINT_RADIUS_MM = .42
# A sheet is reflected for access at 90 degrees or more; the plan folds it to 100 (as the recorded host opening).
REFLECTED_DEG = 100.


def _r(values, places=2):
    return [round(float(v), places) for v in values]


def opening_targets(exposure, shape, affine, centre_ras, guarded_kerf=None):
    """What a free hand aims each opening tool at, in RAS millimetres, read from the authored cells (no new anatomy).

    The working grid's +k is the outward normal, so each authored seam or ring is a set of columns. A polyline vertex is
    the column's outer face on the planned line, ordered around the planned craniotomy axis from the hinge (an open
    line) or from the burr-hole port (the closed kerf ring); ``thicknessMm`` is the authored layer's thickness along
    the inward axis at the vertex. Grips are the authored grip cells.
    """
    affine = np.asarray(affine, dtype=float)
    spacing = float(np.linalg.norm(affine[:3, 0]))
    inward = -affine[:3, 2] / spacing
    centre = np.asarray(centre_ras, dtype=float)
    bodies = exposure['bodies']

    def ras(ijk):
        return affine[:3, :3] @ np.asarray(ijk, dtype=float).T + affine[:3, 3:4]

    def ring(ijk_of_columns, start_ras):
        """Columns {(i, j): (top_k, bottom_k)} ordered around the axis, from the bearing of ``start_ras``."""
        keys = list(ijk_of_columns)
        tops = ras([[i, j, ijk_of_columns[(i, j)][0] + .5] for i, j in keys]).T
        lateral = tops - centre - np.outer((tops - centre) @ -inward, -inward)
        basis = affine[:3, :2] / spacing
        angle = np.arctan2(lateral @ basis[:, 1], lateral @ basis[:, 0])
        s0 = np.asarray(start_ras, dtype=float) - centre
        start = math.atan2(s0 @ basis[:, 1], s0 @ basis[:, 0])
        order = np.argsort((angle - start) % (2. * math.pi), kind='stable')
        thickness = [(ijk_of_columns[keys[k]][0] - ijk_of_columns[keys[k]][1] + 1) * spacing for k in order]
        return tops[order], thickness

    def seam_columns(name):
        edges = np.asarray(bodies[name]['seamEdges'], dtype=np.int64)
        ijk = np.stack(np.unravel_index(edges.ravel(), shape), axis=1).reshape(-1, 2, 3).astype(float)
        mid = ijk.mean(axis=1)
        columns = {}
        for (i, j, k), (a, b) in zip(mid, ijk):
            key = (float(i), float(j))
            low = min(a[2], b[2])
            top, bottom = columns.get(key, (-np.inf, np.inf))
            columns[key] = (max(top, max(a[2], b[2])), min(bottom, low))
        return columns

    def line(name, start):
        tops, thickness = ring(seam_columns(name), start)
        return {'pointsRasMm': [_r(p) for p in tops], 'thicknessMm': _r(thickness, 1)}

    scalp, bone, dura = bodies['scalp'], bodies['bone'], bodies['dura']
    incision = line('scalp', scalp['hingeOriginMm'])
    incision.update(
        closed=False, axisRas=_r(inward, 6), corridorHalfWidthMm=round(.5 * spacing, 2),
        tipDepthMm=_r([max(0., t - 1.55 * _BLADE_POINT_RADIUS_MM) for t in incision['thicknessMm']], 2),
        depthRangeMm=[0., round(max(incision['thicknessMm']), 1)],
        bladeFlat='along the line (the cutting edge in the plane of the line and the inward axis)',
        rule=('A seam edge is divided where the blade plane crosses it within the blade capsule: the tip within '
              'corridorHalfWidthMm of the line, the flat along it, the shaft along axisRas; deeper than thicknessMm '
              'the blade meets bone.'))
    port = np.stack(np.unravel_index(np.asarray(bone['portCells'], dtype=np.int64), shape), axis=1)
    ports = []
    if len(port):
        # The port is authored around the pilot column (a capsule clipped by the flap), so its axis is that column.
        i, j, _ = np.rint(np.linalg.solve(affine[:3, :3], np.asarray(bone['pilotCenterMm']) - affine[:3, 3]))
        column = port[(port[:, 0] == i) & (port[:, 1] == j)]
        top, bottom = column[:, 2].max() + .5, column[:, 2].min() - .5
        ports.append({'centerRasMm': _r(ras([[i, j, top]])[:, 0]), 'axisRas': _r(inward, 6),
                      'radiusMm': PORT_RADIUS_MM, 'burrRadiusMm': 2., 'depthMm': round((top - bottom) * spacing, 1),
                      'pilotCenterRasMm': _r(bone['pilotCenterMm']),
                      'rule': ('The burr removes only port cells it touches: its axis within radiusMm - burrRadiusMm '
                               'of the centre, advanced along axisRas in contact-limited steps to depthMm.')})
    kerf = np.stack(np.unravel_index(np.asarray(bone['kerfCells'], dtype=np.int64), shape), axis=1)
    columns = {}
    for i, j, k in kerf:
        top, bottom = columns.get((float(i), float(j)), (-np.inf, np.inf))
        columns[(float(i), float(j))] = (max(top, k), min(bottom, k))
    kerf_points, kerf_depth = ring(columns, ports[0]['centerRasMm'] if ports else bone['restCenterMm'])
    dural = line('dura', dura['hingeOriginMm'])
    dural.update(closed=False, axisRas=_r(inward, 6), corridorHalfWidthMm=round(.5 * spacing, 2))

    from types import SimpleNamespace
    from .surgical_exposure_geometry import site_trajectory
    stub = SimpleNamespace(properties={'operativeExposureV1': exposure}, shape=shape, affine=affine,
                           points=lambda ids: ras(np.stack(np.unravel_index(np.asarray(ids, dtype=np.int64), shape),
                                                           axis=1)).T)

    def grip(name):
        body = bodies[name]
        point = ras([np.unravel_index(int(body['gripCell']), shape)])[:, 0]
        row = {'pointRasMm': _r(point), 'outwardRas': _r(body['outward'], 6)}
        if name == 'bone':
            row.update(restCenterRasMm=_r(body['restCenterMm']), parkCenterRasMm=_r(body['parkCenterMm']),
                       parkToleranceMm=1.2)
            return row
        # The grip's path as the sheet folds about its hinge, and where the retaining stay is set (the first
        # anchor cell, at the reflected angle) while the sheet is held there.
        angles = [float(a) for a in range(0, int(REFLECTED_DEG) + 1, 5)]
        path = [np.asarray(site_trajectory(stub, name, body['gripCell'], math.radians(a))) for a in angles]
        stay = np.asarray(site_trajectory(stub, name, body['anchorCells'][0], math.radians(REFLECTED_DEG)))
        # The stay tool comes onto the reflected sheet's outer face, turned toward the inward axis in 15 degree steps
        # until its 60 mm behind the stay clear the exterior plane by 10 mm (a hand reaches it from outside the field).
        hinge_axis, origin = np.asarray(body['hingeAxis'], float), np.asarray(body['hingeOriginMm'], float)
        sign = 1. if np.cross(path[0] - origin, path[1] - origin) @ hinge_axis > 0 else -1.
        face = -Rotation.from_rotvec(hinge_axis * sign * math.radians(REFLECTED_DEG)).apply(body['outward'])
        across = inward - (inward @ face) * face
        across = across / np.linalg.norm(across) if np.linalg.norm(across) > 1e-9 else inward
        plane_point = np.asarray(exposure['exterior']['pointRasMm'], float)
        plane_normal = np.asarray(exposure['exterior']['normalRas'], float)
        for tilt in range(0, 91, 15):
            stay_axis = math.cos(math.radians(tilt)) * face + math.sin(math.radians(tilt)) * across
            if (stay - stay_axis * 60. - plane_point) @ plane_normal >= 10.:
                break
        row.update(hingeOriginRasMm=_r(body['hingeOriginMm']), hingeAxisRas=_r(body['hingeAxis'], 6),
                   reflectDeg=REFLECTED_DEG, accessDeg=90.,
                   pathRasMm=[_r(point) for point in path],
                   pathDeg=angles,
                   stayRasMm=_r(stay), stayAxisRas=_r(stay_axis, 6), stayAxisTiltDeg=float(tilt),
                   stayTool='raney_clip_applier')
        return row
    return {
        'targetsSchema': 'resectionlab.opening-targets.v1', 'targetsFrame': 'RAS+ millimetres',
        'craniotomyCenterRasMm': _r(centre),
        'incisionLine': incision,
        'burrPorts': ports,
        'kerfCourse': {'pointsRasMm': [_r(p) for p in kerf_points], 'depthMm': _r(kerf_depth, 1), 'closed': True,
                       'axisRas': _r(inward, 6), 'corridorCells': len(bone.get('bladeCorridorCells', ())),
                       'corridorReachMm': bone.get('bladeCorridorReachMm'),
                       **({'guardedPathRasMm': [_r(p) for p in guarded_kerf],
                           'guardedRule': ('The guarded cutter tip, from the burr-hole port round the flap, with the '
                                           'foot under the inner table: shaft along axisRas, the foot trailing (tool '
                                           '+x against the direction of travel), fed with the cutter running.')}
                          if guarded_kerf is not None else {})},
        'duralSeam': dural,
        'flapGrip': grip('scalp'), 'boneGrip': grip('bone'), 'duraGrip': grip('dura'),
    }


# The dural hinges an intact opening may take: (turn of the hinge axis from +i in degrees, the prepared search's
# hingeAzimuthDeg; hinge distance from the centre in mm; bend length in mm). Grid turns only, so the straight sides
# stay on grid lines.
INTACT_DURAL_HINGES = tuple((bearing, reach, bend) for bend in (DURAL_BEND_MM, 3.) for reach in (10., 6.)
                            for bearing in (0., 90., 180., 270.))
DURAL_HINGE_RULE = 'dural-hinge-low-side-v1'


def _dural_rim_drop(body, shape, affine):
    """How far the dural flap's lowest cell lies below its hinge's deepest cell along its outward normal (mm)."""
    cells = np.asarray(body['cells'], dtype=np.int64)
    points = np.stack(np.unravel_index(cells, shape), axis=1) @ np.asarray(affine)[:3, :3].T + np.asarray(affine)[:3, 3]
    heights = dict(zip(cells.tolist(), (points - np.asarray(body['hingeOriginMm'])) @ np.asarray(body['outward'])))
    hinge = [heights[int(i)] for i, _ in body['hingeEdges']]
    return float(min(hinge) - min(heights.values()))


def _intact_dural_fold(build_exposure, assemble, record, shape, affine):
    """The dural hinge of an intact opening by the scalp's rule: grid hinges ranked by how far the flap's lowest cell
    lies below the hinge, each kept only if the engine's carried-body check admits the dura's whole fold to the stay
    angle on a fork where the scalp is reflected to that angle, the bone flap parked and its kerf and port removed
    (the state the dura is reflected from). The first admitted is kept; with none, the first ranked is kept and the
    record says so. ``record`` is filled in place."""
    from .surgical_engine import SurgicalEngine
    from .surgical_operative_exposure import fold_sweep_refusal

    ranked = []
    for order, hinge in enumerate(INTACT_DURAL_HINGES):
        try:
            built = build_exposure(*hinge, grid_exact=True)
        except ValueError as error:
            ranked.append((math.inf, order, hinge, None, str(error)))
            continue
        ranked.append((_dural_rim_drop(built[0]['bodies']['dura'], shape, affine), order, hinge, built, None))
    ranked.sort(key=lambda row: (row[0], row[1]))
    rows, chosen = [], None
    for rank, (drop, _, hinge, built, error) in enumerate(ranked):
        row = {'rank': rank, 'hingeAzimuthDeg': hinge[0], 'hingeDistanceMm': hinge[1], 'bendLengthMm': hinge[2],
               'rimDropBelowHingeMm': None if built is None else round(drop, 1)}
        refusal = (error, None)
        if built is not None:
            derived, scene = assemble(built[0])
            engine = SurgicalEngine(scene)
            config, bodies = scene.properties['operativeExposureV1']['bodies'], engine.state['operativeExposureV1']['bodies']
            bodies['scalp']['angleRad'] = math.radians(REFLECTED_DEG)
            bodies['bone']['translationMm'] = (np.asarray(config['bone']['parkCenterMm'])
                                               - np.asarray(config['bone']['restCenterMm'])).tolist()
            engine.state['removed'] = sorted(set(engine.state['removed']) | set(config['bone']['kerfCells'])
                                             | set(config['bone']['portCells']))
            refusal = fold_sweep_refusal(engine, 'dura', math.radians(REFLECTED_DEG))
        if refusal is None:
            row['status'] = 'admitted'
        else:
            row.update(status='refused', reason=refusal[0],
                       atDeg=None if refusal[1] is None else round(math.degrees(refusal[1]), 2))
        rows.append(row)
        if refusal is None:
            chosen = (row, built, derived, scene)
            break
    if chosen is None:
        first = next(row for row in ranked if row[3] is not None)
        derived, scene = assemble(first[3][0])
        chosen = (rows[[r[1] for r in ranked].index(first[1])], first[3], derived, scene)
    row, built, derived, scene = chosen
    record.update(rule=DURAL_HINGE_RULE, provenance='assumed-research', admitted=row['status'] == 'admitted',
                  hingeAzimuthDeg=row['hingeAzimuthDeg'], hingeDistanceMm=row['hingeDistanceMm'],
                  bendLengthMm=row['bendLengthMm'], rank=row['rank'], sweepDeg=[0., REFLECTED_DEG],
                  check='surgical_operative_exposure.fold_sweep_refusal',
                  checkedState='scalp reflected to the stay angle, bone flap parked, kerf and port removed',
                  candidates=rows)
    # The case's metadata carries the record: assemble again now that it is filled.
    derived, scene = assemble(built[0])
    return (*built, derived, scene)


def build_host_rehearsal(case, *, outward=None, spacing_mm=1., bone_radius_mm=22., dural_margin_mm=7., half_width_mm=75.,
                         depth_mm=110., above_mm=56., epidural_mm=EPIDURAL_PLANE_MM,
                         operative_scenario=False, pilot_azimuth_deg=0., prepared_exposure=None,
                         prepared_validator=None, prepared_attempts=None, prepared_check=lambda: None,
                         intact_opening=None, scalp_hinge_azimuth_deg=90., dural_fold_search=False, vein_estimate=None,
                         surface_revision=1, brain_surface=None, scalp_layers=False):
    """Return the derived working-grid case, its region mapping and the operative landmarks.

    The study needs layers declaring scalp or skin, skull, cerebral cortex,
    white matter and a tumour; a missing one is named in the error.

    ``intact_opening`` (opt-in, operative scenario only) is the rule record of a planned opening. The scene is the
    ordinary attached one and the case is marked ``integrated_rehearsal.stage = intact_opening_planned`` with the
    authored opening summarised as planned and not performed. Without it the case is unchanged.

    ``scalp_hinge_azimuth_deg`` (intact opening only) is the bearing of the scalp flap's hinge from the planned axis in
    the working frame (0 toward +i, 90 toward +j, the default hinge). The horseshoe, its subgaleal plane, its hinge
    axis and its grip turn with it; the craniotomy, the bone flap and the dura do not.

    ``dural_fold_search`` (intact opening only) chooses the dural hinge by rule (``_intact_dural_fold``) and records
    it in ``openingPlan.duralFlap``; without it the dural hinge is the default one.

    ``vein_estimate`` (intact opening only) is a ``resectionlab.vein-estimate.v1`` record of cortical veins traced on
    the scan. Each branch becomes its own vessel region under the modelled dura (``surgical_vein_estimate``), and the
    trace, its uncertainty and the displaced cells are recorded in ``corticalVeinEstimateV1``.

    ``surface_revision=2`` (intact opening only; ``surgical_brain_surface``) gives the whole head its assumed dura, lays
    it against the bone instead of stripping an epidural plane in advance, repairs gaps and flecks of the skull estimate
    over the whole grid instead of only round the planned opening and, with ``brain_surface`` (a
    ``resectionlab.brain-surface-estimate.v1`` record), raises the brain to the edge read on the scan. Recorded in
    ``surfaceEstimateV1``.

    ``scalp_layers`` (intact opening only; part of surface revision 2) keeps the scalp on the bone instead of emptying a
    subgaleal plane under the planned flap, and labels its two inner cells as assumed loose areolar tissue and
    pericranium over the vault (``surgical_scalp_layers``). Recorded in ``scalpLayersV1``.
    """
    from dataclasses import replace as dc_replace
    from .core import CaseData, SourceRef, thaw_json
    from .surgical_physics_v2 import default_profile as physics_profile
    from .surgical_exposure_geometry import FOLD_REFERENCE, exposure_declaration
    from .surgical_bone_rest import rest_declaration
    from .surgical_scene import from_case

    if not (math.isfinite(bone_radius_mm) and math.isfinite(dural_margin_mm)
            and 0. < dural_margin_mm < bone_radius_mm):
        raise ValueError('HOST_REHEARSAL_INVALID_OPENING_RADII')
    if not math.isfinite(pilot_azimuth_deg) or abs(pilot_azimuth_deg) > 180.:
        raise ValueError('HOST_REHEARSAL_INVALID_PILOT_AZIMUTH')
    if intact_opening is not None and (prepared_exposure is not None or not operative_scenario):
        raise ValueError('HOST_REHEARSAL_INTACT_OPENING_REQUIRES_OPERATIVE_ATTACHED_SCENE')
    if vein_estimate is not None:
        from . import surgical_vein_estimate as veins
        if intact_opening is None:
            raise ValueError('HOST_REHEARSAL_VEIN_ESTIMATE_REQUIRES_INTACT_OPENING')
        veins.validate(vein_estimate, host_case_hash=case.semantic_hash)
    from . import surgical_brain_surface as surfaces
    if surface_revision not in surfaces.REVISIONS:
        raise ValueError('HOST_REHEARSAL_SURFACE_REVISION_UNKNOWN')
    if surface_revision == 1 and brain_surface is not None or surface_revision != 1 and intact_opening is None:
        raise ValueError('HOST_REHEARSAL_SURFACE_REVISION_2_REQUIRED: a brain surface needs surface revision 2, '
                         'and that revision an intact opening')
    from . import surgical_scalp_layers as scalps
    scalp_layers = bool(scalp_layers) or surface_revision >= 2
    if scalp_layers and intact_opening is None:
        raise ValueError('HOST_REHEARSAL_SCALP_LAYERS_REQUIRE_INTACT_OPENING')
    if brain_surface is not None:
        surfaces.validate(brain_surface, host_case_hash=case.semantic_hash)
    scalp_orientation = {}
    if float(scalp_hinge_azimuth_deg) != 90.:
        if intact_opening is None or not math.isfinite(scalp_hinge_azimuth_deg):
            raise ValueError('HOST_REHEARSAL_SCALP_HINGE_AZIMUTH_REQUIRES_INTACT_OPENING')
        # Rounded so a grid bearing is exact: its straight sides then lie on grid lines, parallel to the fold.
        turn = math.radians(scalp_hinge_azimuth_deg)
        c, s = round(math.cos(turn), 12) + 0., round(math.sin(turn), 12) + 0.
        scalp_orientation = {'scalp_axis_ij': (s, -c + 0.), 'scalp_fwd_ij': (-c + 0., -s + 0.)}
    prepared_cfg = None
    scalp_geometry = {}
    if prepared_exposure is not None:
        prepared_cfg = dict(prepared_exposure) if isinstance(prepared_exposure, dict) else {}
        mode = prepared_cfg.get('mode', 'supported-bodies')
        if mode != 'supported-bodies':
            raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: unsupported mode ' + str(mode))
        min_reach = float(math.ceil(2. * bone_radius_mm + 30.))
        if prepared_cfg.get('workingField'):
            from .surgical_exposure_geometry import MAX_ANGLE
            from .surgical_operative_exposure import PREPARED_MIN_CONE_HALF_ANGLE_DEG
            from .surgical_tool_profiles import CUSA_FLAT_TIP_RADIUS_MM

            # Keep the full bone window clear through the height of the raised
            # flap, including clearance for a CUSA shaft at the cone edge.
            rise = 2. * bone_radius_mm + SCALP_FLAP_DEPTH_MM
            clearance = CUSA_FLAT_TIP_RADIUS_MM + rise * math.tan(math.radians(PREPARED_MIN_CONE_HALF_ANGLE_DEG))
            roll = SCALP_BEND_MM / MAX_ANGLE
            scalp_geometry = {'scalp_margin_mm': max(SCALP_MARGIN_MM, math.ceil(clearance + 2.)),
                              'scalp_hinge_margin_mm': math.ceil(roll + clearance + 2.)}
            # Entry is on the brain envelope. Include the full cut length
            # and the overlying head layers in the outward grid extent.
            raised_extent = 2. * bone_radius_mm + sum(scalp_geometry.values()) + 30.
            above_mm = max(float(above_mm), raised_extent)
        above_mm = max(float(above_mm), min_reach)
        half_width_mm = max(float(half_width_mm), min_reach)
    host = thaw_json(case.metadata)
    roles, tracts, provenance = host_roles(case, include_source_tracts=operative_scenario)
    entry = plan_entry(case, roles, outward=outward)
    # The grid reaches far enough above the entry to hold the reflected scalp roll.
    shape, affine, centre = working_frame(entry, spacing_mm=spacing_mm, half_width_mm=half_width_mm,
                                          depth_mm=depth_mm, above_mm=above_mm)
    role, membership, image, filled = working_anatomy(
        case, roles, tracts, shape, affine, fill_centre=centre,
        fill_radius_mm=bone_radius_mm + EPIDURAL_MARGIN_MM + 2. if surface_revision == 1 else half_width_mm,
        assume_dura=surface_revision == 1)
    surface_record = sinus_roof = None
    if surface_revision >= 2:
        surface_record = surfaces.correct(role, shape, affine, brain_surface=brain_surface, vein_estimate=vein_estimate,
                                          revision=surface_revision)
        epidural_mm = 0.
    islands = scalp_bone_islands(role, shape, centre,
                                 radius_mm=bone_radius_mm + 24. if surface_revision == 1 else half_width_mm,
                                 spacing_mm=spacing_mm)
    plane = epidural_plane(role, shape, centre, inner_mm=bone_radius_mm - EPIDURAL_INNER_MM,
                           radius_mm=bone_radius_mm + EPIDURAL_MARGIN_MM, depth_mm=epidural_mm,
                           interior_mm=EPIDURAL_INTERIOR_MM,
                           spacing_mm=spacing_mm)
    scalp_record = None
    if scalp_layers:
        scalp_record, subgaleal = scalps.correct(role, shape, affine), np.zeros(shape, dtype=bool)
    else:
        subgaleal = subgaleal_plane(role, shape, centre, spacing_mm=spacing_mm, bone_radius_mm=bone_radius_mm,
                                    **scalp_geometry, **scalp_orientation,
                                    **({'deep_face': True} if intact_opening is not None else {}))
    tract_layers = tuple((name + ' (tract)', 'soft_tissue', 'tract', '#d6c79a', name, provenance.get('tract'))
                         for name in sorted(tracts))
    vein_rows, vein_masks, vein_receipt = (), {}, None
    if vein_estimate is not None:
        # Placed after the assumed epidural plane, which moved the dura the veins lie under.
        vein_masks, vein_receipt = veins.place(vein_estimate, role, shape, affine)
        vein_rows = tuple((row['name'], 'vessel', veins.KIND, veins.COLOUR, veins.ROLE, veins.PROVENANCE)
                          for row in vein_estimate['branches'])
        vein_masks = {row['name']: vein_masks[row['id']] for row in vein_estimate['branches']}
    if surface_revision >= 2:
        placed = np.any(list(vein_masks.values()), axis=0) if vein_masks else None
        bone = role['cortical_bone'] | role['cancellous_bone']
        looser = surfaces.sinus_roof(dict(role), affine, branches=placed, join_faces=False)[1]
        sinus_roof, receipt = surfaces.sinus_roof(role, affine, branches=placed)
        thinned = np.array(receipt.get('fromBoneColumns') or np.zeros((0, 2)), int)
        under = np.hypot(*(thinned - centre[:2]).T) * spacing_mm <= bone_radius_mm
        upper = bone[:, :, int(centre[2] - 30. / spacing_mm):].sum(axis=2) * spacing_mm
        surface_record['sinusRoof'] = {**receipt, 'declaredUncertainty': {
            'use': 'vary in sensitivity runs: the roof is assumed, and how it was taken is a choice',
            'lumenCellsBeforeAndAfter': [receipt['lumenCellsBefore'], receipt['lumenCellsAfter']],
            'boneThinnedColumns': len(thinned), 'boneThinnedColumnsWithinPlannedFlapRadius': int(under.sum()),
            'boneThicknessBeforeThereMedianMm': float(np.median(upper[tuple(thinned[under].T)])) if under.any() else None,
            'looserRule': {'rule': 'a lumen joined only at edges counts as one; not built',
                           **{key: looser[key] for key in ('fromLumenCells', 'fromBoneCells', 'lumenCellsAfter',
                                                           'faceJoinedLumenAfter') if key in looser}}}}
        if surface_revision >= 4:
            surface_record['duraClosed'] = surfaces.close_dura(role, affine, declared=placed,
                                                               floor=int(centre[2] - 30. / spacing_mm))
        surface_record['duraCells'] = int(role['dura'].sum())
        vein_masks[surfaces.ROOF] = sinus_roof      # its own region: the later row owns the cell
    rows = [*LAYERS, *tract_layers, *TUMOUR_LAYERS, *VESSEL_LAYERS, *vein_rows, *(scalps.ROWS if scalp_layers else ()),
            *((surfaces.ROOF_ROW,) if sinus_roof is not None else ())]
    brain = np.any([role[name] for name in ('white', 'deep', 'cortex')], axis=0)
    compartments, kept = {}, []
    for name, material, kind, colour, source, declared in rows:
        mask = (vein_masks[name] if name in vein_masks
                else membership[source] & brain if source in membership else role.get(source))
        if mask is None or not mask.any():
            continue
        compartments[name] = mask
        kept.append((name, material, kind, colour, source, declared or provenance.get(source, 'unknown')))
    mapping = [dict(id=index, name=name, material=material, color=colour, target=material == 'tumor')
               for index, (name, material, _, colour, _, _) in enumerate(kept, 1)]
    labels = np.zeros(shape, dtype=np.uint16)
    for region in mapping:
        labels[compartments[region['name']]] = region['id']
    if surface_revision >= 3:
        surface_record['flecks'] = surfaces.join_flecks(
            labels, mapping, {index: 'tract' if kind == 'tract' else source for index, (_, _, kind, _, source, _) in enumerate(kept, 1)})
        surface_record['vesselTies'] = surfaces.unheld_vessels(labels, mapping)
    owner = {name: labels == region['id'] for region, (name, *_) in zip(mapping, kept)}
    # Each cell has one owner, so a source mask and its engine membership agree.
    compartments = dict(owner)
    absent = np.zeros(shape, dtype=bool)
    final_role = {'skin': owner['Scalp skin'], 'subcutaneous': owner.get('Subcutaneous tissue and galea', absent),
                  'cortical_bone': owner['Skull cortical bone'],
                  'cancellous_bone': owner.get('Diploe', absent), 'dura': owner['Dura (assumed)'] | owner.get(surfaces.ROOF, absent)}
    rotation = affine[:3, :3] / spacing_mm
    lateral, toward_hinge, outward_unit = rotation[:, 0], rotation[:, 1], rotation[:, 2]
    forward0 = np.cross(lateral, outward_unit)
    entry_point = np.asarray(entry['entryRasMm'])

    def surface_point(offset_i, offset_j, mask):
        """Outermost cell of ``mask`` in the working column at a lateral offset from the entry."""
        i, j = int(round(centre[0] + offset_i / spacing_mm)), int(round(centre[1] + offset_j / spacing_mm))
        column = np.flatnonzero(mask[i, j])
        if not len(column):
            raise ValueError('HOST_REHEARSAL_LANDMARK_WITHOUT_TISSUE')
        return (affine[:3, :3] @ np.array([i, j, column[-1]]) + affine[:3, 3]).tolist()

    brain_surface = np.any([owner[name] for name, material, kind, *_ in kept
                            if kind in ('grayMatter', 'whiteMatter', 'tract', 'tumor')], axis=0)
    # The parked flap stays inside the working grid, above the lateral scalp.
    park = (entry_point + lateral * (bone_radius_mm + 26.) + outward_unit * 14.).tolist()
    # Field-material sites on cortex inside the dural opening, clear of the planned corticotomy.
    cottonoid, hemostat = surface_point(9., -9., brain_surface), surface_point(-9., -9., brain_surface)
    cortical_contact = surface_point(0., 0., brain_surface)

    def _build_exposure(rot_deg=0., dural_hinge_mm=10., dural_bend_mm=DURAL_BEND_MM, grid_exact=False):
        if rot_deg == 0. and dural_hinge_mm == 10.:
            dura_axis = lateral
            axis_ij, fwd_ij = (1., 0.), (0., -1.)
        else:
            rad = math.radians(rot_deg)
            turn = (math.cos(rad), math.sin(rad))
            if grid_exact:   # the intact search: a grid turn is exact, so its straight sides lie on grid lines
                turn = tuple(round(v, 12) + 0. for v in turn)
            dura_axis = turn[0] * lateral + turn[1] * forward0
            dura_fwd = np.cross(dura_axis, outward_unit)
            axis_ij = (float(np.dot(lateral, dura_axis)), float(np.dot(toward_hinge, dura_axis)))
            fwd_ij = (float(np.dot(lateral, dura_fwd)), float(np.dot(toward_hinge, dura_fwd)))
            if grid_exact:
                axis_ij, fwd_ij = (tuple(round(v, 12) + 0. for v in pair) for pair in (axis_ij, fwd_ij))
        bodies, members = opening_bodies(final_role, shape, centre, spacing_mm=spacing_mm,
                                         bone_radius_mm=bone_radius_mm, dural_margin_mm=dural_margin_mm,
                                         dural_hinge_mm=dural_hinge_mm, dural_axis_ij=axis_ij, dural_fwd_ij=fwd_ij,
                                         **scalp_geometry, **scalp_orientation)
        bone_layer = bodies['bone']['layerCells']
        exposure = exposure_declaration(
            shape, affine, scalp=bodies['scalp'], bone=bodies['bone'], dura=bodies['dura'], bone_material=bone_layer,
            park_center=park, cottonoid_site=cottonoid, hemostat_site=hemostat, hinge_axis=lateral.tolist(),
            outward=outward_unit.tolist(), max_body_cells=60000, dura_hinge_axis=dura_axis.tolist(),
            **({'scalp_hinge_axis': (scalp_orientation['scalp_axis_ij'][0] * lateral
                                     + scalp_orientation['scalp_axis_ij'][1] * toward_hinge).tolist()}
               if scalp_orientation else {}))
        # The thick scalp is gripped 4 mm inside its rim. The thin dura is gripped at
        # its rim, so after it is folded back the rim is what a closing jaw meets first.
        for name, bend, rim, inset, g_fwd in (
            ('scalp', SCALP_BEND_MM, bone_radius_mm + scalp_geometry.get('scalp_margin_mm', SCALP_MARGIN_MM) - 2.,
             GRIP_INSET_MM, scalp_orientation.get('scalp_fwd_ij', (0., -1.))),
            ('dura', dural_bend_mm, bone_radius_mm - dural_margin_mm, 0., fwd_ij),
        ):
            try:
                grip_cell = _rim_grip(members[name], shape, centre, rim, spacing_mm, inset, fwd_ij=g_fwd)
            except ValueError:
                if prepared_cfg is not None and name == 'dura':
                    grip_cell = exposure['bodies']['dura']['gripCell']
                else:
                    raise
            exposure['bodies'][name].update(
                foldReference=FOLD_REFERENCE, bendLengthMm=bend, gripCell=grip_cell)
        bone_body = exposure['bodies']['bone']
        # The guarded cutter may widen the trough beside the kerf ring, never into the flap.
        ring = np.zeros(shape, dtype=bool)
        ring.flat[bone_body['kerfCells']] = True
        near_ring = ndimage.distance_transform_edt(~ring, sampling=spacing_mm) <= BLADE_CORRIDOR_MM
        corridor = near_ring & (final_role['cortical_bone'] | final_role['cancellous_bone'])
        corridor.flat[bone_body['cells']] = False
        bone_body['bladeCorridorCells'] = np.flatnonzero(corridor).tolist()
        bone_body['bladeCorridorReachMm'] = BLADE_CORRIDOR_MM + .05
        if prepared_cfg is None:
            bone_body.update(burr_hole(final_role, shape, affine, centre, bone_body['cells'], spacing_mm=spacing_mm,
                                       bone_radius_mm=bone_radius_mm, pilot_azimuth_deg=pilot_azimuth_deg))
        else:
            bone_body.update(portCells=[], pilotCenterMm=None)
        bone_body['anchorCells'] = fixation_anchors(
            bone_body, final_role['cortical_bone'] | final_role['cancellous_bone'], shape, affine, centre,
            spacing_mm=spacing_mm, bone_radius_mm=bone_radius_mm)
        exposure['boneRest'] = rest_declaration(shape, affine, bone_body)
        exposure['instrumentGeometryRevision'] = 3
        # Beyond the craniotomy the curved scalp lies below the dural plane; the
        # access-depth test applies within the bone opening only.
        exposure['accessDepthFootprintMm'] = bone_radius_mm + 2.
        if intact_opening is not None:
            # The intact opening's footprint is centred on the planned craniotomy axis (the entry column the bone
            # flap is cut around), not the dura's rest centre: the scalp seam outside the flap stays outside it.
            exposure['accessFootprintRevision'] = 1
            exposure['accessFootprintCenterMm'] = entry_point.tolist()
        exposure['exterior'] = {'normalRas': outward_unit.tolist(),
                                'pointRasMm': (entry_point + outward_unit * 4.).tolist()}
        return exposure, members, bone_body

    assumed = ['Dura (assumed)', *(name for name, *_ in scalps.ROWS if scalp_layers and name in compartments),
               *([surfaces.ROOF] if surfaces.ROOF in compartments else [])]
    overlay_memberships = {**{name: array_digest(mask) for name, mask in sorted(membership.items())
                              if name not in tracts},
                           'Bone estimate inside the scalp, reassigned to galea': array_digest(islands),
                           'Gaps in the skull estimate under the craniotomy, filled (assumed)':
                               array_digest(filled)}
    declaration_block = {
        'schema': SCHEMA, 'sourceClass': _source_class(host), 'role': (host.get('split') or {}).get('role'),
        'scope': SCOPE, 'hostCaseId': case.case_id, 'hostCaseHash': case.semantic_hash, 'hostRevision': case.revision,
        'workingGrid': {'spacingMm': spacing_mm, 'shape': list(shape), 'sampling': 'nearest host cell',
                        'frame': 'RAS+ millimetres; +k is the outward normal at the entry'},
        'entry': entry,
        'layers': [{'name': name, 'role': source, 'provenance': value} for name, _, _, _, source, value in kept],
        'assumedLayers': assumed,
        'freeSpaceMemberships': {'Subarachnoid and ventricular CSF (estimated)': array_digest(role['csf']),
                                 'Epidural plane under the craniotomy (assumed)': array_digest(plane),
                                 'Subgaleal plane under the scalp flap (assumed)': array_digest(subgaleal)},
        'overlayMemberships': overlay_memberships,
        'unknown': ['patient function', 'perfusion and vascular completeness', 'dural and bridging-vein anatomy',
                    'dural adherence to the inner table', 'tissue mechanics calibration',
                    'mass effect of the tumour'],
    }
    layers_metadata = {name: {'kind': kind, 'color': colour, 'provenance': value,
                              'review_status': 'assumed' if value == 'assumed' else 'unreviewed'}
                       for name, _, kind, colour, _, value in kept}
    version = 'v3' if operative_scenario else 'v2'
    references = (*case.source_refs, SourceRef('host-rehearsal-working-grid', f'derived://host-rehearsal/{version}/'
                                                + case.semantic_hash.removeprefix('sha256:'), provenance='estimated'))
    unknowns = tuple(sorted({*case.unknowns, 'dura_assumed', 'epidural_plane_assumed',
                             'subgaleal_plane_assumed' if scalp_record is None else 'scalp_layers_assumed',
                             'skull_estimate_gaps_filled',
                             'working_grid_resampled'}))

    dural_record = {}

    def _intact_block(exposure):
        bodies = exposure['bodies']
        bone = bodies['bone']
        return {
            'stage': INTACT_STAGE,
            'label': INTACT_LABEL,
            'sourceImageRole': 'acquired_baseline_intact_head',
            'intact_head_access_supported': True,
            'openingActions': 0,
            'openingPlan': {
                'schema': INTACT_SCHEMA, 'performed': False, 'provenance': 'assumed-research',
                'rule': {k: copy.deepcopy(v) for k, v in dict(intact_opening).items()
                         if k not in ('guardedKerfCourseRasMm', 'scalpFlap')},
                **({'scalpFlap': copy.deepcopy(dict(intact_opening)['scalpFlap'])}
                   if 'scalpFlap' in dict(intact_opening) else {}),
                **({'duralFlap': copy.deepcopy(dural_record)} if dural_record else {}),
                'boneRadiusMm': float(bone_radius_mm), 'duralMarginMm': float(dural_margin_mm),
                'pilotAzimuthDeg': float(pilot_azimuth_deg), 'pilotCenterRasMm': bone['pilotCenterMm'],
                **opening_targets(exposure, shape, affine, entry_point,
                                  guarded_kerf=dict(intact_opening).get('guardedKerfCourseRasMm')),
                'authored': {
                    'bodies': {name: {'cells': len(body['cells']), 'seamEdges': len(body['seamEdges']),
                                      'hingeEdges': len(body['hingeEdges'])} for name, body in sorted(bodies.items())},
                    'burrHolePortCells': len(bone['portCells']),
                    'kerfCells': len(bone['kerfCells']),
                    'bladeCorridorCells': len(bone.get('bladeCorridorCells', ())),
                    'fixationAnchorCells': list(bone.get('anchorCells', ())),
                },
            },
            'assumptions': [
                'Intact scan-derived head: scalp, bone and dura attached; 0 opening actions performed.',
                'The opening (scalp incision, pilot burr-hole port, craniotome kerf, hinges, dural seam) is authored '
                'by rule as a plan for the operator; nothing of it is performed.',
                'Dura (assumed), epidural plane, subgaleal plane and skull-gap fills are model assumptions derived '
                'from source anatomy.' if scalp_record is None else
                'Dura, pericranium, loose areolar tissue and skull-gap fills are model assumptions derived from source '
                'anatomy; no subgaleal plane is elevated in advance.',
            ],
        }

    def _assemble_case_and_scene(exposure, prepared_block=None):
        props = {'tissuePhysicsV2': physics_profile(), 'cusaV3': host_cusa_profile(),
                 'operativeExposureV1': exposure, PROPERTY: copy.deepcopy(declaration_block)}
        if prepared_block is not None:
            props[PREPARED_PROPERTY] = copy.deepcopy(prepared_block)
        if vein_receipt is not None:
            props[veins.PROPERTY] = veins.declaration(copy.deepcopy(vein_estimate), vein_receipt)
        if surface_record is not None:
            props[surfaces.PROPERTY] = copy.deepcopy(surface_record)
        if scalp_record is not None:
            props[scalps.PROPERTY] = copy.deepcopy(scalp_record)
        md = {
            'patient_group': host.get('patient_group'), 'patient_id': host.get('patient_id'),
            'split': host.get('split'), 'training_admitted': False, 'is_synthetic': host.get('is_synthetic'),
            'selected_modality': host.get('selected_modality'),
            'display_label': 'Operative rehearsal · ' + str(host.get('display_label', case.case_id)),
            'anatomy_layers': layers_metadata,
            'surgical_adapter': {'type': 'host-rehearsal-derivative', 'ownershipPrecedence': [name for name, *_ in kept],
                                 'materialByRegion': {region['name']: region['material'] for region in mapping}},
            'surgical_properties': props,
            'data_case': {**dict(host.get('data_case') or {}), 'derived_from_case_hash': case.semantic_hash},
        }
        if intact_opening is not None:
            md['integrated_rehearsal'] = _intact_block(exposure)
        if prepared_block is not None:
            md['integrated_rehearsal'] = {
                'stage': PREPARED_STAGE,
                'sourceImageRole': 'acquired_baseline_before_assumed_exposure',
                'intact_head_access_supported': False,
                'assumptions': [
                    'Assumed prepared cranial exposure (mode supported-bodies) initialised directly in the opened position with 0 simulated opening actions.',
                    'Scalp and dura reflected on retaining stays; bone flap parked on boneRest with kerf cells removed before rehearsal.',
                    'Dura (assumed), epidural plane, subgaleal plane and skull-gap fills are model assumptions derived from source anatomy.',
                    'Intact-head drilling and craniotomy are not supported on this preparation.',
                ],
            }
        derived = CaseData(case_id=case.case_id + '-OPERATIVE-REHEARSAL-' + version, revision=1, affine=affine, mri=image,
                           compartments=compartments, source_refs=references, unknowns=unknowns, metadata=md)
        scene = from_case(derived, mapping)
        if operative_scenario:
            from . import surgical_brain_shift as shift, surgical_cusa_v4 as selective
            from . import surgical_functional_mapping as functional, surgical_injury as injury
            from . import surgical_navigation as navigation, surgical_suction_traction as traction
            from . import surgical_vessel_bleeding as bleeding
            props['operativeExposureV1']['bodyDisplacementModel'] = 'transformed-body-exclusive-v1'
            # Host anatomical ownership stays exclusive. An anatomical tract estimate
            # may nevertheless cross a generated lesion or another tract estimate.
            props['hostTractMembershipV1'] = {
                'frame': 'source-working-grid',
                'regions': {name + ' (tract)': bleeding._runs(np.flatnonzero(membership[name]))
                            for name in sorted(tracts)},
                'provenance': provenance.get('tract', 'unknown'),
            }
            del props['cusaV3']
            props.update({
                selective.PROPERTY: selective.default_profile(contact_frame=selective.CURRENT_MATERIAL_FRAME),
                traction.PROPERTY: traction.default_profile(),
                injury.PROPERTY: injury.default_profile(shared_clock=True),
                functional.PROPERTY: functional.declaration(anatomy_only=True),
                shift.PROPERTY: shift.default_property(scene), navigation.PROPERTY: navigation.default_property(),
            })
            # A preparation without vessels lacks the segment evidence the bleeding
            # law requires; it must never acquire fictitious vessel geometry.
            if any(row['material'] == 'vessel' for row in mapping):
                props[bleeding.PROPERTY] = bleeding.declare(labels, mapping, affine)
            derived = dc_replace(derived, metadata=md)
            scene = from_case(derived, mapping)
        return derived, scene

    if prepared_cfg is None and intact_opening is not None and dural_fold_search:
        exposure, members, bone_body, derived, scene = _intact_dural_fold(
            _build_exposure, _assemble_case_and_scene, dural_record, shape, affine)
    elif prepared_cfg is None:
        exposure, members, bone_body = _build_exposure()
        derived, scene = _assemble_case_and_scene(exposure)
    else:
        from .surgical_engine import SurgicalEngine
        from .surgical_operative_exposure import PREPARED_REFLECTION_RAD, encode_runs

        rule_in = dict(prepared_cfg.get('rule') or {})
        normal_source = str(rule_in.get('normalSource', 'calvarial-fit'))
        if normal_source not in ('calvarial-fit', 'cortical-ray'):
            raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: invalid normalSource ' + normal_source)
        rule_block = {
            'schema': str(rule_in.get('schema', 'resectionlab.opening-by-rule.v1')),
            'candidateRank': int(rule_in.get('candidateRank', 0)),
            'marginMm': float(rule_in.get('marginMm', dural_margin_mm)),
            'extentPercentile': float(rule_in.get('extentPercentile', 90.0)),
            'normalSource': normal_source,
        }
        scalp_angle = float(prepared_cfg.get('scalpAngleRad', PREPARED_REFLECTION_RAD))
        missing_layers = []
        if not tracts:
            missing_layers.append('tracts')
        missing_layers.append('functional_mapping')
        for rkey in ('oedema', 'tumour_core', 'vein', 'artery', 'angiography_vessel'):
            if rkey not in roles:
                missing_layers.append(rkey)
        prepared_unknown = sorted({
            *declaration_block['unknown'],
            *case.unknowns,
            *((host.get('data_case') or {}).get('missing_anatomy') or ()),
            *(['white matter tracts'] if 'tracts' in missing_layers else []),
            'functional mapping',
            'surgical opening forces and unrecorded kerf course',
        })
        hinge_attempts = tuple(prepared_cfg.get('duralHinges', (
            (0., 10.), (0., 6.), (90., 6.), (270., 6.), (180., 6.), (90., 10.), (270., 10.), (180., 10.),
            # Explore other attached folds while keeping the approach column and source anatomy fixed.
            *((azimuth, reach) for reach in (8., 12.) for azimuth in (45., 315., 135., 225.)),
            *((azimuth, reach, 3.) for reach in (6., 10.) for azimuth in (0., 90., 270., 180.)),
            *((azimuth, 8., 3.) for azimuth in (45., 315., 135., 225.)),
        )))
        angles = (float(prepared_cfg.get('duraAngleRad', PREPARED_REFLECTION_RAD)),)
        if prepared_cfg.get('workingField'):
            from .surgical_exposure_geometry import MAX_ANGLE

            # Fold the dura back from the edge of the actual aperture. Keep
            # the compact bend first, with bearings explored around the same window.
            window_radius = bone_radius_mm - dural_margin_mm
            hinge_attempts = tuple((bearing, window_radius + inset, bend)
                                   for inset, bend in ((0., 3.), (-2., 3.), (0., DURAL_BEND_MM))
                                   for bearing in (0., 90., 270., 180., 45., 315., 135., 225.))
            angles = (MAX_ANGLE, PREPARED_REFLECTION_RAD)
        if prepared_validator is not None and 'duraAngleRad' not in prepared_cfg:
            from .surgical_exposure_geometry import MAX_ANGLE
            # Preserve the established hinge order at the nominal reflection.
            # Then retry the supported range with a higher reflection before
            # the caller advances the opening radius ladder.
            if not prepared_cfg.get('workingField'):
                angles += tuple(np.linspace(PREPARED_REFLECTION_RAD, MAX_ANGLE, 4)[1:])
        attempts = [] if prepared_attempts is None else prepared_attempts
        id_to_name = {region['id']: region['name'] for region in mapping}
        voxel_mm3 = abs(float(np.linalg.det(affine[:3, :3])))
        last_error = last_passive_refusal = None
        passive_settle = None
        derived = scene = members = bone_body = None
        base_derived = base_props = base_md = None
        for dura_angle, hinge in ((angle, hinge) for angle in angles for hinge in hinge_attempts):
            prepared_check()
            attempt = {'hingeAzimuthDeg': hinge[0], 'hingeDistanceMm': hinge[1],
                       'bendLengthMm': hinge[2] if len(hinge) > 2 else DURAL_BEND_MM,
                       'scalpReflectionDeg': math.degrees(scalp_angle),
                       'reflectionDeg': math.degrees(dura_angle)}
            try:
                exposure, members, bone_body = _build_exposure(*hinge)
                kerf_cells = sorted(set(map(int, bone_body['kerfCells'])))
                found_lbls, counts_lbl = np.unique(labels.ravel()[kerf_cells], return_counts=True)
                by_label_mm3 = {id_to_name[int(lbl)]: float(int(cnt) * voxel_mm3)
                                for lbl, cnt in zip(found_lbls, counts_lbl) if int(lbl) in id_to_name}
                prepared_block = {
                    'schema': PREPARED_SCHEMA,
                    'mode': 'supported-bodies',
                    'provenance': 'assumed-research',
                    'openingActions': 0,
                    'sourceHostCaseHash': case.semantic_hash,
                    'sourceHostRevision': int(case.revision),
                    'rule': rule_block,
                    'plannedOpening': {
                        'targetRasMm': list(map(float, entry['targetRasMm'])),
                        'entryRasMm': list(map(float, entry['entryRasMm'])),
                        'outwardRasUnit': [float(x) for x in outward_unit],
                        'boneRadiusMm': float(bone_radius_mm),
                        'duralMarginMm': float(dural_margin_mm),
                    },
                    'duralOpening': {
                        'centerRasMm': list(map(float, exposure['bodies']['dura']['restCenterMm'])),
                        'radiusMm': float(bone_radius_mm - dural_margin_mm),
                        'columnRuns': encode_runs({int(c) // int(shape[2]) for c in exposure['bodies']['dura']['cells']}),
                    },
                    'initial': {
                        'scalpAngleRad': scalp_angle,
                        'duraAngleRad': dura_angle,
                        'kerfCellRuns': encode_runs(kerf_cells),
                    },
                    'carvedVolumesMm3': {
                        'kerfMm3': float(len(kerf_cells) * voxel_mm3),
                        'byLabelMm3': by_label_mm3,
                    },
                    'missingLayers': missing_layers,
                    'unknown': prepared_unknown,
                }
                if operative_scenario:
                    exposure['bodyDisplacementModel'] = 'transformed-body-exclusive-v1'
                if base_derived is None:
                    cand_derived, cand_scene = _assemble_case_and_scene(exposure, prepared_block=prepared_block)
                    base_derived = cand_derived
                    base_props = thaw_json(base_derived.metadata['surgical_properties'])
                    base_md = thaw_json(base_derived.metadata)
                else:
                    cand_props = copy.deepcopy(base_props)
                    cand_props['operativeExposureV1'] = exposure
                    cand_props[PREPARED_PROPERTY] = prepared_block
                    cand_md = copy.deepcopy(base_md)
                    cand_md['surgical_properties'] = cand_props
                    cand_derived = dc_replace(base_derived, metadata=cand_md)
                    cand_scene = from_case(cand_derived, mapping)
                candidate = SurgicalEngine(cand_scene)
                if prepared_cfg.get('requireClearCorridor'):
                    from .surgical_operative_exposure import prepared_corridor_blocker, prepared_visible_cortex
                    blocker = prepared_corridor_blocker(candidate, np.asarray(cortical_contact), check_vessels=False)
                    if blocker is not None and prepared_cfg.get('workingField'):
                        visible = prepared_visible_cortex(candidate)
                        nearest = np.argsort(np.linalg.norm(visible - cortical_contact, axis=1), kind='stable')
                        for point in visible[nearest]:
                            prepared_check()
                            if prepared_corridor_blocker(candidate, point, check_vessels=False) is None:
                                blocker = None
                                break
                    if blocker is not None:
                        raise ValueError('PREPARED_CORRIDOR_BLOCKED: ' + blocker)
                if prepared_validator is not None:
                    passive_settle = prepared_validator(candidate, outward_unit)
                attempts.append({**attempt, 'status': 'feasible'})
                derived, scene = cand_derived, cand_scene
                break
            except ValueError as exc:
                attempts.append({**attempt, 'status': 'refused', 'reason': str(exc)})
                if prepared_cfg.get('workingField') and str(exc).startswith(
                        'PREPARED_EXPOSURE_INCONSISTENT: moved scalp outside grid'):
                    # The same scalp geometry is used for every dural hinge.
                    raise
                if str(exc).startswith('PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE:'):
                    last_passive_refusal = exc
                last_error = exc
        else:
            raise last_passive_refusal or last_error
    tumour = owner['Tumour rim'] | owner.get('Tumour core', absent)
    landmarks = {
        'caseHash': derived.semantic_hash, 'sceneId': scene.identity, 'sourceCaseId': derived.case_id,
        'entryCenterRasMm': entry['entryRasMm'], 'outwardRasUnit': outward_unit.tolist(),
        'lateralRasUnit': lateral.tolist(), 'towardHingeRasUnit': toward_hinge.tolist(),
        'targetRasMm': entry['targetRasMm'], 'tumourMm3': float(tumour.sum() * spacing_mm ** 3),
        'boneRadiusMm': bone_radius_mm, 'boneParkRasMm': park, 'pilotRasMm': bone_body['pilotCenterMm'],
        'cottonoidSiteRasMm': cottonoid, 'hemostatSiteRasMm': hemostat,
        'corticalContactRasMm': cortical_contact,
        'shape': list(shape), 'affine': affine.tolist(),
        'bodyCells': {name: int(mask.sum()) for name, mask in members.items()},
        'epiduralPlaneCells': int(plane.sum()),
    }
    if dural_margin_mm != 7.:
        landmarks['duralMarginMm'] = float(dural_margin_mm)
    if pilot_azimuth_deg:
        landmarks['pilotPlanV1'] = {'azimuthDeg': float(pilot_azimuth_deg)}
    if prepared_cfg is not None:
        landmarks['preparedExposure'] = thaw_json(derived.metadata['surgical_properties'][PREPARED_PROPERTY])
        if passive_settle is not None:
            landmarks['preparedPassiveSettle'] = passive_settle
    return derived, scene, landmarks


def declaration(scene):
    """Validated host provenance declaration of a scene, or None. It grants no permission."""
    value = scene.properties.get(PROPERTY)
    if value is None:
        return None
    required = {'schema', 'sourceClass', 'role', 'scope', 'hostCaseId', 'hostCaseHash', 'hostRevision',
                'workingGrid', 'entry', 'layers', 'assumedLayers', 'freeSpaceMemberships',
                'overlayMemberships', 'unknown'}
    if (not isinstance(value, dict) or set(value) != required or value['schema'] != SCHEMA
            or not isinstance(value['sourceClass'], str) or not value['sourceClass']
            or not (value['role'] is None or isinstance(value['role'], str))
            or not isinstance(value['hostCaseHash'], str) or not value['hostCaseHash'].startswith('sha256:')
            or not value['assumedLayers'] or not value['unknown']):
        raise ValueError('HOST_REHEARSAL_INVALID_DECLARATION')
    names = {region['name'] for region in scene.regions}
    declared = {row['name'] for row in value['layers']}
    if declared != names or not set(value['assumedLayers']) <= names:
        raise ValueError('HOST_REHEARSAL_LAYER_DECLARATION_MISMATCH')
    if PREPARED_PROPERTY in scene.properties:
        from .surgical_operative_exposure import prepared_declaration
        prepared = prepared_declaration(scene)
        if (prepared['sourceHostCaseHash'] != value['hostCaseHash']
                or prepared['sourceHostRevision'] != value['hostRevision']):
            raise ValueError('PREPARED_EXPOSURE_INCONSISTENT: sourceHost mismatch with hostRehearsalV1')
        for key in ('targetRasMm', 'entryRasMm', 'outwardRasUnit'):
            if not np.allclose(prepared['plannedOpening'][key], value['entry'][key], rtol=0., atol=1e-6):
                raise ValueError(f'PREPARED_EXPOSURE_INCONSISTENT: plannedOpening.{key} mismatch with host entry')
    return copy.deepcopy(value)


def identity(scene):
    value = declaration(scene)
    return None if value is None else semantic_digest(value)
