"""The live simulation loop (surgical_live_loop) on a generated case; no patient data.

Quanta are ordinary live steps: the recorded actions replay through ``SurgicalEngine.step`` to the same state
ids, a scripted run is deterministic, the shown states reconstruct the full view of the newest state for any
pattern of skipped states, and no other request ever runs while a quantum does.
"""
import json
import math
import random
import threading
import time
from unittest.mock import patch

import pytest

from resectionlab import surgical_live_loop as live_loop, surgical_bridge
from resectionlab.desktop_bridge import BridgeRuntime, BridgeSession, _Request, _stock_grip_move_request
from resectionlab.surgical_engine import SurgicalEngine

from test_surgical_view_delta import (ACTIONS, Client, canonical, expected_reply, merge, open_client,  # noqa: F401
                                      realism_package, request, wire)

# Up to the CUSA activation in the generated tumour (ACTIONS: exchange, place, activate on the right).
ACTIVATE = next(i for i, a in enumerate(ACTIONS) if a.get('operation') == 'activate') + 1
# The generated case's CUSA takes no parameters; the late real-head state's takes its recorded settings.
ADVANCE = {'kind': 'advance', 'slot': 'right', 'parameters': {}}
APPLY = {'kind': 'apply', 'slot': 'right', 'parameters': {}}


def prepared(package, directory):
    client = open_client(package, directory)
    for action in ACTIONS[:ACTIVATE]:
        client.step(action)
    return client


class Display:
    """A desktop that merges every shown state in order and acknowledges it after ``delay(n)`` quanta."""

    def __init__(self, client, delay=lambda n: 0):
        self.client, self.delay, self.pending, self.loop, self.shown, self.checked = client, delay, [], None, [], 0
        self.quantum = 0

    def emit(self, payload):
        raw = wire(payload['reply'])
        reply = merge(self.client.held, raw)
        self.client.held = reply
        self.shown.append(payload)
        # Field for field the full view of the newest state, however many states were skipped.
        view, rows, _ = expected_reply(self.client.session, self.client.case_hash)
        assert canonical(reply['view']) == canonical(view)
        assert canonical(reply['timeline']) == canonical(rows)
        self.checked += 1
        self.pending.append((self.quantum + self.delay(len(self.shown)), raw['viewToken']))

    def make_request(self, index):
        self.quantum = index
        for due, token in list(self.pending):
            if due <= index:
                self.loop.post(ack=token)
                self.pending.remove((due, token))
        return _Request(f'loop-test:{index}')


def run_loop(client, script, *, quantum=.05, delay=lambda n: 0, max_seconds=8.):
    display = Display(client, delay)
    loop = live_loop.LiveLoop('loop-test', quantum=quantum, max_seconds=max_seconds, intent=script[0]['intent'],
                              seq=script[0].get('seq', 1), real_time=False, script=script[1:])
    display.loop = loop
    held = client.held
    args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'],
            'expectedEpisodeId': held['branchId'], 'practiceHistory': 'selected', 'viewBase': held['viewToken']}
    def finish_pending(_):
        _, token = display.pending.pop(0)
        assert loop.post(ack=token)

    with patch.object(loop._cond, 'wait', side_effect=finish_pending):
        summary = loop.run(client.session, args, display.make_request, display.emit)
    return summary, display


SCRIPT = [{'quantum': 0, 'seq': 1, 'intent': ADVANCE}, {'quantum': 6, 'seq': 2, 'intent': APPLY},
          {'quantum': 9, 'seq': 3, 'intent': ADVANCE}, {'quantum': 12, 'seq': 4, 'intent': None}]


def test_quanta_are_ordinary_actions_that_replay_to_the_same_state_ids(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'loop')
    try:
        start = client.held['view']['stateId']
        summary, display = run_loop(client, SCRIPT)
        assert summary['reason'] == 'Hold released.' and len(summary['quanta']) == 12
        assert [row['inputSeq'] for row in summary['quanta']] == [1] * 6 + [2] * 3 + [3] * 3
        assert all(row['status'] == 'accepted' for row in summary['quanta'])
        assert abs(summary['simulatedSeconds'] - 12 * .05) < 1e-9 and summary['worldTicks'] == 24
        engine = client.session.surgical_sessions[client.case_hash][1]
        loop_rows = engine.history[-12:]
        assert [row['action']['duration'] for row in loop_rows] == [.05] * 12
        assert [row['action']['operation'] for row in loop_rows] == ['move'] * 6 + ['apply'] * 3 + ['move'] * 3
        assert [row['stateAfter'] for row in loop_rows] == [row['stateId'] for row in summary['quanta']]
        # The loop's final state is the one the display holds.
        assert client.held['view']['stateId'] == summary['stateId'] == engine.state_id
        # Replay of the whole episode through engine.step from the saved endpoint: every recorded id.
        plain = BridgeSession(tmp_path / 'plain')
        case_hash = request(plain, 'loadCase', path=str(realism_package))['caseHash']
        request(plain, 'surgicalRehearsal', caseHash=case_hash, command='resumeSavedState', practiceHistory='selected')
        replica = plain.surgical_sessions[case_hash][1].clone()
        for row in engine.history:
            assert replica.state_id == row['stateBefore']
            out = replica.step(row['action'])
            assert (out['stateId'], out['status']) == (row['stateAfter'], row['status'])
        assert replica.state_id == summary['stateId'] and start in [row['stateBefore'] for row in engine.history]
        plain.close()
    finally:
        client.session.close()


def test_a_scripted_loop_is_deterministic(realism_package, tmp_path):
    ids = []
    for name, delay in (('a', lambda n: 0), ('b', lambda n: n % 3)):
        client = prepared(realism_package, tmp_path / name)
        try:
            summary, _ = run_loop(client, SCRIPT, delay=delay)
            ids.append([row['stateId'] for row in summary['quanta']])
        finally:
            client.session.close()
    # The display's acknowledgement timing changes what is shown, never what is simulated.
    assert ids[0] == ids[1] and len(set(ids[0])) == 12


@pytest.mark.parametrize('seed', [3, 11])
def test_shown_states_compose_exactly_for_random_skip_patterns(realism_package, tmp_path, seed):
    rng = random.Random(seed)
    client = prepared(realism_package, tmp_path / f'skip-{seed}')
    try:
        script = [{'quantum': 0, 'seq': 1, 'intent': ADVANCE}, {'quantum': 5, 'seq': 2, 'intent': APPLY},
                  {'quantum': 8, 'seq': 3, 'intent': ADVANCE}, {'quantum': 14, 'seq': 4, 'intent': None}]
        summary, display = run_loop(client, script, delay=lambda n: rng.choice([0, 0, 1, 2, 4]))
        shown = display.shown
        assert display.checked == len(shown) >= 3 and shown[-1]['stateId'] == summary['stateId']
        assert all(payload['reply'].get('viewDelta') for payload in shown)
        skipped = sum(payload['skippedBefore'] for payload in shown)
        assert skipped > 0 and len(shown) + skipped == len(summary['quanta'])
        # changedFields of a shown state: every field that differs from the state the display held.
        removal = [p for p in shown if 'removed' in p['reply']['viewDelta']['changed']]
        assert removal or summary['quanta'][-1]['status'] == 'accepted'
    finally:
        client.session.close()


def test_live_lineage_retains_only_the_display_base_and_current_endpoint():
    from types import SimpleNamespace
    first, second, third, fourth, unrelated = (object() for _ in range(5))
    session = SimpleNamespace(surgical_live_lineage=[first], surgical_live_view=SimpleNamespace(engine=first))
    live_loop._advance_lineage(session, second)
    live_loop._advance_lineage(session, third)
    assert session.surgical_live_lineage == [first, third]
    session.surgical_live_view.engine = third
    live_loop._advance_lineage(session, fourth)
    assert session.surgical_live_lineage == [third, fourth]
    session.surgical_live_view.engine = unrelated
    live_loop._advance_lineage(session, first)
    assert session.surgical_live_lineage == [first]


