"""A single retained haemostatic dressing delivered by closed forceps to an observed outward-facing wall."""
import numpy as np
from scipy.spatial.transform import Rotation

from . import surgical_operative_exposure as exposure
from . import surgical_topical_sheet as sheet
from .surgical_motion import envelopes, pair_conflict
from .surgical_resection_assessment import _field_columns, _visible_field

REVISION = 1


def site(engine, *, allow_outstanding=False):
    """Last actually seen face. Availability says nothing about flow or what tissue lies there."""
    if not engine._operative or 'vesselBleedingV1' not in engine.scene.properties or not exposure._access(engine):
        return None
    if not allow_outstanding and exposure._outstanding(engine, 'hemostat'):
        return None
    index = engine.state.get('lastSurfaceFluidInspection')
    if index is None:
        return None
    row = engine.state['observations'][index]
    if row.get('fieldOpticsRevision') != 2 or row['after']['surfaceRasMm'] is None:
        return None
    from .surgical_exterior import plane
    scene = engine.scene
    face = np.asarray(row['after']['surfaceRasMm']) + .5 * scene.affine[:3, 2]
    exterior, outward = plane(scene)
    lateral = scene.affine[:3, 0] / scene.spacing[0]
    orientation = Rotation.from_matrix(np.column_stack((lateral, np.cross(-outward, lateral), -outward)))
    # Same assumed 15 mm exterior stand-off used by the two parked hand poses.
    staging = face + outward * (max(0., (exterior - face) @ outward) + 15.)
    return {'observationIndex': index, 'faceRasMm': face.tolist(),
            'approachPose': {'position': staging.tolist(), 'quaternion': orientation.as_quat().tolist()}}


def validate(engine, action):
    from . import surgical_cavity_lining as lining
    revision = action.get('fieldDressingRevision')
    covering = type(revision) is int and revision in lining.REVISIONS
    expected = {'slot', 'operation', 'duration', 'pose', 'fieldDressingRevision', 'fieldObservationIndex'}
    if (set(action) != (expected | {'sheetAreaMm2'} if covering else expected)
            or action['operation'] != 'apply' or type(action['fieldDressingRevision']) is not int
            or action['fieldDressingRevision'] not in (REVISION, sheet.REVISION, *lining.REVISIONS)
            or type(action['fieldObservationIndex']) is not int
            or type(action['duration']) not in (int, float)):
        raise ValueError('INVALID_FIELD_DRESSING_ACTION')
    if covering:
        lining.validate(engine, action)
    observed = site(engine, allow_outstanding=covering)
    if observed is None or observed['observationIndex'] != action['fieldObservationIndex']:
        raise ValueError('FIELD_DRESSING_REQUIRES_AVAILABLE_MATERIAL_AND_INSPECTED_FACE')
    hand = engine.state['slots'][action['slot']]
    if (hand['instrument'] != 'dressing_forceps' or engine.parameters(hand)['jawOpeningMm'] > .5
            or any(s['active'] for s in engine.state['slots'].values())
            or hand['grip'] or exposure.holding(engine, action['slot']) or action['slot'] in engine.state['holds']):
        raise ValueError('FIELD_DRESSING_REQUIRES_EMPTY_INACTIVE_CLOSED_FORCEPS')
    if action['fieldDressingRevision']==sheet.REVISION:
        if action['duration'] < 1. or any(slot['inserted'] for key,slot in engine.state['slots'].items() if key!=action['slot']):
            raise ValueError('FIELD_SHEET_REQUIRES_FINITE_TIME_AND_OTHER_HAND_WITHDRAWN')


def _outward(engine):
    return engine.scene.affine[:3, 2] / engine.scene.spacing[2]


