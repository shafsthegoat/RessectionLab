"""Finite single-piece topical strip on the declared operative material grid."""

import math

import numpy as np


REVISION = 2
WIDTH_MM = 1.8
THICKNESS_MM = .25
OUTER_MM = .60
SLOPE_MM = .55
CREST_MM = .50
LENGTH_MM = 2 * OUTER_MM + 2 * SLOPE_MM + CREST_MM
INITIAL_ANGLE = math.radians(65.)
# Assumed research material parameters. These are not product specifications.
VOLUME_MM3 = LENGTH_MM * WIDTH_MM * THICKNESS_MM
DENSITY_KG_PER_M3 = 900.
FRICTION = .70
CLAMP_STIFFNESS_N_PER_MM = .32
CLAMP_INDENTATION_MM = .015
PRESS_FORCE_N = .003
PRESS_DWELL_SECONDS = .20
EPSILON_MM = 1.e-7


def basis(scene):
    axes = scene.affine[:3, :3] / scene.spacing
    if not np.allclose(axes.T @ axes, np.eye(3), atol=1.e-8):
        raise ValueError('FIELD_SHEET_REQUIRES_ORTHOGONAL_GRID')
    return axes


def sections(base, axes, angle):
    """Five sections of one strip. Boxes conservatively bound the finite creases."""
    long_axis, cross_axis, outward = axes.T
    half_width = WIDTH_MM / 2
    half_thickness = THICKNESS_MM / 2
    plane = np.asarray(base) + half_thickness * outward
    if angle == 0.:
        return [('flat', plane, axes, np.array([LENGTH_MM/2, half_width, half_thickness]))]
    span, rise = SLOPE_MM * math.cos(angle), SLOPE_MM * math.sin(angle)
    result = [('crest', plane + rise * outward, axes, np.array([CREST_MM/2, half_width, half_thickness]))]
    for side in (-1, 1):
        sloped = math.cos(angle)*long_axis - side*math.sin(angle)*outward
        orientation = np.column_stack((sloped, cross_axis, np.cross(sloped, cross_axis)))
        lower = plane + side*(CREST_MM/2 + span)*long_axis
        result.append(('slope', plane + side*(CREST_MM/2 + span/2)*long_axis + rise/2*outward,
                       orientation, np.array([SLOPE_MM/2, half_width, half_thickness])))
        result.append(('outer', lower + side*OUTER_MM/2*long_axis, axes,
                       np.array([OUTER_MM/2, half_width, half_thickness])))
    return result


def base_position(engine, obj):
    if obj['status'] == 'carried':
        return np.asarray(obj['positionMm'])
    from .surgical_field_dressing import retained_points
    anchor = obj['sourceCell']
    point = retained_points(engine, [anchor]).get(anchor)
    if point is None:
        return np.asarray(obj['positionMm'])
    return point + .5 * engine.scene.affine[:3, 2]


def parts(engine, obj):
    return [(center, axes, half) for _, center, axes, half in
            sections(base_position(engine, obj), basis(engine.scene), obj['pleatAngleRad'])]


def view(engine, obj):
    return [{'centerRasMm': center.tolist(), 'axesRas': axes.tolist(), 'halfExtentsMm': half.tolist()}
            for center, axes, half in parts(engine, obj)]


def blocked_columns(engine, obj, origins, direction):
    """Actual finite-box intersections with outward RAS half-lines."""
    origins = np.asarray(origins, dtype=float)
    direction = np.asarray(direction, dtype=float)
    blocked = np.zeros(len(origins), dtype=bool)
    for center, axes, half in parts(engine, obj):
        position = (origins-center) @ axes
        ray = direction @ axes
        transverse = abs(ray) <= EPSILON_MM
        eligible = (abs(position[:, transverse]) <= half[transverse]+EPSILON_MM).all(axis=1)
        if not (~transverse).any():
            continue
        near = (-half[~transverse]-position[:,~transverse])/ray[~transverse]
        far = (half[~transverse]-position[:,~transverse])/ray[~transverse]
        start = np.minimum(near,far).max(axis=1)
        end = np.maximum(near,far).min(axis=1)
        blocked |= eligible & (end >= np.maximum(0.,start)-EPSILON_MM)
    return blocked