def test_a_refusal_ends_the_loop_with_its_reason_shown(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'refused')
    try:
        bad = {**ADVANCE, 'parameters': {'notAParameter': 1.}}
        summary, display = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': ADVANCE},
                                             {'quantum': 3, 'seq': 2, 'intent': bad}])
        assert summary['reason'] == 'Action refused.' and summary['outcome']['status'] == 'rejected'
        assert [row['status'] for row in summary['quanta']] == ['accepted'] * 3 + ['rejected']
        assert display.shown[-1]['status'] == 'rejected'
        assert client.held['outcome']['status'] == 'rejected'
        assert client.held['view']['stateId'] == summary['quanta'][2]['stateId']
    finally:
        client.session.close()


def test_the_loop_is_the_only_writer_and_any_request_stops_it_first(realism_package, tmp_path, monkeypatch):
    """A runtime with a real-time loop: inputs and acks are answered at once; another request waits for it."""
    events, lock = [], threading.Lock()
    runtime = BridgeRuntime(tmp_path / 'runtime', lambda event, **kw: events.append(event))
    active, overlaps, threads = [0], [], set()
    stock = BridgeSession.execute

    def execute(self, *args, **kwargs):
        with lock:
            active[0] += 1
            overlaps.append(active[0])
            threads.add(threading.current_thread().name)
        try:
            return stock(self, *args, **kwargs)
        finally:
            with lock:
                active[0] -= 1
    monkeypatch.setattr(BridgeSession, 'execute', execute)

    def call(op, rid, timeout=120., **args):
        runtime.submit({'id': rid, 'op': op, 'args': args, 'timeoutMs': 3600000 if op == 'surgicalLiveLoop' else 300000})
        if op == 'surgicalLiveLoop':
            return None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            done = [e for e in events if e.get('id') == rid and e['event'] in ('result', 'error', 'cancelled')]
            if done:
                return done[0]
            time.sleep(.01)
        raise AssertionError('no reply to ' + rid)
    try:
        case_hash = call('loadCase', 'load', path=str(realism_package))['result']['caseHash']
        held = call('surgicalRehearsal', 'resume', caseHash=case_hash, command='resumeSavedState', steppingRevision=2,
                    worldClockHz=40, practiceHistory='selected', viewBase='')['result']
        for i, action in enumerate(ACTIONS[:ACTIVATE]):
            raw = call('surgicalRehearsal', f's{i}', caseHash=case_hash, command='step',
                       expectedStateId=held['view']['stateId'], expectedEpisodeId=held['branchId'], action=action,
                       practiceHistory='selected', viewBase=held['viewToken'])['result']
            held = merge(held, wire(raw))
        call('surgicalLiveLoop', 'loop', caseHash=case_hash, expectedStateId=held['view']['stateId'],
             expectedEpisodeId=held['branchId'], practiceHistory='selected', viewBase=held['viewToken'],
             quantumSeconds=.05, maxSeconds=30., intent=ADVANCE, seq=1)
        deadline = time.monotonic() + 60
        while not any(e.get('event') == 'live' for e in events) and time.monotonic() < deadline:
            time.sleep(.005)
        first = next(e for e in events if e.get('event') == 'live')
        # Input and acknowledgement are answered by the reader thread while quanta run.
        started = time.monotonic()
        reply = call('liveInput', 'ack', loopId='loop', ack=first['live']['reply']['viewToken'])
        assert reply['result']['accepted'] is True and time.monotonic() - started < .5
        assert call('liveInput', 'turn', loopId='loop', seq=2, intent=APPLY)['result']['accepted'] is True
        assert call('liveInput', 'old', loopId='loop', seq=1, intent=ADVANCE)['result']['accepted'] is False
        time.sleep(.4)
        # Another request (a save) stops the loop at the end of its quantum and runs after it.
        saved = tmp_path / 'saved.ressectionlab'
        result = call('saveCase', 'save', caseHash=case_hash, path=str(saved))
        assert result['event'] == 'result'
        order = [e.get('id') for e in events if e['event'] in ('result', 'error') and e.get('id') in ('loop', 'save')]
        assert order == ['loop', 'save']
        summary = next(e for e in events if e.get('id') == 'loop' and e['event'] == 'result')['result']
        assert summary['reason'] == 'Superseded by saveCase' and summary['quanta']
        assert 2 in {row['inputSeq'] for row in summary['quanta']}
        assert max(overlaps) == 1 and threads == {t for t in threads if t.startswith('resection-numeric')}
        assert all(row['lagS'] >= -1e-3 for row in summary['quanta'])
        # The saved package holds the loop's final state as an ordinary recorded endpoint.
        from resectionlab.imaging import read_case_artifacts
        toolbox = read_case_artifacts(saved)['surgical_toolbox']
        assert toolbox['branches'][toolbox['branchId']]['stateId'] == summary['stateId']
        assert 'viewToken' not in json.dumps(toolbox)
    finally:
        runtime.close()



# --- Free manipulation (steer intents): the Rehearse view's live manipulation mode ---------------------------------

def _tip(client):
    slot = client.session.surgical_sessions[client.case_hash][1].state['slots']['right']
    return [float(v) for v in slot['position']], [float(v) for v in slot['quaternion']]


def steer(position, quaternion, **extra):
    return {'kind': 'steer', 'slot': 'right', 'parameters': {}, 'speedMmPerSecond': 5.,
            'target': {'position': [float(v) for v in position], 'quaternion': [float(v) for v in quaternion]}, **extra}


def _turned(a, b):
    import math
    return 2 * math.acos(min(1., abs(sum(x * y for x, y in zip(a, b)))))


def steer_script(position, quaternion):
    """Approach, two direction changes (bound to quantum indices), a tilt, a stroke while acting, a release."""
    import math
    import numpy as np
    p = np.asarray(position)
    tilt = [math.sin(math.radians(10) / 2), 0., 0., math.cos(math.radians(10) / 2)]
    tilted = [float(v) for v in live_loop._unit(live_loop._qmul(quaternion, tilt))]
    return [{'quantum': 0, 'seq': 1, 'intent': steer(p + [3, 0, 0], quaternion)},
            {'quantum': 3, 'seq': 2, 'intent': steer(p + [3, 3, 0], quaternion)},
            {'quantum': 6, 'seq': 3, 'intent': steer(p + [0, 3, -1], tilted, angularDegPerSecond=20.)},
            {'quantum': 12, 'seq': 4, 'intent': steer(p + [0, 3, -3], tilted, apply=True)},
            {'quantum': 16, 'seq': 5, 'intent': steer(p + [0, 3, 0], tilted)},
            {'quantum': 19, 'seq': 6, 'intent': None}]


REPLAY = r'''
import json, sys
sys.path[:0] = ['src']
from pathlib import Path
from resectionlab.desktop_bridge import BridgeSession, _Request
record = json.loads(Path(sys.argv[1]).read_text())
s = BridgeSession(Path(sys.argv[2]))
h = s.execute('loadCase', {'path': record['package']}, _Request('a'), lambda *a, **k: None)['caseHash']
s.execute('surgicalRehearsal', {'caseHash': h, 'command': 'resumeSavedState', 'practiceHistory': 'selected'},
          _Request('b'), lambda *a, **k: None)
engine = s.surgical_sessions[h][1].clone()
ids = []
for row in record['history']:
    assert engine.state_id == row['stateBefore']
    out = engine.step(row['action'])
    ids.append([out['stateId'], out['status']])
print(json.dumps(ids))
s.close()
'''


