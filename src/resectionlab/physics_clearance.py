"""Where a tool can physically work on the native world, asked of the world's own state (unit N3).

The native world authors nothing: there are no published grip sites or approach corridors, so "bring the tool to the working point" has to find
a pose the tool can reach given what is in the field now. This module answers that read-only, from a copy of the world made at a tick
boundary (``physics_episode._Publication.working_site`` restores the runner's snapshot into the view world):

* ``tool_rows`` poses an instrument (the scene's own shape, as the hand would carry it) and returns its capsules, one row per part
  ``(ax, ay, az, bx, by, bz, radius)``;
* ``rows_gap`` is the smallest gap between two sets of capsules (surface to surface; negative when they overlap), exact for capsules;
* ``approach_clearance`` sweeps a tool along the straight line the production controls give it (an exterior placement behind the
  stand-off, then a move to the stand-off) and reports the smallest gap to the other tools of the field;
* ``choose_site`` takes the registered pial sites near the pointer (the Python engine's search, unchanged) and returns the nearest one
  from which some approach, the corridor's own axis first, then cones about it, is clear, or says in words what is in the way.

* ``choose_stroke`` checks the native ultrasonic face and the retained samples along a powered inward stroke.

Nothing here changes a physical law or writes to a world.
"""
from __future__ import annotations

import math

import numpy as np

# The stand-off the controls keep between the tip and the working point (desktop sandbox.ts ``bringLimits.standoffMm``).
STANDOFF_MM = 4.
# A tool is clear of another when the surface to surface gap is at least this much (the world's contact law acts below zero; the margin
# keeps a hand from being brought to a pose that touches).
CLEARANCE_MARGIN_MM = 1.5
# The straight approach is checked from the stand-off back this far in steps of this (the controls place the tool at 30 to 220 mm).
SWEEP_BACK_MM = 90.
SWEEP_STEP_MM = 6.
# The straight way of a hand already in the field is also tested against stiff anatomy: a tool that is driven 0.86 mm into the bone rim of the opening
# was measured at the hand's force cap (the world's contact law stops it there), while the prepared start's own stand-off pose lies 0.35 mm into the
# grid's samples and is not stopped. The stand-off poses themselves are not tested: the contact law, not the sample count, decides what a tool touches.
ROUTE_PENETRATION_MM = 0.7
STIFF_CLASSES = ('bone', 'vessel', 'membrane')
# Only the part of the instrument near its tip meets the field; the handle lies outside the head.
DISTAL_MM = 70.
# What a way costs, in millimetres of distance from the point asked for: a lean from the corridor's axis, and a withdrawal before coming in from outside.
TILT_COST_MM_PER_DEG = 0.1
EXTERIOR_COST_MM = 1.
# Cones about the corridor's axis, tried when the axis itself is blocked: (tilt degrees, azimuth degrees).
TILTS_DEG = (10., 20., 30.)
AZIMUTH_STEP_DEG = 45.


def _unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v


def quaternion_about(axis, roll=None):
    """The orientation (x, y, z, w) whose shaft (+z rotated) points along ``axis``, keeping the roll of ``roll`` (the shortest turn from
    it): ``sandbox.ts orientAlong``."""
    def rotate(q, v):
        x, y, z, w = q
        u = np.array([x, y, z])
        return v + 2. * np.cross(u, np.cross(u, v) + w * v)

    def multiply(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                         aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])

    base = np.array([0., 0., 0., 1.]) if roll is None else _unit(roll)
    start = _unit(rotate(base, np.array([0., 0., 1.])))
    end = _unit(axis)
    cross = np.cross(start, end)
    dot = float(np.dot(start, end))
    if dot < -1. + 1e-9:
        # Opposite: a half turn about any axis perpendicular to the start.
        perpendicular = _unit(np.cross(start, [1., 0., 0.]) if abs(start[0]) < .9 else np.cross(start, [0., 1., 0.]))
        turn = np.array([*perpendicular, 0.])
    else:
        turn = _unit(np.array([*cross, 1. + dot]))
    return _unit(multiply(turn, base))


def shaft_axis(quaternion):
    """The direction of the tool's shaft toward the tip (the tool's +z) of an (x, y, z, w) quaternion."""
    x, y, z, w = _unit(quaternion)
    return np.array([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)])


