"""Opt-in source-bound RC network; numerical research, not patient perfusion.

P=V/C uses pressure-supporting storage with ZERO unstressed volume, relative to
an explicitly zero field pressure. Signed edge/boundary fluxes permit reversal.
An intact occluded edge has no wound; cutting disconnects it and opens two ports.
Geometry binds actions/outlets, never estimates lumen, conductance or territory.
"""
from __future__ import annotations

import copy
import math
import sys
from contextlib import contextmanager
from contextvars import ContextVar
import numpy as np
from scipy.integrate import solve_ivp

PROPERTY = 'vascularGraphV1'
SCHEMA = 'resectionlab.vascular-graph.v1'
MODEL_VERSION = 'vascular-graph-v1'
KINDS = ('artery', 'vein', 'sinus', 'uncertain', 'assumed-link')
_VERIFIED_TRANSITION_SOURCE = ContextVar('vascular_transition_source', default=None)


def enabled(engine):
    return PROPERTY in engine.scene.properties


@contextmanager
def _checked_transition_source(engine, check):
    """Share source verification only inside one private transition candidate."""
    if check is not None:
        bridge = sys.modules.get(__package__ + '.desktop_bridge')
        stock = getattr(bridge, '_stock_request_cancellation', None)
        if stock is None or not stock(check):
            token = _VERIFIED_TRANSITION_SOURCE.set(None)
            try:
                yield
            finally:
                _VERIFIED_TRANSITION_SOURCE.reset(token)
            return
    scene = engine.scene
    scene.require_cache_source()
    token = _VERIFIED_TRANSITION_SOURCE.set((engine, scene))
    try:
        yield
    finally:
        _VERIFIED_TRANSITION_SOURCE.reset(token)
        if engine.scene is not scene:
            raise ValueError('Source scene changed; construct a newly versioned scene before cached replay')
        scene.require_cache_source()


