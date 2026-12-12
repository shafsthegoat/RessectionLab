"""Operative motions on a host head, in the operating-table frame.

The table frame (see host_rehearsal_frame.py) is the working grid with the
scalp entry at the origin, +z outward and +y toward the flap hinge, so a
column of cells is a vertical line. Every motion is a public action checked by
the engine. Landmarks are read from the source declaration and the current
public view; no tissue label decides what an instrument removes or cuts.
"""
from __future__ import annotations

import math

import numpy as np

from glioma_walkthrough_actions import DOWN, ScalpClearance, body, edge_quaternion, pose


def column_top(scene, x, y, labels=None):
    """Table height of the outer face of the highest material cell in the column at (x, y).

    ``labels`` is the current material field (Field.labels); the source labels by default.
    """
    labels = scene.labels if labels is None else labels
    i, j, _ = np.rint(scene.inverse[:3, :3] @ [x, y, 0.] + scene.inverse[:3, 3]).astype(int)
    occupied = np.flatnonzero(labels[i, j])
    return float(scene.points([np.ravel_multi_index((i, j, occupied[-1]), scene.shape)])[0][2] + .5)


class Field:
    """The current material field from the public view: source labels less removed cells, moved bodies moved."""

    def __init__(self, live):
        scene = live.scene
        view = live.view
        labels = scene.labels.ravel().copy()
        moved = np.asarray(view['moved'], dtype=np.int64).reshape(-1, 2)
        source = labels[moved[:, 0]].copy()
        labels[np.asarray(view['removed'], dtype=np.int64)] = 0
        labels[moved[:, 0]] = 0
        labels[moved[:, 1]] = source
        self.labels = labels.reshape(scene.shape)
        self.scene = scene
        self.material = {r['id']: r['material'] for r in scene.regions}

    def mask(self, *materials, exclude=False):
        ids = [i for i, m in self.material.items() if (m in materials) != exclude]
        return np.isin(self.labels, ids)


def _survey(live, hand, aim, *, opening=False, interval=.1, radius=None):
    """A timed axial field look from the same surgeon-facing observation available after replay.

    ``radius`` opts in to a wider recorded footprint (fieldRadiusMm); without
    it every look keeps the historical 3 mm footprint and its action fields.
    """
    from resectionlab import surgical_resection_assessment as field_inspection
    action = {'slot': hand.side, 'operation': 'inspect', 'duration': interval,
              'bedSiteRasMm': live.frame.ras_point(aim)}
    # A persistent process can still own the earlier engine implementation.
    # Its witness must identify the tissue-and-fluid-only optical model.
    optics = getattr(field_inspection, 'FIELD_OPTICS_REVISION', 1)
    if optics >= 2:
        action['fieldOpticsRevision'] = 2
    if radius is not None:
        action['fieldRadiusMm'] = float(radius)
    if opening:
        action['surveyDuralOpening'] = True
    live.step('Survey the exposed field' if opening else 'Observe local fluid with suction off', action)
    live.rows[-1]['fieldOpticsRevision'] = action.get('fieldOpticsRevision', 1)
    public = live.view['operatorObservationV1']
    return public['surfaceSurvey'] if opening else public['fieldInspection']


def _observed_heights(scene, survey):
    """Obscured and unexamined columns cannot supply an operative surface."""
    heights = np.full(scene.shape[:2], np.nan)
    for i, j, k in survey['columns']:
        if k is not None:
            heights[i, j] = scene.affine[2, 3] + k * scene.spacing[2]
    return heights


def _surface_change(live, prior, current, site):
    """Measure axial *surface* change at visible, unresected physical columns."""
    old = {(i, j): k for i, j, k in prior['columns'] if k is not None}
    new = {(i, j): k for i, j, k in current['columns'] if k is not None}
    inside = _dural_opening(live.scene)
    references = []
    candidates = []
    for ij in old.keys() & new.keys():
        k = old[ij]
        point = live.scene.points([np.ravel_multi_index((*ij, k), live.scene.shape)])[0]
        distance = np.linalg.norm(point[:2] - site[:2])
        if distance <= 4. and inside(*point[:2]):
            candidates.append((distance, ij, point))
    for _, ij, point in sorted(candidates):
        if references and np.linalg.norm(point[:2] - references[0][0][:2]) < 2.:
            continue
        end = live.scene.points([np.ravel_multi_index((*ij, new[ij]), live.scene.shape)])[0]
        start_ras, end_ras = live.frame.ras_point(point), live.frame.ras_point(end)
        references.append((point, {'column': list(ij), 'startRasMm': start_ras, 'endRasMm': end_ras,
                                   'changeRasMm': (np.array(end_ras) - start_ras).tolist(),
                                   'surfaceDistanceMm': math.dist(start_ras, end_ras)}))
        if len(references) == 2:
            break
    return {'beforeAction': prior['actionNumber'], 'afterAction': current['actionNumber'],
            'intervalSeconds': current['elapsedSeconds'] - prior['elapsedSeconds'],
            'exposedColumns': [row for _, row in references]}


class Clearance(ScalpClearance):
    """Working-part clearance of the mounted instrument against a chosen material mask."""

    def __init__(self, hand, blocked):
        from resectionlab.geometry import GeometryScene
        scene = hand.live.scene
        self.grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)
        self.bone = blocked
        self.edges = [c for c in hand.slot['contactGeometry'] if c['part'] == 'working']


def enter_scalp(hand, course, instrument='scalpel'):
    """Stage the blade over the first seam column, clear of the skin surface."""
    angle = edge_quaternion(*course[:2])
    p = course[0]
    hand.prepare(instrument, p, orientation=angle)
    above = column_top(hand.live.scene, p[0], p[1]) + 2.
    hand.action('Approach the scalp over the planned incision', 'move', .6, at=[p[0], p[1], above],
                orientation=angle)
    return angle


def chained(course):
    """The seam points as one walk: from the first point, always to the nearest unvisited point."""
    points = [list(p) for p in course]
    remaining = points[1:]
    walk = [points[0]]
    while remaining:
        here = np.asarray(walk[-1][:2])
        index = int(np.argmin([math.dist(here, p[:2]) for p in remaining]))
        walk.append(remaining.pop(index))
    return walk


def shallow(clearance, point, q, *, limit=4.):
    """Lowest bone-clear blade depth over a seam point, or None within ``limit`` mm."""
    for dz in np.arange(0., limit + 1e-9, .1):
        proposal = np.asarray(point) + [0., 0., dz]
        if clearance.free(proposal, q):
            return proposal
    return None


def contour(hand, clearance, course, first_angle, labels=None, label='Incise scalp around the calvarial contour'):
    """Draw the blade along the seam at the deepest bone-clear depth of each point.

    As ScalpClearance.contour, but a point with no clearance within 4 mm is
    skipped and left to the column strokes, and a corner the blade cannot
    cross at depth is crossed above the skin rather than 1.5 mm higher.
    """
    scene = hand.live.scene
    previous = np.asarray(hand.slot['position'])
    old = first_angle
    path = []
    for a, b in zip(course, course[1:]):
        q = edge_quaternion(a, b) if math.dist(a[:2], b[:2]) <= 1.6 else old
        end = shallow(clearance, b, q)
        if end is None:
            continue
        if math.dist(previous[:2], end[:2]) > 1.6 or any(
                not clearance.free((1 - t) * previous + t * end, q) for t in np.linspace(0., 1., 9)):
            height = max(previous[2], end[2]) + 1.5
            if any(not clearance.free([*((1 - t) * previous[:2] + t * end[:2]), height], q)
                   for t in np.linspace(0., 1., 9)):
                height = max(column_top(scene, *previous[:2], labels), column_top(scene, *end[:2], labels)) + 1.
            path.extend(vertical(clearance, previous, [*previous[:2], height], old))
            path.append(pose([*end[:2], height], q))
            path.extend(vertical(clearance, [*end[:2], height], end, q))
        else:
            path.append(pose(end, q))
        previous, old = end, q
    previous = hand.slot['position']
    for i in range(0, len(path), 8):
        points = path[i:i + 8]
        positions = [previous] + [p['position'] for p in points]
        distance = sum(math.dist(x, y) for x, y in zip(positions, positions[1:]))
        hand.action(label, 'apply', max(.2, distance / 6.), path=points)
        previous = positions[-1]


def vertical(clearance, start, end, q):
    """Poses from ``start`` to ``end`` along a vertical line, each step no longer than the bone clearance allows.

    A substep's swept cover is inflated by half its length, so a step of
    length s needs a margin of s/2 at both of its ends.
    """
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    poses, here = [], start.copy()
    direction = np.sign(end[2] - start[2])
    while abs(end[2] - here[2]) > 1e-9:
        for step in (.33, .2, .1, .04, .02):
            step = min(step, abs(end[2] - here[2]))
            there = here + [0., 0., direction * step]
            middle = (here + there) / 2
            if clearance.free(there, q, margin=step / 2 + .01) and clearance.free(middle, q, margin=step / 2 + .01):
                break
        else:
            raise ValueError('No bone-clear vertical blade passage')
        poses.append(pose(there, q))
        here = there
    return poses


def remaining_columns(hand, clearance, name='scalp', heights=(.33, .38, .45, .2, .55), labels=None,
                      tool='scalpel'):
    """Divide each seam column the contour left attached with one vertical stroke.

    The blade rises out of the previous column, crosses above the skin, turns
    its cutting plane across the remaining attachment and descends to the
    deepest bone-clear depth in fine steps, so its swept cover never reaches
    the calvarium.
    """
    live = hand.live
    scene = live.scene
    seam = scene.properties['operativeExposureV1']['bodies'][name]['seamEdges']
    remaining = [edge for edge in seam if edge not in body(live, name)['seamEdges']]
    columns = {}
    for edge in remaining:
        a, b = scene.points(edge)
        key = (round(float((a[0] + b[0]) / 2), 3), round(float((a[1] + b[1]) / 2), 3))
        row = columns.setdefault(key, {'deepest': np.inf, 'normal': b - a})
        row['deepest'] = min(row['deepest'], float((a[2] + b[2]) / 2))
    centre = np.asarray(scene.properties['operativeExposureV1']['bodies'][name]['restCenterMm'])
    order = sorted(columns, key=lambda key: math.atan2(key[1] - centre[1], key[0] - centre[0]))
    inserted = False
    for key in order:
        row = columns[key]
        # Either face of the blade divides the attachment; the belly may face
        # whichever side has the lower bone.
        choices = [(np.array([*key, row['deepest'] + h]), edge_quaternion([0., 0.], [sign * -row['normal'][1],
                                                                              sign * row['normal'][0]]))
                   for h in heights for sign in (1., -1.)]
        at, q = next(((point, q) for point, q in choices if clearance.free(point, q, margin=.06)), (None, None))
        if at is None:
            raise ValueError(f'No clear {name} cut in seam column {key}')
        top = column_top(scene, *key, labels) + 2.
        if not inserted:
            hand.prepare(tool, at, orientation=q, parameters={'jawOpeningMm': 0.} if tool == 'dural_scissors' else None)
            hand.action('Bring the cutting edge over a remaining ' + name + ' attachment', 'move', .5,
                        at=[*key, top], orientation=q)
            inserted = True
        tip = np.asarray(hand.slot['position'])
        lift = max(top, column_top(scene, tip[0], tip[1], labels) + 2.)
        here = hand.slot['quaternion']
        # Beside a bone wall a coarse step's swept cover is wider than the
        # clearance; move there in fine steps, above it in ordinary ones.
        path = vertical(clearance, tip, [tip[0], tip[1], lift], here) if inserted > 1 else []
        path += [pose([tip[0], tip[1], lift], here), pose([*key, lift], q), pose([*key, top], q)]
        path += vertical(clearance, [*key, top], at, q)
        travel = sum(math.dist(u['position'], v['position']) for u, v in zip(path, path[1:]))
        hand.action('Divide a remaining ' + name + ' attachment', 'apply', max(.6, travel / 6.),
                    path=path)
        inserted = 2
        if any(edge not in body(live, name)['seamEdges'] for edge in remaining
               if np.allclose(scene.points(edge).mean(axis=0)[:2], key)):
            raise ValueError(f'The vertical stroke did not divide seam column {key}')
    if inserted:
        tip = np.asarray(hand.slot['position'])
        hand.action('Raise the cutting edge clear of the incision', 'apply', .5,
                    path=vertical(clearance, tip, [tip[0], tip[1], column_top(live.scene, *tip[:2], labels) + 2.],
                                  hand.slot['quaternion']))
        hand.withdraw('Withdraw from the completed ' + name + ' incision')


def incise_scalp(hand, course, angle):
    """Cut the full scalp thickness along the seam, then divide any remaining attachment column."""
    live = hand.live
    clearance = ScalpClearance(hand)
    # The deepest seam point can sit beside an oblique outer table. Seat the
    # blade at the first depth clear of bone, as along the rest of the course.
    first = shallow(clearance, course[0], angle)
    if first is None:
        raise ValueError('The first scalp seam column has no bone-clear depth')
    tip = np.asarray(hand.slot['position'])
    path = vertical(clearance, [*first[:2], tip[2]], first, angle)
    hand.action('Incise through the scalp to the calvarium', 'apply', 1.2, path=path)
    live.save('first-engagement')
    contour(hand, clearance, course, angle)
    hand.withdraw('Lift the blade out of the completed scalp incision')
    remaining_columns(hand, clearance)
    if body(live, 'scalp')['status'] != 'incised':
        raise ValueError('Cutting left scalp attachments intact')


def hands(live):
    from glioma_walkthrough_actions import Hand
    from host_rehearsal_frame import table_landmarks
    marks = table_landmarks({'boneRadiusMm': 0.})
    return tuple(Hand(live, side, marks.outside[side]) for side in ('left', 'right'))


def site_up_position(outward):
    """Choose the resting posture requiring least head rotation to put the entry uppermost."""
    from scipy.spatial.transform import Rotation
    from resectionlab.surgical_position import PRESETS, describe_position
    options = []
    for preset in PRESETS:
        body_frame = np.array(describe_position({'preset': preset})['bodyRasToRoom'])
        local_up = body_frame.T @ [0., 1., 0.]
        rotation, _ = Rotation.align_vectors([local_up], [outward])
        angles = rotation.as_euler('xyz', degrees=True)
        if np.max(np.abs(angles)) <= 90.:
            options.append((rotation.magnitude(), preset, angles.tolist()))
    if not options:
        raise ValueError('No supported posture puts the selected entry uppermost')
    _, preset, angles = min(options)
    return {'preset': preset, 'headRotationRasDeg': angles,
            'heightEstimateSource': 'Unmeasured research posture for the selected corridor'}


def _approach(live, landmarks, left, right):
    from glioma_walkthrough_actions import seam_course as source_course

    def seam_course(scene, name):
        return chained(source_course(scene, name))
    if 'brainShiftV1' in live.scene.properties:
        live.step('Position the head with the selected craniotomy uppermost',
                  {'slot': 'right', 'operation': 'position', 'duration': .1,
                   'position': site_up_position(landmarks['outwardRasUnit'])})
    if getattr(live, 'opening_declarations', None):
        live.declare_intact_models()
    right.action('Inspect the positioned head and the planned approach', 'inspect')
    # The assistant's idle instrument starts beside the entry; park it clear of the incision.
    left.withdraw('Park the idle left instrument clear of the planned incision')
    right.withdraw('Park the idle right instrument at the scrub side')
    live.scalp_course = seam_course(live.scene, 'scalp')
    live.scalp_angle = enter_scalp(right, live.scalp_course)


def _incise_scalp(live, landmarks, left, right):
    from glioma_walkthrough_actions import seam_course
    course = getattr(live, 'scalp_course', None) or chained(seam_course(live.scene, 'scalp'))
    # A resumed approach checkpoint has the blade staged over the first column.
    angle = getattr(live, 'scalp_angle', None) or edge_quaternion(*course[:2])
    incise_scalp(right, course, angle)


def _reflect_scalp(live, landmarks, left, right):
    # No vascular graph is declared for the host scalp, so no scalp-edge source
    # exists for a hemostatic Raney clip; scalp-edge bleeding is not simulated.
    reflect_sheet(live, 'scalp', right, left)


CHECKPOINTS = [
    ('approach', 'approach', _approach),
    ('scalp-incised', 'scalp', _incise_scalp),
    ('scalp-open', 'scalp', _reflect_scalp),
]


def turned(angle, cap=math.radians(70.)):
    """A downward instrument tipped about the hinge axis (+x) to follow a flap reflected by ``angle``."""
    return _turned(angle, cap)


def _turned(angle, cap):
    from scipy.spatial.transform import Rotation
    return (Rotation.from_euler('x', -min(angle, cap)) * Rotation.from_quat(DOWN)).as_quat().tolist()


def normal(angle):
    """Outer-face normal, in the table frame, of a flap reflected by ``angle`` about +x toward +y."""
    return np.array([0., math.sin(angle), math.cos(angle)])


def back_off(hand, label, direction, distance=6.):
    """Withdraw along ``direction`` off a surface, then up and out to the parked position."""
    tip = np.asarray(hand.slot['position'])
    q = hand.slot['quaternion']
    clear = tip + distance * np.asarray(direction)
    height = max(hand.clearance, clear[2] + 5.)
    route = [pose(clear, q), pose([clear[0], clear[1], height], q), pose([*hand.parking[:2], height], DOWN),
             pose(hand.parking, DOWN)]
    hand.action(label, 'withdraw', 1.2, path=route)


def reflect_sheet(live, name, holding, assistant, *, inward=0., opened_deg=100., cap_deg=70.):
    """Grasp a sheet just inside its free rim, fold it about its hinge and place the retaining stay.

    As sheet_handling in the phantom walkthrough, with the jaws seated
    ``inward`` mm toward the hinge (+y in the table frame) so that the closed
    jaws stay clear of the retained tissue across the incision.
    """
    from resectionlab.surgical_exposure_geometry import grip_trajectory, site_trajectory
    from scipy.spatial.transform import Rotation
    from glioma_bimanual_routes import retained_site
    cfg = live.scene.properties['operativeExposureV1']['bodies'][name]
    opened = math.radians(opened_deg)
    site = np.asarray(grip_trajectory(live.scene, name, 0.)) + [0., inward, 0.]
    holding.prepare('membrane_forceps', site + [0., 0., 8.], parameters={'jawOpeningMm': 0., 'forceN': 1.2})
    # Close the jaws at first contact with the sheet's outer face, so the
    # registered grip is not pushed into the attached sheet.
    grip = first_contact(holding, site, DOWN, np.asarray(body(live, name)['centersMm']))
    holding.contact('Grasp ' + name + ' material', grip, operation='grasp')
    if body(live, name)['heldBy'] != holding.side:
        raise ValueError('No measured ' + name + ' grip')
    offset = np.asarray(body(live, name)['gripOffsetMm'])
    support = site_trajectory(live.scene, name, cfg['anchorCells'][0], opened)
    oblique = (Rotation.from_euler('y', -22., degrees=True)
               * Rotation.from_quat(edge_quaternion([0, 0], [0, 1]))).as_quat().tolist()
    angles = np.linspace(0., opened, 21)[1:]
    # The forceps turns with the flap's outer face (capped at 70 degrees), so
    # the rim beyond the jaws never folds over its shaft; the jaws stay on the
    # grip, which is all the registered grip checks.
    path = [pose(np.asarray(grip_trajectory(live.scene, name, a)) + offset, turned(a, math.radians(cap_deg)))
            for a in angles]
    for first in range(0, len(path), 4):
        holding.action('Reflect ' + name + ' about its attachments', 'move', .6, path=path[first:first + 4])
    live.save(name + '-held-reflection')
    retained_site(assistant, 'raney_clip_applier', 'Secure the reflected ' + name, support,
                  parameters={'jawOpeningMm': 0.}, orientation=oblique)
    holding.action('Release supported ' + name, 'release')
    back_off(holding, 'Withdraw ' + name + ' forceps', normal(opened) if cap_deg else np.array([0., 0., 1.]))