def tool_rows(scene, instrument, pose, aperture=None):
    """The capsules of ``instrument`` posed at ``pose`` ({'position', 'quaternion'}), as an (n, 7) array."""
    if aperture is None:
        aperture = float(scene.tool_shape(instrument)['defaultAperture'])
    rows = np.asarray(scene.posed_tool(instrument, pose, float(aperture))['capsules'], float)
    return rows.reshape(-1, 7)


def rows_gap(a, b):
    """The smallest surface to surface gap between two capsule sets (mm; negative when they overlap), or ``inf`` for an empty set."""
    if len(a) == 0 or len(b) == 0:
        return math.inf
    p0, p1, ra = a[:, None, :3], a[:, None, 3:6], a[:, None, 6]
    q0, q1, rb = b[None, :, :3], b[None, :, 3:6], b[None, :, 6]
    d1, d2, r = p1 - p0, q1 - q0, p0 - q0
    aa, ee = np.sum(d1 * d1, -1), np.sum(d2 * d2, -1)
    f, c, bb = np.sum(d2 * r, -1), np.sum(d1 * r, -1), np.sum(d1 * d2, -1)
    den = aa * ee - bb * bb
    safe_aa, safe_ee, safe_den = np.where(aa > 1e-12, aa, 1.), np.where(ee > 1e-12, ee, 1.), np.where(den > 1e-12, den, 1.)
    s = np.where(den > 1e-12, np.clip((bb * f - c * ee) / safe_den, 0., 1.), 0.)
    t = np.where(ee > 1e-12, (bb * s + f) / safe_ee, 0.)
    t = np.clip(t, 0., 1.)
    s = np.where(aa > 1e-12, np.clip((bb * t - c) / safe_aa, 0., 1.), 0.)
    t = np.where(ee > 1e-12, np.clip((bb * s + f) / safe_ee, 0., 1.), 0.)
    gap = np.linalg.norm((p0 + d1 * s[..., None]) - (q0 + d2 * t[..., None]), axis=-1) - ra - rb
    return float(gap.min())


def other_tools(scene, world, slot):
    """The capsules of every tool in the field that is not the asking hand's own: the other hand's tool, and every placed instrument that
    stays in the field (a retractor left holding tissue after its hand changed tool). Rows are tagged with a name for the reason."""
    mate = 'left' if slot == 'right' else 'right'
    found = []
    hands = {h['slot']: h for h in world.hands()}
    other = hands.get(mate)
    if other and other['inserted']:
        found.append((f'{mate} instrument ({_words(other["instrument"])})', np.asarray(world.posed_tool(mate)['capsules'], float).reshape(-1, 7)))
    grasp = world.grasp
    for tool in grasp.placed() if grasp is not None else ():
        if tool['owner'] == slot and tool['attached']:
            continue   # the asking hand's own tool
        if tool['owner'] == mate and tool['attached']:
            continue   # already counted as the other hand's tool
        found.append((f'{tool["owner"]} {_words(tool["instrument"])} left in the field',
                      tool_rows(scene, tool['instrument'], {'position': list(tool['position']), 'quaternion': list(tool['quaternion'])},
                                tool.get('jawOpeningMm'))))
    return found


def _words(instrument):
    return str(instrument).replace('_', ' ')


def anatomy_penetration(world, rows, tip, classes=STIFF_CLASSES):
    """How far the posed capsules reach into the material grid's samples of ``classes`` (mm: the capsule radius less the distance of a sample's centre
    from its axis, the largest over the samples inside); 0 when none is inside or the world has no grid. Only capsules within ``DISTAL_MM`` of ``tip``."""
    grid = getattr(world, 'grid', None)
    if grid is None:
        return 0.
    names = [c for c in classes if c in grid.material_classes]
    worst = 0.
    for row in rows:
        if row[6] <= 0. or float(np.linalg.norm(row[:3] - tip)) > DISTAL_MM:
            continue
        a, b = row[:3], row[3:6]
        ab = b - a
        span = float(ab @ ab)
        solid = {'kind': 'capsule', 'a': tuple(float(v) for v in a), 'b': tuple(float(v) for v in b), 'radius': float(row[6])}
        cells, bits = grid.samples_inside(solid, names)
        for cell, mask in zip(cells, bits):
            if hasattr(grid, "owner") and grid.owner(int(cell)):
                continue  # the resting samples of a displaced flap are not in the opening
            mask = int(mask)
            for sub in range(64):
                if (mask >> sub) & 1:
                    centre = np.asarray(grid.sample_centre(int(cell), sub), float)
                    t = 0. if span < 1e-12 else float(np.clip((centre - a) @ ab / span, 0., 1.))
                    worst = max(worst, float(row[6]) - float(np.linalg.norm(centre - (a + ab * t))))
    return worst