def _number(value, name, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or positive and value == 0:
        raise ValueError('INVALID_VASCULAR_GRAPH_NUMBER:' + name)
    return float(value)


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('VASCULAR_GRAPH_EXPLICIT_SOURCE_REQUIRED')


def _rows(rows, required, maximum):
    if not isinstance(rows, list) or len(rows) > maximum:
        raise ValueError('VASCULAR_GRAPH_SIZE_OR_ROWS')
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != required:
            raise ValueError('COMPLETE_EXPLICIT_VASCULAR_GRAPH_ROW_REQUIRED')
        _text(row['id']); _text(row['source'])
        if row['id'] in result: raise ValueError('DUPLICATE_VASCULAR_GRAPH_ID')
        result[row['id']] = row
    return result


def validate(scene):
    p = scene.properties.get(PROPERTY)
    if p is None: return
    required = {'schema', 'provenance', 'coverage', 'fieldPressurePa', 'nodes', 'edges', 'boundaries', 'regions',
                'compressionForceN', 'coagulationDose', 'clotRatePerSecond'}
    if not isinstance(p, dict) or set(p) != required or p['schema'] != SCHEMA or 'tissuePhysicsV2' not in scene.properties:
        raise ValueError('COMPLETE_EXPLICIT_VASCULAR_GRAPH_V1_REQUIRED')
    if scene.properties.get('bleedingSources'):
        raise ValueError('VASCULAR_GRAPH_CANNOT_SHARE_DECLARED_BLEEDING_SOURCES')
    if p['fieldPressurePa'] != 0 or type(p['fieldPressurePa']) not in (int, float):
        raise ValueError('VASCULAR_GRAPH_REQUIRES_ZERO_GAUGE_FIELD_PRESSURE')
    if not isinstance(p['provenance'], dict) or set(p['provenance']) != {'kind', 'description'} or p['provenance']['kind'] != 'assumed-research':
        raise ValueError('VASCULAR_GRAPH_RESEARCH_PROVENANCE_REQUIRED')
    _text(p['provenance']['description'])
    coverage = p['coverage']
    if (not isinstance(coverage, dict) or set(coverage) != {'sourceCaseId', 'status', 'missing'}
            or coverage['status'] not in ('generated-control', 'partial-acquired')
            or not isinstance(coverage['missing'], list) or not coverage['missing']):
        raise ValueError('VASCULAR_GRAPH_PARTIAL_COVERAGE_REQUIRED')
    _text(coverage['sourceCaseId'])
    for item in coverage['missing']: _text(item)
    for key in ('compressionForceN', 'coagulationDose', 'clotRatePerSecond'):
        _number(p[key], key, positive=key != 'clotRatePerSecond')
    nodes = _rows(p['nodes'], {'id', 'complianceMm3PerPa', 'initialStorageMm3', 'source'}, 64)
    if not nodes: raise ValueError('VASCULAR_GRAPH_NODES_REQUIRED')
    rates = {name: 0. for name in nodes}
    for name, node in nodes.items():
        _number(node['complianceMm3PerPa'], 'compliance', True)
        _number(node['initialStorageMm3'], 'initialStorage')
        if not math.isfinite(node['initialStorageMm3']/node['complianceMm3PerPa']):
            raise ValueError('VASCULAR_GRAPH_PRESSURE_OUTSIDE_NUMERICAL_DOMAIN')
    if not math.isfinite(sum(n['initialStorageMm3'] for n in nodes.values())):
        raise ValueError('VASCULAR_GRAPH_STORAGE_OUTSIDE_NUMERICAL_DOMAIN')
    edges = _rows(p['edges'], {'id', 'from', 'to', 'kind', 'conductanceMm3PerPaS', 'sourceCells',
                              'sourceFace', 'woundConductanceMm3PerPaS', 'source'}, 128)
    claimed_faces = set(); labels = scene.labels.ravel()
    vessel_ids = {r['id'] for r in scene.regions if r['material'] == 'vessel'}
    for edge in edges.values():
        bed = ('gliomaMaterialsV1' in scene.properties and edge['kind'] == 'microvascular-bed'
               and edge['sourceFace'] == scene.properties['gliomaMaterialsV1'].get('biopsyNeckFace'))
        if edge['from'] not in nodes or edge['to'] not in nodes or edge['from'] == edge['to'] or (edge['kind'] not in KINDS and not bed):
            raise ValueError('INVALID_VASCULAR_GRAPH_EDGE')
        g = _number(edge['conductanceMm3PerPaS'], 'conductance')
        cells = edge['sourceCells']; face = edge['sourceFace']; leaks = edge['woundConductanceMm3PerPaS']
        if (not isinstance(cells, list) or len(cells) > 256
                or any(type(c) is not int or not 0 <= c < labels.size or (not bed and labels[c] not in vessel_ids) for c in cells)
                or len(set(cells)) != len(cells) or not isinstance(face, list)
                or not isinstance(leaks, list) or len(leaks) != 2):
            raise ValueError('INVALID_VASCULAR_GRAPH_SOURCE_BINDING')
        for leak in leaks: _number(leak, 'woundConductance')
        if edge['kind'] == 'assumed-link':
            if cells or face or any(leaks): raise ValueError('ABSTRACT_VASCULAR_LINK_HAS_NO_ACQUIRED_GEOMETRY')
        else:
            if not isinstance(face, list) or len(face) != 2 or any(type(c) is not int or c not in cells for c in face):
                raise ValueError('VASCULAR_GRAPH_ORIENTED_SOURCE_FACE_REQUIRED')
            a, b = (np.array(np.unravel_index(c, scene.shape)) for c in face)
            key = tuple(sorted(face))
            if np.abs(a-b).sum() != 1 or key in claimed_faces:
                raise ValueError('VASCULAR_GRAPH_DISTINCT_NEIGHBOR_FACE_REQUIRED')
            claimed_faces.add(key)
        for name, leak in zip((edge['from'], edge['to']), leaks): rates[name] += g + leak
    if scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel'):
        from .surgical_glioma_materials import validate_vessel_chains
        validate_vessel_chains(scene)
    boundaries = _rows(p['boundaries'], {'id', 'node', 'pressurePa', 'conductanceMm3PerPaS', 'source'}, 64)
    for b in boundaries.values():
        if b['node'] not in nodes: raise ValueError('INVALID_VASCULAR_GRAPH_BOUNDARY_NODE')
        _number(b['pressurePa'], 'nonnegativeGaugeBoundary')
        rates[b['node']] += _number(b['conductanceMm3PerPaS'], 'boundaryConductance')
        if not math.isfinite(b['pressurePa']*b['conductanceMm3PerPaS']):
            raise ValueError('VASCULAR_GRAPH_BOUNDARY_OUTSIDE_NUMERICAL_DOMAIN')
    if max(rates[n] / nodes[n]['complianceMm3PerPa'] for n in nodes) > 1e4 or p['clotRatePerSecond'] > 1e4:
        raise ValueError('VASCULAR_GRAPH_RATE_OUTSIDE_NUMERICAL_DOMAIN')
    regions = _rows(p['regions'], {'id', 'supply', 'drainage', 'storageNodes', 'referenceSupplyMm3PerSecond',
                                  'referenceDrainageMm3PerSecond', 'source'}, 32)
    for r in regions.values():
        for key in ('supply', 'drainage'):
            interface = r[key]
            if not isinstance(interface, list) or not interface or len(interface) > 128:
                raise ValueError('VASCULAR_GRAPH_EXPLICIT_REGION_INTERFACE_REQUIRED')
            seen = set()
            for item in interface:
                if (not isinstance(item, dict) or set(item) != {'edge', 'direction'} or item['edge'] not in edges
                        or type(item['direction']) is not int or item['direction'] not in (-1, 1) or item['edge'] in seen):
                    raise ValueError('INVALID_VASCULAR_GRAPH_REGION_INTERFACE')
                seen.add(item['edge'])
        storage = r['storageNodes']
        if (not isinstance(storage, list) or not storage or any(not isinstance(n,str) or n not in nodes for n in storage)
                or len(set(storage)) != len(storage)):
            raise ValueError('VASCULAR_GRAPH_EXPLICIT_REGION_STORAGE_REQUIRED')
        for key in ('referenceSupplyMm3PerSecond', 'referenceDrainageMm3PerSecond'): _number(r[key], key, True)


def initialize(engine):
    if not enabled(engine): return None
    owned = _VERIFIED_TRANSITION_SOURCE.get()
    if owned is None or owned[0] is not engine or owned[1] is not engine.scene:
        engine.scene.require_cache_source()
    if PROPERTY in engine.state: return engine.state[PROPERTY]
    validate(engine.scene); p = engine.scene.properties[PROPERTY]
    state = {'storageMm3': {n['id']: float(n['initialStorageMm3']) for n in p['nodes']},
        'edges': {e['id']: {'cutFace': None, 'compressionFraction': 0., 'occlusionFraction': 0., 'coagulationDose': 0.} for e in p['edges']},
        'ports': {}, 'boundaryInMm3': 0., 'boundaryOutMm3': 0., 'generatedMm3': 0.,
        'roundoffCorrectionMm3': 0., 'elapsedSeconds': 0., 'interval': 0, 'pending': None,
        'unmappedContactCells': [], 'edgeFlowMm3PerSecond': {}, 'regions': {r['id']: {
            'supplyDeficitMm3': 0., 'drainageDeficitMm3': 0., 'supplyDeficitSeconds': 0., 'drainageDeficitSeconds': 0.} for r in p['regions']}}
    engine.state[PROPERTY] = state
    return state


def _idle(state):
    if state['pending'] is not None: raise ValueError('VASCULAR_GRAPH_MATCHING_FIELD_TICK_REQUIRED')


def contact(engine, cells, dt, force_n, temperature=None):
    """Encounter coverage only; no invented forcedamage or thermal injury law."""
    s = initialize(engine); _idle(s)
    p = engine.scene.properties[PROPERTY]
    bound = {c for e in p['edges'] for c in e['sourceCells']}
    labels = engine.scene.labels.ravel()
    reached = {int(c) for c in cells if engine.by_label[int(labels[c])]['material'] == 'vessel'}
    s['unmappedContactCells'] = sorted(set(s['unmappedContactCells']) | (reached - bound))
    if engine.scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel') and dt > 0:
        for edge in p['edges']:
            mapped = reached.intersection(edge['sourceCells'])
            if mapped:
                row = s['edges'][edge['id']]
                row['contactedSourceCells'] = sorted(set(row.get('contactedSourceCells', ())) | mapped)


def damage(engine, faces, dt=0., kind='transection', *, lumen_ports=None):
    _number(dt, 'damageDuration')
    if kind != 'transection': raise ValueError('VASCULAR_GRAPH_UNQUALIFIED_DAMAGE_KIND')
    s = initialize(engine); _idle(s); p = engine.scene.properties[PROPERTY]
    bindings = {tuple(sorted(e['sourceFace'])): (e, e['sourceFace']) for e in p['edges'] if e['sourceFace']}
    materials = engine.scene.properties.get('gliomaMaterialsV1', {})
    if materials.get('vesselMotionModel'):
        from .surgical_glioma_materials import oriented_source_cells
        for edge in p['edges']:
            if edge['kind'] in materials['axialStiffnessN']:
                cells = oriented_source_cells(edge)
                for face in zip(cells, cells[1:]):
                    bindings[tuple(sorted(face))] = (edge, face)
    changes = []
    for face in sorted({tuple(sorted(map(int, pair))) for pair in faces}):
        if face not in bindings: raise ValueError('VASCULAR_GRAPH_UNMAPPED_CUT: refine source graph; missing connectivity is unknown')
        edge, oriented = bindings[face]
        opened = s['edges'][edge['id']]['cutFace']
        if opened is None:
            changes.append((edge, oriented))
        elif tuple(opened) != tuple(oriented):
            raise ValueError('VASCULAR_GRAPH_ONE_WOUND_FACE_PER_EDGE')
    # Validate the whole set before mutation. One oriented face per lumped edge.
    if len({edge['id'] for edge, _ in changes}) != len(changes):
        raise ValueError('VASCULAR_GRAPH_ONE_WOUND_FACE_PER_EDGE')
    if lumen_ports is not None:
        if len(changes) != 1 or len(lumen_ports) != 2:
            raise ValueError('VASCULAR_GRAPH_REQUIRES_TWO_PORTS_FOR_ACCEPTED_LUMEN_CUT')
        edge, _ = changes[0]
        segment = next((r for r in engine.scene.properties.get('vesselLumenV1', {}).get('segments', [])
                        if r['flowEdgeId'] == edge['id']), None)
        if (segment is None or segment['id'] not in engine.state['vesselLumenV1']['cuts']
                or any(port['lumenSegment'] != segment['id'] or port['lumenSide'] != i
                       or port['cell'] not in segment['wallOwnerCells'] for i, port in enumerate(lumen_ports))):
            raise ValueError('VASCULAR_GRAPH_UNBOUND_LUMEN_PORTS')
    identifiers = {'vascular:' + e['id'] + ':' + str(side) for e, _ in changes for side in (0, 1)}
    if identifiers.intersection(source['id'] for source in engine.state['sources']):
        raise ValueError('VASCULAR_GRAPH_SOURCE_ID_COLLISION')
    bleeding = 'vesselBleedingV1' in engine.scene.properties
    explicit_lumens = {row['flowEdgeId'] for row in engine.scene.properties.get('vesselLumenV1', {}).get('segments', [])}
    for e, face in changes:
        s['edges'][e['id']]['cutFace'] = list(face)
        for side, (node, cell, leak) in enumerate(zip((e['from'], e['to']), face, e['woundConductanceMm3PerPaS'])):
            physical = {} if lumen_ports is None else lumen_ports[side]
            cell = physical.get('cell', cell)
            leak = physical.get('conductanceMm3PerPaS', leak)
            identifier = 'vascular:' + e['id'] + ':' + str(side)
            s['ports'][identifier] = {'edge': e['id'], 'node': node, 'cell': cell, 'conductanceMm3PerPaS': float(leak),
                'sealFraction': 0., 'compressionFraction': 0., 'coagulationDose': 0.,
                'openedAtSeconds': s['elapsedSeconds'], 'generatedMm3': 0., **physical}
            if bleeding and e['id'] not in explicit_lumens:
                from .surgical_vessel_bleeding import segment_of
                if segment_of(engine.scene, [cell])[0] >= 0:
                    # vesselBleedingV1 bleeds this segment; the port must not emit twice.
                    s['ports'][identifier].update(conductanceMm3PerPaS=0., supersededBy='vesselBleedingV1')
            engine.state['sources'].append({'id': identifier, 'kind': 'modeled-vessel-wound', 'modelVersion': MODEL_VERSION,
                'cell': cell, 'rateMm3PerSecond': 0., 'emittedMm3': 0., 'reservoirMm3': 0.,
                'bleedingActive': True, 'patent': False, 'exposure': 0.,
                **({'lumenSegment': physical['lumenSegment'], 'lumenSide': side} if physical else {})})
        lateral = s['ports'].get('vascular:' + e['id'] + ':lateral')
        if lateral is not None and lumen_ports is not None:
            from .surgical_vessel_lumen import lateral_kerf_side
            side = lateral_kerf_side(engine, lateral['lumenSegment'])
            lateral['stumpSide'] = side
            if side is not None:
                lateral['node'] = (e['from'], e['to'])[side]


def open_lateral_port(engine, edge_id, segment, cell, upstream, downstream, leak):
    """A single outward aperture on an anatomically checked source lumen."""
    s = initialize(engine); _idle(s)
    edge = next(e for e in engine.scene.properties[PROPERTY]['edges'] if e['id'] == edge_id)
    binding = next(r for r in engine.scene.properties['vesselLumenV1']['segments'] if r['id'] == segment)
    geometry = engine.state['vesselLumenV1']['lateralBreaches'][segment]
    identifier = 'vascular:' + edge_id + ':lateral'
    if (binding['flowEdgeId'] != edge_id or geometry['cell'] != cell or cell not in binding['wallOwnerCells']
            or s['edges'][edge_id]['cutFace'] is not None
            or identifier in s['ports'] or any(src['id'] == identifier for src in engine.state['sources'])):
        raise ValueError('VASCULAR_GRAPH_UNBOUND_LATERAL_PORT')
    upstream, downstream, leak = (_number(v, 'lateralConductance', positive=True) for v in (upstream, downstream, leak))
    physical = {'lumenSegment': segment, 'lumenLateral': True}
    s['ports'][identifier] = {'edge': edge_id, 'node': edge['from'], 'cell': cell, 'conductanceMm3PerPaS': leak,
        'endResistancePaSPerMm3': [upstream, downstream], 'sealFraction': 0., 'compressionFraction': 0.,
        'coagulationDose': 0., 'openedAtSeconds': s['elapsedSeconds'], 'generatedMm3': 0., **physical}
    engine.state['sources'].append({'id': identifier, 'kind': 'modeled-vessel-wound', 'modelVersion': MODEL_VERSION,
        'cell': cell, 'rateMm3PerSecond': 0., 'emittedMm3': 0., 'reservoirMm3': 0., 'bleedingActive': True,
        'patent': False, 'exposure': 0., **physical})


def coagulate(engine, cells, power, dt, *, lateral=()):
    s = initialize(engine); _idle(s); p = engine.scene.properties[PROPERTY]
    dose = _number(power, 'power') * _number(dt, 'duration'); cells = set(cells)
    side_edges = {row['edge'] for row in s['ports'].values() if row.get('lumenLateral') and row['lumenSegment'] in lateral}
    for edge in p['edges']:
        if edge['id'] not in side_edges and cells.intersection(edge['sourceCells']):
            row = s['edges'][edge['id']]; row['coagulationDose'] += dose
            row['occlusionFraction'] = min(1., row['coagulationDose'] / p['coagulationDose'])
    # Only a contacted stump is sealed; distal backbleeding remains possible.
    for port in s['ports'].values():
        if _port_contact(port, cells, lateral, side_edges):
            port['coagulationDose'] += dose
            port['sealFraction'] = min(1., port['coagulationDose'] / p['coagulationDose'])


def _port_contact(port, cells, lateral, side_edges):
    if port.get('lumenLateral'):
        return port['lumenSegment'] in lateral
    # An exact sidewall contact takes priority over the shared coarse stump
    # owner. A separate engagement remains available at that stump.
    return port['edge'] not in side_edges and port['cell'] in cells


def refresh_compression(engine):
    """Closed bipolar contact uses the same capsules and electrode convention.

    forceN/fullCompressionForce is an explicit uncalibrated geometry proxy.
    Closed unpowered jaws compress; opening/releasing contact restores only this
    reversible factor. Coagulation and cut continuity remain independent.
    """
    s = initialize(engine); _idle(s); p = engine.scene.properties[PROPERTY]
    for row in s['edges'].values(): row['compressionFraction'] = 0.
    for row in s['ports'].values(): row['compressionFraction'] = 0.
    materials = engine.scene.properties.get('gliomaMaterialsV1')
    from . import surgical_vessel_rods as rods
    section_model = rods.mechanics(engine) is not None
    if section_model and s['ports']:
        vessel_rods = rods.definitions(engine)
        _, radius = rods._current(engine, vessel_rods)
        for port in s['ports'].values():
            site = vessel_rods.index.get(port['cell'])
            port['acceptedLumenOpeningFraction'] = (
                float((radius[site] / vessel_rods.radius[site]) ** 2) if site is not None else 1.)
    closing_force = {}
    if materials:
        from .surgical_glioma_materials import biopsy_wound, scalp_wound, vessel_load
        biopsy_wound(engine, s)
        scalp_wound(engine, p, s)
        pressure = {n['id']: s['storageMm3'][n['id']]/n['complianceMm3PerPa'] for n in p['nodes']}
        for edge in p['edges']:
            if edge['kind'] in materials['effectiveLumenAreaMm2']:
                row = s['edges'][edge['id']]
                vessel_load(engine, edge, row)
                gauge_pa = .5 * (pressure[edge['from']] + pressure[edge['to']])
                closing_force[edge['id']] = p['compressionForceN'] + gauge_pa * materials['effectiveLumenAreaMm2'][edge['kind']] * 1e-6
    from .surgical_motion import envelopes
    from .surgical_tools import TOOLS
    from .surgical_effects import _current_points
    from scipy.spatial.transform import Rotation
    for slot in engine.state['slots'].values():
        if slot['instrument'] != 'bipolar_forceps' or not slot.get('inserted'): continue
        params = engine.parameters(slot)
        if section_model and not params['power']:
            continue  # Passive compression already uses the accepted section.
        if params['jawOpeningMm'] > .5 or params['forceN'] == 0: continue
        cells = set()
        capsules = envelopes(getattr(engine, 'tools', TOOLS)[slot['instrument']], params, slot['position'], slot['quaternion'])
        for a, b, radius, part in capsules:
            if part != 'shaft': cells.update(engine.touched(a, b, radius))
        cells = sorted(cells)
        local = Rotation.from_quat(slot['quaternion']).inv().apply(_current_points(engine, cells) - slot['position']) if cells else []
        contacts = {c for c, v in zip(cells, local) if abs(v[0]) <= .35 + params['jawOpeningMm']/2
                    and abs(v[1]) <= .35 and -params['depthMm']-.35 <= v[2] <= .35}
        lateral = ()
        if any(port.get('lumenLateral') for port in s['ports'].values()):
            from .surgical_vessel_lumen import lateral_electrode_contacts
            lateral = lateral_electrode_contacts(engine, capsules)
        side_edges = {row['edge'] for row in s['ports'].values() if row.get('lumenLateral') and row['lumenSegment'] in lateral}
        for e in p['edges']:
            if e['id'] not in side_edges and contacts.intersection(e['sourceCells']):
                fraction = min(1., params['forceN'] / closing_force.get(e['id'], p['compressionForceN']))
                row = s['edges'][e['id']]; row['compressionFraction'] = max(row['compressionFraction'], fraction)
        for port in s['ports'].values():
            if _port_contact(port, contacts, lateral, side_edges):
                fraction = min(1., params['forceN'] / closing_force.get(port['edge'], p['compressionForceN']))
                port['compressionFraction'] = max(port['compressionFraction'], fraction)


def _edge_conductance(edge, state):
    if state['cutFace'] is not None:
        return 0.
    conductance = edge['conductanceMm3PerPaS'] * (1-state['occlusionFraction']) * (1-state['compressionFraction'])
    if 'acceptedLumenResistanceRatio' in state:
        conductance /= state['acceptedLumenResistanceRatio']
    elif 'stretchResistanceRatio' in state:
        conductance /= state['stretchResistanceRatio']
    elif 'axialStrain' in state:
        # Assigned cylindrical segment, constant lumen volume during axial
        # stretch: area scales as 1/lambda and Poiseuille G as area²/length.
        conductance /= (1 + state['axialStrain']) ** 3
    return conductance


def _wound_flow(port, pressure, clot_rate, time):
    return (port['conductanceMm3PerPaS'] * (1-port['sealFraction']) * (1-port['compressionFraction'])
            * port.get('acceptedLumenOpeningFraction', 1.)
            * math.exp(-clot_rate * (time-port['openedAtSeconds'])) * max(0., pressure))


def _lateral_fluxes(port, pressure_a, pressure_b, axial_g, clot_rate, time, stump=None):
    """Eliminate the pressure of a zero-storage junction using flow balance."""
    leak_g = _wound_flow(port, 1., clot_rate, time)
    ru, rd = port['endResistancePaSPerMm3']
    if 'stumpSide' in port:
        side = port['stumpSide']
        if side is None:   # The transection kerf has physically consumed this outlet.
            return 0., 0., None
        local_r = (ru, rd)[side]
        terminal_pa = (pressure_a, pressure_b)[side]
        # Recover the downstream branch of the stump's effective conductance
        # with its independently applied treatment factors. A closed stump
        # still permits outflow at the earlier side opening.
        total_g = _wound_flow(stump, 1., clot_rate, time)
        distal_g = total_g/(1.-total_g*local_r)
        local_pa = terminal_pa/(1.+local_r*(distal_g+leak_g))
        return 0., leak_g*local_pa, distal_g*local_pa
    if axial_g == 0.:
        return 0., 0., None
    proximal_g = axial_g*(ru+rd)/ru
    distal_g = axial_g*(ru+rd)/rd
    local_pa = (proximal_g*pressure_a+distal_g*pressure_b)/(proximal_g+distal_g+leak_g)
    return distal_g*(local_pa-pressure_b), leak_g*local_pa, None


def _lateral_outlets(ports, edge_ids):
    """Pre-bind at most one lateral outlet per axial flow edge."""
    indices = {key: i for i, key in enumerate(ports)}
    return [(indices[key], row, edge_ids[row['edge']],
             indices[key.rsplit(':', 1)[0] + ':' + str(row['stumpSide'])]
             if row.get('stumpSide') is not None else None)
            for key, row in ports.items() if row.get('lumenLateral')]


def tick(engine, dt):
    s = initialize(engine); _idle(s); p = engine.scene.properties[PROPERTY]
    _checked_sources(engine, s)
    dt = _number(dt, 'duration')
    if dt == 0: return
    nodes = p['nodes']; edges = p['edges']; bounds = p['boundaries']; regions = p['regions']
    from .surgical_vessel_lumen import unsupported_flow_edges
    unsupported = unsupported_flow_edges(engine)
    ids = {n['id']: i for i, n in enumerate(nodes)}; n = len(nodes)
    compliance = np.array([r['complianceMm3PerPa'] for r in nodes])
    conductance = np.array([0. if e['id'] in unsupported else _edge_conductance(e, s['edges'][e['id']]) for e in edges])
    a = np.array([ids[e['from']] for e in edges], int); b = np.array([ids[e['to']] for e in edges], int)
    edge_ids = {e['id']: i for i, e in enumerate(edges)}
    ports = sorted(s['ports']); port_rows = [s['ports'][k] for k in ports]
    port_nodes = np.array([ids[r['node']] for r in port_rows], int)
    lateral = _lateral_outlets(dict(zip(ports, port_rows)), edge_ids)
    unavailable_ports = [i for i, row in enumerate(port_rows) if row['edge'] in unsupported]
    # State: storage, signed boundary in/out, each wound integral, each region's
    # supply/drainage deficit. All ledgers are integrated with the same solution.
    wound_start = n+2; region_start = wound_start+len(ports)
    initial = np.zeros(region_start+2*len(regions)); initial[:n] = [s['storageMm3'][r['id']] for r in nodes]

    def fluxes(t, y):
        pressure = y[:n] / compliance; q = conductance * (pressure[a]-pressure[b])
        time = s['elapsedSeconds']+t
        wound = np.array([_wound_flow(r, pressure[i], p['clotRatePerSecond'], time)
                          for r, i in zip(port_rows, port_nodes)])
        for port_i, port, edge_i, stump_i in lateral:
            if port['edge'] in unsupported:
                continue
            q[edge_i], wound[port_i], stump_flow = _lateral_fluxes(port, pressure[a[edge_i]], pressure[b[edge_i]],
                conductance[edge_i], p['clotRatePerSecond'], time, port_rows[stump_i] if stump_i is not None else None)
            if stump_i is not None:
                wound[stump_i] = stump_flow
        if unavailable_ports:
            wound[unavailable_ports] = 0.
        return pressure, q, wound

    def derivative(t, y):
        out = np.zeros_like(y); pressure, q, wound = fluxes(t, y)
        np.add.at(out, a, -q); np.add.at(out, b, q)
        for boundary in bounds:
            i = ids[boundary['node']]; flow = boundary['conductanceMm3PerPaS'] * (boundary['pressurePa']-pressure[i])
            out[i] += flow; out[n] += max(flow, 0.); out[n+1] += max(-flow, 0.)
        np.add.at(out, port_nodes, -wound); out[wound_start:region_start] = wound
        for k, r in enumerate(regions):
            for j, key in enumerate(('supply', 'drainage')):
                if unsupported and any(item['edge'] in unsupported for item in r[key]):
                    continue
                delivery = sum(item['direction'] * q[edge_ids[item['edge']]] for item in r[key])
                target = r['referenceSupplyMm3PerSecond' if j == 0 else 'referenceDrainageMm3PerSecond']
                out[region_start+2*k+j] = max(0., target-max(0., delivery))
        return out

    try:
        result = solve_ivp(derivative, (0., dt), initial, method='LSODA', rtol=1e-10, atol=1e-12)
    except (RuntimeError, FloatingPointError) as exc:
        raise ValueError('VASCULAR_GRAPH_INTEGRATION_FAILED') from exc
    if not result.success or not np.isfinite(result.y).all(): raise ValueError('VASCULAR_GRAPH_INTEGRATION_FAILED')
    y = result.y[:, -1]
    tolerance = 1e-10 * max(1., float(initial[:n].sum()))
    if result.y[:n].min() < -tolerance or y[n:].min(initial=0.) < -tolerance:
        raise ValueError('VASCULAR_GRAPH_NEGATIVE_STORAGE_OR_LEDGER')
    correction = float(-np.minimum(y[:n], 0.).sum())
    residual = float(y[:n].sum()-initial[:n].sum()-y[n]+y[n+1]+y[wound_start:region_start].sum())
    if abs(residual) > tolerance: raise ValueError('VASCULAR_GRAPH_CONSERVATION_FAILURE')
    # Only sub-tolerance roundoff is clamped, exposed separately. No ledger is
    # repaired to force a conservation pass; node-level negatives above refuse.
    s['roundoffCorrectionMm3'] += correction
    s['storageMm3'] = {r['id']: max(0., float(y[i])) for i, r in enumerate(nodes)}
    s['boundaryInMm3'] += float(y[n]); s['boundaryOutMm3'] += float(y[n+1])
    amounts = {k: max(0., float(y[wound_start+i])) for i, k in enumerate(ports)}
    for key, amount in amounts.items(): s['ports'][key]['generatedMm3'] += amount
    s['generatedMm3'] += sum(amounts.values())
    s['elapsedSeconds'] += dt; s['interval'] += 1
    s['pending'] = {'interval': s['interval'], 'duration': dt, 'amountsMm3': amounts}
    _, q, _ = fluxes(0., y)
    s['edgeFlowMm3PerSecond'] = {e['id']: float(q[i]) for i, e in enumerate(edges)}
    for k, r in enumerate(regions):
        row = s['regions'][r['id']]
        for j, key in enumerate(('supply', 'drainage')):
            if unsupported and any(item['edge'] in unsupported for item in r[key]):
                row[key+'Mm3PerSecond'] = None
                continue
            amount = max(0., float(y[region_start+2*k+j])); title = key + 'Deficit'
            row[title+'Mm3'] += amount
            row[title+'Seconds'] += amount / r['referenceSupplyMm3PerSecond' if j == 0 else 'referenceDrainageMm3PerSecond']
            row[key+'Mm3PerSecond'] = float(sum(item['direction']*q[edge_ids[item['edge']]] for item in r[key]))
        row['storageMm3'] = sum(s['storageMm3'][key] for key in r['storageNodes'])
        row['storageChangeMm3'] = row['storageMm3']-sum(node['initialStorageMm3'] for node in nodes if node['id'] in r['storageNodes'])


def _checked_sources(engine, s):
    rows = [r for r in engine.state['sources'] if r.get('modelVersion') == MODEL_VERSION]
    sources = {r['id']: r for r in rows}
    if len(rows) != len(engine.state['sources']) or len(rows) != len(sources) or set(sources) != set(s['ports']):
        raise ValueError('VASCULAR_GRAPH_SOURCE_IDENTITY_MISMATCH')
    pending = s['pending']['amountsMm3'] if s['pending'] else {}
    for key, source in sources.items():
        port = s['ports'][key]
        if (source.get('kind') != 'modeled-vessel-wound' or type(source.get('cell')) is not int
                or source['cell'] != port['cell']): raise ValueError('VASCULAR_GRAPH_SOURCE_IDENTITY_MISMATCH')
        for field in ('emittedMm3', 'reservoirMm3', 'rateMm3PerSecond'): _number(source.get(field), field)
        if (source['reservoirMm3'] > source['emittedMm3']+1e-10 or not math.isclose(
                port['generatedMm3'], source['emittedMm3']+pending.get(key, 0.), rel_tol=1e-10, abs_tol=1e-10)):
            raise ValueError('VASCULAR_GRAPH_SOURCE_LEDGER_MISMATCH')
    if not math.isclose(sum(r['generatedMm3'] for r in s['ports'].values()), s['generatedMm3'], rel_tol=1e-10, abs_tol=1e-10):
        raise ValueError('VASCULAR_GRAPH_SOURCE_LEDGER_MISMATCH')
    return sources


def consume_field_interval(engine, dt):
    """Validate the COMPLETE interval before any fluid/source mutation."""
    s = initialize(engine); pending = s['pending']
    _number(dt, 'fieldDuration')
    if dt == 0 and pending is None:
        _checked_sources(engine, s)
        return False
    if pending is None or pending['interval'] != s['interval'] or dt != pending['duration']:
        raise ValueError('VASCULAR_GRAPH_MATCHING_FIELD_TICK_REQUIRED')
    sources = _checked_sources(engine, s)
    for key, amount in pending['amountsMm3'].items():
        source = sources[key]
        source['emittedMm3'] += amount; source['reservoirMm3'] += amount
        source['rateMm3PerSecond'] = amount / dt
        source['bleedingActive'] = amount > 0
        engine.state['fluidAddedMm3'] += amount
    s['pending'] = None
    return True


DEFICIT_METRICS = ('supplyDeficitSeconds', 'drainageDeficitSeconds')


def maximum_interface_deficits(regions):
    """Cumulative modeled seconds at the worst declared interface for each mechanism.

    Territories can overlap. Neither duration predicts infarction or disability.
    Undeclared interfaces have no observed value.
    """
    return {name: max((row[name] for row in regions.values()), default=None)
            for name in DEFICIT_METRICS}


def metrics(engine):
    s = initialize(engine); p = engine.scene.properties[PROPERTY]
    sources = [r for r in engine.state['sources'] if r.get('modelVersion') == MODEL_VERSION]
    initial = sum(n['initialStorageMm3'] for n in p['nodes']); remaining = sum(s['storageMm3'].values())
    return {'model': SCHEMA, 'initialPressureSupportingStorageMm3': initial, 'storageMm3': remaining,
        'boundaryInMm3': s['boundaryInMm3'], 'boundaryOutMm3': s['boundaryOutMm3'],
        'generatedMm3': s['generatedMm3'], 'emittedMm3': sum(r['emittedMm3'] for r in sources),
        'pendingEmissionMm3': sum(s['pending']['amountsMm3'].values()) if s['pending'] else 0.,
        'blockedOutletReservoirMm3': sum(r['reservoirMm3'] for r in sources),
        'conservationResidualMm3': initial+s['boundaryInMm3']-s['boundaryOutMm3']-s['generatedMm3']-remaining,
        'roundoffCorrectionMm3': s['roundoffCorrectionMm3'], 'woundPortCount': len(s['ports']),
        'cutEdgeCount': sum(r['cutFace'] is not None for r in s['edges'].values()),
        'occludedEdgeCount': sum(r['occlusionFraction'] >= 1 for r in s['edges'].values()),
        'compressedEdgeCount': sum(r['compressionFraction'] > 0 for r in s['edges'].values()),
        'unmappedContactCells': len(s['unmappedContactCells']), 'regions': copy.deepcopy(s['regions'])}


def consequence_evidence(engine):
    """Bind terminal segment state and cumulative modeled exposure to declared interfaces."""
    if not enabled(engine):
        return {'status': 'unavailable', 'reason': 'No declared vascular graph.',
                'territoryStatus': 'unknown', 'regions': {}, 'segments': {}}

    state = initialize(engine)
    from .surgical_vessel_lumen import unsupported_flow_edges
    unsupported = unsupported_flow_edges(engine)
    profile = engine.scene.properties[PROPERTY]
    storage = state['storageMm3']
    initial_storage = {node['id']: node['initialStorageMm3'] for node in profile['nodes']}
    pressure = {node['id']: storage[node['id']] / node['complianceMm3PerPa'] for node in profile['nodes']}
    elapsed = state['elapsedSeconds']
    segments = {}
    conductance = {}
    for edge in profile['edges']:
        edge_id = edge['id']
        row = state['edges'][edge_id]
        hydraulic = edge_id not in unsupported
        conductance[edge_id] = _edge_conductance(edge, row) if hydraulic else 0.
        segments[edge_id] = {
            'kind': edge['kind'], 'source': edge['source'],
            'sourceCells': list(edge['sourceCells']), 'sourceFace': list(edge['sourceFace']),
            'from': edge['from'], 'to': edge['to'],
            'supplyRole': 'unknown',
            'continuity': ('intact' if row['cutFace'] is None else 'severed') if hydraulic else 'source-wall-support-incomplete',
            'compressionFraction': row['compressionFraction'], 'occlusionFraction': row['occlusionFraction'],
            'signedFlowMm3PerSecond': conductance[edge_id] * (pressure[edge['from']]-pressure[edge['to']]) if hydraulic else None,
            'wounds': [],
        }
        if engine.scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel'):
            for key in ('loadedFace', 'peakLoadedFace', 'axialStrain', 'peakAxialStrain', 'tractionN',
                        'stretchResistanceRatio', 'acceptedLumenResistanceRatio', 'contactedSourceCells'):
                if key in row:
                    segments[edge_id][key] = copy.deepcopy(row[key])
    clot = profile['clotRatePerSecond']
    wound_flows = {key: (_wound_flow(port, pressure[port['node']], clot, elapsed) if port['edge'] not in unsupported else None)
                   for key, port in state['ports'].items()}
    for key, port in state['ports'].items():
        if not port.get('lumenLateral') or port['edge'] in unsupported:
            continue
        edge_id = port['edge']
        view = segments[edge_id]
        side = port.get('stumpSide')
        stump_id = key.rsplit(':', 1)[0]+':'+str(side) if side is not None else None
        q, lateral_flow, stump_flow = _lateral_fluxes(port, pressure[view['from']], pressure[view['to']],
            conductance[edge_id], clot, elapsed, state['ports'].get(stump_id))
        wound_flows[key] = lateral_flow
        view['signedFlowMm3PerSecond'] = q
        if 'stumpSide' not in port:
            view['proximalSignedFlowMm3PerSecond'] = q+lateral_flow
        elif stump_id is not None:
            wound_flows[stump_id] = stump_flow
    for port_id, port in sorted(state['ports'].items()):
        segments[port['edge']]['wounds'].append({
            'id': port_id, 'node': port['node'], 'cell': port['cell'],
            'sealFraction': port['sealFraction'], 'compressionFraction': port['compressionFraction'],
            'generatedMm3': port['generatedMm3'],
            **({'outletRasMm': list(port['outletRasMm']), 'lumenSide': port['lumenSide']}
               if 'outletRasMm' in port else {}),
            **({'acceptedLumenOpeningFraction': port['acceptedLumenOpeningFraction']}
               if 'acceptedLumenOpeningFraction' in port else {}),
            **({'lumenLateral': True} if port.get('lumenLateral') else {}),
            **({'mergedIntoTransection': True} if 'stumpSide' in port and port['stumpSide'] is None else {}),
            'modeledFlowMm3PerSecond': wound_flows[port_id],
        })

    regions = {}
    for region in profile['regions']:
        region_id = region['id']
        row = {**state['regions'][region_id], **copy.deepcopy(region)}
        for interface in ('supply', 'drainage'):
            flows = [(term['direction'], segments[term['edge']]['signedFlowMm3PerSecond']) for term in region[interface]]
            row[interface+'Mm3PerSecond'] = (None if any(flow is None for _, flow in flows) else
                                            sum(sign*flow for sign, flow in flows))
        row['storageMm3'] = sum(storage[node] for node in region['storageNodes'])
        row['storageChangeMm3'] = row['storageMm3'] - sum(initial_storage[node] for node in region['storageNodes'])
        regions[region_id] = row
    return {
        'status': 'declared_partial_graph_model_only', 'model': SCHEMA,
        'coverage': copy.deepcopy(profile['coverage']), 'elapsedSeconds': elapsed,
        'territoryStatus': 'declared_model_interfaces' if regions else 'unknown',
        'bloodGeneratedMm3': state['generatedMm3'], 'unmappedContactCells': list(state['unmappedContactCells']),
        'regions': regions, 'segments': segments,
        'limits': [
            'Declared regional interfaces and model parameters provide engineering exposure measures only.',
            'Tumor-feeding, en passant and normal-tissue roles require separate evidence.',
            'Patient flow, unobserved vascular anatomy and tissue outcomes remain unknown.',
        ],
    }


def descriptor(engine):
    s = initialize(engine); p = engine.scene.properties[PROPERTY]
    bed = {c for e in p['edges'] if e['kind'] == 'microvascular-bed' for c in e['sourceCells']}
    bound = {c for e in p['edges'] if e['kind'] != 'microvascular-bed' for c in e['sourceCells']}
    vessel_ids = [r['id'] for r in engine.scene.regions if r['material'] == 'vessel']
    return {'model': SCHEMA, 'status': 'numerically tested research model; patient flow and injury unvalidated',
        'supersedesLegacyVesselProfile': True, 'profile': copy.deepcopy(p),
        'coverage': copy.deepcopy(p['coverage']), 'nodeCount': len(p['nodes']), 'edgeCount': len(p['edges']),
        'boundSourceCells': len(bound), 'vesselSourceCells': int(np.isin(engine.scene.labels, vessel_ids).sum()),
        **({'boundMicrovascularBedSourceCells': len(bed)} if bed else {}),
        'edgeKinds': {kind: sum(e['kind'] == kind for e in p['edges'])
                      for kind in (KINDS + ('microvascular-bed',) if bed else KINDS)},
        'summary': metrics(engine), 'edges': copy.deepcopy(s['edges']),
        'limits': ['Pressure-supporting storage P=V/C, zero unstressed volume; no patient ICP or systemic blood-volume model.',
            'Declared conductance, compliance, fixed pressure boundaries and territory interfaces; no inferred microvascular tree.',
            'Linear resistors with signed flow, no autoregulation, collapse, pulsatility, oxygen transport or tamponade.',
            'Compression/coagulation/clotting parameters are engineering assumptions; no device/specimen calibration.',
            'Supply/drainage flow-deficit exposure and storage change are not infarction or neurological deficit predictions.',
            'Unmapped cuts refused; unobserved vessels and functional pathways remain unknown.']}