BURR = {'rpm': 60000., 'forceN': 7., 'duty': .8}
# The router runs at the engine's bone-model limits (80 000 rpm, 20 N, full
# duty) so the side cutter clears the 4-8 mm host skull ahead of its axis.
ROUTER = {'rpm': 80000., 'forceN': 20., 'duty': 1.}


def _pilot_bounds(scene):
    cfg = scene.properties['operativeExposureV1']['bodies']['bone']
    pilot = np.asarray(cfg['pilotCenterMm'])
    port = scene.points(cfg['portCells'])
    column = port[np.hypot(*(port[:, :2] - pilot[:2]).T) < .6]
    if not len(column):
        raise ValueError('The declared pilot has no represented bone in its central column')
    return pilot, float(column[:, 2].max()), float(column[:, 2].min())


def check_pilot_sweep(scene):
    """The stock fluted burr must clear its authored port without consuming flap or retained bone."""
    from resectionlab.geometry import GeometryScene, capsule_voxel_indices
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments

    cfg = scene.properties['operativeExposureV1']['bodies']['bone']
    pilot, top, bottom = _pilot_bounds(scene)
    burr = next(part for part in profile_segments(PROFILE_INDEX['cranial_drill'], 0.) if part[4] == 'fluted-burr')
    radius = burr[2]
    pitch = scene.spacing[2]
    grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)
    touched = capsule_voxel_indices(grid, [*pilot[:2], top + radius], [*pilot[:2], bottom + pitch], radius)
    bone = {r['id'] for r in scene.regions if r['material'] == 'bone'}
    stock = np.ravel_multi_index(touched[np.isin(scene.labels[tuple(touched.T)], tuple(bone))].T, scene.shape)
    outside = np.setdiff1d(stock, cfg['portCells'])
    if len(outside):
        raise ValueError(f'OPENING_BY_RULE_PILOT_SWEEP_OUTSIDE_PORT: {len(outside)} retained bone cells')


def perforate(live, hand, *, anatomy_rule=False):
    """Burr the pilot hole through the full local skull thickness in contact-limited stations."""
    pilot, top, bottom = _pilot_bounds(live.scene)
    if anatomy_rule:
        check_pilot_sweep(live.scene)
        # Stage the burr above the represented, reflected field before the
        # vertical drilling pass. The carried scalp can sit above the skull.
        field = Field(live)
        upper = np.flatnonzero(np.any(field.labels, axis=(0, 1)))
        clear = live.scene.affine[2, 3] + (upper[-1] + 3) * live.scene.spacing[2]
        hand.prepare('cranial_drill', [pilot[0], pilot[1], max(top + 8., clear)], parameters=BURR)
    else:
        hand.prepare('cranial_drill', [pilot[0], pilot[1], top + 8.], parameters=BURR)
    stations = [*np.arange(top + 1.8, bottom + 1.0, -1.5), bottom + 1.0]
    for z in stations:
        for _ in range(40):
            outcome = hand.action('Perforate outer table, diploe and inner table', 'apply', 1.,
                                  at=[pilot[0], pilot[1], z], allowed_partial=('BONE_CUTTING_IN_PROGRESS',))
            if outcome['status'] == 'accepted':
                break
            if anatomy_rule and not outcome['completedFraction'] and any(
                    event['kind'] == 'no_material_effect' for event in outcome['events']):
                raise ValueError(f"The pilot burr is blocked without removable port stock: {outcome['reason']}")
        else:
            raise ValueError('The burr did not clear the pilot contact with bounded work')
    hand.withdraw('Disengage and withdraw the burr')


def _clear_guard_pilot(live, hand, course, top, bottom):
    """Clear represented port stock intersecting the planned guard, using drill poses inside the declared port."""
    from scipy.spatial.transform import Rotation
    from resectionlab.geometry import GeometryScene, capsule_voxel_indices
    from resectionlab.surgical_tool_profiles import PROFILE_IDS, profile_segments

    scene = live.scene
    cfg = scene.properties['operativeExposureV1']['bodies']['bone']
    port = set(cfg['portCells'])
    bone = Field(live).mask('bone').ravel()
    pilot = np.asarray(cfg['pilotCenterMm'])
    tip = np.asarray(course[0])
    q = edge_quaternion(course[1], course[0])
    rotate = Rotation.from_quat(q)
    grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)

    def cover(a, b, radius):
        return set(np.ravel_multi_index(capsule_voxel_indices(grid, a, b, radius).T, scene.shape))

    needed = set()
    profile = PROFILE_IDS.index('craniotome_router') + 1
    for a, b, radius, _, form in profile_segments(profile, 0.):
        if form not in ('guard-foot', 'guard-post'):
            continue
        start, end = rotate.apply((a, b)) + tip
        for h in np.arange(0., max(1., top - tip[2] + 2.), .25):
            needed.update(cover(start + [0., 0., h], end + [0., 0., h], radius))
    needed &= {cell for cell in port if bone[cell]}
    if not needed:
        return

    passes = []
    for dx in (-.5, -.25, 0., .25, .5):
        for dy in (-.5, -.25, 0., .25, .5):
            xy = pilot[:2] + [dx, dy]
            for extra in (0., .25, .5):
                a = np.r_[xy, top + 2.]
                b = np.r_[xy, bottom + 1. - extra]
                touched = {i for i in cover(a, b, 2.) if bone[i]}
                if touched <= port and touched & needed:
                    passes.append((-(len(touched & needed)), math.hypot(dx, dy), extra, b.tolist()))
    if not passes:
        raise ValueError('The planned guard crosses retained bone that the declared pilot does not admit')
    for _, _, _, target in sorted(passes):
        if not needed:
            break
        a = np.r_[target[:2], top + 2.]
        if not (cover(a, target, 2.) & needed):
            continue
        hand.prepare('cranial_drill', a, parameters=BURR)
        for _ in range(40):
            outcome = hand.action('Clear residual pilot stock in the guard footprint', 'apply', 1.,
                                  at=target, allowed_partial=('BONE_CUTTING_IN_PROGRESS',))
            if outcome['status'] == 'accepted':
                break
        else:
            raise ValueError('The burr did not clear the planned guard footprint with bounded work')
        hand.withdraw('Withdraw the burr from the prepared guard footprint')
        needed.difference_update(live.view['removed'])
    if needed:
        raise ValueError('Retained bone remains inside the planned guard footprint')


def _foot_window(scene, p, back, bone_ids, dura_ids):
    """Tip heights at axis point ``p`` that keep the foot under every bone cell and above the dura."""
    foot = (p + 1.55 * back, p - .55 * back)
    i0, j0, _ = np.rint(scene.inverse[:3, :3] @ [*p, 0.] + scene.inverse[:3, 3]).astype(int)
    base = scene.points([np.ravel_multi_index((i0, j0, 0), scene.shape)])[0]
    bone_low, dura_high = np.inf, -np.inf
    for di in range(-3, 4):
        for dj in range(-3, 4):
            centre = base[:2] + np.array([di, dj]) * scene.spacing[:2]
            a, b = foot
            t = np.clip((centre - a) @ (b - a) / ((b - a) @ (b - a)), 0., 1.)
            near_foot = np.linalg.norm(centre - (a + t * (b - a))) <= .36 + .71
            near_axis = np.linalg.norm(centre - p) <= .75 + .71
            if not (near_foot or near_axis):
                continue
            column = scene.labels[i0 + di, j0 + dj]
            zs = base[2] + np.arange(len(column)) * scene.spacing[2]
            upper = zs > -40.
            bone = zs[np.isin(column, list(bone_ids)) & upper]
            if near_foot and len(bone):
                bone_low = min(bone_low, float(bone[bone > bone.max() - 15.].min()))
            dura = zs[np.isin(column, list(dura_ids)) & upper]
            if len(bone):
                dura = dura[dura < bone.max()]
            if len(dura):
                dura_high = max(dura_high, float(dura.max()) + (1.56 if near_foot else 1.25))
    return dura_high, bone_low - .16


def _fit_footplate_heights(travel, fine, windows, *, smooth=False):
    """Choose piecewise-linear heights with positive clearance over the sampled footplate windows."""
    from scipy.optimize import linprog
    from scipy.sparse import csr_matrix, hstack, vstack
    index = np.clip(np.searchsorted(travel, fine, side='right') - 1, 0, len(travel) - 2)
    weight = (fine - travel[index]) / (travel[index + 1] - travel[index])
    peak = len(travel)
    constraints, rhs = [], []
    for side, sign in ((0, -1.), (1, 1.)):
        finite = np.isfinite(windows[:, side])
        columns = np.column_stack((index[finite], index[finite] + 1, np.full(finite.sum(), peak)))
        coeff = np.column_stack((sign * (1 - weight[finite]), sign * weight[finite], np.ones(finite.sum())))
        rows = np.repeat(np.arange(finite.sum()), 3)
        constraints.append((rows, columns.ravel(), coeff.ravel()))
        rhs.append(sign * windows[finite, side])
    (r_low, c_low, a_low), (r_high, c_high, a_high) = constraints
    matrix = csr_matrix((np.r_[a_low, a_high], (np.r_[r_low, r_high + len(rhs[0])], np.r_[c_low, c_high])),
                        shape=(len(rhs[0]) + len(rhs[1]), peak + 1))
    finite_heights = windows[np.isfinite(windows)]
    if not len(finite_heights):
        raise ValueError('The footplate course does not cross a represented inner table')
    limits = float(finite_heights.min()), float(finite_heights.max())
    fit = linprog(np.r_[np.zeros(peak), -1.], A_ub=matrix, b_ub=np.concatenate(rhs),
                  bounds=[limits] * peak + [(0., .5)], method='highs')
    if not fit.success or fit.x[-1] <= 1e-5:
        raise ValueError('No interpolated footplate course clears the sampled inner table and dura')
    if not smooth:
        return fit.x[:-1]

    # A clearance-only fit is free to alternate between the highest and
    # lowest allowed heights. Keep positive clearance and minimize the largest
    # height step, which also reduces the guard's swept translation.
    span = np.arange(peak - 1)
    rows = np.repeat(np.arange(peak - 1), 3)
    cols = np.column_stack((span, span + 1, np.full(len(span), peak))).ravel()
    coeff = np.tile([-1., 1., -1.], len(span))
    rising = csr_matrix((coeff, (rows, cols)), shape=(len(span), peak + 1))
    falling = csr_matrix((coeff * np.tile([-1., -1., 1.], len(span)), (rows, cols)), shape=rising.shape)
    clearance = min(float(fit.x[-1]) * .95, .1)
    fixed = hstack((matrix[:, :-1], csr_matrix((matrix.shape[0], 1))), format='csr')
    fit = linprog(np.r_[np.zeros(peak), 1.], A_ub=vstack((fixed, rising, falling), format='csr'),
                  b_ub=np.r_[np.concatenate(rhs) - clearance, np.zeros(2 * len(span))],
                  bounds=[limits] * peak + [(0., None)], method='highs')
    if not fit.success:
        raise ValueError('No smooth footplate course preserves the sampled clearance')
    return fit.x[:-1]


def _anatomical_foot_windows(scene, points, back, bone_ids, dura_ids):
    """Measure the clearance interval from calvarial columns and the stock router envelope."""
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments

    parts = {part[4]: part for part in profile_segments(PROFILE_INDEX['craniotome_router'], 0.)}
    front, rear, foot_radius, *_ = parts['guard-foot']
    flute_start, _, flute_radius, *_ = parts['side-cutter']
    down = front[2]
    pitch = np.asarray(scene.spacing)
    padding = np.linalg.norm(pitch[:2]) / 2
    vertical_half = pitch[2] / 2
    reach = math.ceil((max(abs(front[0]), abs(rear[0])) + foot_radius + padding) / pitch[:2].min())
    xy0 = np.rint(points / pitch[:2] - scene.affine[:2, 3] / pitch[:2]).astype(int)
    span = np.arange(-reach, reach + 1)
    offsets = np.stack(np.meshgrid(span, span, indexing='ij'), axis=-1).reshape(-1, 2)
    xy = xy0[:, None, :] + offsets
    if np.any(xy < 0) or np.any(xy >= scene.shape[:2]):
        raise ValueError('The footplate course leaves the represented skull grid')
    columns, inverse = np.unique(xy.reshape(-1, 2), axis=0, return_inverse=True)
    data = scene.labels[columns[:, 0], columns[:, 1]]
    k = np.arange(scene.shape[2])
    z = scene.affine[2, 3] + k * pitch[2]
    skull = np.isin(data, tuple(bone_ids)) & (z > -40.)
    last = np.where(skull, k, -1).max(axis=1)
    # Keep the calvarial run above the first underlying non-bone cell in each column.
    first = np.where((k < last[:, None]) & ~skull, k, -1).max(axis=1) + 1
    skull_top = np.where(last >= 0, z[last], -np.inf)
    skull_bottom = np.where(last >= 0, z[first], np.inf)
    dura = np.isin(data, tuple(dura_ids)) & (z > -40.) & ((last[:, None] < 0) | (k < last[:, None]))
    dura_top = np.where(dura, z, -np.inf).max(axis=1)
    index = inverse.reshape(xy.shape[:2])
    delta = xy * pitch[:2] + scene.affine[:2, 3] - points[:, None, :]
    along = np.einsum('ijk,ik->ij', delta, back)
    foot_delta = delta - np.clip(along, rear[0], front[0])[:, :, None] * back[:, None, :]
    near_foot = np.linalg.norm(foot_delta, axis=2) <= foot_radius + padding
    near_axis = np.linalg.norm(delta, axis=2) <= flute_radius + padding
    dura_clearance = np.where(near_foot, down + foot_radius, flute_radius) + vertical_half
    low = np.where(near_foot | near_axis, dura_top[index] + dura_clearance, -np.inf).max(axis=1)
    high = np.where(near_foot, skull_bottom[index] - vertical_half + down - foot_radius, np.inf).min(axis=1)
    # Beyond the exposed flute, the shaft is not a cutting part.
    top_limit = np.where(near_axis, skull_top[index] + vertical_half + flute_start[2], -np.inf).max(axis=1)
    return np.column_stack((np.maximum(low, top_limit), high))


def _check_working_kerf_stock(scene, points, bone_ids, config):
    """Check the swept stock flute against the case's admitted cut band."""
    from resectionlab.geometry import GeometryScene, capsule_voxel_indices_batch
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments

    flute = next(part for part in profile_segments(PROFILE_INDEX['craniotome_router'], 0.)
                 if part[4] == 'side-cutter')
    a, b, radius, *_ = flute
    # Local Z points inward for the working pose. The axial flute is invariant
    # under the roll which follows the kerf's lateral tangent.
    offset_a, offset_b = [0., 0., -a[2]], [0., 0., -b[2]]
    allowed = set(config['cells']) | set(config['bladeCorridorCells']) | set(config['portCells'])
    required = set(config.get('kerfCells', ())) - set(config['portCells'])
    allowed_mask = np.zeros(scene.labels.size, dtype=bool)
    if allowed:
        allowed_mask[np.fromiter(allowed, dtype=np.int64)] = True
    forbidden = (np.isin(scene.labels.ravel(), tuple(bone_ids)) & ~allowed_mask).reshape(scene.shape)
    req_mask = np.zeros(scene.labels.size, dtype=bool)
    if required:
        req_mask[np.fromiter(required, dtype=np.int64)] = True
    req_mask = req_mask.reshape(scene.shape)
    grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)
    step = np.linalg.norm(np.diff(points, axis=0), axis=1)
    pad = .5 * np.r_[step[0], np.maximum(step[:-1], step[1:]), step[-1]]
    for start in range(0, len(points), 64):
        targets = points[start:start + 64]
        queries = [(point + offset_a, point + offset_b, radius + slack)
                   for point, slack in zip(targets, pad[start:start + 64], strict=True)]
        for point, cover in zip(targets, capsule_voxel_indices_batch(grid, queries), strict=True):
            ci, cj, ck = cover[:, 0], cover[:, 1], cover[:, 2]
            if forbidden[ci, cj, ck].any():
                raise ValueError(f'OPENING_BY_RULE_FLUTE_SWEEP_OUTSIDE_KERF: {np.round(point, 2)}')
            req_mask[ci, cj, ck] = False
    remaining = int(req_mask.sum())
    if remaining:
        raise ValueError(f'OPENING_BY_RULE_FLUTE_MISSES_SEAM: {remaining} authored seam cells')


def anatomical_course(scene, radius):
    """Fit registered table and flute clearance within one working-grid cell of the prescribed radius."""
    pitch = min(scene.spacing)
    failures = []
    for offset in (0., -.2, .2, -.4, .4, -.6, .6):
        try:
            return kerf_course(scene, radius=radius + offset * pitch, fit_height=True, anatomy_rule=True)
        except ValueError as error:
            failures.append(str(error))
    raise ValueError('OPENING_BY_RULE_NO_AUTHORED_KERF_COURSE: ' + '; '.join(dict.fromkeys(failures)))


