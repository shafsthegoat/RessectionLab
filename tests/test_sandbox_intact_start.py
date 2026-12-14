"""Sandbox from an intact head: the PTNT_9458 corridor-1 intact start (optional local data, skipped when absent).

The start (``scripts/rehearse_host_glioma.py intact-start``) is the prepared start's scene and plan with scalp, bone
and dura attached and nothing opened: ``integrated_rehearsal.stage == 'intact_opening_planned'``, 0 opening actions,
the opening authored by rule and recorded as planned, not performed.

1. Admission: the bridge resumes it as it resumes the prepared start (``resumeSavedState`` with ``retainBaseline``),
   the persistent episode idles 120 simulated seconds with no refusal, pauses, and ``resetPractice`` returns the
   start's id; the same idle gives the same ids again.
2. The opening with free hands on a start that declares ``exposureGateRevision: 1`` and the patch: ``FreeHands`` sends
   EpisodeLoop goals only (exchange, place, move with or without apply, apply, grasp, release, withdraw), the commands
   the desktop sends, at places the tester chooses or along the published ``openingPlan`` targets used as guides. Each step is pinned in ``STEPS`` as EFFECT (state family and counter) or as the exact refusal
   with its cause. ``SANDBOX_INTACT_OUT`` names a file for the step record (wall and simulated seconds per step).
"""
import json
import math
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_episode_loop import EpisodeLoop

ROOT = Path(__file__).resolve().parents[1]
INTACT = Path(os.environ.get('RESECTIONLAB_SANDBOX_INTACT_START', ROOT / 'testcases/outputs/sandbox-20261213/world/'
                             'ptnt9458-intact/intact-start.ressectionlab'))
needs_intact = pytest.mark.skipif(not INTACT.exists(), reason='intact Sandbox start absent (optional local data)')
STAGE, LABEL = 'intact_opening_planned', 'Intact head · opening planned, not performed · 0 opening actions'
_CACHE = {}


def request(session, operation, **args):
    return session.execute(operation, args, _Request('intact'), lambda *a, **k: None)


def _scripts():
    if str(ROOT / 'scripts') not in sys.path:
        sys.path.append(str(ROOT / 'scripts'))


def _resume(session):
    identity = request(session, 'loadCase', path=str(INTACT))['caseHash']
    reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                    practiceHistory='selected', retainBaseline=True)
    return identity, reply


# --- 1. admission, idle, pause, reset --------------------------------------------------------------------------------
@needs_intact
def test_the_intact_start_is_marked_resumes_idles_pauses_and_resets_to_the_same_ids(tmp_path):
    from test_surgical_episode_pause_reset import Writer, reset
    receipt = json.loads((INTACT.parent / 'prepared-start.json').read_text())
    assert receipt['stage'] == STAGE and receipt['label'] == LABEL and receipt['openingActions'] == 0
    assert receipt['openingPlan']['performed'] is False and receipt['openingPlan']['provenance'] == 'assumed-research'
    declared = receipt['effectiveDeclarations']
    assert declared['stepping'] == {'steppingRevision': 3, 'worldClockHz': 40}
    assert declared['procedurePolicy'] is None and declared['closureReadiness'] is None
    assert receipt['hands']['right']['instrument'] == 'scalpel'
    assert not any(receipt['hands'][side]['inserted'] or receipt['hands'][side]['active'] for side in ('left', 'right'))
    assert set(receipt['bodies']) == {'scalp', 'bone', 'dura'}
    assert receipt['startFile'] == INTACT.name and receipt['patientId'] == 'EDEN2020-PTNT_9458'
    plan = receipt['openingPlan']
    assert plan['targetsSchema'] == 'resectionlab.opening-targets.v1'
    line = plan['incisionLine']
    assert len(line['pointsRasMm']) == len(line['tipDepthMm']) == len(line['thicknessMm']) > 100
    assert line['corridorHalfWidthMm'] == .5 and line['depthRangeMm'][1] >= max(line['tipDepthMm'])
    assert len(plan['burrPorts']) == 1 and plan['burrPorts'][0]['radiusMm'] > plan['burrPorts'][0]['burrRadiusMm']
    assert len(plan['kerfCourse']['guardedPathRasMm']) > 100 and plan['duralSeam']['pointsRasMm']
    assert plan['flapGrip']['stayTool'] == plan['duraGrip']['stayTool'] == 'raney_clip_applier'
    assert plan['boneGrip']['parkToleranceMm'] == 1.2
    assert all(body['status'] == 'attached' and not body['cutCount'] for body in receipt['bodies'].values())

    session = BridgeSession(tmp_path)
    try:
        identity, reply = _resume(session)
        metadata = session.cases[identity].case.metadata['integrated_rehearsal']
        assert metadata['stage'] == STAGE and metadata['label'] == LABEL
        assert set(plan) <= set(metadata['openingPlan'])
        exposure = session.surgical_sessions[identity][1].scene.properties['operativeExposureV1']
        assert exposure['accessFootprintRevision'] == 1 and exposure['accessDepthFootprintMm'] == 26.
        base = reply['view']['stateId']
        assert base == receipt['stateId']

        def run(script):
            writer = Writer(session, identity, reply_now['reply'], script=script, episode=f'intact-{len(runs)}',
                            tail=1, binary=False).start()
            writer.thread.join(1800)
            assert not writer.thread.is_alive() and 'error' not in writer.out, writer.out.get('error')
            runs.append(writer)
            return writer, writer.out['summary']

        runs, reply_now = [], {'reply': reply}
        idle = 120 * 40
        started = time.perf_counter()
        script = [('wait', idle), ('pause',), ('wait', 4)]
        clock = session.surgical_sessions[identity][1].state['elapsedSeconds']
        first, summary = run(script)
        wall = time.perf_counter() - started
        assert session.surgical_sessions[identity][1].state['elapsedSeconds'] - clock >= 120.
        refusals = [e for e in first.events() if e.get('status') == 'rejected' or e['kind'] in ('refused', 'error')]
        assert not refusals, refusals[:3]
        after = reset(session, identity, reply['branchId'])
        assert after['view']['stateId'] == base
        reply_now['reply'] = after
        again, _ = run(script)
        assert len(first.commit_ids()) > 60 and again.commit_ids() == first.commit_ids()
        _CACHE['admission'] = {'idleSimSeconds': 120., 'idleWallSeconds': round(wall, 1), 'stateId': base,
                               'commits': len(first.commit_ids())}
    finally:
        session.close()


