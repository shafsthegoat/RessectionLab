"""Deterministic cell topology and local fields, explicitly uncalibrated.

Edges refer to persistent source cells. Fluid/debris refer to spatial grid cells.
Cuts retain tissue; only a kerf or a detached forceps extraction removes cells.
"""
from __future__ import annotations
import copy
import heapq
import numpy as np
from scipy.spatial.transform import Rotation
from . import reference_paths
from . import surgical_field_composition as fluid_source
from . import surgical_fluid_hydrostatic as hydrostatic
from . import surgical_world_state as world_state
from .surgical_occupancy import values_many
from .surgical_tools import TOOLS


def initialize_effect_state(engine):
    from .surgical_physics import initialize_physics
    initialize_physics(engine)
    from .surgical_physics_v2 import initialize
    initialize(engine)
    from .surgical_cusa_v3 import initialize as initialize_cusa
    initialize_cusa(engine)
    for name in ('cutEdges', 'separatedAttachments', 'transectedEdges', 'flapComponents', 'meshCutEdges', 'meshSeams'):
        engine.state.setdefault(name, [])
    engine.state.setdefault('debris', {})
    for source in engine.state['sources']:
        source.setdefault('patent', None)
        source.setdefault('exposure', 0.)
        source.setdefault('bleedingActive', True)
    if 'vesselBleedingV1' in engine.scene.properties:
        from .surgical_vessel_bleeding import initialize as initialize_bleeding
        initialize_bleeding(engine)
    fluid_source.initialize(engine)


def _neighbors(engine, cell):
    idx = np.array(np.unravel_index(cell, engine.scene.shape))
    for axis in range(3):
        for d in (-1, 1):
            nxt = idx.copy(); nxt[axis] += d
            if np.all(nxt >= 0) and np.all(nxt < engine.scene.shape):
                yield int(np.ravel_multi_index(nxt, engine.scene.shape))


def _edges(engine, cells, allowed=None):
    removed = set(engine.state['removed'])
    labels = engine.scene.labels.ravel()
    result = set()
    for i in cells:
        for j in _neighbors(engine, i):
            if j not in removed and labels[j] and (allowed is None or j in allowed):
                result.add(tuple(sorted((int(i), j))))
    return sorted(result)


def _record_edges(engine, field, edges):
    before = {tuple(e) for e in engine.state[field]}
    engine.state[field] = [list(e) for e in sorted(before | set(edges))]
    return len(set(edges) - before)


def _blade_edges(engine, cells, p, orientation, params, tool):
    """Intersect retained neighbor bonds with the same local working plane.

    A subvoxel blade may touch one voxel and sever its neighboring bond; both
    centers need not fit inside its narrow metal thickness. The intersection
    must lie within the recorded working part, never a generic tip sphere.
    """
    allowed = set(getattr(engine, 'tools', TOOLS)[tool]['materials']); labels = engine.scene.labels.ravel()
    normal = orientation.apply([0.,1.,0.]); result = []
    edges = None
    if 'operativeToolProfileV1' in params:
        from .geometry import point_segment_distances
        from .surgical_tool_profiles import profile_segments
        edges = [(np.asarray(a),np.asarray(b),radius) for a,b,radius,role,form in
                 profile_segments(params['operativeToolProfileV1'],params['jawOpeningMm'])
                 if role=='working' and form not in ('blunt-toe',)]
    for i,j in _edges(engine,cells):
        if any(engine.by_label[int(labels[c])]['material'] not in allowed for c in (i,j)): continue
        xyz = _current_points(engine,[i,j]); side = (xyz-p)@normal
        if not side.min() <= 0 < side.max(): continue
        intersection = xyz[0] + (xyz[1]-xyz[0]) * (-side[0]/(side[1]-side[0]))
        local = orientation.inv().apply(intersection-p)
        if edges is not None:
            if any(point_segment_distances(local[None,:],a,b)[0] <= radius for a,b,radius in edges):
                result.append((i,j))
            continue
        width = params['jawOpeningMm']/2+.35 if getattr(engine, 'tools', TOOLS)[tool]['geometry']=='scissors' else params['radiusMm']+.4
        if abs(local[0]) <= width and -min(params['depthMm'],5.)-.35 <= local[2] <= .35: result.append((i,j))
    return result


def _spatial(engine, p, radius):
    return list(map(int, engine.cells(p, p, radius)))


def _release(engine, cells, kinds):
    if 'attachments' not in engine.scene.properties:
        raise ValueError('MISSING_ATTACHMENT_PROPERTIES')
    done = set(engine.state['separatedAttachments']); changed = []
    for a in engine.scene.properties['attachments']:
        if a['kind'] in kinds and a['id'] not in done and set(a['cells']) & set(cells):
            done.add(a['id']); changed.append(a['id'])
    engine.state['separatedAttachments'] = sorted(done)
    engine.state['separated'] = sorted(done)
    return changed


def _bone_components(engine):
    """Compiled connected components; bounded summaries for patient grids."""
    from scipy.ndimage import label, find_objects
    bone_labels = [identifier for identifier, region in engine.by_label.items() if region['material'] == 'bone']
    mask = np.isin(engine.scene.labels, bone_labels)
    mask.ravel()[engine.state['removed']] = False
    components, count = label(mask)
    sizes = np.bincount(components.ravel(), minlength=count + 1)
    anchors = engine.scene.properties.get('boneAnchors', [])
    anchored = set(map(int, components.ravel()[anchors])) if anchors else set()
    compact = bool(engine.scene.properties.get('tissuePhysics') or engine.scene.properties.get('tissuePhysicsV2'))
    summaries = []
    for identifier, slices in enumerate(find_objects(components), 1):
        if slices is None: continue
        size = int(sizes[identifier]); cells = []
        if size <= 4096 or not compact:
            local = np.argwhere(components[slices] == identifier)
            local += np.array([part.start for part in slices])
            cells = sorted(map(int, np.ravel_multi_index(local.T, engine.scene.shape)))
        if not compact:
            # Preserve original v1 checkpoint contents for existing rehearsals.
            summaries.append({'cells': cells, 'separable': identifier not in anchored if anchors else None})
            continue
        summaries.append({'componentId': identifier, 'cellCount': size, 'cells': cells,
                          'cellsOmitted': size > 4096,
                          'boundsIjk': [[part.start for part in slices], [part.stop - 1 for part in slices]],
                          'separable': identifier not in anchored if anchors else None})
    engine.state['flapComponents'] = summaries