def kerf_course(scene, *, radius=23.2, spacing=.3, lead=math.radians(20.), sample=.075, fit_height=False,
                anatomy_rule=False):
    """Cutter axis points around the flap, from the burr hole, with the foot under the inner table.

    The guard foot runs .7 mm below the cutter tip, 1.55 mm behind and .55 mm
    ahead of its axis. Each tip height leaves the foot clear of every bone cell
    above it and of the dura below it, over every position within one course
    spacing, so the footplate follows the inner table all the way round.
    """
    cfg = scene.properties['operativeExposureV1']['bodies']['bone']
    pilot = np.asarray(cfg['pilotCenterMm'])
    start = math.atan2(pilot[1], pilot[0])
    sweep = lead + 2 * math.pi

    def axis(travel):
        blend = np.clip(travel / lead, 0., 1.)
        r = radius + (np.hypot(*pilot[:2]) - radius) * (1 - blend) ** 2
        return np.column_stack((r * np.cos(start + travel), r * np.sin(start + travel)))
    fine = np.linspace(0., sweep, int(math.ceil(sweep * radius / sample)))
    dense = axis(fine)
    tangent = np.gradient(dense, axis=0)
    back = -tangent / np.linalg.norm(tangent, axis=1)[:, None]
    bone_ids = {r['id'] for r in scene.regions if r['material'] == 'bone'}
    dura_ids = {r['id'] for r in scene.regions if r['material'] == 'membrane'}
    travel = np.linspace(0., sweep, int(math.ceil(sweep * radius / spacing)))
    points = axis(travel)
    if fit_height:
        # The tool moves on chords between supplied poses, not on the analytic spiral.
        dense = np.column_stack([np.interp(fine, travel, points[:, coord]) for coord in (0, 1)])
        segment_back = -np.diff(points, axis=0)
        yaw = np.unwrap(np.arctan2(segment_back[:, 1], segment_back[:, 0]))
        fine_yaw = np.interp(fine, travel, np.r_[yaw[0], yaw])
        back = np.column_stack((np.cos(fine_yaw), np.sin(fine_yaw)))
    windows = (_anatomical_foot_windows(scene, dense, back, bone_ids, dura_ids) if anatomy_rule else
               np.array([_foot_window(scene, p, b, bone_ids, dura_ids) for p, b in zip(dense, back)]))
    if anatomy_rule and not np.isfinite(windows).all():
        raise ValueError('The footplate course has an unrepresented inner table or dural support')
    if fit_height:
        course = np.column_stack((points, _fit_footplate_heights(travel, fine, windows,
                                                                smooth=anatomy_rule))).tolist()
    else:
        course = []
        for t, p in zip(travel, points):
            near = np.abs(fine - t) * radius <= spacing
            low, high = windows[near, 0].max(), windows[near, 1].min()
            if not low < high:
                raise ValueError(f'No footplate height between the inner table and the dura at {np.round(p, 2)}')
            course.append([float(p[0]), float(p[1]), float((low + high) / 2.)])
    # The tip moves linearly between course points; every sample between them
    # must stay inside its own window.
    heights = np.interp(fine, travel, [c[2] for c in course])
    bad = (heights <= windows[:, 0]) | (heights >= windows[:, 1])
    if bad.any():
        raise ValueError(f'Footplate course leaves its window at {np.round(dense[np.argmax(bad)], 2)}')
    # The cutter axis and its trailing guard post (both within .34 mm of the
    # path, over the 14 mm flute) pass only through bone the cutter may remove.
    stock = set(cfg['bladeCorridorCells']) | set(cfg['portCells'])
    checked, swath, axial = set(), set(), set()
    if stock:
        stock_indices = np.fromiter(sorted(stock), dtype=np.int64)
        stock_ijk = np.column_stack(np.unravel_index(stock_indices, scene.shape))
        stock_pts = scene.points(stock_indices)
        ijk_all = np.rint(np.column_stack((dense, heights)) @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int)
        in_swath = np.zeros(len(stock_indices), dtype=bool)
        in_axial = np.zeros(len(stock_indices), dtype=bool)
        for s in range(0, len(dense), 64):
            e = s + 64
            ijk_b = ijk_all[s:e]
            box = ((np.abs(ijk_b[:, 0:1] - stock_ijk[None, :, 0]) <= 2)
                   & (np.abs(ijk_b[:, 1:2] - stock_ijk[None, :, 1]) <= 2)
                   & (stock_ijk[None, :, 2] >= ijk_b[:, 2:3] - 2)
                   & (stock_ijk[None, :, 2] <= ijk_b[:, 2:3] + 16))
            bi, si = np.nonzero(box)
            if not len(bi):
                continue
            p_m = dense[s:e][bi]
            h_m = heights[s:e][bi]
            c_m = stock_pts[si]
            target_z = np.clip(c_m[:, 2], h_m, h_m + 14.)
            gap = np.maximum(np.abs(c_m - np.column_stack((p_m, target_z))) - .5, 0.)
            hit = np.linalg.norm(gap, axis=1) <= .75
            if hit.any():
                in_swath[si[hit]] = True
                ax_hit = hit & (np.abs(c_m[:, :2] - p_m).max(axis=1) <= .5) & (c_m[:, 2] >= h_m - .5) & (c_m[:, 2] <= h_m + 14.5)
                if ax_hit.any():
                    in_axial[si[ax_hit]] = True
        swath = set(map(int, stock_indices[in_swath]))
        axial = set(map(int, stock_indices[in_axial]))
    # The cutter removes stock only next to stock it has already removed,
    # starting from the burr hole: every cell on its axis must be reachable so.
    pilot_axis = {int(c) for c in cfg['portCells']
                  if np.abs(scene.points([c])[0][:2] - pilot[:2]).max() <= .5}
    reached, frontier = set(pilot_axis), list(pilot_axis)
    offsets = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) if a or b or c]
    while frontier:
        cell = np.unravel_index(frontier.pop(), scene.shape)
        for a, b, c in offsets:
            index = int(np.ravel_multi_index((cell[0] + a, cell[1] + b, cell[2] + c), scene.shape))
            if index in swath and index not in reached:
                reached.add(index)
                frontier.append(index)
    stranded = axial - reached
    if stranded:
        raise ValueError(f'{len(stranded)} bone cells on the cutter axis are cut off from the burr hole, e.g. '
                         f'{np.round(scene.points([min(stranded)])[0], 1)}')
    if anatomy_rule:
        _check_working_kerf_stock(scene, np.column_stack((dense, heights)), bone_ids, cfg)
        return course
    for p, h in zip(dense, heights):
        i0, j0, k0 = np.rint(scene.inverse[:3, :3] @ [*p, h] + scene.inverse[:3, 3]).astype(int)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for dk in range(-2, 17):
                    cell = (i0 + di, j0 + dj, k0 + dk)
                    if cell in checked:
                        continue
                    checked.add(cell)
                    centre = scene.points([np.ravel_multi_index(cell, scene.shape)])[0]
                    if (np.abs(centre[:2] - p).max() > .5 + .34 or not h - .5 <= centre[2] <= h + 14.5
                            or int(scene.labels[cell]) not in bone_ids):
                        continue
                    index = int(np.ravel_multi_index(cell, scene.shape))
                    if index not in stock:
                        raise ValueError('The cutter path crosses bone outside the declared kerf stock at '
                                         f'{np.round(centre, 1)}')
    return course


def _anatomical_seats(live, tip, final_roll):
    """Order deployment poses by the guard's clearance through the opened pilot stock."""
    from resectionlab.geometry import point_segment_distances
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments
    from scipy.spatial.transform import Rotation

    cfg = live.scene.properties['operativeExposureV1']['bodies']['bone']
    port = np.asarray(cfg['portCells'], dtype=int)
    retained = Field(live).mask('bone').ravel()
    opening = live.scene.points(port[~retained[port]])
    if not len(opening):
        return []
    pitch = np.asarray(live.scene.spacing)
    lower = opening[opening[:, 2] <= np.median(opening[:, 2]), :2]
    centroid_offset = lower.mean(axis=0) - tip[:2]
    offsets = np.unique(np.vstack((np.zeros(2), centroid_offset, lower - tip[:2])), axis=0)
    # The descent must finish at the start of the same cutter course.
    offsets = offsets[np.linalg.norm(offsets, axis=1) <= pitch[:2].min()]
    retained_cells = live.scene.points(port[retained[port]])
    parts = [part for part in profile_segments(PROFILE_INDEX['craniotome_router'], 0.)
             if part[4] in ('guard-foot', 'guard-post')]
    results = []
    for xy in offsets:
        shift = np.r_[xy, 0.]
        for angle in (-30, 30, -60, 60, -90, 90, -120, 120, 180, 0):
            roll = Rotation.from_euler('z', angle, degrees=True) * final_roll
            clearance = np.inf
            for a, b, radius, *_ in parts:
                endpoints = roll.apply((a, b)) + tip + shift
                # During descent each guard point sweeps toward the table
                # exterior. Its projected span ranks stock alongside the port.
                higher = retained_cells[:, 2] >= endpoints[:, 2].min() - pitch[2] / 2
                if higher.any():
                    residual = point_segment_distances(retained_cells[higher, :2], *endpoints[:, :2]).min()
                    clearance = min(clearance, residual - radius)
            results.append((-clearance, float(np.linalg.norm(shift)), abs(angle), tuple(shift), angle))
    return [(np.asarray(shift), angle) for _, _, _, shift, angle in sorted(results)]


def _seat_guarded_cutter(live, hand, target, orientation, *, anatomy_rule=False):
    """Preview the vertical seat first, then alternate deployment rolls through the same port."""
    from scipy.spatial.transform import Rotation

    action = {'slot': hand.side, 'operation': 'apply', 'duration': 1., 'pose': pose(target, orientation)}
    original = live.command('preview', action=action)
    if original['status'] == 'accepted':
        hand.contact('Seat the guarded foot in the burr hole', target, orientation=orientation, duration=1.)
        return
    if original.get('reasonCode') != 'SHAFT_COLLISION':
        raise ValueError(f"Guarded cutter seating preview refused: {original['reason']}")

    tip = np.asarray(target)
    exterior = np.asarray(hand.slot['position'])
    final_roll = Rotation.from_quat(orientation)
    if anatomy_rule:
        candidates = _anatomical_seats(live, tip, final_roll)
    else:
        rolls = (-30, 30, -60, 60, -90, 90, -120, 120, 180)
        offsets = ((0., 0.), (0., -.45), (-.45, 0.), (0., .45), (.45, 0.))
        candidates = [(np.array([dx, dy, 0.]), angle) for dx, dy in offsets for angle in rolls]
    reasons = {}
    for shift, angle in candidates:
        insert = (Rotation.from_euler('z', angle, degrees=True) * final_roll).as_quat()
        path = [pose(exterior + shift, insert), pose(tip + shift, insert), pose(tip, orientation)]
        preview = live.command('preview', action={'slot': hand.side, 'operation': 'apply',
                                                  'duration': 1.5, 'path': path})
        if preview['status'] == 'accepted':
            hand.action('Seat the guarded foot with a previewed deployment roll', 'apply', 1.5, path=path)
            return
        reason = preview.get('reason') or preview['status']
        reasons[reason] = reasons.get(reason, 0) + 1
    raise ValueError(f"No previewed guarded cutter seating path clears the declared burr port: "
                     f"{original.get('reason')}; deployment refusals {reasons}")


def _deploy_kerf(live, hand, course, *, fit_height, anatomy_rule=False):
    """Mount the guarded cutter over the burr hole and seat its foot at the course start.

    The opt-in courses preview the straight seat first, then try deployment
    rolls only on shaft collision. The legacy course records its straight seat.
    """
    first = edge_quaternion(course[1], course[0])
    pilot = live.scene.properties['operativeExposureV1']['bodies']['bone']['pilotCenterMm']
    hand.prepare('craniotome', [pilot[0], pilot[1], course[0][2] + 20.], orientation=first, parameters=ROUTER)
    if fit_height:
        _seat_guarded_cutter(live, hand, course[0], first, anatomy_rule=anatomy_rule)
    else:
        hand.contact('Seat the guarded foot in the burr hole', course[0], orientation=first, duration=1.)


# The guarded course runs this far outside the declared bone-flap radius (the kerf's own width and clearance).
KERF_COURSE_OUTSET_MM = 1.2
DEFAULT_KERF_RADIUS_MM = 23.2       # the course of the 22 mm flap of every earlier recording
OPENING_RULE_SCHEMA = 'resectionlab.opening-by-rule.v1'


def uses_opening_rule(landmarks):
    rule = (landmarks or {}).get('openingRule')
    return isinstance(rule, dict) and rule.get('schema') == OPENING_RULE_SCHEMA


def kerf_radius(landmarks):
    """Course radius of the guarded kerf: the case's declared flap radius plus the outset (23.2 mm for 22 mm)."""
    radius = (landmarks or {}).get('boneRadiusMm')
    return DEFAULT_KERF_RADIUS_MM if radius is None else float(radius) + KERF_COURSE_OUTSET_MM


def cut_kerf(live, hand, *, speed=.3, chunk=10, course=None, seated=False, anatomy_rule=False):
    """Cut the full circumference with the guarded router's foot under the inner table."""
    if course is None:
        course = kerf_course(live.scene)
    if not seated:
        _deploy_kerf(live, hand, course, fit_height=anatomy_rule, anatomy_rule=anatomy_rule)
    dwell = 'OPERATIVE_KERF_FEED_REQUIRES_CUTTING_DWELL'
    index = 1
    stalled = 0
    while index < len(course):
        points = course[index - 1:index + chunk]
        travel = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        frames = [pose(b, edge_quaternion(b, a)) for a, b in zip(points, points[1:])]
        outcome = hand.action('Cut the guarded circumferential kerf', 'apply', max(.2, travel / speed), path=frames,
                              allowed_partial=(dwell,))
        if outcome['status'] == 'accepted':
            index += chunk
            stalled = 0
            continue
        # Thick bone ahead: hold the rotating cutter where it stopped until the
        # stock in front of its axis is cut, then go on from the next point.
        tip = np.asarray(hand.slot['position'])
        hand.action('Dwell while the cutter clears thick bone ahead', 'apply', 1.5,
                    at=tip, orientation=hand.slot['quaternion'])
        reached = int(np.argmin([math.dist(tip, c) for c in course[index - 1:index + chunk]])) + index - 1
        stalled = stalled + 1 if reached < index and math.dist(tip, points[0]) < .02 else 0
        if (seated or anatomy_rule) and stalled >= 8:
            raise ValueError('The guarded cutter made no progress after eight dwells at the same point')
        course[reached] = tip.tolist()
        index = reached + 1
    if body(hand.live, 'bone')['status'] != 'free':
        raise ValueError('Residual bony connections prevent flap mobilisation')
    hand.withdraw('Return the guarded cutter through the completed kerf')


def _burr(live, landmarks, left, right):
    perforate(live, right, anatomy_rule=uses_opening_rule(landmarks))


def _seat_planned_kerf(live, landmarks, left, right):
    course = planned_kerf(live, landmarks)
    _, top, bottom = _pilot_bounds(live.scene)
    _clear_guard_pilot(live, right, course, top, bottom)
    _deploy_kerf(live, right, course, fit_height=True)


def planned_kerf(live, landmarks):
    course = getattr(live, 'guarded_kerf_course', None)
    if course is None:
        course = kerf_course(live.scene, radius=kerf_radius(landmarks), fit_height=True)
        live.guarded_kerf_course = course
    return course


def _kerf(live, landmarks, left, right):
    strategy = landmarks.get('accessStrategyV1', {})
    if uses_opening_rule(landmarks):
        course = anatomical_course(live.scene, kerf_radius(landmarks))
        _, top, bottom = _pilot_bounds(live.scene)
        _clear_guard_pilot(live, right, course, top, bottom)
        cut_kerf(live, right, course=course, anatomy_rule=True)
    elif strategy.get('kerfPlanner') == 'interpolated-window-v1':
        cut_kerf(live, right, course=planned_kerf(live, landmarks), seated=True)
    else:
        cut_kerf(live, right)


def first_contact(hand, site, q, centres, *, above=8.):
    """Tip position over ``site`` where the mounted tool's working parts first touch a cell at ``centres``.

    The jaws close there, so the registered grip does not push the body.
    """
    from resectionlab.geometry import point_segment_distances
    from scipy.spatial.transform import Rotation
    parts = [(np.asarray(c['a']), np.asarray(c['b']), c['radiusMm']) for c in hand.slot['contactGeometry']
             if c['part'] != 'shaft']
    rotation = Rotation.from_quat(q)
    # A moved body occupies the grid cells its centres round to (table cells sit on integers).
    centres = np.rint(np.asarray(centres, dtype=float))
    near = centres[np.linalg.norm(centres[:, :2] - site[:2], axis=1) <= 6.]

    def touches(z):
        tip = np.array([site[0], site[1], z])
        for a, b, r in parts:
            a, b = tip + rotation.apply(a), tip + rotation.apply(b)
            # Distance to each cell's cube: shrink the point set by the half cell.
            d = point_segment_distances(near, a, b)
            if np.any(d <= r + .5):
                closest = near[d <= r + .87]
                for centre in closest:
                    t = np.clip((centre - a) @ (b - a) / max((b - a) @ (b - a), 1e-12), 0., 1.)
                    point = a + t * (b - a)
                    gap = np.maximum(np.abs(point - centre) - .5, 0.)
                    if np.linalg.norm(gap) <= r:
                        return True
        return False
    high = float(site[2] + above)
    low = float(site[2])
    if touches(high):
        raise ValueError('The grip site is covered from above')
    for _ in range(40):
        middle = (high + low) / 2
        if touches(middle):
            low = middle
        else:
            high = middle
    return np.array([site[0], site[1], high - .005])


def opposed_bone_purchase(live, hand, flap, cfg, landmarks):
    """Approach a source-bound edge with open stock cups, then close in place."""
    from scipy.spatial.transform import Rotation
    from host_rehearsal_frame import validate_bone_holder_plan

    plan = validate_bone_holder_plan(landmarks.get('boneHolderPurchaseV1'), live.case_hash,
                                     live.scene.identity, flap['cells'])
    cell = plan['sourceCell']
    opened, closed = plan['initialJawOpeningMm'], plan['terminalJawOpeningMm']
    tool = next(t for t in live.view['catalog'] if t['id'] == plan['instrument'])
    if [form for form in tool['physicalProfile']['parts'] if form == 'gripping-cup'] != plan['jawForms']:
        raise ValueError('The opposed holder route requires the declared stock cup geometry')
    planned = np.asarray(live.frame.point(plan['positionRasMm']))
    reference = live.scene.points([cfg['gripCell']])[0]
    target = np.asarray(flap['gripMm']) + planned - reference
    orientation = live.frame.quaternion(plan['quaternion'])
    axis = Rotation.from_quat(orientation).apply([0., 0., 1.])
    if hand.slot['instrument'] != 'bone_flap_holder':
        live.step('Select bone flap holder', {
            'slot': hand.side, 'operation': 'exchange', 'duration': .1, 'instrument': 'bone_flap_holder'})
    hand.action('Mount the open bone flap holder', 'place', at=hand.slot['position'],
                orientation=hand.slot['quaternion'], parameters={'jawOpeningMm': opened, 'forceN': 1.5})
    hand.action('Stage the open holder and approach the exposed edge', 'apply', 1.8,
                path=[pose(target - axis * 36, orientation), pose(target, orientation)])
    outcome = hand.action('Close both steel cups around the exposed edge', 'grasp', .3,
                          parameters={'jawOpeningMm': closed})
    jaws = next((event.get('jawSourceCells') for event in outcome['events']
                 if event['kind'] == 'exposure_body_grasped'), None)
    if not jaws or len(jaws) != 2 or any(cell not in jaw for jaw in jaws):
        raise ValueError('Both cups must engage the declared exposed edge')
    return orientation, axis


def _grasp_rule_flap(live, hand, flap):
    """Find working-cup contact and register the grip with the tool stationary."""
    site = np.asarray(flap['gripMm'])
    contact = first_contact(hand, site, DOWN, np.asarray(flap['centersMm']))
    spacing = live.scene.spacing[2]
    last_reason = 'no grip event at a previewed contact'
    for depth in spacing * np.array([0., .0625, .125, .25, .375, .5]):
        point = contact - [0., 0., depth]
        path = [pose(hand.slot['position']), pose(point)]
        action = {'slot': hand.side, 'operation': 'apply', 'duration': .8, 'path': path}
        preview = live.command('preview', action=action)
        if preview['status'] != 'accepted':
            last_reason = preview.get('reason') or preview['status']
            break
        hand.action('Bring the bone holder cups into contact with the free flap', 'apply', .8, path=path)
        grasp = {'slot': hand.side, 'operation': 'grasp', 'duration': .1}
        preview = live.command('preview', action=grasp)
        if preview['status'] == 'accepted' and any(
                event['kind'] == 'exposure_body_grasped' for event in preview.get('events', ())):
            hand.action('Register the stationary bone flap grip', 'grasp', .1)
            return
        last_reason = preview.get('reason') or last_reason
    raise ValueError(f'No verified working-cup purchase on the free flap: {last_reason}')