def _raster_cells(engine, cells):
    """Source centres in the composed occupancy raster, including carried pieces."""
    from .surgical_brain_shift import active_map
    scene = engine.scene
    sources = np.asarray(cells, dtype=np.int64)
    shift = active_map(engine)
    targets = sources.copy() if shift is None else shift.forward(sources).copy()
    field = engine.state.get('deformation', {})
    local = [i for i, source in enumerate(sources) if str(source) in field]
    if local:
        affected = sources[local]
        ijk = np.column_stack(np.unravel_index(affected, scene.shape))
        offsets = [field[str(source)] for source in affected]
        if shift is None:
            # Match raster()'s matrix-vector evaluation near rounding boundaries.
            moved = ijk + [scene.inverse[:3, :3] @ delta for delta in offsets]
        else:
            moved = ijk + np.asarray(offsets) @ scene.inverse[:3, :3].T + shift.displacement_vox(affected)
        targets[local] = np.ravel_multi_index(np.rint(moved).astype(int).T, scene.shape)
    for hold in (*engine.state['holds'].values(), *engine.state.get('detachedFragments', ())):
        if 'target' in hold:
            continue
        carried = np.isin(sources, hold['cells'])
        if carried.any():
            ijk = np.column_stack(np.unravel_index(sources[carried], scene.shape)) + hold['offset']
            targets[carried] = np.ravel_multi_index(ijk.T, scene.shape)
    if engine._operative and any(c in engine._operative_body_for_cell for c in sources):
        moved = dict(exposure.moved(engine))
        targets = [moved.get(c, t) for c, t in zip(sources, targets)]
    return targets


def retained_points(engine, cells):
    """Retained occupied centres, with missing support left unavailable for coverage or drawing."""
    scene = engine.scene
    removed = set(engine.state['removed'])
    retained = [int(c) for c in cells if c not in removed and scene.labels.flat[c]]
    if not retained:
        return {}
    points = dict(zip(retained, scene.points(_raster_cells(engine, retained))))
    # Continuous mobile vessel geometries use their accepted physical centres.
    vessels = [c for c in retained if engine.by_label[int(scene.labels.flat[c])]['material'] == 'vessel']
    if vessels and scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel'):
        from . import surgical_vessel_rods as rods
        if rods.enabled(engine):
            points.update(rods.source_points(engine, vessels))
        else:
            from .surgical_glioma_materials import vessel_displacements
            deltas = vessel_displacements(engine)
            for c in vessels:
                if c in deltas:
                    points[c] = scene.points([c])[0] + deltas[c]
    return points


def position(engine, obj):
    if obj.get('fieldDressingRevision')==sheet.REVISION:
        return sheet.base_position(engine,obj)
    from . import surgical_cavity_lining as lining
    if obj.get('fieldDressingRevision') in lining.REVISIONS:
        return lining.position(engine, obj)
    source = obj['sourceCell']
    if source in engine.state['removed'] or any(source in hold.get('cells', ()) and 'target' not in hold
                                                for hold in (*engine.state['holds'].values(),
                                                             *engine.state.get('detachedFragments', ()))):
        raise ValueError('FIELD_DRESSING_RETAINED_SUPPORT_DISRUPTED')
    return retained_points(engine, [source])[source] + np.asarray(obj['anchorOffsetRasMm'])


def check_loaded_step(engine, key, end):
    """Sweep the actual dressing in addition to the instrument, including the protected domain."""
    radius = engine.__dict__.get('_field_dressing_radius', exposure.HEMOSTAT_RADIUS_MM)
    offset = radius * _outward(engine)
    start = np.asarray(engine.state['slots'][key]['position']) + offset
    end = end + offset
    # A sphere exactly tangent to the outside face is seated, not penetrating.
    if engine.touched(start, end, radius - 1.e-6):
        raise ValueError('FIELD_DRESSING_PATH_OCCUPIED')
    if engine._protected_ids and len(engine.protection.capsule_hits(start, end, radius, positions=engine._positions())):
        raise ValueError('PROTECTED_STRUCTURE: dressing reaches guarded material')
    swept = [(start, end, radius, 'fixture')]
    for obj in engine.state['operativeExposureV1']['objects']:
        if obj['status'] != 'retrieved' and pair_conflict(swept, exposure.object_envelopes(engine, obj)):
            raise ValueError('FIELD_DRESSING_FIXTURE_COLLISION')
    for other, slot in engine.state['slots'].items():
        if other != key and slot['inserted'] and pair_conflict(swept, envelopes(engine.tools[slot['instrument']],
                engine.parameters(slot), slot['position'], slot['quaternion'])):
            raise ValueError('FIELD_DRESSING_OTHER_HAND_COLLISION')


