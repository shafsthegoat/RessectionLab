"""Independent registered-recipe, exclusion and transfer-contract adversaries.

Only tiny procedural fixtures are executed here; this file never launches the
registered patient experiment or opens final/stress worlds.
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab.geometry import AccessWindow, ToolGeometry
from resectionlab.evaluation import independent_check_native_history
from resectionlab.native_resection import NativeResectionConfig
from resectionlab.native_simulation import NATIVE_ACTION_FEATURE_NAMES, NativeSequentialSimulator
from resectionlab.simulation import RewardSpec
from resectionlab.worlds import content_hash


DECLARATION = Path(__file__).resolve().parents[1] / "manifests/experiments/procedural-native-to-ucsf-v1.json"




def declared_fixture(index):
    declaration = json.loads(DECLARATION.read_text())
    member = declaration["procedural_training"]["members"][index]
    recipe = member["recipe"]
    assert recipe["tissue"] == "all_true"
    tissue = np.ones(tuple(recipe["shape"]), dtype=bool)
    labels = np.zeros(tissue.shape, dtype=np.int16)
    for box in recipe["target_boxes_half_open"]:
        labels[tuple(slice(start, stop) for start, stop in box)] = recipe["target_label"]
    affine = np.asarray(recipe["affine"], dtype=float)
    source_hash = content_hash({"recipe": recipe, "tissue_mask": tissue,
                               "target_labels": labels, "affine": affine})
    native = NativeResectionConfig(tissue, labels, affine, AccessWindow(**recipe["access"]),
        tuple(ToolGeometry(**tool) for tool in recipe["tools"]), source_hash,
        member["tissue_support_provenance"], case_id=recipe["case_id"])
    simulator = NativeSequentialSimulator(native, recipe["candidate_targets_mm"],
        candidate_entries_mm=recipe["candidate_entries_mm"],
        reward=RewardSpec(**declaration["target"]["reward"]), max_steps=recipe["max_steps"],
        max_actions=recipe["max_actions"], partial_contact_weight=recipe["partial_contact_weight"])
    return declaration, member, simulator


@pytest.mark.parametrize("index", [0, 1])
def test_registered_procedural_geometry_reproduces_without_any_patient_arrays(index):
    declaration, member, simulator = declared_fixture(index)
    assert simulator.case_hash == member["source_hash"]
    assert simulator.native_config.fingerprint == member["native_config_hash"]
    assert simulator.decision_model_hash == member["model_hash"]
    assert simulator.config.tissue_mask.shape == (9, 9, 8)
    observation = simulator.observation()
    assert observation.action_features.shape == (5, 15)
    assert observation.state_features.shape == (6,)
    assert list(NATIVE_ACTION_FEATURE_NAMES) == declaration["target"]["action_feature_names"]
    assert observation.action_ids == tuple(member["initial_action_ids"])
    np.testing.assert_array_equal(observation.state_features, [1., 0., 0., 0., 0., 0.])
    assert simulator.config.evidence_available == (False, False)
    assert declaration["claim_boundary"]["human_patients_in_pretraining"] == 0
    assert declaration["claim_boundary"]["clinical_population_training"] is False


@pytest.mark.parametrize("index", [0, 1])
def test_every_procedural_initial_cut_pays_exact_normal_and_partial_contact_cost(index):
    declaration, _member, simulator = declared_fixture(index)
    weights = declaration["target"]["reward"]
    observation = simulator.observation()
    for row, action in enumerate(simulator.proposed_actions()[1:], 1):
        episode = simulator.clone()
        transition = episode.step(action.action_id)
        record = episode.metrics()["history"][0]
        removed = {tuple(point) for point in record["removed_indices_native"]}
        contact = {tuple(point) for point in record["contact_indices_native"]}
        labels = simulator.native_config.target_labels
        target = sum(labels[point] > 0 for point in removed)
        normal = sum(labels[point] == 0 for point in removed)
        partial_normal = sum(labels[point] == 0 for point in contact - removed)
        assert normal > 0, "Procedural training must not inherit a free approach corridor"
        features = observation.action_features[row]
        np.testing.assert_array_equal(features[[0, 1, 2, 3, 4, 8, 9, 10, 12, 13, 14]],
                                      [0., target, normal, 0., 0., 0., 0., 1., partial_normal, 0., 0.])
        tool = next(tool for tool in simulator.native_config.tools if tool.tool_id == action.tool_id)
        assert features[5] == pytest.approx(action.insertion_distance_mm)
        assert features[6] == pytest.approx(tool.tip_radius_mm)
        assert features[7] == pytest.approx(tool.shaft_radius_mm)
        expected = (weights["target_per_mm3"] * target - weights["normal_per_mm3"] * normal
                    - simulator.partial_contact_weight * weights["normal_per_mm3"] * partial_normal
                    - weights["action_cost"])
        assert transition.reward == pytest.approx(expected)
        metrics = episode.metrics()
        assert metrics["simulated_removed_target_volume_mm3"] == target
        assert metrics["simulated_removed_normal_volume_mm3"] == normal
        assert metrics["clinical_deficit_probability"] is None
        assert transition.observation.state_features[1] == pytest.approx(1. / simulator.config.max_steps)
        for next_features in transition.observation.action_features[1:]:
            assert next_features[9] == pytest.approx(1. / simulator.config.max_steps)
        native = simulator.native_config
        reference = SimpleNamespace(mri=np.zeros(native.tissue_mask.shape), affine=native.affine,
                                    frame="RAS+", semantic_hash=simulator.case_hash)
        audit = independent_check_native_history(reference, native.tools, metrics["history"],
            tissue_mask=native.tissue_mask, access=native.access, hard_exclusion=native.hard_exclusion)
        assert audit.feasible and audit.complete_tool_checked and audit.frontier_checked


def test_public_online_budget_and_seeds_are_exactly_preregistered():
    from resectionlab import learning, procedural_learning as transfer
    declaration = json.loads(DECLARATION.read_text())
    item = declaration["target"]
    target = transfer.TransferTarget(item["semantic_hash"], item["planning_hash"], item["group_id"],
        tuple(item["aliases"]), item["source_kind"])
    config = learning.TrainingConfig(**declaration["budgets"]["online_scratch_and_adapted_each_seed"])
    for seed in declaration["policy"]["optimization_seeds_online"]:
        transfer._validate_budget(replace(config, seed=seed), target, online=True)
    with pytest.raises(ValueError, match="seed"):
        transfer._validate_budget(replace(config, seed=999), target, online=True)
    with pytest.raises(ValueError, match="budget"):
        transfer._validate_budget(replace(config, seed=11, max_gradient_steps=config.max_gradient_steps + 1), target, online=True)
