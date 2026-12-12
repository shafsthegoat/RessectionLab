"""Source-bound continuous vessel sections with separately declared hydraulics."""
from __future__ import annotations

import copy
from bisect import bisect_left
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import math

import numpy as np
from scipy.spatial.transform import Rotation

from . import native_backend, reference_paths
from .geometry import segment_segment_distance
from .vessel_tubes import _round_cone

_STOCK_ROUND_CONE = _round_cone, _round_cone.__code__

PROPERTY = 'vesselLumenV1'
SCHEMA = 'resectionlab.vessel-lumen.v1'
WALL_THICKNESS_MM = .15  # Explicit illustrative wall thickness, with no patient calibration.
CUT_GAP_MM = .3          # Illustrative separation of the two new free rims.
CONTACT_TOLERANCE_MM = .02  # Numerical tolerance for resolving contact with the modeled annulus.
ASSUMED_VISCOSITY_PA_S = .0035  # Assumed constant dynamic viscosity in the pressure experiment.
BREACH_REVISION = 1
BREACH_RADIUS_MM = .08  # Assumed aperture; it is not a fitted blade wound or blood-flow measurement.
BREACH_HYDRAULIC_RADIUS_FRACTION = .32  # Explicit engineering resistance for the irregular breach.
BREACH_CLEARANCE_MM = .005  # Numerical inside/outside margin for the blade-crossing witness.
LOCAL_SUPPORT_REVISION = 'localWallSupportRevision'
LOCAL_END_REVISION = 'localizedEndClippingRevision'


@dataclass(frozen=True)
class Section:
    row: dict
    points: np.ndarray
    radii: np.ndarray
    owners: frozenset[int]
    samples: tuple
    cut_authority: bool
    unresolved: tuple[int, ...] = ()


@dataclass(frozen=True)
class _LocalEndClips:
    groups: tuple


def validate(scene):
    profile = scene.properties.get(PROPERTY)
    if profile is None:
        return
    if (not isinstance(profile, dict) or set(profile)-{LOCAL_SUPPORT_REVISION, LOCAL_END_REVISION}
            != {'schema', 'source', 'coverage', 'segments'}
            or profile['schema'] != SCHEMA or not scene.properties.get('tissuePhysicsV2')):
        raise ValueError('VESSEL_LUMEN_REQUIRES_EXPLICIT_PROFILE_AND_TISSUE_V2')
    revised = LOCAL_SUPPORT_REVISION in profile
    if revised and (type(profile[LOCAL_SUPPORT_REVISION]) is not int or profile[LOCAL_SUPPORT_REVISION] != 1):
        raise ValueError('VESSEL_LUMEN_UNKNOWN_LOCAL_SUPPORT_REVISION')
    scene._vessel_lumen_local_support = revised
    local_ends = LOCAL_END_REVISION in profile
    if local_ends and (not revised or type(profile[LOCAL_END_REVISION]) is not int or profile[LOCAL_END_REVISION] != 1):
        raise ValueError('VESSEL_LUMEN_LOCAL_END_CLIPPING_REQUIRES_LOCAL_WALL_SUPPORT_REVISION')
    scene._vessel_lumen_local_ends = local_ends
    source = profile['source']
    if (not isinstance(source, dict) or set(source) != {'assetSha256', 'centrelineSha256', 'calibreBasis', 'wallBasis'}
            or any(not isinstance(v, str) or not v.strip() for v in source.values())
            or any(len(source[k]) != 64 or any(c not in '0123456789abcdef' for c in source[k])
                   for k in ('assetSha256', 'centrelineSha256'))):
        raise ValueError('VESSEL_LUMEN_SOURCE_AND_ASSUMPTIONS_REQUIRED')
    if not isinstance(profile['segments'], list) or not 1 <= len(profile['segments']) <= 1024:
        raise ValueError('VESSEL_LUMEN_SOURCE_PATHS_REQUIRED')
    regions = {r['id'] for r in scene.regions if r['material'] == 'vessel'}
    graph = {r['id']: r for r in scene.properties.get('vascularGraphV1', {}).get('edges', [])}
    ids, paths, claimed, hydraulic = set(), set(), set(), set()
    sections = []
    for row in profile['segments']:
        if (not isinstance(row, dict) or set(row) != {'id', 'sourcePathIndex', 'pointsRasMm', 'lumenRadiiMm',
                'wallThicknessMm', 'wallOwnerCells', 'sourceCells', 'kind', 'flowEdgeId', 'hydraulicArcMm'}):
            raise ValueError('VESSEL_LUMEN_COMPLETE_SECTION_REQUIRED')
        key, path = row['id'], row['sourcePathIndex']
        if (not isinstance(key, str) or not key or key in ids or type(path) is not int or path < 0 or path in paths
                or row['kind'] not in ('unknown', 'artery', 'vein', 'sinus')):
            raise ValueError('VESSEL_LUMEN_DISTINCT_SOURCE_PATH_REQUIRED')
        ids.add(key)
        paths.add(path)
        points = np.asarray(row['pointsRasMm'], float)
        radii = np.asarray(row['lumenRadiiMm'], float)
        thickness = row['wallThicknessMm']
        if (points.ndim != 2 or points.shape[1:] != (3,) or not 2 <= len(points) <= 512
                or radii.shape != (len(points),) or not np.isfinite(points).all() or not np.isfinite(radii).all()
                or (radii <= 0).any() or (radii > 10).any()
                or (np.linalg.norm(np.diff(points, axis=0), axis=1) <= 1e-5).any()
                or type(thickness) not in (int, float) or not .01 <= thickness <= 1.):
            raise ValueError('VESSEL_LUMEN_FINITE_NONDEGENERATE_RAS_PATH_REQUIRED')
        grid_points = points @ scene.inverse[:3, :3].T+scene.inverse[:3, 3]
        if np.any((grid_points < -.5) | (grid_points >= np.asarray(scene.shape)-.5)):
            raise ValueError('VESSEL_LUMEN_PATH_OUTSIDE_WORKING_GRID')
        cells = row['wallOwnerCells']
        samples = row['sourceCells']
        if (not isinstance(cells, list) or not cells or len(cells) > 1600
                or any(type(c) is not int or not 0 <= c < scene.labels.size or scene.labels.flat[c] not in regions for c in cells)
                or len(set(cells)) != len(cells) or claimed.intersection(cells)
                or not isinstance(samples, list) or len(samples) != len(points)
                or any(c is not None and (type(c) is not int or c not in cells) for c in samples)):
            raise ValueError('VESSEL_LUMEN_EXCLUSIVE_WALL_OWNERS_REQUIRED')
        claimed.update(cells)
        edge = row['flowEdgeId']
        arc = row['hydraulicArcMm']
        if edge is not None:
            if (not isinstance(edge, str) or edge not in graph or edge in hydraulic
                    or not set(graph[edge]['sourceCells']) <= set(cells)
                    or not graph[edge]['sourceFace'] or not isinstance(arc, list) or len(arc) != 2
                    or any(type(x) not in (int, float) for x in arc)
                    or not 0. <= arc[0] < arc[1] <= _axial_stations(points)[-1]):
                raise ValueError('VESSEL_LUMEN_HYDRAULIC_EDGE_REQUIRES_ITS_OWN_WALL_BINDING')
            hydraulic.add(edge)
        elif arc is not None:
            raise ValueError('VESSEL_LUMEN_HYDRAULIC_ARC_REQUIRES_DECLARED_PRESSURE_EDGE')
        points.setflags(write=False)
        radii.setflags(write=False)
        indices = np.array(np.unravel_index(cells, scene.shape)).T
        sites = {tuple(p) for p in indices}
        adjacent = any(tuple(point+axis) in sites for point in indices for axis in np.eye(3, dtype=int))
        # A fitted span has material authority only where its source owner is
        # sampled directly or can extend across one working-grid spacing to an
        # adjacent fit sample. A long unbound terminal is only an estimate.
        span_lengths = np.linalg.norm(np.diff(points, axis=0), axis=1)
        spacing = float(scene.spacing.min())
        unresolved = tuple(i for i, (a, b) in enumerate(zip(samples, samples[1:]))
                           if a is None and b is None or (a is None or b is None) and span_lengths[i] > spacing) if revised else ()
        if arc is not None and unresolved:
            stations = _axial_stations(points)
            if any(stations[i] < arc[1] and stations[i+1] > arc[0] for i in unresolved):
                raise ValueError('VESSEL_LUMEN_PRESSURE_INTERVAL_REQUIRES_LOCAL_SUPPORT')
        sections.append(Section(row, points, radii, frozenset(cells), tuple(samples), adjacent, unresolved))
    coverage = profile['coverage']
    if (not isinstance(coverage, dict) or set(coverage) != {'sourcePaths', 'boundPaths', 'excludedPaths'}
            or any(type(v) is not int or v < 0 for v in coverage.values())
            or coverage['boundPaths'] != len(sections)
            or coverage['sourcePaths'] != coverage['boundPaths'] + coverage['excludedPaths']
            or max(paths) >= coverage['sourcePaths']):
        raise ValueError('VESSEL_LUMEN_EXPLICIT_COVERAGE_REQUIRED')
    scene._vessel_lumen_sections = tuple(sections)
    scene._vessel_lumen_owners = {cell: section for section in sections for cell in section.owners}
    extent = np.array([float(s.radii.max())+s.row['wallThicknessMm'] for s in sections])[:, None]
    scene._vessel_lumen_bounds = (np.array([s.points.min(axis=0) for s in sections])-extent,
                                  np.array([s.points.max(axis=0) for s in sections])+extent)
    endpoint_owners = {}
    for section in sections:
        for end in (0, -1):
            endpoint_owners.setdefault(tuple(section.points[end]), []).append((section, end))
    scene._vessel_lumen_junctions = {}
    scene._vessel_lumen_end_owners = {}
    for group in endpoint_owners.values():
        if len(group) < 2:
            continue
        anchors = [s.samples[end] for s, end in group if s.samples[end] is not None]
        for section, end in group:
            key = section.row['id']
            scene._vessel_lumen_junctions.setdefault(key, []).extend(other for other, _ in group if other is not section)
            if anchors:
                scene._vessel_lumen_end_owners[key, len(section.points)-1 if end == -1 else end] = min(anchors)


