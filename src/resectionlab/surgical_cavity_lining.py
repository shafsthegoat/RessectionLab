"""Opt-in conforming haemostatic lining and pressed cottonoid patty for a resection cavity.

New field dressing revisions, used only when an action declares them:

* ``fieldDressingRevision: 3`` delivers one rolled haemostatic sheet of a
  declared area (``sheetAreaMm2``) with closed dressing forceps to an inspected
  bed face. It is counted as intended-retained. The tissue beneath it is
  UNKNOWN to the operator. It does not hide liquid that pools on top of it.
* ``fieldDressingRevision: 5`` places one counted cottonoid patty of a declared
  area the same way. It presses the covered surface until it is retrieved.
* ``fieldDressingRevision: 4`` is the superseded patty law: it walked the wall
  from cell to cell and could cross a thin septum into a separate tunnel. It is
  kept only so episodes recorded with it replay exactly; new work uses 5.

Revisions 3 and 5 spread only through open space. From the delivery face the
material is pushed through the vacated (removed) cells, 6-connected, no
further than ``COVER_REACH_MM`` along that open path. A wall cell (retained
soft tissue or tumour) is covered only when it is face-adjacent to a reached
vacant cell, deepest first, until the declared area is laid. A covered cell
presses only its own ooze faces, so a sheet in one tunnel never acts across
solid tissue on another.

Tumour-bed ooze under a lining or a pressed patty decays with the time
constants below and stops once its active area falls under ``STOP_FRACTION``
of its exposed face area. Every constant is assumed-research. Cells are
source cells, so coverage moves with the tissue. Without these revisions no
state, identity or law changes.
"""
from __future__ import annotations

import hashlib
import heapq
import math

import numpy as np

LINING = 3
PATTY_WALK = 4
PATTY = 5
PATTIES = (PATTY_WALK, PATTY)
REVISIONS = (LINING, PATTY_WALK, PATTY)
ASSUMED = 'assumed-research'
# assumed-research: a rolled sheet carried through the corridor by closed forceps.
LINING_ROLLED_RADIUS_MM = 1.25
# assumed-research: a folded patty carried by closed forceps (the stock cottonoid sphere).
PATTY_FOLDED_RADIUS_MM = 1.45
# assumed-research: a patty pressed flat on the bed is about 1 mm thick; its rigid envelope is that slab's half thickness.
PATTY_PRESSED_RADIUS_MM = .5
# assumed-research: stationary press after delivery.
PRESS_SECONDS = 1.
# assumed-research: declared area limits for material cut to size, up to a 51 x 76 mm (2 x 3 inch) sheet
# (a 1/2 x 1/2 inch patty is about 161 mm2).
MIN_AREA_MM2, MAX_AREA_MM2 = 4., 3870.
# assumed-research: how far forceps can push and lay material from the delivery face, measured along
# the open (vacated) path in face steps. Wall beyond it needs a second delivery.
COVER_REACH_MM = 30.
# assumed-research ooze decay time constants under each cover, in seconds. With the stop fraction
# below, a lined face stops after about 6 min, a pressed face after 6 min and a lined, pressed face after 3 min.
LINING_DECAY_SECONDS = 120.
TAMPONADE_DECAY_SECONDS = 120.
LINED_TAMPONADE_DECAY_SECONDS = 60.
# assumed-research: an ooze face whose active area falls under this fraction of its exposed area has stopped.
STOP_FRACTION = .05
PARAMETERS = {name: (value, ASSUMED) for name, value in (
    ('liningRolledRadiusMm', LINING_ROLLED_RADIUS_MM), ('pattyFoldedRadiusMm', PATTY_FOLDED_RADIUS_MM),
    ('pattyPressedRadiusMm', PATTY_PRESSED_RADIUS_MM),
    ('pressSeconds', PRESS_SECONDS), ('minAreaMm2', MIN_AREA_MM2), ('maxAreaMm2', MAX_AREA_MM2),
    ('coverReachMm', COVER_REACH_MM),
    ('liningDecaySeconds', LINING_DECAY_SECONDS), ('tamponadeDecaySeconds', TAMPONADE_DECAY_SECONDS),
    ('linedTamponadeDecaySeconds', LINED_TAMPONADE_DECAY_SECONDS), ('stopFraction', STOP_FRACTION))}
