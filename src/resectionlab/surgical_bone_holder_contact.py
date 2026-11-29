"""Bilateral stock holder contact with owned bone in the rigid flap frame."""

from bisect import bisect_left
import math

import numpy as np
from scipy.spatial.transform import Rotation

from .geometry import _segment_cell_distances
from .surgical_tool_profiles import assembly_segments


REVISION = 'boneHolderContactRevision'
# Assumed-research resolution and alignment of the geometric contact check.
SECTION_SPACING_MM = .125
MIN_FACE_ALIGNMENT = .5
CONTACT_EPSILON_MM = 1e-9


def enabled(engine):
    return engine.scene.properties.get('operativeExposureV1', {}).get(REVISION) == 1


def _bone_intervals(start, end, indices):
    """Intervals inside retained source cells along a transverse line."""
    direction = end - start
    steps = np.abs(direction) > 1e-9
    offset = indices - start
    valid = np.all(np.abs(offset[:, ~steps]) < .5 - 1e-9, axis=1)
    indices = np.flatnonzero(valid)
    if not len(indices):
        return []
    faces = np.stack((offset[valid][:, steps] - .5, offset[valid][:, steps] + .5), axis=-1)
    faces /= direction[steps][None, :, None]
    enter = faces.min(axis=-1)
    exit = faces.max(axis=-1)
    axes = np.flatnonzero(steps)
    intervals = []
    for index, begins, ends in zip(indices, enter, exit, strict=True):
        first_axis, last_axis = int(begins.argmax()), int(ends.argmin())
        first, last = begins[first_axis], ends[last_axis]
        if first < last - 1e-9 and last > 0. and first < 1.:
            intervals.append((float(first), float(last), index, index, axes[first_axis], axes[last_axis]))
    components = []
    for interval in sorted(intervals):
        first, last, left, right, first_axis, last_axis = interval
        if components and first <= components[-1][1] + 1e-9:
            if last > components[-1][1] + 1e-9:
                beginning, _, leftmost, _, entry_axis, _ = components[-1]
                components[-1] = [beginning, last, leftmost, right, entry_axis, last_axis]
        else:
            components.append([first, last, left, right, first_axis, last_axis])
    return components


def jaw_contacts(engine, key, bone, position, quaternion, candidates):
    """Identify owned bone between the inward-facing stock cups.

    The production gripping-cup mesh uses 68% of the guard capsule radius,
    four cap strips per hemisphere and sixteen radial faces. An inscribed
    capsule accounts for both chord errors. Sample transverse lines every
    0.125 mm along the symmetric cups. Each accepted line crosses the retained
    flap from an exposed face to its opposite face, with both faces inside
    the respective inward cup. The bands supply no purchase.
    """
    retained = set(candidates)
    if not retained:
        return []
    slot = engine.state['slots'][key]
    parameters = engine.parameters(slot)
    parts = [part for part in assembly_segments(parameters['operativeToolProfileV1'], parameters['jawOpeningMm'],
                                                parameters.get('operativeToolAssemblyRevision', 1))
             if part[4] == 'gripping-cup']
    if len(parts) != 2:
        return []
    coordinates = np.array([part[:2] for part in parts])
    count = math.ceil(np.linalg.norm(coordinates[0, 1] - coordinates[0, 0]) / SECTION_SPACING_MM) + 1
    fractions = np.linspace(0., 1., count)
    sections = coordinates[None, :, 0] + fractions[:, None, None] * (coordinates[:, 1] - coordinates[:, 0])
    bone_rotation = Rotation.from_quat(bone['quaternion']).inv()
    jaw_rotation = Rotation.from_quat(quaternion)
    body = engine.scene.properties['operativeExposureV1']['bodies']['bone']
    centre = np.asarray(body['restCenterMm'])
    translation = np.asarray(position) - centre - bone['translationMm']
    lines = bone_rotation.apply(jaw_rotation.apply(sections.reshape(-1, 3)) + translation) + centre
    lines = engine.grid.world_to_voxel(lines).reshape(-1, 2, 3)
    low = np.maximum(np.floor(lines.min(axis=(0, 1)) - .5).astype(int), 0)
    high = np.minimum(np.ceil(lines.max(axis=(0, 1)) + .5).astype(int), np.array(engine.scene.shape) - 1)
    if np.any(low > high):
        return []
    indices = np.indices(tuple(high - low + 1), dtype=int).reshape(3, -1).T + low
    ids = np.ravel_multi_index(indices.T, engine.scene.shape)
    # Entire retained local flap, including non-candidate cells that would
    # make a purported side face internal to the solid.
    owner = engine._operative_body_for_cell
    removed = engine.state['removed']
    available = []
    for index, cell in enumerate(ids.tolist()):
        if owner.get(cell) == 'bone':
            position_in_ledger = bisect_left(removed, cell)
            if position_in_ledger == len(removed) or removed[position_in_ledger] != cell:
                available.append(index)
    indices, ids = indices[available], ids[available]
    radii = [part[2] * .68 * math.cos(math.pi / 16)**2 for part in parts]
    for section, (start, end) in zip(sections, lines, strict=True):
        width = float(np.linalg.norm(section[1] - section[0]))
        if width < 1e-9:
            continue
        for first, last, left, right, first_axis, last_axis in _bone_intervals(start, end, indices):
            if not (1e-9 < first <= radii[0] / width and
                    1. - radii[1] / width <= last < 1. - 1e-9 and first_axis == last_axis):
                continue
            alignment = abs(end[first_axis] - start[first_axis]) * engine.scene.spacing[first_axis] / width
            if alignment >= MIN_FACE_ALIGNMENT and ids[left] in retained and ids[right] in retained:
                return [[int(ids[left])], [int(ids[right])]]
    return []


