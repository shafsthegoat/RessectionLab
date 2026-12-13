"""Sandbox from an intact head: the PTNT_9458 corridor-1 intact start (optional local data, skipped when absent).

The start (``scripts/rehearse_host_glioma.py intact-start``) is the prepared start's scene and plan with scalp, bone
and dura attached and nothing opened: ``integrated_rehearsal.stage == 'intact_opening_planned'``, 0 opening actions,
the opening authored by rule and recorded as planned, not performed.

1. Admission: the bridge resumes it as it resumes the prepared start (``resumeSavedState`` with ``retainBaseline``),
   the persistent episode idles 120 simulated seconds with no refusal, pauses, and ``resetPractice`` returns the
   start's id; the same idle gives the same ids again.
2. The opening with live tools, through ``EpisodeLoop`` goals only (the commands the desktop sends). The host
   opening's own motions (``scripts/host_rehearsal_actions.py``) are driven through ``GoalLive``, which turns every
   motion into goals (``exchange``, ``place``, ``move`` with or without ``apply``, ``grasp``, ``release``,
   ``withdraw``); they are not engine actions. Each step is pinned in ``STEPS`` as EFFECT (state family and counter)
   or as the exact refusal. ``SANDBOX_INTACT_OUT`` names a file for the step record (wall time per step).
"""
import copy
import json
import math
import os
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_episode_loop import EpisodeLoop
from resectionlab.surgical_live_loop import STEER_MAX_SPEED_MM_PER_S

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
    assert all(body['status'] == 'attached' and not body['cutCount'] for body in receipt['bodies'].values())

    session = BridgeSession(tmp_path)
    try:
        identity, reply = _resume(session)
        metadata = session.cases[identity].case.metadata['integrated_rehearsal']
        assert metadata['stage'] == STAGE and metadata['label'] == LABEL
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


# --- 2. the opening through goals -------------------------------------------------------------------------------------
class GoalRefused(ValueError):
    pass