def test_steered_direction_changes_are_capped_ordinary_actions_that_replay_in_a_fresh_process(realism_package, tmp_path):
    import math
    import subprocess
    import sys
    import numpy as np
    runs = []
    for name in ('a', 'b'):
        client = prepared(realism_package, tmp_path / name)
        try:
            client.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
            position, quaternion = _tip(client)
            script = steer_script(position, quaternion)
            summary, display = run_loop(client, script, quantum=.1)
            engine = client.session.surgical_sessions[client.case_hash][1]
            runs.append((summary, [row for row in engine.history], position, script))
        finally:
            client.session.close()
    (summary, history, start, script), (other, _, _, _) = runs
    # A scripted session is deterministic, whatever the display did.
    assert [r['stateId'] for r in summary['quanta']] == [r['stateId'] for r in other['quanta']]
    assert summary['reason'] == 'Hold released.' and all(r['status'] == 'accepted' for r in summary['quanta'])
    rows = history[-len(summary['quanta']):]
    assert [r['action']['operation'] for r in rows] == [r['operation'] for r in summary['quanta']]
    assert {r['operation'] for r in summary['quanta'] if r['inputSeq'] == 4} == {'apply'}
    assert {r['operation'] for r in summary['quanta'] if r['inputSeq'] < 4} == {'move'}
    assert {r['operation'] for r in summary['quanta'] if r['inputSeq'] == 5} == {'move'}
    # Each quantum is one move toward the newest target within the declared caps, and a direction change takes
    # effect in the first quantum that samples it.
    targets = {row['seq']: row['intent'] for row in script if row['intent']}
    pose = np.asarray(start)
    for quantum, row in zip(summary['quanta'], rows):
        end = row['action']['path'][0]
        step = np.subtract(end['position'], pose)
        intent = targets[quantum['inputSeq']]
        assert np.linalg.norm(step) <= intent['speedMmPerSecond'] * .1 + 1e-9
        want = np.subtract(intent['target']['position'], pose)
        if np.linalg.norm(want) > 1e-3:
            assert float(np.dot(step, want)) >= .999 * np.linalg.norm(step) * np.linalg.norm(want)
        pose = np.asarray(end['position'])
    turns = [_turned(a['action']['path'][0]['quaternion'], b['action']['path'][0]['quaternion']) for a, b in zip(rows, rows[1:])]
    assert max(turns) <= math.radians(20.) * .1 + 1e-9 and max(turns) > 0
    # The recorded session replays through engine.step to identical state ids in a fresh process.
    record = tmp_path / 'record.json'
    record.write_text(json.dumps({'package': str(realism_package), 'history': [
        {'action': r['action'], 'stateBefore': r['stateBefore']} for r in history]}))
    out = subprocess.run([sys.executable, '-c', REPLAY, str(record), str(tmp_path / 'fresh')], capture_output=True,
                         text=True, check=True, cwd=str(__import__('pathlib').Path(__file__).resolve().parents[1]))
    replayed = json.loads(out.stdout.strip().splitlines()[-1])
    assert replayed == [[r['stateAfter'], r['status']] for r in history]
    assert replayed[-1][0] == summary['stateId']


def test_a_pivot_keeps_the_shaft_through_the_entry_point(realism_package, tmp_path):
    import numpy as np
    client = prepared(realism_package, tmp_path / 'pivot')
    try:
        client.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
        position, quaternion = _tip(client)
        axis = live_loop._rotate(live_loop._unit(quaternion), [0., 0., 1.])
        pivot = [float(v) for v in np.asarray(position) - 12 * axis]
        target = np.asarray(position) + [2., 1., 0.] + 1.5 * axis
        summary, _ = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': steer(target, quaternion, pivot=pivot)},
                                       {'quantum': 12, 'seq': 2, 'intent': None}], quantum=.1)
        assert summary['reason'] == 'Hold released.' and all(r['status'] == 'accepted' for r in summary['quanta'])
        slot = client.session.surgical_sessions[client.case_hash][1].state['slots']['right']
        tip, shaft = np.asarray(slot['position']), live_loop._rotate(live_loop._unit(slot['quaternion']), [0., 0., 1.])
        assert np.linalg.norm(tip - target) < 1e-6
        # The shaft line passes through the pivot (within the last quantum's capped turn).
        offset = np.asarray(pivot) - tip
        assert np.linalg.norm(offset - np.dot(offset, shaft) * shaft) < .05 and np.dot(offset, shaft) < 0
        assert summary['idle'] == [{'afterQuantum': len(summary['quanta']) - 1, 'inputSeq': 1, 'wallS': 0., 'reason': 'Target reached.'}]
        # A tip pulled back toward and through the pivot stops short of it: what cannot be asked of the engine is not
        # asked, and the reason is reported.
        back = steer(np.asarray(pivot) - 1. * shaft, slot['quaternion'], pivot=pivot)
        summary, _ = run_loop(client, [{'quantum': 0, 'seq': 3, 'intent': back}, {'quantum': 40, 'seq': 4, 'intent': None}],
                              quantum=.1)
        assert summary['quanta'] and all(r['status'] == 'accepted' for r in summary['quanta'])
        assert summary['idle'][0]['reason'] == 'The tip must stay beyond the pivot point.'
        tip = np.asarray(client.session.surgical_sessions[client.case_hash][1].state['slots']['right']['position'])
        assert live_loop.STEER_MIN_PIVOT_DISTANCE_MM <= np.linalg.norm(tip - pivot) < live_loop.STEER_MIN_PIVOT_DISTANCE_MM + .6
    finally:
        client.session.close()


def test_a_steer_loop_waits_at_a_contact_stop_and_records_no_idle_action(realism_package, tmp_path):
    import numpy as np
    client = prepared(realism_package, tmp_path / 'contact')
    try:
        client.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
        position, quaternion = _tip(client)
        deep = np.asarray(position) + [0., 0., -12.]
        reached = steer(position, quaternion)
        summary, _ = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': reached},
                                       {'quantum': 2, 'seq': 2, 'intent': steer(deep, quaternion, gesture=1)},
                                       {'quantum': 35, 'seq': 3, 'intent': steer(deep + [0., 0., -1.], quaternion, gesture=1)},
                                       {'quantum': 40, 'seq': 4, 'intent': None}], quantum=.1)
        statuses = [r['status'] for r in summary['quanta']]
        # Nothing to do at first (no action), then the inactive tool is stopped by tissue: one partial action is
        # recorded and the loop waits for a new request instead of pushing again or ending.
        assert summary['idle'][0]['reason'] == 'Target reached.' and summary['quanta'][0]['quantum'] == 2
        assert statuses[-1] == 'partial' and statuses.count('partial') == 1 and set(statuses[:-1]) == {'accepted'}
        assert summary['reason'] == 'Hold released.'
        assert summary['idle'][-1]['reason'] == 'Contact limit · partial action retained.'
        assert summary['quanta'][-1]['targetGapMm'] > 1
        assert all(row['inputSeq'] < 3 for row in summary['quanta'])
    finally:
        client.session.close()


def test_steer_intents_are_checked():
    good = steer([0, 0, 0], [0, 0, 0, 1])
    assert live_loop.validate_intent(good)['apply'] is False and live_loop.validate_intent(good)['pivot'] is None
    stationary = {'kind': 'steer', 'slot': 'right', 'holdPosition': True}
    pose = {'kind': 'pose', 'slot': 'right', 'target': good['target']}
    finish = {**good, 'finishGesture': True}
    assert live_loop.validate_intent(stationary)['holdPosition'] is True
    assert live_loop.validate_intent(pose)['target'] == good['target']
    assert live_loop.validate_intent(finish)['finishGesture'] is True
    for bad in ({**good, 'speedMmPerSecond': 16.}, {**good, 'angularDegPerSecond': 61.}, {**good, 'apply': 1},
                {**good, 'pivot': [0, 0]}, {**good, 'gesture': 1.5}, {k: v for k, v in good.items() if k != 'target'},
                {**good, 'holdPosition': True}, {**stationary, 'holdPosition': 1}, {**stationary, 'holdPosition': False},
                {**stationary, 'pivot': [0, 0, 0]}, {**ADVANCE, 'holdPosition': True},
                {**stationary, 'kind': 'pose'}, {**stationary, 'kind': 'pose', 'holdPosition': False},
                {**pose, 'holdPosition': True}, {**pose, 'holdPosition': False},
                {**finish, 'finishGesture': False}, {**finish, 'apply': True}, {**finish, 'kind': 'pose'},
                {**finish, 'kind': 'grip'}, {**stationary, 'finishGesture': True},
                {**ADVANCE, 'pivot': [0, 0, 0]}, {**ADVANCE, 'apply': True}):
        with pytest.raises(ValueError, match='LIVE_LOOP_INVALID'):
            live_loop.validate_intent(bad)


