"""Partition checks and deterministic replay for a generated two-decision task."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from resectionlab import learning
from resectionlab.worlds import WorldGeneratorConfig, WorldPartitionManifest, WorldRole


class DelayedRewardSimulator:
    """Exact toy optimum: OPEN (-0.1), FINISH (+4), STOP = 3.9.

    TEMPTATION terminates at +0.5. The task exercises action masking and replay.
    """

    decision_model_hash = "sha256:fixed-delayed-reward-toy-v1"
    case_hash = "toy-case"
    world_generator_fingerprint = WorldGeneratorConfig().fingerprint

    def reset(self, seed=0):
        self.stage = 0
        self.total = 0.0
        return self.observation()

    def observation(self):
        return SimpleNamespace(action_ids=("STOP", "OPEN" if self.stage == 0 else "FINISH", "TEMPTATION"),
                               action_features=np.eye(3, dtype=np.float32),
                               state_features=np.array([self.stage, 1.0], dtype=np.float32),
                               action_mask=np.array([True, self.stage < 2, self.stage == 0]))

    def step(self, action):
        assert self.observation().action_mask[action], "invalid action reached simulator"
        if action == 0:
            reward, done = 0.0, True
        elif action == 2:
            reward, done = 0.5, True
        elif self.stage == 0:
            reward, done = -0.1, False
            self.stage = 1
        else:
            reward, done = 4.0, False
            self.stage = 2
        self.total += reward
        return SimpleNamespace(observation=self.observation(), reward=reward, terminated=done, info={})

    def metrics(self):
        return {"return_surrogate": self.total, "fixture": "deterministic_toy"}


def manifests():
    config = WorldGeneratorConfig()
    return (WorldPartitionManifest(WorldRole.OPTIMIZATION, "toy-case", config, (1, 2, 3)),
            WorldPartitionManifest(WorldRole.SELECTION, "toy-case", config, (101, 102)))


@pytest.mark.parametrize("bad_role", [WorldRole.FINAL_EVALUATION, WorldRole.STRESS])
def test_partition_check_refuses_final_or_stress_worlds(bad_role):
    opt, selection = manifests()
    with pytest.raises(ValueError, match="expected selection"):
        learning._validate_partitions(opt, replace(selection, role=bad_role))


def test_overlap_and_generator_changes_are_rejected():
    opt, selection = manifests()
    with pytest.raises(ValueError, match="overlap"):
        learning._validate_partitions(opt, replace(selection, seeds=(1,)))
    different = replace(selection, generator=WorldGeneratorConfig(translation_scale_mm=(1, 0, 0)))
    with pytest.raises(ValueError, match="same frozen"):
        learning._validate_partitions(opt, different)


def test_reward_or_tool_mutation_during_rollout_is_rejected():
    class MutatingSimulator(DelayedRewardSimulator):
        def step(self, action):
            result = super().step(action)
            self.decision_model_hash = "changed-reward-or-tool"
            return result

    with pytest.raises(ValueError, match="decision model changed"):
        learning.rollout_policy(None, MutatingSimulator(), seed=101)


def test_policy_cannot_execute_hidden_or_masked_action():
    class StopOnlySimulator(DelayedRewardSimulator):
        def observation(self):
            observation = super().observation()
            observation.action_mask[1:] = False
            return observation

    with torch.random.fork_rng(devices=[]):
        policy = learning.MaskedPatientPolicy(3, 2, 16)
    # Prefer the second row whenever available. All three actions are
    # represented by one-hot features, including the masked final row.
    with torch.no_grad():
        for parameter in policy.parameters():
            parameter.zero_()
        policy.actor[0].weight[0, 1] = 1.
        policy.actor[2].weight[0, 0] = 1.
    full = learning.rollout_policy(policy, DelayedRewardSimulator(), seed=101)
    assert full.actions == ("OPEN", "FINISH", "STOP")
    assert full.total_reward == pytest.approx(3.9)
    stopped = learning.rollout_policy(policy, StopOnlySimulator(), seed=101)
    assert stopped.actions == ("STOP",) and stopped.total_reward == 0.


def test_manifest_case_and_actual_sampler_are_bound():
    opt, _ = manifests()
    simulator = DelayedRewardSimulator()
    learning._assert_partition_binding(simulator, opt)
    with pytest.raises(ValueError, match="actual simulator case"):
        learning._assert_partition_binding(simulator, replace(opt, case_hash="other"))
    changed = WorldGeneratorConfig(translation_scale_mm=(1, 1, 1))
    with pytest.raises(ValueError, match="actual simulator sampler"):
        learning._assert_partition_binding(simulator, replace(opt, generator=changed))
