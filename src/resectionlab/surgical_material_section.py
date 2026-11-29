"""Bounded, read-only sections through the accepted material occupancy."""
import base64

import numpy as np


SOLIDS = frozenset({'bone', 'soft_tissue', 'tumor', 'membrane', 'functional_region'})
MAX_SIDE_MM = 200
MAX_SAMPLES = 160_000


def _vector(value):
    if (not isinstance(value, list) or len(value) != 3 or
            any(type(v) not in (int, float) or not -1e5 <= v <= 1e5 for v in value)):
        raise ValueError('A material section requires finite RAS millimetre coordinates')
    return np.asarray(value, dtype=float)


def sample(engine, plane, *, check=lambda: None):
    """Return little-endian region IDs for pixel centres, row-major, from accepted occupancy."""
    section, _ = _sample(engine, plane, check)
    return base64.b64encode(section.tobytes()).decode('ascii')


def _sample(engine, plane, check):
    section, coverage, _ = _sample_details(engine, plane, check)
    return section, coverage


def _sample_details(engine, plane, check):
    if not isinstance(plane, dict) or set(plane) != {'origin', 'across', 'down', 'width', 'height', 'stepMm'}:
        raise ValueError('A material section requires a declared physical plane')
    width, height, step = (plane[k] for k in ('width', 'height', 'stepMm'))
    if (type(width) is not int or type(height) is not int or min(width, height) < 1 or
            width * height > MAX_SAMPLES or type(step) not in (int, float) or not 0.0625 <= step <= 2 or
            max(width, height) * step > MAX_SIDE_MM):
        raise ValueError('Material section exceeds the physical sampling budget')
    origin, across, down = (_vector(plane[k]) for k in ('origin', 'across', 'down'))
    basis = np.stack((across, down))
    if not np.allclose(basis @ basis.T, np.eye(2), atol=1e-6, rtol=0):
        raise ValueError('Material section axes must be orthonormal')
    scene = engine.scene
    inverse = scene.inverse
    start = origin @ inverse[:3, :3].T + inverse[:3, 3]
    voxel_across, voxel_down = basis @ inverse[:3, :3].T
    columns = (np.arange(width) + .5)[:, None] * step * voxel_across
    check()
    occupancy = engine.occupancy()
    owner = scene.labels.ravel()
    solids = np.zeros(65536, dtype='<u2')
    vascular_regions = []
    for region in scene.regions:
        if region['material'] in SOLIDS:
            solids[region['id']] = region['id']
        elif region['material'] == 'vessel':
            vascular_regions.append(region['id'])
    section = np.zeros((height, width), dtype='<u2')
    section_owners = np.full((height, width), -2, dtype=np.int64) if vascular_regions else None
    for row in range(0, height, 32):
        check()
        rows = (np.arange(row, min(row + 32, height)) + .5)[:, None] * step * voxel_down
        ijk = np.floor(start + rows[:, None, :] + columns[None, :, :] + .5).astype(np.int64)
        inside = np.all((ijk >= 0) & (ijk < scene.shape), axis=-1)
        occupied = occupancy[np.ravel_multi_index(ijk[inside].T, scene.shape)]
        labels = np.zeros(len(occupied), dtype='<u2')
        hit = occupied != 0
        labels[hit] = solids[owner[occupied[hit] - 1]]
        section[row:row + len(rows)][inside] = labels
        if section_owners is not None:
            section_owners[row:row + len(rows)][inside] = occupied - 1
    coverage = {'annularWallSamples': 0, 'unboundVesselSamples': 0}
    unresolved_bits = None
    if section_owners is not None:
        check()
        y, x = np.nonzero(section_owners >= -1)
        world = origin + step * ((x + .5)[:, None] * across + (y + .5)[:, None] * down)
        source_cells = section_owners[y, x]
        coarse_vessel = (source_cells >= 0) & np.isin(owner[np.maximum(source_cells, 0)], vascular_regions)
        if 'vesselLumenV1' in scene.properties:
            bore, wall = _vascular_material(engine, world, source_cells, coarse_vessel, check)
            coverage['annularWallSamples'] = int(np.count_nonzero(wall))
            unresolved_cells = _unresolved_vessel_owners(engine, source_cells[coarse_vessel & (wall == 0)], check)
            unresolved = coarse_vessel & (wall == 0) & np.isin(source_cells, list(unresolved_cells))
        else:
            bore = np.zeros(len(x), dtype=bool)
            wall = np.zeros(len(x), dtype='<u2')
            unresolved = coarse_vessel
        coverage['unboundVesselSamples'] = int(np.count_nonzero(unresolved))
        if coverage['unboundVesselSamples']:
            mask = np.zeros((height, width), dtype=bool)
            mask[y[unresolved], x[unresolved]] = True
            unresolved_bits = np.packbits(mask.ravel(), bitorder='little').tobytes()
        section[y[bore], x[bore]] = 0
        section[y[wall != 0], x[wall != 0]] = wall[wall != 0]
    return section, coverage, unresolved_bits


def _unresolved_vessel_owners(engine, source_cells, check):
    from .surgical_vessel_lumen import unresolved_raster_owners

    bound = engine.scene._vessel_lumen_owners
    unresolved = set()
    sections = {}
    for cell in map(int, np.unique(source_cells)):
        section = bound.get(cell)
        if section is None:
            unresolved.add(cell)
        else:
            _, local = sections.setdefault(section.row['id'], (section, []))
            local.append(cell)
    for section, local in sections.values():
        check()
        unresolved.update(unresolved_raster_owners(engine, section, local))
    return unresolved