def test_pivot_limits_tip_motion_when_the_required_shaft_turn_exceeds_the_cap():
    import math
    import numpy as np
    slot = {'position': [0., 0., 2.1], 'quaternion': [0., 0., 0., 1.]}
    intent = live_loop.validate_intent(steer([1., 0., 2.1], slot['quaternion'], pivot=[0., 0., 0.]))
    pose, moved, blocked = live_loop.steer_pose(slot, intent, .1)
    assert moved and blocked is None
    assert pose['position'][0] == pytest.approx(2.1 * math.tan(math.radians(3.)))
    shaft = live_loop._rotate(pose['quaternion'], [0., 0., 1.])
    assert np.linalg.norm(np.cross(shaft, pose['position'])) < 1e-9


def test_steer_mailbox_cannot_change_hands_or_rearm_after_a_release():
    initial = steer([0., 0., 0.], [0., 0., 0., 1.], gesture=1)
    loop = live_loop.LiveLoop('test', quantum=.1, max_seconds=1., intent=initial, seq=1)
    assert not loop.post(seq=2, intent={**initial, 'slot': 'left'})
    assert not loop.post(seq=2, intent={**initial, 'gesture': 0})
    assert loop.post(seq=2, intent={**initial, 'apply': True})
    assert not loop.post(seq=2, intent=initial)
    stationary = {'kind': 'steer', 'slot': 'right', 'holdPosition': True, 'apply': True, 'gesture': 2}
    assert loop.post(seq=3, intent=stationary)
    assert not loop.post(seq=2, intent=initial)
    assert not loop.post(seq=4, intent=initial)
    assert loop.post(seq=4, intent=None)
    assert not loop.post(seq=5, intent=stationary)
    assert not loop.post(ack='unsent')


@pytest.mark.parametrize('delivery', ['before-first-sample', 'after-sample', 'updated-target', 'clicked-without-motion'])
def test_completed_drag_records_only_one_unsampled_checked_move(realism_package, tmp_path, delivery):
    client = prepared(realism_package, tmp_path / delivery)
    try:
        client.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
        position, quaternion = _tip(client)
        forward = [position[0] + 1.5, *position[1:]]
        moving = steer(forward, quaternion, gesture=1)
        terminal = {**moving, 'finishGesture': True}
        expected = [1]
        script = [{'quantum': 0, 'seq': 1, 'intent': terminal}]
        if delivery == 'after-sample':
            script = [{'quantum': 0, 'seq': 1, 'intent': moving}, {'quantum': 1, 'seq': 2, 'intent': terminal}]
        elif delivery == 'updated-target':
            # The last pointer position reverses the first move. Stop at the
            # next accepted cap even though the new target is still farther off.
            final = steer([position[0] - 1.5, *position[1:]], quaternion, gesture=2, finishGesture=True)
            script = [{'quantum': 0, 'seq': 1, 'intent': moving}, {'quantum': 1, 'seq': 2, 'intent': final}]
            expected = [1, 2]
        elif delivery == 'clicked-without-motion':
            script[0]['intent'] = steer(position, quaternion, gesture=1, finishGesture=True)
            expected = []
        summary, _ = run_loop(client, script, quantum=.1, delay=lambda _: 3)
        assert summary['reason'] == 'Hold released.' and not summary['idle']
        assert [row['inputSeq'] for row in summary['quanta']] == expected
        assert all(row['operation'] == 'move' and row['status'] == 'accepted' for row in summary['quanta'])
        expected_tip = position[0] + .5 if expected == [1] else position[0]
        assert _tip(client)[0][0] == pytest.approx(expected_tip)
        assert not client.held['view']['slots']['right']['active']
        assert client.held['view']['stateId'] == summary['stateId']
    finally:
        client.session.close()


def test_cancel_beats_completed_drag_before_the_engine_samples_it(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'cancelled-completion')
    try:
        client.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
        position, quaternion = _tip(client)
        moving = steer([position[0] + 1.5, *position[1:]], quaternion, gesture=1)
        latest = steer([position[0] - 1.5, *position[1:]], quaternion, gesture=2)
        loop = live_loop.LiveLoop('test-short-drag-cancel', quantum=.1, max_seconds=4., intent=moving, seq=1)
        assert loop.post(seq=3, intent=latest)
        assert not loop.post(seq=2, intent={**moving, 'finishGesture': True})
        assert loop.post(seq=4, intent={**latest, 'finishGesture': True})
        assert not loop.post(seq=5, intent=moving)
        assert loop.post(seq=5, intent=None)
        held = client.held
        args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'],
                'expectedEpisodeId': held['branchId'], 'practiceHistory': 'selected', 'viewBase': held['viewToken']}
        display = Display(client)
        display.loop = loop
        summary = loop.run(client.session, args, display.make_request, display.emit)
        assert summary['reason'] == 'Hold released.' and not summary['quanta'] and not summary['idle']
        assert summary['stateId'] == held['view']['stateId']
        assert _tip(client)[0] == position
    finally:
        client.session.close()


def test_motion_release_keeps_apply_at_the_engine_pose_despite_display_lag(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'stationary')
    try:
        client.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
        position, quaternion = _tip(client)
        target = [position[0] + 6, *position[1:]]
        motion = steer(target, quaternion, apply=True, gesture=1)
        stationary = {'kind': 'steer', 'slot': 'right', 'holdPosition': True, 'apply': True, 'gesture': 2}
        summary, _ = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': motion},
                                       {'quantum': 3, 'seq': 2, 'intent': stationary},
                                       {'quantum': 6, 'seq': 3, 'intent': None}], quantum=.1, delay=lambda _: 3)
        assert summary['reason'] == 'Hold released.'
        assert [row['inputSeq'] for row in summary['quanta']] == [1, 1, 1, 2, 2, 2]
        engine = client.session.surgical_sessions[client.case_hash][1]
        rows = engine.history[-6:]
        moving_tip = rows[2]['action']['path'][0]['position']
        assert moving_tip[0] > position[0]
        for row in rows[3:]:
            assert row['action']['operation'] == 'apply'
            assert row['action']['path'][0]['position'] == moving_tip
    finally:
        client.session.close()


def test_a_stale_release_cannot_stop_newer_input_and_a_current_release_ends_pacing(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'paced-release')
    try:
        client.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
        position, quaternion = _tip(client)
        first = steer([position[0] + 2, *position[1:]], quaternion)
        latest = steer([position[0], position[1] + 2, position[2]], quaternion, apply=True)
        loop = live_loop.LiveLoop('loop-test', quantum=.1, max_seconds=1., intent=first, seq=1)
        display = Display(client)
        display.loop = loop

        def emit(payload):
            display.emit(payload)
            assert loop.post(ack=payload['reply']['viewToken'])
            if payload['quantum'] == 0:
                assert loop.post(seq=3, intent=latest)
                assert not loop.post(seq=2, intent=None)
            else:
                assert loop.post(seq=4, intent=None)
                assert not loop.post(seq=5, intent=first)

        held = client.held
        args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'],
                'expectedEpisodeId': held['branchId'], 'practiceHistory': 'selected', 'viewBase': held['viewToken']}
        summary = loop.run(client.session, args, display.make_request, emit)
        assert summary['reason'] == 'Hold released.'
        assert [(row['inputSeq'], row['operation']) for row in summary['quanta']] == [(1, 'move'), (3, 'apply')]
        assert summary['quanta'][1]['startS'] >= .1 - 1e-3
        assert summary['stateId'] == client.held['view']['stateId']
    finally:
        client.session.close()