_NEIGHBOURS = np.array([(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) if a or b or c])
_FACES = np.array([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)])


def validate(engine, action):
    revision = action['fieldDressingRevision']
    area = action.get('sheetAreaMm2')
    if type(area) not in (int, float) or not math.isfinite(area) or not MIN_AREA_MM2 <= area <= MAX_AREA_MM2:
        raise ValueError('FIELD_COVER_REQUIRES_DECLARED_AREA')
    if action['duration'] < PRESS_SECONDS + .1:
        raise ValueError('FIELD_COVER_REQUIRES_TRAVEL_AND_PRESS_TIME')
    if any(slot['inserted'] for key, slot in engine.state['slots'].items() if key != action['slot']):
        raise ValueError('FIELD_COVER_REQUIRES_OTHER_HAND_WITHDRAWN')
    if revision in PATTIES and any(o['kind'] == 'cottonoid' and o.get('fieldDressingRevision') in PATTIES
                                   and o['status'] in ('placed', 'carried')
                                   for o in engine.state['operativeExposureV1']['objects']):
        raise ValueError('FIELD_PATTY_RETRIEVE_THE_PREVIOUS_PATTY_FIRST')


def _wall_walk(engine, cell, removed):
    """Superseded wall test of revision 4, kept exactly for replay."""
    scene = engine.scene
    if cell in removed or not scene.labels.flat[cell]:
        return 0
    material = engine.by_label[int(scene.labels.flat[cell])]['material']
    if (material not in ('soft_tissue', 'tumor') or cell in engine._protected_ids
            or cell in engine._operative_body_for_cell):
        return 0
    ijk = np.asarray(np.unravel_index(cell, scene.shape))
    faces = ijk + _FACES
    inside = np.all((faces >= 0) & (faces < scene.shape), axis=1)
    return sum(int(c) in removed for c in np.ravel_multi_index(faces[inside].T, scene.shape))


def _wall_material(engine, cell, removed):
    """Retained soft tissue or tumour that is not part of a moved exposure layer."""
    scene = engine.scene
    if cell in removed or not scene.labels.flat[cell]:
        return False
    material = engine.by_label[int(scene.labels.flat[cell])]['material']
    return material in ('soft_tissue', 'tumor') and cell not in engine._operative_body_for_cell


def _wall(engine, cell, removed):
    """Open faces of a retained resection-cavity wall cell: its removed 6-neighbours in the source grid."""
    if not _wall_material(engine, cell, removed):
        return 0
    scene = engine.scene
    ijk = np.asarray(np.unravel_index(cell, scene.shape))
    faces = ijk + _FACES
    inside = np.all((faces >= 0) & (faces < scene.shape), axis=1)
    return sum(int(c) in removed for c in np.ravel_multi_index(faces[inside].T, scene.shape))


def _face_area(scene):
    return float(min(np.linalg.norm(np.cross(scene.affine[:3, a], scene.affine[:3, b]))
                     for a, b in ((0, 1), (1, 2), (0, 2))))


def _conform_walk(engine, anchor, face, area_mm2, *, exclude=frozenset()):
    """Superseded revision 4 law: wall cells reached through 26-neighbour wall cells, deepest first."""
    scene = engine.scene
    removed = set(engine.state['removed'])
    face_area = _face_area(scene)
    if not _wall_walk(engine, anchor, removed):
        raise ValueError('FIELD_COVER_REQUIRES_OPEN_SUPPORT')
    face = np.asarray(face, dtype=float)
    outward = scene.affine[:3, 2] / scene.spacing[2]

    def priority(cell):
        centre = scene.points([cell])[0]
        return (round(float((centre - face) @ outward), 6), float(np.linalg.norm(centre - face)), cell)
    queue = [priority(anchor)]
    seen = {anchor}
    covered, total = [], 0.
    while queue and total < area_mm2 - 1e-9:
        *_, cell = heapq.heappop(queue)
        faces = _wall_walk(engine, cell, removed)
        if not faces:
            continue
        if cell not in exclude:
            covered.append(cell)
            total += faces * face_area
        ijk = np.asarray(np.unravel_index(cell, scene.shape))
        for offset in _NEIGHBOURS:
            other = ijk + offset
            if np.any(other < 0) or np.any(other >= scene.shape):
                continue
            index = int(np.ravel_multi_index(other, scene.shape))
            if index in seen:
                continue
            seen.add(index)
            if _wall_walk(engine, index, removed):
                heapq.heappush(queue, priority(index))
    return sorted(covered), total