# --- 2. the opening with free hands ----------------------------------------------------------------------------------
class GoalRefused(ValueError):
    pass


def _unit(v):
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def _orient(axis, flat):
    """The pose quaternion whose shaft (+z, toward the tip) is ``axis`` and whose flat (+x) is ``flat``."""
    from scipy.spatial.transform import Rotation
    z = _unit(axis)
    x = _unit(np.asarray(flat, dtype=float) - (np.asarray(flat, dtype=float) @ z) * z)
    return Rotation.from_matrix(np.column_stack([x, np.cross(z, x), z])).as_quat().tolist()


class FreeHands:
    """Both hands of a user, as EpisodeLoop goals only, aimed from the start's published ``openingPlan`` (RAS).

    Every motion is one a hand can make from the published targets: bring an instrument to a stand-off above a target
    along its axis, advance to depth, move along a polyline with apply held at hand speed, grasp at contact, release,
    withdraw. Nothing reads the engine's authored cells; what the hand sees of progress is the view (cut seam edges,
    body status, removed cells).
    """

    def __init__(self, engine, plan):
        self.engine, self.plan = engine, plan
        self.loop = EpisodeLoop(engine)
        self.events = []
        self.log = []
        # Where each hand rests between steps: its parked pose in the start.
        self.parked = {side: {'position': list(engine.state['slots'][side]['position']),
                              'quaternion': list(engine.state['slots'][side]['quaternion'])} for side in ('left', 'right')}
        engine.__dict__.pop('tick_uncommitted', None)
        tick = engine.tick_uncommitted

        def observed(action, **options):
            result = tick(action, **options)
            self.events.extend(result.get('events', ()))
            return result
        engine.tick_uncommitted = observed

    # One goal, run until it ends: (status, reason).
    def goal(self, goal, ticks=12000):
        slot = goal['slot']
        ended, between = len(self.loop.ended), len(self.loop.between)
        self.loop.set_goal(goal)
        if goal['kind'] in ('exchange', 'extract'):
            row = self.loop.between[between] if len(self.loop.between) > between else None
            outcome = row['outcome'] if row else {'status': 'rejected', 'reason': 'EXCHANGE_NOT_RUN'}
            return ('done' if outcome['status'] != 'rejected' else 'refused'), outcome.get('reason')
        self.loop.run(until=lambda: slot not in self.loop.goals and slot not in self.loop.queued, ticks=ticks)
        if slot in self.loop.goals or slot in self.loop.queued:
            self.loop.cancel_goal(slot, reason='GOAL_TICK_BUDGET')
            return 'refused', 'GOAL_TICK_BUDGET'
        mine = [g for g in self.loop.ended[ended:] if g.goal['slot'] == slot]
        result = (mine[-1].status, mine[-1].reason) if mine else ('done', None)
        self.log.append((goal['kind'], slot, result[0], result[1], mine[-1].ticks if mine else None))
        return result

    def must(self, goal, label, allowed=('done',)):
        status, reason = self.goal(goal)
        if status not in allowed:
            raise GoalRefused(f'{label}: {reason or status}')
        return status, reason

    def slot(self, side):
        return self.engine.state['slots'][side]

    def pose(self, side):
        return np.asarray(self.slot(side)['position'], dtype=float), list(self.slot(side)['quaternion'])

    def exchange(self, side, tool):
        if self.slot(side)['instrument'] != tool:
            self.must({'kind': 'exchange', 'slot': side, 'instrument': tool}, f'select {tool}')

    def bring(self, side, tool, point, axis, flat, *, parameters=None, standoff=4., exterior=30.):
        """Select, place on the approach line ``exterior`` mm behind the stand-off, move to the stand-off."""
        self.exchange(side, tool)
        q = _orient(axis, flat)
        stand = np.asarray(point, dtype=float) - _unit(axis) * standoff
        # A target on the low side of the head lies below the entry: start far enough out along the same line that
        # the whole instrument is placed above the exterior plane (as a hand comes in from outside the field).
        exterior_plane = self.engine.scene.properties['operativeExposureV1']['exterior']
        below = (np.asarray(exterior_plane['pointRasMm']) - stand) @ np.asarray(exterior_plane['normalRas'])
        exterior = max(exterior, 30. + below)
        self.must({'kind': 'place', 'slot': side, 'pose': {'position': (stand - _unit(axis) * exterior).tolist(),
                                                           'quaternion': q},
                   **({'parameters': dict(parameters)} if parameters else {})}, f'place {tool}')
        self.must({'kind': 'move', 'slot': side, 'pose': {'position': stand.tolist(), 'quaternion': q},
                   'speedMmPerSecond': 10.}, f'bring {tool} to the stand-off')
        return q

    def move(self, side, point, q, *, apply=False, speed=5., turn=60., parameters=None):
        return self.goal({'kind': 'move', 'slot': side, 'pose': {'position': np.asarray(point, float).tolist(),
                                                                 'quaternion': list(q)},
                          'apply': apply, 'speedMmPerSecond': speed, 'angularDegPerSecond': turn,
                          **({'parameters': dict(parameters)} if parameters else {})})

    def shaft(self, side):
        from scipy.spatial.transform import Rotation
        return _unit(Rotation.from_quat(self.slot(side)['quaternion']).apply([0., 0., 1.]))

    def lift_out(self, side, mm, *, apply=True):
        """Back out along the shaft by ``mm`` (a cutting instrument keeps cutting on its way out of its own track)."""
        p, q = self.pose(side)
        return self.move(side, p - self.shaft(side) * mm, q, apply=apply, speed=5.)

    def withdraw(self, side, label='withdraw'):
        if self.slot(side)['active']:
            self.must({'kind': 'deactivate', 'slot': side}, label + ': deactivate')
        if self.slot(side)['inserted']:
            self.must({'kind': 'withdraw', 'slot': side}, label)
        self.goal({'kind': 'place', 'slot': side, 'pose': dict(self.parked[side])})   # back to its parked place

    def body(self, name):
        return self.engine.state['operativeExposureV1']['bodies'][name]