def apply_effect(engine, key, op, cells, p, q, dt):
    initialize_effect_state(engine)
    state = engine.state; slot = state['slots'][key]; name = slot['instrument']
    effect = getattr(engine, 'tools', TOOLS)[name]['effect']; params = engine.parameters(slot)
    p = np.asarray(p, float); orientation = Rotation.from_quat(q)
    if name == 'membrane_forceps':
        from .surgical_membrane_transport import grasp
        return grasp(engine, key, cells, p, q)
    if name == 'bone_flap_holder':
        from .surgical_bone_transport import grasp
        return grasp(engine, key, cells, p, q)
    if effect in ('incise', 'sheet_cut', 'kerf', 'transect'):
        if cells:
            local = orientation.inv().apply(_current_points(engine, cells) - p)
            cells = [i for i, v in zip(cells, local) if abs(v[2]) <= params['depthMm']]
    if effect in ('incise', 'sheet_cut'):
        if effect == 'sheet_cut' and params['jawOpeningMm'] > 0.5: return []
        # A blade occupies the local x/z plane: roll changes its cutting normal.
        normal = orientation.apply([0., 1., 0.])
        edges = _edges(engine, cells, set(cells))
        cut = []
        for i, j in edges:
            xyz = _current_points(engine, [i, j]); side = (xyz - p) @ normal
            if side.min() <= 0 < side.max(): cut.append((i, j))
        if state.get('toolMechanicsRevision') in (1, 2): cut = _blade_edges(engine,cells,p,orientation,params,name)
        count = _record_edges(engine, 'cutEdges', cut)
        mesh_count = _mesh_seam(engine, p, orientation, params) if effect == 'sheet_cut' else 0
        if count:
            state['cuts'].append({'tool': name, 'cells': sorted(cells), 'edges': [list(e) for e in cut], 'normal': normal.tolist()})
        return [{'kind': 'sheet_opening' if effect == 'sheet_cut' else 'incision', 'edges': count, 'meshEdges': mesh_count}] if count or mesh_count else []
    if effect in ('elevate', 'dissect'):
        released = _release(engine, cells, {'periosteal'} if effect == 'elevate' else {'soft'})
        return [{'kind': 'attachment_release', 'attachments': released}] if released else []
    if effect == 'kerf':
        local = orientation.inv().apply(_current_points(engine, cells) - p) if cells else []
        half_width = float(engine.scene.spacing.min()) * .5
        new = {i for i, v in zip(cells, local) if abs(v[1]) <= half_width} - set(state['removed'])
        state['removed'] = sorted(set(state['removed']) | new)
        for i in new: state['debris'][str(i)] = state['debris'].get(str(i), 0.) + engine.scene.voxel_mm3
        state['debrisMm3'] = sum(state['debris'].values())
        if new: state['boneTopologyDirty'] = True
        return [{'kind': 'bone_kerf', 'cells': len(new), 'components': len(state['flapComponents'])}] if new else []
    if effect == 'transect':
        if params['jawOpeningMm'] > 0.5: return []
        from .surgical_physics import vessel_profile, record_vessel_transections
        profile = vessel_profile(engine) or engine.scene.properties.get('tissuePhysicsV2', {}).get('vessel')
        if 'strands' not in engine.scene.properties and _source_geometry(engine).get('topology') != 'strand' and profile is None: raise ValueError('MISSING_STRAND_PROPERTIES')
        from . import surgical_vessel_rods as rods
        edges = []
        for strand in engine.scene.properties.get('strands', []):
            eligible = set(strand['cells'])
            edges.extend(_edges(engine, sorted(set(cells) & eligible), eligible))
        if rods.enabled(engine):
            edges = rods.cut_candidates(engine, set(cells), p, orientation.apply([0., 1., 0.]), params['depthMm'])
        elif profile is not None:
            labels = engine.scene.labels.ravel()
            local_vessels = [i for i in cells if engine.by_label[int(labels[i])]['material'] == 'vessel']
            for i in local_vessels:
                edges.extend((min(i, j), max(i, j)) for j in _neighbors(engine, i)
                             if labels[j] and j not in engine.state['removed'] and engine.by_label[int(labels[j])]['material'] == 'vessel')
        normal = orientation.apply([0., 1., 0.])
        if not rods.enabled(engine):
            edges = [edge for edge in edges
                     if (lambda side: side.min() <= 0 < side.max())((_current_points(engine, edge) - p) @ normal)]
        revised_breach = getattr(engine, '_lumen_breach_hand', None) == key
        count = 0 if revised_breach else _record_edges(engine, 'transectedEdges', edges)
        soft_count = 0
        if state.get('toolMechanicsRevision') in (1, 2):
            soft = [i for i in cells if engine.by_label[int(engine.scene.labels.flat[i])]['material'] in ('soft_tissue', 'tumor')]
            soft_edges = [edge for edge in _blade_edges(engine,soft,p,orientation,params,name)
                          if all(engine.by_label[int(engine.scene.labels.flat[c])]['material'] in ('soft_tissue','tumor') for c in edge)]
            soft_count = _record_edges(engine, 'cutEdges', soft_edges)
        lumen_events = []
        if 'vesselLumenV1' in engine.state:
            from . import surgical_vascular_graph as graph, surgical_vessel_lumen as lumen
            from . import surgical_cusa_flat_tip as flat_tip
            bindings = {e['id']: e['sourceFace'] for e in engine.scene.properties.get(graph.PROPERTY, {}).get('edges', [])}
            working = [capsule for capsule in flat_tip.contact_parts(engine, slot, p, q, params) if capsule[3] == 'working']
            cuts = lumen.cut_from_faces(engine, edges, p, normal, working)
            if revised_breach:
                owners = lumen.wall_owners(engine)
                edges = [face for face in edges if face[0] not in owners or owners.get(face[1]) is not owners[face[0]]]
                edges.extend(face for _, face in cuts)
            for section, face in cuts:
                flow_edge = section.row['flowEdgeId']
                ports = lumen.hydraulic_ports(engine, section, face)
                if ports is not None:
                    graph.damage(engine, [bindings[flow_edge]], lumen_ports=ports)
                lumen_events.append({'kind': 'vessel_lumen_transection', 'segment': section.row['id'],
                                     'flowStatus': 'assumed-research' if ports is not None else 'unknown'})
            lumen_events.extend(lumen.breach_from_contact(engine, key, p, q, working, cells))
        elif engine.scene.properties.get('tissuePhysicsV2'):
            from .surgical_vessels_v2 import damage
            damage(engine, edges)
        else: record_vessel_transections(engine, edges)
        if revised_breach:
            count = _record_edges(engine, 'transectedEdges', edges)
        mesh_count = _mesh_seam(engine, p, orientation, params) if _source_geometry(engine).get('topology') == 'strand' else 0
        events = [{'kind': 'strand_transection', 'edges': count, 'softEdges': soft_count,
                   'meshEdges': mesh_count, 'piecesRetained': True}] if count or mesh_count or soft_count else []
        return events + lumen_events
    if effect == 'grasp':
        if op == 'extract':
            held = state['holds'].get(key)
            if not held: raise ValueError('GRASP_BEFORE_EXTRACTION')
            if state.get('toolMechanicsRevision') in (1, 2):
                return extract_at_exit(engine, key)
            if 'attachments' not in engine.scene.properties: raise ValueError('MISSING_ATTACHMENT_PROPERTIES')
            attached = [a for a in engine.scene.properties['attachments'] if set(a['cells']) & set(held['cells']) and a['id'] not in state['separatedAttachments']]
            if any(not a.get('breakable', False) for a in attached): raise ValueError('ATTACHMENT_PREVENTS_EXTRACTION')
            state['separatedAttachments'] = sorted(set(state['separatedAttachments']) | {a['id'] for a in attached})
            removed = held['cells']; state['removed'] = sorted(set(state['removed']) | set(removed))
            del state['holds'][key]; slot['grip'] = []
            return [{'kind': 'detached_extraction', 'cells': len(removed)}]
        if cells and key not in state['holds']:
            if params['jawOpeningMm'] > .5: return []
            if state.get('toolMechanicsRevision') in (1, 2):
                for fragment in state.get('detachedFragments', []):
                    if set(fragment['cells']).intersection(cells):
                        state['detachedFragments'].remove(fragment)
                        fragment.update(origin=p.tolist(), baseOffset=fragment['offset'][:])
                        state['holds'][key] = fragment; slot['grip'] = fragment['cells'][:]
                        return [{'kind': 'grasp_created', 'cells': len(fragment['cells']), 'regrasp': True}]
            # Grasp the connected retained tumor fragment, not an arbitrary
            # sphere which could otherwise be extracted through intact tissue.
            labels = engine.scene.labels.ravel()
            blocked = {tuple(e) for e in state['cutEdges'] + state['transectedEdges']}
            removed = set(state['removed']); fragment = {int(cells[0])}; stack = list(fragment)
            while stack:
                i = stack.pop()
                for j in _neighbors(engine, i):
                    if j in fragment or j in removed or not labels[j]: continue
                    if engine.by_label[int(labels[j])]['material'] != 'tumor': continue
                    if tuple(sorted((i, j))) in blocked: continue
                    fragment.add(j); stack.append(j)
            offset = [0, 0, 0]
            if state.get('toolMechanicsRevision') in (1, 2):
                other = {c for h in [*state['holds'].values(), *state.get('detachedFragments', [])] for c in h['cells']}
                if fragment.intersection(other): raise ValueError('MATERIAL_ALREADY_HELD')
                from .surgical_physics_v2 import raster
                positions = dict(raster(engine))
                offsets = {tuple(np.subtract(np.unravel_index(positions.get(c,c), engine.scene.shape),
                                            np.unravel_index(c, engine.scene.shape)).tolist()) for c in fragment}
                if len(offsets) != 1: raise ValueError('NONRIGID_FRAGMENT_GRASP_UNSUPPORTED')
                offset = list(next(iter(offsets)))
                # Transfer ownership from the elastic lattice to one rigid
                # fragment transform. The same source ID must never get both.
                model = state.get('deformationModel', {})
                for field in ('active', 'anchors'):
                    if field in model: model[field] = [c for c in model[field] if c not in fragment]
                for field in (state.get('deformation', {}), model.get('velocities', {})):
                    for c in fragment: field.pop(str(c), None)
            state['holds'][key] = {'cells': sorted(fragment), 'origin': p.tolist(), 'offset': offset,
                                   **({'baseOffset': offset[:]} if state.get('toolMechanicsRevision') in (1, 2) else {})}
            slot['grip'] = sorted(fragment)
            return [{'kind': 'grasp_created', 'cells': len(fragment)}]
        return []
    if effect in ('suction', 'irrigate'):
        flow = getattr(engine, '_flow_display_trace', None)
        if flow is not None and not flow.active: flow = None
        spatial = _spatial(engine, p, params['radiusMm'])
        budget = params['flowMm3PerSecond'] * dt
        if effect == 'suction' and hydrostatic.container_law(state):
            return _aperture_suction(engine, state, name, p, orientation, params, budget, spatial, flow)
        if effect == 'suction':
            amounts = {}
            for field in ('fluid', 'debris'):
                total = 0.
                for i in sorted(spatial):
                    k = str(i); take = min(budget, state[field].get(k, 0.))
                    if take:
                        state[field][k] -= take; total += take; budget -= take
                        if flow is not None:
                            flow.record('uptake', field, 'mixed' if field == 'fluid' else 'debris', i, None, take)
                        if state[field][k] <= 1e-12: del state[field][k]
                if field == 'fluid' and hydrostatic.FIELD in state and budget > 0.:
                    # Fluid law revision 2: the rest of the budget draws down the
                    # surface of every body the mouth is in (same rate law).
                    taken, budget = hydrostatic.aspirate(engine, spatial, budget, flow)
                    total += taken
                amounts[field] = total
            state['fluidRemovedMm3'] += amounts['fluid']; state['debrisMm3'] = sum(state['debris'].values())
            if amounts['debris']: state['debrisRemovedMm3'] = state.get('debrisRemovedMm3', 0.) + amounts['debris']
            return [{'kind': 'aspiration', **amounts}]
        # Directed deposition at the outlet, with explicit out-of-grid escape.
        outlet = p + orientation.apply([0., 0., params['depthMm']])
        index = np.rint(engine.scene.inverse[:3, :3] @ outlet + engine.scene.inverse[:3, 3]).astype(int)
        if np.any(index < 0) or np.any(index >= engine.scene.shape):
            state['fluidEscapedMm3'] += budget
            if flow is not None: flow.record('escape', 'fluid', 'mixed', None, None, budget)
        else:
            cell = int(np.ravel_multi_index(index, engine.scene.shape))
            destination = _free_outlet(engine, cell)
            if destination is None: raise ValueError('FLUID_OUTLET_BLOCKED')
            k = str(destination)
            if budget > 0 and fluid_source.PROPERTY in state:
                fluid_source.deposit_unclassified(state)
            state['fluid'][k] = state['fluid'].get(k, 0.) + budget
            if hydrostatic.FIELD in state:
                hydrostatic.note_inflow(state, destination, budget, 'irrigant')
            if flow is not None: flow.record('deposit', 'fluid', 'irrigation', None, destination, budget)
        state['fluidAddedMm3'] += budget
        return [{'kind': 'irrigation', 'volumeMm3': budget, 'outlet': outlet.tolist()}]
    if effect == 'coagulate':
        if 'bipolarThermalV1' in engine.scene.properties and state.get('toolMechanicsRevision') not in (1, 2):
            raise ValueError('BIPOLAR_THERMAL_REQUIRES_ELECTRODE_GEOMETRY')
        revised = state.get('toolMechanicsRevision') in (1, 2)
        if revised:
            # A bipolar circuit requires approximation of the two electrodes.
            # The 0.5-mm closure is the declared discretized contact convention,
            # shared with scissors/grasp; it is not a clinical force threshold.
            if params['jawOpeningMm'] > .5: return []
            local = orientation.inv().apply(_current_points(engine, cells) - p) if cells else []
            cells = [i for i, v in zip(cells, local) if abs(v[0]) <= .35 + params['jawOpeningMm']/2
                     and abs(v[1]) <= .35 and -params['depthMm']-.35 <= v[2] <= .35]
        lateral = ()
        unknown = []
        if params['jawOpeningMm'] <= .5 and state.get('vesselLumenV1', {}).get('lateralBreaches'):
            from .surgical_motion import envelopes
            from .surgical_vessel_lumen import lateral_electrode_contacts
            lateral = lateral_electrode_contacts(engine, envelopes(engine.tools[name], params, p, q),
                                                 unknown=unknown if params['power'] > 0. else None)
        if revised and not cells and not lateral:
            if params['power'] > 0. and 'vesselBleedingV1' in engine.scene.properties:
                from .surgical_vessel_bleeding import unsealable_wounds
                unknown += unsealable_wounds(engine, p)
            return unknown
        from .surgical_bipolar_thermal import deposit
        heat_events = deposit(engine, cells, params['power'])
        exposure = params['power'] * dt
        for i in cells: state['thermal'][str(i)] = state['thermal'].get(str(i), 0.) + exposure
        changed = []
        if engine.scene.properties.get('tissuePhysicsV2'):
            from .surgical_vessels_v2 import coagulate
            coagulate(engine, cells, params['power'], dt, lateral=lateral)
        bleeding = []
        if 'vesselBleedingV1' in engine.scene.properties:
            from .surgical_vessel_bleeding import coagulate as coagulate_wounds
            bleeding = coagulate_wounds(engine, key, cells, p, params['power'], dt)
        for source in state['sources']:
            if source.get('modelVersion') in (2, 'vascular-graph-v1'): continue
            if source['cell'] in cells:
                if 'coagulationExposure' not in source: raise ValueError('MISSING_SOURCE_COAGULATION_PROPERTY')
                source['exposure'] += exposure
                if source['exposure'] >= source['coagulationExposure'] and source.get('bleedingActive', True):
                    source['bleedingActive'] = False; changed.append(source['id'])
        return [{'kind': 'local_energy', 'exposure': exposure, 'controlledBleedingSources': changed},
                *heat_events, *bleeding, *unknown]
    if effect == 'probe':
        observation = probe_observation(engine, name, p, cells, params)
        if not state['observations'] or state['observations'][-1] != observation: state['observations'].append(observation)
        # The ledger entry is shared with forks and the rollback copy: the event is a detached copy.
        return [copy.deepcopy(observation)]
    raise ValueError('UNSUPPORTED_MECHANISM')