def approach_clearance(scene, world, slot, instrument, standoff_pose, axis, others, *, back_mm=SWEEP_BACK_MM, step_mm=SWEEP_STEP_MM):
    """Sweep the tool along its straight approach: poses from ``back_mm`` behind the stand-off (along ``-axis``) to the stand-off.

    Returns ``{'clear', 'minGapMm', 'blocker', 'at'}``: the smallest gap to the other tools over the sweep, the name of the tool (or ``bone``)
    that blocks it and the distance behind the stand-off where it first does. The tool is clear when every pose keeps at least
    ``CLEARANCE_MARGIN_MM`` from every other tool. Anatomy is not tested here: the prepared start's own stand-off pose lies among samples of
    its material grid, and the contact law decides what a tool touches.
    """
    position = np.asarray(standoff_pose['position'], float)
    quaternion = list(standoff_pose['quaternion'])
    distances = np.arange(0., back_mm + 1e-9, step_mm)
    min_gap, blocker, at = math.inf, None, None
    for back in distances:
        pose = {'position': list(position - np.asarray(axis, float) * back), 'quaternion': quaternion}
        rows = tool_rows(scene, instrument, pose)
        for name, other in others:
            gap = rows_gap(rows, other)
            if gap < min_gap:
                min_gap = gap
            if gap < CLEARANCE_MARGIN_MM and blocker is None:
                blocker, at = name, float(back)
        if blocker is not None:
            break
    return {'clear': blocker is None, 'minGapMm': None if math.isinf(min_gap) else float(min_gap), 'blocker': blocker, 'at': at}


def route_clearance(scene, world, instrument, start_pose, goal_pose, others, *, step_mm=1.5):
    """The straight way a hand already in the field takes to ``goal_pose`` (the controls' ``move`` goal: position and orientation turn together
    along the line): the smallest gap to the other tools over poses every ``step_mm``, and the blocker and distance along the way where it first
    is closer than ``CLEARANCE_MARGIN_MM``. Same answer shape as ``approach_clearance``."""
    a, b = np.asarray(start_pose['position'], float), np.asarray(goal_pose['position'], float)
    qa, qb = _unit(start_pose['quaternion']), _unit(goal_pose['quaternion'])
    if float(np.dot(qa, qb)) < 0.:
        qb = -qb
    length = float(np.linalg.norm(b - a))
    count = max(1, int(math.ceil(length / step_mm)))
    min_gap, blocker, at = math.inf, None, None
    # Where the hand already is, it already is: only a way that goes deeper into stiff anatomy than its start (and than the limit) is blocked.
    allowed = max(ROUTE_PENETRATION_MM, anatomy_penetration(world, tool_rows(scene, instrument, start_pose), a) + .25)
    for i in range(count + 1):
        t = i / count
        pose = {'position': (a + (b - a) * t).tolist(), 'quaternion': _unit(qa + (qb - qa) * t).tolist()}
        rows = tool_rows(scene, instrument, pose)
        for name, other in others:
            gap = rows_gap(rows, other)
            min_gap = min(min_gap, gap)
            if gap < CLEARANCE_MARGIN_MM and blocker is None:
                blocker, at = name, t * length
        if blocker is None and anatomy_penetration(world, rows, np.asarray(pose['position'], float)) > allowed:
            blocker, at = 'bone, vessel or dura of the opening', t * length
        if blocker is not None:
            break
    return {'clear': blocker is None, 'minGapMm': None if math.isinf(min_gap) else float(min_gap), 'blocker': blocker, 'at': at}


def approaches(outward, away_from=None, *, tilts=TILTS_DEG):
    """Approach axes (toward the tissue), the corridor's own first. ``outward`` points out of the opening, so the tool's shaft runs back out
    along ``-axis``. Then cones of ``TILTS_DEG`` about it, those whose shaft leans away from the other tool first (``away_from``: the vector from
    the other tool to the site, taken across the corridor)."""
    base = -_unit(outward)
    out = [(base, 0.)]
    e1 = _unit(np.cross(base, [0., 0., 1.]) if abs(base[2]) < .95 else np.cross(base, [1., 0., 0.]))
    e2 = np.cross(base, e1)
    for tilt in tilts:
        for azimuth in np.arange(0., 360., AZIMUTH_STEP_DEG):
            lean = math.cos(math.radians(azimuth)) * e1 + math.sin(math.radians(azimuth)) * e2
            axis = _unit(base * math.cos(math.radians(tilt)) + lean * math.sin(math.radians(tilt)))
            out.append((axis, tilt))
    if away_from is not None:
        away = _unit(np.asarray(away_from, float))
        out[1:] = sorted(out[1:], key=lambda item: (item[1], float(np.dot(item[0], away))))
    return out


