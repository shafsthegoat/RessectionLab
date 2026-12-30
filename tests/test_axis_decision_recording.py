"""Record the same deterministic selection with and without a decision journal."""
import json

import pytest
import torch

import resectionlab.native_axis_accounting as accounting_module
from resectionlab.learning import policy_hash, rollout_policy
from resectionlab.native_axis_accounting import AccountingReceiptError
from test_decision_observer_adversarial import native_rollout, native_session


def test_native_recording_preserves_policy_rng_and_every_transition(tmp_path):
    plain, direct, policy, worlds, _ = native_session(tmp_path / "plain", record_decisions=False)
    recorded, simulator, _, _, _ = native_session(tmp_path / "recorded")
    before_rng = torch.random.get_rng_state().clone()
    before_weights = policy_hash(policy)
    baseline = rollout_policy(policy, direct, seed=worlds.selection.seeds[0], max_steps=2)
    observed = native_rollout(recorded, simulator, policy, worlds)
    assert policy_hash(policy) == before_weights
    assert torch.equal(before_rng, torch.random.get_rng_state())
    assert baseline.actions == observed.actions and baseline.total_reward == observed.total_reward
    assert plain.snapshot()["totals"] == recorded.snapshot()["totals"]
    receipt = json.loads(recorded.receipt_path.read_text())
    decisions = {event["decision_id"]: event for event in receipt["events"] if event["kind"] == "decision"}
    transitions = [event for event in receipt["events"] if event.get("executed_transition")]
    assert len(decisions) == len(transitions) == observed.environment_steps
    assert len({event["decision_id"] for event in transitions}) == len(transitions)
    assert {event["payload"]["panel"] for event in decisions.values()} == {0}
    for event in transitions:
        decision = decisions[event["decision_id"]]
        payload = decision["payload"]
        assert (decision["episode"], decision["role"], decision["seed"]) == (event["episode"], event["role"], event["seed"])
        assert payload["selected_action_id"] == event["action_id"]
        assert payload["inputs"]["action_ids"][payload["selected_index"]] == event["action_id"]
        assert decision["status"] == "step_returned"
        if payload["forward_evaluated"]:
            assert payload["inputs"]["actor_action_features"] == payload["inputs"]["action_features"]
    assert not any(event["kind"] == "decision" for event in plain.snapshot()["events"])


def test_decision_export_failure_after_prior_commit_keeps_prior_truth(tmp_path, monkeypatch):
    accounting, simulator, policy, worlds, _ = native_session(tmp_path)
    original = accounting_module._atomic_receipt

    def export(path, receipt):
        if (any(event.get("native_commit") for event in receipt["events"])
                and receipt["events"][-1]["kind"] == "decision"):
            raise OSError("synthetic next-decision export failure")
        original(path, receipt)

    monkeypatch.setattr(accounting_module, "_atomic_receipt", export)
    with pytest.raises(AccountingReceiptError) as caught:
        native_rollout(accounting, simulator, policy, worlds)
    receipt = caught.value.axis_accounting_receipt
    totals = receipt["totals"]["selection"]
    assert totals["native_commits"] == totals["returned_transitions"] == 1
    assert receipt["status"] == "failed" and not receipt["candidate_eligible"]
    decisions = [event for event in receipt["events"] if event["kind"] == "decision"]
    assert len(decisions) == 2 and decisions[0]["status"] == "step_returned"
    assert decisions[1]["status"] == "recorded_pre_step"
    assert simulator._raw.engine.revision == 1