def probe_observation(engine, name, p, cells, params):
    """Read site evidence without writing the action ledger. Supplied evidence wins."""
    probe = name.removesuffix('_probe')
    evidence = [e for e in engine.scene.properties.get('functionalEvidence', []) if e['probe'] == probe and e['cell'] in cells]
    stimulus = {k: params[k] for k in ('amplitudeMa', 'frequencyHz', 'pulseWidthUs') if k in params}
    if not evidence and 'functionalMappingV1' in engine.scene.properties:
        from .surgical_functional_mapping import stimulation_observation
        return stimulation_observation(engine, probe, p, cells, stimulus)
    return {'kind': 'mapping', 'probe': probe, 'position': p.tolist(), 'cells': sorted(cells),
            'parameters': stimulus, 'coverage': 'supplied sites only' if evidence else 'unknown',
            'evidence': copy.deepcopy(evidence), 'result': 'supplied_evidence' if evidence else 'unknown',
            'uncertainty': 'source supplied' if evidence else 'no matching supplied functional evidence'}


def _aperture_suction(engine, state, name, p, orientation, params, budget, spatial, flow):
    """Fluid law revision 4: liquid enters through the instrument's oriented mouth disc, not a voxel sphere.

    The Frazier mouth (``frazier_suction_mouth``: inner radius, mouth centre at
    the lumen's distal end, axis along the lumen) is the aperture; another
    suction instrument without a declared mouth uses a disc of ``radiusMm`` at
    the tip along its local +z. Debris is not transported by the fluid law: it
    keeps the voxel-sphere uptake with the budget the liquid left.
    """
    if name == 'frazier_suction':
        from .surgical_tool_profiles import frazier_suction_mouth
        mouth = frazier_suction_mouth()
        origin = p + orientation.apply(np.asarray(mouth.end, float))
        axis = orientation.apply(np.subtract(mouth.end, mouth.start).astype(float))
        radius = mouth.inner_radius_mm
    else:
        origin, axis, radius = p, orientation.apply([0., 0., 1.]), params['radiusMm']
    taken, budget = hydrostatic.aperture_aspirate(engine, origin, axis, radius, budget, flow)
    debris = 0.
    for i in sorted(spatial):
        k = str(i); take = min(budget, state['debris'].get(k, 0.))
        if take:
            state['debris'][k] -= take; debris += take; budget -= take
            if flow is not None:
                flow.record('uptake', 'debris', 'debris', i, None, take)
            if state['debris'][k] <= 1e-12: del state['debris'][k]
    state['fluidRemovedMm3'] += taken
    hydrostatic.note_removal(state, taken, 'suction')
    state['debrisMm3'] = sum(state['debris'].values())
    if debris: state['debrisRemovedMm3'] = state.get('debrisRemovedMm3', 0.) + debris
    return [{'kind': 'aspiration', 'fluid': taken, 'debris': debris, 'aperture': {
        'originRasMm': [float(v) for v in origin], 'axisRas': [float(v) for v in axis / np.linalg.norm(axis)],
        'innerRadiusMm': float(radius)}}]


