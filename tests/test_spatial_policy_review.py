"""Independent analytic and information-boundary checks; no training study."""
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from resectionlab.spatial_policy import SpatialTransition, reinforce_loss


class _TwoDecisionPolicy(torch.nn.Module):
    """Two independent logits permit an exact trajectory-gradient calculation."""

    def __init__(self, baseline):
        super().__init__()
        self.theta = torch.nn.Parameter(torch.tensor([.37, -.42], dtype=torch.float64))
        self.baseline = baseline

    def forward(self, observation):
        value = self.theta.new_tensor(self.baseline[observation.state])
        return torch.stack((self.theta.new_zeros(()), self.theta[observation.state])), value


def _all_short_task_trajectories():
    first = SimpleNamespace(state=0, action_ids=("STOP", "OPEN"), action_mask=(True, True))
    second = SimpleNamespace(state=1, action_ids=("STOP", "TAKE"), action_mask=(True, True))
    opening = SpatialTransition(first, "OPEN", -1., False)
    return (
        [SpatialTransition(first, "STOP", 0., True)],
        [opening, SpatialTransition(second, "STOP", 0., True)],
        [opening, SpatialTransition(second, "TAKE", 3., True)],
    )


@pytest.mark.parametrize("gamma", [0., .4, 1.])
@pytest.mark.parametrize("baseline", [(0., 0.), (2.3, -.8)])
def test_expected_score_gradient_equals_exact_variable_length_return(gamma, baseline):
    """Enumeration checks unbiased gradient, not a loss expression copied from code.

    J = p(OPEN) * [-1 + gamma * 3 * p(TAKE)]. Path likelihoods are
    detached when averaging score gradients; differentiating them again would
    double-count policy dependence. An arbitrary state-only critic must cancel.
    """
    model = _TwoDecisionPolicy(baseline)
    p, q = model.theta.sigmoid().detach()
    weights = (1 - p, p * (1 - q), p * q)
    losses = [reinforce_loss(model, [episode], gamma=gamma,
                            entropy_weight=0., value_weight=0.)[0]
              for episode in _all_short_task_trajectories()]
    actual = -torch.autograd.grad(sum(w * loss for w, loss in zip(weights, losses)), model.theta)[0]
    expected = torch.stack((p * (1 - p) * (-1 + gamma * 3 * q),
                            gamma * 3 * p * q * (1 - q)))
    torch.testing.assert_close(actual, expected, atol=2e-15, rtol=2e-14)


def test_monte_carlo_batch_gives_each_episode_equal_weight():
    model = _TwoDecisionPolicy((1.1, -.3))
    short, _, long = _all_short_task_trajectories()
    settings = dict(gamma=.6, entropy_weight=0., value_weight=0.)
    combined, receipt = reinforce_loss(model, [short, long], **settings)
    a, _ = reinforce_loss(model, [short], **settings)
    b, _ = reinforce_loss(model, [long], **settings)
    torch.testing.assert_close(combined, (a + b) / 2, atol=0, rtol=0)
    assert receipt["completed_episodes"] == 2
    assert receipt["loss_forward_calls"] == 3


def _assert_same_actor_evidence(first, second):
    for name in ("image_channels", "coverage", "channel_available", "affine_ras_mm",
                 "spacing_mm", "action_geometry", "action_mask", "state_features"):
        np.testing.assert_array_equal(getattr(first, name), getattr(second, name), err_msg=name)
    for name in ("action_ids", "action_tool_ids", "source_id", "track", "channel_provenance"):
        assert getattr(first, name) == getattr(second, name), name
    assert first.fingerprint == second.fingerprint


def _nominal_action_values(task):
    nominal = task.planning_clone()
    values = []
    for action_id in nominal.observation().action_ids:
        clone = nominal.clone()
        values.append((action_id, clone.step(action_id).reward))
    return values















