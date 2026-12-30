"""Dynamic native inventories, masks and spatial aliases during a rollout."""
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from resectionlab.geometry import AccessWindow
from resectionlab.learning import (MaskedPatientPolicy)
from resectionlab.native_axis_simulation import AxisColumnNativeSimulator
from resectionlab.native_proposals import AxisColumnProposalConfig
from resectionlab.native_resection import NATIVE_GENERIC_TOOLS, NativeResectionConfig
from resectionlab.simulation import InvalidActionError


def fixture(*, primary_cap=4):
    tissue = np.ones((7, 7, 8), bool)
    labels = np.zeros(tissue.shape, np.int16)
    labels[1:6, 1:6, 2:7] = 1
    config = NativeResectionConfig(tissue, labels, np.eye(4),
        AccessWindow((3, 3, -.5), (0, 0, 1), 4), NATIVE_GENERIC_TOOLS,
        "synthetic-axis-learner-fixture-v1", "explicit synthetic support", case_id="synthetic_axis_learner")
    return AxisColumnNativeSimulator(config,
        proposal_config=AxisColumnProposalConfig(((0, 0), (1, 0)), primary_cap), max_steps=2)


def test_row_order_and_masked_padding_do_not_change_candidate_scores():
    sim = fixture()
    observation = sim.observation()
    assert observation.action_mask.all()  # The adapter emits only certified rows.
    policy = MaskedPatientPolicy(15, 6, 16)
    order = np.r_[0, np.arange(len(observation.action_ids)-1, 0, -1)]
    permuted = SimpleNamespace(action_features=observation.action_features[order],
        action_mask=observation.action_mask[order], state_features=observation.state_features,
        action_ids=tuple(observation.action_ids[index] for index in order))
    padded = SimpleNamespace(action_features=np.vstack((observation.action_features, np.full((4, 15), 1e6))),
        action_mask=np.r_[observation.action_mask, np.zeros(4, bool)], state_features=observation.state_features,
        action_ids=observation.action_ids + tuple(f"PAD:{index}" for index in range(4)))
    with torch.no_grad():
        original = policy(observation)[0]
        torch.testing.assert_close(policy(permuted)[0], original[order])
        logits = policy(padded)[0]
        torch.testing.assert_close(logits[:len(original)], original)
        assert torch.isneginf(logits[len(original):]).all()
        assert torch.softmax(logits, 0)[len(original):].sum() == 0


def test_current_state_ids_change_but_policy_row_contract_and_replay_survive():
    sim = fixture()
    initial = sim.observation()
    action = sim.proposed_actions()[1].action_id
    clone = sim.clone()
    next_state = clone.step(action).observation
    assert set(initial.action_ids[1:]).isdisjoint(next_state.action_ids[1:])
    with pytest.raises(InvalidActionError, match="stale"):
        clone.step(action)
    policy = MaskedPatientPolicy(15, 6, 16)
    assert policy(initial)[0].shape == initial.action_mask.shape
    assert policy(next_state)[0].shape == next_state.action_mask.shape
    replay = sim.fresh()
    replay.step(action)
    assert replay.observation().action_ids == next_state.action_ids
    np.testing.assert_array_equal(replay.observation().action_features, next_state.action_features)
    stopped = clone.step("STOP")
    assert stopped.terminated and stopped.observation.action_ids == ("STOP",)
    assert policy(stopped.observation)[0].shape == (1,)


def test_distinct_spatial_cuts_can_alias_actor_features_despite_different_continuations():
    sim = fixture()
    observation = sim.observation()
    # Two actual certified fine-tool cuts have different entries and action IDs.
    left, right = observation.action_ids[1], observation.action_ids[3]
    assert left != right
    assert sim._action_provenance[left]["entry_mm"] != sim._action_provenance[right]["entry_mm"]
    np.testing.assert_array_equal(observation.action_features[1], observation.action_features[3])
    policy = MaskedPatientPolicy(15, 6, 16)
    logits, _ = policy(observation)
    assert logits[1] == logits[3]
    returns = []
    first_rewards = []
    for action in (left, right):
        branch = sim.clone()
        transition = branch.step(action)
        first_rewards.append(transition.reward)
        # At most one further cut remains; STOP is present, so this is the
        # exact best nominal continuation for these deterministic tiny states.
        returns.append(transition.reward + max(branch.nominal_action_value(candidate)
                                               for candidate in branch.proposed_actions()))
    assert first_rewards == pytest.approx([4.33, 4.33])
    assert returns == pytest.approx([39.43, 39.68])
    assert returns[0] != returns[1]