def _free_outlet(engine, cell):
    """An outlet may wet its own free cell or an immediately adjacent free cell."""
    occupancy = engine.occupancy()
    if occupancy[cell] == 0 and not hydrostatic.finite_boundary(engine.state):
        return cell
    if hydrostatic.container_law(engine.state):
        # Fluid law revision 4: the open space of a partly carved cell is free for an outlet too (the
        # container, surgical_fluid_container): its own cell first, then a face neighbour in order.
        from .surgical_fluid_container import container_lookup
        lookup = container_lookup(engine)
        around = [cell, *_neighbors(engine, cell)]
        open_ = lookup.many(np.asarray(around, dtype=np.int64)).tolist()
        return next((i for i, ok in zip(around, open_) if ok), None)
    return next((i for i in _neighbors(engine, cell) if occupancy[i] == 0), None)


def tick_fields(engine, dt):
    """Explicit bleeding emission, independent of vessel patency.

    A source with no adjacent free outlet accumulates a declared reservoir until
    opened. This avoids placing fluid inside solid tissue or losing mass.
    """
    from . import surgical_vascular_graph as graph
    vascular_graph = graph.enabled(engine)
    if vascular_graph and not graph.consume_field_interval(engine, dt): return
    if vascular_graph and 'vesselLumenV1' in engine.state:
        from .surgical_vessel_lumen import scan_wall_loss, wall_loss_active
        if wall_loss_active(engine):
            # Opt-in wall-loss breach: owned wall removed since the last interval opens its lateral port now.
            scan_wall_loss(engine)
    track_composition = fluid_source.PROPERTY in engine.state
    hydrostatic_law = hydrostatic.FIELD in engine.state
    if 'vesselBleedingV1' in engine.scene.properties:
        # Opt-in cut-vessel and tumour-bed bleeding enters the same inventory
        # before overflow and gravity relaxation below.
        from . import surgical_vessel_bleeding as vessel_bleeding
        bleed = vessel_bleeding.tick
        if (hydrostatic_law and hydrostatic.container_law(engine.state)
                and not getattr(vessel_bleeding, 'NOTES_OOZE_KIND', False)):
            # Fluid law revision 4 books vessel-bleeding inflow as its own kind (ooze), apart from
            # wounds, graph ports and declared sources below. Once vessel bleeding notes its tumour
            # ooze as ``ooze`` and its cut-vessel wounds as ``blood`` itself (NOTES_OOZE_KIND), the
            # wounds are booked as wounds and nothing is swapped here.
            law = engine.state[hydrostatic.FIELD]
            held_blood, law['inflow']['blood'] = law['inflow']['blood'], {}
            bleed(engine, dt)
            hydrostatic.reclassify_inflow(engine.state, held_blood, 'ooze')
        else:
            bleed(engine, dt)
    flow = getattr(engine, '_flow_display_trace', None)
    if flow is not None and not flow.active: flow = None
    for source in engine.state['sources']:
        if source.get('modelVersion') != graph.MODEL_VERSION and source.get('bleedingActive', True):
            if 'rateMm3PerSecond' not in source or 'cell' not in source: raise ValueError('MISSING_BLEEDING_SOURCE_PROPERTIES')
            amount = source['rateMm3PerSecond'] * dt
            if source.get('kind') == 'modeled-vessel-wound': source['emittedMm3'] += amount
            source['reservoirMm3'] = source.get('reservoirMm3', 0.) + amount
            engine.state['fluidAddedMm3'] += amount
        outlet = source['cell']
        if 'lumenSegment' in source:
            from .surgical_vessel_lumen import outlet_cell
            outlet = outlet_cell(engine, source)
            if outlet is None:
                continue
        if source.get('modelVersion') == graph.MODEL_VERSION and 'gliomaMaterialsV1' in engine.scene.properties:
            from .surgical_glioma_materials import outlet_cell
            outlet = outlet_cell(engine, outlet)
        destination = _free_outlet(engine, outlet)
        if destination is not None:
            amount = source.get('reservoirMm3', 0.)
            if amount:
                if track_composition:
                    if vascular_graph and source.get('modelVersion') == graph.MODEL_VERSION:
                        # The graph handoff checked the exact wound port and its reservoir.
                        fluid_source.deposit_blood(engine.state)
                    else:
                        fluid_source.deposit_unclassified(engine.state)
                k = str(destination); engine.state['fluid'][k] = engine.state['fluid'].get(k, 0.) + amount
                if hydrostatic_law:
                    hydrostatic.note_inflow(engine.state, destination, amount, 'blood')
                if flow is not None:
                    flow.record('deposit', 'fluid', 'wound' if source.get('kind') == 'modeled-vessel-wound'
                                else 'declared-source', None, destination, amount)
                source['reservoirMm3'] = 0.
    # One bounded nearest-neighbor relaxation per microstep. A cell holds one
    # voxel-volume before overflow wets neighboring free cells. Boundary overflow
    # enters an explicit escaped reservoir; no unaccounted fluid disappears.
    if hydrostatic_law:
        # Fluid law revision 2 (surgical_fluid_hydrostatic) replaces relocation,
        # overflow and posture relaxation; the sources above are unchanged.
        hydrostatic.tick(engine, dt)
        if track_composition:
            fluid_source.clear_dry(engine.state)
        return
    occupancy = engine.occupancy(); capacity = engine.scene.voxel_mm3
    if world_state.active(engine) and not reference_paths.use_reference('fields') and world_state.field_laws(
            engine, occupancy, capacity, dt):
        # Stepping revision 2's resident arrays and native kernel ran the same
        # relocation, overflow, debris sum and relaxation (surgical_world_state).
        if track_composition:
            fluid_source.clear_dry(engine.state)
        return
    if reference_paths.use_reference('fields'):
        _relocate_reference(engine, occupancy, flow)
        _overflow_reference(engine, occupancy, capacity, flow)
    else:
        _relocate(engine, occupancy, flow)
        _overflow(engine, occupancy, capacity, flow)
    engine.state['debrisMm3'] = sum(engine.state['debris'].values())


    if 'patientPosition' in engine.state:
        from .surgical_position import relax_fluid
        relax_fluid(engine, dt)
    if track_composition:
        fluid_source.clear_dry(engine.state)


