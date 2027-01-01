"""Where a tool can physically work on the native world, asked of the world's own state (unit N3).

The native world authors nothing: there are no published grip sites or approach corridors, so "bring the tool to the working point" has to find
a pose the tool can reach given what is in the field now. This module answers that read-only, from a copy of the world made at a tick
boundary (``physics_episode._Publication.working_site`` restores the runner's snapshot into the view world):

* ``tool_rows`` poses an instrument (the scene's own shape, as the hand would carry it) and returns its capsules, one row per part
  ``(ax, ay, az, bx, by, bz, radius)``;
* ``rows_gap`` is the smallest gap between two sets of capsules (surface to surface; negative when they overlap), exact for capsules;
* ``approach_clearance`` sweeps a tool along the straight line the production controls give it (an exterior placement behind the
  stand-off, then a move to the stand-off) against the other tools of the field and the stiff anatomy (bone, dura, vessels, moved flaps);
* ``choose_site`` takes the registered pial sites near the pointer (the Python engine's search, unchanged) and returns the nearest one
  from which some approach, the corridor's own axis first, then cones about it, is clear, or says in words what is in the way.

* ``choose_stroke`` checks the native ultrasonic face and the retained samples along a powered inward stroke (``choose_stroke_reference`` is
  its original, kept as the reference path ``stroke-query-reference``; ``choose_stroke_native`` answers from the running world, ``stroke-query``
  selects the Python ``choose_stroke`` on a restored copy instead).

Nothing here changes a physical law or writes to a world.
"""
from __future__ import annotations

import contextlib
import contextvars
import math
import time
import weakref

import numpy as np

from . import reference_paths

# One deadline across both the registered-site and pointed-surface searches. The bridge runs
# each request in a separate thread. Queries outside an interactive Bring keep their full search.
BRING_BUDGET_S = 3.
_bring = contextvars.ContextVar('bring', default=None)


class BringStopped(Exception):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def check_bring():
    budget = _bring.get()
    if budget is None:
        return
    deadline, interrupted = budget
    if interrupted():
        raise BringStopped('BRING_CANCELLED', 'the hand received another command')
    if time.monotonic() >= deadline:
        raise BringStopped('BRING_TIMEOUT', 'the clearance search timed out before confirming a way')


@contextlib.contextmanager
def bring_view(lock):
    """Cancel a waiting hand without letting stale work acquire and restore the view later."""
    check_bring()
    while not lock.acquire(timeout=.025):
        check_bring()
    try:
        check_bring()
        yield
    finally:
        lock.release()


def bounded_bring(search, interrupted):
    """Check between poses and after even the last native read. A late result cannot authorise a move."""
    token = _bring.set((time.monotonic() + BRING_BUDGET_S, interrupted))
    try:
        check_bring()
        answer = search()
        check_bring()
        return answer
    except BringStopped as stop:
        return {'status': 'refused', 'code': stop.code, 'reason': str(stop)}
    finally:
        _bring.reset(token)


# The stand-off the controls keep between the tip and the working point (desktop sandbox.ts ``bringLimits.standoffMm``).
STANDOFF_MM = 4.
# A tool is clear of another when the surface to surface gap is at least this much (the world's contact law acts below zero; the margin
# keeps a hand from being brought to a pose that touches).
CLEARANCE_MARGIN_MM = 1.0   # the contact family needs no gap between two tools (touching is admitted) but searches within a .5 mm skin and sweeps by .1 mm; plus .25 mm of grid sampling and the hand spring's lag: 0 + 1 mm allowance (it was 1.5)
# The straight approach is checked from the stand-off back this far in steps of this (the controls place the tool at 30 to 220 mm).
SWEEP_BACK_MM = 90.
SWEEP_STEP_MM = 6.
# The straight way of a hand already in the field is also tested against stiff anatomy: a tool that is driven 0.86 mm into the bone rim of the opening
# was measured at the hand's force cap (the world's contact law stops it there), while the prepared start's own stand-off pose lies 0.35 mm into the
# grid's samples and is not stopped. The way to a registered site is tested the same way: of 500 ways on the prepared start the contact law stopped 282, and this
# limit refuses 274 of them and 6 of the 218 it completes.
ROUTE_PENETRATION_MM = 0.7
OPENING_ANATOMY = 'bone, vessel or dura of the opening'
# What the contact family stops at (physics/contact.hpp: stiffToleranceMm .05 with the gate at .1 mm; a tool pose is refused when it comes closer to the other tool than touching,
# sweep step at most .1 mm, search skin .5 mm). The grid's samples are 0.25 mm layers, so a pose that only touches reads up to about 0.35 mm in (the prepared stand-off), and what the
# hand once reached with the previous tool a moment before is still admitted: a way is BLOCKED by stiff or (strict pass) soft material only deeper than ``ROUTE_PENETRATION_MM``;
# an earlier W2 version blocked at the gates below and refused the cranial drill's place in the mixed programme (a vessel sample 0.1 to 0.7 mm in at the stand-off).
# ``CONTACT_STIFF_MM`` is the gate a finished way's end pose is tested against; ``SOFT_TOUCH_MM`` is where a tool is said to TOUCH soft material (the end of a pointed Bring).
CONTACT_STIFF_MM = .1
SOFT_TOUCH_MM = .1
STIFF_CLASSES = ('bone', 'vessel', 'membrane')
# The part of the instrument near its tip meets the field. The handle lies outside the head, where a Bring still tests it against stiff anatomy (a folded flap).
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


def _capsules(posed):
    return np.asarray(posed['capsules'], float).reshape(-1, 7)


def _bring_solid(posed):
    """What a Bring's sweeps test: the capsules, the handle's too, and the CUSA's flat tube, as contact stops them (``_tool_solid``).
    ``RESECTIONLAB_REFERENCE_PATHS=bring-capsules-only`` keeps the sweeps before it, here and in ``way_query.cpp``: the capsules within ``DISTAL_MM`` of the
    tip, and no anatomy on the way to a registered site."""
    return _capsules(posed) if reference_paths.use_reference('bring-capsules-only') else _tool_solid(posed)


def tool_rows(scene, instrument, pose, aperture=None):
    """The solid of ``instrument`` (``_bring_solid``) posed at ``pose`` ({'position', 'quaternion'}), as an (n, 7) array of capsules."""
    if aperture is None:
        aperture = float(scene.tool_shape(instrument)['defaultAperture'])
    return _bring_solid(scene.posed_tool(instrument, pose, float(aperture)))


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


def other_tools(scene, world, slot, solid=_capsules):
    """The capsules of every tool in the field that is not the asking hand's own: the other hand's tool, and every placed instrument that
    stays in the field (a retractor left holding tissue after its hand changed tool). Rows are tagged with a name for the reason. A Bring asks for
    the ``_bring_solid`` of each; the stroke query keeps the capsules, because its answer decides what a recorded press does."""
    mate = 'left' if slot == 'right' else 'right'
    found = []
    hands = {h['slot']: h for h in world.hands()}
    other = hands.get(mate)
    if other and other['inserted']:
        found.append((f'{mate} instrument ({_words(other["instrument"])})', solid(world.posed_tool(mate))))
    grasp = world.grasp
    for tool in grasp.placed() if grasp is not None else ():
        if tool['owner'] == slot and tool['attached']:
            continue   # the asking hand's own tool
        if tool['owner'] == mate and tool['attached']:
            continue   # already counted as the other hand's tool
        opening = tool.get('jawOpeningMm')
        if opening is None:
            opening = scene.tool_shape(tool['instrument'])['defaultAperture']
        found.append((f'{tool["owner"]} {_words(tool["instrument"])} left in the field',
                      solid(scene.posed_tool(tool['instrument'], {'position': list(tool['position']), 'quaternion': list(tool['quaternion'])}, float(opening)))))
    return found


def _words(instrument):
    return str(instrument).replace('_', ' ')


def holds_moved_bodies(world):
    """Whether contact holds the exposure bodies moved off rest (a folded flap, a parked bone flap) as fixed stiff obstacles (movedBodyRevision 2 and later)."""
    return getattr(getattr(world, 'contact', None), 'moved_body_revision', 1) >= 2


def moved_samples(world, a, b, radius):
    """``(points, cells)`` of those bodies within ``radius`` of the segment; none in a world whose tools they do not stop."""
    if not holds_moved_bodies(world):
        return np.zeros((0, 3)), np.zeros(0, np.int64)
    return world.contact.moved_samples(world.grid, [float(v) for v in a], [float(v) for v in b], float(radius))


def _segment_fraction(value):
    # A scalar projection, including either endpoint. Keep NaN on the original path.
    if reference_paths.use_reference('bring-scalar-clip'):
        return float(np.clip(value, 0., 1.))
    return 0. if value < 0. else 1. if value > 1. else float(value)


def anatomy_penetration(world, rows, tip, classes=STIFF_CLASSES, distal_mm=DISTAL_MM):
    """How far the posed capsules reach into the material grid's samples of ``classes`` (mm: the capsule radius less the distance of a sample's centre
    from its axis, the largest over the samples inside); 0 when none is inside or the world has no grid. Only capsules that begin within ``distal_mm`` of ``tip``."""
    grid = getattr(world, 'grid', None)
    if grid is None:
        return 0.
    names = [c for c in classes if c in grid.material_classes]
    worst = 0.
    for row in rows:
        if row[6] <= 0. or float(np.linalg.norm(row[:3] - tip)) > distal_mm:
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
                    t = 0. if span < 1e-12 else _segment_fraction((centre - a) @ ab / span)
                    worst = max(worst, float(row[6]) - float(np.linalg.norm(centre - (a + ab * t))))
        for centre in moved_samples(world, a, b, row[6])[0]:
            t = 0. if span < 1e-12 else _segment_fraction((centre - a) @ ab / span)
            worst = max(worst, float(row[6]) - float(np.linalg.norm(centre - (a + ab * t))))
    return worst


def approach_clearance(scene, world, slot, instrument, standoff_pose, axis, others, *, back_mm=SWEEP_BACK_MM, step_mm=SWEEP_STEP_MM):
    """Sweep the tool along its straight approach: poses from ``back_mm`` behind the stand-off (along ``-axis``) to the stand-off.

    Returns ``{'clear', 'minGapMm', 'blocker', 'at'}``: the smallest gap to the other tools over the sweep, the name of the tool or anatomy
    that blocks it and the distance behind the stand-off where it first does. The tool is clear when every pose keeps at least
    ``CLEARANCE_MARGIN_MM`` from every other tool and reaches no deeper than ``ROUTE_PENETRATION_MM`` into stiff anatomy. Soft tissue does not block: the
    contact law lets a tool press it. A native world answers in its own 0.5 mm steps (``way_query.cpp``); ``bring-clearance-python`` keeps the steps here.
    """
    anatomy = not reference_paths.use_reference('bring-capsules-only')
    position = np.asarray(standoff_pose['position'], float)
    quaternion = list(standoff_pose['quaternion'])
    if anatomy and hasattr(world, 'way_query') and not reference_paths.use_reference('bring-clearance-python'):
        now = world.way_query(slot, tuple(position - np.asarray(axis, float) * back_mm), tuple(axis), tuple(quaternion), float(back_mm), .5,
                              CLEARANCE_MARGIN_MM, ROUTE_PENETRATION_MM, SOFT_TOUCH_MM, True, False)
        if now['status'] == 'ok':
            return {'clear': now['clear'], 'minGapMm': now['minGapMm'], 'blocker': None if now['clear'] else now['name'] or OPENING_ANATOMY,
                    'at': None if now['clear'] else float(back_mm) - float(now['blockedAtMm'])}
    distances = np.arange(0., back_mm + 1e-9, step_mm)
    min_gap, blocker, at = math.inf, None, None
    for back in distances:
        check_bring()
        pose = {'position': list(position - np.asarray(axis, float) * back), 'quaternion': quaternion}
        rows = tool_rows(scene, instrument, pose)
        for name, other in others:
            gap = rows_gap(rows, other)
            if gap < min_gap:
                min_gap = gap
            if gap < CLEARANCE_MARGIN_MM and blocker is None:
                blocker, at = name, float(back)
        if anatomy and blocker is None and anatomy_penetration(world, rows, np.asarray(pose['position'], float), distal_mm=math.inf) > ROUTE_PENETRATION_MM:
            blocker, at = OPENING_ANATOMY, float(back)
        if blocker is not None:
            break
    return {'clear': blocker is None, 'minGapMm': None if math.isinf(min_gap) else float(min_gap), 'blocker': blocker, 'at': at}


def _thin_route_blocked(world, pose_rows, indices, reach, travel, turn, begin, end, tolerance, initial):
    """Cover the interval with the midpoint capsules enlarged by a bound on either endpoint's travel.
    Refine only possible hits. The direct move can turn in place and may finish turning before it stops translating.
    """
    check_bring()
    mid = (begin + end) * .5
    rows = pose_rows(mid)[indices].copy()
    margin = (travel + turn * reach) * ((end - begin) * .5)
    rows[:, 6] += margin
    # A hand starting in contact can leave it. Never lend another capsule that allowance.
    rows[:, 6] -= initial - tolerance
    depth = anatomy_penetration(world, rows, np.zeros(3), distal_mm=math.inf)
    if depth <= tolerance + 1.e-10:
        return False
    if depth > tolerance + max(margin) + 1.e-10:
        return True  # already deeper than allowed at the midpoint
    if max(margin) <= tolerance * .25:
        # A conservative refusal near a grazing sample, except while withdrawing from existing contact.
        if not np.any(initial > tolerance):
            return True
        last = pose_rows(end)[indices].copy()
        last[:, 6] -= initial - tolerance
        return anatomy_penetration(world, last, np.zeros(3), distal_mm=math.inf) > tolerance + 1.e-10
    return any(_thin_route_blocked(world, pose_rows, indices, reach, travel, turn, lo, hi, tolerance, initial)
               for lo, hi in ((begin, mid), (mid, end)))


def route_clearance(scene, world, instrument, start_pose, goal_pose, others, *, step_mm=1.5, soft=False):
    """Check an inserted hand's direct Bring, including narrow parts that could never exceed the grid allowance.
    Same answer shape as approach_clearance. The previous sampled sweep is selectable with bring-route-grid-allowance.
    ``soft``: tissue the tool would touch blocks the way too.
    """
    a, b = np.asarray(start_pose['position'], float), np.asarray(goal_pose['position'], float)
    qa, qb = _unit(start_pose['quaternion']), _unit(goal_pose['quaternion'])
    if float(np.dot(qa, qb)) < 0.:
        qb = -qb
    length = float(np.linalg.norm(b - a))
    min_gap, blocker, at = math.inf, None, None
    old = reference_paths.use_reference('bring-capsules-only')
    distal = DISTAL_MM if old else math.inf
    old = old or reference_paths.use_reference('bring-route-grid-allowance')
    aperture = None if old else start_pose.get('jawOpeningMm')
    start = tool_rows(scene, instrument, {k: start_pose[k] for k in ('position', 'quaternion')}, aperture)
    allowed = max(ROUTE_PENETRATION_MM, anatomy_penetration(world, start, a, distal_mm=distal) + .25)
    # Use the same probe floor as surgical_freedom. A narrower axis test could fall between grid samples.
    thin = np.flatnonzero((start[:, 6] > 0.) & (start[:, 6] < ROUTE_PENETRATION_MM + FREEDOM_PROBE_MM))
    sweep = not old and len(thin) > 0 and getattr(world, 'grid', None) is not None
    distance = length
    if sweep:
        tolerance = world.contact.parameters()['stiffToleranceMm'] if getattr(world, 'contact', None) else .05
        initial = np.array([max(tolerance, anatomy_penetration(world, [row], a, distal_mm=math.inf)) for row in start[thin]])
        reach = np.linalg.norm(start[thin, :6].reshape(-1, 2, 3) - a, axis=2).max(axis=1)
        half = math.acos(min(1., float(qa @ qb)))
        # Native move without pivot (hands.cpp steer_pose). The Bring defaults are 15 mm/s and 30 degrees/s.
        turn_distance = math.degrees(2 * half) * 15. / 30.
        distance = max(length, turn_distance)
        turn = math.radians(30. / 15.) * distance if half else 0.

    def position(t):
        fraction = min(1., t * distance / length) if sweep and length else t
        return a + (b - a) * fraction

    def pose_rows(t):
        if sweep and half > 1.e-8:
            theta = half * min(1., t * distance / turn_distance)
            q = qa * math.sin(half - theta) + qb * math.sin(theta)
        else:
            q = qa + (qb - qa) * t
        return tool_rows(scene, instrument, {'position': position(t).tolist(), 'quaternion': _unit(q).tolist()}, aperture)

    count = max(1, int(math.ceil(distance / step_mm)))
    for i in range(count + 1):
        check_bring()
        t = i / count
        rows = pose_rows(t)
        along = min(t * distance, length)
        for name, other in others:
            gap = rows_gap(rows, other)
            min_gap = min(min_gap, gap)
            if gap < CLEARANCE_MARGIN_MM and blocker is None:
                blocker, at = name, along
        if blocker is None and anatomy_penetration(world, rows, position(t), distal_mm=distal) > allowed:
            blocker, at = OPENING_ANATOMY, along
        if blocker is None and sweep and i:
            if _thin_route_blocked(world, pose_rows, thin, reach, distance if length else 0., turn, (i - 1) / count, t, tolerance, initial):
                blocker, at = OPENING_ANATOMY, along
            elif np.any(initial > tolerance):
                initial = np.array([max(tolerance, anatomy_penetration(world, [row], a, distal_mm=math.inf)) for row in rows[thin]])
        if soft and blocker is None and _meets_soft(world, rows):
            blocker, at = 'soft tissue', along
        if blocker is not None:
            break
    return {'clear': blocker is None, 'minGapMm': None if math.isinf(min_gap) else float(min_gap), 'blocker': blocker, 'at': at}