def _tangents(points, axis, reach=3):
    points, n = np.asarray(points, dtype=float), _unit(axis)
    last = len(points) - 1
    ahead = points[np.minimum(np.arange(len(points)) + reach, last)] - points[np.maximum(np.arange(len(points)) - reach, 0)]
    ahead -= np.outer(ahead @ n, n)
    return ahead / np.linalg.norm(ahead, axis=1)[:, None]


def scalpel_incision(hands):
    """One stroke along the published incision line with apply held, the flat along the line. Between vertices the
    blade travels (and turns) 0.3 mm shallower than the shallower vertex depth; at each vertex it dips straight down
    to that vertex's published tip depth and rises again without turning (a turning blade sweeps 84 sin(angle / 4) mm
    round its point per tick). A blade that meets something backs 1 mm out along its own track and goes on. Then any
    stretch the view still shows attached is plunged vertex by vertex. The blade comes out with apply held."""
    line = hands.plan['incisionLine']
    points, depth, axis = np.asarray(line['pointsRasMm']), np.asarray(line['tipDepthMm']), _unit(line['axisRas'])
    tangents = _tangents(points, axis)
    stops = 0

    def stroke(point, q, speed=5., turn=8.):
        nonlocal stops
        status, _ = hands.move('right', point, q, apply=True, speed=speed, turn=turn)
        if status == 'partial':
            stops += 1
            here, now = hands.pose('right')
            hands.move('right', here - hands.shaft('right') * 1., now, apply=True, speed=speed)
            hands.move('right', point - axis * 1., q, apply=True, speed=speed, turn=turn)

    q = hands.bring('right', 'scalpel', points[0], axis, tangents[0])
    stroke(points[0] + axis * depth[0], q, 3.)
    for k in range(len(points) - 1):
        travel = min(depth[k], depth[k + 1]) - .3
        stroke(points[k] + axis * travel, q)
        q = _orient(axis, tangents[k + 1])
        stroke(points[k + 1] + axis * travel, q)
        stroke(points[k + 1] + axis * depth[k + 1], q)
    hands.lift_out('right', depth[-1] + 4.)
    hands.withdraw('right', 'withdraw the scalpel')
    passes = 0
    for _ in range(2):
        source = hands.engine.scene.properties['operativeExposureV1']['bodies']['scalp']['seamEdges']
        cut = set(hands.body('scalp')['cut'])   # the view draws the cut stretch of the line
        if len(cut) == len(source):
            break
        passes += 1
        uncut = hands.engine.scene.points(np.asarray([source[i] for i in range(len(source)) if i not in cut]).ravel())
        uncut = uncut.reshape(-1, 2, 3).mean(axis=1)
        lateral = points - np.outer(points @ axis, axis)
        marks = sorted({int(np.argmin(np.linalg.norm(lateral - (u - (u @ axis) * axis), axis=1))) for u in uncut})
        for k in marks:
            # Where the line turns a corner the flat can lie along the bridge left there: angle it across (45 deg).
            flat = np.cos(math.pi / 4) * tangents[k] + np.sin(math.pi / 4) * np.cross(axis, tangents[k])
            q = hands.bring('right', 'scalpel', points[k], axis, flat)
            stroke(points[k] + axis * depth[k], q, 3.)
            hands.lift_out('right', depth[k] + 4.)
            hands.withdraw('right', 'withdraw the scalpel')
    return {'stops': stops, 'secondPasses': passes, 'cut': len(hands.body('scalp')['cut']),
            'status': hands.body('scalp')['status']}