def enabled(engine):
    return PROPERTY in engine.scene.properties


def initialize(engine):
    if enabled(engine):
        engine.state.setdefault(PROPERTY, {'schema': SCHEMA, 'cuts': {}})


def wall_owners(engine):
    return engine.scene._vessel_lumen_owners


def _lost_wall_owners(engine, section):
    removed = engine.state['removed']
    if not removed or not engine.scene._vessel_lumen_local_support:
        return frozenset()
    return frozenset(cell for cell in section.owners
                     if (i := bisect_left(removed, cell)) < len(removed) and removed[i] == cell)


def _unsupported_spans(engine, section, lost=None):
    if lost is None:
        lost = _lost_wall_owners(engine, section)
    if not lost:
        return ()
    count = len(section.points)-1
    if len(lost) == len(section.owners):
        return tuple(range(count))
    spans = {k for i, owner in enumerate(section.samples) if owner in lost
             for k in (i-1, i) if 0 <= k < count}
    unsampled = sorted(lost.difference(section.samples))
    if unsampled:
        spans.update(_nearest_source_spans(engine, section, unsampled).tolist())
    return tuple(sorted(spans))


def _nearest_source_spans(engine, section, cells):
    spine = np.diff(section.points, axis=0)
    offsets = engine.scene.points(cells)[:, None, :]-section.points[:-1]
    fractions = np.clip(np.einsum('ijk,jk->ij', offsets, spine)/np.einsum('ij,ij->i', spine, spine), 0., 1.)
    return np.argmin(np.linalg.norm(offsets-fractions[..., None]*spine, axis=2), axis=1)


def _missing_spans(engine, section, lost=None):
    removed = _unsupported_spans(engine, section, lost)
    return tuple(sorted(set(section.unresolved).union(removed))) if section.unresolved and removed else section.unresolved or removed


def unresolved_raster_owners(engine, section, owners=None, *, lost=None, missing=None):
    """Retain actual vascular labels where the fitted wall has no authority."""
    if lost is None:
        lost = _lost_wall_owners(engine, section)
    if missing is None:
        missing = _missing_spans(engine, section, lost)
    if not missing:
        return frozenset()
    active = (section.owners if owners is None else section.owners.intersection(owners))-lost
    if not active or len(missing) == len(section.points)-1:
        return active
    active = sorted(active)
    return frozenset(c for c, i in zip(active, _nearest_source_spans(engine, section, active)) if i in missing)


def unsupported_flow_edges(engine):
    if not enabled(engine) or not engine.state['removed']:
        return frozenset()
    carried = wall_loss_active(engine)
    return frozenset(s.row['flowEdgeId'] for s in engine.scene._vessel_lumen_sections
                     if s.row['flowEdgeId'] is not None and _lost_wall_owners(engine, s)
                     and not (carried and _wall_loss_port(engine, s)))


# ---------------------------------------------------------------------------
# Wall-loss breach (opt-in ``vesselWallLossRevision: 1``)
#
# Without the declaration a lost wall owner (a wall cell removed by any law) takes the section's flow edge out
# of the graph (unsupported: no flow, no bleed). With it, the loss of owned wall material breaches the lumen at
# that station: one lateral orifice per path whose area is the removed wall area (lost owners x the smallest
# cell face area, an explicit raster proxy), radius capped at the local lumen radius. Inside the declared
# hydraulic arc it feeds the existing lateral port of the vascular graph (the same Poiseuille leak as the blade
# breach, over the declared wall thickness), the edge stays in the graph, and the existing bipolar law seals it
# at its rim. Outside the arc the flow stays UNKNOWN (no port; the edge stays unsupported, as before).
# The removal law decides what is lost: CUSA dwell at or below its sparing amplitude takes no wall dose, so it
# opens nothing here.
WALL_LOSS_REVISIONS = (1, 2)


def configure_wall_loss(engine, revision):
    if type(revision) is not int or revision not in WALL_LOSS_REVISIONS:
        raise ValueError('INVALID_VESSEL_WALL_LOSS_REVISION')
    if not enabled(engine) or 'vascularGraphV1' not in engine.scene.properties:
        raise ValueError('VESSEL_WALL_LOSS_REQUIRES_LUMEN_AND_VASCULAR_GRAPH')
    initialize(engine)
    state = engine.state[PROPERTY]
    previous = state.get('wallLossRevision')
    if previous == 1 and revision == 2:
        blocker = _wall_loss_upgrade_blocker(engine)
        if blocker is not None:
            raise ValueError(f'VESSEL_WALL_LOSS_UPGRADE_REQUIRES_UNAFFECTED_STATE: {blocker}')
    elif previous is not None:
        raise ValueError('VESSEL_WALL_LOSS_ALREADY_DECLARED')
    state['wallLossRevision'] = revision
    if previous is None:
        state['wallLossScannedRemoved'] = -1
    return {'kind': 'vessel_wall_loss_enabled', 'revision': revision,
            **({'previousRevision': previous} if previous is not None else {}),
            'orifice': 'removed owned wall area (lost owners x smallest face area), radius <= lumen radius',
            'hydraulics': 'lateral port inside the declared hydraulic arc; UNKNOWN outside it',
            'parameterSource': 'assumed-research'}


def wall_loss_active(engine):
    state = engine.state.get(PROPERTY)
    return state is not None and state.get('wallLossRevision') in WALL_LOSS_REVISIONS


def wall_loss_revision_2(engine):
    state = engine.state.get(PROPERTY)
    return state is not None and state.get('wallLossRevision') == 2


def _wall_loss_upgrade_blocker(engine):
    from . import surgical_vessel_bleeding as bleeding
    blocker = bleeding.wall_loss_upgrade_blocker(engine)
    if blocker is not None:
        return blocker
    breaches = engine.state[PROPERTY].get('lateralBreaches', {})
    for section in engine.scene._vessel_lumen_sections:
        if section.row['id'] in breaches and _removed_owners(engine, section):
            # A prior blade/rod breach would have merged. An existing wall-loss breach also
            # uses revised outlet and lip geometry, so it cannot be upgraded in place either.
            return 'an existing lateral breach has lost wall owners'
    return None


def _is_wall_loss_opening(engine, breach):
    return breach.get('mechanism') == 'wall-loss' or (wall_loss_revision_2(engine) and breach.get('wallLossMerged', False))


def _wall_loss_port(engine, section):
    breach = engine.state[PROPERTY].get('lateralBreaches', {}).get(section.row['id'])
    return breach is not None and breach.get('port', False) and _is_wall_loss_opening(engine, breach)


def _removed_owners(engine, section):
    """Owned wall cells removed by any law (whether or not the scene declares local wall support)."""
    removed = engine.state['removed']
    return frozenset(cell for cell in section.owners
                     if (i := bisect_left(removed, cell)) < len(removed) and removed[i] == cell)