def open_reach(engine, anchor, *, reach_mm=None):
    """Vacated cells reached from the anchor's open faces through 6-connected open space.

    Returns {removed source cell: path length in mm}, the path counted in face
    steps of the source grid, and the wall cells face-adjacent to them with the
    number of their faces that open onto a reached cell.
    """
    reach_mm = COVER_REACH_MM if reach_mm is None else reach_mm
    scene = engine.scene
    removed = set(engine.state['removed'])
    shape = np.asarray(scene.shape)
    steps = [float(scene.spacing[axis]) for axis in (0, 0, 1, 1, 2, 2)]

    def neighbours(cell):
        ijk = np.asarray(np.unravel_index(cell, scene.shape))
        for (offset, step) in zip(_FACES, steps):
            other = ijk + offset
            if np.all(other >= 0) and np.all(other < shape):
                yield int(np.ravel_multi_index(other, scene.shape)), step
    distance = {}
    queue = []
    for other, step in neighbours(anchor):
        if other in removed:
            heapq.heappush(queue, (.5 * step, other))
    while queue:
        length, cell = heapq.heappop(queue)
        if cell in distance or length > reach_mm + 1e-9:
            continue
        distance[cell] = length
        for other, step in neighbours(cell):
            if other in removed and other not in distance:
                heapq.heappush(queue, (length + step, other))
    walls = {}
    for cell in distance:
        for other, _ in neighbours(cell):
            if other not in removed and _wall_material(engine, other, removed):
                walls[other] = walls.get(other, 0) + 1
    return distance, walls


def conform(engine, anchor, face, area_mm2, *, exclude=frozenset(), revision=LINING):
    """Wall cells covered by material laid from ``anchor`` through open space until the area is covered.

    The anchor's own wall is covered first, then the reachable wall in order of
    its outward height and then its distance from the delivery face (deepest
    first, assumed-research packing order). Cells in ``exclude`` (already under
    an earlier sheet of the same kind) are neither counted nor covered again, so
    a second sheet extends the lining.
    """
    if revision == PATTY_WALK:
        return _conform_walk(engine, anchor, face, area_mm2, exclude=exclude)
    scene = engine.scene
    removed = set(engine.state['removed'])
    if not _wall(engine, anchor, removed):
        raise ValueError('FIELD_COVER_REQUIRES_OPEN_SUPPORT')
    _, walls = open_reach(engine, anchor)
    if anchor not in walls:
        raise ValueError('FIELD_COVER_REQUIRES_OPEN_SUPPORT')
    face = np.asarray(face, dtype=float)
    outward = scene.affine[:3, 2] / scene.spacing[2]
    face_area = _face_area(scene)
    cells = np.asarray(sorted(walls), dtype=np.int64)
    centres = scene.points(cells)
    order = sorted(zip(np.round((centres - face) @ outward, 6).tolist(),
                       np.linalg.norm(centres - face, axis=1).tolist(), cells.tolist()))
    sequence = [anchor] + [cell for *_, cell in order if cell != anchor]
    covered, total = [], 0.
    for cell in sequence:
        if total >= area_mm2 - 1e-9:
            break
        if cell in exclude:
            continue
        covered.append(int(cell))
        total += walls[cell] * face_area
    return sorted(covered), total