def _hinge_turn(grip):
    """The rotation about the hinge axis that carries the grip along its published path (sign from the path)."""
    from scipy.spatial.transform import Rotation
    axis, origin = _unit(grip['hingeAxisRas']), np.asarray(grip['hingeOriginRasMm'])
    a, b = np.asarray(grip['pathRasMm'][0]) - origin, np.asarray(grip['pathRasMm'][1]) - origin
    sign = 1. if np.cross(a, b) @ axis > 0 else -1.
    return lambda deg: Rotation.from_rotvec(axis * sign * math.radians(deg))


def reflect_sheet(hands, name, grip_key, *, cap_deg=70.):
    """Grasp the sheet at its published grip, carry the grip along its published path to the reflected angle, release
    it there and withdraw."""
    from scipy.spatial.transform import Rotation
    grip = hands.plan[grip_key]
    down = -_unit(grip['outwardRas'])
    point = np.asarray(grip['pointRasMm'])
    q = hands.bring('right', 'membrane_forceps', point, down, grip['hingeAxisRas'],
                    parameters={'jawOpeningMm': 0., 'forceN': 1.2})
    status, reason = hands.goal({'kind': 'grasp', 'slot': 'right', 'pose': {'position': point.tolist(),
                                                                            'quaternion': q}})
    if hands.body(name)['heldBy'] != 'right':
        raise GoalRefused(f'grasp {name}: {reason or status}')
    offset = hands.pose('right')[0] - point
    turn = _hinge_turn(grip)
    for deg, target in zip(grip['pathDeg'][1:], grip['pathRasMm'][1:]):
        turned = (turn(min(deg, cap_deg)) * Rotation.from_quat(q)).as_quat().tolist()
        # The held grip is the hand less its offset at the grasp (the law's gripOffsetMm, not turned).
        status, reason = hands.move('right', np.asarray(target) + offset, turned, speed=10.)
        if status != 'done':
            raise GoalRefused(f'reflect {name} to {deg:g} degrees: {reason or status}')
    # exposureGateRevision 1: turned past upright the sheet rests where it is put (no stay).
    hands.must({'kind': 'release', 'slot': 'right'}, f'release the reflected {name}')
    hands.lift_out('right', 4., apply=False)
    hands.withdraw('right', 'withdraw the forceps')
    return {'angleDeg': round(math.degrees(hands.body(name)['angleRad']), 1), 'status': hands.body(name)['status']}


def _perpendicular(axis):
    a = _unit(axis)
    return _unit(np.cross(a, [1., 0., 0.] if abs(a[0]) < .9 else [0., 1., 0.]))


# The stops of a running bone cutter in stock: hold it running there and go on. Any other stop ends the advance.
CUTTING_IN_PROGRESS = ('BONE_CUTTING_IN_PROGRESS', 'OPERATIVE_KERF_FEED_REQUIRES_CUTTING_DWELL')


def _advance_cutting(hands, side, target, q, *, speed, dwell=.5, attempts=400):
    """Advance with apply held toward ``target``; where the cutter stops in stock, hold it running there, go on."""
    for _ in range(attempts):
        status, reason = hands.move(side, target, q, apply=True, speed=speed)
        if status == 'done':
            return 'done', None
        if status != 'partial' or (reason or '').partition(':')[0] not in CUTTING_IN_PROGRESS:
            return status, reason
        stuck = hands.goal({'kind': 'apply', 'slot': side, 'seconds': dwell})
        if stuck[0] == 'refused':
            return stuck
    return 'partial', 'NO_PROGRESS'


BURR = {'rpm': 60000., 'forceN': 7., 'duty': .8}
ROUTER = {'rpm': 80000., 'forceN': 20., 'duty': 1.}


def burr_hole(hands, at=None):
    """The cranial drill on the published port's axis, from just above the outer table to the port's depth; ``at``
    (centre, depth) drills there instead."""
    port = hands.plan['burrPorts'][0]
    centre, axis = np.asarray(port['centerRasMm']), _unit(port['axisRas'])
    depth = port['depthMm']
    if at is not None:
        centre, depth = np.asarray(at[0]), float(at[1])
    end = centre + axis * (depth + .5 - port['burrRadiusMm'])
    q = hands.bring('right', 'cranial_drill', centre - axis * 1.3, axis, _perpendicular(axis), parameters=BURR)
    hands.must({'kind': 'activate', 'slot': 'right', 'parameters': BURR}, 'start the drill')
    status, reason = _advance_cutting(hands, 'right', end, q, speed=.5)
    hands.must({'kind': 'deactivate', 'slot': 'right'}, 'stop the drill')
    hands.lift_out('right', depth + 6., apply=False)
    hands.withdraw('right', 'withdraw the drill')
    if status != 'done':
        raise GoalRefused(f'burr hole: {reason or status}')
    return {'removedCells': len(hands.engine.state['removed'])}