def test_only_declared_cutting_dwell_can_continue_a_partial_apply():
    apply = {'operation': 'apply'}
    dwell = {'status': 'partial', 'reasonCode': 'TISSUE_ASPIRATION_IN_PROGRESS', 'events': [{'kind': 'cusa_contact_dwell'}]}
    assert live_loop._cutting_dwell(apply, dwell)
    assert not live_loop._cutting_dwell({'operation': 'move'}, dwell)
    assert not live_loop._cutting_dwell(apply, {**dwell, 'reasonCode': 'PROTECTED_STRUCTURE'})
    assert not live_loop._cutting_dwell(apply, {**dwell, 'events': [{'kind': 'contact_stop'}]})


def test_steering_preserves_the_integer_revision_of_a_frazier_apply():
    from resectionlab import surgical_suction_traction as suction
    from test_surgical_suction_traction import engage, run, scene

    engine = SurgicalEngine(scene())
    run(engine, [{'slot': 'left', 'operation': 'configure', 'clockRevision': 1},
                 {'slot': 'left', 'operation': 'configure', 'steppingRevision': 2, 'worldClockHz': 40},
                 *engage()[:2]])
    quaternion = engine.state['slots']['left']['quaternion']
    intent = {**steer([14., 14., 6.6], quaternion, apply=True, speedMmPerSecond=15.), 'slot': 'left',
              'parameters': {'aspiration': .5, suction.SHIFT_REVISION_PARAMETER: 1}}
    admitted = live_loop.validate_intent(wire(intent))
    outcomes = []
    for _ in range(2):
        action = live_loop.quantum_action(engine.state['slots']['left'], admitted, .2)
        assert type(action['parameters'][suction.SHIFT_REVISION_PARAMETER]) is int
        outcomes.append(engine.step(action))
    assert all(outcome['status'] == 'accepted' for outcome in outcomes)
    assert any(event['kind'] == 'suction_hold_created' for outcome in outcomes for event in outcome['events'])


@pytest.fixture
def grip_client(tmp_path, monkeypatch):
    from resectionlab import surgical_practice
    from resectionlab.core import CaseData, SourceRef
    from resectionlab.imaging import save_case
    from resectionlab.surgical_scene import from_case
    from test_surgical_suction_traction import engage, run, scene

    coupon = scene()
    case = CaseData(case_id='frazier-live-control', mri=coupon.labels.astype('float32'), affine=coupon.affine,
                    frame='RAS+', compartments={row['name']: coupon.labels == row['id'] for row in coupon.regions},
                    source_refs=(SourceRef(source_id='frazier-live-control', uri='synthetic://resectionlab/frazier-live-control',
                                           native_frame='RAS+', license='CC0-1.0', provenance='simulated'),),
                    metadata={'surgical_properties': coupon.properties})
    engine = SurgicalEngine(from_case(case, coupon.regions))
    run(engine, [{'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2, 'worldClockHz': 40},
                 *engage(1.), {'slot': 'left', 'operation': 'deactivate', 'duration': .1}])
    record = {'mapping': coupon.regions, 'branchId': 'base', 'position': len(engine.actions),
              'branches': {'base': engine.snapshot()}, 'parents': {'base': None}}
    monkeypatch.setitem(surgical_practice.CONTROLS, case.semantic_hash,
                        (engine.scene.identity, surgical_practice.model_hash(record['branches']['base'])))
    package = tmp_path / 'grip.ressectionlab'
    save_case(case, package, artifacts={'surgical_toolbox': record})
    client = open_client(package, tmp_path / 'grip-cache')
    try:
        yield client
    finally:
        client.session.close()


def grip_intent(client):
    from resectionlab.surgical_suction_traction import SHIFT_REVISION_PARAMETER

    hand = client.held['view']['slots']['left']
    x, y, z = hand['position']
    return steer([x, y, z - .5], hand['quaternion'], kind='grip', slot='left', speedMmPerSecond=1.25,
                 parameters={'aspiration': 1., SHIFT_REVISION_PARAMETER: 1})


def test_grip_deforms_tissue_and_records_deactivation_before_save_and_reopen(grip_client, tmp_path):
    client = grip_client
    summary, display = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': grip_intent(client)},
                                         {'quantum': 5, 'seq': 2, 'intent': None}], quantum=.1)
    assert summary['reason'] == 'Hold released.' and summary['gripNeutralized']
    assert [row['operation'] for row in summary['quanta']] == ['activate', 'move', 'move', 'move', 'move', 'deactivate']
    assert all(row['neutralCheckMs'] > 0 for row in summary['quanta'][:-1])
    engine = client.session.surgical_sessions[client.case_hash][1]
    history = engine.history[-6:]
    assert any(event['kind'] == 'suction_hold_created' for event in history[0]['events'])
    assert any(event['kind'] == 'suction_hold_released' and event['reason'] == 'vacuum-off' for event in history[-1]['events'])
    moves = [event for row in history[1:5] for event in row['events'] if event['kind'] == 'tissue_reaction_estimate']
    assert len(moves) == 4 and max(event['magnitudeN'] for event in moves) > .001
    assert live_loop._neutral_grip(engine, 'left') and not client.held['view']['slots']['left']['active']
    assert display.shown[-1]['operation'] == 'deactivate' and client.held['view']['stateId'] == summary['stateId']
    saved = tmp_path / 'grip-child.ressectionlab'
    request(client.session, 'saveCase', caseHash=client.case_hash, path=str(saved))
    fresh = BridgeSession(tmp_path / 'grip-fresh')
    try:
        h = request(fresh, 'loadCase', path=str(saved))['caseHash']
        reopened = request(fresh, 'surgicalRehearsal', caseHash=h, command='inspect', practiceHistory='selected')
        assert reopened['view']['stateId'] == summary['stateId']
        assert live_loop._neutral_grip(fresh.surgical_sessions[h][1], 'left')
    finally:
        fresh.close()


def test_grip_refuses_a_proposed_pose_without_checked_release_and_neutralizes_the_prior_pose(grip_client, monkeypatch):
    client = grip_client
    before_z = client.held['view']['slots']['left']['position'][2]
    validate = SurgicalEngine._validate

    def reject_unsafe_release(engine, action):
        if action['operation'] == 'deactivate' and engine.state['slots']['left']['position'][2] < before_z - .05:
            raise ValueError('SHAFT_COLLISION_AFTER_RELEASE')
        return validate(engine, action)

    monkeypatch.setattr(SurgicalEngine, '_validate', reject_unsafe_release)
    summary, _ = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': grip_intent(client)}], quantum=.1)
    assert summary['gripNeutralized'] and 'SHAFT_COLLISION_AFTER_RELEASE' in summary['reason']
    assert [row['operation'] for row in summary['quanta']] == ['activate', 'deactivate']
    assert client.held['view']['slots']['left']['position'][2] == before_z


def test_grip_lease_cannot_be_renewed_by_old_or_other_hand_input(grip_client):
    client = grip_client
    intent = grip_intent(client)
    elapsed = [0.]
    loop = live_loop.LiveLoop('test-grip', quantum=.1, max_seconds=1., seq=1, intent=intent,
                             clock=lambda: time.monotonic() + elapsed[0])
    display = Display(client)
    display.loop = loop

    def emit(payload):
        display.emit(payload)
        assert loop.post(ack=payload['reply']['viewToken'])
        if payload['operation'] == 'activate':
            assert not loop.post(seq=2, intent={**intent, 'slot': 'right'})
            assert not loop.post(seq=1, intent=None)
            elapsed[0] += live_loop.GRIP_LEASE_S + .01
            assert not loop.post(seq=2, intent=intent)

    held = client.held
    args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'], 'expectedEpisodeId': held['branchId'],
            'practiceHistory': 'selected', 'viewBase': held['viewToken']}
    summary = loop.run(client.session, args, display.make_request, emit)
    assert summary['reason'] == 'Grip input expired.' and summary['gripNeutralized']
    assert [row['operation'] for row in summary['quanta']] == ['activate', 'deactivate']
    assert not client.held['view']['slots']['left']['active']


