"""Generated native development controls; no patient data or clinical claims."""
from dataclasses import replace

import numpy as np
import pytest
import torch

from resectionlab.data_policy import DataPolicyError, GeneratedDevelopmentContext
from resectionlab.native_spatial_task import make_native_opening_task, NativeSpatialTask
from resectionlab.spatial_policy import (SpatialPolicy, SpatialPolicyConfig, SpatialTransition,
    gradient_step, imitation_loss, parameter_hash, reinforce_loss)


@pytest.fixture(autouse=True)
def one_thread():
    previous = torch.get_num_threads()
    torch.set_num_threads(1)
    yield
    torch.set_num_threads(previous)


def context(task):
    return GeneratedDevelopmentContext("1" * 64, (task.case.source_hash,), task.decision_model_hash)


def policy():
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(11)
        return SpatialPolicy(SpatialPolicyConfig(critic_candidate_context=True))


@pytest.mark.parametrize("function", [imitation_loss, reinforce_loss, gradient_step])
def test_implicit_learning_stays_closed_before_inputs(function):
    with pytest.raises(DataPolicyError):
        function()


@pytest.mark.parametrize("change", [
    {"scope": "clinical"}, {"transition_lineage": "recorded"},
    {"real_patient_count": 1}, {"real_patient_count": False},
    {"declaration_sha256": "unbound"}, {"source_ids": ("2" * 64, "3" * 64)},
])
def test_generated_admission_does_not_relabel_patient_or_recorded_sources(change):
    original = context(make_native_opening_task())
    with pytest.raises(ValueError):
        replace(original, **change)


def test_wrong_source_and_real_track_rejected_before_forward(monkeypatch):
    task, model = make_native_opening_task(), policy()
    observation = task.observation()
    monkeypatch.setattr(model, "forward", lambda *_: pytest.fail("No forward before source admission"))
    with pytest.raises(ValueError, match="source/track"):
        imitation_loss(model, [(observation, "STOP")],
                       learning_context=replace(context(task), source_ids=("2" * 64,)))
    with pytest.raises(ValueError, match="source/track"):
        imitation_loss(model, [(replace(observation, track="annotation_assisted"), "STOP")],
                       learning_context=context(task))


def test_actual_admitted_gradient_changes_actor_and_encoder_and_rejects_stale_loss():
    task, model = make_native_opening_task(), policy()
    observation, permit = task.observation(), context(task)
    optimizer = torch.optim.Adam(model.parameters(), lr=.001)
    before_actor, before_encoder = parameter_hash(model.actor), parameter_hash(model.encoder)
    loss, report = imitation_loss(model, [(observation, observation.action_ids[1])], learning_context=permit)
    assert report["loss_forward_calls"] == 1
    update = gradient_step(model, optimizer, loss, learning_context=permit)
    assert update["parameters_changed"]
    assert parameter_hash(model.actor) != before_actor
    assert parameter_hash(model.encoder) != before_encoder
    assert update["actor_gradient_norm_before_clip"] > 0
    with pytest.raises(ValueError, match="matching admitted loss"):
        gradient_step(model, optimizer, loss, learning_context=permit)


def test_arbitrary_or_differently_bound_loss_cannot_step(monkeypatch):
    task, model = make_native_opening_task(), policy()
    permit = context(task)
    optimizer = torch.optim.Adam(model.parameters(), lr=.001)
    monkeypatch.setattr(optimizer, "step", lambda: pytest.fail("No update after loss mismatch"))
    with pytest.raises(ValueError, match="matching admitted loss"):
        gradient_step(model, optimizer, next(model.parameters()).sum(), learning_context=permit)
    loss, _ = imitation_loss(model, [(task.observation(), "STOP")], learning_context=permit)
    with pytest.raises(ValueError, match="matching admitted loss"):
        gradient_step(model, optimizer, loss,
                      learning_context=replace(permit, declaration_sha256="2" * 64))


def test_reference_truth_not_in_actor_or_teacher_and_partial_rl_batch_refused():
    task = make_native_opening_task()
    counterfactual = NativeSpatialTask(replace(task.case,
        reference_target=np.ones(task.case.observed_support.shape)), max_steps=2)
    assert task.observation().fingerprint == counterfactual.observation().fingerprint
    assert task.observation().action_ids == counterfactual.observation().action_ids
    assert task.planning_clone().metrics() == counterfactual.planning_clone().metrics()
    step = SpatialTransition(task.observation(), "STOP", 0., False)
    with pytest.raises(ValueError, match="complete episodes"):
        reinforce_loss(policy(), [(step,)], learning_context=context(task))














def test_task_reward_mismatch_and_equal_weights_other_instance_refused():
    task, model = make_native_opening_task(), policy()
    permit = context(task)
    wrong = NativeSpatialTask(task.case, max_steps=2, reward=replace(task.reward_spec, normal_per_mm3=.3))
    with pytest.raises(ValueError, match="source/reward/horizon"):
        permit.require_task(wrong)
    loss, _ = imitation_loss(model, [(task.observation(), "STOP")], learning_context=permit)
    other = policy()
    assert parameter_hash(model) == parameter_hash(other)
    with pytest.raises(ValueError, match="matching admitted loss"):
        gradient_step(other, torch.optim.Adam(other.parameters()), loss, learning_context=permit)
    with pytest.raises(ValueError, match="Optimizer must own exactly"):
        gradient_step(model, torch.optim.Adam(other.parameters()), loss, learning_context=permit)


@pytest.mark.parametrize("mutation", ["equal_weight_head", "normalization"])
def test_stale_architecture_or_parameter_objects_refused_before_backward(mutation):
    import copy
    task, model = make_native_opening_task(), policy()
    permit = context(task)
    loss, _ = imitation_loss(model, [(task.observation(), "STOP")], learning_context=permit)
    if mutation == "equal_weight_head": model.actor = copy.deepcopy(model.actor)
    else: model.config = replace(model.config, physical_reference_mm=20.)
    with pytest.raises(ValueError, match="matching admitted loss"):
        gradient_step(model, torch.optim.Adam(model.parameters()), loss, learning_context=permit)
    assert all(p.grad is None for p in model.parameters())