# The integer cells of the last fluid key sequence seen, reused while it is unchanged:
# (keys tuple, cells list, cells int64 array, every key is the canonical decimal of its cell).
_fluid_key_cache = [None]


def _fluid_cells(fluid):
    keys = tuple(fluid)
    cached = _fluid_key_cache[0]
    if cached is not None and cached[0] == keys:
        return cached
    cells = [int(k) for k in keys]
    canonical = all(type(k) is str and str(c) == k for c, k in zip(cells, keys))
    cached = (keys, cells, np.asarray(cells, dtype=np.int64), canonical)
    _fluid_key_cache[0] = cached
    return cached


def _relocate(engine, occupancy, flow):
    """``_relocate_reference`` with the key cells reused from the previous substep."""
    keys, _, cells, _ = _fluid_cells(engine.state['fluid']) if engine.state['fluid'] else ((), None, None, None)
    occupied_keys = (np.asarray(values_many(occupancy, cells)) != 0).tolist() if keys else []
    _relocate_keys(engine, keys, occupied_keys, flow)


def _relocate_reference(engine, occupancy, flow):
    keys = list(engine.state['fluid'])
    # The occupancy is fixed during this tick: one batched query gives each
    # key's value in the same order as the per-key form.
    occupied_keys = (np.asarray(occupancy[np.asarray([int(k) for k in keys], dtype=np.int64)]) != 0).tolist() if keys else []
    _relocate_keys(engine, keys, occupied_keys, flow)