def _wall_loss_geometry(engine, section, lost):
    """Station, rim offsets and orifice of the breach left by the lost owners (current frame)."""
    points = _positions(engine, section)
    spine = np.diff(points, axis=0)
    lengths = np.linalg.norm(spine, axis=1)
    from .surgical_effects import _current_points
    lost_points = _current_points(engine, sorted(lost))
    centroid = lost_points.mean(axis=0)
    shares = np.clip(np.einsum('ij,ij->i', centroid-points[:-1], spine)/np.maximum(lengths*lengths, 1e-12), 0., 1.)
    centres = points[:-1]+spine*shares[:, None]
    i = int(np.argmin(np.linalg.norm(centres-centroid, axis=1)))
    station = {'segmentIndex': i, 'fraction': float(shares[i])}
    centre, radius = _at(points, section.radii, station)
    tangent = spine[i]/lengths[i]
    normal = centroid-centre
    normal = normal-(normal @ tangent)*tangent
    if np.linalg.norm(normal) <= 1e-9:
        normal = np.cross(tangent, np.eye(3)[int(np.argmin(np.abs(tangent)))])
    normal /= np.linalg.norm(normal)
    thickness = float(section.row['wallThicknessMm'])
    spacing = np.sort(np.asarray(engine.scene.spacing, float))
    area = float(len(lost)*spacing[0]*spacing[1])
    opening = min(math.sqrt(area/math.pi), float(radius))
    rest = _axial_stations(section.points)
    nearest = min(lost, key=lambda c: float(np.linalg.norm(_current_points(engine, [c])[0]-centre)))
    return {'station': station, 'stationMm': float(rest[i]+shares[i]*(rest[i+1]-rest[i])),
            'tangentRasUnit': tangent.tolist(),
            'rimOffsetsMm': [(radius*normal).tolist(), ((radius+thickness)*normal).tolist()],
            'openingRadiusMm': opening, 'cell': int(nearest), 'mechanism': 'wall-loss',
            'lostCells': sorted(int(c) for c in lost), 'areaMm2': area}


def _wall_loss_leak(section, opening):
    effective = opening*BREACH_HYDRAULIC_RADIUS_FRACTION
    return math.pi*effective**4/(8.*ASSUMED_VISCOSITY_PA_S*float(section.row['wallThicknessMm']))


def scan_wall_loss(engine):
    """Open or widen wall-loss breaches for owned wall cells removed since the last scan; returns events."""
    if not wall_loss_active(engine):
        return []
    state = engine.state[PROPERTY]
    removed = engine.state['removed']
    if len(removed) == state['wallLossScannedRemoved']:
        return []
    state['wallLossScannedRemoved'] = len(removed)
    from . import surgical_vascular_graph as graph
    events = []
    revised = wall_loss_revision_2(engine)
    breaches = state.setdefault('lateralBreaches', {})
    for section in engine.scene._vessel_lumen_sections:
        name = section.row['id']
        if section.row['flowEdgeId'] is None or not section.cut_authority or name in state['cuts']:
            continue
        lost = _removed_owners(engine, section)
        if not lost:
            continue
        breach = breaches.get(name)
        if breach is not None:
            # One opening per path: lost owners widen the opening the path already has, a blade breach included
            # (merged into it: its station and rim stay, the lost wall joins it and the orifice grows).
            merged = breach.get('mechanism') != 'wall-loss'
            if (merged and not revised) or len(lost) == len(breach.get('lostCells', ())):
                continue
            grown = _wall_loss_geometry(engine, section, lost)
            breach.update(lostCells=grown['lostCells'], areaMm2=grown['areaMm2'],
                          openingRadiusMm=max(breach['openingRadiusMm'], grown['openingRadiusMm']))
            if merged or breach['port']:
                key = 'vascular:' + section.row['flowEdgeId'] + ':lateral'
                ports = graph.initialize(engine)['ports']
                if merged:
                    breach['wallLossMerged'] = True
                    breach['port'] = key in ports
                if breach['port']:
                    port = ports[key]
                    leak = float(_wall_loss_leak(section, breach['openingRadiusMm']))
                    port['conductanceMm3PerPaS'] = max(float(port['conductanceMm3PerPaS']), leak) if merged else leak
            event = {'kind': 'vessel_lumen_wall_loss_widened', 'segment': name, 'lostCells': len(lost)}
            if revised:
                event.update(openingRadiusMm=breach['openingRadiusMm'],
                             flowStatus='assumed-research' if breach['port'] else 'unknown')
                if merged:
                    event['mergedInto'] = 'blade'
            events.append(event)
            continue
        breach = _wall_loss_geometry(engine, section, lost)
        arc = section.row['hydraulicArcMm']
        margin = CUT_GAP_MM*.5+breach['openingRadiusMm']
        known = arc is not None and arc[0]+margin < breach['stationMm'] < arc[1]-margin
        breach['port'] = bool(known)
        breaches[name] = breach
        if known:
            upstream = axial_resistance(section.points, section.radii, arc[0], breach['stationMm'])
            downstream = axial_resistance(section.points, section.radii, breach['stationMm'], arc[1])
            graph.open_lateral_port(engine, section.row['flowEdgeId'], name, breach['cell'], upstream, downstream,
                                    float(_wall_loss_leak(section, breach['openingRadiusMm'])))
        events.append({'kind': 'vessel_lumen_wall_loss_breach', 'segment': name, 'sourceCell': breach['cell'],
                       'openingRadiusMm': breach['openingRadiusMm'],
                       'flowStatus': 'assumed-research' if known else 'unknown'})
    if events:
        state.setdefault('wallLossEvents', []).extend(events)
    return events


def _wall_loss_outlet(engine, section, breach, opening=None):
    """The open cell at the orifice: a lost owner's current cell or a face neighbour, nearest the outer rim."""
    from .surgical_brain_shift import current_cells
    from .surgical_effects import _neighbors
    from . import surgical_fluid_hydrostatic as hydrostatic
    if opening is None:
        opening = _opening(engine, section)
    if opening is None:
        return None
    _, outer, _ = opening
    lost = sorted(set(current_cells(engine, breach['lostCells']).tolist()))
    candidates = sorted(set(lost).union(n for c in lost for n in _neighbors(engine, c)))
    cells = np.asarray(candidates, np.int64)
    free = np.asarray(engine.occupancy()[cells]) == 0
    local_inlet = wall_loss_revision_2(engine) and hydrostatic.finite_boundary(engine.state)
    if hydrostatic.container_law(engine.state):
        from .surgical_fluid_container import container_lookup
        capacity = container_lookup(engine).capacities(cells)
        if local_inlet:
            # A removed wall is a local inlet into the known cavity. Any unknown space beyond it is a flood outlet.
            free = (capacity > 0) & (engine.scene.labels.flat[cells] != 0)
        else:
            free |= capacity > 0
    choices = cells[free]
    if not len(choices):
        return None
    points = engine.scene.points(choices)
    distance = np.linalg.norm(points - outer, axis=1)
    order = (np.lexsort((choices, distance, ~np.isin(choices, lost))) if local_inlet
             else np.lexsort((choices, distance)))
    return int(choices[order[0]])


def _positions(engine, section, *, motion=None):
    if motion is None:
        from .surgical_brain_shift import active_map
        motion = active_map(engine), engine.state.get('deformation', {})
    embedded = engine.state.get('embeddedVesselsV1')
    if embedded is not None and section.row['id'] in embedded['paths']:
        return _embedded_positions(engine, section, motion)
    shift, local = motion
    endpoints = engine.scene._vessel_lumen_end_owners
    key = section.row['id']
    samples = [endpoints.get((key, i), c) for i, c in enumerate(section.samples)]
    present = [(i, c) for i, c in enumerate(samples) if c is not None]
    if not present or shift is None and not local:
        return section.points
    indices, cells = zip(*present)
    displacements = shift.displacement_mm(cells) if shift is not None else np.zeros((len(cells), 3))
    displacements += np.asarray([local.get(str(c), (0., 0., 0.)) for c in cells])
    # Unbound samples inherit only the local displacement interpolation of this
    # same continuous fitted path, never a link to a nearby separate vessel.
    return section.points + np.column_stack([np.interp(np.arange(len(section.points)), indices, values)
                                               for values in displacements.T])


def _embedded_positions(engine, section, motion):
    """An embedded rod (embeddedVesselRevision 1) carries its own local motion inside its arc."""
    from .surgical_embedded_vessels import node_displacement_at
    shift, local = motion
    base = _legacy_positions(engine, section, shift, local)
    scenario = _legacy_positions(engine, section, shift, {})
    rod, inside = node_displacement_at(engine, section.row['id'], _axial_stations(section.points))
    return np.where(inside[:, None], scenario + rod, base)


def _legacy_positions(engine, section, shift, local):
    endpoints = engine.scene._vessel_lumen_end_owners
    key = section.row['id']
    samples = [endpoints.get((key, i), c) for i, c in enumerate(section.samples)]
    present = [(i, c) for i, c in enumerate(samples) if c is not None]
    if not present or shift is None and not local:
        return section.points
    indices, cells = zip(*present)
    displacements = shift.displacement_mm(cells) if shift is not None else np.zeros((len(cells), 3))
    displacements += np.asarray([local.get(str(c), (0., 0., 0.)) for c in cells])
    return section.points + np.column_stack([np.interp(np.arange(len(section.points)), indices, values)
                                               for values in displacements.T])


def _at(points, radii, station):
    i, t = station['segmentIndex'], station['fraction']
    return (1.-t)*points[i]+t*points[i+1], (1.-t)*radii[i]+t*radii[i+1]