def false_carried_raster_contacts(engine, key, position, quaternion, swept, working, shaft, permitted):
    """Find provably clear raster candidates while the verified flap moves.

    A rotor can increase a voxel corner's travel beyond the tip translation.
    The swept stock capsules already contain all working geometry over the
    step, including aperture motion. Recheck them against each source cube
    in its true initial rigid frame, adding an upper bound on that cube's
    whole-step translation and rotation. Only a strictly clear candidate
    can be discarded. Working cups and shafts use their own swept envelopes.
    Only the cup's registered neighborhood has a grip exception.
    """
    if not enabled(engine):
        return set(), set()
    bone = engine.state['operativeExposureV1']['bodies']['bone']
    if bone['heldBy'] != key:
        return set(), set()
    owner = engine._operative_body_for_cell
    candidates = [[cell for cell in sorted(cover) if owner.get(cell) == 'bone' and cell not in engine._protected_ids]
                  for cover in (working - permitted, shaft)]
    if not any(candidates):
        return set(), set()
    slot = engine.state['slots'][key]
    params = engine.parameters(slot)
    parts = assembly_segments(params['operativeToolProfileV1'], params['jawOpeningMm'],
                              params.get('operativeToolAssemblyRevision', 1))
    if len(swept) != len(parts) or any(
        envelope[3] != role or (role == 'working' and form != 'gripping-cup')
        for envelope, (_, _, _, role, form) in zip(swept, parts, strict=True)
    ):
        return set(), set()

    centre = np.asarray(engine.scene.properties['operativeExposureV1']['bodies']['bone']['restCenterMm'])
    rotation = Rotation.from_quat(bone['quaternion'])
    rigid_centre = centre + bone['translationMm']
    inverse = rotation.inv()
    start = np.asarray(slot['position'])
    angle = (Rotation.from_quat(quaternion) * Rotation.from_quat(slot['quaternion']).inv()).magnitude()
    translation = np.linalg.norm(np.asarray(position) - start)
    corner = .5 * np.linalg.norm(engine.scene.spacing)
    rotation_factor = 2 * np.sin(angle / 2)
    results = []
    for role, cells in zip(('working', 'shaft'), candidates, strict=True):
        result = set()
        if cells:
            indices = np.column_stack(np.unravel_index(cells, engine.scene.shape))
            initial_cells = rotation.apply(engine.scene.points(cells) - centre) + rigid_centre
            reach = np.linalg.norm(initial_cells - start, axis=1) + corner
            travel = translation + rotation_factor * reach
            clear = np.ones(len(cells), dtype=bool)
            for a, b, radius, part in swept:
                if part == role:
                    first, last = inverse.apply(np.asarray([a, b]) - rigid_centre) + centre
                    distance = _segment_cell_distances(engine.grid, indices, first, last)
                    clear &= distance > radius + travel + CONTACT_EPSILON_MM
            result.update(cell for cell, keep in zip(cells, clear, strict=True) if keep)
        results.append(result)
    return tuple(results)