def _relocate_keys(engine, keys, occupied_keys, flow):
    """Fluid inside material (a closed or moved cell) moves to an adjacent free cell or escapes."""
    for key, occupied_key in zip(keys, occupied_keys):
        if occupied_key:
            destination = _free_outlet(engine, int(key))
            amount = engine.state['fluid'].pop(key)
            if destination is None:
                engine.state['fluidEscapedMm3'] += amount
                if flow is not None: flow.record('escape', 'fluid', 'mixed', int(key), None, amount)
            else:
                dk = str(destination); engine.state['fluid'][dk] = engine.state['fluid'].get(dk, 0.) + amount
                if flow is not None: flow.record('deposit', 'fluid', 'mixed', None, destination, amount)


def _overflow_reference(engine, occupancy, capacity, flow):
    for key, amount in sorted(list(engine.state['fluid'].items()), key=lambda item: int(item[0])):
        cell = int(key); excess = max(0., engine.state['fluid'].get(key, 0.) - capacity)
        if not excess:
            continue  # Neither overflow nor boundary escape can occur.
        for neighbor in _neighbors(engine, cell):
            if not excess: break
            if occupancy[neighbor]: continue
            nk = str(neighbor)
            transfer = min(excess, max(0., capacity - engine.state['fluid'].get(nk, 0.)))
            if transfer:
                sediment = engine.state['debris'].get(key, 0.) * min(1., transfer / engine.state['fluid'][key])
                if sediment:
                    engine.state['debris'][key] -= sediment
                    engine.state['debris'][nk] = engine.state['debris'].get(nk, 0.) + sediment
                    if flow is not None:
                        flow.record('transfer' if occupancy[cell] == 0 else 'deposit', 'debris', 'debris',
                                    cell if occupancy[cell] == 0 else None, neighbor, sediment)
                engine.state['fluid'][nk] = engine.state['fluid'].get(nk, 0.) + transfer
                engine.state['fluid'][key] -= transfer; excess -= transfer
                if flow is not None:
                    flow.record('transfer' if occupancy[cell] == 0 else 'deposit', 'fluid', 'mixed',
                                cell if occupancy[cell] == 0 else None, neighbor, transfer)
        index = np.array(np.unravel_index(cell, engine.scene.shape))
        if excess and (np.any(index == 0) or np.any(index == np.array(engine.scene.shape) - 1)):
            sediment = engine.state['debris'].get(key, 0.) * min(1., excess / engine.state['fluid'][key])
            if sediment:
                engine.state['debris'][key] -= sediment
                engine.state['debrisEscapedMm3'] = engine.state.get('debrisEscapedMm3', 0.) + sediment
                if flow is not None: flow.record('escape', 'debris', 'debris', cell, None, sediment)
            engine.state['fluid'][key] -= excess; engine.state['fluidEscapedMm3'] += excess
            if flow is not None: flow.record('escape', 'fluid', 'mixed', cell, None, excess)