def _bone_transfer_height(live, held, finish):
    """Minimum horizontal transit height over represented stock below the swept flap."""
    field = Field(live)
    scene = field.scene
    points = np.asarray(held['centersMm'])
    center = points.mean(axis=0)
    sweep = np.vstack((points, points + [*(finish[:2] - center[:2]), 0.]))
    indices = np.rint(points / scene.spacing + scene.inverse[:3, 3]).astype(int)
    # The source field includes the moved body. Remove its current occupancy
    # from this private query, so it is not its own overhead obstacle.
    field.labels[tuple(indices.T)] = 0
    grid = sweep[:, :2] / scene.spacing[:2] + scene.inverse[:2, 3]
    lo = np.maximum(np.floor(grid.min(axis=0)).astype(int) - 1, 0)
    hi = np.minimum(np.ceil(grid.max(axis=0)).astype(int) + 2, scene.shape[:2])
    occupied = np.nonzero(field.labels[lo[0]:hi[0], lo[1]:hi[1]])[2]
    if not len(occupied):
        return float(center[2])
    top = scene.affine[2, 3] + occupied.max() * scene.spacing[2]
    return float(max(center[2], top + 2 * scene.spacing[2] + center[2] - points[:, 2].min()))


def move_bone(live, hand, *, closing=False, landmarks=None):
    """Grasp the bone flap at first cup contact, carry it to its rest or seat, release and withdraw.

    As the phantom's move_bone, but the cups close at first contact with the
    outer face of the grip column, since the dura lies directly under the flap
    where it is not stripped and a pushed flap would be driven into it.
    """
    from scipy.spatial.transform import Rotation
    exposure = live.scene.properties['operativeExposureV1']
    cfg = exposure['bodies']['bone']
    other = 'right' if hand.side == 'left' else 'left'
    parked = live.view['slots'][other]
    transfer_park = np.asarray(cfg['parkCenterMm']) + [42., -27., 21.]
    live.step('Retire the opposite instrument clear of the bone transfer', {
        'slot': other, 'operation': 'withdraw', 'duration': .55,
        'pose': {'position': transfer_park.tolist(), 'quaternion': parked['quaternion']},
    })
    flap = body(live, 'bone')
    opposed = exposure.get('boneHolderContactRevision') == 1
    anatomy_rule = not closing and uses_opening_rule(landmarks) and not opposed
    stationary = not closing and bool(landmarks and landmarks.get('accessStrategyV1')) and not opposed
    if opposed:
        orientation, axis = opposed_bone_purchase(live, hand, flap, cfg, landmarks or {})
    else:
        site = np.asarray(flap['gripMm'])
        hand.prepare('bone_flap_holder', site + [0., 0., 8.], parameters={'jawOpeningMm': 0., 'forceN': 1.5})
        if anatomy_rule:
            _grasp_rule_flap(live, hand, flap)
        elif stationary:
            contact = first_contact(hand, site, DOWN, np.asarray(flap['centersMm']))
            hand.action('Approach the free flap with the holder active', 'apply', .8,
                        path=[pose(hand.slot['position'], DOWN), pose(contact, DOWN)])
            hand.action('Register the stationary bone flap grip', 'grasp', .1)
        else:
            contact = first_contact(hand, site, DOWN, np.asarray(flap['centersMm']))
            hand.contact('Grasp ' + ('parked' if closing else 'freed') + ' bone flap', contact, operation='grasp')
    if body(live, 'bone')['heldBy'] != hand.side:
        raise ValueError('Bone holder has no measured material grip')
    if stationary or anatomy_rule:
        hand.action('Lift the held flap one millimetre along the table normal', 'move', .4,
                    at=np.asarray(hand.slot['position']) + [0., 0., 1.], orientation=DOWN)
    rest = np.asarray(cfg['restCenterMm'])
    park = np.asarray(cfg['parkCenterMm'])
    start, finish = (park, rest) if closing else (rest, park)
    held = body(live, 'bone')
    if opposed or anatomy_rule:
        # This sequence keeps the bone level throughout both transfers.
        held_center = np.asarray(held['gripMm']) - (live.scene.points([cfg['gripCell']])[0] - rest)
    else:
        held_center = np.mean(held['centersMm'], axis=0)
    offset = np.asarray(hand.slot['position']) - held_center
    lift_z = max(rest[2], park[2]) + 4.
    if anatomy_rule:
        lift_z = max(lift_z, _bone_transfer_height(live, held, finish))
    middle = (start + finish) / 2
    positions = [[start[0], start[1], lift_z], [middle[0], middle[1], lift_z], [finish[0], finish[1], lift_z], finish]
    if opposed or anatomy_rule:
        if anatomy_rule:
            orientation = DOWN
        for index, point in enumerate(positions):
            target = np.asarray(point) + offset
            settling = index == len(positions) - 1 or closing and index == 0
            duration = max(4., float(np.linalg.norm(target - hand.slot['position']))) if settling else .7
            label = ('Carry the level flap with registered cup purchase' if anatomy_rule else
                     'Carry the level flap with opposed cup purchase')
            hand.action(label, 'move', duration,
                        at=target, orientation=orientation)
    else:
        for point, tilt in zip(positions, [0., 12., 0., 0.], strict=True):
            rotation = Rotation.from_euler('y', tilt, degrees=True)
            q = (rotation * Rotation.from_quat(DOWN)).as_quat().tolist()
            hand.action('Carry held flap to ' + ('its original seat' if closing else 'its exterior support'),
                        'move', .7, at=np.asarray(point) + rotation.apply(offset), orientation=q)
    hand.action('Release ' + ('replaced' if closing else 'parked') + ' bone flap', 'release')
    if opposed:
        tip = np.asarray(hand.slot['position'])
        height = max(hand.clearance, tip[2] + 5.)
        hand.action('Withdraw the holder after releasing the supported flap', 'withdraw', 1.,
                    path=[pose(tip - axis * 36, orientation), pose([tip[0], tip[1], height], orientation),
                          pose([*hand.parking[:2], height], DOWN), pose(hand.parking, DOWN)])
    else:
        hand.withdraw('Withdraw bone holder')


def _park_bone(live, landmarks, left, right):
    move_bone(live, left, landmarks=landmarks)


CHECKPOINTS += [
    ('bone-pilot', 'bone', _burr),
    ('bone-kerf', 'bone', _kerf),
    ('bone-parked', 'bone', _park_bone),
]


def _incise_dura(live, landmarks, left, right):
    """Scissors along the dural seam at the depth of its deepest cells, then any remaining column."""
    from glioma_walkthrough_actions import seam_course
    course = [[x, y, z - .30] for x, y, z in chained(seam_course(live.scene, 'dura'))]
    angle = edge_quaternion(*course[:2])
    right.prepare('dural_scissors', course[0], orientation=angle, parameters={'jawOpeningMm': 0.})
    field = Field(live)
    # The closed scissors may touch only the dura itself.
    clearance = Clearance(right, (field.labels > 0) & ~field.mask('membrane'))
    first = shallow(clearance, course[0], angle, limit=1.)
    if first is None:
        raise ValueError('The first dural seam column has no clear depth')
    above = column_top(live.scene, first[0], first[1], field.labels) + 2.
    right.action('Approach the dura over the planned opening', 'move', .6, at=[first[0], first[1], above],
                 orientation=angle)
    right.action('Engage both dural cutting edges', 'apply', 1.,
                 path=vertical(clearance, [first[0], first[1], above], first, angle))
    contour(right, clearance, course, angle, field.labels, label='Divide the dural attachment with closed scissors')
    right.withdraw('Disengage the dural scissors from the divided course')
    remaining_columns(right, clearance, 'dura', heights=(.03, .1, .18, .25), labels=field.labels,
                      tool='dural_scissors')
    if body(live, 'dura')['status'] != 'incised':
        raise ValueError('Dural attachments remain intact')


def _reflect_dura(live, landmarks, left, right):
    # A vertical forceps keeps its handle clear of the scalp rolled back over the hinge.
    reflect_sheet(live, 'dura', right, left, cap_deg=0.)


CHECKPOINTS += [
    ('dura-incised', 'dura', _incise_dura),
    ('dura-open', 'dura', _reflect_dura),
]


# Removal rate assumed when timing aspirator actions, mm3 of tissue per second at full
# power: the host profile's declared capacity. The tip removes only what
# its ball touches as it advances: actions in a host 1277 run removed a median 2.7 and
# a 90th percentile 5.6 mm3/s of their running time (run z06, 811 debulking actions).
# A stalled tip dwells, so an optimistic rate costs dwell actions, a pessimistic one idle
# running time; both are recorded substeps. Runs at 8 and 40 mm3/s (z08, z07) removed
# 0.16 and 0.20 mm3 per recorded substep: the declared capacity wastes least.
CUSA_RATE = 40.


def _dural_opening(scene):
    """Inside of the reflected dural horseshoe, shrunk by the corticotomy and tip margins."""
    from host_resection_plan import CORTICAL_OFFSET_MM, TIP_MM, SWEEP_MARGIN_MM
    cells = scene.points(scene.properties['operativeExposureV1']['bodies']['dura']['cells'])
    radius = float(np.hypot(cells[:, 0], cells[:, 1]).max()) - 1.
    hinge = float(cells[:, 1].max()) - 1.
    margin = TIP_MM + CORTICAL_OFFSET_MM + SWEEP_MARGIN_MM

    def inside(x, y):
        r = radius - margin
        return (y <= 0. and math.hypot(x, y) <= r) or (0. < y <= hinge - margin and abs(x) <= r)
    return inside


def _touching(hand, tip, q, centres, roles):
    """Indices of ``centres`` whose cells the mounted tool's parts of ``roles`` touch with its tip at ``tip``."""
    from scipy.spatial.transform import Rotation
    rotation = Rotation.from_quat(q)
    hits = set()
    for c in hand.slot['contactGeometry']:
        if c['part'] not in roles:
            continue
        a, b = tip + rotation.apply(c['a']), tip + rotation.apply(c['b'])
        t = np.clip((centres - a) @ (b - a) / max((b - a) @ (b - a), 1e-12), 0., 1.)
        gap = np.maximum(np.abs(a + t[:, None] * (b - a) - centres) - .5, 0.)
        hits.update(np.flatnonzero(np.linalg.norm(gap, axis=1) <= c['radiusMm']).tolist())
    return hits


def _map_cortex(live, hand, centre):
    """Stimulate exposed cortex beside the planned corticotomy; with no functional evidence it reads unknown.

    The site is the nearest point within 4 mm whose first contact, from above,
    is cortex under the electrodes and nothing under the insulated arms.
    """
    scene = live.scene
    hand.prepare('cortical_probe', centre + [0., 0., 25.])
    if 'functionalMappingV1' in scene.properties:
        row = _probe_contact(live, hand, centre + [0., 0., 1.], 'cortical')
        hand.withdraw('Withdraw the cortical stimulation probe')
        return row
    field = Field(live)
    index = np.rint(scene.inverse[:3, :3] @ centre + scene.inverse[:3, 3]).astype(int)
    lo = np.maximum(index - [8, 8, 10], 0)
    block = field.labels[lo[0]:index[0] + 9, lo[1]:index[1] + 9, lo[2]:index[2] + 26]
    cells = np.argwhere(block > 0) + lo
    flat = np.ravel_multi_index(cells.T, scene.shape)
    centres = scene.points(flat)
    soft = np.isin(field.labels.ravel()[flat], [r['id'] for r in scene.regions if r['material'] == 'soft_tissue'])
    offsets = sorted(((x, y) for x in np.arange(-4., 4.01, 1.) for y in np.arange(-4., 4.01, 1.)),
                     key=lambda o: math.hypot(*o))
    for dx, dy in offsets:
        site = centre + [dx, dy, 0.]
        high, low = site[2] + 22., site[2] - 8.
        if _touching(hand, np.array([site[0], site[1], high]), DOWN, centres, ('working', 'shaft')):
            continue
        for _ in range(40):
            middle = (high + low) / 2
            if _touching(hand, np.array([site[0], site[1], middle]), DOWN, centres, ('working', 'shaft')):
                low = middle
            else:
                high = middle
        tip = np.array([site[0], site[1], high - .02])
        if _touching(hand, tip + [0., 0., .01], DOWN, centres, ('shaft',)):
            continue
        under = _touching(hand, tip, DOWN, centres, ('working',))
        if under and all(soft[k] for k in under):
            break
    else:
        raise ValueError('No exposed cortex beside the corticotomy for stimulation')
    hand.contact('Stimulate the cortex beside the planned corticotomy', tip, operation='apply',
                 parameters={'amplitudeMa': 1., 'frequencyHz': 50., 'pulseWidthUs': 200.})
    rows = [o for o in live.view['observations'] if o.get('probe') == 'cortical' and o.get('cells')]
    if not rows:
        raise ValueError('Mapping did not contact the exposed cortex')
    row = rows[-1]
    hand.withdraw('Withdraw the cortical stimulation probe')
    return row


def _probe_contact(live, hand, predicted, family):
    """Seek fresh electrode contact close to the observed surface."""
    # Assumed-research simulator settings only. Without a measured waveform,
    # polarity or response, the anatomy-only probe cannot clear patient function.
    settings = {'amplitudeMa': 1., 'frequencyHz': 400., 'pulseWidthUs': 500.}
    spacing = float(live.scene.spacing[2])
    # Assumed-research search tolerance of two working cells around the
    # measured surface. The operator does not know the scenario's actual sag.
    previous = live.view['operatorObservationV1']['mapping'].get(family)
    prior_index = previous.get('observationIndex') if previous else None
    for rise in np.arange(spacing, -2.5 * spacing, -.5 * spacing):
        hand.contact(f'Stimulate the {family} surface at first electrode contact',
                     predicted + [0., 0., rise], parameters=settings)
        row = live.view['operatorObservationV1']['mapping'].get(family)
        if row and row['observationIndex'] != prior_index and row.get('contactDetected'):
            return row
    raise ValueError(f'No fresh {family} stimulation contact near the observed surface')


def _navigation(live, hand, point):
    """Read the tracked preoperative image at a physically reached position."""
    before = live.view['operatorObservationV1']['navigation']
    previous_index = before['observationIndex'] if before else None
    hand.prepare('navigation_pointer', point + [0., 0., 6.])
    hand.action('Bring the tracked pointer to the operative site', 'move', .6, at=point)
    hand.action('Read the registered preoperative image at the pointer', 'inspect')
    reading = live.view['operatorObservationV1']['navigation']
    if not reading or reading['observationIndex'] == previous_index:
        raise ValueError('No fresh registered pointer reading at the selected site')
    hand.withdraw('Withdraw the tracked pointer')
    return reading


def _margin_decision(navigation, mapping):
    """Select a boundary from the registered image and observed probe result alone."""
    prior = navigation.get('imageRegion') or {}
    allowance = navigation['registration']['declaredTargetErrorRmsMm']
    nearby = [t for t in mapping.get('tracts', ())
              if t['estimatedDistanceMm'] is not None and t['estimatedDistanceMm'] <= allowance]
    if prior.get('material') == 'vessel':
        return 'vascular-risk', 'The registered pointer is over a vessel estimate. Stop before extending the wall.'
    if nearby or mapping.get('result') in ('model_estimate_response', 'supplied_evidence'):
        return 'functional-risk', ('Probe findings or a registered tract within the assumed registration error '
                                   'make the margin uncertain. Preserve this wall.')
    return 'uncertain-margin', ('The planned inner wall has been sampled. Navigation uses the preoperative image. '
                                'Shift, local function and remaining tumour extent are unresolved.')


def _corridor_note(plan):
    site = plan['surfaceMm']
    depths = [f"{abs(row['tableMm'][2] - site[2]):.1f} mm {row['expectedLayer'][:32]}"
              for row in plan['expectedDepthLandmarks']]
    neighbour = plan['nearestNamedStructure']
    clearance = plan['minimumEstimatedToolClearanceMm']
    constraint = (f"Nearest estimate {neighbour[:36]}, {clearance:.1f} mm from the tool."
                  if neighbour is not None and clearance is not None else 'Nearby structures incompletely mapped.')
    strategy = 'Sample superficial rim' if plan['strategy'] == 'superficial-rim-decompression' else 'Decompress centrally'
    return f"{strategy}. The preoperative image predicts {', '.join(depths)}. {constraint} Shift and function remain uncertain."


# Partial outcomes of an aspirator stroke that are accepted progress, not failure.
# A stalled tip (tissue still being aspirated) dwells; a shaft or retained-tissue
# contact found by the engine's swept check stops the stroke where it is, and the
# stroke continues from the accepted pose (closed loop: the plan is a prediction).
CUSA_PARTIALS = ('TISSUE_ASPIRATION_IN_PROGRESS', 'SHAFT_COLLISION', 'RETAINED_TISSUE_COLLISION',
                 'UNSUPPORTED_MATERIAL')
# Running time an action may waste by giving every segment the time of its slowest.
EQUAL_TIME_WASTE = .25
# Attempts at one pose that make no progress before the stroke gives that pose up.
CUSA_STUCK_LIMIT = 2
SUPPORTED_CUSA_INTERVAL_SECONDS = 2.


def _segment_reached(tip, points):
    """Index of the polyline segment (from points[k] to points[k + 1]) nearest to ``tip``."""
    best, index = np.inf, 0
    for k, (a, b) in enumerate(zip(points, points[1:])):
        d = b - a
        t = np.clip((tip - a) @ d / max(d @ d, 1e-12), 0., 1.)
        gap = np.linalg.norm(a + t * d - tip)
        if gap < best - 1e-9:
            best, index = gap, k
    return index