class GoalLive:
    """The host opening's ``live`` (RAS, as ``DirectEpisode``) whose every motion is sent as EpisodeLoop goals.

    ``step`` returns an outcome in the engine's shape: ``accepted`` when every goal ended done, ``partial`` with the
    engine's reason when one ended at contact, and raises ``GoalRefused`` (a ValueError, as a refused action does in
    the scripts) when one was refused. Events are those of the ticks the goals ran.
    """

    def __init__(self, engine, scene, landmarks):
        self.engine, self.scene, self.landmarks = engine, scene, landmarks
        self.loop = EpisodeLoop(engine)
        self.phase, self.rows, self.attempts, self._view = 'approach', [], [], None
        self.check = lambda: None
        self.opening_declarations = None
        self._events = []
        self.kinds = Counter()
        # The engine's own tick (a fork may have copied an observed tick of its parent).
        engine.__dict__.pop('tick_uncommitted', None)
        tick = engine.tick_uncommitted

        def observed(action, **options):
            result = tick(action, **options)
            self._events.extend(result.get('events', ()))
            return result
        engine.tick_uncommitted = observed

    @property
    def view(self):
        if self._view is None:
            self._view = self.engine.view(include_history=False, _omit_fields=('displayFieldPoolsV1',))
        return self._view

    @property
    def last(self):
        return {'position': len(self.engine.actions), 'view': self.view}

    def save(self, name):
        self.loop.commit()

    def command(self, name, **arguments):
        if name != 'preview':
            raise ValueError('Only preview is available')
        return self.engine.preview(arguments['action'], include_view=False)

    def _run(self, goal, ticks=6000):
        slot = goal['slot']
        ended = len(self.loop.ended)
        between = len(self.loop.between)
        self.loop.set_goal(goal)
        if goal['kind'] in ('exchange', 'extract'):
            row = self.loop.between[between] if len(self.loop.between) > between else None
            outcome = row['outcome'] if row else {'status': 'rejected', 'reason': 'EXCHANGE_NOT_RUN'}
            self._events.extend(outcome.get('events', ()))
            return 'done' if outcome['status'] != 'rejected' else 'refused', outcome.get('reason')
        self.loop.run(until=lambda: slot not in self.loop.goals and slot not in self.loop.queued, ticks=ticks)
        if slot in self.loop.goals or slot in self.loop.queued:
            self.loop.cancel_goal(slot, reason='GOAL_TICK_BUDGET')
            return 'refused', 'GOAL_TICK_BUDGET'
        mine = [g for g in self.loop.ended[ended:] if g.goal['slot'] == slot]
        last = mine[-1] if mine else None
        return (last.status, last.reason) if last else ('done', None)

    def _goals(self, action):
        slot, op = action['slot'], action['operation']
        parameters = dict(action.get('parameters') or {})
        state = self.engine.state['slots'][slot]
        poses = list(action.get('path') or ([action['pose']] if 'pose' in action else []))
        duration = float(action.get('duration', .1))
        if op == 'exchange':
            return [{'kind': 'exchange', 'slot': slot, 'instrument': action['instrument']}]
        if op in ('activate', 'deactivate', 'release'):
            return [{'kind': op, 'slot': slot, **({'parameters': parameters} if parameters else {})}]
        if op == 'place':
            return [{'kind': 'place', 'slot': slot, 'pose': poses[-1], **({'parameters': parameters} if parameters else {})}]
        if op in ('grasp', 'hold'):
            return [{'kind': op, 'slot': slot, 'pose': pose, **({'parameters': parameters} if parameters else {})}
                    for pose in poses] or [{'kind': op, 'slot': slot}]
        if op in ('move', 'apply', 'withdraw'):
            travel = sum(math.dist(a['position'], b['position']) for a, b in zip(
                [{'position': state['position']}, *poses], poses))
            speed = min(STEER_MAX_SPEED_MM_PER_S, max(.25, travel / max(duration, 1e-3)))
            goals = [{'kind': 'move', 'slot': slot, 'pose': pose, 'apply': op == 'apply', 'speedMmPerSecond': speed,
                      'angularDegPerSecond': 60., **({'parameters': parameters} if parameters else {})}
                     for pose in poses]
            if op == 'apply' and travel < 1e-6:
                goals = [{'kind': 'apply', 'slot': slot, 'seconds': duration,
                          **({'parameters': parameters} if parameters else {})}]
            if op == 'withdraw':
                goals.append({'kind': 'withdraw', 'slot': slot, 'distanceMm': 0.})
            return goals
        if op == 'inspect':
            return []
        raise GoalRefused(f'NOT_A_LIVE_COMMAND: {op}')

    def step(self, label, action, *, allowed_partial=()):
        self._events = []
        self._view = None
        status, reason, ran = 'accepted', None, 0
        goals = self._goals(action)
        for goal in goals:
            ended, why = self._run(goal)
            if ended == 'refused':
                self._view = None
                self.attempts.append({'label': label, 'action': action, 'status': 'rejected', 'reason': why})
                raise GoalRefused(f'{label}: {why}')
            ran += 1
            if ended == 'partial':
                status, reason = 'partial', why
                break
        self.loop.commit()
        self._view = None
        outcome = {'status': status, 'reason': reason, 'reasonCode': (reason or '').partition(':')[0] or None,
                   'completedFraction': ran / max(1, len(goals)) if status == 'partial' else 1.,
                   'events': list(self._events), 'stateId': self.engine.state_id}
        self.rows.append({'label': label, 'status': status, 'reason': reason})
        self.kinds.update(f"{label[:40]}|{e.get('kind')}" for e in self._events if e.get('kind') != 'quantum')
        if status == 'partial' and (outcome['reasonCode'] or reason) not in allowed_partial \
                and reason not in allowed_partial and not isinstance(allowed_partial, _Any):
            raise GoalRefused(f'{label}: unexpected partial: {reason}')
        return outcome


class _Any:
    def __contains__(self, item):
        return True


def _family(engine):
    """The state families the opening steps change: exposure bodies and objects, removed cells, cuts, events."""
    view = engine.view(include_history=False, _omit_fields=('displayFieldPoolsV1',))
    bodies = {name: {k: body.get(k) for k in ('status', 'cutCount', 'heldBy')} | {'angle': round(body['angleRad'], 3)}
              for name, body in view['operativeExposureV1']['bodies'].items()}
    objects = Counter(f"{o['kind']}:{o['status']}" for o in view['operativeExposureV1'].get('objects', ()))
    names = {region['id']: region['name'] for region in engine.scene.regions}
    removed = Counter(names.get(int(label), 'empty') for label in engine.scene.labels.ravel()[engine.state['removed']])
    return {'bodies': bodies, 'objects': dict(objects), 'removed': dict(removed),
            'cuts': len(engine.state.get('cuts', ())), 'separated': len(engine.state.get('separatedAttachments', ()))}


def _held(engine, slot):
    from resectionlab.surgical_episode_loop import _holding
    return _holding(engine, slot)


