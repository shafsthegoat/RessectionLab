"""Step zero of December 10: one id per committed state for sole writers, step metrics only when asked, and the
scene metadata proved once per prepared scene. Generated scenes only; every change keeps every state id."""
import pytest

from resectionlab import reference_paths, surgical_engine as se
from resectionlab.surgical_engine import SurgicalEngine

from test_surgical_field_records import ACTIONS, IRRIGATE, coupon_actions, glioma_engine, pial_coupon_engine


def fresh_id(engine):
    """The id hashed now, whatever is kept."""
    held = engine.__dict__.pop('_committed_identity', None)
    try:
        return engine.state_id
    finally:
        if held is not None:
            engine.__dict__['_committed_identity'] = held


def run(engine, actions):
    rows = []
    for action in actions:
        outcome = engine.step(action)
        rows.append((outcome['status'], outcome['stateId'], 'metrics' in outcome))
        assert engine.state_id == fresh_id(engine) == outcome['stateId']
    return rows, [dict(row) for row in engine.history]


@pytest.mark.parametrize('make, actions', [(glioma_engine, [*ACTIONS[:-2], *IRRIGATE, *ACTIONS[-2:]]),
                                           (pial_coupon_engine, coupon_actions())], ids=['checkpoint-laws', 'integrated'])
def test_replay_scope_keeps_every_id_history_and_state(make, actions):
    reference_rows, reference_history = run(make(), actions)
    engine = make()
    with se.replaying():
        rows, history = run(engine, actions)
        kept = engine.__dict__['_committed_identity']
        assert kept[0] is engine.state and kept[1] == engine.state_id
    assert [r[:2] for r in rows] == [r[:2] for r in reference_rows]
    assert history == reference_history
    # Accepted outcomes leave out the metrics inside the scope; refusals keep theirs.
    assert all(r[2] for r in reference_rows)
    assert not any(r[2] for r in rows if r[0] != 'rejected')
    # Outside the scope the kept id is never used.
    assert engine._kept_state_id() is None


def test_a_replaced_state_is_hashed_again_and_the_reference_path_hashes_every_time(monkeypatch):
    engine = glioma_engine()
    with se.sole_writer():
        engine.step(ACTIONS[0])
        kept = engine.state_id
        engine.state = engine._transition_clone().state  # a different object: never the kept id's state
        assert engine._kept_state_id() is None and engine.state_id == kept
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name in ('state-id-memo', 'step-metrics'))
    engine = glioma_engine()
    with se.replaying():
        outcome = engine.step(ACTIONS[0])
        assert 'metrics' in outcome and '_committed_identity' not in engine.__dict__


def test_engine_replay_and_branch_reproduce_the_recording():
    # The coupon is configured by recorded actions only (the glioma fixture edits its opening state directly).
    engine = pial_coupon_engine()
    for action in coupon_actions():
        engine.step(action)
    assert fresh_id(engine.replay(engine.actions)) == fresh_id(engine)
    middle = engine.branch(len(engine.actions) // 2)
    assert fresh_id(middle) == engine.history[len(engine.actions) // 2 - 1]['stateAfter']


def test_a_replay_proves_the_scene_once_per_action_and_still_fails_an_edited_scene(monkeypatch):
    from resectionlab.surgical_scene import SurgicalScene
    calls = []
    original = SurgicalScene._metadata_proof
    monkeypatch.setattr(SurgicalScene, '_metadata_proof', lambda self, value: calls.append(1) or original(self, value))
    actions = coupon_actions()[:8]
    engine = pial_coupon_engine()
    calls.clear()
    for action in actions:
        engine.step(action)
    per_step = len(calls)
    engine = pial_coupon_engine()
    calls.clear()
    with se.replaying():
        for action in actions:
            engine.step(action)
    assert len(calls) <= min(per_step, len(actions) + 1)
    # An edit between replayed steps fails the next action at its end-of-action proof, before it commits.
    engine = pial_coupon_engine()
    with pytest.raises(ValueError, match='Source scene changed'):
        with se.replaying():
            engine.step(actions[0])
            position = len(engine.actions)
            engine.scene.source['edited'] = True
            try:
                engine.step(actions[1])
            finally:
                assert len(engine.actions) == position