def _cusa_strokes(live, hand, strokes, *, max_seconds=25., max_poses=150, support_available=None):
    """Execute planned CUSA strokes closed-loop and return the count of each partial outcome.

    Descend on the planned line, work along it, stop and retrace the
    accepted path. The operative CUSA withdraws fully outside the head
    under the engine’s withdrawal guard between passes.
    """
    from host_resection_plan import EXTERIOR_Z, line_point, tool_quaternion
    counts = {'skippedPoses': 0}
    for number, stroke in enumerate(strokes, 1):
        forward = [pose(t, tool_quaternion(d)) for t, d in stroke['poses']]
        out = forward[-2:0:-1] + [pose(stroke['exit'][0], tool_quaternion(stroke['exit'][1]))]
        params = _aspirator_settings(live, stroke['power'])
        label = {'corticotomy': 'Open the corticotomy and transcortical corridor',
                 'debulk': 'Decompress the planned accessible lesion sector', 'margin': 'Work the cavity wall at low power'}[stroke['kind']]
        approach = np.asarray(stroke['approach'])
        path = [forward[0]] + ([pose(approach, forward[0]['quaternion'])]
                               if approach[2] < forward[0]['position'][2] - .5 else [])
        if number > 1 and 'cusaV4' in live.scene.properties:
            entry, axis = stroke['poses'][1]
            align = pose(line_point(np.asarray(entry), np.asarray(axis), EXTERIOR_Z), tool_quaternion(axis))
            hand.action('Remount and align the withdrawn aspirator outside the head', 'place',
                        path=[pose(hand.slot['position'], hand.slot['quaternion']), align], parameters=params)
        rest = _passive(hand, f'Align the aspirator on corridor line {number} and descend to the tissue face',
                        path, counts)
        if len(rest) == len(path):
            raise ValueError(f'The aspirator could not reach corridor line {number}')
        start = pose(hand.slot['position'], hand.slot['quaternion'])
        if support_available is not None and not support_available():
            counts['supportLost'] = True
            reached = 1
        else:
            reached = _active(hand, label, [start] + forward[1:], [0] + list(stroke['work'][1:]), params, counts,
                              max_seconds=max_seconds, max_poses=max_poses, support_available=support_available)
        if reached < len(forward):
            # The rest of the way in was given up: retrace only what was reached.
            out = forward[reached - 1:0:-1] + out[-1:]
        hand.action('Stop ultrasonic aspiration', 'deactivate')
        if 'cusaV4' in live.scene.properties:
            # An idle move through contacting cells compresses even the wall the
            # tool has just opened. The withdrawal guard checks newly touched
            # tissue on the reverse line and requires an actual exterior exit.
            entry, axis = stroke['poses'][1]
            exterior = pose(line_point(np.asarray(entry), np.asarray(axis), EXTERIOR_Z), tool_quaternion(axis))
            if math.dist(out[-1]['position'], exterior['position']) > .01:
                out.append(exterior)
            points = [hand.slot['position']] + [p['position'] for p in out]
            duration = max(.3, sum(map(math.dist, points[:-1], points[1:])) / 25.)
            hand.action('Withdraw along the opened stroke to the exterior', 'withdraw', duration, path=out)
            if counts.get('supportLost'):
                break
            continue
        rest = _passive(hand, 'Retrace the stroke out of the corridor', out, counts)
        if rest:
            # Tissue in the way: take it with the aspirator running.
            start = pose(hand.slot['position'], hand.slot['quaternion'])
            _active(hand, label, [start] + rest, [0] * (len(rest) + 1), params, counts,
                    max_seconds=max_seconds, max_poses=max_poses, entering=False)
            hand.action('Stop ultrasonic aspiration', 'deactivate')
    return counts


def _attempt(hand, label, operation, duration, **kwargs):
    """``hand.action`` that returns a refusal with a CUSA_PARTIALS reason as an outcome without progress."""
    try:
        return hand.action(label, operation, duration, allowed_partial=CUSA_PARTIALS, **kwargs)
    except ValueError:
        last = hand.live.attempts[-1]
        if last['status'] != 'rejected' or str(last['reason']).split(':', 1)[0] not in CUSA_PARTIALS:
            raise
        return {'status': 'rejected', 'reason': str(last['reason']).split(':', 1)[0], 'completedFraction': 0.}


def _passive(hand, label, path, counts, *, chunk=40):
    """Passive move along ``path``; returns the poses not reached when the engine stopped it."""
    for first in range(0, len(path), chunk):
        part = path[first:first + chunk]
        here = np.asarray(hand.slot['position'])
        travel = sum(math.dist(a['position'], b['position'])
                     for a, b in zip([{'position': here}] + part, part))
        outcome = _attempt(hand, label, 'move', max(.3, travel / 25.), path=part)
        if outcome['status'] != 'accepted':
            reason = outcome.get('reasonCode') or outcome['reason']
            counts['passive ' + reason] = counts.get('passive ' + reason, 0) + 1
            points = [here] + [np.asarray(p['position']) for p in part]
            reached = _segment_reached(np.asarray(hand.slot['position']), points)
            return path[first + reached:]
    return []


def _active(hand, label, poses, work, params, counts, *, max_seconds, max_poses, entering=True,
            support_available=None):
    """Aspirator running along ``poses`` (poses[0] is the current pose), closed-loop on partial outcomes.

    A stalled tip dwells on one segment at a time. A pose the tip cannot reach
    after CUSA_STUCK_LIMIT attempts is given up: on the way in the rest of the
    way in is skipped (the caller retraces what was reached); on the way out
    the tip dwells at full power before the next attempt.
    """
    progress = 'TISSUE_ASPIRATION_IN_PROGRESS'
    power = params['amplitude'] if 'amplitude' in params else params['power']
    index, stalled, stuck = 1, False, 0
    remaining_seconds = None
    if support_available is not None:
        # Confirm the other hand between short powered requests. Split a long
        # move along the planned line rather than speeding it up.
        max_poses = 1
    while index < len(poses):
        # The engine shares an action's time evenly between its segments and
        # stops at the first segment whose tip is still in contact, so each
        # segment gets the time of the slowest one. Segments join an action only
        # while that wastes at most EQUAL_TIME_WASTE of its running time: every
        # running substep is recorded. After a stall the tip dwells on one segment.
        end, costs = index, []
        while end < len(poses) and end - index < max_poses:
            trial = costs + [work[end] / (CUSA_RATE * power) * 1.5 + .15]
            if costs and (max(trial) * len(trial) > (1. + EQUAL_TIME_WASTE) * sum(trial)
                          or max(trial) * len(trial) > max_seconds):
                break
            costs = trial
            end += 1
        seconds = max(costs) * len(costs)
        if stalled:
            # A stalled tip has little left in contact; a short dwell, repeated if
            # needed, records fewer idle substeps than a long one.
            end = index + 1
            seconds = max(.4, costs[0])
        start = np.asarray(hand.slot['position'])
        path = poses[index:end]
        if remaining_seconds is not None:
            seconds = remaining_seconds
        remaining_seconds = None
        if support_available is not None and seconds > SUPPORTED_CUSA_INTERVAL_SECONDS:
            from scipy.spatial.transform import Rotation, Slerp
            fraction = SUPPORTED_CUSA_INTERVAL_SECONDS / seconds
            target = np.asarray(poses[index]['position'])
            orientation = Slerp([0., 1.], Rotation.from_quat([hand.slot['quaternion'], poses[index]['quaternion']]))
            path = [pose(start + fraction * (target - start), orientation(fraction).as_quat())]
            remaining_seconds = seconds - SUPPORTED_CUSA_INTERVAL_SECONDS
            seconds = SUPPORTED_CUSA_INTERVAL_SECONDS
        outcome = _attempt(hand, label, 'apply', min(30., max(.3, seconds)), path=path, parameters=params)
        if ('amplitude' in params and not getattr(hand.live, '_saved_cusa_contact', False)
                and any(e.get('kind') == 'cusa_contact' and (e.get('removedCells') or e.get('pendingCells'))
                        for e in outcome.get('events', ()))):
            # Parity witness only. This checkpoint does not select a tool path.
            hand.live.save('first-cusa-contact')
            hand.live._saved_cusa_contact = True
        if outcome['status'] == 'accepted':
            if support_available is not None and not support_available():
                counts['supportLost'] = True
                return index if remaining_seconds is not None else end
            if remaining_seconds is not None:
                continue
            index, stalled, stuck = end, False, 0
            continue
        remaining_seconds = None
        reason = outcome.get('reasonCode') or outcome['reason']
        counts[reason] = counts.get(reason, 0) + 1
        tip = np.asarray(hand.slot['position'])
        # Continue toward the end of the segment the accepted tip lies on.
        points = [start] + [np.asarray(poses[k]['position']) for k in range(index, end)]
        reached = index + _segment_reached(tip, points)
        if support_available is not None and not support_available():
            counts['supportLost'] = True
            return reached
        moved = np.linalg.norm(tip - start) > .05
        # A stalled tip is aspirating what it touches, which is progress even when it does not move.
        stalled_with_work = reason == progress and 'amplitude' not in params
        stuck = 0 if moved or reached > index or stalled_with_work else stuck + 1
        index = reached
        stalled = reason == progress
        if stuck < CUSA_STUCK_LIMIT:
            continue
        stuck = 0
        if entering:
            counts['skippedPoses'] += len(poses) - index
            return index
        _attempt(hand, label, 'apply', 2., path=[pose(tip, hand.slot['quaternion'])], parameters=params)
        counts['exitDwells'] = counts.get('exitDwells', 0) + 1
        if counts['exitDwells'] > 200:
            raise ValueError('The aspirator cannot leave its corridor')
    return len(poses)


def _aspirator_settings(live, power):
    profile = live.scene.properties.get('cusaV4')
    if profile is None:
        return {'power': power}
    # Research controls. Match irrigant to the model's cooling requirement;
    # lower the margin amplitude to the profile's tissue-sparing setting.
    amplitude = profile['sparingAmplitude'] if power < 1. else 1.
    return {'amplitude': amplitude, 'aspiration': profile['defaultAspiration'],
            'irrigation': amplitude * profile['irrigationRequiredMlPerMinute'], 'duty': 1.}


def _irrigate_and_suction(live, hand, centre):
    hand.prepare('irrigation', centre + [0., 0., 10.])
    nozzle = centre + [0., 0., 2.]
    hand.action('Bring the irrigation nozzle into the cavity', 'move', .6, at=nozzle)
    hand.contact('Irrigate the resection cavity', nozzle, duration=1.,
                 parameters={'flowMm3PerSecond': 20., 'depthMm': 2.})
    hand.withdraw('Withdraw the irrigation nozzle')
    removed = live.view['metrics']['fluidRemovedMm3']
    wet = [(int(c), v) for c, v in live.view['fluid'].items() if v > 1e-9]
    if not wet:
        raise ValueError('Irrigation left no retained fluid in the cavity')
    points = live.scene.points([c for c, _ in wet])
    reach = [(np.linalg.norm(q[:2] - centre[:2]) + abs(q[2] - centre[2]) * .2, q) for q in points
             if np.linalg.norm(q[:2] - centre[:2]) <= 3. and centre[2] - 8. <= q[2] <= centre[2] + 4.]
    if not reach:
        raise ValueError('No retained irrigation fluid within reach of the corridor')
    pool = min(reach, key=lambda r: r[0])[1]
    hand.prepare('frazier_suction', pool + [0., 0., 10.])
    hand.contact('Aspirate the irrigation pool', pool + [0., 0., 1.65], duration=.65,
                 parameters={'flowMm3PerSecond': 12.})
    hand.action('Hold the suction above the pool', 'apply', .8)
    if live.view['metrics']['fluidRemovedMm3'] <= removed:
        raise ValueError('Suction removed no field fluid')
    hand.withdraw('Withdraw the suction from the cleared cavity')


def _cottonoid_contact(live, site, radius):
    """Dressing-forceps tip over exposed cortex at the declared cottonoid site.

    The engine places the cottonoid when the jaws touch tissue within ``radius``
    of the site. If the corticotomy took the site cell, the jaws close from
    above on the nearest cell that is still the outermost in its column, so
    that both the tip and the touched cell stay within the site radius.
    """
    field = Field(live)
    scene = live.scene
    index = tuple(np.rint(scene.inverse[:3, :3] @ site + scene.inverse[:3, 3]).astype(int))
    if field.labels[index] and not field.labels[index[0], index[1], index[2] + 1:].any():
        return site + [0., 0., .25]
    soft = field.mask('soft_tissue')
    best = None
    for di in range(-2, 3):
        for dj in range(-2, 3):
            i, j = index[0] + di, index[1] + dj
            column = np.flatnonzero(field.labels[i, j])
            if not len(column) or not soft[i, j, column[-1]]:
                continue
            cell = scene.points([np.ravel_multi_index((i, j, column[-1]), scene.shape)])[0]
            tip = cell + [0., 0., .8]
            if np.linalg.norm(cell - site) <= radius - .1 and np.linalg.norm(tip - site) <= radius - .05:
                if best is None or np.linalg.norm(cell - site) < best[0]:
                    best = (np.linalg.norm(cell - site), tip)
    if best is None:
        raise ValueError('No exposed cortex remains within the declared cottonoid site')
    return best[1]


def _plan_mapped_corridor(live, right, obstacles, allowance):
    from host_resection_plan import plan_corridor
    observed = 'navigationV1' in live.scene.properties
    survey = _survey(live, right, np.zeros(3), opening=True) if observed else None
    # One complete fresh planning and mapping attempt is possible before any
    # cut. If the second exposure also changes, the rehearsal records a pause.
    for attempt in range(2):
        if observed:
            heights = _observed_heights(live.scene, survey)
        else:
            from host_resection_plan import exposed_surface_z
            heights = exposed_surface_z(live.scene, Field(live).labels != 0)
        pivot, strokes, assessment = plan_corridor(live.scene, heights,
                                                  opening=_dural_opening(live.scene), obstacles=obstacles,
                                                  navigation_allowance_mm=allowance)
        if pivot is None or not strokes:
            if observed:
                live.step('Pause because no observed entry satisfies the instrument and anatomical buffers', {
                    'slot': 'right', 'operation': 'assessResection', 'duration': 0,
                    'assessment': {'decision': 'pause', 'reason': 'limited-exposure', 'note': assessment['stopReason']}})
            raise ValueError('No working corridor on the available observations: ' + assessment['stopReason'])
        live.resection = {'pivot': pivot, 'plan': assessment}
        right.action('Review the preoperative ' + assessment['strategy'].replace('-', ' ') + ' corridor', 'inspect')
        live.rows[-1]['corridorAssessment'] = assessment
        site = np.asarray(assessment['surfaceMm'])
        if observed:
            _navigation(live, right, site + [0., 0., 3.])
        mapping = _map_cortex(live, right, site)
        if mapping['result'] in ('model_estimate_response', 'supplied_evidence'):
            if observed:
                live.step('Pause after the cortical probe response', {
                    'slot': 'right', 'operation': 'assessResection', 'duration': 0,
                    'assessment': {'decision': 'pause', 'reason': 'functional-risk',
                                   'note': 'Cortical stimulation requires a different entry or operator reassessment.'}})
            raise ValueError('Cortical stimulation requires a different entry or operator reassessment')
        if not observed:
            return strokes
        repeat = _survey(live, right, site, opening=True)
        comparison = _surface_change(live, survey, repeat, site)
        live.rows[-1]['preentrySurfaceComparison'] = comparison
        sampled = comparison['exposedColumns']
        column = np.rint(live.scene.inverse[:2, :3] @ site + live.scene.inverse[:2, 3]).astype(int).tolist()
        visible = any(row['column'] == column for row in sampled)
        largest = max((row['surfaceDistanceMm'] for row in sampled), default=0.)
        if visible and largest < min(live.scene.spacing) - 1.e-6:
            note = (_corridor_note(assessment) +
                    f" {len(sampled)} visible columns changed up to {largest:.1f} mm over {comparison['intervalSeconds']:.1f} s.")
            live.step('Choose the bounded corridor after cortical stimulation and navigation', {
                'slot': 'right', 'operation': 'assessResection', 'duration': 0,
                'assessment': {'decision': 'continue', 'reason': 'planned-accessible-tissue', 'note': note}})
            return strokes
        reason = ('The exposed entry column is obscured.' if not visible else
                  f'A column at the proposed entry changed by {largest:.1f} mm during mapping.')
        instruction = ('Recompute the entire tool corridor on the refreshed surface and repeat navigation and mapping.'
                       if attempt == 0 else 'Repeated inspection could not establish a stable visible entry. Defer cutting.')
        live.step('Reassess the changed entry before the corticotomy', {
            'slot': 'right', 'operation': 'assessResection', 'duration': 0,
            'assessment': {'decision': 'redirect' if attempt == 0 else 'pause',
                           'reason': 'limited-exposure' if visible else 'field-visibility',
                           'note': reason + ' ' + instruction}})
        if attempt:
            raise ValueError(instruction)
        survey = repeat
    raise AssertionError('Every planning attempt returns a corridor, redirects, or records a pause')


def _treat(live, landmarks, left, right):
    right.action('Inspect the exposed cortex and plan the corticotomy', 'inspect')
    # The assistant's idle instrument moves well clear of the aspirator's lines and handpiece.
    tip = np.asarray(left.slot['position'])
    # Beyond the reach of the aspirator's 184 mm handpiece on any line through the corticotomy.
    far = [0., -260., 140.]
    left.action('Park the idle assistant instrument clear of the corridor', 'withdraw', 1.5,
                path=[pose([tip[0], tip[1], max(tip[2], 140.)], left.slot['quaternion']),
                      pose([tip[0], -260., 140.], DOWN), pose(far, DOWN)])
    left.parking = far
    from resectionlab.surgical_motion import envelopes
    from resectionlab.surgical_tools import operative_tool_parameters
    public = live.view.get('operatorObservationV1') or live.view
    slot = public['slots']['left']
    row = next(t for t in live.view['catalog'] if t['id'] == slot['instrument'])
    obstacles = envelopes(row, operative_tool_parameters(row['id'], slot['parameters'], 3),
                          slot['position'], slot['quaternion'])
    allowance = (live.scene.properties.get('navigationV1') or {}).get('registration', {}).get(
        'targetRegistrationErrorRmsMm')
    strokes = _plan_mapped_corridor(live, right, obstacles, allowance)
    work = strokes
    if 'navigationV1' in live.scene.properties:
        margin = strokes[-1]
        if margin['kind'] != 'margin':
            raise ValueError('The bounded plan needs an explicit final inner-wall pass')
        # Store the originally proposed margin motion in the checkpoint
        # receipt. It can be used only after observing the newly exposed wall.
        live.rows[-1]['proposedMarginStroke'] = {
            'kind': 'margin', 'power': margin['power'], 'work': list(map(float, margin['work'])),
            'approach': np.asarray(margin['approach']).tolist(),
            'poses': [[np.asarray(p).tolist(), np.asarray(d).tolist()] for p, d in margin['poses']],
            'exit': [np.asarray(v).tolist() for v in margin['exit']]}
        work = strokes[:-1]
    right.prepare('cusa', work[0]['poses'][0][0], parameters=_aspirator_settings(live, 1.))
    live.resection['partials'] = _cusa_strokes(live, right, work)
    print(f'aspirator partial outcomes: {live.resection["partials"]}', flush=True)
    right.withdraw('Withdraw the aspirator through the corridor')


def _cavity_centre(live):
    for row in reversed(live.rows):
        if 'corridorAssessment' in row:
            return np.asarray(row['corridorAssessment']['estimatedLesionEntryMm'])
    raise ValueError('No observed corridor assessment for this treatment checkpoint')


def _return_assistant(live, hand):
    home = hands(live)[0].parking
    tip = np.asarray(hand.slot['position'])
    if np.linalg.norm(tip - home) > .1:
        # Split the exterior scrub-side transfer at working height: the
        # engine caps an individual segment at 250 mm, including in free air.
        height = max(140., tip[2])
        midpoint = (tip[:2] + np.asarray(home[:2])) / 2.
        hand.action('Return the assistant to the scrub side for field control', 'withdraw', 1.5, path=[
            pose([*tip[:2], height], hand.slot['quaternion']), pose([*midpoint, height], DOWN),
            pose([*home[:2], height], DOWN), pose(home, DOWN)])
    hand.parking = list(home)