def _overflow(engine, occupancy, capacity, flow):
    """``_overflow_reference`` visiting only the keys that can hold excess, with one occupancy query.

    The reference walks every key of the snapshot in ascending cell order and
    acts only where the current volume exceeds the capacity. A key's volume
    changes during the walk only when it is the current key or receives a
    transfer, so the keys that can act are those over capacity at the start
    and later snapshot keys that received a transfer. They are visited from a
    heap in the same ascending order, with the same expressions in the same
    order; face neighbours come from integer strides in ``_neighbors``' order,
    and their occupancy from one batched query (a scalar lookup for any cell
    the query did not cover). Anything unusual (a non-canonical or
    out-of-grid key, a non-float volume) takes the reference walk.
    """
    fluid = engine.state['fluid']
    if not fluid:
        return
    keys, cells, array, canonical = _fluid_cells(fluid)
    shape = tuple(engine.scene.shape)
    if not canonical or len(shape) != 3 or set(map(type, fluid.values())) != {float}:
        return _overflow_reference(engine, occupancy, capacity, flow)
    X, Y, Z = (int(n) for n in shape)
    sy = Z; sx = Y * Z; size = X * sx
    hot = np.flatnonzero(np.fromiter(fluid.values(), dtype=np.float64, count=len(keys)) - capacity > 0)
    if not len(hot):
        return
    pending = sorted(array[hot].tolist())
    if pending[0] < 0 or pending[-1] >= size:
        return _overflow_reference(engine, occupancy, capacity, flow)
    start = np.asarray(pending, dtype=np.int64)
    i = start // sx; j = start // sy % Y; k = start % Z
    query = np.unique(np.concatenate([start, start[i > 0] - sx, start[i < X - 1] + sx, start[j > 0] - sy,
                                      start[j < Y - 1] + sy, start[k > 0] - 1, start[k < Z - 1] + 1]))
    occupied = dict(zip(query.tolist(), (np.asarray(values_many(occupancy, query)) != 0).tolist()))

    def filled(cell):
        value = occupied.get(cell)
        if value is None:
            value = occupied[cell] = bool(occupancy[cell])
        return value

    debris = engine.state['debris']
    get = fluid.get
    queued = set(pending); added = set()
    while pending:
        cell = heapq.heappop(pending)
        key = str(cell)
        excess = max(0., get(key, 0.) - capacity)
        if not excess:
            continue  # Neither overflow nor boundary escape can occur.
        i, rest = divmod(cell, sx); j, k = divmod(rest, sy)
        neighbors = []
        if i > 0: neighbors.append(cell - sx)
        if i < X - 1: neighbors.append(cell + sx)
        if j > 0: neighbors.append(cell - sy)
        if j < Y - 1: neighbors.append(cell + sy)
        if k > 0: neighbors.append(cell - 1)
        if k < Z - 1: neighbors.append(cell + 1)
        for neighbor in neighbors:
            if not excess: break
            if filled(neighbor): continue
            nk = str(neighbor)
            transfer = min(excess, max(0., capacity - get(nk, 0.)))
            if transfer:
                sediment = debris.get(key, 0.) * min(1., transfer / fluid[key])
                if sediment:
                    debris[key] -= sediment
                    debris[nk] = debris.get(nk, 0.) + sediment
                    if flow is not None:
                        free = not filled(cell)
                        flow.record('transfer' if free else 'deposit', 'debris', 'debris',
                                    cell if free else None, neighbor, sediment)
                if nk not in fluid:
                    added.add(nk)
                fluid[nk] = get(nk, 0.) + transfer
                fluid[key] -= transfer; excess -= transfer
                if flow is not None:
                    free = not filled(cell)
                    flow.record('transfer' if free else 'deposit', 'fluid', 'mixed',
                                cell if free else None, neighbor, transfer)
                if neighbor > cell and neighbor not in queued and nk not in added:
                    # A later snapshot key whose volume just rose: the reference visits it.
                    queued.add(neighbor); heapq.heappush(pending, neighbor)
        if excess and (i == 0 or j == 0 or k == 0 or i == X - 1 or j == Y - 1 or k == Z - 1):
            sediment = debris.get(key, 0.) * min(1., excess / fluid[key])
            if sediment:
                debris[key] -= sediment
                engine.state['debrisEscapedMm3'] = engine.state.get('debrisEscapedMm3', 0.) + sediment
                if flow is not None: flow.record('escape', 'debris', 'debris', cell, None, sediment)
            fluid[key] -= excess; engine.state['fluidEscapedMm3'] += excess
            if flow is not None: flow.record('escape', 'fluid', 'mixed', cell, None, excess)


def fixture_properties(labels):
    """Synthetic, declared properties for generated engineering fixtures only."""
    groups = {i: list(map(int, np.flatnonzero(labels.ravel() == i))) for i in range(1, 6)}
    return {'attachments': ([{'id': 'fixture-periosteal', 'kind': 'periosteal', 'cells': groups[1][:20]}] if groups[1] else []) +
            ([{'id': 'fixture-soft', 'kind': 'soft', 'cells': groups[2][:20]}] if groups[2] else []) +
            ([{'id': 'fixture-tumor', 'kind': 'tumor', 'cells': groups[3][:20], 'breakable': False}] if groups[3] else []),
            'boneAnchors': groups[1][:1], 'strands': [{'id': 'fixture-strand', 'cells': groups[5]}] if groups[5] else [],
            'bleedingSources': [{'id': 'fixture-leak', 'cell': groups[5][0], 'rateMm3PerSecond': 1., 'coagulationExposure': 2., 'patent': True}] if groups[5] else [],
            'functionalEvidence': [{'id': 'fixture-cortical-evidence', 'cell': groups[2][0], 'probe': 'cortical', 'result': 'synthetic positive', 'uncertainty': 'engineering fixture only'}] if groups[2] else []}


def validate_hold_motion(engine, key):
    """Prevent moving a forceps fragment through declared intact attachments."""
    if engine.state['slots'][key]['instrument'] == 'membrane_forceps':
        from .surgical_membrane_transport import validate_hold
        validate_hold(engine, key)
        return
    if engine.state['slots'][key]['instrument'] == 'bone_flap_holder':
        from .surgical_bone_transport import validate_hold
        validate_hold(engine, key)
        return
    if engine.state['slots'][key]['instrument'] != 'tumor_forceps': return
    if 'attachments' not in engine.scene.properties: raise ValueError('MISSING_ATTACHMENT_PROPERTIES')
    hold = engine.state['holds'][key]
    attached = [a for a in engine.scene.properties['attachments']
                if set(a['cells']) & set(hold['cells']) and a['id'] not in engine.state['separatedAttachments']]
    if attached and engine.state.get('toolMechanicsRevision') in (1, 2): raise ValueError('SEPARATE_ATTACHMENTS_BEFORE_DISPLACEMENT')
    if any(not a.get('breakable', False) for a in attached): raise ValueError('ATTACHMENT_PREVENTS_DISPLACEMENT')
    engine.state['separatedAttachments'] = sorted(set(engine.state['separatedAttachments']) | {a['id'] for a in attached})