def _pieces(engine, section, *, missing=None):
    points, radii = _positions(engine, section), section.radii
    cut = engine.state[PROPERTY]['cuts'].get(section.row['id'])
    if missing is None:
        missing = _missing_spans(engine, section)
    if engine.scene._vessel_lumen_local_ends and (missing or cut is not None):
        return _supported_pieces(points, radii, cut, missing, wall_thickness=section.row['wallThicknessMm'])
    if missing:
        return _supported_pieces(points, radii, cut, missing)
    if cut is None:
        return ((points, radii, None),)
    before, after = cut['before'], cut['after']
    left, lr = _at(points, radii, before)
    right, rr = _at(points, radii, after)
    direction = right-left
    length = np.linalg.norm(direction)
    if length <= 1e-7:
        raise ValueError('VESSEL_LUMEN_CUT_RIMS_COINCIDE')
    normal = direction/length
    i, j = before['segmentIndex'], after['segmentIndex']
    return ((np.vstack([points[:i+1], left]), np.r_[radii[:i+1], lr], (left, normal)),
            (np.vstack([right, points[j+1:]]), np.r_[rr, radii[j+1:]], (right, -normal)))


def _supported_pieces(points, radii, cut, missing, *, wall_thickness=None):
    """Keep only continuous supported runs and clip both exposed boundaries."""
    stops = (-1, *missing, len(points)-1)
    ends = [(float(a+1), float(b)) for a, b in zip(stops, stops[1:]) if a+1 < b]
    if not ends:
        return ()
    cut_before = cut['before']['segmentIndex']+cut['before']['fraction'] if cut else None
    cut_after = cut['after']['segmentIndex']+cut['after']['fraction'] if cut else None
    if cut is not None:
        left, _ = _at(points, radii, cut['before'])
        right, _ = _at(points, radii, cut['after'])
        axis = right-left
        length = np.linalg.norm(axis)
        if wall_thickness is not None and length <= 1.e-7:
            raise ValueError('VESSEL_LUMEN_CUT_RIMS_COINCIDE')
        cut_normal = axis/length
        ends = [(a, min(b, cut_before)) for a, b in ends if a < cut_before] + [
                (max(a, cut_after), b) for a, b in ends if b > cut_after]
    result = []
    for start, end in ends:
        first = int(start)
        last = min(len(points)-2, math.ceil(end)-1)
        lo, lr = _at(points, radii, {'segmentIndex': first, 'fraction': start-first})
        hi, hr = _at(points, radii, {'segmentIndex': last, 'fraction': end-last})
        start_clip, end_clip = None, None
        if start > 0.:
            d = points[first]-points[first+1]
            start_clip = (lo, -cut_normal if start == cut_after else d/np.linalg.norm(d))
        if end < len(points)-1:
            d = points[last+1]-points[last]
            end_clip = (hi, cut_normal if end == cut_before else d/np.linalg.norm(d))
        run, radii_mm = np.vstack([lo, points[first+1:last+1], hi]), np.r_[lr, radii[first+1:last+1], hr]
        if wall_thickness is None:
            clipping = tuple(clip for clip in (start_clip, end_clip) if clip is not None)
        else:
            clipping = _local_end_clips(run, radii_mm, wall_thickness, start_clip, end_clip)
        result.append((run, radii_mm, clipping))
    return tuple(result)


def _local_end_span_count(stations, outer_radii):
    # A terminal plane applies to consecutive fitted cones within the arc
    # reach of its mouth. The sum of their outer radii bounds the collar in
    # which the swept caps can overlap. Once the run leaves the collar, a
    # later folded-back arm must keep its own material and bore.
    reach = outer_radii[0] + np.maximum(outer_radii[:-1], outer_radii[1:])
    outside = np.flatnonzero(stations[:-1] > reach + 1.e-9)
    return int(outside[0]) if len(outside) else len(stations)-1


def _local_end_clips(run, radii, thickness, start_clip, end_clip):
    count = len(run)-1
    stations = _axial_stations(run)
    outer = radii + thickness
    start_stop = _local_end_span_count(stations, outer) if start_clip is not None else 0
    end_start = count - _local_end_span_count(stations[-1]-stations[::-1], outer[::-1]) if end_clip is not None else count
    boundaries = sorted({0, start_stop, end_start, count})
    groups = []
    for lo, hi in zip(boundaries, boundaries[1:]):
        clips = tuple(clip for clip, applies in ((start_clip, lo < start_stop), (end_clip, lo >= end_start)) if applies)
        groups.append((run[lo:hi+1], radii[lo:hi+1], clips or None))
    return groups[0][2] if len(groups) == 1 else _LocalEndClips(tuple(groups))


def _clipping(points, plane):
    if plane is None:
        return -math.inf
    if isinstance(plane[0], np.ndarray):
        return (points-plane[0]) @ plane[1]
    return np.maximum.reduce([(points-origin) @ normal for origin, normal in plane])


_STOCK_CLIPPING = _clipping, _clipping.__code__


def _unscoped_fields_reference(points, pieces, thickness, junction_pieces=(), opening=None):
    inner = np.full(len(points), math.inf)
    wall = inner.copy()
    outer = inner.copy()
    for polyline, radii, plane in pieces:
        p = points[:, None, :]
        radial_inner = np.min(_round_cone(p, polyline[:-1], polyline[1:], radii[:-1], radii[1:]), axis=1)
        outer_radii = radii+thickness
        radial_outer = np.min(_round_cone(p, polyline[:-1], polyline[1:], outer_radii[:-1], outer_radii[1:]), axis=1)
        clipping = _clipping(points, plane)
        inner = np.minimum(inner, np.maximum(radial_inner, clipping))
        outer = np.minimum(outer, np.maximum(radial_outer, clipping))
        wall = np.minimum(wall, np.maximum(np.maximum(radial_outer, -radial_inner), clipping))
    # Fitted paths sharing an exact source node may share the inner geometry
    # around that node. Their pressures remain independent unless declared.
    for polyline, radii, plane in junction_pieces:
        signed = np.min(_round_cone(points[:, None, :], polyline[:-1], polyline[1:], radii[:-1], radii[1:]), axis=1)
        signed = np.maximum(signed, _clipping(points, plane))
        wall = np.maximum(wall, -signed)
    if opening is not None:
        wall = np.maximum(wall, -_channel_distance(points, opening))
    return inner, wall, outer


def _native_fields(points, pieces, thickness, junction_pieces, opening):
    if (type(points) is not np.ndarray or points.dtype != np.float64 or points.ndim != 2
            or points.shape[1] != 3 or not len(points)
            or type(pieces) not in (tuple, list) or not pieces or type(junction_pieces) not in (tuple, list)
            or type(thickness) not in (int, float) or not 0. < thickness <= 1.
            or not np.max(np.abs(points)) <= 1e6):
        return None
    sections = (*pieces, *junction_pieces)
    if opening is not None:
        a, b, radius = opening
        sections += ((np.asarray([a, b]), np.asarray([radius, radius]), None),)
    if len(sections) > native_backend.MAX_BATCH_ITEMS:
        return None
    lengths = [len(polyline) - 1 for polyline, _, _ in sections]
    if min(lengths) < 1 or len(points) * sum(lengths) > native_backend.MAX_PRIMITIVES:
        return None
    segments = []
    spans = []
    clips = np.empty((len(sections), len(points)))
    offset = 0
    for index, ((polyline, radii, plane), count) in enumerate(zip(sections, lengths)):
        if (type(polyline) is not np.ndarray or type(radii) is not np.ndarray
                or polyline.dtype != np.float64 or radii.dtype != np.float64
                or polyline.shape != (count + 1, 3) or radii.shape != (count + 1,)
                or not np.max(np.abs(polyline)) <= 1e6 or not 0. < radii.min() <= radii.max() <= 10.):
            return None
        segments.append(np.column_stack((polyline[:-1], polyline[1:], radii[:-1], radii[1:])))
        spans.append((offset, count))
        clips[index] = _clipping(points, plane)
        offset += count
    if np.any(np.isnan(clips) | np.isposinf(clips)):
        return None
    packed = segments[0] if len(segments) == 1 else np.concatenate(segments)
    return native_backend.lumen_annulus_fields(np.ascontiguousarray(points), packed,
        np.asarray(spans, dtype=np.int64), clips, len(pieces), thickness)


def _unscoped_fields(points, pieces, thickness, junction_pieces=(), opening=None):
    if (native_backend.lumen_annulus_available() and
            _round_cone is _STOCK_ROUND_CONE[0] and _round_cone.__code__ is _STOCK_ROUND_CONE[1] and
            _clipping is _STOCK_CLIPPING[0] and _clipping.__code__ is _STOCK_CLIPPING[1] and
            (opening is None or (_channel_distance is _STOCK_CHANNEL_DISTANCE[0] and
                                 _channel_distance.__code__ is _STOCK_CHANNEL_DISTANCE[1]))):
        values = _native_fields(points, pieces, thickness, junction_pieces, opening)
        if values is not None:
            return tuple(values.T)
    return _unscoped_fields_reference(points, pieces, thickness, junction_pieces, opening)