def _chosen_hole(hands):
    """The tester's own burr hole: on the kerf ring opposite the published port (its outer face and bone depth)."""
    course = hands.plan['kerfCourse']
    k = len(course['pointsRasMm']) // 2
    return np.asarray(course['pointsRasMm'][k]), course['depthMm'][k]


def kerf(hands, start=None):
    """The guarded craniotome down the burr hole to the published guarded course's first point, then along it; with
    ``start`` the hand enters at the course point nearest it and goes round from there."""
    course = hands.plan['kerfCourse']
    path, axis = np.asarray(course['guardedPathRasMm']), _unit(course['axisRas'])
    if start is not None:
        lateral = path - np.outer(path @ axis, axis)
        first = int(np.argmin(np.linalg.norm(lateral - (start - (start @ axis) * axis), axis=1)))
        path = np.concatenate([path[first:], path[:first]])
    back = lambda k: path[max(k - 1, 0)] - path[min(k + 1, len(path) - 1)]   # the foot trails: +x against travel
    # Into the hole on its own axis, to the course's depth, then across onto the course.
    seat = path[0] if start is None else start - (start @ axis) * axis + (path[0] @ axis) * axis
    q = hands.bring('right', 'craniotome', seat, axis, back(0), parameters=ROUTER, standoff=20.)
    hands.must({'kind': 'activate', 'slot': 'right', 'parameters': ROUTER}, 'start the craniotome')
    status, reason = _advance_cutting(hands, 'right', seat, q, speed=1.)
    if status == 'done' and start is not None:
        status, reason = _advance_cutting(hands, 'right', path[0], q, speed=.3, dwell=1.5, attempts=40)
    if status != 'done':
        raise GoalRefused(f'seat the guarded cutter: {reason or status}')
    stalls = 0
    for k in range(1, len(path), 4):
        q = _orient(axis, back(k))
        status, reason = _advance_cutting(hands, 'right', path[k], q, speed=.3, dwell=1.5, attempts=40)
        if status != 'done':
            stalls += 1
            if stalls > 8:
                raise GoalRefused(f'kerf at {k} of {len(path)}: {reason or status}')
    status, reason = _advance_cutting(hands, 'right', path[-1], q, speed=.3, dwell=1.5, attempts=40)
    hands.must({'kind': 'deactivate', 'slot': 'right'}, 'stop the craniotome')
    hands.lift_out('right', 20., apply=False)
    hands.withdraw('right', 'withdraw the craniotome')
    return {'bone': hands.body('bone')['status'], 'stalls': stalls}


def park_bone(hands):
    """The bone flap holder closes on the published grip, lifts, carries the flap by park - rest and releases."""
    grip = hands.plan['boneGrip']
    out, point = _unit(grip['outwardRas']), np.asarray(grip['pointRasMm'])
    params = {'jawOpeningMm': 0., 'forceN': 1.5}
    side = 'left'
    q = hands.bring(side, 'bone_flap_holder', point, -out, _perpendicular(out), parameters=params)
    for push in (0., .0625, .125, .25, .375, .5):
        hands.move(side, point - out * push, q, apply=True, speed=1.)
        hands.goal({'kind': 'grasp', 'slot': side})
        if hands.body('bone')['heldBy'] == side:
            break
    else:
        raise GoalRefused('bone flap holder: no purchase at the published grip')
    here = hands.pose(side)[0]
    shift = np.asarray(grip['parkCenterRasMm']) - np.asarray(grip['restCenterRasMm'])
    lift = max(0., shift @ out) + 10.
    for target, speed in ((here + out * lift, 5.), (here + shift + out * (lift - shift @ out), 10.),
                          (here + shift, 2.)):
        status, reason = hands.move(side, target, q, speed=speed)
        if status != 'done':
            raise GoalRefused(f'carry the bone flap: {reason or status}')
    hands.must({'kind': 'release', 'slot': side}, 'release the parked bone flap')
    hands.lift_out(side, 6., apply=False)
    hands.withdraw(side, 'withdraw the bone flap holder')
    return {'bone': hands.body('bone')['status']}


