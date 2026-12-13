"""Per-step fixed cost of live practice steps, removed exactly; generated cases only, no patient data.

Each optimisation has a reference path (RESECTIONLAB_REFERENCE_PATHS) and a differential check here:
``scene-check-scope`` (scene metadata proved once per action), ``digest-ledger-cache`` (ledger entry bytes
reused in the state id), ``metrics-counts`` (removed volumes from label counts).
"""
import json

import pytest

from resectionlab import reference_paths, surgical_engine, surgical_scene
from resectionlab.desktop_bridge import BridgeSession

from test_surgical_view_delta import ACTIONS, canonical, inspect, open_client, realism_package, request  # noqa: F401


def reference(monkeypatch, *names):
    stock = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name in names or stock(name))


POSITION = {'slot': 'left', 'operation': 'position', 'duration': .1, 'position': {'preset': 'supine', 'bodyTiltDeg': 15.}}


def stepped(package, tmp_path, name, actions):
    client = open_client(package, tmp_path / name)
    for action in actions:
        client.step(action)
    _, engine, *_ = client.session.surgical_sessions[client.case_hash]
    return client, engine


# --- state ids: the live path against engine.step on a fresh copy with every reference path ----------------

def test_live_state_ids_are_those_of_the_reference_engine_path(realism_package, tmp_path, monkeypatch):
    client, engine = stepped(realism_package, tmp_path, 'live', ACTIONS[:24])
    try:
        recorded = [(row['action'], row['stateBefore'], row['stateAfter'], row['status']) for row in engine.history]
        assert len(recorded) >= 10 and recorded[0][0]['operation'] == 'configure'
        reference(monkeypatch, 'scene-check-scope', 'digest-ledger-cache', 'metrics-counts')
        # The saved endpoint itself (a resume without a stepping declaration), stepped with engine.step.
        plain = BridgeSession(tmp_path / 'plain')
        case_hash = request(plain, 'loadCase', path=str(realism_package))['caseHash']
        request(plain, 'surgicalRehearsal', caseHash=case_hash, command='resumeSavedState', practiceHistory='selected')
        replica = plain.surgical_sessions[case_hash][1].clone()
        # The episode's first recorded action is its stepping declaration; it is replayed like every other.
        for action, before, after, status in recorded:
            assert replica.state_id == before
            out = replica.step(action)
            assert (out['stateId'], out['status']) == (after, status)
            # The metrics a live step returns are the reference metrics of that state.
        assert canonical(replica.metrics()) == canonical(engine.metrics())
        plain.close()
    finally:
        client.session.close()


def test_ledger_entry_bytes_are_reused_only_for_the_very_entries_encoded(realism_package, tmp_path):
    client, live = stepped(realism_package, tmp_path, 'ledger', ACTIONS[:12])
    try:
        assert live.state['observations']
        engine = live.fork()  # A ledger long enough to be encoded entry by entry (over 64 entries).
        engine.state['observations'].extend({'kind': 'test', 'index': n, 'at': [n * .5, -0., 1e-9]} for n in range(80))
        value = {'scene': engine.scene.identity, 'state': engine.state}
        expected = surgical_engine._owned_digest_reference(value)
        surgical_engine._ledger_digest_bytes.clear()
        with surgical_engine._ledger_digest_scope():
            assert surgical_engine._chunked_owned_digest(value) == expected  # Encodes and caches every entry.
            fork = engine.fork()
            fork.state['observations'].append({'kind': 'test-entry', 'value': 1.5})
            forked = {'scene': engine.scene.identity, 'state': fork.state}
            assert surgical_engine._chunked_owned_digest(forked) == surgical_engine._owned_digest_reference(forked)
            # Equal but distinct entry objects are encoded again, never matched by value.
            clone = engine.clone()
            clone.state['observations'][0] = {**clone.state['observations'][0], 'result': 'edited'}
            cloned = {'scene': engine.scene.identity, 'state': clone.state}
            assert surgical_engine._chunked_owned_digest(cloned) == surgical_engine._owned_digest_reference(cloned)
            assert surgical_engine._chunked_owned_digest(value) == expected
        # Outside a live step the cache is not consulted.
        assert not surgical_engine._ledger_digest_active.get()
    finally:
        client.session.close()