def capsule_gap(part, box):
    """Signed distance from a capsule to a finite box."""
    a,b,radius,_ = part
    center,axes,half = box
    start,end = (np.asarray(a)-center) @ axes,(np.asarray(b)-center) @ axes
    vector = end-start
    stations = {0.,1.}
    for i, component in enumerate(vector):
        if abs(component) > 1.e-12:
            for limit in (-half[i],half[i]):
                t = float((limit-start[i])/component)
                if 0. < t < 1.:
                    stations.add(t)
    stations = sorted(stations)

    def squared(t):
        point = start+t*vector
        difference = point-np.clip(point,-half,half)
        return difference @ difference

    best = min(map(squared, stations))
    for lo,hi in zip(stations,stations[1:]):
        middle = (lo+hi)/2
        difference = start+middle*vector
        moving = vector * (abs(difference)>half)
        scale = moving @ moving
        if scale > 0.:
            outside = difference-np.clip(difference,-half,half)
            best = min(best, squared(np.clip(middle-(moving @ outside)/scale,lo,hi)))
    return float(math.sqrt(best)-radius)


def intersects_occupied(engine, box, support_plane=None):
    """Separating axes against the occupied unit cells of the working grid."""
    center, axes, half = box
    scene = engine.scene
    grid_axes = basis(scene)
    local = scene.inverse[:3,:3] @ center + scene.inverse[:3,3]
    rotation = grid_axes.T @ axes
    extent = (abs(rotation) @ half)/scene.spacing
    lo = np.floor(local-extent+.5).astype(int)
    hi = np.ceil(local+extent+.5).astype(int)
    shape = np.asarray(scene.shape)
    if np.any(lo<0) or np.any(hi>shape):
        # Exterior travel above the head is part of the normal instrument lane.
        if np.any(lo[:2]<0) or np.any(hi[:2]>shape[:2]) or lo[2]<0:
            return True
        hi[2] = min(hi[2],shape[2])
        lo[2] = min(lo[2],shape[2])
    if np.any(hi<=lo):
        return False
    cells = np.indices(hi-lo).reshape(3,-1).T+lo
    if support_plane is not None:
        cells = cells[cells[:,2]+.5 > support_plane+EPSILON_MM]
    ids = np.ravel_multi_index(cells.T, scene.shape)
    solid = cells[engine.occupancy()[ids]!=0]
    if not len(solid):
        return False
    unit = np.eye(3)
    directions = np.vstack((unit, rotation.T, np.cross(unit[:,None], rotation.T[None]).reshape(-1,3)))
    lengths = np.linalg.norm(directions,axis=1)
    directions = directions[lengths>1.e-12] / lengths[lengths>1.e-12,None]
    limit = abs(directions) @ (scene.spacing/2) + abs(directions @ rotation) @ half
    separation = abs(((solid-local)*scene.spacing) @ directions.T)
    return bool((separation < limit-EPSILON_MM).all(axis=1).any())


def retention_margin(normal_n, friction, angle, acceleration_mm_per_s2):
    """Vertical static friction capacity less finite stock and acceleration load."""
    mass = DENSITY_KG_PER_M3 * VOLUME_MM3 * 1.e-9
    useful = 2*normal_n*(friction*math.sin(angle)-math.cos(angle))
    return useful-mass*(9.80665+abs(acceleration_mm_per_s2)*.001)