@pytest.mark.parametrize('hold_position', [False, True])
def test_stationary_grip_records_release_when_live_input_stops(grip_client, monkeypatch, hold_position):
    client = grip_client
    held = client.held
    intent = grip_intent(client)
    start_tip = held['view']['slots']['left']['position'][:]
    if hold_position:
        del intent['target']
        intent['holdPosition'] = True
    else:
        intent['target']['position'] = start_tip
    clock = [0.]
    loop = live_loop.LiveLoop('test-grip-stationary', quantum=.1, max_seconds=4., seq=1, intent=intent,
                             clock=lambda: clock[0])
    display = Display(client)
    display.loop = loop

    def advance_wall(seconds):
        clock[0] += seconds

    def emit(payload):
        display.emit(payload)
        assert loop.post(ack=payload['reply']['viewToken'])

    monkeypatch.setattr(loop._cond, 'wait', advance_wall)
    args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'], 'expectedEpisodeId': held['branchId'],
            'practiceHistory': 'selected', 'viewBase': held['viewToken']}
    summary = loop.run(client.session, args, display.make_request, emit)

    assert summary['wallSeconds'] == pytest.approx(live_loop.GRIP_LEASE_S)
    assert summary['reason'] == 'Grip input expired.' and summary['gripNeutralized']
    quanta = summary['quanta']
    assert len(quanta) > 2 and all(row['status'] == 'accepted' for row in quanta)
    assert (quanta[0]['operation'], quanta[-1]['operation']) == ('activate', 'deactivate')
    assert all(row['operation'] == 'move' for row in quanta[1:-1])
    engine = client.session.surgical_sessions[client.case_hash][1]
    history = engine.history[-len(quanta):]
    assert any(event['kind'] == 'suction_hold_created' for event in history[0]['events'])
    assert all(row['action']['path'][-1]['position'] == start_tip for row in history[1:-1])
    assert any(event['kind'] == 'suction_hold_released' and event['reason'] == 'vacuum-off' for event in history[-1]['events'])
    assert live_loop._neutral_grip(engine, 'left') and client.held['view']['stateId'] == engine.state_id


@pytest.mark.parametrize('mode', ['release', 'release-with-stale-ack', 'release-fallback', 'timeout', 'terminal-timeout',
                                  'unload', 'cancel-during-drain'])
def test_grip_neutralizes_before_ordered_terminal_display_drain(grip_client, monkeypatch, mode):
    client = grip_client
    held = client.held
    clock = [0.]
    loop = live_loop.LiveLoop('terminal-drain', quantum=.1, max_seconds=2., seq=1, intent=grip_intent(client),
                             clock=lambda: clock[0])
    display = Display(client)
    display.loop = loop
    waits = []

    def emit(payload):
        display.emit(payload)
        if payload['operation'] == 'activate':
            if mode == 'unload':
                assert loop.post(stop='Practice closed', ack='stale')
            elif mode in ('release-fallback', 'cancel-during-drain'):
                assert loop.post(stop=live_loop.HOLD_RELEASED)
            else:
                assert loop.post(seq=2, intent=None, ack='stale' if mode == 'release-with-stale-ack' else None)
        else:
            assert waits and waits[0] > 3.
            assert not loop.post(ack=display.shown[0]['reply']['viewToken'])  # Late duplicate of the earlier frame.
            if mode != 'terminal-timeout':
                assert loop.post(ack=payload['reply']['viewToken'])

    def wait_for_fence(budget):
        engine = client.session.surgical_sessions[client.case_hash][1]
        assert live_loop._neutral_grip(engine, 'left')
        assert engine.history[-1]['action']['operation'] == 'deactivate'
        if mode == 'cancel-during-drain':
            assert len(display.shown) == 1
            waits.append(.1)
            clock[0] += .1
            loop.stop('Superseded by cancel')
        elif mode == 'timeout' or len(display.shown) == 2:
            waits.append(budget)
            clock[0] += budget
        else:
            waits.append(6.5)
            clock[0] += 6.5
            assert 3. < waits[0] < budget and len(display.shown) == 1
            assert loop.post(ack=display.shown[0]['reply']['viewToken'])

    monkeypatch.setattr(loop._cond, 'wait', wait_for_fence)
    args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'], 'expectedEpisodeId': held['branchId'],
            'practiceHistory': 'selected', 'viewBase': held['viewToken']}
    summary = loop.run(client.session, args, lambda index: _Request(f'drain:{index}'), emit)

    assert summary['gripNeutralized'] is True
    assert [row['operation'] for row in summary['quanta']] == ['activate', 'deactivate']
    receipt = summary['display']
    assert receipt['ackTimeoutSeconds'] == live_loop.FINAL_ACK_WAIT_S
    if mode in ('release', 'release-with-stale-ack', 'release-fallback'):
        assert waits == [6.5] and len(display.shown) == 2
        assert receipt['status'] == 'acknowledged' and receipt['reason'] is None and receipt['pending'] is None
        assert client.held['view']['stateId'] == summary['stateId']
        return
    assert len(display.shown) == (2 if mode == 'terminal-timeout' else 1)
    pending = {key: display.shown[-1][key] for key in ('quantum', 'stateId')}
    status = 'timeout' if mode.endswith('timeout') else 'interrupted'
    assert receipt['status'] == status and receipt['pending'] == pending
    assert receipt['reason'] == {'unload': 'Practice closed', 'cancel-during-drain': 'Superseded by cancel'}.get(mode, 'LIVE_DISPLAY_ACK_TIMEOUT')
    if mode == 'unload':
        assert not waits
    if mode == 'timeout':
        assert waits == [live_loop.FINAL_ACK_WAIT_S]
    if mode == 'terminal-timeout':
        assert waits == [6.5, live_loop.FINAL_ACK_WAIT_S]
    if mode == 'cancel-during-drain':
        assert waits == [.1] and summary['reason'] == 'Hold released.'
    recovered = request(client.session, 'surgicalRehearsal', caseHash=client.case_hash, command='inspect',
                        viewBase='', practiceHistory='selected')
    assert recovered['view']['stateId'] == summary['stateId'] and not recovered['view']['slots']['left']['active']
    assert recovered['branchId'] == held['branchId'] and 'viewDelta' not in recovered


def test_grip_reserves_the_last_action_to_deactivate(grip_client, monkeypatch):
    from resectionlab import surgical_engine
    client = grip_client
    engine = client.session.surgical_sessions[client.case_hash][1]
    monkeypatch.setattr(surgical_engine, 'MAX_STEPS', len(engine.actions) + 2)
    summary, _ = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': grip_intent(client)}], quantum=.1)
    assert summary['gripNeutralized'] and 'action limit' in summary['reason']
    assert [row['operation'] for row in summary['quanta']] == ['activate', 'deactivate']


def test_grip_rejects_stale_episode_and_does_not_neutralize_an_existing_latch(grip_client):
    client = grip_client
    source = client.held
    intent = grip_intent(client)
    loop = live_loop.LiveLoop('grip-stale', quantum=.1, max_seconds=1., intent=intent, real_time=False)
    args = {'caseHash': client.case_hash, 'expectedStateId': source['view']['stateId'], 'expectedEpisodeId': 'other',
            'practiceHistory': 'selected', 'viewBase': source['viewToken']}
    with pytest.raises(ValueError, match='LIVE_GRIP_STALE'):
        loop.run(client.session, args, _Request, lambda _: None)

    prior = client.step({'slot': 'left', 'operation': 'activate', 'duration': .1, 'parameters': {'aspiration': .5}})
    args.update(expectedEpisodeId=prior['branchId'], expectedStateId=prior['view']['stateId'])
    with pytest.raises(ValueError, match='LIVE_GRIP_UNAVAILABLE'):
        loop.run(client.session, args, _Request, lambda _: None)
    engine = client.session.surgical_sessions[client.case_hash][1]
    assert engine.state['slots']['left']['active'] and engine.state_id == prior['view']['stateId']