def _support(engine, key, observation):
    scene = engine.scene
    columns, center = _field_columns(scene, observation['aimRasMm'])
    current = _visible_field(engine, columns, center, hardware=True, ignored_hand=key)
    if current['surfaceRasMm'] is None or current['surfaceRasMm'] != observation['after']['surfaceRasMm']:
        raise ValueError('FIELD_DRESSING_WALL_CHANGED_OR_OBSCURED')
    ijk = np.rint(scene.inverse[:3, :3] @ current['surfaceRasMm'] + scene.inverse[:3, 3]).astype(int)
    raster = int(np.ravel_multi_index(ijk, scene.shape))
    sources = engine.occupancy().material_ids([raster])
    if (not sources or any(engine.by_label[int(scene.labels.flat[c])]['material'] not in ('soft_tissue','tumor')
                           or c in engine._protected_ids or c in engine._operative_body_for_cell for c in sources)):
        raise ValueError('FIELD_DRESSING_UNSUPPORTED_WALL')
    # A raster hole filled from a neighbour does not supply a unique physical anchor.
    ordered = sorted(sources)
    return next((c for c, target in zip(ordered, _raster_cells(engine, ordered)) if target == raster), None)


def apply(engine, action, duration, points, check):
    from .surgical_exterior import require_exterior
    key = action['slot']
    hand = engine.state['slots'][key]
    require_exterior(engine, key, hand)
    row = engine.state['observations'][action['fieldObservationIndex']]
    from . import surgical_cavity_lining as lining
    covering = action['fieldDressingRevision'] in lining.REVISIONS
    face = np.asarray(site(engine, allow_outstanding=covering)['faceRasMm'])
    pose = points[0]
    outward = _outward(engine)
    direction = np.asarray(hand['position']) - face
    tip = Rotation.from_quat(pose['quaternion'])
    if (np.linalg.norm(np.asarray(pose['position']) - face) > 1.e-5 or direction @ outward < 0
            or np.linalg.norm(direction - (direction @ outward) * outward) > 1.e-5
            or (tip * Rotation.from_quat(hand['quaternion']).inv()).magnitude() > 1.e-5
            or np.linalg.norm(tip.apply([0, 0, 1]) + outward) > 1.e-5):
        raise ValueError('FIELD_DRESSING_ALIGN_CLOSED_FORCEPS_OVER_INSPECTED_FACE')
    anchor = _support(engine, key, row)
    if anchor is None:
        raise ValueError('FIELD_DRESSING_REQUIRES_RETAINED_SUPPORT')
    if action['fieldDressingRevision']==sheet.REVISION:
        return _apply_sheet(engine, key, duration, face, anchor, check)
    if covering:
        return lining.apply(engine, action, duration, points, check, face=face, anchor=anchor, row=row)
    injury_start = len(engine.state.get('injuryV1', {}).get('events', ()))
    ordinary = {k:v for k,v in action.items() if k not in ('fieldDressingRevision','fieldObservationIndex')}
    engine._field_dressing_hand = key
    try:
        result = engine._execute(ordinary, duration, points, check=check)
        if result['status'] != 'accepted':
            raise ValueError(result.get('reason') or 'FIELD_DRESSING_STROKE_BLOCKED')
        check_loaded_step(engine, key, face)
    finally:
        del engine._field_dressing_hand
    if (len(engine.state.get('injuryV1', {}).get('events', ())) != injury_start
            or _support(engine, key, row) != anchor):
        raise ValueError('FIELD_DRESSING_STROKE_INJURED_OR_CHANGED_SUPPORT')
    hand = engine.state['slots'][key]
    jaws = [(a,b,r) for a,b,r,part in envelopes(engine.tools[hand['instrument']], engine.parameters(hand),
                                                 hand['position'], hand['quaternion']) if part == 'working']
    contacts = set().union(*engine.touched_many(jaws))
    if anchor not in contacts:
        raise ValueError('FIELD_DRESSING_REQUIRES_ACTUAL_JAW_CONTACT')
    radius = exposure.HEMOSTAT_RADIUS_MM
    seated = face + outward * radius
    events = exposure._place_object(engine, 'field', 'hemostat', seated, cell=anchor, intended=True)
    obj = engine.state['operativeExposureV1']['objects'][-1]
    obj.update(fieldDressingRevision=REVISION, fieldObservationIndex=action['fieldObservationIndex'],
               anchorOffsetRasMm=((.5 * engine.scene.spacing[2] + radius) * outward).tolist())
    result['events'].extend(events)
    return result