def dural_opening(hands):
    """Closed dural scissors along the published dural seam, dipping to each vertex's deepest dura."""
    line = hands.plan['duralSeam']
    points, axis = np.asarray(line['pointsRasMm']), _unit(line['axisRas'])
    depth = np.asarray(line['thicknessMm']) - .5
    tangents = _tangents(points, axis)
    closed = {'jawOpeningMm': 0.}
    q = hands.bring('right', 'dural_scissors', points[0], axis, tangents[0], parameters=closed)
    stops = 0
    for k in range(len(points)):
        if k:
            q = _orient(axis, tangents[k])
            status, _ = hands.move('right', points[k] + axis * .2, q, apply=True, speed=3., turn=20.)
        status, _ = hands.move('right', points[k] + axis * depth[k], q, apply=True, speed=2.)
        stops += status == 'partial'
        hands.move('right', points[k] + axis * .2, q, apply=True, speed=2.)
    hands.lift_out('right', 6., apply=False)
    hands.withdraw('right', 'withdraw the dural scissors')
    for _ in range(2):
        source = hands.engine.scene.properties['operativeExposureV1']['bodies']['dura']['seamEdges']
        cut = set(hands.body('dura')['cut'])
        if len(cut) == len(source):
            break
        uncut = hands.engine.scene.points(np.asarray([source[i] for i in range(len(source)) if i not in cut]).ravel())
        uncut = uncut.reshape(-1, 2, 3).mean(axis=1)
        lateral = points - np.outer(points @ axis, axis)
        for k in sorted({int(np.argmin(np.linalg.norm(lateral - (u - (u @ axis) * axis), axis=1))) for u in uncut}):
            flat = np.cos(math.pi / 4) * tangents[k] + np.sin(math.pi / 4) * np.cross(axis, tangents[k])
            q = hands.bring('right', 'dural_scissors', points[k], axis, flat, parameters=closed)
            hands.move('right', points[k] + axis * depth[k], q, apply=True, speed=2.)
            hands.lift_out('right', 6., apply=False)
            hands.withdraw('right', 'withdraw the dural scissors')
    return {'stops': stops, 'cut': len(hands.body('dura')['cut']), 'dura': hands.body('dura')['status']}


def cusa_cut(hands):
    """The CUSA brought down the outward axis onto the declared patch centre, switched on, a stroke into cortex."""
    patch = getattr(hands, 'patch', None)
    if patch is None:   # not declared: the patch centre by the same rule
        _scripts()
        from integrated_rehearsal import patch_centre
        landmarks = json.loads((INTACT.parent / 'landmarks.json').read_text())
        patch = {'centre': patch_centre(hands.engine, landmarks)[0]}
    centre = np.asarray(patch['centre'])
    out = -_unit(hands.plan['incisionLine']['axisRas'])
    before = len(hands.engine.state['removed'])
    off = {'amplitude': 0., 'aspiration': 0.}
    q = hands.bring('right', 'cusa', centre + out * 1., -out, _perpendicular(out), parameters=off, standoff=10.)
    hands.move('right', centre + out * 1., q, speed=2.)
    on = {'amplitude': 1., 'aspiration': .5}
    hands.must({'kind': 'activate', 'slot': 'right', 'parameters': on}, 'switch the CUSA on')
    status, reason = hands.move('right', centre - out * 1.5, q, apply=True, speed=.5, parameters=on)
    hands.withdraw('right', 'withdraw the CUSA')
    names = {region['id']: region['name'] for region in hands.engine.scene.regions}
    removed = Counter(names[int(hands.engine.scene.labels.flat[cell])] for cell in hands.engine.state['removed'][before:])
    cortex = {k: v for k, v in removed.items() if k not in COVERING_LAYERS}
    if not cortex:
        raise GoalRefused(f'CUSA: no cortex reached ({reason or status}); removed {dict(removed)}')
    return {'removedCells': dict(cortex), 'stroke': status}


# The layers over the cortex (scalp, its galea, skull, dura): what the CUSA removes there is not a cortical cut.
COVERING_LAYERS = ('Scalp skin', 'Subcutaneous tissue and galea', 'Skull cortical bone', 'Diploe', 'Dura (assumed)')


def _family(engine):
    """The state families the opening steps change: exposure bodies and objects, removed cells, cuts."""
    view = engine.view(include_history=False, _omit_fields=('displayFieldPoolsV1',))
    bodies = {name: {k: body.get(k) for k in ('status', 'cutCount', 'heldBy')} | {'angle': round(body['angleRad'], 3)}
              for name, body in view['operativeExposureV1']['bodies'].items()}
    objects = Counter(f"{o['kind']}:{o['status']}" for o in view['operativeExposureV1'].get('objects', ()))
    names = {region['id']: region['name'] for region in engine.scene.regions}
    removed = Counter(names.get(int(label), 'empty') for label in engine.scene.labels.ravel()[engine.state['removed']])
    return {'bodies': bodies, 'objects': dict(objects), 'removed': dict(removed),
            'cutEdges': len(engine.state.get('cutEdges') or ()),
            'declared': sorted(k for k in ('tissueMechanicsV4', 'embeddedVesselsV1', 'membranesV1') if k in engine.state)}


def _settle(hands):
    """After a step that stopped: release what is held (a sheet within 2 degrees of its bed is seated), switch off,
    come out along the shaft and withdraw both hands."""
    for side in ('right', 'left'):
        slot = hands.slot(side)
        if slot['active']:
            hands.goal({'kind': 'deactivate', 'slot': side})
        if side in hands.engine.state['holds'] or any(b['heldBy'] == side for b in
                                                      hands.engine.state['operativeExposureV1']['bodies'].values()):
            hands.goal({'kind': 'release', 'slot': side})
        if hands.slot(side)['inserted']:
            hands.lift_out(side, 8., apply=False)
            hands.goal({'kind': 'withdraw', 'slot': side})
        hands.goal({'kind': 'place', 'slot': side, 'pose': dict(hands.parked[side])})