def _checked_suction_support(live):
    from resectionlab import surgical_suction_traction as traction
    profile = live.scene.properties.get(traction.PROPERTY, {})
    return (profile.get('schema') == traction.SCHEMA
            and profile.get('acquisitionRevision') == traction.ACQUISITION_REVISION)


def _suction_purchase(live, hand):
    view = live.view
    public = view.get('operatorObservationV1') or {}
    return (public.get('stateId') == view['stateId']
            and public.get('suctionGrip', {}).get(hand.side, {}).get('engaged') is True)


def _support_witness(live, status):
    live.rows[-1]['suctionSupport'] = {'status': status, 'stateId': live.view['stateId']}


def _support_lip(live, hand, margin, centre):
    """Use the broad surface for the assistant's suction while the CUSA works in the narrow lumen."""
    from host_resection_plan import PreoperativeAnatomy, tool_quaternion
    from resectionlab import surgical_suction_traction as traction
    scene = live.scene
    check_purchase = _checked_suction_support(live)
    observed = _survey(live, hand, centre, opening=True)
    anatomy = PreoperativeAnatomy(scene)
    axis_xy = np.asarray(margin['poses'][-1][0])[:2]
    opening = _dural_opening(scene)
    allowance = scene.properties['navigationV1']['registration']['targetRegistrationErrorRmsMm']
    candidates = []
    for i, j, k in observed['columns']:
        if k is None:
            continue
        point = scene.points([np.ravel_multi_index((i, j, k), scene.shape)])[0]
        radial = point[:2] - axis_xy
        distance = float(np.linalg.norm(radial))
        # Assumed-research: two 1.5 mm working radii plus a one-cell gap;
        # use the assistant's side and let the two handles diverge outward.
        if not 4. <= distance <= 6. or radial[0] >= -2.:
            continue
        if (not opening(*point[:2]) or not np.isfinite(anatomy.cerebral_top[i, j])
                or point[2] > anatomy.cerebral_top[i, j] + .5 * scene.spacing[2]):
            continue
        if anatomy.risk_distance[i, j, k] < 1.5 + anatomy.cell_slack + allowance:
            continue
        candidates.append((distance, radial[0], i, j, point, radial / distance))
    if not candidates:
        return False
    _, _, _, _, point, radial = min(candidates)
    q = tool_quaternion([-radial[0] * .35, -radial[1] * .35, -1.])
    # Approach from outside the observed cortical face. This prescribed
    # clearance cannot establish that the mouth has engaged tissue.
    contact = point + [0., 0., .5 * scene.spacing[2] + 1.45]
    hand.prepare('frazier_suction', contact + [0., 0., 8.], orientation=q, parameters={'aspiration': 0.})
    hand.action('Position idle suction above the exposed lateral lip' if check_purchase
                else 'Bring the idle suction to the exposed lateral corticotomy lip',
                'move', .8, at=contact, orientation=q)
    suction = {'aspiration': .2, 'flowMm3PerSecond': 12.}
    profile = scene.properties.get(traction.PROPERTY, {})
    # Both fresh runs and pre-grip checkpoints start a new hold here.
    # Previously accepted actions replay with their recorded parameters.
    if (profile.get('schema') == traction.SCHEMA
            and 'brainShiftV1' in scene.properties and 'brainContinuumV1' not in scene.properties):
        suction[traction.SHIFT_REVISION_PARAMETER] = traction.HOLD_FRAME_REVISION
    hand.action('Check tissue purchase with low suction' if check_purchase
                else 'Apply low suction to stabilize the lip during the inner-wall pass',
                'activate', .4, parameters=suction)
    if check_purchase:
        has_purchase = _suction_purchase(live, hand)
        _support_witness(live, 'seated' if has_purchase else 'unseated')
        if not has_purchase:
            _release_lip(hand, withdraw_label='Withdraw the unseated suction from the lateral lip')
            return False
    # One quarter of a grid cell of outward countertraction; the engine permits
    # a hold, measures load and releases the tissue if the vacuum is exceeded.
    hand.action('Check that suction remains engaged during a short lateral movement' if check_purchase
                else 'Take up gentle lateral countertraction at the cavity lip',
                'move', .5, at=contact + np.r_[radial * .25 * scene.spacing[0], 0.], orientation=q)
    if check_purchase:
        has_purchase = _suction_purchase(live, hand)
        _support_witness(live, 'engaged-after-move' if has_purchase else 'support-lost')
        if not has_purchase:
            _release_lip(hand, withdraw_label='Withdraw suction after losing lip support')
            return False
    return True


def _release_lip(hand, *, withdraw_label=None):
    label = 'Set suction to zero before withdrawal' if withdraw_label else 'Release suction pressure at the lip before leaving it'
    hand.action(label, 'apply', .1, parameters={'aspiration': 0.})
    hand.action('Switch off the assistant suction', 'deactivate')
    hand.withdraw(withdraw_label or 'Lift the assistant suction off the corticotomy lip')


def _reassess_unassisted_wall(live, right, centre, wall):
    """The observed mapped face must still support the original bounded right-hand plan."""
    observed = _inspect_wall(live, right, centre)
    if observed is None:
        return False, 'field-visibility', 'The wall is obscured after suction withdrawal. Preserve the wall.'
    tolerance = .5 * float(min(live.scene.spacing))
    if np.linalg.norm(observed - wall) > tolerance:
        return False, 'uncertain-margin', 'The observed wall has moved since the probe reading. Preserve the wall.'
    navigation = _navigation(live, right, observed + [0., 0., 3.])
    material = (navigation.get('imageRegion') or {}).get('material')
    if material == 'vessel':
        reason, note = _margin_decision(navigation, {})
        return False, reason, note
    if material != 'tumor':
        return False, 'uncertain-margin', 'The renewed pointer does not support the sampled wall. Preserve it.'
    right.prepare('subcortical_probe', observed + [0., 0., 8.])
    try:
        mapping = _probe_contact(live, right, observed + [0., 0., 1.], 'subcortical')
    except ValueError as error:
        if str(error) != 'No fresh subcortical stimulation contact near the observed surface':
            raise
        right.withdraw('Clear the unconfirmed subcortical probe')
        return False, 'uncertain-margin', 'The refreshed wall has no confirmed probe contact. Preserve it.'
    right.withdraw('Withdraw the repeat subcortical stimulation probe')
    reason, note = _margin_decision(navigation, mapping)
    if reason != 'uncertain-margin':
        return False, reason, note
    if mapping.get('imageAssociation') != 'registered-preoperative':
        return False, 'uncertain-margin', 'The refreshed probe has no registered image association. Preserve the wall.'
    confirmed = _inspect_wall(live, right, centre)
    if confirmed is None:
        return False, 'field-visibility', 'The mapped wall is obscured after renewed navigation. Preserve the wall.'
    if np.linalg.norm(confirmed - observed) > tolerance:
        return False, 'uncertain-margin', 'The refreshed field and pointer do not jointly support the sampled wall. Preserve it.'
    return True, reason, note


def _repass(live, landmarks, left, right):
    """Reassess the deep wall with the available intraoperative evidence."""
    if 'navigationV1' not in live.scene.properties:
        right.action('Reassess the sampled cavity with functional and residual uncertainty', 'inspect')
        return
    _return_assistant(live, left)
    centre = _cavity_centre(live)
    wall = _inspect_wall(live, right, centre)
    if wall is None:
        # The axial view sees only the exposed fluid. Clear that fluid before
        # taking a depth or advancing the probe toward tissue.
        pools = _visible_pools(live, _survey(live, right, centre, opening=True), centre)
        if pools:
            pool = min(pools.values(), key=lambda row: np.linalg.norm(row[1][:2] - centre[:2]))[1]
            _clear_pool(left, pool)
        wall = _inspect_wall(live, right, centre)
        if wall is None:
            raise ValueError('The exposed wall remains obscured; no mapping contact can be selected')
    navigation = _navigation(live, right, wall + [0., 0., 3.])
    right.prepare('subcortical_probe', wall + [0., 0., 8.])
    mapping = _probe_contact(live, right, wall + [0., 0., 1.], 'subcortical')
    right.withdraw('Withdraw from the deep wall pending haemostasis and stopping assessment')
    reason, note = _margin_decision(navigation, mapping)
    # A preoperative pointer cannot establish residual. It can invalidate
    # a proposed pass when the pointer and the preoperative contour disagree.
    image_region = navigation.get('imageRegion') or {}
    if (reason == 'uncertain-margin' and image_region.get('material') == 'tumor'
            and mapping.get('imageAssociation') == 'registered-preoperative'):
        margin = next(row['proposedMarginStroke'] for row in reversed(live.rows) if 'proposedMarginStroke' in row)
        supported = _support_lip(live, left, margin, centre)
        checked = _checked_suction_support(live)
        proceed = True
        monitor = None
        if checked and not supported:
            proceed, reason, note = _reassess_unassisted_wall(live, right, centre, wall)
        if checked and supported:
            def monitor():
                return _suction_purchase(live, left)

        if proceed:
            right.prepare('cusa', margin['poses'][0][0], parameters=_aspirator_settings(live, margin['power']))
            support_lost = monitor is not None and not monitor()
            if support_lost:
                right.withdraw('Withdraw the idle aspirator after loss of left-hand support')
            else:
                result = _cusa_strokes(live, right, [margin], support_available=monitor)
                support_lost = bool(result.get('supportLost'))
                right.withdraw('Withdraw after the sampled inner-wall pass')
            if supported:
                if support_lost or (monitor is not None and not monitor()):
                    _support_witness(live, 'support-lost')
                    _release_lip(left, withdraw_label='Clear the assistant suction after losing lip support')
                    exposed = _inspect_wall(live, right, centre) is not None
                    reason = 'limited-exposure' if exposed else 'field-visibility'
                    note = 'Left-hand support was lost. Both tools are clear. Preserve the reassessed wall.'
                else:
                    _release_lip(left)
    elif reason == 'uncertain-margin':
        note = ('The registered image does not support the proposed additional pass. Preserve the wall; '
                'no intraoperative scan or measured functional response establishes a new boundary.')
    live.rows[-1]['marginDecision'] = {'decision': 'stop', 'reason': reason, 'note': note}


def _visible_pools(live, survey, centre):
    """Restrict the surgeon-facing visible mixed-fluid columns to the working bed."""
    from host_resection_plan import FAN_RADIUS_MM, TIP_MM
    pools = {}
    for row in survey['pools']:
        point = np.asarray(live.frame.point(row['topRasMm']))
        if np.linalg.norm(point[:2] - centre[:2]) <= FAN_RADIUS_MM + TIP_MM + live.scene.spacing[0]:
            pools[tuple(row['ij'])] = (row['mixedFluidMm3'], point)
    return pools


def _inspect_refill(live, hand, centre, *, interval=2.):
    """Observe whether mixed fluid recurs in an exposed patch while suction is off."""
    reading = _survey(live, hand, centre, interval=interval)
    before = _visible_pools(live, reading['before'], centre)
    after = _visible_pools(live, reading['after'], centre)
    gained = {ij: max(0., v - before.get(ij, (0.,))[0]) for ij, (v, _) in after.items()}
    return reading, after, gained


def _inspect_wall(live, hand, centre):
    after = _survey(live, hand, centre)['after']
    if after.get('centerObscured') or after['surfaceRasMm'] is None:
        return None
    return np.asarray(live.frame.point(after['surfaceRasMm'])) + [0., 0., .5 * live.scene.spacing[2]]


class AxialFieldAccess:
    """Test a vertical instrument against every visible column it would cross on descent."""

    def __init__(self, scene, frame, survey):
        from resectionlab.geometry import GeometryScene
        self.scene = scene
        self.grid = GeometryScene(np.zeros(scene.shape, dtype=bool), scene.affine)
        # Unknown rays may contain material all the way to the top of the working grid.
        self.heights = np.full(scene.shape[:2], scene.shape[2] - 1, dtype=int)
        self.visible = np.zeros(scene.shape[:2], dtype=bool)
        # Match the whole-device guard: the swept assembly at each midpoint
        # inflates *every* radius by half the substep's translation. Bound it
        # using the engine's declared linear sample spacing, plus 0.05 mm
        # assumed numerical clearance.
        self.motion_margin = .5 * min(.4, float(scene.spacing.min()) / 3.) + .05
        for i, j, k in survey['columns']:
            if k is not None:
                self.heights[i, j] = k
                self.visible[i, j] = True
        for row in survey['pools']:
            # Every visible fluid sample lies strictly above the top tissue in its column.
            # A fluid-opaque ray supplies this upper bound, never its underlying tissue depth.
            table = frame.point(row['topRasMm'])
            k = int(np.rint(scene.inverse[2, :3] @ table + scene.inverse[2, 3]))
            ij = tuple(row['ij'])
            self.heights[ij] = min(self.heights[ij], k - 1)

    def admits(self, instrument, tip, *, working_contact=None, orientation=DOWN):
        from resectionlab.geometry import capsule_voxel_indices
        from resectionlab.surgical_tool_profiles import assembly_segments, operative_profile
        from scipy.spatial.transform import Rotation
        tip = np.asarray(tip)
        rotation = Rotation.from_quat(orientation)
        for a, b, radius, role, _ in assembly_segments(operative_profile(instrument, 3), 0., 2):
            # Assumed numerical clearance in mm. A working electrode may reach only the
            # explicitly selected visible surface cell. The shaft must remain entirely clear.
            cells = capsule_voxel_indices(self.grid, tip + rotation.apply(a), tip + rotation.apply(b), radius + self.motion_margin)
            if not len(cells):
                continue
            contacts = cells[cells[:, 2] <= self.heights[cells[:, 0], cells[:, 1]]]
            if working_contact is not None and role == 'working':
                allowed = np.all(contacts == working_contact, axis=1)
                if instrument in ('bipolar_forceps', 'dressing_forceps') and len(contacts):
                    # The adjacent outermost voxels of this same *visible*
                    # wall can meet the working electrodes at zero power
                    # or the closed dressing jaws on their inspected face.
                    # Neither buried/obscured cells, higher neighboring walls
                    # nor any part of the insulated fork is granted contact.
                    i, j, k = contacts.T
                    allowed |= (self.visible[i, j] & (k == self.heights[i, j])
                                & (k == working_contact[2])
                                & (np.max(np.abs(contacts[:, :2] - working_contact[:2]), axis=1) <= 1))
                contacts = contacts[~allowed]
            if len(contacts):
                return False
        return True

    def bipolar_seat(self, cell):
        from scipy.spatial.transform import Rotation
        surface = self.scene.points([np.ravel_multi_index(tuple(cell), self.scene.shape)])[0]
        # Roll the still-closed jaws in exterior free space to fit an asymmetric
        # visible slot. These fractional-grid offsets stay within the electrode
        # contact tolerance; the subsequent stationary sense checks the actual fit.
        offsets = [(0., 0.), (-.2, 0.), (.2, 0.), (0., -.2), (0., .2)]
        for dx, dy in offsets:
            tip = surface + [dx, dy, .2]
            for roll in (0., 45., 90., 135.):
                q = (Rotation.from_euler('z', roll, degrees=True) * Rotation.from_quat(DOWN)).as_quat().tolist()
                if self.admits('bipolar_forceps', tip, working_contact=cell, orientation=q):
                    return tip, q
        return None

    def suction_tip(self, fluid):
        # The vacuum radius and shaft radius are both 1.5 mm on the mounted Frazier.
        # Search only poses picking up this observed fluid voxel, including a small
        # lateral offset on a sloped lip. Full vertical assembly clearance holds at
        # every higher position because these columns are filled to their surface.
        from resectionlab.surgical_tools import OPERATIVE_TOOLS
        radius = OPERATIVE_TOOLS['frazier_suction']['radiusMm']
        half = .5 * self.scene.spacing
        candidates = []
        for dx in (-half[0], 0., half[0]):
            for dy in (-half[1], 0., half[1]):
                for rise in (radius + half[2] - .05, radius, half[2]):
                    offset = np.array([dx, dy, rise])
                    if np.linalg.norm(np.maximum(np.abs(offset) - half, 0.)) < radius:
                        candidates.append((np.linalg.norm(offset), dx*dx + dy*dy, dx, dy, fluid + offset))
        for *_, tip in sorted(candidates, key=lambda row: row[:-1]):
            if self.admits('frazier_suction', tip):
                return tip
        return None


def _clear_pool(hand, point):
    live = hand.live
    survey = _survey(live, hand, point, opening=True)
    aim = AxialFieldAccess(live.scene, live.frame, survey).suction_tip(point)
    if aim is None:
        live.rows[-1]['suctionAccess'] = 'The full suction lumen cannot reach this visible fluid from above.'
        return None
    before = _survey(live, hand, point)['after']['mixedFluidMm3']
    hand.prepare('frazier_suction', aim + [0., 0., 8.], orientation=DOWN, parameters={'aspiration': 0.})
    hand.action('Lower idle suction through the surveyed clearance above the visible pool', 'move', .7, at=aim)
    hand.action('Aspirate the accessible pool without advancing the lumen', 'apply', 1.,
                parameters={'aspiration': .5, 'flowMm3PerSecond': 12.})
    hand.action('Release suction before lifting from the bed', 'apply', .1, parameters={'aspiration': 0.})
    hand.withdraw('Lift suction clear of the exposed bed')
    after = _survey(live, hand, point)['after']['mixedFluidMm3']
    return before - after if before is not None and after is not None else None


def _contact_bipolar(live, hand, aim):
    # The outer optical face is half a grid cell above its contacted material
    # centre. Seat 0.2 mm above the centre within the declared 0.35-mm
    # electrode circuit tolerance. The zero-power reading must confirm it.
    inspection = _survey(live, hand, aim)['after']
    if inspection['centerObscured'] or inspection['surfaceRasMm'] is None:
        return False
    surface = np.asarray(live.frame.point(inspection['surfaceRasMm']))
    cell = np.rint(live.scene.inverse[:3, :3] @ surface + live.scene.inverse[:3, 3]).astype(int)
    survey = _survey(live, hand, aim, opening=True)
    access = AxialFieldAccess(live.scene, live.frame, survey)
    if access.heights[tuple(cell[:2])] != cell[2]:
        return False
    seat = access.bipolar_seat(cell)
    if seat is None:
        return False
    tip, q = seat
    hand.prepare('bipolar_forceps', tip + [0., 0., 8.], orientation=q, parameters={'jawOpeningMm': 0., 'power': 0.})
    hand.action('Seat approximated bipolar electrodes without energy', 'apply', .8, at=tip, orientation=q,
                parameters={'jawOpeningMm': 0., 'power': 0.})
    hand.action('Check stationary electrode contact without energy', 'apply', .1, parameters={'power': 0.})
    circuit = live.view['operatorObservationV1'].get('bipolarContact')
    if not circuit or not circuit['contactDetected'] or circuit['actionNumber'] != live.rows[-1]['index']:
        hand.withdraw('Withdraw the unconfirmed bipolar circuit without delivering energy')
        return False
    contact = hand.action('Coagulate the localized recurrent focus with seated electrodes', 'apply', 1.2,
                          parameters={'power': .8, 'jawOpeningMm': 0.})
    if (not getattr(live, '_saved_bipolar_contact', False)
            and any(event['kind'] == 'bipolar_field' for event in contact.get('events', ()))):
        live.save('first-bipolar')
        live._saved_bipolar_contact = True
    hand.withdraw('Release bipolar and withdraw from the treated bed')
    return True


