"""The live transaction and the loop-wide scene proof (surgical_bridge.LiveTransaction, surgical_scene.
metadata_checkpoint, SurgicalEngine.step_detached) on a generated case; no patient data.

Each replaced path stays selectable: ``live-transaction`` (every quantum a full bridge request with fork and step)
and ``live-metadata-chain`` (scene metadata proved per action). The state id after every quantum, the recorded
history, every shown reply and the loop summary are those of the reference selection.
"""
import json
import re

import pytest

from resectionlab import reference_paths, surgical_bridge, surgical_scene
from resectionlab.desktop_bridge import _Request

from test_surgical_live_loop import ADVANCE, APPLY, prepared, run_loop
from test_surgical_view_delta import canonical, realism_package  # noqa: F401

SCRIPT = [{'quantum': 0, 'seq': 1, 'intent': ADVANCE}, {'quantum': 5, 'seq': 2, 'intent': APPLY},
          {'quantum': 9, 'seq': 3, 'intent': ADVANCE}, {'quantum': 14, 'seq': 4, 'intent': None}]
REFERENCE = ('live-transaction', 'live-metadata-chain')


def plain(value):
    """JSON text without the per-session random episode id and view-token prefix."""
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    return re.sub(r'vd1:[0-9a-f]+', 'vd1:*', re.sub(r'practice-[0-9a-f-]{36}', 'practice-*', text))


def select(monkeypatch, names):
    stock = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name in names or stock(name))


def run(package, directory, monkeypatch, names, quantum=.025, delay=lambda n: 0):
    select(monkeypatch, names)
    client = prepared(package, directory)
    calls = []
    stock_step = surgical_bridge.live_transaction_step

    def counted(*args, **kwargs):
        result = stock_step(*args, **kwargs)
        calls.append(result is not None)
        return result
    monkeypatch.setattr(surgical_bridge, 'live_transaction_step', counted)
    try:
        summary, display = run_loop(client, SCRIPT, quantum=quantum, delay=delay)
        _, engine, record, *_ = client.session.surgical_sessions[client.case_hash]
        history = [(row['stateBefore'], row['stateAfter'], row['status']) for row in engine.history]
        shown = [plain(canonical(payload['reply'])) for payload in display.shown]
        return summary, history, shown, calls, plain(record['timeline'])
    finally:
        client.session.close()
        monkeypatch.undo()


@pytest.mark.parametrize('quantum', [.025, .05])
def test_transaction_quanta_equal_the_reference_requests(realism_package, tmp_path, monkeypatch, quantum):
    fast = run(realism_package, tmp_path / 'fast', monkeypatch, (), quantum)
    slow = run(realism_package, tmp_path / 'slow', monkeypatch, REFERENCE, quantum)
    summary, history, shown, calls, timeline = fast
    assert len(summary['quanta']) == 14 and all(row['status'] == 'accepted' for row in summary['quanta'])
    # Every quantum after the first ran as a transaction; the reference ran none.
    assert calls and all(calls) and len(calls) == 13 and slow[3] == []
    assert [row['stateId'] for row in summary['quanta']] == [row['stateId'] for row in slow[0]['quanta']]
    assert history == slow[1] and timeline == slow[4]
    assert shown == slow[2] and len(shown) >= 3
    strip = ('quanta', 'shown', 'wallSeconds')
    assert plain(canonical({k: v for k, v in summary.items() if k not in strip})) == \
        plain(canonical({k: v for k, v in slow[0].items() if k not in strip}))
    # The final outcome is step's, metrics included, in step's key order.
    assert list(summary['outcome']) == list(slow[0]['outcome']) and 'metrics' in summary['outcome']


def test_skipped_states_still_compose_and_metrics_are_those_of_step(realism_package, tmp_path, monkeypatch):
    fast = run(realism_package, tmp_path / 'fast', monkeypatch, (), .025, delay=lambda n: n % 3)
    slow = run(realism_package, tmp_path / 'slow', monkeypatch, REFERENCE, .025, delay=lambda n: n % 3)
    assert fast[2] == slow[2] and fast[1] == slow[1]


def test_step_detached_is_fork_and_step_and_leaves_the_engine(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'detached')
    try:
        _, engine, *_ = client.session.surgical_sessions[client.case_hash]
        before = engine.state_id
        action = {'slot': 'right', 'operation': 'move', 'duration': .025,
                  'path': [{'position': list(engine.state['slots']['right']['position']),
                            'quaternion': list(engine.state['slots']['right']['quaternion'])}]}
        action['path'][0]['position'][2] -= .125
        successor, outcome = engine.step_detached(action, before_state_id=before)
        assert engine.state_id == before and len(successor.actions) == len(engine.actions) + 1
        reference = engine.fork()
        expected = reference.step(action)
        assert successor.state_id == reference.state_id == outcome['stateId'] == expected['stateId']
        completed = engine.committed_outcome(successor, outcome)
        assert json.dumps(completed, sort_keys=False, default=str) == json.dumps(expected, sort_keys=False, default=str)
        assert successor.history[-1] == reference.history[-1]
    finally:
        client.session.close()


@pytest.mark.parametrize('names', [(), REFERENCE])
def test_a_scene_edit_during_a_loop_fails_before_the_next_publication(realism_package, tmp_path, monkeypatch, names):
    select(monkeypatch, names)
    client = prepared(realism_package, tmp_path / 'edit')
    try:
        scene = client.session.surgical_sessions[client.case_hash][1].scene
        from test_surgical_live_loop import Display
        from resectionlab import surgical_live_loop as live_loop
        display = Display(client)
        loop = live_loop.LiveLoop('edit', quantum=.025, max_seconds=8., intent=ADVANCE, seq=1, real_time=False,
                                  script=SCRIPT[1:])
        display.loop = loop
        held = client.held

        def make_request(index):
            if index == 4:
                scene.source['editedDuringLoop'] = True  # an unversioned edit between quanta
            return display.make_request(index)
        args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'],
                'expectedEpisodeId': held['branchId'], 'practiceHistory': 'selected', 'viewBase': held['viewToken']}
        with pytest.raises(ValueError, match='Source scene changed'):
            loop.run(client.session, args, make_request, display.emit)
        # No quantum after the edit was published.
        assert all(payload['quantum'] < 4 for payload in display.shown)
        del scene.source['editedDuringLoop']
    finally:
        client.session.close()


def test_checkpoint_keeps_the_proof_and_reproves_only_answered_scenes(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'chain')
    scene = client.session.surgical_sessions[client.case_hash][1].scene
    calls = []
    stock = surgical_scene.SurgicalScene._metadata_proof

    def counted(self, value):
        calls.append(self)
        return stock(self, value)
    surgical_scene.SurgicalScene._metadata_proof = counted
    try:
        with surgical_scene.metadata_scope():
            scene.require_cache_source()          # proved
            surgical_scene.metadata_checkpoint()  # not answered since: nothing to prove
            for _ in range(3):
                scene.require_cache_source()      # answered from the kept proof
            surgical_scene.metadata_checkpoint()  # proved again, kept
            scene.require_cache_source()
        assert len(calls) == 3                    # first check, checkpoint, scope exit
        surgical_scene.metadata_checkpoint()      # outside a scope: nothing
        assert len(calls) == 3
    finally:
        surgical_scene.SurgicalScene._metadata_proof = stock
        client.session.close()
    _ = _Request