LIFTS_MM = (8., 16., 32.)   # how far a hand is drawn back along its shaft before it goes over tissue to its next place


def _meets_soft(world, rows):
    """Whether the posed capsules reach more than ``SOFT_TOUCH_MM`` into soft material (brain, tumour, scalp) where it rests."""
    grid = getattr(world, 'grid', None)
    names = [c for c in getattr(grid, 'material_classes', ()) if c not in STIFF_CLASSES]
    for row in rows if names else ():
        if row[6] <= SOFT_TOUCH_MM:
            continue
        solid = {'kind': 'capsule', 'a': tuple(float(v) for v in row[:3]), 'b': tuple(float(v) for v in row[3:6]), 'radius': float(row[6]) - SOFT_TOUCH_MM}
        cells, _ = grid.samples_inside(solid, names)
        if any(not (hasattr(grid, 'owner') and grid.owner(int(cell))) for cell in cells):
            return True
    return False


def goes_over(scene):
    """Whether the scene declares Bring path revision 2 (opt-in, ``RESECTIONLAB_NATIVE_BRING_PATH=2``): a hand is taken over soft tissue, not through it,
    and a blade is let down only where it touches no skin on its way."""
    return any(tool.get('numbers', {}).get('bringPathRevision') == 2 for tool in getattr(scene, 'instruments', ()))


def way_over(scene, world, instrument, hand, pose, others):
    """``(direct, lift mm, via exterior)``: how a hand in the field gets to ``pose``. Straight, when nothing is in the way; from outside the head when another
    tool or stiff anatomy is. Soft tissue does not stop a tool, but a blade cuts the skin it touches on its way: the hand is then drawn back along its shaft,
    taken over at that height and let down along the new approach (which the caller has swept), by the least of ``LIFTS_MM`` that is clear.
    That is Bring path revision 2, which the scene declares; without it the way is the straight one, through soft tissue."""
    jaw = {'jawOpeningMm': hand['jawOpeningMm']} if hand.get('jawOpeningMm') is not None else {}
    start = {'position': list(hand['position']), 'quaternion': list(hand['quaternion']), **jaw}
    direct = route_clearance(scene, world, instrument, start, pose, others)
    if not direct['clear'] or not goes_over(scene):
        return direct, 0., not direct['clear']
    if route_clearance(scene, world, instrument, start, pose, others, soft=True)['clear']:
        return direct, 0., False
    for lift in LIFTS_MM:
        up, over = ({'position': (np.asarray(p['position'], float) - shaft_axis(p['quaternion']) * lift).tolist(), 'quaternion': p['quaternion'], **jaw} for p in (start, pose))
        if route_clearance(scene, world, instrument, start, up, others)['clear'] and route_clearance(scene, world, instrument, up, over, others, soft=True)['clear']:
            return direct, lift, False
    return direct, 0., True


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
    others = other_tools(scene, world, slot, _bring_solid)
    away = None
    mate_rows = [rows for _, rows in others]
    if mate_rows:
        away = np.asarray(point, float) - np.mean(np.concatenate([rows[:, :3] for rows in mate_rows]), axis=0)
        away = away - (away @ _unit(outward)) * _unit(outward)
        away = None if np.linalg.norm(away) < 1e-6 else away
    ordered = sorted(candidates, key=lambda c: _nearness(np.asarray(c['site'], float) - point, outward))[:max_sites]
    tried, blockers, best = [], [], None
    ways = []
    for candidate in ordered:
        site = np.asarray(candidate['site'], float)
        across = _nearness(site - point, outward)[0] * .5
        ways += [(across + TILT_COST_MM_PER_DEG * tilt, candidate, site, axis, tilt) for axis, tilt in approaches(outward, away)]
    # What a way costs at least is known before it is swept. Swept cheapest first, the first clear way is the cheapest and the rest need no sweep; ways of
    # equal cost keep their order (sites nearest first, then the lean), and the earlier one wins. ``bring-site-order`` sweeps site by site: the same answer.
    order = range(len(ways))
    if not reference_paths.use_reference('bring-site-order'):
        order = sorted(order, key=lambda i: ways[i][0])
    for i in order:
        check_bring()
        least, candidate, site, axis, tilt = ways[i]
        if best is not None and (least, i) >= best_key:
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
        via_exterior, lift = False, 0.
        gap = result['minGapMm']
        if inserted:
            direct, lift, via_exterior = way_over(scene, world, instrument, hand, pose, others)
            tried[-1]['direct'] = direct
            if direct['clear']:
                gap = min(gap, direct['minGapMm']) if direct['minGapMm'] is not None and gap is not None else gap
        cost = least + (EXTERIOR_COST_MM if via_exterior else 0.)
        if best is None or (cost, i) < best_key:
            best_key = (cost, i)
            best = {'site': site.tolist(), 'axis': axis.tolist(), 'tiltDeg': tilt, 'minGapMm': gap, 'veins': candidate['veins'], 'viaExterior': via_exterior, 'liftMm': lift,
                    'costMm': cost, 'normal': np.asarray(candidate['normal'], float).tolist() if candidate.get('normal') is not None else None}
    if best is not None:
        return best, tried, None
    names = sorted({b for b in blockers if b})
    if not ordered:
        return None, tried, 'no registered site within reach'
    what = ' and '.join(names) if names else 'something'
    return None, tried, f'the way to every site near that point is blocked by the {what}'


# What a tool is touching: the regions of the world whose occupied samples lie within ``TOUCH_SKIN_MM`` of the posed tool's surface, and the other tools of the field. The
# card of a hand stopped at contact names them (unit X1: the world's contact report carries flags, not what was met), separately for the working end and for the shaft: matter
# within ``TIP_MM`` of the tip plane, along the shaft, is met by the tip.
TOUCH_SKIN_MM = .6
TIP_MM = 3.


# Points on each ring that stands for the flat face of a tip, and the rings' shares of its radius: the first is the rim, which lies at most .009 mm outside the
# chord between two of its points at a radius of 1 mm; within the last the round end lies less than .14 mm behind the face.
FACE_POINTS = 24
FACE_RINGS = (1., .75, .5)


def _tool_solid(posed):
    """The posed capsules, and the CUSA's solid flat tube (kept apart from them by the world) as a capsule inside it. The capsule reaches back to the tube's
    start, where its round end lies in the shaft, so the tool has no waist there. Its other end leaves out the flat face, up to .41 mm at the rim: rings of
    points on the face join as rows of no radius, which count in the gap to another tool (``rows_gap``). The sample queries skip them: a sample in the corner left out
    is less than .3 mm deep, inside both tolerances. ``way_query.cpp`` builds the same rows."""
    rows = np.asarray(posed['capsules'], float).reshape(-1, 7)
    tube = posed.get('flatTube')
    if tube:
        start, end, radius = np.asarray(tube['start'], float), np.asarray(tube['end'], float), float(tube['outerRadius'])
        axis = _unit(end - start)
        side = _unit(np.cross(axis, [1., 0., 0.] if abs(axis[0]) < .9 else [0., 1., 0.]))
        turn = 2. * math.pi * np.arange(FACE_POINTS)[:, None] / FACE_POINTS
        rim = radius * (np.cos(turn) * side + np.sin(turn) * np.cross(axis, side))
        face = np.concatenate([end + share * rim for share in FACE_RINGS])
        inner = end - axis * min(radius, .5 * float(np.linalg.norm(end - start)))
        rows = np.vstack([rows, [*start, *inner, radius], np.hstack([face, face, np.zeros((len(face), 1))])])
    return rows


def _near_tip(rows, tip, axis):
    """The parts of the capsules within ``TIP_MM`` of the tip plane."""
    out = []
    for row in rows:
        a, b = row[:3], row[3:6]
        da, db = float((tip - a) @ axis), float((tip - b) @ axis)
        if min(da, db) > TIP_MM:
            continue
        if da > TIP_MM:
            a = a + (b - a) * ((da - TIP_MM) / (da - db))
        elif db > TIP_MM:
            b = b + (a - b) * ((db - TIP_MM) / (db - da))
        out.append([*a, *b, row[6]])
    return np.array(out).reshape(-1, 7)


def tool_contacts(scene, geometry, world, slot, skin_mm=TOUCH_SKIN_MM, *, pose=None):
    """``[{'what', 'part', 'kind', 'class', 'depthMm', 'samples'}]`` nearest first: the material the ``slot`` hand's tool touches or has reached into (``depthMm`` > 0 is a
    reach into it by that much, <= 0 the gap to it, within ``skin_mm``), then the other tools of the field closer than ``skin_mm``. ``part`` is ``tip`` or ``shaft``
    (a material met by both appears once for each). Read-only, on the world copy. With ``pose`` ({'position', 'quaternion'}) the hand's instrument is read
    standing there instead of where it is, in the field or not."""
    hand = next(h for h in world.hands() if h['slot'] == slot)
    if pose is None and not hand['inserted']:
        return []
    posed = world.posed_tool(slot) if pose is None else scene.posed_tool(hand['instrument'], pose, float(scene.tool_shape(hand['instrument'])['defaultAperture']))
    rows = _tool_solid(posed)
    at = hand if pose is None else pose
    tip, axis = np.asarray(at['position'], float), shaft_axis(at['quaternion'])
    grid = getattr(world, 'grid', None)
    found = {}
    names = list(getattr(grid, 'material_classes', ())) if grid is not None else []
    classify = getattr(grid, 'material_class', None)
    for row in rows:
        if row[6] <= 0.:
            continue
        a, b = row[:3], row[3:6]
        ab = b - a
        span = float(ab @ ab)
        solid = {'kind': 'capsule', 'a': tuple(float(v) for v in a), 'b': tuple(float(v) for v in b), 'radius': float(row[6]) + skin_mm}
        # A moved flap counts where contact holds it as an obstacle (``moved_samples``), as stiff, whatever its material.
        centres, cells = _occupied_centres(grid, geometry, solid, posed_flaps=False) if grid is not None else (np.zeros((0, 3)), np.zeros(0, np.int64))
        flap, own = moved_samples(world, a, b, float(solid['radius']))
        centres, cells = np.concatenate([centres, flap]), np.concatenate([cells, own])
        if not len(centres):
            continue
        t = np.zeros(len(centres)) if span < 1e-12 else np.clip((centres - a) @ ab / span, 0., 1.)
        closest = a + ab[None, :] * t[:, None]
        reach = float(row[6]) - np.linalg.norm(centres - closest, axis=1)      # > 0: inside the capsule
        at_tip = (tip - closest) @ axis <= TIP_MM
        for cell in np.unique(cells):
            name = region_name(geometry, cell)
            kind = 'tissue'
            if classify is not None and names:
                kind = 'stiff' if cell in own or names[int(classify(int(cell)))] in STIFF_CLASSES else 'soft'
            for part, chosen in (('tip', at_tip), ('shaft', ~at_tip)):
                mask = (cells == cell) & chosen
                if not mask.any():
                    continue
                depth = float(reach[mask].max())
                entry = found.setdefault((name, part), {'what': name, 'part': part, 'kind': kind, 'class': kind, 'depthMm': depth, 'samples': 0})
                entry['depthMm'] = max(entry['depthMm'], depth)
                entry['samples'] += int(mask.sum())
    for name, other in other_tools(scene, world, slot, _tool_solid):
        gap = rows_gap(rows, other)
        if gap < skin_mm:
            part = 'tip' if rows_gap(_near_tip(rows, tip, axis), other) <= gap + 1e-6 else 'shaft'
            found[(name, part)] = {'what': name, 'part': part, 'kind': 'tool', 'class': 'tool', 'depthMm': -gap, 'samples': 0}
    return sorted(found.values(), key=lambda c: -c['depthMm'])




# --- working space at a target: the volume of surgical freedom ----------------------------------------------------------------------
#
# Houlihan, Naughton and Preul, "Volume of Surgical Freedom", Front Bioeng Biotechnol 2021 (PMC8076649): the corridor to a target is a cone with an irregular
# base, the target its apex, the base the extrema of the instrument's manoeuvrability; a best-fit plane, the points moved onto it along their lines to the
# apex, the shoelace area A, the volume A h / 3, normalised to a height of 10 mm (the probe's length otherwise sets the height). Here the extrema are found by
# leaning the posed tool about its tip on the target until it meets a limit. Two readings (``touch_free``):
# * hard limits only: stiff material (bone, dura, vessel) reached deeper than ``ROUTE_PENETRATION_MM``, or another instrument. Soft material yields and is no
#   limit: where the instrument can physically go.
# * touch-free: soft material (brain, tumour, scalp), where it lies now, limits too once the tool overlaps it by more than the contact skin
#   (``TOUCH_SKIN_MM``), except within ``FREEDOM_SPARE_MM`` of the target: where the instrument can work without leaning on tissue. This is the closer
#   analogue of the paper's fixed cadaver corridor, and the reading that a retraction or a removal changes.
# Moved flaps are a hard limit where contact holds them as obstacles (``moved_samples``). Every instrument is its real solid: a capsule thinner than the tolerance is not skipped.
FREEDOM_HEIGHT_MM = 10.
FREEDOM_MAX_DEG = 80.
FREEDOM_STEP_DEG = 5.
FREEDOM_SPARE_MM = 3.
# The thinnest query capsule: samples stand .25 mm apart, so none is farther than .217 mm from any point and a thinner one could slip between them.
FREEDOM_PROBE_MM = .22


