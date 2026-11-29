"""Sparse current ownership for the optional thin liquid display."""

from collections import defaultdict
import math

import numpy as np

from .geometry import segments_within_distance
from .surgical_motion import envelopes
from .surgical_operative_exposure import object_envelopes
from .surgical_position import describe_position
from . import surgical_topical_sheet


# Bound the work of the local appearance projection. Larger inventories
# retain the established field display and all of their measured amounts.
MAX_WET_CELLS = 32


def _possible_hardware_cover(floor, up, footprint_radius, obstacles):
    if not obstacles:
        return False
    outward_end = max(0., max(max(float((a - floor) @ up), float((b - floor) @ up)) + radius
                             for a, b, radius, _ in obstacles)) + footprint_radius
    ceiling = floor + up * outward_end
    return any(segments_within_distance(floor, ceiling, a, b, radius + footprint_radius)
               for a, b, radius, _ in obstacles)


def _possible_sheet_cover(floor, basis, footprint_half, boxes):
    """Conservative overlap of the full wet square and each above-floor OBB projection."""
    for center, axes, half in boxes:
        center_ijk = (center - floor) @ basis
        spans = (basis.T @ axes) * half
        if center_ijk[2] + np.abs(spans[2]).sum() < 0.:
            continue
        planar = spans[:2]
        # The projected OBB is a zonotope. Every separating normal comes
        # from a generator of that polygon or the wet rectangle's sides.
        directions = np.vstack((np.eye(2), np.column_stack((-planar[1], planar[0]))))
        if np.all(np.abs(directions @ center_ijk[:2]) <=
                  np.abs(directions @ planar).sum(axis=1) + np.abs(directions) @ footprint_half):
            return True
    return False


def view(engine, state_id):
    """Find exposed free cells and bind their unique retained backing owner.

    This does not certify a surface on the renderer's smooth mesh. The
    renderer must prove that separately using the same retained source owner.
    """
    wet = engine.state['fluid']
    if not wet or len(wet) > MAX_WET_CELLS or 'patientPosition' not in engine.state:
        return {}
    cached = engine.__dict__.get('_field_film_projection')
    if cached is not None and cached[0] == state_id:
        cells, up = cached[1:]
        return _packet(engine, state_id, cells, up)

    scene = engine.scene
    axes = scene.affine[:3, :3] / scene.spacing
    up = axes[:, 2]
    gravity = np.asarray(describe_position(engine.state['patientPosition'])['gravityRasMPerS2'])
    if (not np.allclose(axes.T @ axes, np.eye(3), atol=1e-12, rtol=0.)
            or not np.allclose(gravity / np.linalg.norm(gravity), -up, atol=1e-10, rtol=0.)):
        return {}

    occupancy = engine.occupancy()
    height = scene.shape[2]
    columns = defaultdict(list)
    for key, amount in wet.items():
        if amount > 0.:
            columns[int(key) // height].append((int(key), float(amount)))
    obstacles, sheet_boxes = [], []
    for obj in engine.state['operativeExposureV1']['objects']:
        if obj['status'] == 'retrieved':
            continue
        if obj.get('kind') == 'hemostat' and obj.get('fieldDressingRevision') == surgical_topical_sheet.REVISION:
            sheet_boxes.extend(surgical_topical_sheet.parts(engine, obj))
        else:
            obstacles.extend(object_envelopes(engine, obj))
    for slot in engine.state['slots'].values():
        if slot['inserted']:
            obstacles.extend(envelopes(engine.tools[slot['instrument']], engine.parameters(slot),
                                       slot['position'], slot['quaternion']))
    footprint_half = scene.spacing[:2] / 2.
    footprint_radius = float(np.linalg.norm(footprint_half))
    cells = []
    for column, entries in sorted(columns.items()):
        if math.fsum(amount for _, amount in entries) > scene.voxel_mm3:
            cells.extend((cell, None, 'overflow') for cell, _ in entries)
            continue
        occupied = np.flatnonzero(occupancy[np.arange(column * height, (column + 1) * height)])
        top = int(occupied[-1]) if len(occupied) else -1
        for cell, _ in sorted(entries):
            level = cell % height
            if level <= top:
                cells.append((cell, None, 'canopy'))
                continue
            floor = scene.points([cell])[0] - up * (scene.spacing[2] / 2.)
            if (_possible_hardware_cover(floor, up, footprint_radius, obstacles)
                    or _possible_sheet_cover(floor, axes, footprint_half, sheet_boxes)):
                cells.append((cell, None, 'hardware'))
                continue
            if level != top + 1 or top < 0:
                cells.append((cell, None, 'unsupported'))
                continue
            owners = occupancy.material_ids([cell - 1])
            if len(owners) != 1:
                cells.append((cell, None, 'ambiguous-owner'))
                continue
            owner = int(owners[0])
            if engine.by_label[int(scene.labels.flat[owner])]['material'] in ('soft_tissue', 'tumor'):
                cells.append((cell, owner, 'supported'))
            else:
                cells.append((cell, None, 'unsupported-material'))
    cache = (tuple(cells), tuple(map(float, up)))
    engine.__dict__['_field_film_projection'] = (state_id, *cache)
    return _packet(engine, state_id, *cache)


def _packet(engine, state_id, cells, up):
    return {'fieldFilmSupportV1': {'sceneId': engine.scene.identity, 'stateId': state_id,
            'outwardRas': list(up), 'cells': [list(row) for row in cells]}}
