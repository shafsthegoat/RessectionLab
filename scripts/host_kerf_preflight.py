"""Read-only full-tool stock screen for a fitted host craniotomy course."""
from __future__ import annotations

import itertools
import math

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from glioma_walkthrough_actions import edge_quaternion
from host_rehearsal_actions import ROUTER, _pilot_bounds
from resectionlab.geometry import GeometryScene, capsule_voxel_indices, capsule_voxel_indices_batch
from resectionlab.surgical_motion import swept_envelopes
from resectionlab.surgical_tools import OPERATIVE_TOOLS, operative_tool_parameters


def _sweep_steps(start, end, q_start, q_end, spacing):
    count = max(1, math.ceil(math.dist(start, end) / spacing))
    fractions = np.linspace(0., 1., count + 1)
    positions = np.linspace(start, end, count + 1)
    rotations = Slerp([0., 1.], Rotation.from_quat([q_start, q_end]))(fractions).as_quat()
    points = [{'position': p, 'quaternion': q} for p, q in zip(positions, rotations, strict=True)]
    return zip(points[:-1], points[1:], strict=True)


def screen_guarded_course(scene, course, *, feed_mm=.03, seating_only=False, occupied_labels=None):
    """Screen seating and cutting on the source field, with optimistic local stock removal.

    With no observed material field, source scalp-flap cells are treated
    as vacated. The reflected shape, equipment and flap movement must still
    pass engine validation.
    The axial pilot drill is credited only with stock in its ball sweep.
    During the kerf, credit reachable cutter stock after each sample. The
    guard must already clear at that sample. The engine decides actual
    feed and dwell, including contact duration and incomplete removal.
    The full-course result counts declared bone seam edges whose outer
    cell remains after ideal clearance.
    """
    exposure = scene.properties['operativeExposureV1']
    bodies = exposure['bodies']
    cfg = bodies['bone']
    port = set(cfg['portCells'])
    kerf = set(cfg['bladeCorridorCells'])
    flap = set(cfg['cells'])
    permitted = port | kerf
    declared_bone = permitted | flap
    if occupied_labels is None:
        occupied = scene.labels.ravel().copy()
        occupied[np.asarray(bodies['scalp']['cells'], dtype=int)] = 0
    else:
        if np.shape(occupied_labels) != scene.shape:
            raise ValueError('The observed stock field must share the working grid')
        occupied = np.asarray(occupied_labels).ravel()
    bone_ids = [region['id'] for region in scene.regions if region['material'] == 'bone']
    bone = np.isin(occupied, bone_ids)
    grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)
    pilot, top, bottom = _pilot_bounds(scene)
    drill = capsule_voxel_indices(grid, [*pilot[:2], top + 1.8], [*pilot[:2], bottom + 1.], 2.)
    drill_cells = set(np.ravel_multi_index(drill.T, scene.shape))
    cleared = port & drill_cells
    offsets = np.asarray(list(itertools.product((-1, 0, 1), repeat=3)))
    frontier = set()

    def add_neighbours(cells):
        if not cells:
            return
        at = np.asarray(np.unravel_index(sorted(cells), scene.shape)).T
        neighbours = (at[:, None, :] + offsets).reshape(-1, 3)
        valid = np.all((neighbours >= 0) & (neighbours < scene.shape), axis=1)
        frontier.update(kerf & set(np.ravel_multi_index(neighbours[valid].T, scene.shape)))

    add_neighbours(cleared)
    revision = int(exposure.get('instrumentGeometryRevision', 1))
    params = operative_tool_parameters('craniotome', {**ROUTER, 'jawOpeningMm': 2.}, revision)
    tool = OPERATIVE_TOOLS['craniotome']
    first_roll = edge_quaternion(course[1], course[0])
    above = [*pilot[:2], max(26., course[0][2] + 26.)]
    rows = {}
    phases = ('seating',) if seating_only else ('seating', 'kerf')
    for phase in phases:
        blocked_shaft, foreign_working, no_stock_working = set(), set(), set()
        retained_flap_working, protected_tissue = set(), set()
        total = 0
        if phase == 'seating':
            segments = ((above, course[0], first_roll, first_roll, .333),)
        else:
            rolls = [first_roll, *(edge_quaternion(b, a) for a, b in zip(course, course[1:]))]
            segments = ((a, b, qa, qb, feed_mm) for a, b, qa, qb in zip(course, course[1:], rolls, rolls[1:]))
        for a, b, qa, qb, step in segments:
            for start, end in _sweep_steps(a, b, qa, qb, step):
                sweep = swept_envelopes(tool, params, start, end)
                covers = capsule_voxel_indices_batch(grid, [(x, y, r) for x, y, r, _ in sweep])
                parts = {'working': set(), 'shaft': set()}
                for (_, _, _, role), voxels in zip(sweep, covers, strict=True):
                    flat = np.ravel_multi_index(voxels.T, scene.shape)
                    parts[role].update(flat[occupied[flat] > 0])
                shaft = parts['shaft'] - cleared
                working = parts['working'] - cleared
                work_bone = {cell for cell in working if bone[cell]}
                blocked_shaft.update(shaft)
                retained_flap_working.update(work_bone & flap)
                foreign_working.update(work_bone - declared_bone)
                protected_tissue.update(working - work_bone)
                if work_bone and not work_bone & declared_bone:
                    no_stock_working.update(work_bone)
                gain = work_bone & frontier
                cleared.update(gain)
                add_neighbours(gain)
                total += 1
        rows[phase] = {'samples': total, 'blockedShaftCells': len(blocked_shaft),
                       'retainedFlapWorkingContacts': len(retained_flap_working),
                       'workingBoneOutsideDeclaredCells': len(foreign_working),
                       'workingSamplesWithoutAuthoredContactCells': len(no_stock_working),
                       'workingNonBoneCells': len(protected_tissue)}
    drill_outside_port = int(np.count_nonzero(bone[list(drill_cells - port)]))
    safe = drill_outside_port == 0 and all(
        not any(row[key] for key in ('blockedShaftCells', 'workingBoneOutsideDeclaredCells',
                                    'workingSamplesWithoutAuthoredContactCells', 'workingNonBoneCells'))
        for row in rows.values())
    seam = cfg.get('seamEdges')
    uncovered_edges = sum(outer not in cleared for _, outer in seam) if seam and not seating_only else None
    return {'screenPass': safe, 'pilotDrillStockOutsidePort': drill_outside_port,
            'idealKerfClearedCells': len(cleared & kerf), 'uncoveredBoneSeamEdges': uncovered_edges, 'phases': rows}