def _nearness(offset, outward):
    """The order of sites around a point: how far apart they are across the corridor (the tool comes down its axis), in steps of half a millimetre,
    then in space. A point picked on a cavity floor lies deeper along the axis than the pial site above it; measured in space the site nearest
    to it can lie to the side (N3: a return to A after a deep cut was 3.0 mm off)."""
    axis = _unit(outward)
    across = offset - float(np.dot(offset, axis)) * axis
    return (round(float(np.linalg.norm(across)) / .5), float(np.linalg.norm(offset)))


def choose_site(scene, world, slot, candidates, point, outward, roll_quaternion=None, *, max_sites=8):
    """The registered site, and the way to it, that the hand's tool can take at the least cost.

    ``candidates``: dicts with ``site`` (RAS mm) and ``veins`` (the engine's estimate of vessel voxels on the site's axis). A way costs the site's
    distance from ``point`` across the corridor (``_nearness``), ``TILT_COST_MM_PER_DEG`` for each degree the approach leans from the corridor's own axis
    and ``EXTERIOR_COST_MM`` when a hand in the field has to be drawn out and come in from outside; the least cost wins, so a clear way down the
    corridor from a site a millimetre or two away is taken before a steep lean at the nearest one (N3: the rim of the opening stops the shaft of a tool
    that comes in leaning at the sites next to A). The vessel estimate does not enter: the Python search puts every site with no estimate before any
    with one, which moved the working point up to the 12 mm of its reach (a return to A stopped 4.0 to 4.5 mm away because the only vessel-free site
    was that far); the estimate goes back with the answer and the card says it. Returns ``(chosen, tried, why)``: ``chosen`` has ``site``, ``axis``
    (toward the tissue), ``tiltDeg``, ``minGapMm``, ``costMm`` and ``viaExterior``; ``tried`` lists what was checked, each with its blocker; ``why``
    is a sentence when nothing is clear.
    """
    hand = next(h for h in world.hands() if h['slot'] == slot)
    instrument = hand['instrument']
    inserted = bool(hand['inserted'])
    others = other_tools(scene, world, slot)
    away = None
    mate_rows = [rows for _, rows in others]
    if mate_rows:
        away = np.asarray(point, float) - np.mean(np.concatenate([rows[:, :3] for rows in mate_rows]), axis=0)
        away = away - (away @ _unit(outward)) * _unit(outward)
        away = None if np.linalg.norm(away) < 1e-6 else away
    ordered = sorted(candidates, key=lambda c: _nearness(np.asarray(c['site'], float) - point, outward))[:max_sites]
    tried, blockers, best = [], [], None
    for candidate in ordered:
        site = np.asarray(candidate['site'], float)
        across = _nearness(site - point, outward)[0] * .5
        if best is not None and across >= best['costMm']:
            break   # every later site is no nearer and every way costs at least its distance
        for axis, tilt in approaches(outward, away):
            if best is not None and across + TILT_COST_MM_PER_DEG * tilt >= best['costMm']:
                continue
            standoff = site - axis * STANDOFF_MM
            pose = {'position': standoff.tolist(), 'quaternion': quaternion_about(axis, roll_quaternion).tolist()}
            result = approach_clearance(scene, world, slot, instrument, pose, axis, others)
            tried.append({'site': site.tolist(), 'tiltDeg': tilt, **result})
            if not result['clear']:
                blockers.append(result['blocker'])
                continue
            # A hand already in the field goes straight to the stand-off (a ``move`` goal); when that line is blocked and the way down the corridor is
            # clear, the hand is drawn out first and comes in that way (``viaExterior``).
            via_exterior = False
            gap = result['minGapMm']
            if inserted:
                direct = route_clearance(scene, world, instrument, {'position': hand['position'], 'quaternion': hand['quaternion']}, pose, others)
                tried[-1]['direct'] = direct
                if direct['clear']:
                    gap = min(gap, direct['minGapMm']) if direct['minGapMm'] is not None and gap is not None else gap
                else:
                    via_exterior = True
            cost = across + TILT_COST_MM_PER_DEG * tilt + (EXTERIOR_COST_MM if via_exterior else 0.)
            if best is None or cost < best['costMm']:
                best = {'site': site.tolist(), 'axis': axis.tolist(), 'tiltDeg': tilt, 'minGapMm': gap, 'veins': candidate['veins'], 'viaExterior': via_exterior,
                        'costMm': cost, 'normal': np.asarray(candidate['normal'], float).tolist() if candidate.get('normal') is not None else None}
    if best is not None:
        return best, tried, None
    names = sorted({b for b in blockers if b})
    if not ordered:
        return None, tried, 'no registered site within reach'
    what = ' and '.join(names) if names else 'something'
    return None, tried, f'the way to every site near that point is blocked by the {what}'