def _with_local_ends(fields, points, pieces, thickness, junction_pieces, opening):
    def groups(piece):
        return piece[2].groups if isinstance(piece[2], _LocalEndClips) else (piece,)

    if not any(isinstance(piece[2], _LocalEndClips) for piece in (*pieces, *junction_pieces)):
        return fields(points, pieces, thickness, junction_pieces, opening)
    inner = np.full(len(points), math.inf)
    wall = inner.copy()
    outer = inner.copy()
    for piece in pieces:
        run = groups(piece)
        inside, annulus, outside = fields(points, run, thickness)
        inner = np.minimum(inner, inside)
        outer = np.minimum(outer, outside)
        # The collar and the interior are one retained run. The inside of
        # either removes artificial wall at their shared transition only.
        if len(run) > 1:
            annulus = np.maximum(annulus, -inside)
        wall = np.minimum(wall, annulus)
    if junction_pieces:
        neighbors = tuple(group for piece in junction_pieces for group in groups(piece))
        neighbor_inside, _, _ = fields(points, neighbors, thickness)
        wall = np.maximum(wall, -neighbor_inside)
    if opening is not None:
        wall = np.maximum(wall, -_channel_distance(points, opening))
    return inner, wall, outer


def _fields_reference(points, pieces, thickness, junction_pieces=(), opening=None):
    return _with_local_ends(_unscoped_fields_reference, points, pieces, thickness, junction_pieces, opening)


def _fields(points, pieces, thickness, junction_pieces=(), opening=None):
    """Signed lumen and annulus membership of the shared continuous geometry."""
    return _with_local_ends(_unscoped_fields, points, pieces, thickness, junction_pieces, opening)


def _channel_distance(points, opening):
    a, b, radius = opening
    return _round_cone(points, a, b, np.float64(radius), np.float64(radius))


_STOCK_CHANNEL_DISTANCE = _channel_distance, _channel_distance.__code__


def _distance(point, pieces, thickness, junction_pieces=(), opening=None):
    return tuple(float(values[0]) for values in _fields(np.asarray(point)[None, :], pieces, thickness, junction_pieces, opening)[:2])


def point_classification(engine, segment_id, point):
    section = next(r for r in engine.scene._vessel_lumen_sections if r.row['id'] == segment_id)
    junction = _joint_pieces(engine, section)
    inner, wall = _distance(point, _pieces(engine, section), section.row['wallThicknessMm'], junction, _opening(engine, section))
    return 'lumen' if inner < 0 else 'wall' if wall <= 0 else 'exterior'


def _capsule(a, b, radius, distance, *, inside):
    """Return bore containment or the local 1-Lipschitz wall contact witness."""
    pending = [(np.asarray(a), np.asarray(b))]
    while pending:
        a, b = pending.pop()
        midpoint = (a+b)*.5
        span = np.linalg.norm(b-a)*.5
        value = distance(midpoint)
        if inside:
            if value+radius+span < 0:
                continue
            if value+radius >= 0 or span <= CONTACT_TOLERANCE_MM:
                return False
        else:
            if value-radius > span:
                continue
            if value <= radius or span <= CONTACT_TOLERANCE_MM:
                return midpoint
        pending.extend(((a, midpoint), (midpoint, b)))
    return True if inside else None


def _candidate_sections(engine, start, end, extra=0.):
    # Test broad bounds independently of the old integer vessel-stamp position.
    # Tight present-day bounds are checked after the source shift and local
    # displacement have been applied to the candidate centreline.
    minimum, maximum = engine.scene._vessel_lumen_bounds
    shift = engine.state.get('brainShiftV1', {})
    padding = float(shift.get('peakSagMm', 0.)) if shift.get('level') else 0.
    if engine.state.get('deformation'):
        padding += engine.scene.properties['tissuePhysicsV2']['brain']['maxDisplacementMm']
    padding += extra
    active = np.all((minimum-padding <= end) & (maximum+padding >= start), axis=1)
    for index in np.flatnonzero(active):
        yield engine.scene._vessel_lumen_sections[int(index)]


def _joint_pieces(engine, section):
    neighbors = engine.scene._vessel_lumen_junctions.get(section.row['id'], ())
    return tuple(piece for neighbor in neighbors for piece in _pieces(engine, neighbor))


def _physical_bounds(pieces, thickness):
    points = np.vstack([path for path, _, _ in pieces])
    reach = max(float(radii.max()) for _, radii, _ in pieces)+thickness
    return points.min(axis=0)-reach, points.max(axis=0)+reach


def points_in_lumen(engine, world_points, owners):
    """Subvoxel section mask at display samples; clear only eligible soft tissue."""
    answer = np.zeros(len(world_points), dtype=bool)
    if not enabled(engine) or not len(answer):
        return answer
    owners = np.asarray(owners, dtype=int)
    soft = {key for key, row in engine.by_label.items() if row['material'] == 'soft_tissue'}
    eligible = (owners >= 0) & np.isin(engine.scene.labels.ravel()[np.maximum(owners, 0)], list(soft))
    if engine._protected_ids:
        eligible &= ~np.isin(owners, list(engine._protected_ids))
    if not eligible.any():
        return answer
    ids = np.flatnonzero(eligible)
    points = np.asarray(world_points)[ids]
    for section in _candidate_sections(engine, points.min(axis=0), points.max(axis=0)):
        pieces = _pieces(engine, section)
        if not pieces:
            continue
        thickness = section.row['wallThicknessMm']
        low, high = _physical_bounds(pieces, thickness)
        opening = _opening(engine, section)
        if opening is not None:
            a, b, radius = opening
            low = np.minimum(low, np.minimum(a, b)-radius)
            high = np.maximum(high, np.maximum(a, b)+radius)
        selected = np.flatnonzero(np.all((points >= low) & (points <= high), axis=1))
        if len(selected):
            inner, _, _ = _fields(points[selected], pieces, thickness)
            if opening is not None:
                inner = np.minimum(inner, _channel_distance(points[selected], opening))
            answer[ids[selected[inner < 0]]] = True
    return answer


_unchanged_sections = ContextVar('surgical_vessel_lumen_unchanged_sections', default=None)


@contextmanager
def unchanged_state(engine):
    """Reuse each section's current wall geometry across contact queries on an unchanged state.

    A caller that only queries (for example a contact search that bisects one
    tool path) may wrap its queries in this scope. Each section's lost owners,
    missing spans, pieces, bounds, junction pieces and opening are functions
    of the engine state alone, so within the scope they are derived once per
    section and shared; nothing derived from them is modified in place.
    Engine-speed batch 3a; ``RESECTIONLAB_REFERENCE_PATHS=cusa-contacts``
    derives them at every query.
    """
    if reference_paths.use_reference('cusa-contacts'):
        yield
        return
    token = _unchanged_sections.set((engine, {}))
    try:
        yield
    finally:
        _unchanged_sections.reset(token)


def _section_geometry(engine, section, memo):
    key = section.row['id']
    if memo is not None and key in memo:
        return memo[key]
    lost = _lost_wall_owners(engine, section)
    missing = _missing_spans(engine, section, lost)
    pieces = _pieces(engine, section, missing=missing)
    value = [lost, missing, pieces, None, None, None]
    if memo is not None:
        memo[key] = value
    return value


def refine_contacts(engine, a, b, radius, contacts):
    """Keep unbound host solids and replace broad vessel owners with their annuli."""
    scope = _unchanged_sections.get()
    memo = scope[1] if scope is not None and scope[0] is engine else None
    owner = wall_owners(engine)
    low, high = np.minimum(a, b), np.maximum(a, b)
    candidates = {section.row['id']: section for section in _candidate_sections(engine, low, high, radius)}
    candidates.update({owner[c].row['id']: owner[c] for c in contacts if c in owner})
    if not candidates:
        return contacts
    result = {c for c in contacts if c not in owner}
    original = set(contacts)
    protected = engine._protected_ids
    revised = engine.scene._vessel_lumen_local_support
    for section in candidates.values():
        geometry = _section_geometry(engine, section, memo)
        lost, missing, pieces = geometry[:3]
        if missing:
            result.update(unresolved_raster_owners(engine, section, original, lost=lost, missing=missing))
        if not pieces:
            continue
        thickness = section.row['wallThicknessMm']
        if geometry[3] is None:
            geometry[3] = _physical_bounds(pieces, thickness)
        minimum, maximum = geometry[3]
        if np.any(minimum-radius > high) or np.any(maximum+radius < low):
            continue
        if geometry[4] is None:
            geometry[4] = _joint_pieces(engine, section), _opening(engine, section)
        junction, opening = geometry[4]
        def distance(p):
            return _distance(p, pieces, thickness, junction, opening)[1]

        if revised:
            reached = _local_contact_owners(engine, section, lost, a, b, radius, distance,
                                            geometry if memo is not None else None)
            wall_contact = bool(reached)
        else:
            wall_contact = _capsule(a, b, radius, distance, inside=False) is not None
            reached = _legacy_contact_owners(engine, section, original, (np.asarray(a)+b)*.5) if wall_contact else ()
        if wall_contact:
            result.update(reached)
        elif _capsule(a, b, radius, lambda p: min(_distance(p, pieces, thickness)[0],
                    float(_channel_distance(p, opening)) if opening is not None else math.inf), inside=True):
            # In the qualified lumen only, the available subvoxel region of a
            # provisionally shared soft-tissue cell belongs to the open bore.
            # Other tissue, protected structures and rigid wall stay solid.
            result.difference_update(c for c in result.copy() if c not in protected and
                                     engine.by_label[int(engine.scene.labels.flat[c])]['material'] == 'soft_tissue')
    return sorted(result)