def test_grip_neutralizes_if_the_display_stream_raises(grip_client):
    client = grip_client
    intent = grip_intent(client)
    loop = live_loop.LiveLoop('grip-stream-lost', quantum=.1, max_seconds=1., intent=intent, real_time=False)
    held = client.held
    args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'], 'expectedEpisodeId': held['branchId'],
            'practiceHistory': 'selected', 'viewBase': held['viewToken']}

    def broken(_):
        raise RuntimeError('Viewer detached')

    def make_request(index):
        return _Request(f'grip:{index}')

    with pytest.raises(RuntimeError, match='Viewer detached'):
        loop.run(client.session, args, make_request, broken)
    engine = client.session.surgical_sessions[client.case_hash][1]
    assert live_loop._neutral_grip(engine, 'left')
    assert [row['action']['operation'] for row in engine.history[-2:]] == ['activate', 'deactivate']


@pytest.mark.parametrize('failure', [None, 'cancelled', 'after committed move', 'display failed'])
def test_checked_release_uses_only_the_committed_grip_parent(grip_client, monkeypatch, failure):
    client = grip_client
    shown = client.held
    session = client.session
    checked_ids, releases, solver_calls = [], [], []
    injected = False

    class CancelCommit(_Request):
        def begin_commit(self):
            self.cancel()
            return super().begin_commit()

    def make_request(index):
        nonlocal injected
        if failure == 'cancelled' and index == 1 and not injected:
            injected = True
            return CancelCommit('cancel-move-at-commit')
        return _Request(f'grip:{index}')

    loop = live_loop.LiveLoop('release-reuse', quantum=.1, max_seconds=2., intent=grip_intent(client),
                              seq=1, script=[{'quantum': 3, 'seq': 2, 'intent': None}], real_time=False)
    args = {'caseHash': client.case_hash, 'expectedStateId': shown['view']['stateId'],
            'expectedEpisodeId': shown['branchId'], 'practiceHistory': 'selected', 'viewBase': shown['viewToken']}

    ordinary_step = SurgicalEngine.step

    def count_neutral_solves(engine, action, **kwargs):
        result = ordinary_step(engine, action, **kwargs)
        if action['operation'] == 'deactivate':
            solver_calls.append(result['stateId'])
        return result

    ordinary_quiet = surgical_bridge._quiet_step

    def quiet(session, args, identity, record, engine, entry, outcome, assemble):
        nonlocal injected
        if failure == 'after committed move' and engine.actions[-1]['operation'] == 'move' and not injected:
            injected = True
            raise RuntimeError(failure)
        return ordinary_quiet(session, args, identity, record, engine, entry, outcome, assemble)

    take_checked = loop._take_checked_grip_release

    def check_ownership(engine, state_id, action):
        candidate = loop._checked_grip_release
        assert candidate is not None and candidate.parent is engine
        assert not candidate.engine.actions and not candidate.engine.history
        assert take_checked(engine, 'stale', action) is None
        assert take_checked(engine, state_id, {**action, 'duration': .15}) is None
        assert take_checked(engine.fork(), state_id, action) is None
        assert loop._checked_grip_release is candidate
        checked_ids.append(candidate.before_id)
        result = take_checked(engine, state_id, action)
        releases.append(result[1]['stateId'])
        assert take_checked(engine, state_id, action) is None
        return result

    def emit(payload):
        if failure == 'display failed' and payload['operation'] == 'activate':
            raise RuntimeError(failure)
        assert loop.post(ack=payload['reply']['viewToken'])

    monkeypatch.setattr(SurgicalEngine, 'step', count_neutral_solves)
    monkeypatch.setattr(surgical_bridge, '_quiet_step', quiet)
    monkeypatch.setattr(loop, '_take_checked_grip_release', check_ownership)
    if failure is None:
        summary = loop.run(session, args, make_request, emit)
        assert summary['reason'] == live_loop.HOLD_RELEASED
    else:
        with pytest.raises((ValueError, RuntimeError), match=failure):
            loop.run(session, args, make_request, emit)

    engine = session.surgical_sessions[client.case_hash][1]
    receipt = engine.history[-1]
    assert live_loop._neutral_grip(engine, 'left') and receipt['action']['operation'] == 'deactivate'
    assert checked_ids == [receipt['stateBefore']]
    assert releases == [receipt['stateAfter']] and solver_calls.count(receipt['stateAfter']) == 1
    assert loop._checked_grip_release is None and 'surgical_live_grip' not in vars(session)


def test_reused_grip_release_still_checks_cancellation_at_commit(grip_client, monkeypatch):
    client = grip_client
    held = client.held
    loop = live_loop.LiveLoop('release-commit-fence', quantum=.1, max_seconds=1., intent=grip_intent(client),
                              seq=1, script=[{'quantum': 1, 'seq': 2, 'intent': None}], real_time=False)
    args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'],
            'expectedEpisodeId': held['branchId'], 'practiceHistory': 'selected', 'viewBase': held['viewToken']}
    take_checked = loop._take_checked_grip_release
    checked_ids = []

    def observe_checked(*args):
        result = take_checked(*args)
        checked_ids.append(result[1]['stateId'])
        return result

    def make_request(index):
        request = _Request(f'grip:{index}')
        if index == 1:
            begin_commit = request.begin_commit

            def cancel_at_commit():
                assert checked_ids  # Cancellation is after adoption, before publication.
                request.cancel()
                return begin_commit()

            request.begin_commit = cancel_at_commit
        return request

    monkeypatch.setattr(loop, '_take_checked_grip_release', observe_checked)
    with pytest.raises(ValueError, match='cancelled'):
        loop.run(client.session, args, make_request, lambda p: loop.post(ack=p['reply']['viewToken']))
    engine = client.session.surgical_sessions[client.case_hash][1]
    assert engine.history[-1]['action']['operation'] == 'activate'
    assert loop._checked_grip_release is None and 'surgical_live_grip' not in vars(client.session)

    retry = request(client.session, 'surgicalRehearsal', **{**args, 'command': 'step',
                    'expectedStateId': engine.state_id, 'viewBase': '',
                    'action': {'slot': 'left', 'operation': 'deactivate', 'duration': .1}})
    assert retry['outcome']['stateId'] == checked_ids[0]