def _opening():
    """Run the opening once on a fork of the resumed start (cached for the step tests)."""
    if 'opening' in _CACHE:
        return _CACHE['opening']
    _scripts()
    from host_rehearsal_actions import (_burr, _incise_dura, _kerf, _park_bone, _reflect_dura, _reflect_scalp,
                                        chained, column_top, enter_scalp, hands, incise_scalp)
    from glioma_walkthrough_actions import seam_course
    from host_rehearsal_frame import TableEpisode
    landmarks = json.loads((INTACT.parent / 'landmarks.json').read_text())
    session = BridgeSession(Path(tempfile.mkdtemp()))
    try:
        identity, _ = _resume(session)
        engine = session.surgical_sessions[identity][1].fork()
    finally:
        session.close()
    steps = []

    class Hands:
        """The live, table frame and hands of one engine (the sequence, or a fork of its furthest state)."""

        def __init__(self, engine):
            self.engine = engine
            self.live = GoalLive(engine, engine.scene, landmarks)
            self.table = TableEpisode(self.live)
            self.left, self.right = hands(self.table)

    main = Hands(engine)
    course = chained(seam_course(main.table.scene, 'scalp'))

    def record(name, tool, run, at):
        engine, live = at.engine, at.live
        before = _family(engine)
        started = time.perf_counter()
        row = {'step': name, 'tool': tool, 'from': 'sequence' if at is main else 'fork of the furthest state'}
        try:
            run(at)
            row['outcome'] = 'EFFECT'
        except GoalRefused as error:
            row.update(outcome='REFUSED', reason=str(error))
        except ValueError as error:   # the motion's own check (a law outcome the script refuses to continue on)
            row.update(outcome='STOPPED', reason=str(error))
        row['wallSeconds'] = round(time.perf_counter() - started, 1)
        if row['outcome'] != 'EFFECT' and at is main:
            # A stopped step leaves its hands as they are; park them (goals) so the next step starts withdrawn.
            for hand in (at.left, at.right):
                if engine.state['slots'][hand.side]['active']:
                    live.step('Deactivate after the stopped step', {'slot': hand.side, 'operation': 'deactivate'})
                if hand.side in engine.state['holds'] or _held(engine, hand.side):
                    live.step('Release after the stopped step', {'slot': hand.side, 'operation': 'release'})
                if engine.state['slots'][hand.side]['inserted']:
                    try:
                        hand.withdraw('Withdraw after the stopped step')
                    except GoalRefused:   # the route is blocked: retract along the shaft instead
                        row.setdefault('recovery', []).append(
                            live._run({'kind': 'withdraw', 'slot': hand.side, 'distanceMm': 50.}))
                        live.loop.commit()
        after = _family(engine)
        row['changed'] = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
        if row['outcome'] == 'EFFECT' and not row['changed']:
            row['outcome'] = 'NO_EFFECT'
        row['stateId'] = engine.state_id
        row['events'] = dict(live.kinds)
        live.kinds.clear()
        steps.append(row)
        print(json.dumps({k: row[k] for k in ('step', 'outcome', 'wallSeconds')} | {'reason': row.get('reason')}),
              flush=True)
        return row

    def incision(at):
        at.live.scalp_angle = enter_scalp(at.right, course)
        incise_scalp(at.right, course, at.live.scalp_angle)

    def clip_on_scalp_edge(at):
        # The incised edge at the skin surface, where a Raney clip closes on the scalp.
        x, y, _ = course[len(course) // 8]
        top = column_top(at.table.scene, x, y)
        at.left.prepare('raney_clip_applier', [x, y, top + 8.], parameters={'jawOpeningMm': 0.})
        at.left.action('Clip the incised scalp edge', 'apply', .35, at=[x, y, top - .5],
                       parameters={'jawOpeningMm': 0.})
        at.left.withdraw('Withdraw the clip applier')

    def elevate(at):
        point = np.asarray(course[len(course) // 3])
        at.right.prepare('periosteal_elevator', point + [0., 0., 8.])
        at.right.action('Elevate the pericranium at the incision', 'apply', .5, at=point.tolist())
        at.right.withdraw('Withdraw the elevator')

    def cusa(at):
        from resectionlab.surgical_patch_centre import registered_sites
        site = next(iter(registered_sites(at.engine.scene, landmarks, engine=at.engine)), None)
        if site is None:
            raise GoalRefused('CUSA: no registered pia site inside the dural opening')
        point = at.table.frame.point(site[0])
        at.right.prepare('cusa', [point[0], point[1], point[2] + 12.], parameters={'amplitude': 0., 'aspiration': 0.})
        at.right.action('Descend to the cortex', 'move', 1., at=[point[0], point[1], point[2] + 1.])
        at.right.action('Activate CUSA', 'activate', parameters={'amplitude': 1., 'aspiration': .5})
        at.right.action('CUSA stroke into the cortex', 'apply', 1., at=[point[0], point[1], point[2] - 1.],
                        parameters={'amplitude': 1., 'aspiration': .5})
        at.right.action('Deactivate CUSA', 'deactivate')

    def law(function):
        return lambda at: function(at.table, landmarks, at.left, at.right)

    plan = [('scalpel incision along the authored line', 'scalpel', incision),
            ('clip applier on the scalp edge', 'raney_clip_applier', clip_on_scalp_edge),
            ('periosteal elevation', 'periosteal_elevator', elevate),
            ('scalp reflected on a retaining stay', 'membrane_forceps', law(_reflect_scalp)),
            ('cranial drill at the burr-hole port', 'cranial_drill', law(_burr)),
            ('craniotome kerf from the port', 'craniotome', law(_kerf)),
            ('bone flap holder lifts and parks the flap', 'bone_flap_holder', law(_park_bone)),
            ('dural scissors along the seam', 'dural_scissors', law(_incise_dura)),
            ('membrane forceps reflect the dura', 'membrane_forceps', law(_reflect_dura)),
            ('CUSA cut on the exposed cortex', 'cusa', cusa)]
    budget = float(os.environ.get('SANDBOX_INTACT_BUDGET_S', '3600'))
    started = time.perf_counter()
    blocked = False
    for name, tool, run in plan:
        if time.perf_counter() - started > budget:
            steps.append({'step': name, 'tool': tool, 'outcome': 'NOT_RUN', 'reason': 'wall budget spent'})
            continue
        at = main
        if blocked:
            # An earlier stage did not finish: probe this tool from the furthest state reached, hands withdrawn.
            main.live.loop.commit()
            at = Hands(main.engine.fork())
        row = record(name, tool, run, at)
        if at is not main:
            at.live.loop.close()
        blocked = blocked or (row['outcome'] != 'EFFECT' and tool in ('scalpel', 'membrane_forceps', 'cranial_drill',
                                                                       'craniotome', 'bone_flap_holder', 'dural_scissors'))
    main.live.loop.close()
    _CACHE['opening'] = steps
    out = os.environ.get('SANDBOX_INTACT_OUT')
    if out:
        Path(out).write_text(json.dumps({'start': str(INTACT), 'admission': _CACHE.get('admission'), 'steps': steps},
                                        indent=1, default=str) + '\n')
    return steps


# The pinned classes on PTNT_9458 corridor 1 (December 13): (outcome, reason fragment, family that changed).
# The scalpel cuts 664 of the scalp's 1286 seam edges and is then stopped by the closed-access depth guard: its
# footprint (``accessDepthFootprintMm`` 26 mm) is centred on the dura's rest centre, 5.0 mm from the craniotomy centre,
# so 168 seam edges outside the bone flap lie inside it, below the dural plane (a law to revise, not the preparation).
# Every later tool is probed from that furthest state; their refusals are the stage guards of an unfinished incision.
STEPS = {
    'scalpel incision along the authored line': ('REFUSED', 'OPERATIVE_INTRACRANIAL_ACCESS_CLOSED', 'bodies'),
    # No scalp vascular port: the host declares no scalp vessel evidence, so none is authored (nothing invented).
    'clip applier on the scalp edge': ('NO_EFFECT', '', None),
    # No periosteal attachments are authored on host scenes.
    'periosteal elevation': ('REFUSED', 'MISSING_ATTACHMENT_PROPERTIES', None),
    'scalp reflected on a retaining stay': ('REFUSED', 'OPERATIVE_BODY_STILL_ATTACHED', None),
    # The burr plunges through the attached scalp (cells removed) and stops at bone: the scalp is not reflected.
    'cranial drill at the burr-hole port': ('REFUSED', 'OPERATIVE_SKULL_COVERED', 'removed'),
    'craniotome kerf from the port': ('REFUSED', 'OPERATIVE_SKULL_COVERED', None),
    'bone flap holder lifts and parks the flap': ('STOPPED', 'OPERATIVE_BODY_STILL_ATTACHED', None),
    'dural scissors along the seam': ('STOPPED', 'no clear depth', None),
    'membrane forceps reflect the dura': ('REFUSED', 'UNSUPPORTED_MATERIAL', None),
    'CUSA cut on the exposed cortex': ('REFUSED', 'UNSUPPORTED_MATERIAL', None),
}


@needs_intact
def test_the_opening_through_live_goals_is_pinned_step_by_step():
    steps = _opening()
    assert [row['step'] for row in steps] == list(STEPS)
    for row in steps:
        outcome, reason, family = STEPS[row['step']]
        assert row['outcome'] == outcome and reason in row.get('reason', ''), row
        if family is not None:
            assert family in row['changed'], row
    incision = steps[0]['changed']['bodies'][1]['scalp']
    assert incision['status'] == 'attached' and incision['cutCount'] > 600