def _sample_points(geometry, cells, masks):
    """``(points, row)``: the set samples of each cell's 4 x 4 x 4 mask where they rest (RAS mm), and which of ``cells`` each belongs to."""
    affine = np.asarray(geometry.affine, float)
    row, sub = np.nonzero((masks[:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1))
    ijk = np.stack(np.unravel_index(cells, geometry.shape), axis=1)
    offset = (np.stack([sub // 16, (sub // 4) % 4, sub % 4], axis=1) + .5) / SUB_SAMPLES - .5
    return (ijk[row] + offset) @ affine[:3, :3].T + affine[:3, 3], row


def _met(geometry, points, cells, a, b, radius, target, axis):
    """``{(region, part)}`` of the samples inside the capsule; ``part`` by the closest point of its axis, as ``tool_contacts`` names it."""
    ab = b - a
    closest = a + np.clip((points - a) @ ab / max(float(ab @ ab), 1e-12), 0., 1.)[:, None] * ab
    inside = np.linalg.norm(points - closest, axis=1) <= radius
    at_tip = (target - closest) @ axis <= TIP_MM
    return {(region_name(geometry, cell), part) for part, chosen in (('tip', at_tip), ('shaft', ~at_tip)) for cell in np.unique(cells[inside & chosen])}


class _NearCells:
    """The material cells of the scene a capsule may reach, so that the working space asks no more of the grid: the cells lie in blocks of ``BLOCK`` along each
    axis, and only the blocks near the capsule that hold a label are read (the box of the grid's own query about the handle is mostly empty). Indices into
    ``cells`` and ``centres`` (RAS mm, at rest), which grow as blocks are first read. ``RESECTIONLAB_REFERENCE_PATHS=working-space-whole-capsules`` keeps the
    grid's query of each whole capsule; the samples tested, and so the answers, are the same."""
    BLOCK = 8

    def __init__(self, geometry, grid):
        self.grid, self.labels, self.shape = grid, np.asarray(geometry.labels), geometry.shape
        self.affine, size = np.asarray(geometry.affine, float), self.BLOCK
        held = np.pad(self.labels != 0, [(0, -n % size) for n in self.shape])
        for axis in range(3):
            held = held.reshape(*held.shape[:axis], -1, size, *held.shape[axis + 1:]).any(axis + 1)
        self.blocks = np.argwhere(held)
        self.middle = (self.blocks * size + (size - 1) / 2.) @ self.affine[:3, :3].T + self.affine[:3, 3]
        corners = np.stack(np.meshgrid(*[(-.5, .5)] * 3, indexing='ij'), -1).reshape(-1, 3) @ self.affine[:3, :3].T
        self.reach = float(np.linalg.norm(corners, axis=1).max())        # from a cell's centre to its corner
        self.read, self.stiff_of = {}, {}
        self.cells, self.centres, self.stiff = np.zeros(0, np.int64), np.zeros((0, 3)), np.zeros(0, bool)

    def _stiff(self, label, cell):
        """Whether the grid's class of a label (one of its cells is given) is stiff; ``None`` for a label of no class."""
        if label not in self.stiff_of:
            kind = int(self.grid.material_class(int(cell)))
            self.stiff_of[label] = None if kind < 0 else self.grid.material_classes[kind] in STIFF_CLASSES
        return self.stiff_of[label]

    def _read(self, block):
        low = self.blocks[block] * self.BLOCK
        part = self.labels[tuple(slice(n, n + self.BLOCK) for n in low)]
        ijk = np.argwhere(part)
        labels = part[tuple(ijk.T)]
        ijk = ijk + low
        cells = np.ravel_multi_index(ijk.T, self.shape)
        names, first, which = np.unique(labels, return_index=True, return_inverse=True)
        kinds = [self._stiff(int(name), cells[i]) for name, i in zip(names, first)]
        known = np.array([kind is not None for kind in kinds])[which]
        start = len(self.cells)
        self.cells = np.concatenate([self.cells, cells[known]])
        self.centres = np.concatenate([self.centres, ijk[known] @ self.affine[:3, :3].T + self.affine[:3, 3]])
        self.stiff = np.concatenate([self.stiff, np.array([bool(kind) for kind in kinds])[which][known]])
        self.read[block] = np.arange(start, len(self.cells))

    def near(self, a, b, radius, stiff):
        """The cells of stiff (or of soft) classes with a sample at rest that may lie within ``radius`` of the segment."""
        blocks = np.flatnonzero(_near_segment(self.middle, a, b, radius + self.BLOCK * self.reach)).tolist()
        for block in blocks:
            if block not in self.read:
                self._read(block)
        if not blocks:
            return np.zeros(0, np.int64)
        found = np.concatenate([self.read[block] for block in blocks])
        found = found[self.stiff[found] == stiff]
        return found[_near_segment(self.centres[found], a, b, radius + self.reach)]

    def masks(self, found):
        """The retained samples of those cells, none of a cell a displaced body owns."""
        cells = self.cells[found]
        masks = np.array(self.grid.mask(cells), np.uint64)
        if hasattr(self.grid, 'owner'):
            masks[np.fromiter((bool(self.grid.owner(c)) for c in cells.tolist()), bool, len(cells))] = np.uint64(0)
        return cells, masks


def _near_segment(points, a, b, reach):
    """Which points lie within ``reach`` (one, or one each) of the segment, or up to a micrometre farther: it only chooses what is then tested (``_met``)."""
    ab, off = b - a, points - a
    along, span = off @ ab, float(ab @ ab)
    t = np.clip(along / max(span, 1e-12), 0., 1.)
    return np.einsum('ij,ij->i', off, off) + t * (t * span - 2. * along) <= np.maximum(reach + 1e-3, 0.) ** 2


class _SoftNow:
    """The soft tissue's retained samples where they lie now (moved with their region's nodes), asked capsule by capsule. A sample is placed once,
    the first time a capsule asks for it: the grid names only the samples of a cell that one capsule may reach, so the next capsule can add to a cell."""

    def __init__(self, geometry, world, target, near=None):
        self.near, self.balls = near, (np.zeros((0, 3)), np.zeros(0))       # of the cells ``near`` has read: where their samples now are, once placed
        self.geometry, self.grid, self.soft = geometry, world.grid, getattr(world, 'soft', None)
        self.names = [c for c in self.grid.material_classes if c not in STIFF_CLASSES]
        self.target, self.placed, self.asked, self.regions, self.pad = target, {}, {}, [], 0.
        for region in (self.soft.regions if self.soft else ()):
            active = self.soft.active(region)
            if not len(active):
                continue
            info = self.soft.region_input(region)
            self.regions.append((region, info['labels'], info['cellsPerElement'], np.asarray(active)))
            self.pad = max(self.pad, float(np.linalg.norm(np.asarray(self.soft.nodes(region)['u'], float).reshape(-1, 3), axis=1).max(initial=0.)))

    def _place(self, cells, masks):
        """Add to each cell the samples of ``masks``, deformed, without those within ``FREEDOM_SPARE_MM`` of the target."""
        shape = self.geometry.shape
        points, row = _sample_points(self.geometry, cells, masks)
        ijk = np.stack(np.unravel_index(cells, shape), axis=1)
        labels = np.asarray(self.geometry.labels).ravel()[cells]
        for region, ids, size, active in self.regions:
            elements = np.ravel_multi_index((ijk // size).T, tuple((np.array(shape) + size - 1) // size))
            moving = (np.isin(labels, ids) & np.isin(elements, active))[row]
            if moving.any():
                points[moving] = self.soft.deformed(region, points[moving])
        keep = np.linalg.norm(points - self.target, axis=1) > FREEDOM_SPARE_MM
        # ``row`` is in order: one split, not a scan of every sample for every cell (a held brain asks thousands of cells at once).
        counts = np.bincount(row[keep], minlength=len(cells))
        for cell, held in zip(cells.tolist(), np.split(points[keep], np.cumsum(counts)[:-1])):
            self.placed[cell] = np.concatenate([self.placed[cell], held]) if cell in self.placed else held

    def samples_near(self, a, b, radius):
        """``(points, cells)``: where the samples now are of every cell that may reach into the capsule."""
        if self.near is not None:
            return self._samples_of_near_cells(a, b, radius)
        solid = {'kind': 'capsule', 'a': tuple(float(v) for v in a), 'b': tuple(float(v) for v in b), 'radius': radius + self.pad}
        cells, masks = self.grid.samples_inside(solid, self.names)
        cells, masks = np.asarray(cells, np.int64), np.asarray(masks, np.uint64)
        if hasattr(self.grid, 'owner') and len(cells):
            free = np.array([not self.grid.owner(int(c)) for c in cells], bool)
            cells, masks = cells[free], masks[free]
        if not len(cells):
            return np.zeros((0, 3)), cells
        asked = np.array([self.asked.get(c, 0) for c in cells.tolist()], np.uint64)
        new = (masks & ~asked) != 0
        if new.any():
            self._place(cells[new], masks[new] & ~asked[new])
            self.asked.update(zip(cells[new].tolist(), (masks[new] | asked[new]).tolist()))
        points = [self.placed[c] for c in cells.tolist()]
        return np.concatenate(points), np.repeat(cells, [len(p) for p in points])


    def _samples_of_near_cells(self, a, b, radius):
        """``samples_near`` by the ball about each cell's samples where they now lie: a cell is placed whole, the first time its place at rest is within the
        largest displacement of the capsule, and is left out when its ball does not reach the capsule."""
        found = self.near.near(a, b, radius + self.pad, False)
        middles, reaches = self.balls
        more = len(self.near.cells) - len(reaches)
        if more:
            middles, reaches = self.balls = np.concatenate([middles, np.zeros((more, 3))]), np.concatenate([reaches, np.full(more, np.nan)])
        new = found[np.isnan(reaches[found])]
        if len(new):
            cells, masks = self.near.masks(new)
            self._place(cells, masks)
            for i, cell in zip(new.tolist(), cells.tolist()):
                points = self.placed[cell]
                reaches[i] = -np.inf
                if len(points):
                    middles[i] = points.mean(0)
                    reaches[i] = math.sqrt(float(((points - middles[i]) ** 2).sum(1).max()))
        found = found[_near_segment(middles[found], a, b, radius + reaches[found])]
        cells = self.near.cells[found]
        if not len(cells):
            return np.zeros((0, 3)), cells
        points = [self.placed[c] for c in cells.tolist()]
        return np.concatenate(points), np.repeat(cells, [len(p) for p in points])


def _freedom_limits(scene, geometry, world, instrument, target, axis, roll, others, soft=None, near=None):
    """What the tool, posed with its tip on ``target`` and its shaft along ``axis``, is stopped by: ``[{'what', 'part'}]``, empty when it stands there."""
    pose = {'position': list(target), 'quaternion': quaternion_about(axis, roll).tolist()}
    rows = _tool_solid(scene.posed_tool(instrument, pose, float(scene.tool_shape(instrument)['defaultAperture'])))
    grid = getattr(world, 'grid', None)
    found, target = set(), np.asarray(target, float)

    def capsules(tolerance):
        # A sample inside the thinner capsule lies deeper than the tolerance in the tool's own; a part thinner than that is still asked along its axis.
        for row in rows:
            if row[6] > 0.:
                yield row[:3], row[3:6], max(float(row[6]) - tolerance, min(float(row[6]), FREEDOM_PROBE_MM))

    if grid is not None:
        stiff = [c for c in STIFF_CLASSES if c in grid.material_classes]
        for a, b, radius in capsules(ROUTE_PENETRATION_MM):
            if near is not None:
                cells, masks = near.masks(near.near(a, b, radius, True))
            else:
                cells, masks = grid.samples_inside({'kind': 'capsule', 'a': tuple(float(v) for v in a), 'b': tuple(float(v) for v in b), 'radius': radius}, stiff)
                cells, masks = np.asarray(cells, np.int64), np.asarray(masks, np.uint64)
                if hasattr(grid, 'owner') and len(cells):
                    free = np.array([not grid.owner(int(c)) for c in cells], bool)
                    cells, masks = cells[free], masks[free]
            if len(cells):
                points, row = _sample_points(geometry, cells, masks)
                found |= _met(geometry, points, cells[row], a, b, radius, target, axis)
            points, cells = moved_samples(world, a, b, radius)
            if len(cells):
                found |= _met(geometry, points, cells, a, b, radius, target, axis)
    if soft is not None:
        for a, b, radius in capsules(TOUCH_SKIN_MM):
            points, cells = soft.samples_near(a, b, radius)
            if len(cells):
                found |= _met(geometry, points, cells, a, b, radius, target, axis)
    for name, other in others:
        gap = rows_gap(rows, other)
        if gap < 0.:
            found.add((name, 'tip' if rows_gap(_near_tip(rows, target, axis), other) <= gap + 1e-6 else 'shaft'))
    return [{'what': what, 'part': part} for what, part in sorted(found)]


class _Unmeasured(Exception):
    pass


def _extremes(limits, handle, u, v, target, azimuths, tolerance_deg):
    """``(directions, base points)``: how far the handle leans from ``handle`` at each azimuth before a limit (``surgical_freedom``)."""
    directions, points = [], []
    for k in range(azimuths):
        phi = 2. * math.pi * k / azimuths
        side = math.cos(phi) * u + math.sin(phi) * v

        def along(lean):
            return math.cos(math.radians(lean)) * handle + math.sin(math.radians(lean)) * side

        free, stopped, limit = 0., None, []
        while free < FREEDOM_MAX_DEG and stopped is None:
            lean = min(FREEDOM_MAX_DEG, free + FREEDOM_STEP_DEG)
            met = limits(along(lean))
            if met:
                stopped, limit = lean, met
            else:
                free = lean
        while stopped is not None and stopped - free > tolerance_deg:
            middle = (free + stopped) / 2.
            met = limits(along(middle))
            if met:
                stopped, limit = middle, met
            else:
                free = middle
        directions.append({'azimuthDeg': 360. * k / azimuths, 'leanDeg': round(free, 2), 'limit': limit})
        points.append(target + FREEDOM_HEIGHT_MM * along(free))
    return directions, points


def surgical_freedom(scene, geometry, world, slot, instrument, target, approach_axis, *, touch_free=False, azimuths=8, tolerance_deg=.1, stop=None):
    """The volume of surgical freedom of ``instrument`` in the ``slot`` hand at ``target`` (RAS mm), about ``approach_axis`` (toward the tip), on the world as
    it is now with the other hand's tool and the instruments left in the field as obstacles; ``touch_free`` also counts the soft tissue (above). Read-only.

    At each of ``azimuths`` (a multiple of 4) about the approach the shaft is leaned from it, in ``FREEDOM_STEP_DEG`` steps then by bisection, to the largest
    angle it reaches without a limit (``_freedom_limits``), at most ``FREEDOM_MAX_DEG``. Azimuth 0 leans the handle anterior (superior when the approach is
    along that line). Returns ``{'defined': False, 'blockedBy'}`` when the tool cannot stand on the target along the approach itself, else
    ``{'defined': True, 'volumeMm3'`` (cone of height 10 mm), ``'angleOfAttackDeg'``: ``{'reference': 'anterior' | 'superior', 'alongReference',
    'acrossReference'}``, the angle swept in the plane of the approach and that reference (azimuths 0 and 180) and in the plane across it (90 and 270),
    ``'directions': [{'azimuthDeg', 'leanDeg', 'limit'}]}``; an empty ``limit`` is a direction still free at ``FREEDOM_MAX_DEG``.
    ``stop``, asked before every pose check, ends the measure: ``{'defined': False, 'notMeasured': its answer}``.
    """
    if azimuths < 4 or azimuths % 4:
        raise ValueError('azimuths must be a multiple of 4')
    target, axis = np.asarray(target, float), _unit(approach_axis)
    handle = -axis
    forward = np.array([0., 1., 0.]) if abs(axis[1]) < .95 else np.array([0., 0., 1.])
    u = _unit(forward - axis * float(forward @ axis))
    v = np.cross(handle, u)
    hand = next((h for h in world.hands() if h['slot'] == slot), None)
    roll = hand.get('quaternion') if hand else None
    others = other_tools(scene, world, slot, _tool_solid)
    grid = getattr(world, 'grid', None)
    near = _NearCells(geometry, grid) if hasattr(grid, 'mask') and hasattr(grid, 'material_class') and not reference_paths.use_reference('working-space-whole-capsules') else None
    soft = _SoftNow(geometry, world, target, near) if touch_free and grid is not None else None

    def limits(direction):
        why = stop() if stop else None
        if why:
            raise _Unmeasured(why)
        return _freedom_limits(scene, geometry, world, instrument, target, -direction, roll, others, soft, near)

    try:
        blocked = limits(handle)
        if not blocked:
            directions, points = _extremes(limits, handle, u, v, target, azimuths, tolerance_deg)
    except _Unmeasured as why:
        return {'defined': False, 'notMeasured': str(why)}
    if blocked:
        return {'defined': False, 'blockedBy': blocked}
    points = np.array(points)
    centre = points.mean(0)
    normal = np.linalg.svd(points - centre)[2][2]
    if float(normal @ (centre - target)) < 0.:
        normal = -normal
    reach = (points - target) @ normal
    if reach.min() <= 1e-6:      # a base too skewed to be seen from the apex: the plane across the approach
        normal, reach = handle, (points - target) @ handle
    height = float((centre - target) @ normal)
    flat = target + (points - target) * (height / reach)[:, None]
    e1 = _unit(flat[0] - flat.mean(0))
    e2 = np.cross(normal, e1)
    x, y = (flat - target) @ e1, (flat - target) @ e2
    area = .5 * abs(float(x @ np.roll(y, -1) - y @ np.roll(x, -1)))
    volume = area * height / 3. * (FREEDOM_HEIGHT_MM / height) ** 3
    lean = [d['leanDeg'] for d in directions]
    quarter = azimuths // 4
    reference = 'anterior' if forward[1] else 'superior'
    return {'defined': True, 'volumeMm3': round(float(volume), 1),
            'angleOfAttackDeg': {'reference': reference, 'alongReference': round(lean[0] + lean[2 * quarter], 1),
                                 'acrossReference': round(lean[quarter] + lean[3 * quarter], 1)},
            'directions': directions}

# --- any physical surface: the pointed place as the working point (unit W1) ---------------------------------------------------------
#
# ``choose_site`` offers the registered pial sites near the pointer. ``choose_surface`` is its general form, used where no registered site is
# offered: the working point is the pointed place itself, on whatever the world holds there now (scalp, bone, dura, cortex, the wall or floor of a cut,
# an instrument left in the field), and the way to it is tested against every other tool AND the material of the world:
#
# * the surface and its outward normal come from the material grid's occupied samples in a small sphere about the point (the normal points from
#   the centroid of the occupied samples to the point, so a cut cavity's wall faces the cavity); an instrument left or held in the field is a surface
#   too (the normal is from its axis through the point);
# * the tool comes in along an axis toward the tissue, tried in the order of its cost, ``TILT_COST_MM_PER_DEG`` per degree from the surface normal: the
#   normal itself (the rule when no registered site is near), cones of ``TILTS_DEG`` about it, the corridor's own axis (the existing rule for the
#   registered sites) with cones about it (a wall is approached along the corridor, leaning to its free side), and then every other direction that faces
#   the surface within ``OPEN_MAX_DEG`` of its normal (the bore a cut leaves runs along the tool that made it). An axis must face the surface
#   (``FACING_MIN``): no way comes through it;
# * a way is clear when, from the stand-off back ``SWEEP_BACK_MM``, no pose keeps less than ``CLEARANCE_MARGIN_MM`` from another tool or reaches more than
#   ``ROUTE_PENETRATION_MM`` into any occupied sample of the world (the shaft passing through bone, dura, brain or the scalp is named by its region).
# There is no distance, tissue or tool whitelist: a refusal names what is in the way or that no solid surface is there.

SURFACE_RADII_MM = (2., 4., 6.)
# The fraction of a probe sphere that holds occupied samples: below the first the sphere is in the open, above the second it is inside tissue.
SURFACE_FRACTIONS = (.03, .97)
# An instrument is a surface when the point lies within this of its capsule's surface.
INSTRUMENT_SURFACE_MM = 1.2
# An axis toward the tissue faces a surface when its component along the inward normal is at least this (sin 6 degrees): a way along the surface does not.
FACING_MIN = .1
SUB_SAMPLES = 4
# The second tier of approach axes: this many equal-area samples of the cap within OPEN_MAX_DEG of the normal axis, those at least OPEN_SEPARATION_DEG from every axis tried.
OPEN_DIRECTIONS = 160
OPEN_MAX_DEG = 80.
OPEN_SEPARATION_DEG = 6.


class DisplacedBodies:
    """Exposure bodies (a folded scalp or dura flap, a parked bone flap) moved off their rest pose, as the engine's state poses them: the native grid keeps their
    cells where they lay, owned by the body, and a world with movedBodyRevision 2 or later carries them as contact's obstacles (``moved_samples``) in the same samples. Each cell is a 1 mm cube at its posed centre
    (the cube's orientation is not followed), taken as the grid's 4 x 4 x 4 samples; ``cells`` are the source cells, which name the region and class."""

    def __init__(self, centres, cells):
        from scipy.spatial import cKDTree
        self.centres, self.cells = np.asarray(centres, float), np.asarray(cells, np.int64)
        self.tree = cKDTree(self.centres) if len(self.centres) else None

    def samples_inside(self, geometry, solid):
        if self.tree is None:
            return np.zeros((0, 3)), np.zeros(0, dtype=np.int64)
        a, b, radius = np.asarray(solid['a'], float), np.asarray(solid['b'], float), float(solid['radius'])
        along = np.linspace(a, b, max(2, int(math.ceil(float(np.linalg.norm(b - a))))+ 1))
        near = sorted({i for hits in self.tree.query_ball_point(along, radius + 1.) for i in hits})
        if not near:
            return np.zeros((0, 3)), np.zeros(0, dtype=np.int64)
        affine = np.asarray(geometry.affine, float)
        sub = np.arange(64)
        offset = (np.stack([sub // 16, (sub // 4) % 4, sub % 4], axis=1) + .5) / SUB_SAMPLES - .5
        points = (self.centres[near][:, None, :] + (affine[:3, :3] @ offset.T).T[None, :, :]).reshape(-1, 3)
        cells = np.repeat(self.cells[near], 64)
        ab = b - a
        span = float(ab @ ab)
        t = np.zeros(len(points)) if span < 1e-12 else np.clip((points - a) @ ab / span, 0., 1.)
        inside = np.linalg.norm(points - (a + ab[None, :] * t[:, None]), axis=1) <= radius
        return points[inside], cells[inside]


def displaced_bodies(engine):
    """The ``DisplacedBodies`` of the exposure bodies the engine's state has moved off rest (None when none): their posed cell centres
    (``surgical_exposure_geometry.centers``). Cached on the scene for the transforms of the state."""
    from . import surgical_exposure_geometry as exposure
    scene = engine.scene
    bodies = (engine.state.get(exposure.PROPERTY) or {}).get('bodies')
    if not bodies or exposure.PROPERTY not in scene.properties:
        return None
    key = tuple((name, exposure.transform_key(bodies[name])) for name in exposure.BODIES if name in bodies)
    held = getattr(scene, '_displaced_bodies_cache', None)
    if held is not None and held[0] == key:
        return held[1]
    centres, cells = [], []
    for name in exposure.BODIES:
        if name in bodies and not exposure._at_rest(bodies[name]):
            centres.append(exposure.centers(engine, name))
            cells.append(np.asarray(exposure.rest(engine, name)[0], np.int64))
    found = DisplacedBodies(np.concatenate(centres), np.concatenate(cells)) if centres else None
    scene._displaced_bodies_cache = (key, found)
    return found


# Tissue that has moved from rest by more than this is read where it stands. Between it and what is read at rest no gap opens that a
# probe could take for a surface: the step is a fifth of a sample of a 1 mm grid, and a probe among moved samples allows for their stretch.
STANDING_MOVED_MM = .05
STANDING_PROBE_MM = .3
# How far from the pointed place moved tissue is looked for (a flap turned back lies beside the place it uncovered), and within what
# distance of it every sample is posed by its own displacement; farther off a cell is carried whole by its centre's.
STANDING_REACH_MM = 60.
STANDING_FINE_MM = 9.


class StandingGrid:
    """The material grid with deforming tissue where it stands now, about one place: the native grid keeps every cell where it lay at rest, so a
    reflected flap still filled the place it had uncovered. Everything but the samples of moved tissue is the grid's own answer."""

    def __init__(self, grid, geometry, moved, posed, fine):
        from scipy.spatial import cKDTree
        self._grid, self.moved, self.fine = grid, moved, fine
        affine = np.asarray(geometry.affine, float)
        sub = np.arange(64)
        self.offsets = (affine[:3, :3] @ ((np.stack([sub // 16, (sub // 4) % 4, sub % 4], axis=1) + .5) / SUB_SAMPLES - .5).T).T
        self.posed, self.tree = posed, cKDTree(posed)
        self.samples = {}

    def __getattr__(self, name):
        return getattr(self._grid, name)

    @classmethod
    def about(cls, world, geometry, point):
        """The standing grid about ``point``, or None where no deforming tissue near it has moved."""
        grid, soft = world.grid, getattr(world, 'soft', None)
        if soft is None or not hasattr(soft, 'displacement_at'):
            return None
        labels, affine = np.asarray(geometry.labels), np.asarray(geometry.affine, float)
        centre = np.linalg.inv(affine) @ np.append(np.asarray(point, float), 1.)
        half = STANDING_REACH_MM / np.linalg.norm(affine[:3, :3], axis=0)
        lo = np.clip(np.floor(centre[:3] - half).astype(int), 0, labels.shape)
        hi = np.clip(np.ceil(centre[:3] + half).astype(int) + 1, 0, labels.shape)
        box = labels[tuple(slice(a, b) for a, b in zip(lo, hi))]
        cells, posed, fine = [], [], {}
        scan = reference_paths.use_reference('bring-standing-scan')
        for region in soft.regions:
            if not scan and hasattr(soft, 'nodes'):
                # Hex8 displacements are convex combinations of the nodes (zero outside
                # the mesh). Half the threshold per coordinate leaves a strict margin
                # even at the corner of that cube: sqrt(3)/2 < 1.
                u = np.asarray(soft.nodes(region)['u'])
                if not u.size or np.max(np.abs(u)) <= .5 * STANDING_MOVED_MM:
                    check_bring()
                    continue
            wanted = soft.region_input(region)['labels']
            if not scan and 0 < len(wanted) <= 4 and np.issubdtype(box.dtype, np.integer):
                mask = box == wanted[0]
                for label in wanted[1:]:
                    mask |= box == label
            else:
                mask = np.isin(box, wanted)
            ijk = np.argwhere(mask) + lo
            if not len(ijk):
                continue
            check_bring()
            rest = ijk @ affine[:3, :3].T + affine[:3, 3]
            step = np.asarray(soft.displacement_at(region, rest), float).reshape(-1, 3)
            keep = np.linalg.norm(step, axis=1) > STANDING_MOVED_MM
            ids = np.ravel_multi_index(ijk[keep].T, labels.shape)
            now = rest[keep] + step[keep]
            fine.update({int(c): region for c in ids[np.linalg.norm(now - point, axis=1) < STANDING_FINE_MM]})
            cells.append(ids)
            posed.append(now)
        if not cells or not sum(map(len, cells)):
            return None
        cells, posed = np.concatenate(cells).astype(np.int64), np.concatenate(posed)
        order = np.argsort(cells)
        view = cls(grid, geometry, cells[order], posed[order], {})
        for region in soft.regions:
            own = np.array(sorted(c for c, name in fine.items() if name == region), np.int64)
            if len(own):
                rest = (np.stack(np.unravel_index(own, labels.shape), axis=1) @ affine[:3, :3].T + affine[:3, 3])[:, None] + view.offsets
                at = np.asarray(soft.deformed(region, rest.reshape(-1, 3)), float).reshape(-1, 64, 3)
                view.fine.update({int(c): p for c, p in zip(own, at)})
        return view

    def samples_inside(self, solid, classes=None):
        """The samples that have not moved."""
        cells, masks = self._grid.samples_inside(solid, classes)
        cells, masks = np.asarray(cells, np.int64), np.asarray(masks, np.uint64)
        still = self.moved[np.minimum(np.searchsorted(self.moved, cells), len(self.moved) - 1)] != cells   # both in their thousands, asked a thousand times
        return cells[still], masks[still]

    def moved_inside(self, solid, classes=None):
        """RAS centres of the moved samples inside ``solid`` where they stand, and the cell of each."""
        a, b, radius = np.asarray(solid['a'], float), np.asarray(solid['b'], float), float(solid['radius'])
        along = np.linspace(a, b, max(2, int(math.ceil(float(np.linalg.norm(b - a)))) + 1))
        near = np.array(sorted({i for hits in self.tree.query_ball_point(along, radius + 1.5) for i in hits}), np.int64)
        if len(near) and classes is not None:
            wanted = [i for i, name in enumerate(self._grid.material_classes) if name in classes]
            near = np.array([i for i in near if self._grid.material_class(int(self.moved[i])) in wanted], np.int64)
        if not len(near):
            return np.zeros((0, 3)), np.zeros(0, np.int64)
        cells = self.moved[near]
        points = np.stack([self.fine.get(int(c), self.posed[i] + self.offsets) for i, c in zip(near, cells)])
        live = ((np.asarray(self._grid.mask(cells), np.uint64)[:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
        if hasattr(self._grid, 'owner'):
            live &= ~np.fromiter((bool(self._grid.owner(int(c))) for c in cells), bool, len(cells))[:, None]
        points, source = points[live], np.repeat(cells, 64).reshape(-1, 64)[live]
        ab = b - a
        span = float(ab @ ab)
        t = np.zeros(len(points)) if span < 1e-12 else np.clip((points - a) @ ab / span, 0., 1.)
        inside = np.linalg.norm(points - (a + ab[None, :] * t[:, None]), axis=1) <= radius
        return points[inside], source[inside]


class StandingWorld:
    """A world read for a Bring whose ``grid`` is the ``StandingGrid``."""

    def __init__(self, world, grid):
        self._world, self.grid = world, grid

    def __getattr__(self, name):
        return getattr(self._world, name)


def standing_world(world, geometry, point):
    """``world``, or where deforming tissue near ``point`` has moved, the same world read as the tissue stands.
    ``RESECTIONLAB_REFERENCE_PATHS=bring-tissue-at-rest`` keeps the undeformed reading."""
    if getattr(world, 'grid', None) is None or reference_paths.use_reference('bring-tissue-at-rest'):
        return world
    grid = StandingGrid.about(world, geometry, np.asarray(point, float))
    return world if grid is None else StandingWorld(world, grid)


def _occupied_centres(grid, geometry, solid, posed_flaps=True, classes=None):
    """RAS centres of the occupied samples of the material grid inside ``solid``, and the cell of each. The resting samples of a displaced body are left out of the
    grid's (as in ``anatomy_penetration``) and its posed cells, when the scene carries them (``geometry._displaced_bodies``), are added. ``classes`` names the grid's
    materials to read (all when None)."""
    flaps = getattr(geometry, '_displaced_bodies', None) if posed_flaps else None
    extra = flaps.samples_inside(geometry, solid) if flaps is not None else None
    if isinstance(grid, StandingGrid):
        now = grid.moved_inside(solid, classes)
        extra = now if extra is None else (np.concatenate([extra[0], now[0]]), np.concatenate([extra[1], now[1]]))
    cells, masks = grid.samples_inside(solid, classes)
    if len(cells) == 0:
        return extra if extra is not None else (np.zeros((0, 3)), np.zeros(0, dtype=np.int64))
    cells = np.asarray(cells, dtype=np.int64)
    masks = np.asarray(masks, dtype=np.uint64)
    if hasattr(grid, 'owner'):
        keep = np.fromiter((not grid.owner(int(c)) for c in cells), bool, len(cells))
        cells, masks = cells[keep], masks[keep]
    bits = ((masks[:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
    row, sub = np.nonzero(bits)
    ijk = np.stack(np.unravel_index(cells[row], geometry.shape), axis=1)
    # A sample's index is 16 x + 4 y + z in the cell's sub-lattice (verified against ``MaterialGrid.sample_centre``).
    offset = (np.stack([sub // 16, (sub // 4) % 4, sub % 4], axis=1) + .5) / SUB_SAMPLES - .5
    affine = np.asarray(geometry.affine, float)
    points, source = (affine[:3, :3] @ (ijk + offset).T).T + affine[:3, 3], cells[row]
    if extra is not None and len(extra[0]):
        points, source = np.concatenate([points, extra[0]]), np.concatenate([source, extra[1]])
    return points, source


def region_name(geometry, cell):
    """The name of the scene region a cell is labelled with."""
    label = int(np.asarray(geometry.labels).ravel()[int(cell)])
    for region in geometry.regions:
        if int(region['id']) == label:
            return str(region.get('name', label))
    return f'label {label}'


def _sphere_volume_samples(geometry, radius):
    """The number of samples a sphere of ``radius`` holds when the grid is full (SUB_SAMPLES per axis of each voxel)."""
    voxel = abs(float(np.linalg.det(np.asarray(geometry.affine, float)[:3, :3])))
    return (4. / 3.) * math.pi * radius ** 3 / (voxel / SUB_SAMPLES ** 3)


def _tool_surface(point, names):
    """The instrument (of the tagged rows ``names``) whose surface lies within ``INSTRUMENT_SURFACE_MM`` of ``point``, with the normal from its axis."""
    best = None
    for name, tool in names:
        for row in tool:
            a, b, radius = row[:3], row[3:6], float(row[6])
            ab = b - a
            span = float(ab @ ab)
            t = 0. if span < 1e-12 else _segment_fraction((point - a) @ ab / span)
            away = point - (a + ab * t)
            gap = float(np.linalg.norm(away)) - radius
            if gap <= INSTRUMENT_SURFACE_MM and (best is None or gap < best[0]):
                n = away / max(float(np.linalg.norm(away)), 1e-9) if float(np.linalg.norm(away)) > 1e-9 else _unit(np.cross(ab, [0., 0., 1.]))
                best = (gap, name, n)
    return best


class Refusal(str):
    """A refusal sentence that carries its ``code`` (what the desktop switches its wording on): ``NO_SURFACE`` (nothing solid at the pointed place, or it is buried
    deeper than the probe reaches), ``OWN_INSTRUMENT``, ``NO_FACING_WAY`` (no direction faces the surface), ``SURFACE_BLOCKED`` (every way meets something named).
    ``told``: what a display that may not repeat the names of anatomy says instead (``blocked_ways``)."""

    def __new__(cls, text, code, told=None):
        self = super().__new__(cls, text)
        self.code = code
        self.told = told or {}
        return self


# The place a pointed point is moved to on the world's surface: samples of the grid are looked for within this of each step along the normal.
SNAP_PROBE_MM = .22   # at least half the diagonal of a sample cell (0.25 mm): no sample can lie between two probes
SNAP_STEP_MM = .125
SNAP_DIRECTIONS = 42
SNAP_FACING_MIN = .3


def _occupied_at(grid, geometry, point):
    solid = {'kind': 'capsule', 'a': tuple(float(v) for v in point), 'b': tuple(float(v) for v in point), 'radius': STANDING_PROBE_MM if isinstance(grid, StandingGrid) else SNAP_PROBE_MM}
    return bool(len(_occupied_centres(grid, geometry, solid)[0]))


def _directions(first, count=SNAP_DIRECTIONS):
    """``first`` and ``count`` equal-area directions over the sphere."""
    golden = math.pi * (3. - math.sqrt(5.))
    out = [_unit(first)]
    for i in range(count):
        z = 1. - 2. * (i + .5) / count
        r = math.sqrt(max(0., 1. - z * z))
        out.append(np.array([r * math.cos(i * golden), r * math.sin(i * golden), z]))
    return out


def _march(grid, geometry, point, direction, inside, limit_mm):
    """Distance along ``direction`` to the first free place (from inside material) or to the last free place before material (from the open), or ``None``."""
    previous = 0.
    for i in range(1, int(math.ceil(limit_mm / SNAP_STEP_MM)) + 1):
        d = i * SNAP_STEP_MM
        occupied = _occupied_at(grid, geometry, point + direction * d)
        if inside and not occupied:
            return d
        if not inside and occupied:
            return previous
        previous = d
    return None


def snap_to_surface(grid, geometry, point, normal, *, limit_mm=None, facing=False):
    """The point on the boundary of the world's material nearest to ``point``: of the directions ``normal`` (first, it wins a tie) and ``SNAP_DIRECTIONS``
    equal-area others, the shortest march to the boundary (from a point inside material the first free place, from a free point the last free place before
    material), ``facing`` restricting them as described below. Returns ``(site, signed_mm)`` (``signed_mm`` negative when the point was inside material) or ``(None, None)`` when no boundary lies within
    ``limit_mm`` (default: the last probe radius of ``surface_at``)."""
    limit = SURFACE_RADII_MM[-1] if limit_mm is None else limit_mm
    point = np.asarray(point, float)
    inside = _occupied_at(grid, geometry, point)
    best, best_direction = None, None
    for index, direction in enumerate(_directions(normal)):
        check_bring()
        # With ``facing`` (a point in a layer thinner than the probe, whose normal is the corridor's) only directions within about 72 degrees of the normal: the
        # point is put on the face the normal looks from, not on the back of the layer. Otherwise any direction: a buried point's own gradient normal is
        # unreliable, and the nearest boundary decides. A point inside material marches out, a free point marches in.
        if facing and float(np.dot(direction, _unit(normal))) < SNAP_FACING_MIN:
            continue
        for sign in ((1.,) if inside else (-1.,)):
            d = _march(grid, geometry, point, direction * sign, inside, limit if best is None else min(limit, best - 1e-9))
            if d is not None and (best is None or d < best - 1e-9):
                best, best_direction = d, direction * sign
        if best is not None and best <= SNAP_STEP_MM:
            break
    if best is None:
        return None, None
    return point + best_direction * best, (-best if inside else best)


def _thin_layer_normal(centres, away, outward):
    """The normal of a layer thinner than the probe (a one-voxel dura): the axis of least spread of its occupied samples, signed toward ``outward``
    (else toward ``away``), since the centroid of a layer the point lies in says nothing about the side."""
    spread = np.cov((centres - centres.mean(axis=0)).T)
    _, vectors = np.linalg.eigh(spread)
    axis = vectors[:, 0]
    reference = away if outward is None or float(np.linalg.norm(outward)) < 1e-9 else outward
    return axis if float(axis @ reference) >= 0. else -axis


def sites_on_the_pointed_surface(point, candidates, outward):
    """The registered sites that are the surface the pointer is on: at the pointed place's height along the corridor to within the first probe of ``surface_at``
    (``SURFACE_RADII_MM[0]``) and within its last probe (``SURFACE_RADII_MM[-1]``) across the corridor, the scales at which that surface is resolved. A site
    farther up the corridor is another surface (the pial site 15 mm above the floor of a cut, the cortex under a dura rim), and one farther to the side is
    another place (the cortex 10 mm from the floor of a pocket): for those the pointed place is taken itself (``choose_surface``)."""
    axis = _unit(outward)
    point = np.asarray(point, float)
    kept = []
    for c in candidates:
        offset = np.asarray(c['site'], float) - point
        height = float(np.dot(offset, axis))
        if abs(height) <= SURFACE_RADII_MM[0] and float(np.linalg.norm(offset - height * axis)) <= SURFACE_RADII_MM[-1]:
            kept.append(c)
    return kept


def _gradient_normal(grid, geometry, point, outward=None):
    """``(outward unit normal, region label of the nearest sample, fraction, radius, thin)`` from the occupied samples in the first sphere about ``point`` (radii of
    ``SURFACE_RADII_MM``) that is neither empty nor full, or ``None``."""
    for radius in SURFACE_RADII_MM:
        solid = {'kind': 'capsule', 'a': tuple(float(v) for v in point), 'b': tuple(float(v) for v in point), 'radius': radius}
        centres, cells = _occupied_centres(grid, geometry, solid)
        within = np.linalg.norm(centres - point, axis=1) <= radius if len(centres) else np.zeros(0, bool)
        centres, cells = centres[within], cells[within]
        fraction = len(centres) / _sphere_volume_samples(geometry, radius)
        if fraction < SURFACE_FRACTIONS[0] or fraction > SURFACE_FRACTIONS[1]:
            continue
        away = point - centres.mean(axis=0)
        # Within a fifth of the radius of the centroid the sphere holds a layer (or a ball) about the point: its side is not in the centroid.
        # A layer thinner than the sphere fills little of it; a sphere that is nearly full of material has a centroid near its centre for another reason.
        thin = float(np.linalg.norm(away)) < .2 * radius and fraction < .5
        if not thin and float(np.linalg.norm(away)) < 1e-6:
            continue
        normal = _thin_layer_normal(centres, away, outward) if thin else _unit(away)
        nearest = int(np.argmin(np.linalg.norm(centres - point, axis=1)))
        return normal, region_name(geometry, cells[nearest]), float(fraction), radius, thin
    return None


def surface_at(scene_geometry, world, slot, point, others, outward=None):
    """What the world holds at ``point``: ``{'kind': 'instrument' | 'tissue', 'label', 'normal'}`` (the outward unit normal), or ``{'refused': sentence}``
    when the point is on the asking hand's own instrument, or no occupied sample lies within the last of ``SURFACE_RADII_MM``."""
    point = np.asarray(point, float)
    own = next((h for h in world.hands() if h['slot'] == slot), None)
    if own and own['inserted']:
        found = _tool_surface(point, [(f'{slot} instrument ({_words(own["instrument"])})',
                                             np.asarray(world.posed_tool(slot)['capsules'], float).reshape(-1, 7))])
        if found:
            return {'refused': f'that place is on this hand\'s own instrument ({_words(own["instrument"])})', 'code': 'OWN_INSTRUMENT'}
    found = _tool_surface(point, others)
    if found:
        return {'kind': 'instrument', 'label': found[1], 'normal': found[2].tolist(), 'gapMm': found[0]}
    grid = getattr(world, 'grid', None)
    if grid is None:
        return {'refused': 'the world holds no material there', 'code': 'NO_SURFACE'}
    coarse = _gradient_normal(grid, scene_geometry, point, outward)
    if coarse is None:
        return {'refused': f'no tissue surface within {SURFACE_RADII_MM[-1]:g} mm of that place (it is in the open or inside tissue)', 'code': 'NO_SURFACE'}
    normal, label, fraction, radius, thin = coarse
    # The offered place lies ON the surface: the pointed point (a drawn mesh ahead of or behind the grid, or buried under it) is moved to the nearest boundary of
    # the material, and the normal is read again where the surface is, or refused when no boundary lies within the probe's reach.
    site, signed = snap_to_surface(grid, scene_geometry, point, normal, facing=thin)
    if site is None:
        return {'refused': f'that place is {"inside " + label if fraction > .5 else "in the open near " + label} with no surface within '
                           f'{SURFACE_RADII_MM[-1]:g} mm', 'code': 'NO_SURFACE'}
    local = _gradient_normal(grid, scene_geometry, site, outward)
    if local is not None:
        normal, label = local[0], local[1]
    return {'kind': 'tissue', 'label': label, 'normal': normal.tolist(), 'fraction': float(fraction), 'radiusMm': radius,
            'site': site.tolist(), 'snappedMm': abs(signed), 'wasInside': signed < 0.}



def _penetration_split(world, geometry, rows, tip, handle=False):
    """``((depth, cell) into stiff material, (depth, cell) into soft material)``: the deepest an occupied sample of the world lies inside a posed tool's
    capsules, mm (the capsule's radius less the sample's distance from its axis), by class of the sample's cell: ``STIFF_CLASSES`` (bone, dura and
    membrane, vessel) against everything else (brain, tumour, scalp), which the contact law lets a tool press and displace under its force cap. ``(0., None)``
    when none. Only capsules whose segment passes within ``DISTAL_MM`` of ``tip``; with ``handle`` only the others, against stiff material alone. A grid that
    names no classes counts every sample as stiff."""
    grid = getattr(world, 'grid', None)
    stiff, soft = (0., None), (0., None)
    if grid is None:
        return stiff, soft
    names = list(getattr(grid, 'material_classes', ()))
    classify = getattr(grid, 'material_class', None)
    flaps = holds_moved_bodies(world)   # a moved flap is stiff there, whatever its material
    for row in rows:
        if row[6] <= 0.:
            continue
        a, b = row[:3], row[3:6]
        ab = b - a
        span = float(ab @ ab)
        near = a + ab * (0. if span < 1e-12 else _segment_fraction((tip - a) @ ab / span))
        if (float(np.linalg.norm(near - tip)) > DISTAL_MM) != handle:
            continue
        solid = {'kind': 'capsule', 'a': tuple(float(v) for v in a), 'b': tuple(float(v) for v in b), 'radius': float(row[6])}
        centres, cells = _occupied_centres(grid, geometry, solid, classes=[c for c in STIFF_CLASSES if c in names] if handle and names else None)
        if not len(centres):
            continue
        t = np.zeros(len(centres)) if span < 1e-12 else np.clip((centres - a) @ ab / span, 0., 1.)
        depth = float(row[6]) - np.linalg.norm(centres - (a + ab[None, :] * t[:, None]), axis=1)
        if classify is None or not names:
            stiff_mask = np.ones(len(cells), bool)
        else:
            asked, which = np.unique(cells, return_inverse=True)
            stiff_mask = np.array([names[int(classify(int(c)))] in STIFF_CLASSES or (flaps and bool(grid.owner(int(c)))) for c in asked], bool)[which]
        for mask, current in ((stiff_mask, 'stiff'), (~stiff_mask, 'soft')):
            if not mask.any() or (handle and current == 'soft'):
                continue
            masked = np.where(mask, depth, -np.inf)
            i = int(np.argmax(masked))
            if current == 'stiff' and masked[i] > stiff[0]:
                stiff = (float(masked[i]), int(cells[i]))
            elif current == 'soft' and masked[i] > soft[0]:
                soft = (float(masked[i]), int(cells[i]))
    return stiff, soft


def _soft_back(scene, geometry, world, instrument, standoff_pose, axis, back_mm, step_mm):
    """Where the tool first touches soft material on its way in: the largest ``back`` (mm behind the stand-off) whose pose reaches more than ``SOFT_TOUCH_MM`` into a soft sample,
    found on the coarse sweep and refined to 0.5 mm, or ``None``."""
    position = np.asarray(standoff_pose['position'], float)
    axis = np.asarray(axis, float)

    def gentle(back):
        pose = {'position': list(position - axis * back), 'quaternion': list(standoff_pose['quaternion'])}
        rows = tool_rows(scene, instrument, pose)
        return _penetration_split(world, geometry, rows, np.asarray(pose['position'], float))[1][0] > SOFT_TOUCH_MM
    coarse = [float(b) for b in np.arange(0., back_mm + 1e-9, step_mm) if gentle(float(b))]
    if not coarse:
        return None
    outermost = max(coarse)
    for back in np.arange(min(outermost + step_mm - .5, back_mm), outermost - 1e-9, -.5):
        if gentle(float(back)):
            return float(back)
    return outermost


def label_name(geometry, label):
    """The name of the scene region with this label."""
    for region in geometry.regions:
        if int(region['id']) == int(label):
            return str(region.get('name', label))
    return f'label {int(label)}'


class NativeWay:
    """Read-only sweeps against deformed tissue (W3, way_query.cpp). The bridge can use one restored
    snapshot or ask the live runner at each tick boundary (bring-live-sweeps). The Python alternative
    (bring-clearance-python) checks the undeformed grid, as do rungs beyond MAX_SWEEPS."""
    MAX_SWEEPS = 24

    def __init__(self, query, budget=None):
        self.query, self.budget = query, self.MAX_SWEEPS if budget is None else budget
        self.sweeps, self.ms, self.confirmed, self.rejected, self.opened = 0, 0., 0, 0, 0

    def sweep(self, standoff_pose, axis, back_mm):
        if self.budget <= 0:
            return None
        check_bring()
        self.budget -= 1
        axis = np.asarray(axis, float)
        position = np.asarray(standoff_pose['position'], float)
        try:
            answer = self.query(tuple(position - axis * back_mm), tuple(axis), tuple(standoff_pose['quaternion']), float(back_mm), False)
        except Exception:   # the runner is stopping: the undeformed answer stands
            return None
        self.sweeps += 1
        self.ms += float(answer.get('ms') or 0.)
        return answer if answer.get('status') == 'ok' else None


def exchange_standoff(sweep, slot, chosen, roll):
    """Recheck a tray return on the deformed snapshot, outside the ladder budget.

    The route tolerance can swallow an entire narrow hook. A tray return
    has no permission to press. Stop short on the same axis for a near
    soft contact only, and confirm the new approach including its far end.
    """
    axis = np.asarray(chosen['axis'], float)
    q = quaternion_about(axis, roll)
    end = np.asarray(chosen['site'], float) - axis * (STANDOFF_MM + chosen.get('boreBackMm', 0.))
    back = 0.
    for _ in range(2):
        check_bring()
        result = sweep(slot, end - axis * (SWEEP_BACK_MM + back), axis, q, SWEEP_BACK_MM,
                       .125, CLEARANCE_MARGIN_MM, 0., 0., False, True)
        if result['status'] != 'ok':
            return None
        if result['clear']:
            return back
        if back or result['blockKind'] != 'soft':
            return None
        back = SWEEP_BACK_MM - result['blockedAtMm'] + .5
        if not 0. < back <= STANDOFF_MM:
            return None


# Where the controls set a tool down first, behind the stand-off (desktop sandbox.ts ``bringLimits.exteriorMm[0]``), and how much open way is left
# before the first thing the strict sweep meets when it is set down nearer.
START_FAR_MM = 30.
START_KEEP_MM = 4.


def open_start(sweep, slot, chosen, roll, stand_mm):
    """How near the stand-off a tool may be set down without passing over anything: mm behind the stand-off, or None.

    The way from ``START_FAR_MM`` is swept as a tray return is (``exchange_standoff``): no tissue touched at all, other tools at their
    margin, tissue where it is now. What lies between the far start and the answer is therefore open along the whole instrument, and
    at least ``START_KEEP_MM`` of open way remains before the first touch. This only says where the move may begin: the placement is
    still refused inside anything, and the move still stops on contact.
    """
    check_bring()
    axis = np.asarray(chosen['axis'], float)
    end = np.asarray(chosen['site'], float) - axis * stand_mm
    result = sweep(slot, end - axis * START_FAR_MM, axis, quaternion_about(axis, roll), START_FAR_MM,
                   .125, CLEARANCE_MARGIN_MM, 0., 0., False, True)
    if result['status'] != 'ok':
        return None
    if result['clear']:
        return 0.
    near = START_FAR_MM - result['blockedAtMm'] + START_KEEP_MM
    return near if near < START_FAR_MM else None


def _tissue_now(geometry, result, answer, back_mm):
    """``result`` (the undeformed grid's) replaced by the native sweep's answer on the tissue as it is now."""
    if answer['clear']:
        return {**result, 'maxStiffMm': answer.get('maxStiffMm', result['maxStiffMm']), 'clear': True, 'blocker': None, 'at': None, 'blockerClass': None, 'minGapMm': answer['minGapMm'], 'deformed': True}
    kind = answer['blockKind']
    name = answer['name'] if kind == 'tool' else label_name(geometry, answer['label'])
    return {**result, 'clear': False, 'blocker': name, 'at': float(back_mm) - float(answer['blockedAtMm']), 'blockerClass': kind,
            'minGapMm': answer['minGapMm'], 'deformed': True}


def surface_clearance(scene, geometry, world, instrument, standoff_pose, axis, others, *, back_mm=SWEEP_BACK_MM, step_mm=SWEEP_STEP_MM, soft='block', native=None,
                      stiff_limit=ROUTE_PENETRATION_MM):
    """``approach_clearance`` and the material of the world: the sweep from ``back_mm`` behind the stand-off to the stand-off, blocked by another tool
    closer than ``CLEARANCE_MARGIN_MM`` or by stiff material (bone, dura, vessel) reached deeper than ``stiff_limit`` (normally ``ROUTE_PENETRATION_MM``). Soft material (brain, tumour,
    scalp) deeper than that blocks with ``soft='block'``; with ``soft='yield'`` what reaches more than ``SOFT_TOUCH_MM`` is only recorded with ``soft='yield'``, together with where the tool first touches it
    (``touchBackMm``, behind the stand-off: the way ends there, a tool is not driven into soft tissue). Same answer shape as ``approach_clearance``; the blocker of the second
    kind is the region's name; ``blockerClass`` is ``tool``, ``stiff`` or ``soft``; ``yields`` names the soft regions met and ``softMm`` totals how far past the touch."""
    position = np.asarray(standoff_pose['position'], float)
    min_gap, blocker, at, kind = math.inf, None, None, None
    yields, soft_mm, max_stiff = [], 0., 0.
    for back in np.arange(0., back_mm + 1e-9, step_mm):
        check_bring()
        pose = {'position': list(position - np.asarray(axis, float) * back), 'quaternion': list(standoff_pose['quaternion'])}
        rows = tool_rows(scene, instrument, pose)
        for name, other in others:
            gap = rows_gap(rows, other)
            min_gap = min(min_gap, gap)
            if gap < CLEARANCE_MARGIN_MM and blocker is None:
                blocker, at, kind = name, float(back), 'tool'
        if blocker is None:
            (hard, hard_cell), (gentle, gentle_cell) = _penetration_split(world, geometry, rows, np.asarray(pose['position'], float))
            max_stiff = max(max_stiff, hard)
            if hard > stiff_limit:
                blocker, at, kind = region_name(geometry, hard_cell), float(back), 'stiff'
            elif gentle > (ROUTE_PENETRATION_MM if soft == 'block' else SOFT_TOUCH_MM):
                if soft == 'block':
                    blocker, at, kind = region_name(geometry, gentle_cell), float(back), 'soft'
                else:
                    name = region_name(geometry, gentle_cell)
                    if name not in yields:
                        yields.append(name)
                    soft_mm += gentle - SOFT_TOUCH_MM
        if blocker is not None:
            break
    touch_back = None
    if blocker is None and yields:
        touch_back = _soft_back(scene, geometry, world, instrument, standoff_pose, axis, back_mm, step_mm)
    result = {'clear': blocker is None, 'minGapMm': None if math.isinf(min_gap) else float(min_gap), 'blocker': blocker, 'at': at,
              'blockerClass': kind, 'maxStiffMm': max_stiff, 'yields': yields, 'softMm': soft_mm, 'touchBackMm': touch_back}
    answer = None
    # The tissue as it is now (W3): a way the undeformed grid calls clear is confirmed, and one it blocks only by soft material is offered, to the native sweep.
    if native is not None and soft == 'block' and (result['clear'] or result['blockerClass'] == 'soft'):
        answer = native.sweep(standoff_pose, axis, back_mm)
        if answer is not None:
            now = _tissue_now(geometry, result, answer, back_mm)
            if result['clear'] and not now['clear']:
                native.rejected += 1
            elif not result['clear'] and now['clear']:
                native.opened += 1
            else:
                native.confirmed += 1
            result = now
    # The handle, on a way the rest leaves clear, as the native sweep (which answered it above) tests it.
    if answer is None and result['clear'] and not reference_paths.use_reference('bring-capsules-only'):
        for back in np.arange(0., back_mm + 1e-9, step_mm):
            check_bring()
            tip = position - np.asarray(axis, float) * back
            hard, cell = _penetration_split(world, geometry, tool_rows(scene, instrument, {'position': list(tip), 'quaternion': list(standoff_pose['quaternion'])}), tip, handle=True)[0]
            result['maxStiffMm'] = max(result['maxStiffMm'], hard)
            if hard > stiff_limit:
                return {**result, 'clear': False, 'blocker': region_name(geometry, cell), 'at': float(back), 'blockerClass': 'stiff'}
    return result


def blocked_ways(geometry, tried, point, axis, roll_quaternion, native):
    """What can be said of blocked ways without naming anatomy, and what stops the tool on the straight way (None: not measured). ``straightStopMm``: how far short of the stand-off the tool is stopped as it comes in along ``axis``,
    the first way tried, by one more native sweep (none: not told). The ``at`` of a tried way is another place: the blocked pose nearest the stand-off.
    ``instrumentInTheWay``: another instrument that blocks ways, and whether it blocks all of them."""
    told, straight, blocked = {}, None, [t for t in tried if t.get('blocker')]
    if native is not None:
        pose = {'position': (np.asarray(point, float) - axis * STANDOFF_MM).tolist(), 'quaternion': quaternion_about(axis, roll_quaternion).tolist()}
        native.budget = max(native.budget, 1)
        answer = native.sweep(pose, axis, SWEEP_BACK_MM)
        if answer is not None and not answer['clear']:
            straight = _tissue_now(geometry, {}, answer, SWEEP_BACK_MM)
            told['straightStopMm'] = straight['at']
    names = [t['blocker'] for t in blocked if t['blockerClass'] == 'tool']
    if names:
        told['instrumentInTheWay'] = {'name': max(dict.fromkeys(names), key=names.count), 'everyWay': len(names) == len(blocked)}
    return told, straight and straight['blocker']


def surface_axes(normal, outward=None, previous=None):
    """The approach axes (toward the tissue) for a surface with outward unit ``normal``, as ``(axis, degrees from the normal axis, base)``, cheapest first:
    the normal axis and cones of ``TILTS_DEG`` about it, then the corridor's own axis (``-outward``, when it is not the normal's) and cones about it. Only
    axes that face the surface (``FACING_MIN``). ``previous`` is the axis the hand's tool last stood along (the previous tool of a tool change: its way to this place was clear by
    construction): offered as one more rung, exactly, when it faces the surface within ``OPEN_MAX_DEG`` of the normal and no other rung is within half a degree of it."""
    n = _unit(normal)
    bases = [('surface normal', n)]
    if outward is not None and np.linalg.norm(outward) > 1e-9 and float(np.dot(_unit(outward), n)) < math.cos(math.radians(2.)):
        bases.append(('corridor axis', _unit(outward)))
    cones = [(name, approaches(base)) for name, base in bases]
    out, seen = [], []
    scalar = reference_paths.use_reference('bring-repeated-dots')
    directions = np.empty((sum(len(axes) for _, axes in cones) + 1 + OPEN_DIRECTIONS, 3))

    def close_to_seen(axis, degrees):
        limit = math.cos(math.radians(degrees))
        if scalar:
            return any(float(np.dot(axis, other)) > limit for other in seen)
        # The directions have unit length. Keep the scalar dot for any possible match,
        # including a guard band for different vector reduction orders at the cutoff.
        previous_axes = directions[:len(seen)]
        near = previous_axes[previous_axes @ axis > limit - 1.e-12]
        return any(float(np.dot(axis, other)) > limit for other in near)

    for name, axes in cones:
        for axis, _tilt in axes:
            if float(np.dot(axis, n)) > -FACING_MIN:
                continue
            if close_to_seen(axis, .5):
                continue
            directions[len(seen)] = axis
            seen.append(axis)
            out.append((axis, math.degrees(math.acos(max(-1., min(1., float(np.dot(axis, -n)))))), name))
    if previous is not None and np.linalg.norm(previous) > 1e-9:
        axis = _unit(previous)
        if float(np.dot(axis, n)) <= -FACING_MIN and float(np.dot(axis, -n)) >= math.cos(math.radians(OPEN_MAX_DEG)) \
                and not close_to_seen(axis, .5):
            directions[len(seen)] = axis
            seen.append(axis)
            out.append((axis, math.degrees(math.acos(max(-1., min(1., float(np.dot(axis, -n)))))), 'previous tool axis'))
    # Then every other direction that faces the surface, over the facing hemisphere (a cut leaves a bore that runs along the tool that made it, which need not be
    # near the normal or the corridor axis): the world decides which of them is clear.
    golden = math.pi * (3. - math.sqrt(5.))
    e1 = _unit(np.cross(n, [0., 0., 1.]) if abs(n[2]) < .95 else np.cross(n, [1., 0., 0.]))
    e2 = np.cross(n, e1)
    for i in range(OPEN_DIRECTIONS):
        # equal-area samples of the cap within ``OPEN_MAX_DEG`` of the normal axis
        cosine = 1. - (1. - math.cos(math.radians(OPEN_MAX_DEG))) * (i + .5) / OPEN_DIRECTIONS
        sine, azimuth = math.sqrt(max(0., 1. - cosine * cosine)), i * golden
        axis = _unit(-n * cosine + sine * (math.cos(azimuth) * e1 + math.sin(azimuth) * e2))
        if float(np.dot(axis, n)) > -FACING_MIN or close_to_seen(axis, OPEN_SEPARATION_DEG):
            continue
        directions[len(seen)] = axis
        seen.append(axis)
        out.append((axis, math.degrees(math.acos(max(-1., min(1., float(np.dot(axis, -n)))))), 'open direction'))
    return sorted(out, key=lambda item: item[1])


# What pressing a way through soft material costs, mm per mm (past the tolerance) per pose of the sweep: the way that displaces least wins, then the lean.
SOFT_COST_MM = 1.


def _yielding_way(scene, geometry, world, instrument, inserted, hand, others, point, normal, outward, roll, surface, tried):
    """The second pass of ``choose_surface``, when every way is blocked and some of them only by soft material (brain, tumour, scalp): the same ways with soft
    material yielding, the cost of a lean plus ``SOFT_COST_MM`` for what it presses aside. Stiff anatomy and other tools still block. The tool is let go and the
    contact law stops it where the tissue resists; the answer names what it presses (``yields``)."""
    best = None
    for axis, tilt, rule in surface_axes(normal, outward):
        if rule == 'open direction':
            continue   # a shaft is let press soft material only along the ways a surgeon steers (the normal, the corridor and their cones), not through it from the side
        if best is not None and TILT_COST_MM_PER_DEG * tilt >= best['costMm']:
            break
        pose = {'position': (point - axis * STANDOFF_MM).tolist(), 'quaternion': quaternion_about(axis, roll).tolist()}
        result = surface_clearance(scene, geometry, world, instrument, pose, axis, others, soft='yield')
        tried.append({'site': point.tolist(), 'tiltDeg': tilt, 'rule': rule, 'pass': 'yielding', **result})
        if not result['clear']:
            continue
        via_exterior, lift, gap = False, 0., result['minGapMm']
        if inserted:
            _, lift, via_exterior = way_over(scene, world, instrument, hand, pose, others)
        cost = TILT_COST_MM_PER_DEG * tilt + SOFT_COST_MM * result['softMm'] + (EXTERIOR_COST_MM if via_exterior else 0.)
        if best is None or cost < best['costMm']:
            best = {'site': point.tolist(), 'axis': axis.tolist(), 'tiltDeg': tilt, 'rule': rule, 'minGapMm': gap, 'viaExterior': via_exterior, 'liftMm': lift,
                    'costMm': cost, 'normal': normal.tolist(), 'surface': surface['label'], 'surfaceKind': surface['kind'],
                    'snappedMm': surface.get('snappedMm', 0.), 'wasInside': surface.get('wasInside', False), 'yields': result['yields'],
                    # the way ends where the tool first touches soft material; ``bring-soft-cap`` keeps the W1b version, which goes on to the stand-off and presses to the hand's cap
                    'touchBackMm': 0. if reference_paths.use_reference('bring-soft-cap') else (result['touchBackMm'] or 0.)}
    return best


BLADE_FORMS = ('blade-heel', 'blade-point')
ABOVE_CUT_MM = 20.      # the farthest up from a place in a cut that a blade is brought to: more than the scalp is thick
ABOVE_STEP_MM = 1.
OUTSIDE_RADIUS_MM = 8.  # the ball of material whose middle says which way is out: wider than a cut, narrower than a head


def _grazes_soft(scene, world, instrument, pose, axis):
    """Whether a tool that comes down ``axis`` to ``pose`` reaches more than ``SOFT_TOUCH_MM`` into soft tissue on the way."""
    return any(_meets_soft(world, tool_rows(scene, instrument, {**pose, 'position': (np.asarray(pose['position'], float) - np.asarray(axis, float) * back).tolist()}))
               for back in np.arange(0., ABOVE_CUT_MM + 1e-9, 1.))


def _above_cut(scene, geometry, world, instrument, inserted, hand, others, point, normal, outward, roll, surface, tried):
    """A place in a cut that is too narrow for the blade: the blade is brought to the nearest place straight above it that is clear of the skin, and the
    operator lets it into the cut. Pressed in from the side, as a blunt tool is, it would cut its own way there."""
    grid = world.grid
    ball = {'kind': 'capsule', 'a': tuple(point.tolist()), 'b': tuple(point.tolist()), 'radius': OUTSIDE_RADIUS_MM}
    cells, masks = grid.samples_inside(ball, list(grid.material_classes))
    out = np.zeros(3)
    if len(cells):
        where = np.array(np.unravel_index(np.asarray(cells, np.int64), geometry.labels.shape)).T
        middles = where @ np.asarray(geometry.affine)[:3, :3].T + np.asarray(geometry.affine)[:3, 3]
        count = np.array([bin(int(m)).count('1') for m in np.asarray(masks, np.uint64)], float)
        out = point - (count[:, None] * middles).sum(0) / count.sum()
    if np.linalg.norm(out) < .25:
        if outward is None:
            return None
        out = np.asarray(outward, float)
    out = _unit(out)
    ways = approaches(out)
    for leaning in (ways[:1], ways[1:]):
        for up, (axis, tilt) in ((up, way) for up in np.arange(ABOVE_STEP_MM, ABOVE_CUT_MM + 1e-9, ABOVE_STEP_MM) for way in leaning):
            site = point + up * out
            pose = {'position': (site - axis * STANDOFF_MM).tolist(), 'quaternion': quaternion_about(axis, roll).tolist()}
            if _grazes_soft(scene, world, instrument, pose, axis):
                continue
            result = surface_clearance(scene, geometry, world, instrument, pose, axis, others)
            tried.append({'site': site.tolist(), 'tiltDeg': tilt, 'rule': 'above the cut', 'pass': 'above', **result})
            if not result['clear']:
                continue
            via_exterior, lift, gap = False, 0., result['minGapMm']
            if inserted:
                _, lift, via_exterior = way_over(scene, world, instrument, hand, pose, others)
            return {'site': site.tolist(), 'axis': axis.tolist(), 'tiltDeg': tilt, 'rule': 'above the cut', 'minGapMm': gap, 'viaExterior': via_exterior,
                    'liftMm': lift, 'costMm': TILT_COST_MM_PER_DEG * tilt, 'normal': normal.tolist(), 'surface': surface['label'],
                    'surfaceKind': surface['kind'], 'snappedMm': surface.get('snappedMm', 0.) + float(up), 'wasInside': surface.get('wasInside', False)}
    return None


# Assumed local scale in RAS mm. A section spans two of the 0.25 mm samples on a 1 mm grid.
BORE_SECTION_MM = .5
BORE_RADIUS_MM = 4.


def _bore_cylinder(points):
    """Estimate a minimum-radius cylinder enclosing a local cut. Work on hull vertices in RAS mm."""
    from scipy.optimize import minimize
    from scipy.spatial import ConvexHull, QhullError

    centre = points.mean(axis=0)
    local = points - centre
    try:
        hull = ConvexHull(local)
    except QhullError:
        return None
    v = local[hull.vertices]
    if len(v) > 512:
        return None

    def fit(axis):
        # Two tilt and two lateral coordinates. Each hull vertex constrains
        # the squared radius. The axis passes through the centroid plane.
        u = _unit(np.cross(axis, np.eye(3)[np.argmin(abs(axis))]))
        basis = np.column_stack((u, np.cross(axis, u)))

        def project(x):
            a = axis + basis @ x[:2]
            norm = np.linalg.norm(a)
            a /= norm
            offsets = v - basis @ x[2:4]
            z = offsets @ a
            return a, offsets - z[:, None] * a, z / norm

        def margins(x):
            radial = project(x)[1]
            return x[4] - np.sum(radial * radial, axis=1)

        def jacobian(x):
            _, radial, z = project(x)
            lateral = 2 * radial @ basis
            return np.column_stack((lateral * z[:, None], lateral, np.ones(len(v))))

        x = np.zeros(5)
        x[4] = -margins(x).min()
        optimum = minimize(lambda x: x[4], x, jac=lambda x: np.array([0., 0., 0., 0., 1.]),
                       method='SLSQP', constraints=[dict(type='ineq', fun=margins, jac=jacobian)],
                       callback=lambda _: check_bring(), options=dict(maxiter=24, ftol=1.e-8))
        if optimum.success and BORE_SECTION_MM**2 <= optimum.fun <= BORE_RADIUS_MM**2:
            return math.sqrt(optimum.fun), centre + basis @ optimum.x[2:4], project(optimum.x)[0]

    # A shallow opening and a deep one need different starting directions.
    axes = np.linalg.eigh(local.T @ local)[1].T
    fits = [fit(axis) for axis in axes]
    return min(filter(None, fits), key=lambda f: f[0], default=None)


def _cut_bore(geometry, world, point, normal, outward):
    """Fit a single connected cut in the local bone. No history of tool choices or pointer pixels."""
    grid = getattr(world, 'grid', None)
    if not hasattr(grid, 'rest_mask') or 'bone' not in getattr(grid, 'material_classes', ()):
        return None
    check_bring()
    affine = np.asarray(geometry.affine, float)
    inv = np.linalg.inv(affine[:3, :3])
    ijk = inv @ (point - affine[:3, 3])
    reach = (2 * BORE_RADIUS_MM + BORE_SECTION_MM) * np.linalg.norm(inv, axis=1)
    lo = np.maximum(0, np.floor(ijk - reach).astype(int))
    hi = np.minimum(geometry.shape, np.ceil(ijk + reach).astype(int) + 1)
    shape = hi - lo
    if min(shape) < 1 or math.prod(shape) > 32768:
        return None
    labels = np.asarray(geometry.labels)[tuple(slice(a, b) for a, b in zip(lo, hi))]
    bone = [r['id'] for r in geometry.regions if r.get('material') == 'bone']
    where = np.argwhere(np.isin(labels, bone))
    if not len(where):
        return None
    cells = np.ravel_multi_index((where + lo).T, geometry.shape)
    removed = np.asarray(grid.rest_mask(cells), np.uint64) & ~np.asarray(grid.mask(cells), np.uint64)
    edited = np.flatnonzero(removed)
    if not len(edited):
        return None
    from scipy.ndimage import label
    check_bring()
    masks = np.zeros(shape, dtype=np.uint64)
    if hasattr(grid, 'owner'):
        edited = [i for i in edited if not grid.owner(int(cells[i]))]
    masks[tuple(where[edited].T)] = removed[edited]
    sub = ((masks[..., None] >> np.arange(64, dtype=np.uint64)) & 1).astype(bool)
    volume = sub.reshape(*shape, 4, 4, 4).transpose(0, 3, 1, 4, 2, 5).reshape(*(4 * shape))
    components, _ = label(volume)
    indices = np.argwhere(volume)
    if len(indices) < 32:
        return None
    points = ((indices + .5) / 4 + lo - .5) @ affine[:3, :3].T + affine[:3, 3]
    ids = components[tuple(indices.T)]
    selected = ids == ids[np.argmin(np.linalg.norm(points - point, axis=1))]
    part = indices[selected]
    if not 32 <= len(part) <= 65536 or np.any(part == 0) or np.any(part == 4 * shape - 1):
        return None
    fit = _bore_cylinder(points[selected])
    if fit is None:
        return None
    radius, centre, axis = fit
    if axis @ (outward if outward is not None else normal) > 0:
        axis = -axis
    off = np.linalg.norm(np.cross(point - centre, axis))
    if off > radius + BORE_SECTION_MM:
        return None
    z = (points[selected] - point) @ axis
    if z.min() > BORE_SECTION_MM or z.max() < -BORE_SECTION_MM or np.ptp(z) < 2 * BORE_SECTION_MM:
        return None
    # A slot, open notch or pair of merged holes need not have a bore.
    # Require a ring of retained bone around a substantially empty core.
    start = centre + ((point - centre) @ axis) * axis
    solid = dict(kind='capsule', a=tuple(start + z.min() * axis), b=tuple(start + z.max() * axis),
                 radius=radius + BORE_SECTION_MM)
    samples, _ = _occupied_centres(grid, geometry, solid, posed_flaps=False, classes=['bone'])
    side = _unit(np.cross(axis, np.eye(3)[np.argmin(abs(axis))]))
    v = samples - start
    x, y, h = v @ side, v @ np.cross(axis, side), v @ axis
    r = np.hypot(x, y)
    for a in np.arange(z.min(), z.max() - BORE_SECTION_MM, BORE_SECTION_MM):
        section = (h >= a) & (h < a + BORE_SECTION_MM)
        if not section.any() or r[section].min() < radius - BORE_SECTION_MM:
            continue
        angles = np.sort(np.arctan2(y[section], x[section]))
        if np.diff(angles, append=angles[0] + 2 * math.pi).max() < 2 * math.pi / 3:
            return axis, float(off)
    return None


def _bore_axis(geometry, world, hand, point, normal, label):
    """The withdrawn shaft's direction only where retained bone surrounds an open section of that line near the site."""
    if hand['inserted'] or 'quaternion' not in hand or 'position' not in hand:
        return None
    grid = getattr(world, 'grid', None)
    if 'bone' not in getattr(grid, 'material_classes', ()):
        return None
    axis = shaft_axis(hand['quaternion'])
    tip = np.asarray(hand['position'], float)
    delta = point - tip
    centre = tip + (delta @ axis) * axis
    if np.linalg.norm(point - centre) > TIP_MM or abs(delta @ axis) > SWEEP_BACK_MM:
        return None
    if axis @ normal > -max(FACING_MIN, math.cos(math.radians(OPEN_MAX_DEG))):
        return None
    check_bring()
    solid = {'kind': 'capsule', 'a': tuple(centre), 'b': tuple(centre), 'radius': math.hypot(BORE_RADIUS_MM, TIP_MM)}
    samples, cells = _occupied_centres(grid, geometry, solid, posed_flaps=False, classes=['bone'])
    if not len(samples):
        return None
    distance = np.linalg.norm(samples - point, axis=1)
    nearest = int(np.argmin(distance))
    if distance[nearest] > BORE_SECTION_MM or region_name(geometry, cells[nearest]) != label:
        return None
    # Cross sections perpendicular to the old shaft, in RAS mm. A flat face or one wall cannot
    # surround an empty core. Require bone all around it (no empty third of a turn).
    side = _unit(np.cross(axis, [0., 0., 1.] if abs(axis[2]) < .95 else [1., 0., 0.]))
    offsets = samples - centre
    x, y, z = offsets @ side, offsets @ np.cross(axis, side), offsets @ axis
    radius = np.hypot(x, y)
    for height in np.arange(-TIP_MM, TIP_MM, BORE_SECTION_MM):
        ring = (z >= height) & (z < height + BORE_SECTION_MM) & (radius <= BORE_RADIUS_MM)
        if not ring.any() or radius[ring].min() < BORE_SECTION_MM:
            continue
        angles = np.sort(np.arctan2(y[ring], x[ring]))
        if np.diff(angles, append=angles[0] + 2 * math.pi).max() < 2 * math.pi / 3:
            return axis
    return None


def choose_surface(scene, geometry, world, slot, point, outward=None, roll_quaternion=None, *, press=True, native_way=None):
    """The pointed place as the hand's working point, and the way to it.

    Returns ``(chosen, tried, why)``: ``chosen`` has ``site`` (the point), ``axis`` (toward the tissue), ``normal``, ``tiltDeg`` (from the surface
    normal), ``rule`` (``surface normal`` or ``corridor axis``: the cone axis, or an estimated opening or previous bore axis on a return), ``surface`` (the region or instrument it is on),
    ``minGapMm``, ``costMm`` and ``viaExterior``; ``tried`` lists what was checked; ``why`` is a sentence, which names the obstacle, when nothing is clear.
    """
    point = np.asarray(point, float)
    hand = next(h for h in world.hands() if h['slot'] == slot)
    instrument, inserted = hand['instrument'], bool(hand['inserted'])
    others = other_tools(scene, world, slot, _bring_solid)
    world = standing_world(world, geometry, point)
    surface = surface_at(geometry, world, slot, point, others, outward)
    if 'refused' in surface:
        return None, [], Refusal(surface['refused'], surface['code'])
    point = np.asarray(surface.get('site', point), float)
    normal = np.asarray(surface['normal'], float)
    tried, blockers, best = [], {}, None
    # A route within the broad grid allowance can still put the shaft into
    # the skull at the hand's force limit. Prefer a way within the contact
    # sweep's tolerance. Keep the original best as fallback for coarse grids.
    fallback = None
    tol = world.contact.parameters()['stiffToleranceMm'] if getattr(world, 'contact', None) else .05
    prefer_clear = not reference_paths.use_reference('bring-lean-first')
    previous = shaft_axis(roll_quaternion) if roll_quaternion is not None else None
    # What presses a blunt tool aside is cut by a blade.
    blade = press and goes_over(scene) and \
        any(part['form'] in BLADE_FORMS for part in scene.tool_shape(instrument).get('parts', ()))
    if blade:
        straight = -_unit(normal)
        pose = {'position': (point - straight * STANDOFF_MM).tolist(), 'quaternion': quaternion_about(straight, roll_quaternion).tolist()}
        if _grazes_soft(scene, world, instrument, pose, straight):
            best = _above_cut(scene, geometry, world, instrument, inserted, hand, others, point, normal, outward, roll_quaternion, surface, tried)
            if best is not None:
                return best, tried, None
    axes = surface_axes(normal, outward, previous)
    bore_info = None
    if surface['kind'] == 'tissue' and not reference_paths.use_reference('bring-normal-first'):
        fitted = None if reference_paths.use_reference('bring-bore-centre') else _cut_bore(geometry, world, point, normal, outward)
        bore = _bore_axis(geometry, world, hand, point, normal, surface['label'])
        rule = 'previous bore axis'
        if fitted is not None:
            measured, offset = fitted
            bore_info = dict(offsetMm=offset, followed=False)
            # Avoid turning a shaft already parallel within the fit's angular resolution.
            if bore is None or bore @ measured < math.cos(math.radians(1.)):
                bore, rule = measured, 'opening axis'
            if bore @ normal > -max(FACING_MIN, math.cos(math.radians(OPEN_MAX_DEG))):
                bore = None
                bore_info['reason'] = 'not-facing'
        if bore is not None:
            tilt = math.degrees(math.acos(float(np.clip(-bore @ normal, -1., 1.))))
            axes = [(bore, tilt, rule)] + [a for a in axes if a[0] @ bore < 1. - 1e-12]
    for axis, tilt, rule in axes:
        if best is not None and TILT_COST_MM_PER_DEG * tilt >= best['costMm']:
            break
        # A rest-grid estimate after budget exhaustion cannot improve a
        # confirmed approach. When none was found the old search continues.
        if fallback is not None and native_way is not None and native_way.budget <= 0:
            break
        standoff = point - axis * STANDOFF_MM
        pose = {'position': standoff.tolist(), 'quaternion': quaternion_about(axis, roll_quaternion).tolist()}
        # Once a legal approach exists, reserve sweeps for ways that can
        # improve it. Otherwise a rough wall normal can use all 24 sweeps
        # on rungs grazing the same barrier before a clear way is tested.
        limit = tol if fallback is not None and TILT_COST_MM_PER_DEG * tilt >= fallback['costMm'] else ROUTE_PENETRATION_MM
        result = surface_clearance(scene, geometry, world, instrument, pose, axis, others, native=native_way, stiff_limit=limit)
        if blade and result['clear'] and _grazes_soft(scene, world, instrument, pose, axis):
            result.update(clear=False, blocker=surface['label'], blockerClass='soft', at=0.)
        tried.append({'site': point.tolist(), 'tiltDeg': tilt, 'rule': rule, **result})
        if not result['clear']:
            blockers[result['blocker']] = blockers.get(result['blocker'], 0) + 1
            continue
        back = 0.
        if rule in ('previous bore axis', 'opening axis') and result['maxStiffMm'] > tol:
            # A pointed rim can graze the tip at the usual stand-off. Check the entire
            # approach one section farther back before changing the shaft direction.
            farther = {**pose, 'position': (standoff - axis * BORE_SECTION_MM).tolist()}
            retry = surface_clearance(scene, geometry, world, instrument, farther, axis, others, native=native_way, stiff_limit=tol)
            tried.append({'site': point.tolist(), 'tiltDeg': tilt, 'rule': rule, 'boreBackMm': BORE_SECTION_MM, **retry})
            if retry['clear'] and retry['maxStiffMm'] <= tol:
                pose, result, back = farther, retry, BORE_SECTION_MM
        via_exterior, lift, gap = False, 0., result['minGapMm']
        if inserted:
            direct, lift, via_exterior = way_over(scene, world, instrument, hand, pose, others)
            tried[-1]['direct'] = direct
            if direct['clear']:
                gap = min(gap, direct['minGapMm']) if direct['minGapMm'] is not None and gap is not None else gap
        cost = TILT_COST_MM_PER_DEG * tilt + (EXTERIOR_COST_MM if via_exterior else 0.)
        candidate = {'site': point.tolist(), 'axis': axis.tolist(), 'tiltDeg': tilt, 'rule': rule, 'minGapMm': gap, 'viaExterior': via_exterior, 'liftMm': lift,
                     'costMm': cost, 'normal': normal.tolist(), 'surface': surface['label'], 'surfaceKind': surface['kind'],
                     'snappedMm': surface.get('snappedMm', 0.), 'wasInside': surface.get('wasInside', False)}
        if rule in ('previous bore axis', 'opening axis') and result['maxStiffMm'] <= tol:
            if bore_info:
                candidate['bore'] = dict(bore_info, followed=True)
            return {**candidate, 'boreBackMm': back}, tried, None
        if prefer_clear and result['maxStiffMm'] > tol:
            if fallback is None or cost < fallback['costMm']:
                fallback = candidate
        elif best is None or cost < best['costMm']:
            best = candidate
    if best is None:
        best = fallback
    # RESECTIONLAB_REFERENCE_PATHS=bring-soft-yield keeps the first version of this query: soft material blocks like any other, and a way through it is refused.
    # ``press=False`` (a tool change: the new tool never enters tissue) and the reference path ``bring-soft-yield`` (the first version) take strict ways only.
    if best is None and press and any(t.get('blockerClass') == 'soft' for t in tried) and not reference_paths.use_reference('bring-soft-yield'):
        best = _yielding_way(scene, geometry, world, instrument, inserted, hand, others, point, normal, outward, roll_quaternion, surface, tried)
    if best is not None:
        if bore_info:
            best['bore'] = bore_info
        return best, tried, None
    named = ', '.join(f'{name} ({count} of {len(tried)} ways)' for name, count in sorted(blockers.items(), key=lambda kv: -kv[1]) if name)
    if not tried:
        return None, tried, Refusal(f'no way toward {surface["label"]} faces it: every axis lies along its surface or through it', 'NO_FACING_WAY')
    reach = max(t['tiltDeg'] for t in tried)
    # What stops the tool as it comes straight in, and where, when a sweep on the tissue as it is now says so; then what is in the way of all of them.
    told, stopped_by = blocked_ways(geometry, tried, point, axes[0][0], roll_quaternion, native_way)
    short = told.get('straightStopMm', 0.)
    straight = f'straight in, {stopped_by} would stop it {"just" if short < .5 else f"{short:.0f} mm"} short of the stand-off; ' if stopped_by else ''
    note = 'the opening axis is unavailable. ' if bore_info else ''
    return None, tried, Refusal(f'{note}no clear approach for the {_words(instrument)} to {surface["label"]} within {reach:.0f} degrees of its surface normal; '
                                f'{straight}in the way: {named or "something"}', 'SURFACE_BLOCKED', told)


# A held advance is 5 mm/s. Look ahead through one working stroke, including the stand-off.
STROKE_MM = 20.
STROKE_TILTS = (5., 10., 15.)


# --- the stroke query behind the Sandbox's Space key (unit Q1) -------------------------------------------------------------------
#
# ``choose_stroke`` answers from a restored copy of the world, before the powered command is sent, so its time is the time from the key
# to the first effect. It computes the same numbers as ``choose_stroke_reference`` (``RESECTIONLAB_REFERENCE_PATHS=stroke-query-reference``): the
# reductions run over the very same float64 values, in the same row-independent form, on a subset that cannot change them. The subset
# keeps, of the retained samples in the capsule around the stroke, those that can lie in the path of some tried axis (a necessary
# condition with a margin), and every sample of a soft region's cell (whose displacement the world does not bound: ``maxDisplacementMm``
# reads 0 on a world whose tissue has moved 2.4 mm).

_SCENE_TABLES = {}   # id(scene) -> (weakref to the scene, its _CellTable): constants of the scene's grid
# A cell is dropped only when no sample of it can lie in the path of any axis; this much more than its reach and movement is allowed for rounding.
_CONE_MARGIN_MM = 1e-4


class _CellTable:
    """What the grid says about a cell that no edit or owner changes: the centre of its first sample and whether its class is the vessel's.
    Both come from the grid's own calls (the first time a cell is asked about) and are remembered for the life of the scene."""

    def __init__(self, grid):
        self.classes = tuple(grid.material_classes)
        self.origin = tuple(grid.sample_centre(0, 0))
        self.offsets = np.array([grid.sample_centre(0, i) for i in range(64)])
        self.delta = self.offsets - self.offsets[0]
        self.reach = float(np.linalg.norm(self.delta, axis=1).max())
        self.keys = np.empty(0, np.int64)
        self.centres = np.empty((0, 3))
        self.vessel = np.empty(0, bool)

    def matches(self, grid):
        return tuple(grid.material_classes) == self.classes and tuple(grid.sample_centre(0, 0)) == self.origin

    def lookup(self, grid, cells):
        """``(centre of sample 0, vessel class)`` of each cell: the values the reference reads cell by cell."""
        cells = np.asarray(cells)
        at = np.searchsorted(self.keys, cells)
        known = np.zeros(len(cells), bool)
        if len(self.keys):
            known = (at < len(self.keys)) & (self.keys[np.minimum(at, len(self.keys) - 1)] == cells)
        if not known.all():
            missing = np.unique(cells[~known])
            centres = np.array([grid.sample_centre(int(c), 0) for c in missing]).reshape(-1, 3)
            vessel = np.array([grid.material_classes[grid.material_class(int(c))] == 'vessel' for c in missing], dtype=bool)
            keys = np.concatenate([self.keys, missing])
            order = np.argsort(keys, kind='stable')
            self.keys, self.centres, self.vessel = keys[order], np.concatenate([self.centres, centres])[order], np.concatenate([self.vessel, vessel])[order]
            at = np.searchsorted(self.keys, cells)
        return self.centres[at], self.vessel[at]


def _cell_table(scene, grid):
    entry = _SCENE_TABLES.get(id(scene))
    if entry is not None and entry[0]() is scene and entry[1].matches(grid):
        return entry[1]
    table = _CellTable(grid)
    try:
        reference = weakref.ref(scene)
    except TypeError:
        return table
    for key in [k for k, (r, _) in _SCENE_TABLES.items() if r() is None]:
        del _SCENE_TABLES[key]
    _SCENE_TABLES[id(scene)] = (reference, table)
    return table


class _StrokeSamples:
    """The retained sub-samples in the capsule around the stroke (``_stroke_samples_reference``: in RAS mm relative to the tip, with the fragmentable
    flag and the vessel flag of each sample's cell), built axis by axis: ``reach(axis)`` adds the cells that have a sample in the path of
    ``axis`` (a cylinder of the tube's outer radius from ``-tol`` along it, allowing for the cell's reach and, for a soft cell, the largest
    nodal displacement of its region) and returns every sample built so far. A sample that is not in the path of the axis asked about
    never enters the reductions of that axis, so they are those of the whole set. The first axis usually answers, and builds a few
    hundred cells of the several thousand."""

    def __init__(self, scene, world, labels, tip, axis, radius, outer, tol):
        grid, soft = world.grid, world.soft
        regions = soft.regions if soft else ()
        pad = max((soft.report(r)['maxDisplacementMm'] for r in regions), default=0.)
        span = STROKE_MM + radius
        solid = dict(kind='capsule', a=tip.tolist(), b=(tip + axis * span).tolist(),
                     radius=radius + pad + span * math.sin(math.radians(max(STROKE_TILTS))))
        self.grid, self.soft, self.tip, self.outer, self.tol = grid, soft, tip, outer, tol
        cells, masks = grid.samples_inside(solid)
        self.table = table = _cell_table(scene, grid)
        ids = labels.ravel()[cells]
        centre0, self.vessel_cell = table.lookup(grid, cells)
        self.plans, soft_cells = [], np.zeros(len(cells), bool)
        for region in regions:
            info = soft.region_input(region)
            active = soft.active(region)
            if not len(active):
                continue
            size = info['cellsPerElement']
            shape = (np.array(scene.shape) + size - 1) // size
            gids = np.ravel_multi_index(np.array(np.unravel_index(cells, scene.shape)) // size, shape)
            selected = np.isin(ids, info['labels']) & np.isin(gids, active)
            self.plans.append((region, selected))
            soft_cells |= selected
        # A soft cell's samples move by the interpolation of its element's nodal displacements: at most the largest of them (a convex
        # combination, the bound ``Soft::cells_near`` uses). ``report()['maxDisplacementMm']`` is not it: it reads 0 on a restored world.
        slack = np.full(len(cells), table.reach)
        if self.plans:
            try:
                moved = sum(float(np.linalg.norm(np.asarray(soft.nodes(region)['u'], float).reshape(-1, 3), axis=1).max(initial=0.))
                            for region, _ in self.plans) + 1e-6
                slack = np.where(soft_cells, table.reach + moved, table.reach)
            except (AttributeError, KeyError, TypeError):
                slack = np.where(soft_cells, np.inf, table.reach)
        self.cells, self.masks, self.ids, self.centre0, self.slack = cells, masks, ids, centre0, slack
        self.relative = centre0 - tip
        self.squared = np.einsum('ij,ij->i', self.relative, self.relative)
        self.wide = (outer + slack + _CONE_MARGIN_MM) ** 2
        self.built = np.zeros(len(cells), bool)
        self.rates = {r['label']: r['properties'].get('fragmentationRelativeRate', 0.) for r in scene.label_table}
        self.points, self.fragments, self.vessel = np.empty((0, 3)), np.empty(0, bool), np.empty(0, bool)

    def reach(self, axis):
        along = self.relative @ axis
        need = ((along >= -self.tol - self.slack - _CONE_MARGIN_MM) & (self.squared - along * along <= self.wide)) & ~self.built
        if need.any():
            self._build(np.flatnonzero(need))
        return self.points, self.fragments, self.vessel

    def _build(self, chosen):
        grid = self.grid
        self.built[chosen] = True
        if hasattr(grid, 'owner'):   # a displaced flap's resting samples are not in the opening
            chosen = chosen[np.array([not grid.owner(int(self.cells[i])) for i in chosen], dtype=bool)]
        rows, subs = np.nonzero((self.masks[chosen][:, None] >> np.arange(64, dtype=np.uint64)) & 1)
        points = self.centre0[chosen][rows] + self.table.delta[subs]
        for region, selected in self.plans:
            moving = selected[chosen][rows]
            if moving.any():
                points[moving] = self.soft.deformed(region, points[moving])
        fragments = np.array([self.rates.get(i, 0.) > 0 for i in self.ids[chosen]], dtype=bool)
        self.points = np.concatenate([self.points, points - self.tip])
        self.fragments = np.concatenate([self.fragments, fragments[rows]])
        self.vessel = np.concatenate([self.vessel, self.vessel_cell[chosen][rows]])


class _StiffRows:
    """``anatomy_penetration > ROUTE_PENETRATION_MM`` for the capsule rows of the steps of one stroke, with the stiff samples gathered once per row
    for a capsule ``MARGIN_MM`` wider and reused by the next steps whose row still lies inside it (a row whose ends moved less than the margin,
    and whose radius did not grow, lies inside the wider capsule). The reference asks the grid once per row and step, and reads the centre of
    each retained sample one call at a time. The penetration is the same ``radius - distance of the sample's centre from the axis``; a sample
    that lies outside has none, so the largest over the gathered samples is the reference's. When it is within a micron of the limit, the
    reference's own function decides."""
    MARGIN_MM = 3.

    def __init__(self, scene, world):
        self.world = world
        self.grid = getattr(world, 'grid', None)
        self.names = None if self.grid is None else [c for c in STIFF_CLASSES if c in self.grid.material_classes]
        self.table = None if self.grid is None else _cell_table(scene, self.grid)
        self.held = {}

    def _gather(self, a, b, radius):
        grid = self.grid
        solid = {'kind': 'capsule', 'a': tuple(float(v) for v in a), 'b': tuple(float(v) for v in b), 'radius': radius + self.MARGIN_MM}
        cells, bits = grid.samples_inside(solid, self.names)
        if hasattr(grid, 'owner') and len(cells):
            free = np.array([not grid.owner(int(c)) for c in cells], dtype=bool)
            cells, bits = cells[free], bits[free]
        flap = moved_samples(self.world, a, b, solid['radius'])[0]
        if not len(cells):
            return flap
        centre0, _ = self.table.lookup(grid, cells)
        rows, subs = np.nonzero((np.asarray(bits)[:, None] >> np.arange(64, dtype=np.uint64)) & 1)
        return np.concatenate([centre0[rows] + self.table.delta[subs], flap])

    def exceeds(self, rows, tip):
        if self.grid is None:
            return False
        worst = 0.
        for k, row in enumerate(rows):
            radius = float(row[6])
            if radius <= 0. or float(np.linalg.norm(row[:3] - tip)) > DISTAL_MM:
                continue
            a, b = row[:3], row[3:6]
            held = self.held.get(k)
            if held is None or radius > held[2] or max(float(np.linalg.norm(a - held[0])), float(np.linalg.norm(b - held[1]))) > self.MARGIN_MM - 1e-3:
                held = self.held[k] = (a.copy(), b.copy(), radius, self._gather(a, b, radius))
            centres = held[3]
            if not len(centres):
                continue
            ab = b - a
            span = float(ab @ ab)
            closest = a if span < 1e-12 else a + np.clip((centres - a) @ ab / span, 0., 1.)[:, None] * ab
            worst = max(worst, float((radius - np.linalg.norm(centres - closest, axis=1)).max()))
        if abs(worst - ROUTE_PENETRATION_MM) <= 1e-6:
            return anatomy_penetration(self.world, rows, tip) > ROUTE_PENETRATION_MM
        return worst > ROUTE_PENETRATION_MM


def _stroke_limit(scene, world, hand, axis, quaternion, others, distance, stiff):
    """``_stroke_limit_reference``: the last clear depth and the limiting obstacle, with the stiff samples of the rows gathered once per few steps."""
    p = np.array(hand['position'])
    q = np.array(hand['quaternion'])
    angle = math.degrees(math.acos(np.clip(shaft_axis(q) @ axis, -1., 1.)))
    shape = scene.tool_shape(hand['instrument'])
    aperture = hand.get('jawOpeningMm', shape['defaultAperture'])
    tube = shape['flatTube']
    start = dict(position=p.tolist(), quaternion=q.tolist())
    turn = min(distance, angle * 5. / 30.)
    end = 0.
    turn_steps = np.linspace(0., turn, math.ceil(angle / .5) + 1)[1:]
    feed_steps = np.linspace(turn, distance, math.ceil((distance - turn) / .5) + 1)[1:]
    for depth in np.concatenate([turn_steps, feed_steps]):
        t = min(1., depth / turn) if turn else 1.
        pose = dict(position=(p + axis * depth).tolist(), quaternion=_unit(q + (quaternion - q) * t).tolist())
        rows = np.asarray(scene.swept_tool(hand['instrument'], start, pose, aperture, aperture)['capsules'])
        if 'start' in tube:
            mid = p + axis * ((end + depth) / 2.)
            direction = shaft_axis(_unit(np.asarray(start['quaternion']) + pose['quaternion']))
            length = tube['length']
            allowance = (depth - end) / 2. + (length * math.radians(.25) if depth <= turn else 0.)
            rows = np.vstack([rows, [*(mid - direction * length), *mid, tube['outerRadius'] + allowance]])
        for name, other in others:
            if rows_gap(rows, other) <= 0.:
                return end, f'the stroke is blocked by the {name}'
        if stiff.exceeds(rows, p):
            return end, 'the shaft meets bone, a vessel or a membrane'
        start, end = pose, float(depth)
    return end, None


def choose_stroke(scene, world, slot, labels, parameters, outward=None):
    """Plan the native ultrasonic stroke from the actual inserted tip. No world is ticked.
    Return the first reachable sample and available feed on the nearest clear axis, or a reason.
    The answer is ``choose_stroke_reference``'s, number for number (``RESECTIONLAB_REFERENCE_PATHS=stroke-query-reference`` runs that one)."""
    if reference_paths.use_reference('stroke-query-reference'):
        return choose_stroke_reference(scene, world, slot, labels, parameters, outward)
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
    tol = world.contact.parameters()['stiffToleranceMm'] if world.contact else .05
    tried = [(axis, tilt) for axis, tilt in approaches(-shaft, tilts=STROKE_TILTS)
             if not (tilt and outward is not None and -axis @ outward < math.cos(math.radians(max(TILTS_DEG))))]
    field = _StrokeSamples(scene, world, labels, tip, shaft, tube['outerRadius'] + mouth, tube['outerRadius'], tol)
    stiff = _StiffRows(scene, world)
    reason = None
    for axis, tilt in tried:
        points, acts, vessel = field.reach(axis)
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
        end, blocked = _stroke_limit(scene, world, hand, axis, q, others, limit, stiff)
        if end < first:
            reason = reason or blocked
            continue
        return dict(axis=axis.tolist(), quaternion=q.tolist(), start=tip.tolist(), firstMm=first,
                    travelMm=end, tiltDeg=tilt, limit=blocked), None
    return None, reason or 'no tissue the cutter can fragment is within reach'


def choose_stroke_native(runner, slot, parameters, outward=None, attempts=4, goal=None, feed=False, turn=None, posted=None):
    """``choose_stroke`` answered by the native world itself, on its tick thread at a tick boundary (``Runner.stroke_query``): no copy of the
    world is made. The candidate axes are made here, with NumPy, from the hand's pose in the newest frame; the world answers ``stale`` with
    its pose when the hand has moved since, and the axes are made again (``attempts`` times). Returns ``(answer, reason, report)`` with the answer
    of ``choose_stroke`` and a report of the call, or ``None`` when the world cannot answer (no entry point, an answer within a nanometre of a
    decision, or a hand that keeps moving): the caller then restores a copy and asks ``choose_stroke``. With ``goal`` the world also starts a
    clear stroke at that boundary; ``posted`` is called with the goal's native sequence, inside ``turn`` (a lock), which is held for one
    boundary at a time and never while axes are made. The report then has the stroke's ``end`` and ``heldMs``, the longest hold."""
    if not hasattr(runner, 'stroke_query'):
        return None
    amplitude, aspiration = parameters.get('amplitude'), parameters.get('aspiration')
    frame = runner.frame()
    if frame is None:
        return None
    hand = next(h for h in frame['hands'] if h['slot'] == slot)
    instrument, position, quaternion, held = hand['instrument'], list(hand['position']), list(hand['quaternion']), 0.
    for attempt in range(attempts):
        shaft = shaft_axis(quaternion)
        tried = [(axis, tilt) for axis, tilt in approaches(-shaft, tilts=STROKE_TILTS)
                 if not (tilt and outward is not None and -axis @ outward < math.cos(math.radians(max(TILTS_DEG))))]
        quaternions = [quaternion_about(axis, quaternion) for axis, _ in tried]
        request = (slot, instrument, position, quaternion, shaft.tolist(),
                   None if amplitude is None else float(amplitude), None if aspiration is None else float(aspiration),
                   np.array([axis for axis, _ in tried]), np.array(quaternions), np.array([float(tilt) for _, tilt in tried]),
                   *(() if goal is None else (goal, feed)))
        with turn or contextlib.nullcontext():
            began = time.perf_counter()
            answer = runner.stroke_query(*request)
            if 'inputSeq' in answer:
                posted(answer['inputSeq'])
            held = max(held, (time.perf_counter() - began) * 1e3)
        report = {'nativeMs': round(answer['ms'], 2), 'attempts': attempt + 1, 'cells': answer['cells'], 'builtCells': answer['builtCells'],
                  'gathers': answer['gathers'], 'steps': answer['steps'], 'axesTried': answer['axesTried'], 'phaseMs': [round(v, 2) for v in answer['phaseMs']],
                  **({} if goal is None else {'heldMs': round(held, 2)}), **({'end': list(answer['end'])} if 'inputSeq' in answer else {})}
        if answer['status'] == 'stale':
            instrument, position, quaternion = answer['instrument'], list(answer['position']), list(answer['quaternion'])
            continue
        if answer['status'] == 'ambiguous':
            return None
        if answer['status'] == 'refused':
            return None, answer['reason'], report
        k = answer['chosen']
        return dict(axis=tried[k][0].tolist(), quaternion=quaternions[k].tolist(), start=list(answer['position']), firstMm=answer['firstMm'],
                    travelMm=answer['travelMm'], tiltDeg=tried[k][1], limit=answer['limit']), None, report
    return None


def _stroke_samples_reference(scene, world, labels, tip, axis, radius):
    """The original (``RESECTIONLAB_REFERENCE_PATHS=stroke-query-reference``) of ``_stroke_samples``. Retained sub-samples in the cone, in RAS mm. As in Cutting::gather, exclude detached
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


def _stroke_limit_reference(scene, world, hand, axis, quaternion, others, distance):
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


def choose_stroke_reference(scene, world, slot, labels, parameters, outward=None):
    """The original implementation (``RESECTIONLAB_REFERENCE_PATHS=stroke-query-reference``). Plan the native ultrasonic stroke from the actual inserted tip. No world is ticked.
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
    points, acts, vessel = _stroke_samples_reference(scene, world, labels, tip, shaft, tube['outerRadius'] + mouth)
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
        end, blocked = _stroke_limit_reference(scene, world, hand, axis, q, others, limit)
        if end < first:
            reason = reason or blocked
            continue
        return dict(axis=axis.tolist(), quaternion=q.tolist(), start=tip.tolist(), firstMm=first,
                    travelMm=end, tiltDeg=tilt, limit=blocked), None
    return None, reason or 'no tissue the cutter can fragment is within reach'