def apply(engine, action, duration, points, check, *, face, anchor, row):
    """Carry the rolled sheet or folded patty to the inspected face, press it and leave it covering the bed."""
    from . import surgical_operative_exposure as exposure
    from .surgical_engine import _checked_operation
    from .surgical_field_dressing import _outward, _support
    key = action['slot']
    revision = action['fieldDressingRevision']
    radius = LINING_ROLLED_RADIUS_MM if revision == LINING else PATTY_FOLDED_RADIUS_MM
    injury_start = len(engine.state.get('injuryV1', {}).get('events', ()))
    travel = {k: v for k, v in action.items() if k not in ('fieldDressingRevision', 'fieldObservationIndex', 'sheetAreaMm2')}
    travel['duration'] = duration - PRESS_SECONDS
    engine._field_dressing_hand = key
    engine._field_dressing_radius = radius
    try:
        result = engine._execute(travel, travel['duration'], points, check=check)
        if result['status'] != 'accepted':
            raise ValueError(result.get('reason') or 'FIELD_COVER_STROKE_BLOCKED')
        from .surgical_field_dressing import check_loaded_step
        check_loaded_step(engine, key, face)
        slot = engine.state['slots'][key]
        position, quaternion = np.asarray(slot['position']), np.asarray(slot['quaternion'])
        count = max(1, math.ceil(PRESS_SECONDS / .1))
        for _ in range(count):
            if check is not None:
                _checked_operation(check)
            result['events'].extend(engine._substep(key, 'apply', position, quaternion, True, PRESS_SECONDS / count))
    finally:
        engine.__dict__.pop('_field_dressing_hand', None)
        engine.__dict__.pop('_field_dressing_radius', None)
    if (len(engine.state.get('injuryV1', {}).get('events', ())) != injury_start
            or _support(engine, key, row) != anchor):
        raise ValueError('FIELD_COVER_STROKE_INJURED_OR_CHANGED_SUPPORT')
    from .surgical_motion import envelopes
    hand = engine.state['slots'][key]
    jaws = [(a, b, r) for a, b, r, part in envelopes(engine.tools[hand['instrument']], engine.parameters(hand),
                                                     hand['position'], hand['quaternion']) if part == 'working']
    if anchor not in set().union(*engine.touched_many(jaws)):
        raise ValueError('FIELD_COVER_REQUIRES_ACTUAL_JAW_CONTACT')
    same = (LINING,) if revision == LINING else PATTIES
    earlier = set()
    for other in engine.state['operativeExposureV1']['objects']:
        if other.get('fieldDressingRevision') in same and other['status'] in ('placed', 'intended-retained'):
            earlier.update(other['coveredCells'])
    cells, area = conform(engine, anchor, face, float(action['sheetAreaMm2']), exclude=earlier, revision=revision)
    if not cells:
        raise ValueError('FIELD_COVER_NO_UNCOVERED_WALL')
    outward = _outward(engine)
    kind = 'hemostat' if revision == LINING else 'cottonoid'
    resting = radius if revision == LINING else PATTY_PRESSED_RADIUS_MM
    events = exposure._place_object(engine, 'field', kind, face + outward * resting, cell=anchor,
                                    intended=revision == LINING)
    obj = engine.state['operativeExposureV1']['objects'][-1]
    obj.update(fieldDressingRevision=revision, fieldObservationIndex=action['fieldObservationIndex'],
               radiusMm=resting, anchorOffsetRasMm=((.5 * engine.scene.spacing[2] + resting) * outward).tolist(),
               sheetAreaMm2=float(action['sheetAreaMm2']), coveredCells=cells, coveredAreaMm2=area,
               pressDwellSeconds=PRESS_SECONDS)
    if revision != PATTY_WALK:
        obj['coverReachMm'] = COVER_REACH_MM
    if revision in PATTIES:
        obj['tamponadeRevision'] = 1
    result['events'].extend(events)
    result['events'].append({'kind': 'field_cover_conformed', 'objectId': obj['id'], 'revision': revision,
                             'coveredSourceCells': len(cells), 'coveredAreaMm2': area})
    return result