@pytest.mark.parametrize(
    "mode",
    [
        "before-register",
        "before-fence",
        "after-fence",
        "after-publish",
        "failed",
        "activate",
        "soft-stop",
        "expired-release",
        "released-then-stop",
        "released-then-expiry",
        "external-first",
        "external-after",
        "wrong-callback",
        "injected-fence",
    ],
)
def test_terminal_grip_release_publishes_only_committed_quanta(grip_client, mode):
    client = grip_client
    held = client.held
    intent = grip_intent(client)
    start_tip = held["view"]["slots"]["left"]["position"]
    initial_len = len(client.session.surgical_sessions[client.case_hash][1].history)
    offset = [0.0]
    loop = live_loop.LiveLoop(
        "release-race",
        quantum=0.1,
        max_seconds=1.0,
        intent=intent,
        seq=1,
        real_time=mode in ("expired-release", "released-then-expiry"),
        clock=lambda: time.monotonic() + offset[0],
    )
    args = {
        "caseHash": client.case_hash,
        "expectedStateId": held["view"]["stateId"],
        "expectedEpisodeId": held["branchId"],
        "practiceHistory": "selected",
        "viewBase": held["viewToken"],
    }
    ready, posted = threading.Event(), threading.Event()
    entered = False
    request_phase = []
    accepted = []
    original_step = SurgicalEngine.step
    original_quiet = surgical_bridge._quiet_step

    def gate():
        nonlocal entered
        assert not entered
        entered = True
        ready.set()
        assert posted.wait(5)

    def mailbox():
        assert ready.wait(5)
        # The mailbox never sees engine state. A release from an old seq or another slot cannot reach cancellation.
        assert not loop.post(seq=1, intent=None)
        assert not loop.post(seq=2, intent={**intent, "slot": "right"})
        request = loop.current_request
        before = (request.committing, request.cancelled.is_set()) if request else None
        if mode == "external-first":
            assert request.cancel()
            assert loop.post(seq=3, intent=None)
        elif mode == "external-after":
            assert loop.post(seq=3, intent=None)
            assert request.cancel()
        elif mode == "soft-stop":
            loop.stop(live_loop.HOLD_RELEASED)
        elif mode == "expired-release":
            offset[0] += live_loop.GRIP_LEASE_S + 0.01
            assert not loop.post(seq=3, intent=None)
        else:
            assert loop.post(seq=3, intent=None)
            if mode == "released-then-stop":
                loop.stop("display owner left")
            if mode == "released-then-expiry":
                # G-up was valid when posted. Its cause stays the same if the worker wakes after the deadline.
                offset[0] += live_loop.GRIP_LEASE_S + 0.01
        request_phase.append((before, request.cancelled.is_set() if request else None))
        posted.set()

    class GatePublication(dict):
        def __setitem__(self, key, value):
            if not entered and key == client.case_hash and value[1].actions[-1]["operation"] == "move":
                request = loop.current_request
                assert _stock_grip_move_request(request) and request.committing
                assert self[key][1] is not value[1]
                gate()
            return super().__setitem__(key, value)

    def make_request(index):
        if mode == "before-register" and index == 1 and not entered:
            gate()
        request = _Request(f"grip:{index}")
        if index == 1 and mode == "after-fence":
            client.session.surgical_sessions = GatePublication(client.session.surgical_sessions)
        if index == 1 and mode == "wrong-callback":
            foreign = _Request("foreign-check")
            request.check = foreign.check
            assert not _stock_grip_move_request(request)
        if index == 1 and mode == "injected-fence":
            begin = request.begin_commit
            request.begin_commit = lambda: begin()
            assert not _stock_grip_move_request(request)
        return request

    def step(engine, action, **kwargs):
        chosen = "activate" if mode == "activate" else "move"
        if (
            action["operation"] == chosen
            and mode
            in (
                "before-fence",
                "failed",
                "activate",
                "soft-stop",
                "expired-release",
                "released-then-stop",
                "released-then-expiry",
                "external-first",
                "external-after",
                "wrong-callback",
                "injected-fence",
            )
            and not entered
        ):
            # The worker has registered the request. An injected unrelated error still surfaces after cleanup.
            gate()
            if mode == "failed":
                raise RuntimeError("move actually failed")
        return original_step(engine, action, **kwargs)

    def quiet(session, args, identity, record, engine, entry, outcome, assemble):
        if mode == "after-publish" and engine.actions[-1]["operation"] == "move" and not entered:
            gate()
        return original_quiet(session, args, identity, record, engine, entry, outcome, assemble)

    def show(payload):
        accepted.append(payload["stateId"])
        assert loop.post(ack=payload["reply"]["viewToken"])

    thread = threading.Thread(target=mailbox, daemon=True)
    thread.start()
    try:
        with patch.object(SurgicalEngine, "step", step), patch.object(surgical_bridge, "_quiet_step", quiet):
            if mode == "failed":
                with pytest.raises(RuntimeError, match="move actually failed"):
                    loop.run(client.session, args, make_request, show)
                summary = None
            elif mode == "external-first":
                with pytest.raises(ValueError, match="cancelled"):
                    loop.run(client.session, args, make_request, show)
                summary = None
            else:
                summary = loop.run(client.session, args, make_request, show)
    finally:
        thread.join(6)
    assert not thread.is_alive() and len(request_phase) == 1
    expected_kept = mode in (
        "after-fence",
        "after-publish",
        "soft-stop",
        "expired-release",
        "wrong-callback",
        "injected-fence",
    )
    assert (
        request_phase[0]
        == {
            "before-register": (None, None),
            "before-fence": ((False, False), True),
            "failed": ((False, False), True),
            "after-fence": ((True, False), False),
            "activate": ((False, False), False),
            "soft-stop": ((False, False), False),
            "after-publish": ((True, False), False),
            "expired-release": ((False, False), False),
            "released-then-stop": ((False, False), True),
            "released-then-expiry": ((False, False), True),
            "external-first": ((False, False), True),
            "external-after": ((False, False), True),
            "wrong-callback": ((False, False), False),
            "injected-fence": ((False, False), False),
        }[mode]
    )
    engine = client.session.surgical_sessions[client.case_hash][1]
    assert live_loop._neutral_grip(engine, "left")
    assert loop._checked_grip_release is None and loop.current_request is None
    assert loop._grip_move_request is None and loop._grip_cancelled_move is None
    wanted = ["activate", "move", "deactivate"] if expected_kept else ["activate", "deactivate"]
    history = engine.history[initial_len:]
    assert [e["action"]["operation"] for e in history] == wanted
    assert engine.history[-1]["stateBefore"] == engine.history[-2]["stateAfter"]
    delta = math.dist(engine.state["slots"]["left"]["position"], start_tip)
    assert (delta > 0.1) if expected_kept else delta == 0.0
    assert set(accepted) <= {entry["stateAfter"] for entry in history}
    if summary:
        if summary["display"]["status"] == "acknowledged":
            assert accepted[-1] == engine.state_id
        expected_reason = {
            "expired-release": "Grip input expired.",
            "released-then-stop": "display owner left",
        }.get(mode, live_loop.HOLD_RELEASED)
        assert summary["reason"] == expected_reason
        assert summary["gripNeutralized"]
        assert summary["stateId"] == engine.state_id
        expected = (
            "before-step"
            if mode == "before-register"
            else (
                "before-commit"
                if mode in ("before-fence", "released-then-stop", "released-then-expiry", "external-after")
                else None
            )
        )
        assert summary.get("preemptedMotion", {}).get("phase") == expected
        assert [q["operation"] for q in summary["quanta"]] == wanted
        assert [q["stateId"] for q in summary["quanta"]] == [e["stateAfter"] for e in history]


def test_grip_request_atomic_first_cancel_and_commit_fence():
    previous = _Request("already cancelled")
    assert previous.cancel() and previous.cancel()
    assert not previous.cancel_first() and previous.cancel()
    owned = _Request("owned cancellation")
    assert owned.cancel_first() and not owned.cancel_first() and owned.cancel()
    assert _stock_grip_move_request(owned)
    for index in range(24):
        request = _Request(f"commit-race:{index}")
        gate = threading.Barrier(2)
        outcomes = {}

        def commit():
            gate.wait()
            try:
                request.begin_commit()
                outcomes["commit"] = True
            except ValueError:
                outcomes["commit"] = False

        worker = threading.Thread(target=commit, daemon=True)
        worker.start()
        gate.wait()
        outcomes["cancel"] = request.cancel_first()
        worker.join(2)
        assert not worker.is_alive()
        assert outcomes["commit"] != outcomes["cancel"]
        assert request.committing == outcomes["commit"]
        assert request.cancelled.is_set() == outcomes["cancel"]


def test_only_one_grip_request_canceller_can_claim_ownership():
    for index in range(24):
        request = _Request(f"first-cancel-race:{index}")
        ready = threading.Barrier(2)
        external = []

        def stop():
            ready.wait()
            external.append(request.cancel_first())

        worker = threading.Thread(target=stop, daemon=True)
        worker.start()
        ready.wait()
        local = request.cancel_first()
        worker.join(2)
        assert not worker.is_alive() and len(external) == 1 and external[0] != local


def test_grip_request_rejects_foreign_cancellation_methods():
    for method in ("begin_commit", "cancel_first", "_cancel"):
        request = _Request("injected fence")
        setattr(request, method, getattr(_Request("foreign fence"), method))
        assert not _stock_grip_move_request(request)
    request = _Request("foreign cancelled event")
    request.cancelled.set = _Request("foreign").cancelled.set
    assert not _stock_grip_move_request(request)