def extract_at_exit(engine, key):
    """Evacuate only after checked fragment motion into source exterior.

    A conservative engineering exit is beyond one common face of the complete
    original occupied-anatomy bounding box, while remaining inside the grid.
    No force or biological detachment threshold is invented here.
    """
    if engine.state['slots'][key]['instrument'] == 'membrane_forceps':
        from .surgical_membrane_transport import extract
        return extract(engine, key)
    if engine.state['slots'][key]['instrument'] == 'bone_flap_holder':
        from .surgical_bone_transport import extract
        return extract(engine, key)
    state = engine.state; hold = state['holds'][key]
    cells = set(hold['cells']) - set(state['removed'])
    if not cells: raise ValueError('NO_RETAINED_FRAGMENT')
    if cells.intersection(getattr(engine, '_protected_ids', ())): raise ValueError('PROTECTED_STRUCTURE: fragment evacuation includes protected source membership')
    attached = [a for a in engine.scene.properties.get('attachments', [])
                if cells.intersection(a['cells']) and a['id'] not in state['separatedAttachments']]
    if attached: raise ValueError('SEPARATE_ATTACHMENTS_BEFORE_EXTRACTION')
    if not any(hold['offset']): raise ValueError('MOVE_FRAGMENT_THROUGH_EXIT_BEFORE_EXTRACTION')
    original = np.column_stack(np.unravel_index(sorted(cells), engine.scene.shape))
    destination = original + hold['offset']
    occupied = np.nonzero(engine.scene.labels)
    lo = np.array([v.min() for v in occupied]); hi = np.array([v.max() for v in occupied])
    if not any(np.all(destination[:, axis] < lo[axis]) or np.all(destination[:, axis] > hi[axis]) for axis in range(3)):
        raise ValueError('FRAGMENT_NOT_AT_SOURCE_EXTERIOR_EXIT')
    engine.occupancy()  # Same collision admission as the preceding moved state.
    state['removed'] = sorted(set(state['removed']) | cells)
    state['evacuatedForcepsMm3'] = state.get('evacuatedForcepsMm3', 0.) + len(cells)*engine.scene.voxel_mm3
    del state['holds'][key]; state['slots'][key]['grip'] = []
    return [{'kind': 'detached_extraction', 'cells': len(cells), 'volumeMm3': len(cells)*engine.scene.voxel_mm3,
             'exit': 'source-anatomy-bounds', 'checkedFragmentMotion': True}]


def finalize_action(engine):
    """Recompute bone connectivity once after an action that changed its kerf."""
    if 'cusaV3' in engine.state:
        from .surgical_cusa_v3 import reconcile_removed
        reconcile_removed(engine)
    if engine.state.pop('boneTopologyDirty', False): _bone_components(engine)


def _mesh_seam(engine, p, orientation, params):
    """Cut a retained mesh edge graph and record world-coordinate face seams.

    Faces are retained source identities; this is a connectivity seam, not a
    remeshed finite-element surface or physical opening displacement.
    """
    source = _source_geometry(engine)
    if source.get('topology') not in ('sheet', 'strand'): return 0
    if any(any(hold['offset']) for hold in engine.state['holds'].values()):
        raise ValueError('MESH_SEAM_ON_DISPLACED_GEOMETRY_UNSUPPORTED')
    scale = {'mm': 1., 'meter': 1000., 'micron': .001}.get(source.get('units'))
    if scale is None or source.get('frame') not in ('RAS+', 'LPS+'):
        raise ValueError('MESH_SEAM_REQUIRES_DECLARED_FRAME_UNITS')
    vertices = np.asarray(source['vertices'], float) * scale
    if source['frame'] == 'LPS+': vertices[:, :2] *= -1
    faces = source.get('faces', []); lines = source.get('lines', [])
    edges = {tuple(sorted((int(a), int(b)))) for a, b in lines}
    for face in faces:
        edges.update(tuple(sorted((int(face[i]), int(face[(i + 1) % 3])))) for i in range(3))
    local = orientation.inv().apply(vertices - p); crossed = {}; old = {tuple(e) for e in engine.state['meshCutEdges']}
    for a, b in sorted(edges):
        u, v = local[a], local[b]
        if not min(u[1], v[1]) <= 0 < max(u[1], v[1]): continue
        t = -u[1] / (v[1] - u[1]); point = u + t * (v - u)
        if abs(point[2]) > params['depthMm'] or np.linalg.norm(point[[0, 2]]) > params['radiusMm']: continue
        crossed[(a, b)] = (vertices[a] + t * (vertices[b] - vertices[a])).tolist()
    count = _record_edges(engine, 'meshCutEdges', crossed)
    for face_id, face in enumerate(faces):
        hits = [crossed[e] for e in crossed if set(e) <= set(face)]
        if len(hits) >= 2:
            seam = {'faceId': face_id, 'points': hits[:2], 'kind': 'retained_sheet_seam'}
            if seam not in engine.state['meshSeams']: engine.state['meshSeams'].append(seam)
    for edge, point in crossed.items():
        if edge not in old and source['topology'] == 'strand':
            engine.state['meshSeams'].append({'edge': list(edge), 'points': [point], 'kind': 'retained_strand_break'})
    return count


def _source_geometry(engine):
    """Case adapters retain mesh geometry under source.adapter."""
    source = engine.scene.source
    adapter = source.get('adapter')
    return adapter if isinstance(adapter, dict) and adapter.get('type') in ('mesh', 'surface_buffers') else source


def _current_points(engine, cells, *, owner_subset=False):
    """Blade geometry follows persistent source cells through lattice holds."""
    ids = list(cells)
    if engine.scene.properties.get('tissuePhysicsV2'):
        from .surgical_physics_v2 import raster
        if owner_subset:
            # Resolve the requested scenario destinations directly. The full
            # local raster preserves deformation validation and precedence.
            from .surgical_brain_shift import forward_pairs
            positions = dict(forward_pairs(engine, ids))
            positions.update(raster(engine, brain_shift='local'))
        else:
            positions = dict(raster(engine))
        points = engine.scene.points([positions.get(i, i) for i in ids])
        if engine.scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel'):
            from .surgical_glioma_materials import vessel_displacements
            from . import surgical_vessel_rods as rods
            motion = rods.source_points(engine, ids) if rods.enabled(engine) else {}
            displacement = {} if rods.enabled(engine) else vessel_displacements(engine)
            for index, cell in enumerate(ids):
                if cell in motion:
                    points[index] = motion[cell]
                elif cell in displacement:
                    points[index] = engine.scene.points([cell])[0] + displacement[cell]
        if engine.state.get('toolMechanicsRevision') not in (1, 2): return points
    else: points = engine.scene.points(ids)
    locations = {int(cell): index for index, cell in enumerate(ids)}
    for hold in [*engine.state['holds'].values(), *engine.state.get('detachedFragments', [])]:
        if 'target' in hold: continue
        offset = engine.scene.affine[:3, :3] @ np.asarray(hold['offset'], float)
        for cell in hold['cells']:
            if cell in locations: points[locations[cell]] += offset
    return points