def position(engine, obj):
    if obj['status'] in ('carried', 'retrieved'):
        return np.asarray(obj['positionMm'])
    from .surgical_field_dressing import retained_points
    point = retained_points(engine, [obj['sourceCell']]).get(obj['sourceCell'])
    if point is None:
        return np.asarray(obj['positionMm'])
    return point + np.asarray(obj['anchorOffsetRasMm'])


_reach_memo = {}


def _reach(engine, obj):
    """Cells a cover presses for the ooze law.

    Revisions 3 and 5 press exactly the wall cells they cover, reached through
    open space. The superseded revision 4 also pressed their 26-neighbours,
    kept for replay.
    """
    if obj.get('fieldDressingRevision') != PATTY_WALK:
        return frozenset(obj['coveredCells'])
    digest = hashlib.sha256(np.asarray(obj['coveredCells'], dtype=np.int64).tobytes()).hexdigest()
    key = (engine.scene.identity, obj['id'], digest)
    found = _reach_memo.get(key)
    if found is None:
        cells = np.asarray(obj['coveredCells'], dtype=np.int64)
        shape = np.asarray(engine.scene.shape)
        ijk = np.column_stack(np.unravel_index(cells, engine.scene.shape)) if len(cells) else np.zeros((0, 3), int)
        near = [cells]
        for offset in _NEIGHBOURS:
            moved = ijk + offset
            inside = np.all((moved >= 0) & (moved < shape), axis=1)
            near.append(np.ravel_multi_index(moved[inside].T, engine.scene.shape))
        found = frozenset(np.concatenate(near).tolist())
        _reach_memo[key] = found
        while len(_reach_memo) > 32:
            _reach_memo.pop(next(iter(_reach_memo)))
    return found


def active_covers(engine, *, reach=False):
    """Source cells under each placed lining and each pressed patty (as the ooze law presses them with ``reach``)."""
    lined, pressed = set(), set()
    for obj in engine.state.get('operativeExposureV1', {}).get('objects', ()):
        revision = obj.get('fieldDressingRevision')
        cells = _reach(engine, obj) if reach and obj.get('coveredCells') else obj.get('coveredCells', ())
        if revision == LINING and obj['status'] == 'intended-retained':
            lined.update(cells)
        elif revision in PATTIES and obj['status'] == 'placed':
            pressed.update(cells)
    return lined, pressed


def any_cover(engine):
    return any(obj.get('fieldDressingRevision') in REVISIONS
               for obj in engine.state.get('operativeExposureV1', {}).get('objects', ()))


def press_ooze(engine, ooze, dt, areas):
    """Decay and stop ooze under a lining or a pressed patty. Returns the number of faces stopped."""
    lined, pressed = active_covers(engine, reach=True)
    if not lined and not pressed:
        return 0
    stopped = 0
    for key in sorted(ooze, key=int):
        entry = ooze[key]
        if entry[3] or entry[1] <= 0:
            continue
        cell = int(key)
        under_lining, under_patty = cell in lined, cell in pressed
        if not (under_lining or under_patty):
            continue
        tau = (LINED_TAMPONADE_DECAY_SECONDS if under_lining and under_patty
               else LINING_DECAY_SECONDS if under_lining else TAMPONADE_DECAY_SECONDS)
        entry[1] *= math.exp(-dt / tau)
        exposed = sum(areas[number // 2] for number in range(6) if entry[0] >> number & 1)
        if entry[1] < STOP_FRACTION * exposed:
            entry[1] = 0.
            entry[3] = 2 if under_lining else 3
            stopped += 1
    return stopped


def lined_columns(engine, columns, k):
    """Footprint columns whose first visible surface is lining-covered tissue."""
    lined, _ = active_covers(engine)
    if not lined:
        return np.zeros(len(columns), dtype=bool)
    occupancy = engine.occupancy()
    top = columns[np.arange(len(columns)), k]
    return np.array([bool(occupancy[cell]) and bool(set(occupancy.material_ids([int(cell)])) & lined)
                     for cell in top])


def view_cells(engine, obj):
    """Current RAS centres of the covered cells, for drawing."""
    from .surgical_field_dressing import retained_points
    points = retained_points(engine, obj['coveredCells'])
    return [points[c].tolist() for c in obj['coveredCells'] if c in points]