def _local_contact_owners(engine, section, lost, a, b, radius, distance, geometry=None):
    """Look for wall inside each source owner's local portion of the capsule.

    Inside ``unchanged_state`` the section's memo entry (``geometry``) also
    keeps the support owners and their current points, a function of the
    state alone, so they are derived once per section instead of per capsule.
    """
    from .surgical_effects import _current_points
    if geometry is not None and geometry[5] is not None:
        support, current = geometry[5]
    else:
        support = sorted(section.owners-lost)
        current = _current_points(engine, support, owner_subset=True)
        if geometry is not None:
            current.flags.writeable = False
            geometry[5] = support, current
    limit = float(np.linalg.norm(engine.scene.spacing))*.5+radius+CONTACT_TOLERANCE_MM
    a, b = np.asarray(a), np.asarray(b)
    offsets = current-a
    length = np.linalg.norm(b-a)
    if length <= 1e-12:
        local = [c for c, offset in zip(support, offsets) if np.linalg.norm(offset) <= limit]
        return local if local and _capsule(a, b, radius, distance, inside=False) is not None else []
    direction = (b-a)/length
    centres = offsets @ direction
    normal = offsets-centres[:, None]*direction
    available = limit**2-np.einsum('ij,ij->i', normal, normal)
    widths = np.sqrt(np.maximum(0., available))
    start, end = np.maximum(0., centres-widths), np.minimum(length, centres+widths)
    candidates = np.flatnonzero((available >= 0.) & (start <= end))
    return [support[i] for i in candidates if _capsule(a+start[i]*direction, a+end[i]*direction,
                                                     radius, distance, inside=False) is not None]


def _legacy_contact_owners(engine, section, original, midpoint):
    reached = original.intersection(section.owners)
    if not reached:
        support = sorted(section.owners-set(engine.state['removed']))
        if support:
            spine = _positions(engine, section)
            closest = int(np.argmin(np.linalg.norm(spine-midpoint, axis=1)))
            anchor = section.samples[closest]
            reached = {anchor if anchor in support else
                       support[int(np.argmin(np.linalg.norm(engine.scene.points(support)-section.points[closest], axis=1)))]}
    return reached


def _axial_stations(points):
    return np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]


def axial_resistance(points, radii, start, end):
    """Integral of r^-4 along the explicitly modeled tapered lumen interval."""
    stations = _axial_stations(points)
    x = np.r_[start, stations[(stations > start) & (stations < end)], end]
    r = np.interp(x, stations, radii)
    integrals = np.diff(x)*(r[:-1]**2+r[:-1]*r[1:]+r[1:]**2)/(3*r[:-1]**3*r[1:]**3)
    return (8*ASSUMED_VISCOSITY_PA_S/math.pi)*float(integrals.sum())


def _station(points, distance):
    times = _axial_stations(points)
    lengths = np.diff(times)
    i = min(len(lengths)-1, max(0, int(np.searchsorted(times, distance, side='right')-1)))
    return {'segmentIndex': i, 'fraction': float((np.clip(distance, 0., times[-1])-times[i])/lengths[i])}


def _capsule_contains(point, capsule):
    a, b, radius, _ = capsule
    delta = b-a
    squared = float(delta @ delta)
    share = np.clip(float((point-a) @ delta)/squared, 0., 1.) if squared else 0.
    return np.linalg.norm(point-a-share*delta) <= radius


def cut_at(engine, section, point, normal, working):
    """Keep local accepted cut stations tied to the declared source path rather than to free space."""
    ledger = engine.state[PROPERTY]['cuts']
    key = section.row['id']
    if key in ledger:
        return False
    points = _positions(engine, section)
    span = np.diff(points, axis=0)
    lengths = np.linalg.norm(span, axis=1)
    sided = (points-np.asarray(point)) @ normal
    crossing = ((sided[:-1] <= 0) & (sided[1:] > 0)) | ((sided[1:] <= 0) & (sided[:-1] > 0))
    if not crossing.any():
        return False
    fractions = np.divide(-sided[:-1], sided[1:]-sided[:-1], out=np.zeros_like(lengths), where=crossing)
    crossings = points[:-1]+span*fractions[:, None]
    reached = [i for i in np.flatnonzero(crossing) if i not in section.unresolved
               and any(_capsule_contains(crossings[i], c) for c in working)]
    if not reached:
        return False
    i = min(reached, key=lambda j: float(np.linalg.norm(crossings[j]-point)))
    distance = float(lengths[:i].sum()+fractions[i]*lengths[i])
    half_gap = min(CUT_GAP_MM*.5, distance*.5, (lengths.sum()-distance)*.5)
    if half_gap <= 1e-6:
        return False
    rest = _axial_stations(section.points)
    station = float(rest[i]+fractions[i]*(rest[i+1]-rest[i]))
    ledger[key] = {'before': _station(points, distance-half_gap), 'after': _station(points, distance+half_gap),
                   'stationMm': station, 'cutRasMm': crossings[i].tolist()}
    return True


def cut_from_faces(engine, edges, point, normal, working):
    """An accepted blade face through two owned wall sites can sever this source path."""
    owners = wall_owners(engine)
    cut_sections = []
    for a, b in edges:
        section = owners.get(a)
        if (section is not None and section.cut_authority and owners.get(b) is section
                and not _lost_wall_owners(engine, section)
                and cut_at(engine, section, point, normal, working)):
            cut_sections.append((section, (a, b)))
    return cut_sections


def _scissors_motion(engine, action):
    hand = action.get('slot')
    if hand not in ('left', 'right'):
        return False
    slot = engine.state['slots'][hand]
    operation = action.get('operation')
    return (bool(action.get('path', 'pose' in action)) and slot['instrument'] == 'micro_scissors' and
            (operation == 'apply' or operation == 'move' and slot['active']))


def revise_new_action(engine, action):
    if isinstance(action, dict) and 'vesselLumenBreachRevision' not in action and _scissors_motion(engine, action):
        return {**action, 'vesselLumenBreachRevision': BREACH_REVISION}
    return action


def validate_breach_action(engine, action):
    if (type(action['vesselLumenBreachRevision']) is not int or action['vesselLumenBreachRevision'] != BREACH_REVISION
            or not enabled(engine) or not _scissors_motion(engine, action)):
        raise ValueError('VESSEL_LUMEN_BREACH_REQUIRES_REVISED_ACTIVE_MOVING_SCISSORS')


def _crossing(outside, inside, signed):
    """Deterministically locate a signed field boundary on the checked blade line."""
    for _ in range(20):
        midpoint = (outside+inside)*.5
        if signed(midpoint) > 0.:
            outside = midpoint
        else:
            inside = midpoint
    return (outside+inside)*.5


def _opening(engine, section, current=None):
    name = section.row['id']
    state = engine.state[PROPERTY]
    breach = state.get('lateralBreaches', {}).get(name)
    if breach is None or name in state['cuts'] and lateral_kerf_side(engine, name) is None:
        return None
    lost = _lost_wall_owners(engine, section)
    if (lost and not _is_wall_loss_opening(engine, breach)
            and (breach['cell'] in lost or breach['station']['segmentIndex'] in _unsupported_spans(engine, section, lost))):
        return None
    if current is None:
        current = _positions(engine, section)
    station = breach['station']
    centre, _ = _at(current, section.radii, station)
    span = station['segmentIndex']
    direction = current[span+1]-current[span]
    size = np.linalg.norm(direction)
    if size <= 1e-7:
        raise ValueError('VESSEL_LUMEN_BREACH_FRAME_DEGENERATE')
    direction /= size
    old = np.asarray(breach['tangentRasUnit'])
    vector = np.cross(old, direction)
    sine = np.linalg.norm(vector)
    cosine = np.clip(old @ direction, -1., 1.)
    if sine > 1e-12:
        orientation = Rotation.from_rotvec(vector/sine * math.atan2(sine, cosine))
    elif cosine < 0.:
        reference = np.eye(3)[int(np.argmin(np.abs(old)))]
        normal = np.cross(old, reference)
        orientation = Rotation.from_rotvec(normal/np.linalg.norm(normal)*math.pi)
    else:
        orientation = Rotation.identity()
    inside, outside = centre+orientation.apply(breach['rimOffsetsMm'])
    return inside, outside, breach['openingRadiusMm']