def _apply_sheet(engine, key, duration, face, anchor, check):
    """Deliver, release and press the same piece through checked physical steps."""
    from math import ceil, cos, sin
    from .surgical_engine import _checked_operation

    slot = engine.state['slots'][key]
    tool = engine.tools[slot['instrument']]
    quaternion = np.asarray(slot['quaternion'])
    axes = sheet.basis(engine.scene)
    outward = axes[:,2]
    exterior = np.asarray(slot['position'])
    elapsed = duration-sheet.PRESS_DWELL_SECONDS
    injury_start = len(engine.state.get('injuryV1',{}).get('events',()))
    events = []

    def tool_parts(at, jaw):
        return envelopes(tool, {**engine.parameters(slot),'jawOpeningMm':jaw}, at, quaternion)

    initial_angle = sheet.INITIAL_ANGLE
    radius = max(r for _,_,r,part in tool_parts(exterior,0.) if part=='working')
    offset = sheet.THICKNESS_MM + radius + .01
    start_base = exterior-offset*outward
    stock = sheet.sections(start_base, axes, initial_angle)
    stock_boxes = [entry[1:] for entry in stock]
    slopes = [entry[1:] for entry in stock if entry[0]=='slope']

    def purchase(jaw):
        return [min(sheet.capsule_gap(part,box) for box in slopes)
                for part in tool_parts(exterior,jaw) if part[3]=='working']

    low,high = 0.,3.
    if len(slopes)!=2 or len(purchase(low))!=2 or min(purchase(high))<=0.:
        raise ValueError('FIELD_SHEET_REQUIRES_OPPOSED_ACTUAL_WORKING_JAWS')
    for _ in range(30):
        mid = (low+high)/2
        if min(purchase(mid)) < 0.:
            low = mid
        else:
            high = mid
    clasp = high-2*sheet.CLAMP_INDENTATION_MM/max(sin(initial_angle),.1)
    clamp_parts = tool_parts(exterior,clasp)
    working = [part for part in clamp_parts if part[3]=='working']
    offsets = [(part[1]-exterior) @ axes[:,0] for part in working]
    indent = -max(purchase(clasp))
    if (len(working)!=2 or offsets[0]*offsets[1]>=0. or not EPSILON<indent<.03
            or not sheet.tool_boxes_clear(clamp_parts,stock_boxes,allowable_working_indentation=.03)):
        raise ValueError('FIELD_SHEET_INSUFFICIENT_OPPOSED_PURCHASE')
    # Bounded eased transfer includes the maximum allowed acceleration.
    target = face+offset*outward
    distance = float(np.linalg.norm(exterior-target))
    acceleration = 6*distance/(.45*elapsed)**2
    margin = sheet.retention_margin(indent*sheet.CLAMP_STIFFNESS_N_PER_MM,sheet.FRICTION,initial_angle,acceleration)
    if margin<=0.:
        raise ValueError('FIELD_SHEET_INSUFFICIENT_RETENTION_LOAD')
    opened = high+.2
    objects = engine.state[exposure.PROPERTY]['objects']
    identifier = f'hemostat-{len(objects)+1}'
    obj = {'id':identifier, 'kind':'hemostat', 'body':'field', 'status':'carried', 'heldBy':key,
           'sourceCell':int(anchor), 'positionMm':start_base.tolist(), 'fieldDressingRevision':sheet.REVISION,
           'fieldObservationIndex':action_observation_index(engine), 'pleatAngleRad':initial_angle,
           'pressDwellSeconds':0.}

    def drive(to, opening, seconds, mode, *, angle=None, moving=False):
        start = np.asarray(slot['position'])
        angle_start = obj['pleatAngleRad']
        jaw = float(engine.parameters(slot)['jawOpeningMm'])
        travel = float(np.linalg.norm(to-start))
        increment = min(.3,float(engine.scene.spacing.min())/3)
        count = max(1,ceil(seconds/.1),ceil((1.5 if moving else 1.)*travel/increment),ceil(abs(opening-jaw)/.15))
        if angle is not None:
            count = max(count,ceil(abs(angle-angle_start)/.05))
        for step in range(1,count+1):
            if check is not None:
                _checked_operation(check)
            t = step/count
            distance_fraction = t*t*(3-2*t) if moving else t
            pos = start + distance_fraction*(to-start)
            aperture = jaw + t*(opening-jaw)
            old_aperture = float(engine.parameters(slot)['jawOpeningMm'])
            slot['parameters']['jawOpeningMm'] = aperture
            previous_base = np.asarray(obj['positionMm'])
            old_angle = obj['pleatAngleRad']
            if mode == 'carrying':
                offset_base = pos-offset*outward
                sheet.check_layout(engine,obj,offset_base,initial_angle,previous_base=previous_base)
                obj['positionMm'] = offset_base.tolist()
            elif angle is not None:
                new_angle = angle_start + t*(angle-angle_start)
                base = sheet.base_position(engine,obj)
                pos = base+(sheet.THICKNESS_MM + sheet.SLOPE_MM*sin(new_angle)+radius)*outward
                sheet.check_layout(engine,obj,base,new_angle,previous_angle=old_angle)
                obj['pleatAngleRad'] = new_angle
            if obj['status']!='carried':
                if not sheet.tool_boxes_clear(tool_parts(pos,aperture),sheet.parts(engine,obj),allowable_working_indentation=EPSILON):
                    raise ValueError('FIELD_SHEET_INSTRUMENT_COLLISION')
            engine._operative_prior_jaw = (key, old_aperture)
            try:
                events.extend(engine._substep(key,'apply',pos,quaternion,True,seconds/count))
            finally:
                engine.__dict__.pop('_operative_prior_jaw',None)
            if len(engine.state.get('injuryV1',{}).get('events',()))!=injury_start:
                raise ValueError('FIELD_SHEET_TRANSITION_INJURED_TISSUE')
            if obj['status']!='carried':
                current = sheet.exposed_contact(engine,obj,full_strip=obj['pleatAngleRad']==0.)
                if anchor not in current and obj['pleatAngleRad']==0. or sum(current.values()) < 1.:
                    raise ValueError('FIELD_SHEET_LOST_SUPPORT')

    engine._field_sheet_hand = key
    try:
        # The material is staged in the exterior. The checked jaw starts to
        # carry it only after both working contacts provide finite purchase.
        drive(exterior,opened,.075*elapsed,'staging')
        drive(exterior,clasp,.075*elapsed,'staging')
        objects.append(obj)
        events.append({'kind':'exposure_object_grasped','body':'field','objectId':identifier})
        drive(target,clasp,.45*elapsed,'carrying',moving=True)
        if np.linalg.norm(sheet.base_position(engine,{**obj,'status':'placed'})-face)>EPSILON:
            raise ValueError('FIELD_SHEET_WALL_CHANGED')
        if sum(sheet.exposed_contact(engine,obj,full_strip=False).values()) < 1.:
            raise ValueError('FIELD_SHEET_REQUIRES_SUPPORTED_HANDOFF')
        # Opening from a verified finite purchase may start with a small
        # normal indentation. Caps separate while the material is seated.
        drive(target,opened,.075*elapsed,'handoff')
        obj.update(status='placed',heldBy=None,positionMm=face.tolist())
        events.append({'kind':'exposure_object_supported','body':'field','objectId':identifier})
        retreat = face+4*outward
        drive(retreat,opened,.075*elapsed,'retreat')
        drive(retreat,0.,.05*elapsed,'reclose')
        press_start = face+(sheet.THICKNESS_MM+sheet.SLOPE_MM*sin(initial_angle)+radius)*outward
        drive(press_start,0.,.10*elapsed,'approach')
        drive(face+(sheet.THICKNESS_MM+radius)*outward,0.,.10*elapsed,'press',angle=0.)
        drive(np.asarray(slot['position']),0.,sheet.PRESS_DWELL_SECONDS,'dwell',angle=0.)
        obj.update(status='intended-retained',pressDwellSeconds=sheet.PRESS_DWELL_SECONDS)
        events.append({'kind':'exposure_object_placed','body':'field','objectId':identifier,'objectKind':'hemostat'})
    finally:
        engine.__dict__.pop('_field_sheet_hand',None)
    return {'status':'accepted','reason':None,'completedFraction':1.,'events':events}


EPSILON = sheet.EPSILON_MM


def action_observation_index(engine):
    return engine.state['lastSurfaceFluidInspection']