def _vascular_material(engine, world, owners, vascular, check):
    """Source-bound annuli and apertures at current physical sample points."""
    from scipy.spatial import cKDTree
    from . import surgical_vessel_lumen as lumen

    labels = engine.scene.labels.ravel()
    soft_ids = [region['id'] for region in engine.scene.regions if region['material'] == 'soft_tissue']
    compliant = (owners >= 0) & np.isin(labels[np.maximum(owners, 0)], soft_ids)
    if engine._protected_ids:
        compliant &= ~np.isin(owners, list(engine._protected_ids))
    eligible = np.flatnonzero((owners == -1) | vascular | compliant)
    bore = np.zeros(len(world), dtype=bool)
    wall = np.zeros(len(world), dtype='<u2')
    if not len(eligible):
        return bore, wall
    points = world[eligible]
    search = cKDTree(points)
    wall_depth = np.full(len(world), np.inf)
    removed = set(engine.state['removed'])
    for section in lumen._candidate_sections(engine, points.min(axis=0), points.max(axis=0)):
        check()
        retained = section.owners - removed
        if not retained:
            continue
        pieces = lumen._pieces(engine, section)
        if not pieces:
            continue
        opening = lumen._opening(engine, section)
        thickness = section.row['wallThicknessMm']
        low, high = lumen._physical_bounds(pieces, thickness)
        if opening is not None:
            a, b, radius = opening
            low = np.minimum(low, np.minimum(a, b)-radius)
            high = np.maximum(high, np.maximum(a, b)+radius)
        bound = float(np.linalg.norm(high-low))*.5 + 1e-8
        near = np.asarray(search.query_ball_point((low+high)*.5, bound), dtype=np.int64)
        local = near[np.all((points[near] >= low) & (points[near] <= high), axis=1)]
        if not len(local):
            continue
        positions = points[local]
        inner, annulus, _ = lumen._fields(positions, pieces, thickness, lumen._joint_pieces(engine, section), opening)
        opened = inner < 0
        if opening is not None:
            a, b, radius = opening
            opened |= lumen._round_cone(positions, a, b, np.float64(radius), np.float64(radius)) < 0
        output = eligible[local]
        bore[output[opened & compliant[output]]] = True
        take = (annulus <= 0) & (annulus < wall_depth[output])
        if take.any():
            stations = [(i, cell) for i, cell in enumerate(section.samples) if cell in retained]
            if stations:
                indices, cells = zip(*stations)
                geometry = lumen._positions(engine, section)[list(indices)]
                near_station = np.argmin(np.linalg.norm(positions[take, None, :] - geometry, axis=2), axis=1)
                sources = np.asarray(cells, dtype=np.int64)[near_station]
                wall[output[take]] = labels[sources]
            else:
                wall[output[take]] = labels[min(retained)]
            wall_depth[output[take]] = annulus[take]
    return bore, wall


def inspect(session, args, request):
    """Use an already admitted exact state. The request never seeks or authorizes a state."""
    from .desktop_bridge import _keys

    _keys(args, {'caseHash', 'sceneId', 'stateId', 'branchId', 'position', 'frameIndex', 'plane'})
    case, scene, state, branch = (args.get(k) for k in ('caseHash', 'sceneId', 'stateId', 'branchId'))
    position, frame = args.get('position'), args.get('frameIndex')
    if (any(type(v) is not str or not 1 <= len(v) <= 256 for v in (case, scene, state, branch)) or
            type(position) is not int or position < 0 or
            frame is not None and (type(frame) is not int or frame < 0)):
        raise ValueError('Material section requires an exact accepted case, branch and state')
    entry = session._get_case(case)
    key = (case, scene, state, branch, position, frame)
    engine = None
    if frame is not None:
        observed = getattr(session, 'surgical_material_frames', {}).get(key)
        if observed is not None and observed[0] is entry.artifacts:
            engine = observed[1]
    else:
        cached = getattr(session, 'surgical_sessions', {}).get(case)
        if (cached and len(cached) > 3 and cached[3] is entry.artifacts and
                cached[2]['branchId'] == branch and cached[2]['position'] == position and
                cached[1].scene.identity == scene and cached[1].state_id == state):
            engine = cached[1]
    if engine is None or 'hostRehearsalV1' not in engine.scene.properties:
        return {'status': 'unavailable'}
    plane = args.get('plane')
    engine.scene.require_cache_source()
    labels, coverage, unresolved = _sample_details(engine, plane, request.check)
    request.check()
    return {'status': 'ready', 'caseHash': case, 'sceneId': scene, 'stateId': state, 'branchId': branch,
            'position': position, 'frameIndex': frame, 'width': plane['width'], 'height': plane['height'],
            'plane': plane, 'regionIdsU16LE': base64.b64encode(labels.tobytes()).decode('ascii'),
            'vascularCoverage': coverage,
            **({'unresolvedVesselMaskBitsLE': base64.b64encode(unresolved).decode('ascii')} if unresolved else {})}


def remember_frame(session, key, artifacts, engine):
    # Playback may fetch one frame ahead of the one it publishes. Keep both
    # exact private engines; a request never replays an old frame to fill a cap.
    frames = getattr(session, 'surgical_material_frames', {})
    frames.pop(key, None)
    frames[key] = (artifacts, engine)
    session.surgical_material_frames = dict(list(frames.items())[-2:])