def _surface(engine, lateral_point, axis):
    """The outer skin point in the column through ``lateral_point`` along ``axis`` (what the hand sees and picks)."""
    names = {region['id']: region['name'] for region in engine.scene.regions}
    for d in np.arange(-60., 60., .5):
        p = np.asarray(lateral_point) + axis * d
        ijk = np.rint(engine.scene.inverse[:3, :3] @ p + engine.scene.inverse[:3, 3]).astype(int)
        if np.all(ijk >= 0) and np.all(ijk < engine.scene.shape) and names.get(
                int(engine.scene.labels[tuple(ijk)])) in ('Scalp skin', 'Subcutaneous tissue and galea'):
            return p
    raise GoalRefused('no scalp under the chosen point')


def scalpel_free_stroke(hands):
    """A 12 mm straight stroke of the tester's choosing on scalp outside the planned flap (40 mm from the axis toward
    the flap's grip), apply held, the blade's flat along the stroke 2 mm deep."""
    plan = hands.plan
    axis = _unit(plan['incisionLine']['axisRas'])
    centre = np.asarray(plan['craniotomyCenterRasMm'])
    away = np.asarray(plan['flapGrip']['pointRasMm']) - centre
    away = _unit(away - (away @ axis) * axis)
    across = np.cross(axis, away)
    a, b = (_surface(hands.engine, centre + away * 40. + across * t, axis) for t in (-6., 6.))
    q = hands.bring('right', 'scalpel', a, axis, b - a)
    before = len(hands.engine.state['removed'])
    hands.move('right', a + axis * 2., q, apply=True, speed=2.)
    status, reason = hands.move('right', b + axis * 2., q, apply=True, speed=3.)
    hands.lift_out('right', 8.)
    hands.withdraw('right', 'withdraw the scalpel')
    return {'stroke': status, 'reason': reason, 'removedCells': len(hands.engine.state['removed']) - before,
            'seamEdgesCut': len(hands.body('scalp')['cut'])}


def reflect_scalp_free(hands):
    return reflect_sheet(hands, 'scalp', 'flapGrip')


def reflect_dura_free(hands):
    return reflect_sheet(hands, 'dura', 'duraGrip', cap_deg=0.)


def drill_chosen(hands):
    """A hole where the tester chooses, widened as the published port is (the burr within 0.5 mm of the centre), so
    the guarded cutter's foot fits."""
    from scipy.spatial.transform import Rotation
    centre, depth = _chosen_hole(hands)
    axis = _unit(hands.plan['kerfCourse']['axisRas'])
    side = _perpendicular(axis)
    result = burr_hole(hands, at=(centre, depth))
    for turn in range(4):
        offset = Rotation.from_rotvec(axis * turn * math.pi / 2).apply(side) * .5
        result = burr_hole(hands, at=(centre + offset, depth))
    return result


def craniotome_from_chosen(hands):
    return kerf(hands, start=_chosen_hole(hands)[0])


def patch_at_start(hands):
    """exposureGateRevision 1: the start declares the patch with the opening's models (no declaration ritual)."""
    from resectionlab import surgical_tissue_mechanics_v4 as hex8
    if not hex8.enabled(hands.engine):
        raise GoalRefused('patch not declared at the start')
    return {'declared': True}


# The opening with the procedural gates lifted (exposureGateRevision 1), each stroke a user could make: a free stroke
# at a chosen place, the marked incision traced, the flap reflected and left, a hole drilled where the tester chooses,
# the cutter run from it, the freed bone lifted, the dura cut and reflected, a CUSA on cortex.
OPENING = [('scalpel: a free stroke on scalp outside the flap', scalpel_free_stroke),
           ('scalpel traces the marked incision', scalpel_incision),
           ('the free scalp flap reflects (no stay)', reflect_scalp_free),
           ('cranial drill at a chosen place on exposed bone', drill_chosen),
           ('craniotome from that hole', craniotome_from_chosen),
           ('bone flap holder lifts and parks the freed flap', park_bone),
           ('dural scissors along the marked dural seam', dural_opening),
           ('membrane forceps reflect the dura (no stay)', reflect_dura_free),
           ('tissue patch declared without a ritual', patch_at_start),
           ('CUSA cut on the cortex', cusa_cut)]


