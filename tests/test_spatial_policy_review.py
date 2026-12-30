"""Analytic policy gradient and episode weighting checks."""
import pytest
import torch

from resectionlab.core import semantic_digest
from resectionlab.spatial_policy import SpatialTransition, reinforce_loss
from tests.test_spatial_policy import generated_context, observation


class _TwoDecisionPolicy(torch.nn.Module):
    """Two independent logits permit an exact trajectory-gradient calculation."""

    architecture_hash = semantic_digest({"fixture": "analytic-two-decision-policy-v1",
                                         "logits": ["zero", "theta[step]"], "value": "baseline[step]"})

    def __init__(self, baseline):
        super().__init__()
        self.theta = torch.nn.Parameter(torch.tensor([.37, -.42], dtype=torch.float64))
        self.baseline = baseline

    def forward(self, observation):
        step = int(observation.state_features[0])
        value = self.theta.new_tensor(self.baseline[step])
        return torch.stack((self.theta.new_zeros(()), self.theta[step])), value


def _all_short_task_trajectories():
    first = observation(order=(0, 1))
    second = observation(order=(0, 2), steps_taken=1)
    opening = SpatialTransition(first, "left", -1., False)
    return (
        [SpatialTransition(first, "STOP", 0., True)],
        [opening, SpatialTransition(second, "STOP", 0., True)],
        [opening, SpatialTransition(second, "right", 3., True)],
    )


@pytest.mark.parametrize("gamma", [0., .4, 1.])
@pytest.mark.parametrize("baseline", [(0., 0.), (2.3, -.8)])
def test_expected_score_gradient_equals_exact_variable_length_return(gamma, baseline):
    """Enumeration checks unbiased gradient, not a loss expression copied from code.

    J = p(left) * [-1 + gamma * 3 * p(right)]. Path likelihoods are
    detached when averaging score gradients; differentiating them again would
    double-count policy dependence. An arbitrary state-only critic must cancel.
    """
    model = _TwoDecisionPolicy(baseline)
    p, q = model.theta.sigmoid().detach()
    weights = (1 - p, p * (1 - q), p * q)
    episodes = _all_short_task_trajectories()
    context = generated_context(episodes[0][0].observation)
    losses = [reinforce_loss(model, [episode], gamma=gamma, learning_context=context,
                             entropy_weight=0., value_weight=0.)[0]
              for episode in episodes]
    actual = -torch.autograd.grad(sum(w * loss for w, loss in zip(weights, losses)), model.theta)[0]
    expected = torch.stack((p * (1 - p) * (-1 + gamma * 3 * q),
                            gamma * 3 * p * q * (1 - q)))
    torch.testing.assert_close(actual, expected, atol=2e-15, rtol=2e-14)


def test_monte_carlo_batch_gives_each_episode_equal_weight():
    model = _TwoDecisionPolicy((1.1, -.3))
    short, _, long = _all_short_task_trajectories()
    settings = dict(gamma=.6, entropy_weight=0., value_weight=0.,
                    learning_context=generated_context(short[0].observation))
    combined, receipt = reinforce_loss(model, [short, long], **settings)
    a, _ = reinforce_loss(model, [short], **settings)
    b, _ = reinforce_loss(model, [long], **settings)
    torch.testing.assert_close(combined, (a + b) / 2, atol=0, rtol=0)
    assert receipt["completed_episodes"] == 2
    assert receipt["loss_forward_calls"] == 3
