"""The live simulation loop (surgical_live_loop) on a generated case; no patient data.

Quanta are ordinary live steps: the recorded actions replay through ``SurgicalEngine.step`` to the same state
ids, a scripted run is deterministic, the shown states reconstruct the full view of the newest state for any
pattern of skipped states, and no other request ever runs while a quantum does.
"""
import json
import random
import threading
import time

import pytest

from resectionlab import surgical_live_loop as live_loop, surgical_bridge
from resectionlab.desktop_bridge import BridgeRuntime, BridgeSession, _Request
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
    for bad in ({**good, 'speedMmPerSecond': 16.}, {**good, 'angularDegPerSecond': 61.}, {**good, 'apply': 1},
                {**good, 'pivot': [0, 0]}, {**good, 'gesture': 1.5}, {k: v for k, v in good.items() if k != 'target'},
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
    assert loop.post(seq=3, intent=None)
    assert not loop.post(seq=4, intent=initial)
    assert loop.post(ack='end')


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