def _crossing_blade(engine, section, working, p, q, slot):
    """Witness a moving cutting edge that enters the side without reaching the axis."""
    points = _positions(engine, section)
    pieces = _pieces(engine, section)
    thickness = section.row['wallThicknessMm']
    travel = p-slot['position']
    prior_orientation = Rotation.from_quat(slot['quaternion'])*Rotation.from_quat(q).inv()
    if any(segment_segment_distance(a, b, u, v) <= radius+BREACH_CLEARANCE_MM
           for a, b, radius, _ in working for u, v in zip(points, points[1:])):
        return None

    def boundaries(p):
        return tuple(v[0] for v in _fields(np.asarray(p)[None, :], pieces, thickness))

    for a, b, _, _ in working:
        a, b = np.asarray(a), np.asarray(b)
        ia, _, oa = boundaries(a)
        ib, _, ob = boundaries(b)
        if oa > BREACH_CLEARANCE_MM and ib < -BREACH_CLEARANCE_MM:
            exterior, interior = a, b
        elif ob > BREACH_CLEARANCE_MM and ia < -BREACH_CLEARANCE_MM:
            exterior, interior = b, a
        else:
            continue
        if travel @ (interior-exterior) <= 1e-8:
            continue  # Withdrawal and motion parallel to the wall are not wall entry.
        previous = np.asarray(slot['position'])+prior_orientation.apply(interior-p)
        if boundaries(previous)[0] < 0.:
            continue  # The prior accepted tip was already in this lumen.
        inner = _crossing(exterior, interior, lambda p: boundaries(p)[0])
        outer = _crossing(exterior, inner, lambda p: boundaries(p)[2])
        if not .01 <= np.linalg.norm(outer-inner) <= min(.5, 4.*thickness):
            continue  # Exclude a long oblique transition or a different disconnected surface.
        spine = np.diff(points, axis=0)
        lengths = np.linalg.norm(spine, axis=1)
        shares = np.clip(np.einsum('ij,ij->i', inner-points[:-1], spine)/(lengths*lengths), 0., 1.)
        centres = points[:-1]+spine*shares[:, None]
        i = int(np.argmin(np.linalg.norm(centres-inner, axis=1)))
        if i in section.unresolved:
            continue
        station = {'segmentIndex': i, 'fraction': float(shares[i])}
        centre, radius = _at(points, section.radii, station)
        # An axial-reaching approach belongs to the existing transection law.
        # Check its local direction before the next integration sample can
        # mistake the early approach to a complete cut for a separate breach.
        advance = travel/np.linalg.norm(travel)*2.*(radius+thickness)
        if any(segment_segment_distance(tip, tip+advance, points[i], points[i+1]) <= reach+BREACH_CLEARANCE_MM
               for a, b, reach, _ in working for tip in (a, b)):
            continue
        moved = _axial_stations(points)
        depth = moved[i]+shares[i]*lengths[i]
        if min(depth, moved[-1]-depth) <= radius+thickness:
            continue  # The rounded unresolved terminal is not a lateral wall.
        rest = _axial_stations(section.points)
        return {'station': station, 'stationMm': float(rest[i]+shares[i]*(rest[i+1]-rest[i])),
                'tangentRasUnit': (spine[i]/lengths[i]).tolist(), 'rimOffsetsMm': (np.array([inner, outer])-centre).tolist(),
                'openingRadiusMm': min(BREACH_RADIUS_MM, .2*float(radius))}
    return None


def breach_from_contact(engine, key, p, q, working, cells):
    """At most one source-bound side opening per path from an opted-in checked blade."""
    if engine.__dict__.get('_lumen_breach_hand') != key:
        return []
    slot = engine.state['slots'][key]
    p = np.asarray(p)
    travel = p-slot['position']
    if np.linalg.norm(travel) <= 1e-8:
        return []
    from .surgical_effects import _current_points
    from . import surgical_vascular_graph as graph

    state = engine.state[PROPERTY]
    owner = wall_owners(engine)
    candidates = {owner[c].row['id']: owner[c] for c in cells if c in owner}
    events = []
    for name, section in sorted(candidates.items()):
        if (not section.cut_authority or name in state['cuts'] or name in state.get('lateralBreaches', {})
                or _lost_wall_owners(engine, section)):
            continue
        breach = _crossing_blade(engine, section, working, p, q, slot)
        if breach is None:
            continue
        anchors = sorted(set(cells).intersection(section.owners))
        current = _positions(engine, section)
        centre, _ = _at(current, section.radii, breach['station'])
        distances = np.linalg.norm(_current_points(engine, anchors)-centre, axis=1)
        breach['cell'] = anchors[int(np.argmin(distances))]
        if breach['cell'] in engine._protected_ids:
            from .surgical_injury import protected
            protected(engine, 'PROTECTED_STRUCTURE: lateral vessel wall injury', [breach['cell']], key)
        state.setdefault('lateralBreaches', {})[name] = breach
        inside, outside, radius = _opening(engine, section, current)
        arc = section.row['hydraulicArcMm']
        station = breach['stationMm']
        margin = CUT_GAP_MM*.5+radius
        known = arc is not None and arc[0]+margin < station < arc[1]-margin
        if known:
            upstream = axial_resistance(section.points, section.radii, arc[0], station)
            downstream = axial_resistance(section.points, section.radii, station, arc[1])
            effective_radius = radius*BREACH_HYDRAULIC_RADIUS_FRACTION
            leak = math.pi*effective_radius**4 / (8.*ASSUMED_VISCOSITY_PA_S*np.linalg.norm(outside-inside))
            graph.open_lateral_port(engine, section.row['flowEdgeId'], name, breach['cell'],
                                    upstream, downstream, float(leak))
        events.append({'kind': 'vessel_lumen_lateral_breach', 'segment': name, 'sourceCell': breach['cell'],
                       'flowStatus': 'assumed-research' if known else 'unknown'})
    return events


SEAL_ATTEMPT_MM = 2.  # Controls only whether an UNKNOWN seal attempt is reported.


def lateral_electrode_contacts(engine, capsules, *, unknown=None):
    """Return contacted lateral ports and optionally report nearby attempts without a modeled seal."""
    openings = engine.state[PROPERTY].get('lateralBreaches', {})
    working = [capsule for capsule in capsules if capsule[3] == 'working']
    if not working:
        return set()
    revised = wall_loss_revision_2(engine)
    ports = engine.state.get('vascularGraphV1', {}).get('ports', {}) if revised else {}
    touched = set()
    for section in engine.scene._vessel_lumen_sections:
        segment = section.row['id']
        breach = openings.get(segment)
        if breach is None:
            continue
        opening = _opening(engine, section)
        if opening is None:
            continue
        inner, outer, radius = opening
        if not revised:
            if any(segment_segment_distance(a, b, inner, outer) <= reach+radius for a, b, reach, _ in working):
                touched.add(segment)
            continue
        gap = min(segment_segment_distance(a, b, inner, outer) - (reach + radius)
                  for a, b, reach, _ in working)
        if breach.get('lostCells'):
            gap = min(gap, _lost_wall_lip(engine, breach['lostCells'], working))
        if gap <= 0.:
            touched.add(segment)
        if unknown is not None and gap <= SEAL_ATTEMPT_MM:
            port_key = 'vascular:%s:lateral' % section.row['flowEdgeId']
            if port_key in ports and (gap <= 0. or ports[port_key]['sealFraction'] >= 1.):
                continue
            reason = ('electrodes do not reach the opening lip at this pose' if gap > 0.
                      else 'the opening has no modeled hydraulic port')
            unknown.append({'kind': 'haemostasis_unknown', 'status': 'UNKNOWN', 'lumenSegment': segment,
                            'gapMm': max(0., float(gap)), 'reason': reason})
    return touched


def _lost_wall_lip(engine, lost, working):
    """Distance beyond electrode reach of the hole left by the lost owners."""
    from .surgical_effects import _current_points
    points = _current_points(engine, lost)
    half = .5 * float(np.min(engine.scene.spacing))
    return min(segment_segment_distance(a, b, x, x) - reach - half
               for a, b, reach, _ in working for x in points)


def hydraulic_ports(engine, section, face):
    """A geometric cut outside the local pressure interval cannot open its RC edge."""
    arc = section.row['hydraulicArcMm']
    cut = engine.state[PROPERTY]['cuts'][section.row['id']]
    middle = cut['stationMm']
    if arc is None or not arc[0]+1e-6 < middle < arc[1]-1e-6:
        return None
    points = _positions(engine, section)
    upstream, radius = _at(points, section.radii, cut['before'])
    downstream, radius = _at(points, section.radii, cut['after'])
    axis = downstream-upstream
    cells = sorted(face, key=lambda cell: float((engine.scene.points([cell])[0]-upstream) @ axis))
    return [{'cell': cell, 'outletRasMm': point.tolist(), 'lumenSegment': section.row['id'], 'lumenSide': side,
             'conductanceMm3PerPaS': 1./axial_resistance(section.points, section.radii, *interval)}
            for side, (cell, point, interval) in enumerate(zip(cells, (upstream, downstream),
                                                            ((arc[0], middle), (middle, arc[1]))))]