def test_ledger_digest_cache_can_be_owned_by_one_writer_scope():
    value = {'scene': '', 'state': {'observations': [{'index': i} for i in range(80)]}}
    first_cache, second_cache = {}, {}
    with surgical_engine._ledger_digest_scope(first_cache):
        original = surgical_engine._chunked_owned_digest(value)
        assert original == surgical_engine._owned_digest_reference(value)
    value['state']['observations'][0]['index'] = -1
    with surgical_engine._ledger_digest_scope(second_cache):
        changed = surgical_engine._chunked_owned_digest(value)
        assert changed != original
        assert changed == surgical_engine._owned_digest_reference(value)
    assert first_cache and second_cache


def test_count_based_removed_volumes_equal_the_per_cell_sums(realism_package, tmp_path, monkeypatch):
    client, engine = stepped(realism_package, tmp_path, 'metrics', ACTIONS)
    try:
        assert engine.state['removed']
        fast = engine.metrics()
        reference(monkeypatch, 'metrics-counts')
        assert json.dumps(fast) == json.dumps(engine.metrics())  # Same values, types and key order.
        for lacerated in (frozenset(), frozenset(engine.state['removed'][::3])):
            monkeypatch.setattr(reference_paths, 'use_reference', lambda name: False)
            got = surgical_engine._removal_volumes(engine, lacerated)
            reference(monkeypatch, 'metrics-counts')
            assert json.dumps(got) == json.dumps(surgical_engine._removal_volumes(engine, lacerated))
        empty = engine.fork()
        empty.state['removed'] = []
        monkeypatch.setattr(reference_paths, 'use_reference', lambda name: False)
        assert surgical_engine._removal_volumes(empty, frozenset()) == ({}, 0)
        assert type(surgical_engine._removal_volumes(empty, frozenset())[1]) is int
    finally:
        client.session.close()


# --- scene metadata: proved once per action, still caught before use ---------------------------------------

def test_a_scene_is_proved_once_per_scope_and_an_edit_inside_it_still_fails(realism_package, tmp_path):
    client, engine = stepped(realism_package, tmp_path, 'scope', ACTIONS[:2])
    scene = engine.scene
    try:
        calls = []
        stock = surgical_scene.SurgicalScene._metadata_proof

        def counted(self, value):
            calls.append(self)
            return stock(self, value)
        surgical_scene.SurgicalScene._metadata_proof = counted
        try:
            with surgical_scene.metadata_scope():
                for _ in range(5):
                    scene.require_cache_source()
            assert len(calls) == 2  # The first check and the exit.
            calls.clear()
            # An edit by code inside the scope fails at its exit.
            with pytest.raises(ValueError, match='Source scene changed'):
                with surgical_scene.metadata_scope():
                    scene.require_cache_source()
                    scene.source['changedInsideScope'] = True
                    scene.require_cache_source()
            del scene.source['changedInsideScope']
            # An edit by a callback is caught at the boundary before it runs or at the next check after it.
            with surgical_scene.metadata_scope():
                scene.require_cache_source()
                scene.require_cache_source()
                surgical_scene.metadata_scope_boundary()
                scene.source['changedByCallback'] = True
                with pytest.raises(ValueError, match='Source scene changed'):
                    scene.require_cache_source()
                del scene.source['changedByCallback']
        finally:
            surgical_scene.SurgicalScene._metadata_proof = stock
    finally:
        client.session.close()


def test_a_step_with_a_foreign_check_edit_is_refused_before_the_source_is_used(realism_package, tmp_path):
    client, engine = stepped(realism_package, tmp_path, 'callback', ACTIONS[:2])
    try:
        fresh = engine.clone()
        before = fresh.snapshot()
        edits = []

        def check():
            if not edits:
                edits.append(True)
                fresh.scene.source['editedDuringAction'] = True
        with pytest.raises(ValueError, match='Source scene changed'):
            fresh.step(inspect(.3), check=check)
        assert fresh.snapshot() == before
        del fresh.scene.source['editedDuringAction']
        assert fresh.step(inspect(.1))['status'] == 'accepted'
    finally:
        client.session.close()