def _record_refill(live, observed, aim, reading, gains, uptake, *, allow_unavailable=False):
    before, after = reading['before'], reading['after']
    unavailable = None
    if before['mixedFluidMm3'] is None or after['mixedFluidMm3'] is None:
        unavailable = 'The exposed bed could not be observed for recurrent fluid'
    elif (before.get('centerHardwareOccluded') or after.get('centerHardwareOccluded')
          or before.get('hardwareOccludedColumns', 0) != after.get('hardwareOccludedColumns', 0)):
        unavailable = 'Hardware obscures a stable comparison of this field'
    if unavailable and not allow_unavailable:
        raise ValueError(unavailable)
    gain = None if unavailable else after['mixedFluidMm3'] - before['mixedFluidMm3']
    observed.append({'siteRasMm': live.frame.ras_point(aim), 'inspection': reading['actionNumber'],
                     'visibleFluidDecreaseAfterSuctionMm3': uptake, 'localFluidGainMm3': gain,
                     'largestColumnGainMm3': max(gains.values(), default=0.)})
    if allow_unavailable:
        observed[-1].update(startElapsedSeconds=before['elapsedSeconds'], endElapsedSeconds=after['elapsedSeconds'])
    return gain


def _refilling_focus(live, hand, aim, pools, short_gains, long_gains, visited):
    survey = _survey(live, hand, aim, opening=True)
    access = AxialFieldAccess(live.scene, live.frame, survey)
    clear = {(i, j): k for i, j, k in survey['columns'] if k is not None}
    for ij, change in sorted(long_gains.items(), key=lambda item: -item[1]):
        if change <= 0. or short_gains.get(ij, 0.) <= 0. or ij in visited or ij not in clear:
            continue
        cell = np.array([*ij, clear[ij]])
        point = live.scene.points([np.ravel_multi_index(tuple(cell), live.scene.shape)])[0]
        # Assumed-research optical localization tolerance: water within two
        # cells of this exposed face may well here. A pool several mm above a
        # different layer cannot establish a focal contact target behind it.
        if (np.linalg.norm(pools[ij][1] - point) <= 2. * live.scene.spacing[2] + 1.e-5
                and access.bipolar_seat(cell) is not None):
            return ij, point
    return None


def _place_field_hemostat(live, hand, aim, pools, gains):
    """Cover an accessible visible patch of distributed recurrence with one counted material."""
    from resectionlab.geometry import capsule_voxel_indices
    from resectionlab.surgical_operative_exposure import HEMOSTAT_RADIUS_MM as radius
    from scipy.spatial.transform import Rotation
    survey = _survey(live, hand, aim, opening=True)
    access = AxialFieldAccess(live.scene, live.frame, survey)
    current_pools = {tuple(row['ij']): np.asarray(live.frame.point(row['topRasMm'])) for row in survey['pools']}
    candidates = []
    for i, j, k in survey['columns']:
        if k is None:
            continue
        site = live.scene.points([np.ravel_multi_index((i, j, k), live.scene.shape)])[0]
        # Concentrate the finite dressing over visibly recurring columns; a covered
        # surface cannot establish that a bleeding source below it has stopped.
        # Visible fluid floating in a deep recess cannot indicate that a
        # superficial crest directly above it is a physically adjacent bed.
        face = site + [0., 0., .5 * live.scene.spacing[2]]
        pad = face + [0., 0., radius]
        score = sum(change for ij, change in gains.items() if ij in current_pools
                    and np.linalg.norm(pad - current_pools[ij]) <= radius + .5 * np.linalg.norm(live.scene.spacing))
        if score > 0.:
            candidates.append((-score, np.linalg.norm(site[:2] - aim[:2]), i, j, k, site))
    for _, _, i, j, k, site in sorted(candidates, key=lambda row: row[:-1]):
        face = site + [0., 0., .5 * live.scene.spacing[2]]
        rotations = [(Rotation.from_euler('z', roll, degrees=True) * Rotation.from_quat(DOWN)).as_quat().tolist()
                     for roll in (0., 45., 90., 135.)]
        q = next((q for q in rotations if access.admits('dressing_forceps', face, working_contact=[i, j, k], orientation=q)), None)
        if q is None:
            continue
        pad = face + [0., 0., radius]
        occupied = capsule_voxel_indices(access.grid, pad, pad, radius - 1.e-6)
        if any(level <= access.heights[a, b] for a, b, level in occupied):
            continue
        _survey(live, hand, face)
        reading = live.view['operatorObservationV1'].get('dressingSite')
        if not reading or np.linalg.norm(face - live.frame.point(reading['faceRasMm'])) > 1.e-5:
            continue
        hand.prepare('dressing_forceps', face + [0., 0., 8.], orientation=q, parameters={'jawOpeningMm': 0.})
        live.save('field-dressing-ready')
        live.step('Apply one counted haemostatic dressing to the visible recurrent field', {
            'slot': hand.side, 'operation': 'apply', 'duration': 1., 'fieldDressingRevision': 1,
            'fieldObservationIndex': reading['observationIndex'], 'pose': pose(face, hand.slot['quaternion'])})
        hand.withdraw('Leave the counted topical material in place and withdraw the forceps')
        live.save('field-hemostat')
        return face
    return None


def _uncovered_field_sites(live, hand, centre, prior_pools, prior_gains):
    from resectionlab.surgical_operative_exposure import HEMOSTAT_RADIUS_MM
    from resectionlab.surgical_resection_assessment import FIELD_RADIUS_MM
    survey = _survey(live, hand, centre, opening=True)
    tissue = {(i, j): k for i, j, k in survey['columns'] if k is not None}
    visible_pool = {tuple(row['ij']): np.asarray(live.frame.point(row['topRasMm'])) for row in survey['pools']}
    candidates = []
    covered = HEMOSTAT_RADIUS_MM + .5 * np.linalg.norm(live.scene.spacing[:2])
    for ij in sorted(tissue.keys() | visible_pool.keys()):
        site = (live.scene.points([np.ravel_multi_index((*ij, tissue[ij]), live.scene.shape)])[0]
                if ij in tissue else visible_pool[ij])
        gap = np.linalg.norm(site[:2] - centre[:2])
        if covered < gap <= FIELD_RADIUS_MM + live.scene.spacing[0]:
            candidates.append((ij, site))
    need = {ij for ij, change in prior_gains.items() if change > 0.
            and np.linalg.norm(prior_pools[ij][1][:2] - centre[:2]) > covered}
    if not candidates:
        return []
    chosen = []
    # Inspect every previously growing, uncovered column and at least two
    # distinct sides of the dressing. The region underneath stays unknown.
    while need:
        options = []
        for ij, site in candidates:
            reach = {key for key in need if np.linalg.norm(prior_pools[key][1][:2] - site[:2]) <= FIELD_RADIUS_MM}
            if reach:
                options.append((sum(prior_gains[key] for key in reach), ij, site, reach))
        if not options:
            return []
        _, _, next_site, reach = max(options, key=lambda row: row[:2])
        chosen.append(next_site)
        need -= reach
    if not chosen:
        chosen.append(min(candidates, key=lambda row: np.linalg.norm(row[1][:2] - centre[:2]))[1])
    opposite = max(candidates, key=lambda row: np.linalg.norm(row[1][:2] - chosen[0][:2]))[1]
    if np.linalg.norm(opposite[:2] - chosen[0][:2]) < 2. * live.scene.spacing[0]:
        return []
    if all(np.linalg.norm(opposite[:2] - q[:2]) >= live.scene.spacing[0] for q in chosen):
        chosen.append(opposite)
    return chosen


def _check_uncovered_field(live, hand, centre, observed, prior_pools, prior_gains):
    chosen = _uncovered_field_sites(live, hand, centre, prior_pools, prior_gains)
    if not chosen:
        return False
    quiet = True
    for site in chosen:
        reading, _, gains = _inspect_refill(live, hand, site, interval=20.)
        gain = _record_refill(live, observed, site, reading, gains, None)
        quiet &= (gain < live.scene.voxel_mm3 and max(gains.values(), default=0.) < live.scene.voxel_mm3
                  and not reading['after'].get('centerObscured'))
    return quiet


def _early_field_dressing(live, right, centre, observed, *, checked=False):
    """Seek distributed return in repeated short looks before the wall is obscured."""
    survey = _survey(live, right, centre, opening=True)
    wet = _visible_pools(live, survey, centre)
    if not wet:
        return None, {}, {}
    aim = max(wet.values(), key=lambda row: row[0])[1]
    short, _, first = _inspect_refill(live, right, aim)
    first_volume = _record_refill(live, observed, aim, short, first, None, allow_unavailable=checked)
    if first_volume is None or first_volume <= 0. or sum(change > 0. for change in first.values()) < 2:
        return None, {}, {}
    # Assumed-research timing. A second net rise and recurrence in two
    # distinct columns support a topical trial on a still-visible wall.
    repeat, pools, changes = _inspect_refill(live, right, aim, interval=4.)
    growth = _record_refill(live, observed, aim, repeat, changes, None, allow_unavailable=checked)
    distributed = {ij:change for ij, change in changes.items() if change > 0. and first.get(ij, 0.) > 0.}
    if growth is None or growth <= 0. or len(distributed) < 2:
        return None, {}, {}
    if checked and _field_return_footprint(short, repeat, intervals=(2., 4.)) is None:
        return None, {}, {}
    return _place_field_hemostat(live, right, aim, pools, distributed), pools, distributed


def _field_return_footprint(first, second, *, intervals=(20., 20.)):
    """Bind actual liquid sightlines, preserving unknown tissue depths."""
    if (second['actionNumber'] != first['actionNumber'] + 1 or first['aimRasMm'] != second['aimRasMm']
            or first['radiusMm'] != second['radiusMm']):
        return None
    timings = [reading[side]['elapsedSeconds'] for reading in (first, second) for side in ('before', 'after')]
    if not all(math.isclose(gap, seconds, rel_tol=0., abs_tol=1.e-6)
               for gap, seconds in zip(np.diff(timings), (intervals[0], 0., intervals[1]))):
        return None
    samples = [reading[side] for reading in (first, second) for side in ('before', 'after')]
    footprint = samples[0].get('assessableColumns')
    surface = samples[0].get('surfaceRasMm')
    if not footprint or surface is None:
        return None
    liquid_columns = [tuple(row[:2]) for row in footprint]
    depths = {ij: set() for ij in liquid_columns}
    unobscured = True
    for sample in samples:
        columns = sample.get('assessableColumns') or []
        if ([tuple(row[:2]) for row in columns] != liquid_columns or sample.get('surfaceRasMm') != surface
                or sample.get('centerObscured') or sample.get('centerHardwareOccluded')
                or sample.get('mixedFluidMm3') is None):
            return None
        for i, j, k in columns:
            if k is None:
                unobscured = False
            else:
                depths[i, j].add(k)
    if any(len(depth) > 1 for depth in depths.values()):
        return None
    return {'columns': {ij: next(iter(depth), None) for ij, depth in depths.items()},
            'unobscured': unobscured}


def _field_return_pair(live, hand, aim, observed):
    first, second = [_inspect_refill(live, hand, aim, interval=20.) for _ in range(2)]
    footprint = _field_return_footprint(first[0], second[0])
    regions = []
    column_gains = []
    for reading, _, gains in (first, second):
        start, end = reading['before'], reading['after']
        before, after = start.get('mixedFluidMm3'), end.get('mixedFluidMm3')
        region = None if before is None or after is None else after - before
        observed.append({'siteRasMm': live.frame.ras_point(aim), 'inspection': reading['actionNumber'],
                         'startElapsedSeconds': start['elapsedSeconds'], 'endElapsedSeconds': end['elapsedSeconds'],
                         'visibleFluidDecreaseAfterSuctionMm3': None, 'localFluidGainMm3': region,
                         'largestColumnGainMm3': max(gains.values(), default=0.)})
        regions.append(region)
        column_gains.append(gains)
    overlap = {ij: column_gains[0][ij] + column_gains[1][ij]
               for ij in column_gains[0].keys() & column_gains[1].keys()
               if column_gains[0][ij] > 0. and column_gains[1][ij] > 0.}
    record = observed[-1]
    threshold = live.scene.voxel_mm3
    record.update(comparedWithInspection=first[0]['actionNumber'],
                  betweenWindowGapSeconds=record['startElapsedSeconds'] - observed[-2]['endElapsedSeconds'],
                  summedObservedGainMm3=sum(regions) if None not in regions else None,
                  largestRecurringColumnGainMm3=max(overlap.values(), default=0.),
                  matchedLiquidFootprint=footprint is not None,
                  visibleAtAllSampleEndpoints=footprint is not None and footprint['unobscured'])
    # Preserve a transient above-resolution rise even if a later fall reduces
    # the regional total. Two recurring subthreshold local rises also count.
    returned = (footprint is not None and max(*regions, record['summedObservedGainMm3'],
                 observed[-2]['largestColumnGainMm3'], record['largestColumnGainMm3'],
                 record['largestRecurringColumnGainMm3']) >= threshold)
    quiet = record['visibleAtAllSampleEndpoints'] and not returned
    record['returnAssessment'] = ('below-sampling-resolution' if quiet else 'observed-return'
                                  if returned else 'changed-or-obscured-footprint')
    return {'aim': aim, 'footprint': footprint, 'record': record, 'quiet': quiet, 'returned': returned,
            'pools': second[1], 'gains': column_gains}


def _matching_return_coverage(before, after):
    return (before is not None and after is not None and before['unobscured'] and after['unobscured']
            and before['columns'] == after['columns'])


def _refresh_uncovered_sightline(live, hand, aim):
    """Re-aim only at the original sightline's newly observed face."""
    scene = live.scene
    i, j = np.rint(scene.inverse[:2, :3] @ aim + scene.inverse[:2, 3]).astype(int)
    survey = _survey(live, hand, aim, opening=True)
    for a, b, k in survey['columns']:
        if (a, b) == (i, j) and k is not None:
            return scene.points([np.ravel_multi_index((i, j, k), scene.shape)])[0]
    return None


def _undressed_field_sites(live, right, centre):
    from resectionlab.surgical_resection_assessment import FIELD_RADIUS_MM
    scene = live.scene
    survey = _survey(live, right, centre, opening=True)
    bed = tuple(np.rint(scene.inverse[:2, :3] @ centre + scene.inverse[:2, 3]).astype(int))
    required = {bed, *_visible_pools(live, survey, centre)}
    unmeasured = required.copy()
    clear = {(i, j): k for i, j, k in survey['columns'] if k is not None}
    sites = []
    # Cover the planned bed and each publicly visible nearby pool. A single
    # visible layer may need only one aim when there is no dressing to span.
    while unmeasured:
        options = []
        for ij in clear:
            reach = {key for key in unmeasured if np.linalg.norm(np.subtract(ij, key) * scene.spacing[:2])
                     <= FIELD_RADIUS_MM}
            if reach:
                options.append((len(reach), ij == bed, ij, reach))
        if not options:
            break
        _, _, ij, reach = max(options, key=lambda option: option[:3])
        sites.append(scene.points([np.ravel_multi_index((*ij, clear[ij]), scene.shape)])[0])
        unmeasured -= reach
    return sites, required


def _quiet_exposed_sites(pairs, required):
    checked = {ij for pair in pairs if pair['quiet'] for ij in pair['footprint']['columns']}
    return bool(pairs) and all(pair['quiet'] for pair in pairs) and required <= checked


def _checked_field_response(live, right, sites, required, observed, visited, examined):
    """Resolve exposed return with stable repeated observations and public contact."""
    pairs = []
    for aim in sites:
        pair = _field_return_pair(live, right, aim, observed)
        if not pair['quiet'] and not pair['returned']:
            refreshed = _refresh_uncovered_sightline(live, right, aim)
            if refreshed is not None:
                pair = _field_return_pair(live, right, refreshed, observed)
        pairs.append(pair)
    for index, pair in enumerate(pairs):
        if not pair['returned']:
            continue
        focus = _refilling_focus(live, right, pair['aim'], pair['pools'], *pair['gains'], examined)
        if focus is None:
            continue
        key, point = focus
        examined.add(key)
        if not _contact_bipolar(live, right, point):
            continue
        visited.add(key)
        # Assess all required exposed margins after treatment. The overlap of
        # two different optical footprints cannot establish haemostatic effect.
        response = [_field_return_pair(live, right, item['aim'], observed) for item in pairs]
        for earlier, later in zip(pairs, response, strict=True):
            if not _matching_return_coverage(earlier['footprint'], later['footprint']):
                later['record']['treatmentComparison'] = 'coverage-changed'
                return False
        after = response[index]
        region_before = pair['record']['summedObservedGainMm3']
        region_after = after['record']['summedObservedGainMm3']
        column_before = sum(window.get(key, 0.) for window in pair['gains'])
        column_after = sum(window.get(key, 0.) for window in after['gains'])
        reduced = region_after < region_before and column_after < column_before
        after['record'].update(treatmentComparison='same-exposed-footprint',
                               baselineInspection=pair['record']['inspection'],
                               sameRegionReturnBeforeTreatmentMm3=region_before,
                               sameRegionReturnAfterTreatmentMm3=region_after,
                               sameColumnReturnBeforeTreatmentMm3=column_before,
                               sameColumnReturnAfterTreatmentMm3=column_after,
                               reducedExposedReturn=reduced)
        return reduced and _quiet_exposed_sites(response, required)
    return _quiet_exposed_sites(pairs, required)


def _checked_dressed_field_response(live, right, face, pools, gains, observed, visited, examined):
    from resectionlab.surgical_operative_exposure import HEMOSTAT_RADIUS_MM
    sites = _uncovered_field_sites(live, right, face, pools, gains)
    covered = HEMOSTAT_RADIUS_MM + .5 * np.linalg.norm(live.scene.spacing[:2])
    required = {ij for ij, change in gains.items() if change > 0.
                and np.linalg.norm(pools[ij][1][:2] - face[:2]) > covered}
    return _checked_field_response(live, right, sites, required, observed, visited, examined)


def _dressed_field_response(live, right, face, pools, gains, observed, visited, examined):
    """Revisit exposed margins and give each independently localizable focus one trial."""
    if live.scene.properties.get('operativeExposureV1', {}).get('fieldCompositionRevision') == 1:
        return _checked_dressed_field_response(live, right, face, pools, gains, observed, visited, examined)
    while True:
        start = len(observed)
        resolution_quiet = _check_uncovered_field(live, right, face, observed, pools, gains)
        margin = observed[start:]
        if not margin:
            return False
        worst = max(margin, key=lambda row: max(row['localFluidGainMm3'], row['largestColumnGainMm3']))
        if resolution_quiet and worst['localFluidGainMm3'] <= 0. and worst['largestColumnGainMm3'] <= 0.:
            return True
        site = np.asarray(live.frame.point(worst['siteRasMm']))
        short, _, recent = _inspect_refill(live, right, site)
        _record_refill(live, observed, site, short, recent, None)
        extended, current_pools, changes = _inspect_refill(live, right, site, interval=20.)
        net = _record_refill(live, observed, site, extended, changes, None)
        # Compare equal twenty-second windows using the same per-window
        # criterion. Retain their observed sum for the debrief as well.
        cumulative = worst['localFluidGainMm3'] + net
        observed[-1]['comparedWithInspection'] = worst['inspection']
        observed[-1]['summedObservedGainMm3'] = cumulative
        if (resolution_quiet and net < live.scene.voxel_mm3 and
                max(changes.values(), default=0.) < live.scene.voxel_mm3 and
                not extended['after'].get('centerObscured')):
            return True
        focus = _refilling_focus(live, right, site, current_pools, recent, changes, examined)
        if focus is None:
            return False
        key, target = focus
        examined.add(key)
        if _contact_bipolar(live, right, target):
            visited.add(key)
        # Continue sampling the original affected footprint, including every
        # previously growing uncovered column. No treatment is driven by the
        # hidden ooze ledger or by an implicit assumption of haemostasis.


