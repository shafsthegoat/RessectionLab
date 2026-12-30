"""Fixed actor units change inputs only, with auditable checkpoint semantics."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from resectionlab import learning
from resectionlab.policy_inputs import FEATURE_UNITS_DIVISORS, policy_input_profile


def seeded(profile):
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(101)
        return learning.MaskedPatientPolicy(15, 6, 16, input_profile=profile)


def observation():
    values = np.arange(60, dtype=np.float32).reshape(4, 15) + 1
    return SimpleNamespace(action_features=values, state_features=np.arange(6, dtype=np.float32) / 6,
        action_ids=("STOP", "CUT1", "CUT2", "BLOCKED"), action_mask=np.array([True, True, True, False]))


def test_registry_exactly_matches_preregistered_feature_units():
    declaration = json.loads((Path(__file__).parents[1] /
        "manifests/experiments/procedural-native-feature-units-v1.json").read_text())
    for name, record in declaration["profiles"].items():
        profile = policy_input_profile(name)
        assert record == {**profile.to_dict(), "profile_content_hash": profile.fingerprint}
        mutated = profile.to_dict()
        mutated["action_divisors"][1] = 9
        assert profile.to_dict() != mutated
    with pytest.raises(ValueError, match="15\\+6"):
        learning.MaskedPatientPolicy(12, 6, input_profile="FEATURE_UNITS")


def test_raw_is_exact_legacy_arithmetic_and_paired_tensors_critic_unchanged():
    raw, units, obs = seeded("RAW"), seeded("FEATURE_UNITS"), observation()
    actions = torch.tensor(obs.action_features)
    state = torch.tensor(obs.state_features)
    expected = raw.actor(torch.cat((actions, state.expand(len(actions), -1)), dim=1)).squeeze(-1)
    expected[3] = -torch.inf
    assert torch.equal(raw(obs)[0], expected)
    assert torch.equal(raw(obs)[1], units(obs)[1])
    assert learning.trainable_parameter_hash(raw) == learning.trainable_parameter_hash(units)
    assert learning.policy_hash(raw) != learning.policy_hash(units)
    assert set(units.state_dict()) - set(raw.state_dict()) == {"action_divisors"}
    assert not raw._buffers
    assert torch.equal(units.actor_inputs(actions), actions / torch.tensor(FEATURE_UNITS_DIVISORS))
    assert not torch.equal(raw(obs)[0][:3], units(obs)[0][:3])


def test_gradient_reaches_actor_with_fixed_buffer_and_mask_is_preserved():
    policy, obs = seeded("FEATURE_UNITS"), observation()
    original = copy.deepcopy(policy.state_dict())
    logits, value = policy(obs)
    distribution = torch.distributions.Categorical(logits=logits)
    assert distribution.probs[3] == 0
    loss = -distribution.log_prob(torch.tensor(1)) * (12.0 - value.detach()) + .5 * (12.0 - value).square()
    loss.backward()
    assert sum(float(parameter.grad.square().sum()) for parameter in policy.actor.parameters()) > 0
    optimizer = torch.optim.Adam(policy.parameters(), lr=.003)
    optimizer.step()
    assert learning.policy_hash(policy.actor) != learning.policy_hash({key.removeprefix("actor."): value
        for key, value in original.items() if key.startswith("actor.")})
    assert torch.equal(policy.action_divisors, original["action_divisors"])
    assert not policy.action_divisors.requires_grad and policy.action_divisors.grad is None


@pytest.mark.parametrize("name,other", [("RAW", "FEATURE_UNITS"), ("FEATURE_UNITS", "RAW")])
def test_checkpoint_profile_matches_the_declared_actor_units(name, other):
    policy = seeded(name)
    record = {"dimensions": list(policy.dimensions), "policy": policy.state_dict()}
    if name != "RAW":
        record.update(policy.checkpoint_profile())
    profile = learning.checkpoint_input_profile(record, expected_input_profile=name)
    assert profile == policy.input_profile
    with pytest.raises(ValueError, match="profile differs"):
        learning.checkpoint_input_profile(record, expected_input_profile=other)


def test_runtime_buffer_tampering_is_refused():
    policy = seeded("FEATURE_UNITS")
    policy.action_divisors[1] = 1
    with pytest.raises(ValueError, match="buffer changed"):
        policy(observation())