def lateral_kerf_side(engine, segment):
    """The side opening stays on its stump, or is absorbed into the physical kerf."""
    section = next(r for r in engine.scene._vessel_lumen_sections if r.row['id'] == segment)
    state = engine.state[PROPERTY]
    cut = state['cuts'][segment]
    breach = state['lateralBreaches'][segment]
    chainage = _axial_stations(section.points)
    bounds = [_at(chainage, chainage, cut[end])[0] for end in ('before', 'after')]
    if breach['stationMm']+breach['openingRadiusMm'] < bounds[0]:
        return 0
    if breach['stationMm']-breach['openingRadiusMm'] > bounds[1]:
        return 1
    return None


def outlet_cell(engine, source):
    """The new gap, where both modeled outlet rims open to ordinary field fluid."""
    segment = source['lumenSegment']
    section = next(s for s in engine.scene._vessel_lumen_sections if s.row['id'] == segment)
    if source.get('lumenLateral') and wall_loss_active(engine):
        breach = engine.state[PROPERTY].get('lateralBreaches', {}).get(segment)
        if breach is not None and _is_wall_loss_opening(engine, breach):
            # Wall-loss breach: blood leaves through the removed wall into the open space there.
            return _wall_loss_outlet(engine, section, breach)
    if _lost_wall_owners(engine, section):
        return None
    points = _positions(engine, section)
    cut = engine.state[PROPERTY]['cuts'].get(segment)
    lateral = source.get('lumenLateral') and (cut is None or lateral_kerf_side(engine, segment) is not None)
    if lateral:
        _, midpoint, _ = _opening(engine, section, points)
    else:
        a, _ = _at(points, section.radii, cut['before'])
        b, _ = _at(points, section.radii, cut['after'])
        midpoint = (a+b)*.5
    index = np.rint(engine.scene.inverse[:3, :3] @ midpoint+engine.scene.inverse[:3, 3]).astype(int)
    shape = np.asarray(engine.scene.shape)
    if np.any(index < 0) or np.any(index >= shape):
        return None
    candidates = np.vstack([index, index+np.eye(3, dtype=int), index-np.eye(3, dtype=int)])
    candidates = candidates[np.all((candidates >= 0) & (candidates < shape), axis=1)]
    cells = np.ravel_multi_index(candidates.T, engine.scene.shape)
    free = engine.occupancy()[cells] == 0
    from . import surgical_fluid_hydrostatic as hydrostatic
    if hydrostatic.FIELD in engine.state and hydrostatic.container_law(engine.state):
        # Fluid law revision 4: the open space of a partly carved cell is an outlet too.
        from .surgical_fluid_container import container_lookup
        free |= container_lookup(engine).capacities(cells) > 0
    points = engine.scene.points(cells)
    inner, wall, outer = _fields(points, _pieces(engine, section), section.row['wallThicknessMm'],
                                 opening=_opening(engine, section))
    eligible = np.flatnonzero(free & (inner >= 0.) & (wall > 0.))
    if lateral:
        eligible = eligible[outer[eligible] > 0.]
    if not len(eligible):
        return None
    nearest = eligible[np.argmin(np.linalg.norm(points[eligible]-midpoint, axis=1))]
    return int(cells[nearest])


def view(engine):
    from . import surgical_vascular_graph as graph
    from .surgical_brain_shift import active_map
    state = engine.state[PROPERTY]
    hydraulic = graph.consequence_evidence(engine)['segments'] if graph.enabled(engine) else {}
    # The entire projection reads this accepted motion. Keep interpolation
    # per section, and resolve the scenario map only once.
    shift = active_map(engine)
    local = engine.state.get('deformation', {})
    motion = shift, local
    moving = shift is not None or bool(local)
    revised = wall_loss_revision_2(engine)
    rows = []
    for section in engine.scene._vessel_lumen_sections:
        row = section.row
        lost = _lost_wall_owners(engine, section)
        missing = _unsupported_spans(engine, section, lost)
        unresolved = len(section.unresolved) == len(section.points)-1
        edge = hydraulic.get(row['flowEdgeId'])
        cut = state['cuts'].get(row['id'])
        arc = row['hydraulicArcMm']
        cut_flow = ('assumed-research' if not lost and edge is not None and any('lumenSide' in w for w in edge['wounds'])
                    else 'unknown') if cut else None
        current = _positions(engine, section, motion=motion) if moving else section.points
        ports = edge['wounds'] if edge is not None else []
        shape = _opening(engine, section, current)
        side = state.get('lateralBreaches', {}).get(row['id']) if shape is not None else None
        wall_loss = revised and side is not None and bool(side.get('lostCells'))
        outlet_cell = _wall_loss_outlet(engine, section, side, shape) if wall_loss else None
        outlet_ras = engine.scene.points([outlet_cell])[0].tolist() if outlet_cell is not None else None
        for port in ports:
            if port.get('lumenLateral') and shape is not None:
                if wall_loss:
                    if outlet_cell is not None:
                        port['outletCell'] = outlet_cell
                        port['outletRasMm'] = outlet_ras
                else:
                    port['outletRasMm'] = shape[1].tolist()
            elif cut and 'lumenSide' in port:
                station = cut['before' if port['lumenSide'] == 0 else 'after']
                port['outletRasMm'] = _at(current, section.radii, station)[0].tolist()
        opening = None
        if shape is not None:
            inside, outside, radius = shape
            side_port = next((port for port in ports if port.get('lumenLateral')), None)
            flow_known = side_port is not None and (wall_loss or not lost)
            opening = {'id': 'lateral:'+row['id'], 'station': dict(side['station']), 'innerRasMm': inside.tolist(),
                       'outerRasMm': outside.tolist(), 'openingRadiusMm': radius,
                       'sourceCell': side['cell'],
                       'flowStatus': 'assumed-research' if flow_known else 'unknown',
                       'sealFraction': side_port['sealFraction'] if flow_known else None}
            if wall_loss:
                opening.update(mechanism='wall-loss', lostCells=list(side['lostCells']),
                               wallLossMerged=bool(side.get('wallLossMerged')), outletCell=outlet_cell,
                               outletRasMm=outlet_ras, outletStatus='open' if outlet_cell is not None else 'UNKNOWN',
                               modeledFlowMm3PerSecond=side_port['modeledFlowMm3PerSecond'] if flow_known else None)
        continuity = 'severed' if cut else 'intact-modeled-lumen'
        if lost:
            continuity = ('source-wall-support-removed' if len(lost) == len(section.owners)
                          else 'source-wall-support-incomplete')
        elif unresolved:
            continuity = 'source-wall-support-unresolved'
        rows.append({**{k: row[k] for k in ('id', 'sourcePathIndex', 'wallThicknessMm', 'kind')},
                     'sourceCells': [None if c in lost else c for c in row['sourceCells']],
                     'lumenRadiiMm': list(row['lumenRadiiMm']),
                     'pointsRasMm': current.tolist(), 'cut': copy.deepcopy(cut),
                     'continuity': continuity,
                     **({'unsupportedSpans': list(missing), 'remainingWallOwnerCount': len(section.owners)-len(lost)} if lost else {}),
                     **({'unresolvedSourceSpans': list(section.unresolved)} if section.unresolved else {}),
                     'junctionStatus': ('shared-source-endpoint; hydraulic connection unknown'
                                        if engine.scene._vessel_lumen_junctions.get(row['id']) else 'unresolved-terminals'),
                     'cutAuthority': ('unresolved-after-wall-loss' if lost else 'unresolved-source-coverage' if unresolved
                                      else 'owned-adjacent-wall-faces' if section.cut_authority else 'contact-only'),
                     'flowStatus': 'assumed-research' if edge is not None and not lost else 'unknown',
                     'hydraulicArcMm': list(arc) if arc is not None else None, 'cutFlowStatus': cut_flow,
                     'signedFlowMm3PerSecond': edge['signedFlowMm3PerSecond'] if edge is not None and not lost else None,
                     **({'proximalSignedFlowMm3PerSecond': edge['proximalSignedFlowMm3PerSecond']}
                        if edge is not None and not lost and 'proximalSignedFlowMm3PerSecond' in edge else {}),
                     'openPorts': ports, **({'lateralBreach': opening} if opening is not None else {})})
    profile = engine.scene.properties[PROPERTY]
    coverage = {**profile['coverage'], 'cutAuthorizedPaths': sum(row['cutAuthority']=='owned-adjacent-wall-faces' for row in rows),
                'hydraulicPaths': sum(row['flowStatus'] == 'assumed-research' for row in rows)}
    return {'schema': SCHEMA, 'source': dict(profile['source']), 'sourceCentrelineSha256': profile['source']['centrelineSha256'],
            **({LOCAL_SUPPORT_REVISION: 1} if engine.scene._vessel_lumen_local_support else {}),
            **({LOCAL_END_REVISION: 1} if engine.scene._vessel_lumen_local_ends else {}),
            **({'wallLossRevision': state['wallLossRevision']} if revised else {}),
            'coverage': coverage, 'segments': rows,
            'wallRuptureScope': 'Source-bound bore transection and a checked, moving micro-scissors sidewall entry.'}