def check_layout(engine, obj, base, angle, *, previous_base=None, previous_angle=None):
    """Cover the actual short rigid transfer or the angular flattening interval."""
    from .surgical_operative_exposure import object_envelopes
    scene = engine.scene
    axes = basis(scene)
    lower = np.asarray(base) if previous_base is None else previous_base
    before = angle if previous_angle is None else previous_angle
    plane = min((scene.inverse[:3,:3] @ position + scene.inverse[:3,3])[2] for position in (lower,base))
    if before != angle:
        # Maximum rotation and horizontal translation of the crease sections.
        middle = (before+angle)/2
        amount = (SLOPE_MM+THICKNESS_MM)*abs(before-angle)/2
        boxes = [(center,orientation,half+amount) for _,center,orientation,half in sections(base,axes,middle)]
    else:
        boxes = []
        for _,center,orientation,half in sections((np.asarray(base)+lower)/2,axes,angle):
            # The short swept extrusions are axis-aligned in the working grid.
            expanded = abs(axes.T @ orientation) @ half + abs(axes.T @ (base-lower))/2
            boxes.append((center,axes,expanded))
    obstacles = [part for other in engine.state['operativeExposureV1']['objects']
                 if other is not obj and other['status'] != 'retrieved' for part in object_envelopes(engine,other)]
    for box in boxes:
        if intersects_occupied(engine,box,support_plane=plane):
            raise ValueError('FIELD_SHEET_PATH_OCCUPIED')
        if any(capsule_gap(part,box)<-EPSILON_MM for part in obstacles):
            raise ValueError('FIELD_SHEET_FIXTURE_COLLISION')
        if engine._protected_ids:
            center,_,half = box
            if len(engine.protection.capsule_hits(center,center,float(np.linalg.norm(half)),positions=engine._positions())):
                raise ValueError('PROTECTED_STRUCTURE: topical sheet reaches guarded material')


def tool_boxes_clear(capsules, boxes, *, allowable_working_indentation=0.):
    for part in capsules:
        allowed = allowable_working_indentation if part[3]=='working' else 0.
        for box in boxes:
            if capsule_gap(part,box)<-allowed-EPSILON_MM:
                return False
    return True


def exposed_contact(engine, obj, *, full_strip=True):
    """Area of the strip on verified outward source faces, never through a wall."""
    from .surgical_field_dressing import _raster_cells, retained_points
    scene = engine.scene
    anchor = obj['sourceCell']
    anchor_point = retained_points(engine,[anchor]).get(anchor)
    if anchor_point is None:
        return {}
    plane = scene.inverse[:3,:3] @ (anchor_point+.5*scene.affine[:3,2]) + scene.inverse[:3,3]
    spacing = scene.spacing
    k = int(np.rint(plane[2]-.5))
    if not 0<=k<scene.shape[2]-1 or abs(k+.5-plane[2])>EPSILON_MM:
        return {}
    lengths = [(0.,LENGTH_MM)] if full_strip else [
        (side*(CREST_MM/2+SLOPE_MM*math.cos(obj['pleatAngleRad'])+OUTER_MM/2), OUTER_MM) for side in (-1,1)]
    occupancy = engine.occupancy()
    contact = {}
    for offset, length in lengths:
        x,y = plane[:2]*spacing[:2] + [offset,0.]
        for i in range(max(0,math.floor((x-length/2)/spacing[0]+.5)),min(scene.shape[0],math.ceil((x+length/2)/spacing[0]+.5))):
            for j in range(max(0,math.floor((y-WIDTH_MM/2)/spacing[1]+.5)),min(scene.shape[1],math.ceil((y+WIDTH_MM/2)/spacing[1]+.5))):
                area = max(0.,min(x+length/2,(i+.5)*spacing[0])-max(x-length/2,(i-.5)*spacing[0])) * max(
                    0.,min(y+WIDTH_MM/2,(j+.5)*spacing[1])-max(y-WIDTH_MM/2,(j-.5)*spacing[1]))
                if area <= EPSILON_MM:
                    continue
                cell = int(np.ravel_multi_index((i,j,k), scene.shape))
                if occupancy[cell+1] != 0:
                    continue
                owners = sorted(occupancy.material_ids([cell]))
                if len(owners)!=1:
                    continue
                owner = owners[0]
                material = engine.by_label[int(scene.labels.flat[owner])]['material']
                if material not in ('soft_tissue','tumor') or owner in engine._protected_ids or owner in engine._operative_body_for_cell:
                    continue
                if _raster_cells(engine, [owner])[0] == cell:
                    contact[owner] = contact.get(owner,0.)+area
    return contact
