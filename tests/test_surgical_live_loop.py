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