def _opening():
    """Run the opening once on a fork of the resumed start (cached). A step that stops leaves the sequence where it
    is (hands settled); each later step is then probed from that furthest state on its own fork."""
    if 'opening' in _CACHE:
        return _CACHE['opening']
    from resectionlab.core import thaw_json
    session = BridgeSession(Path(tempfile.mkdtemp()))
    try:
        identity, _ = _resume(session)
        plan = thaw_json(session.cases[identity].case.metadata['integrated_rehearsal']['openingPlan'])
        engine = session.surgical_sessions[identity][1].fork()
    finally:
        session.close()
    main, steps, blocked = FreeHands(engine, plan), [], False
    for name, run in OPENING:
        hands = main
        if blocked:
            main.loop.commit()
            hands = FreeHands(main.engine.fork(), plan)
        before, clock, started = _family(hands.engine), hands.engine.state['elapsedSeconds'], time.perf_counter()
        row = {'step': name, 'from': 'sequence' if hands is main else 'fork of the furthest state'}
        try:
            row.update(outcome='EFFECT', result=run(hands))
        except GoalRefused as error:
            row.update(outcome='REFUSED', reason=str(error))
            if hands is main:
                _settle(hands)
        hands.loop.commit()
        row['wallSeconds'] = round(time.perf_counter() - started, 1)
        row['simSeconds'] = round(hands.engine.state['elapsedSeconds'] - clock, 2)
        after = _family(hands.engine)
        row['changed'] = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
        row['injury'] = dict(Counter(e['kind'] for e in hands.events if e.get('kind') in ('contusion', 'laceration')))
        row['stateId'] = hands.engine.state_id
        hands.events.clear()
        steps.append(row)
        print(json.dumps({k: row.get(k) for k in ('step', 'outcome', 'reason', 'wallSeconds', 'simSeconds')}),
              flush=True)
        if hands is not main:
            hands.loop.close()
        blocked = blocked or row['outcome'] != 'EFFECT'
    main.loop.close()
    _CACHE['opening'] = steps
    out = os.environ.get('SANDBOX_INTACT_OUT')
    if out:
        Path(out).write_text(json.dumps({'start': str(INTACT), 'admission': _CACHE.get('admission'), 'steps': steps},
                                        indent=1, default=str) + '\n')
    return steps


# The pinned steps on PTNT_9458 corridor 1 (December 14: the scalp hinged on the low side by rule; the start declares
# exposureGateRevision 1 and the patch): (outcome, reason fragment, family that changed, cause). Wall and simulated
# seconds are in SANDBOX_INTACT_OUT.
STEPS = {
    # The generic blade law cuts scalp wherever the edge crosses it; no authored body is changed by it.
    'scalpel: a free stroke on scalp outside the flap': ('EFFECT', '', 'cutEdges', 'scalp edges cut off the plan'),
    'scalpel traces the marked incision': ('EFFECT', '', 'bodies', 'scalp incised, every seam edge cut'),
    'the free scalp flap reflects (no stay)': ('EFFECT', '', 'bodies', 'scalp rests reflected at 100 degrees'),
    'cranial drill at a chosen place on exposed bone': ('EFFECT', '', 'removed', 'a hole off the published port'),
    # From that hole the cutter goes round until its shaft, held along the planned axis, meets the flap's own bone
    # where the skull slopes; source vein and tumour-rim cells in the kerf are cut on the way.
    'craniotome from that hole': ('REFUSED', 'SHAFT_COLLISION', 'removed', 'physical: the shaft meets flap bone'),
    'bone flap holder lifts and parks the freed flap': ('REFUSED', 'no purchase', None,
                                                        'physical: the flap is attached by uncut kerf'),
    # Probed from that state: the cutter's hand cannot leave the kerf, so the next instrument cannot be selected.
    'dural scissors along the marked dural seam': ('REFUSED', 'OPERATIVE_EXTERIOR', None, 'the cutter is still in'),
    'membrane forceps reflect the dura (no stay)': ('REFUSED', 'OPERATIVE_EXTERIOR', None, 'the cutter is still in'),
    'tissue patch declared without a ritual': ('EFFECT', '', None, 'declared by the start'),
    'CUSA cut on the cortex': ('REFUSED', 'OPERATIVE_EXTERIOR', None, 'the cutter is still in'),
}


@needs_intact
def test_the_opening_with_free_hands_from_the_published_targets_is_pinned_step_by_step():
    steps = _opening()
    assert [row['step'] for row in steps] == list(STEPS)
    for row in steps:
        outcome, reason, family, _ = STEPS[row['step']]
        assert row['outcome'] == outcome and reason in (row.get('reason') or ''), row
        if family is not None:
            assert family in row['changed'], row
    receipt = json.loads((INTACT.parent / 'prepared-start.json').read_text())
    assert receipt['exposureGateRevision'] == 1 and receipt['patchDeclaration']['status'] == 'declared'
    assert steps[0]['result']['seamEdgesCut'] == 0 and steps[0]['changed']['cutEdges'][1] > 0
    assert steps[2]['result'] == {'angleDeg': 100.0, 'status': 'supported'}
    assert not any(o.startswith('retaining-stay') for o in steps[2]['changed'].get('objects', [{}, {}])[1])
    incision = steps[1]['changed']['bodies'][1]['scalp']
    assert incision['status'] == 'incised'
    assert incision['cutCount'] == receipt['openingPlan']['authored']['bodies']['scalp']['seamEdges']
    assert receipt['openingPlan']['scalpFlap']['hingeAzimuthDeg'] is not None
    assert not steps[0]['injury'] and not steps[1]['injury']   # the blade only ever cut where it was put