# A held advance is 5 mm/s. Look ahead through one working stroke, including the stand-off.
STROKE_MM = 20.
STROKE_TILTS = (5., 10., 15.)


def _stroke_samples(scene, world, labels, tip, axis, radius):
    """Retained sub-samples in the cone, in RAS mm. As in Cutting::gather, exclude detached
    owners and transport each active soft region's samples before testing mouth and rim."""
    grid, soft = world.grid, world.soft
    regions = soft.regions if soft else ()
    pad = max((soft.report(r)['maxDisplacementMm'] for r in regions), default=0.)
    span = STROKE_MM + radius
    solid = dict(kind='capsule', a=tip.tolist(), b=(tip + axis * span).tolist(),
                 radius=radius + pad + span * math.sin(math.radians(max(STROKE_TILTS))))
    cells, masks = grid.samples_inside(solid)
    # Each sub-sample offset is identical in every cell of this affine grid.
    available = np.array([not grid.owner(int(c)) for c in cells], dtype=bool)
    cells, masks = cells[available], masks[available]
    rows, subs = np.nonzero((masks[:, None] >> np.arange(64, dtype=np.uint64)) & 1)
    centres = np.array([grid.sample_centre(int(c), 0) for c in cells]).reshape(-1, 3)
    offsets = np.array([grid.sample_centre(0, i) for i in range(64)])
    points = centres[rows] + (offsets - offsets[0])[subs]
    ids = labels.ravel()[cells]
    for region in regions:
        info = soft.region_input(region)
        active = soft.active(region)
        if not len(active):
            continue
        size = info['cellsPerElement']
        shape = (np.array(scene.shape) + size - 1) // size
        gids = np.ravel_multi_index(np.array(np.unravel_index(cells, scene.shape)) // size, shape)
        selected = (np.isin(ids, info['labels']) & np.isin(gids, active))[rows]
        if selected.any():
            points[selected] = soft.deformed(region, points[selected])
    rates = {r['label']: r['properties'].get('fragmentationRelativeRate', 0.) for r in scene.label_table}
    fragments = np.array([rates.get(i, 0.) > 0 for i in ids], dtype=bool)
    vessel = np.array([grid.material_classes[grid.material_class(int(c))] == 'vessel' for c in cells], dtype=bool)
    return points - tip, fragments[rows], vessel[rows]


def _stroke_limit(scene, world, hand, axis, quaternion, others, distance):
    """Sweep the turn and feed. Return the last clear depth and the limiting obstacle.
    Sweep short intervals with the scene's enclosing capsules, including the proximal shaft.
    A shallow existing rim contact may persist, but a vessel in the tube path blocks the feed."""
    p = np.array(hand['position'])
    q = np.array(hand['quaternion'])
    angle = math.degrees(math.acos(np.clip(shaft_axis(q) @ axis, -1., 1.)))
    shape = scene.tool_shape(hand['instrument'])
    aperture = hand.get('jawOpeningMm', shape['defaultAperture'])
    tube = shape['flatTube']
    start = dict(position=p.tolist(), quaternion=q.tolist())
    # Native move approaches the orientation at 30 degrees/s while advancing at 5 mm/s.
    turn = min(distance, angle * 5. / 30.)
    end = 0.
    # Bound each step of the turn separately. Once aligned, a half-mm axial
    # step has just a quarter mm of sweep inflation.
    turn_steps = np.linspace(0., turn, math.ceil(angle / .5) + 1)[1:]
    feed_steps = np.linspace(turn, distance, math.ceil((distance - turn) / .5) + 1)[1:]
    for depth in np.concatenate([turn_steps, feed_steps]):
        t = min(1., depth / turn) if turn else 1.
        pose = dict(position=(p + axis * depth).tolist(), quaternion=_unit(q + (quaternion - q) * t).tolist())
        rows = np.asarray(scene.swept_tool(hand['instrument'], start, pose, aperture, aperture)['capsules'])
        # The capsule cover of an ultrasonic working end omits most of the
        # open tube. Include its full length, conservatively capped at both ends.
        if 'start' in tube:
            mid = p + axis * ((end + depth) / 2.)
            direction = shaft_axis(_unit(np.asarray(start['quaternion']) + pose['quaternion']))
            length = tube['length']
            allowance = (depth - end) / 2. + (length * math.radians(.25) if depth <= turn else 0.)
            rows = np.vstack([rows, [*(mid - direction * length), *mid, tube['outerRadius'] + allowance]])
        for name, other in others:
            if rows_gap(rows, other) <= 0.:
                return end, f'the stroke is blocked by the {name}'
        if anatomy_penetration(world, rows, p) > ROUTE_PENETRATION_MM:
            return end, 'the shaft meets bone, a vessel or a membrane'
        start, end = pose, float(depth)
    return end, None


def choose_stroke(scene, world, slot, labels, parameters, outward=None):
    """Plan the native ultrasonic stroke from the actual inserted tip. No world is ticked.
    Return the first reachable sample and available feed on the nearest clear axis, or a reason."""
    hand = next(h for h in world.hands() if h['slot'] == slot)
    name = hand['instrument']
    tube = scene.tool_shape(name).get('flatTube')
    if not hand['inserted']:
        return None, 'the instrument is withdrawn. Bring it to the working point first (F)'
    if not tube or world.grid is None:
        return None, 'there is no ultrasonic cutting region here'
    law = next(i['numbers'] for i in scene.instruments if i['id'] == name)
    settings = {**hand.get('parameters', {}), **parameters}
    amplitude = settings.get('amplitude', law['defaultAmplitude'])
    aspiration = settings.get('aspiration', law['defaultAspiration'])
    if min(amplitude, aspiration) <= 0.:
        return None, 'the cutter needs positive amplitude and aspiration'
    rim = law['ultrasonicStrokeMm'] * amplitude + min(scene.spacing) / 8.
    mouth = rim + law['suctionDrawMm'] * aspiration
    tip = np.array(hand['position'])
    shaft = shaft_axis(hand['quaternion'])
    others = other_tools(scene, world, slot)
    points, acts, vessel = _stroke_samples(scene, world, labels, tip, shaft, tube['outerRadius'] + mouth)
    tol = world.contact.parameters()['stiffToleranceMm'] if world.contact else .05
    reason = None
    for axis, tilt in approaches(-shaft, tilts=STROKE_TILTS):
        if tilt and outward is not None and -axis @ outward < math.cos(math.radians(max(TILTS_DEG))):
            continue
        z = np.einsum('ij,j->i', points, axis)
        radial = np.linalg.norm(points - z[:, None] * axis, axis=1)
        in_path = (z >= -tol) & (radial <= tube['outerRadius'])
        reach = np.where(radial < tube['innerRadius'], mouth, rim)
        # Until the turn finishes the face is not normal to this axis. A sample
        # left behind during the turn cannot qualify a neighbouring stroke.
        aligned = tilt * 5. / 30.
        distances = (z - reach)[in_path & acts & (z >= aligned - tol)]
        first = max(aligned, float(distances.min())) if len(distances) else math.inf
        veins = z[in_path & vessel]
        limit = min(STROKE_MM, max(0., float(veins.min()) - tol)) if len(veins) else STROKE_MM
        if first > limit:
            if len(veins) and veins.min() <= STROKE_MM:
                reason = reason or 'a vessel blocks the cutter before it can reach tissue it can fragment'
            continue
        q = quaternion_about(axis, hand['quaternion'])
        end, blocked = _stroke_limit(scene, world, hand, axis, q, others, limit)
        if end < first:
            reason = reason or blocked
            continue
        return dict(axis=axis.tolist(), quaternion=q.tolist(), start=tip.tolist(), firstMm=first,
                    travelMm=end, tiltDeg=tilt, limit=blocked), None
    return None, reason or 'no tissue the cutter can fragment is within reach'