def _local_haemostasis(live, left, right):
    """Localize refilling after washout, treat the contacted face, then observe again."""
    centre = _cavity_centre(live)
    observed = []
    visited = set()
    examined = set()
    checked = getattr(live.scene, 'properties', {}).get('operativeExposureV1', {}).get('fieldCompositionRevision') == 1
    dressing, initial_pools, initial_changes = _early_field_dressing(live, right, centre, observed, checked=checked)
    pause_reason = None
    if checked and dressing is not None:
        quiet = _dressed_field_response(live, right, dressing, initial_pools, initial_changes, observed, visited, examined)
        if not quiet:
            pause_reason = ('Matched paired observations have not established quiet exposed margins after the counted '
                            'dressing. Covered bleeding remains unknown. Pause for reassessment.')
    elif checked:
        sites, required = _undressed_field_sites(live, right, centre)
        if not _checked_field_response(live, right, sites, required, observed, visited, examined):
            pause_reason = ('Matched paired observations have not established a quiet exposed bed. '
                            'Pause for reassessment of the unresolved field.')
    aim = centre.copy()
    while not checked:
        if dressing is not None:
            if not _dressed_field_response(live, right, dressing, initial_pools, initial_changes, observed, visited, examined):
                pause_reason = 'The uncovered field still refills and no further independently localizable contact is accessible.'
            break
        survey = _survey(live, right, aim, opening=True)
        wet = _visible_pools(live, survey, centre)
        if wet:
            access = AxialFieldAccess(live.scene, live.frame, survey)
            ranked = (sorted(wet.values(), key=lambda row: np.linalg.norm(row[1][:2] - aim[:2]))
                      if visited else sorted(wet.values(), key=lambda row: -row[0]))
            pool = next((point for _, point in ranked if access.suction_tip(point) is not None), None)
            aim = ranked[0][1].copy()
            uptake = None
            if pool is not None:
                uptake = _clear_pool(left, pool)
                # Inspect the original wet bed even when only its edge can be evacuated.
        else:
            uptake = 0.
        # Compare local columns as well as the whole patch: fluid can move
        # between columns without changing the total in view.
        reading, pools, gains = _inspect_refill(live, right, aim)
        gain = _record_refill(live, observed, aim, reading, gains, uptake)
        if not any(gains.values()) and gain < live.scene.voxel_mm3 and not reading['after'].get('centerObscured'):
            break
        if not gains or max(gains.values()) <= 0:
            raise ValueError('An obscured or increasing pool has no localized recurrence to reassess')
        ij = max(gains, key=lambda key: (gains[key], pools[key][0], key))
        short_gains = gains
        # Clear the growing column and look again at that site. A transient
        # redistribution in the first look cannot justify delivering energy.
        aim = pools[ij][1].copy()
        uptake = _clear_pool(left, aim)
        repeat, pools, gains = _inspect_refill(live, right, aim, interval=20.)
        gain = _record_refill(live, observed, aim, repeat, gains, uptake)
        if (gain < live.scene.voxel_mm3 and max(gains.values(), default=0.) < live.scene.voxel_mm3
                and not repeat['after'].get('centerObscured')):
            # No additional voxel-equivalent of regional or focal refill over
            # the longer window. Smaller measured changes remain in the receipt.
            break
        if gain < live.scene.voxel_mm3:
            raise ValueError('Persistent movement of mixed fluid without net focal refilling')
        # Select a recurring spot only if it was visible in both windows and
        # the working jaws and insulated fork can actually reach that wall.
        focus = _refilling_focus(live, right, aim, pools, short_gains, gains, examined)
        if focus is not None:
            key, point = focus
            examined.add(key)
            # Regional volume is interpretable only over the *same* optical
            # footprint and interval. A reduction at one exposed point does
            # not establish control elsewhere.
            baseline, _, baseline_changes = _inspect_refill(live, right, point, interval=20.)
            region_before = _record_refill(live, observed, point, baseline, baseline_changes, None)
            if baseline_changes.get(key, 0.) > 0. and _contact_bipolar(live, right, point):
                visited.add(key)
                after, response_pools, response = _inspect_refill(live, right, point, interval=20.)
                region_after = _record_refill(live, observed, point, after, response, None)
                observed[-1]['sameColumnGainBeforeTreatmentMm3'] = baseline_changes[key]
                observed[-1]['sameColumnGainAfterTreatmentMm3'] = response.get(key, 0.)
                observed[-1]['sameRegionGainBeforeTreatmentMm3'] = region_before
                observed[-1]['sameRegionGainAfterTreatmentMm3'] = region_after
            # Re-survey all other visible recurring sites before giving up.
            # Each must independently pass both recurrence windows, fresh
            # surface geometry and stationary electrode contact. Each is
            # attempted once even when energy at an earlier site was ineffective.
            aim = point
            continue
        dressing = _place_field_hemostat(live, right, aim, pools, gains)
        if dressing is not None:
            initial_pools, initial_changes = pools, gains
            continue
        pause_reason = 'Recurrent mixed fluid remains after the available safe local manoeuvres.'
        break
    if pause_reason is not None:
        label = ('Pause for reassessment of the exposed bed' if checked else
                 'Pause with recurrent mixed fluid and reassess the exposed bed')
        live.step(label, {
            'slot': 'right', 'operation': 'assessResection', 'duration': 0,
            'assessment': {'decision': 'pause', 'reason': 'field-visibility', 'note': pause_reason}})
    live.rows[-1]['haemostasisReview'] = {
        'localInspections': observed, 'bipolarSitesTreated': len(visited),
        'retainedFieldDressingRasMm': None if dressing is None else live.frame.ras_point(dressing),
        'scope': 'Axial mixed-fluid observation, one voxel-equivalent reporting threshold. Hidden bleeding remains unknown.'}
    if checked:
        review = live.rows[-1]['haemostasisReview']
        review['exposedBedAssessment'] = 'paired-below-sampling-resolution' if pause_reason is None else 'unresolved'
        if dressing is not None:
            review['dressingEffect'] = 'unknown'
    if pause_reason is not None:
        raise ValueError(pause_reason)


def _finish_treatment(live, landmarks, left, right):
    _return_assistant(live, left)
    cfg = live.scene.properties['operativeExposureV1']
    from glioma_walkthrough_actions import put, retrieve
    cottonoid_site = np.asarray(cfg['cottonoidSiteMm'])
    if 'functionalMappingV1' in live.scene.properties:
        contact = _inspect_wall(live, right, cottonoid_site)
        # A fixed dressing location on the old image can be above a shifted
        # cortex. Place a protective pad only when the observed surface still
        # meets the declared placement site, clear of the assessed cavity.
        if (contact is None or np.linalg.norm(contact - cottonoid_site) > live.scene.spacing[2]
                or np.linalg.norm(cottonoid_site[:2] - _cavity_centre(live)[:2]) <= cfg['siteRadiusMm'] + 3.):
            contact = None
    else:
        contact = _cottonoid_contact(live, cottonoid_site, cfg['siteRadiusMm'])
    if contact is not None:
        put(right, 'dressing_forceps', 'Protect exposed cortex beside the working bed with a counted cottonoid',
            contact, parameters={'jawOpeningMm': 0.})
    if 'vesselBleedingV1' in live.scene.properties:
        _local_haemostasis(live, left, right)
    else:
        _irrigate_and_suction(live, right, _cavity_centre(live))
    if contact is not None:
        cottonoid = next(o for o in live.view['operativeExposureV1']['objects'] if o['kind'] == 'cottonoid')
        retrieve(right, 'dressing_forceps', 'Retrieve the protective cottonoid for the final count',
                 np.asarray(cottonoid['positionMm']) + [0., 0., cottonoid['radiusMm'] + .15])
    right.action('Review the cavity, the field and the material count', 'inspect')
    if 'functionalMappingV1' in live.scene.properties:
        decision = dict(next(row['marginDecision'] for row in reversed(live.rows) if 'marginDecision' in row))
        review = next((row['haemostasisReview'] for row in reversed(live.rows) if 'haemostasisReview' in row), None)
        if review and review.get('retainedFieldDressingRasMm') is not None:
            samples = review['localInspections']
            last = samples[-1]
            previous = next((row for row in samples if row['inspection'] == last.get('comparedWithInspection')), None)
            windows = (f"{previous['localFluidGainMm3']:.2f} then {last['localFluidGainMm3']:.2f}"
                       if previous is not None else f"{last['localFluidGainMm3']:.2f}")
            field_note = f"Retained one topical dressing. Exposed fluid gain {windows} mm³ per 20 s. Covered bleeding is unknown."
            if cfg.get('fieldCompositionRevision') == 1:
                field_note = ('Retained one topical dressing. Paired 20 s observations of the same exposed margins remained '
                              'below the modeled sampling threshold. Covered bleeding is unknown.')
            decision['note'] = decision['note'][:319-len(field_note)].rstrip() + ' ' + field_note
        live.step('Stop at the sampled inner wall before closing', {
            'slot': 'right', 'operation': 'assessResection', 'duration': 0,
            'assessment': decision})


CHECKPOINTS += [
    ('after-cusa', 'treatment', _treat),
    ('after-repass', 'treatment', _repass),
    ('after-treatment', 'treatment', _finish_treatment),
]


def contact_along(hand, site, q, direction, centres, *, start=10., press=0.):
    """Tip position on the line ``site + s * direction`` where the working parts first touch a cell at ``centres``.

    ``press`` mm further along the line seats the jaws on the touched cell: the
    engine keeps a registered grip while a gripped cell centre lies within the
    jaw radius plus a cell's half diagonal, which a first touch at a cell
    corner meets only at its limit.
    """
    from scipy.spatial.transform import Rotation
    parts = [(np.asarray(c['a']), np.asarray(c['b']), c['radiusMm']) for c in hand.slot['contactGeometry']
             if c['part'] != 'shaft']
    rotation = Rotation.from_quat(q)
    # A moved body occupies the grid cells its centres round to (table cells sit on integers).
    centres = np.rint(np.asarray(centres, dtype=float))
    near = centres[np.linalg.norm(centres - site, axis=1) <= 8.]
    direction = np.asarray(direction, dtype=float) / np.linalg.norm(direction)

    def touches(s):
        tip = site + s * direction
        for a, b, r in parts:
            a, b = tip + rotation.apply(a), tip + rotation.apply(b)
            for centre in near:
                t = np.clip((centre - a) @ (b - a) / max((b - a) @ (b - a), 1e-12), 0., 1.)
                gap = np.maximum(np.abs(a + t * (b - a) - centre) - .5, 0.)
                if np.linalg.norm(gap) <= r:
                    return True
        return False
    high, low = start, -2.
    if touches(high):
        raise ValueError('The regrasp line starts inside the sheet')
    for _ in range(40):
        middle = (high + low) / 2
        if touches(middle):
            low = middle
        else:
            high = middle
    return site + (high - .005 - press) * direction


def return_sheet(live, name, holding, assistant, *, cap_deg=70.):
    """Regrasp a reflected sheet, remove the stay, turn it back and release it seated.

    The forceps approaches along the outer normal tipped at most ``cap_deg``
    from vertical (vertical for the dura, clear of the rolled scalp).
    """
    from resectionlab.surgical_exposure_geometry import grip_trajectory
    from scipy.spatial.transform import Rotation
    from glioma_bimanual_routes import retained_site
    sheet = body(live, name)
    angle = sheet['angleRad']
    site = np.asarray(sheet['gripMm'])
    cap = math.radians(cap_deg)
    outward = normal(min(angle, cap))
    q = turned(angle, cap)
    holding.prepare('membrane_forceps', site + 10. * outward, orientation=q,
                    parameters={'jawOpeningMm': 0., 'forceN': 1.2})
    holding.action('Bring the forceps to the reflected ' + name, 'move', .6, at=site + 10. * outward, orientation=q)
    # An oblique approach first touches a cell at its corner; press 0.3 mm to seat the jaws.
    contact = contact_along(holding, site, q, outward, np.asarray(sheet['centersMm']), press=.3 if cap_deg else 0.)
    grasp = holding.contact('Regrasp the reflected ' + name, contact, operation='grasp', orientation=q)
    if not any(e['kind'] == 'exposure_body_grasped' and e['body'] == name for e in grasp['events']):
        raise ValueError('The forceps did not register the ' + name + ' grip')
    offset = np.asarray(body(live, name)['gripOffsetMm'])
    stay = next(o for o in live.view['operativeExposureV1']['objects']
                if o['kind'] == 'retaining-stay' and o['body'] == name and o['status'] == 'placed')
    oblique = (Rotation.from_euler('y', -22., degrees=True)
               * Rotation.from_quat(edge_quaternion([0, 0], [0, 1]))).as_quat().tolist()
    retrieve_stay(live, name, assistant, orientation=oblique)
    angles = np.linspace(angle, 0., 21)[1:]
    path = [pose(np.asarray(grip_trajectory(live.scene, name, a)) + offset, turned(a, cap)) for a in angles]
    for index in range(0, len(path), 4):
        operation = 'grasp' if index + 4 >= len(path) else 'move'
        holding.action('Return ' + name + ' about its attachments', operation, .6, path=path[index:index + 4])
    holding.action('Release the reapproximated ' + name, 'release')
    back_off(holding, 'Withdraw ' + name + ' forceps', normal(0.))
    if body(live, name)['status'] != 'seated':
        raise ValueError(f'The {name} did not seat: {body(live, name)["status"]}')


def _close_dura(live, landmarks, left, right):
    from glioma_walkthrough_actions import close_sites
    return_sheet(live, 'dura', right, left, cap_deg=0.)
    close_sites(live, 'dura', right)


def _replace_bone(live, landmarks, left, right):
    from glioma_walkthrough_actions import close_sites
    move_bone(live, left, closing=True, landmarks=landmarks)
    close_sites(live, 'bone', right)


def _close_scalp(live, landmarks, left, right):
    from glioma_walkthrough_actions import close_sites
    # No Raney clip was placed on the scalp edge, so none is retrieved; no
    # scalp vascular port exists to seal.
    return_sheet(live, 'scalp', right, left)
    close_sites(live, 'scalp', right)
    right.action('Review fixation, scalp approximation and the final object count', 'inspect')
    states = {name: body(live, name)['status'] for name in ('dura', 'bone', 'scalp')}
    if states != {'dura': 'closed', 'bone': 'fixed', 'scalp': 'closed'}:
        raise ValueError(f'Closure remains incomplete: {states}')
    if not live.view['operativeExposureV1']['complete']:
        raise ValueError('The endpoint still has an object in the field or an instrument inside')


CHECKPOINTS += [
    ('dura-closed', 'closure', _close_dura),
    ('bone-fixed', 'closure', _replace_bone),
    ('scalp-closed', 'closure', _close_scalp),
]


def retrieve_stay(live, name, hand, *, orientation):
    """Take the retaining stay off a regrasped sheet, carry it to the exterior count and withdraw.

    As retained_site(retrieve=True), but the stay leaves along whichever of
    its surface normal, straight up or their bisector the engine previews as
    clear, since on a curved, thick or folded sheet the normal can point into
    neighbouring tissue.
    """
    from glioma_bimanual_routes import external_route
    stay = next(o for o in live.view['operativeExposureV1']['objects']
                if o['kind'] == 'retaining-stay' and o['body'] == name and o['status'] == 'placed')
    tool = 'raney_clip_applier'
    if hand.slot['instrument'] != tool:
        live.step('Select ' + tool, dict(slot=hand.side, instrument=tool, operation='exchange', duration=.1))
    hand.action('Mount ' + tool + ' at the parked hand', 'place', at=hand.slot['position'],
                orientation=hand.slot['quaternion'], parameters={'jawOpeningMm': 0.})
    origin = pose(hand.slot['position'], hand.slot['quaternion'])
    path, contact = external_route(hand, stay['positionMm'], orientation, operation='grasp',
                                   parameters={'jawOpeningMm': 0.}, expected_event='exposure_object_grasped',
                                   expected_object=stay['id'], surface_normal=stay['normal'],
                                   object_radius=stay['radiusMm'])
    hand.action('Approach beside the supporting hand', 'move', .7, path=path)
    result = hand.action('Retrieve the ' + name + ' retaining stay', 'grasp', .35, at=contact['position'],
                         orientation=contact['quaternion'])
    if not any(e.get('kind') == 'exposure_object_grasped' and e.get('objectId') == stay['id'] for e in result['events']):
        raise ValueError('The applier did not grasp the ' + name + ' stay')
    up = np.array([0., 0., 1.])
    normal_ = np.asarray(stay['normal'])
    tip = np.asarray(contact['position'])
    lift, reasons = None, set()
    # The normal, straight up and their bisector first, then a spread of directions.
    golden = math.pi * (3. - math.sqrt(5.))
    spread = [np.array([math.cos(golden * k) * math.sqrt(1 - z * z), math.sin(golden * k) * math.sqrt(1 - z * z), z])
              for k, z in enumerate(np.linspace(.95, -.3, 24))]
    for direction in (normal_, (normal_ + up) / np.linalg.norm(normal_ + up), up, *spread):
        for distance in (3.5, 2.):
            free = tip + distance * direction
            # The closed jaws keep their grip on the stay while it is carried.
            action = dict(slot=hand.side, operation='grasp', duration=.35,
                          pose={'position': free.tolist(), 'quaternion': contact['quaternion']})
            preview = live.command('preview', expectedStateId=live.view['stateId'], expectedEpisodeId=live.episode,
                                   action=action)
            if preview['status'] == 'accepted':
                lift = free
                break
            reasons.add(str(preview.get('reason')))
        if lift is not None:
            break
    if lift is None:
        raise ValueError('No clear direction to lift the ' + name + ' stay off the sheet: ' + ', '.join(sorted(reasons)))
    hand.action('Lift the stay away from the retained surface', 'grasp', .35, at=lift.tolist(),
                orientation=contact['quaternion'])
    outside = lift.copy()
    outside[2] = max(hand.clearance, lift[2] + 5.)
    hand.action('Carry the stay to the exterior count', 'grasp', .8, at=outside.tolist(),
                orientation=contact['quaternion'])
    hand.action('Release the retrieved stay at the exterior', 'release')
    if not any(o['id'] == stay['id'] and o['status'] == 'retrieved' for o in live.view['operativeExposureV1']['objects']):
        raise ValueError('The carried stay did not reach the exterior count')
    hand.withdraw('Withdraw ' + tool + ' from the field')
