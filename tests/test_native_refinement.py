"""Native preflight and independent replay on simulated geometry without training."""
import copy
import json

import numpy as np
import pytest

from resectionlab.core import CaseData, SourceRef
from resectionlab.data_policy import DataPolicyError
from resectionlab.geometry import AccessWindow, ToolGeometry
from resectionlab.native_resection import NATIVE_GENERIC_TOOLS, NativeResectionConfig
from resectionlab.native_simulation import NativeSequentialSimulator
from resectionlab.worlds import generate_partitions
from resectionlab.native_refinement import (native_replay_mask, replay_artifact_hash,
    inspect_native_refinement, native_partial_contact_accounting, recheck_native_replay,
    run_native_refinement, validate_native_replay)


@pytest.fixture
def native_case(monkeypatch):
    tissue = np.ones((5, 5, 4), bool)
    target = np.zeros(tissue.shape, bool)
    target[1:4, 1:4, 2:] = True
    case = CaseData(case_id="desktop-native-fixture", mri=tissue.astype(np.float32),
        compartments={"target": target}, affine=np.eye(4), brain_mask=tissue,
        source_refs=(SourceRef("fixture", "synthetic://native-refinement", provenance="simulated"),))
    def factory(case, **kwargs):
        config = NativeResectionConfig(tissue, target.astype(np.int16), np.eye(4),
            kwargs.get("access") or AccessWindow((2, 2, -.5), (0, 0, 1), 3.),
            kwargs.get("tools") or NATIVE_GENERIC_TOOLS,
            case.semantic_hash, "synthetic solid cube")
        target_point = kwargs.get("selected_target_mm") or (2, 2, 3)
        entry = kwargs.get("selected_entry_mm")
        return NativeSequentialSimulator(config, [target_point],
            candidate_entries_mm=None if entry is None else [entry], max_steps=kwargs["max_steps"],
            max_actions=kwargs["max_actions"], cancelled=kwargs["cancelled"])
    monkeypatch.setattr("resectionlab.native_simulation.make_native_patient_simulator", factory)
    return case


def analytic_selection(case, **options):
    """Record one legal action on a synthetic grid, with no learner or checkpoint."""
    from resectionlab.native_simulation import make_native_patient_simulator

    assert case.source_refs and all(ref.provenance == "simulated" for ref in case.source_refs)
    options = {"max_steps": 1, "max_actions": 7, "candidate_count": 4, "cancelled": None, **options}
    ready = inspect_native_refinement(case, **options)
    simulator = make_native_patient_simulator(case, **options)
    partitions = generate_partitions(case.semantic_hash, simulator.config.world_generator, 11,
        optimization=3, selection=2, final_evaluation=3, stress=2, planning_hash=case.planning_hash)
    seed = partitions.selection.seeds[0]
    actions = [ready["action_ids"][0]]
    simulator.replay(actions, seed)
    metrics = simulator.metrics()
    metrics.update(native_partial_contact_accounting(case, metrics["history"]))
    binding = ready["route_binding"]
    replay = {"role": "selection", "case_hash": case.semantic_hash, "planning_hash": case.planning_hash,
        "decision_model_hash": simulator.decision_model_hash, "checkpoint_hash": "fixture-no-weights",
        "selection_partition_hash": partitions.selection.partition_hash, "selection_seed": seed,
        "route_binding": binding, "evidence_and_constraints": binding.get("evidence_and_constraints", {}),
        "metrics": metrics, "actions": actions, "shape": list(case.mri.shape),
        "affine": simulator.config.affine.tolist(), "final_evaluation": False}
    return recheck_native_replay(case, replay, **options), simulator.native_config, partitions


def test_source_grid_replay_is_independently_certified(native_case):
    replay, _, _ = analytic_selection(native_case)
    assert validate_native_replay(native_case, replay)
    removed = native_replay_mask(replay, len(replay["metrics"]["history"]))
    assert removed.sum() == pytest.approx(replay["metrics"]["simulated_removed_target_volume_mm3"] +
                                          replay["metrics"]["simulated_removed_normal_volume_mm3"])
    changed = copy.deepcopy(replay)
    changed["role"] = "final_evaluation"
    changed["artifact_hash"] = replay_artifact_hash(changed)
    with pytest.raises(ValueError, match="selection artifact"):
        validate_native_replay(native_case, changed)
    changed = copy.deepcopy(replay)
    changed["metrics"]["simulated_removed_target_volume_mm3"] += 1
    with pytest.raises(ValueError, match="changed after"):
        validate_native_replay(native_case, changed)
    forged = copy.deepcopy(replay)
    forged["native_certificate"]["feasible"] = False
    forged["artifact_hash"] = replay_artifact_hash(forged)
    repaired = recheck_native_replay(native_case, forged, max_steps=1)
    assert repaired["native_certificate"]["feasible"] is True
    forged = copy.deepcopy(replay)
    forged["actions"] = ["UNKNOWN_NATIVE_ACTION"]
    forged["artifact_hash"] = replay_artifact_hash(forged)
    with pytest.raises(ValueError, match="Unknown or stale"):
        recheck_native_replay(native_case, forged, max_steps=1)


def test_replay_distinguishes_absent_evidence_from_a_resolved_empty_mask(native_case, monkeypatch):
    from test_generated_critical_consumers import install_generated_vessel_mask

    replay, _, _ = analytic_selection(native_case)
    assert "hard_exclusion" not in replay["evidence_and_constraints"]
    empty = np.zeros(native_case.mri.shape, bool)
    with pytest.raises(ValueError, match="differs from source-bound case evidence"):
        recheck_native_replay(native_case, replay, max_steps=1, hard_exclusion=empty)
    fingerprint = install_generated_vessel_mask(monkeypatch, native_case, empty)
    with pytest.raises(ValueError, match="route binding differs"):
        recheck_native_replay(native_case, replay, max_steps=1)
    bound, _, _ = analytic_selection(native_case)
    assert bound["evidence_and_constraints"]["hard_exclusion"]["provenance"] == fingerprint


def test_actionable_route_refuses_training_before_writing_a_run(native_case, tmp_path):
    directory = tmp_path / "run"
    assert inspect_native_refinement(native_case, max_steps=1)["legalNonStopActions"] > 0
    with pytest.raises(DataPolicyError, match="RECORDED_EXPERIENCE_REQUIRED"):
        run_native_refinement(native_case, directory, budget_seconds=3., seed=11, max_steps=1)
    assert not directory.exists()


def test_resume_preserves_incomplete_or_mismatched_requests(native_case, tmp_path):
    request = tmp_path / "native-request.json"
    request.write_text(json.dumps({"request": {"case_hash": "different"}}))
    with pytest.raises(ValueError, match="No matching native route request"):
        run_native_refinement(native_case, tmp_path, resume=True)
    (tmp_path / "checkpoint.pt").write_bytes(b"historical bytes")
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="Resume route or settings changed"):
        run_native_refinement(native_case, tmp_path, resume=True)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_failed_independent_check_never_releases_native_replay(native_case, monkeypatch):
    from resectionlab.evaluation import NativeRemovalAudit
    replay, _, _ = analytic_selection(native_case)
    def rejected(*args, **kwargs):
        return NativeRemovalAudit(False, ("injected_independent_failure",), None, None, None,
                                  0., 0., 0., native_case.semantic_hash, 1., 0)
    monkeypatch.setattr("resectionlab.evaluation.independent_check_native_history", rejected)
    with pytest.raises(ValueError, match="lacks complete independent geometry checks"):
        recheck_native_replay(native_case, replay, max_steps=1)


def test_partial_contact_is_not_permanently_retained_when_a_later_stroke_removes_it(native_case):
    history = [
        {"removed_indices_native": [[0, 0, 0]], "contact_indices_native": [[0, 0, 0], [0, 0, 1]]},
        {"removed_indices_native": [[0, 0, 1]], "contact_indices_native": [[0, 0, 1]]},
    ]
    assert native_partial_contact_accounting(native_case, history) == {
        "cumulative_partial_normal_contact_mm3": 1.,
        "currently_retained_partial_normal_contact_mm3": 0.,
        "previously_partial_normal_later_removed_mm3": 1.,
    }


def test_exact_selected_route_is_preserved_through_reopen(native_case):
    options = {"access": AccessWindow((2, 2, -.5), (0, 0, 1), 3., "selected-window"),
               "tools": (NATIVE_GENERIC_TOOLS[0],), "selected_entry_mm": [1., 2., -.5],
               "selected_target_mm": [1., 2., 3.], "candidate_count": 9, "max_steps": 1}
    ready = inspect_native_refinement(native_case, **options)
    assert ready["legalNonStopActions"] == 1
    binding = ready["route_binding"]
    assert binding["candidate_entries_mm"] == [[1., 2., -.5]]
    assert binding["candidate_targets_mm"] == [[1., 2., 3.]]
    assert binding["mode"] == "exact_selected_route"
    replay, _, _ = analytic_selection(native_case, **options)
    assert replay["route_binding"] == binding
    assert recheck_native_replay(native_case, replay, **options)["route_binding"] == binding
    modified = {**options, "selected_target_mm": [2., 2., 3.]}
    with pytest.raises(ValueError, match="route binding differs"):
        recheck_native_replay(native_case, replay, **modified)


def test_stop_only_preflight_creates_no_optimizer_or_checkpoint(native_case, tmp_path, monkeypatch):
    import torch
    def forbidden(*args, **kwargs):
        raise AssertionError("STOP-only preflight must not create an optimizer or take a transition")
    monkeypatch.setattr(torch.optim, "Adam", forbidden)
    monkeypatch.setattr(NativeSequentialSimulator, "step", forbidden)
    options = {"access": AccessWindow((2, 2, -.5), (0, 0, 1), 3.),
        "tools": (ToolGeometry("subvoxel-tip", .05, .05, 10., tip_length_mm=.1),),
        "selected_entry_mm": [2., 2., -.5], "selected_target_mm": [2., 2., 3.]}
    readiness = inspect_native_refinement(native_case, **options)
    assert readiness["status"] == "no_actionable_moves" and readiness["legalNonStopActions"] == 0
    assert readiness["reasons"]
    report = run_native_refinement(native_case, tmp_path, budget_seconds=3., seed=11, **options)
    assert report["status"] == report["replay_status"] == "no_actionable_moves"
    assert report["gradient_steps"] == report["optimization_environment_steps"] == report["selection_environment_steps"] == 0
    assert report["optimizer_mode"] is None and report["replay"] is None
    assert report["role"] == "preflight" and report["selection_history"] == []
    assert (tmp_path / "native-refinement.json").exists()
    for name in ("checkpoint.pt", "initial.pt", "contract.json", "native-selection-replay.json"):
        assert not (tmp_path / name).exists()
    previous = (tmp_path / "native-refinement.json").read_bytes()
    with pytest.raises(FileExistsError):
        run_native_refinement(native_case, tmp_path, budget_seconds=3., seed=11, **options)
    assert (tmp_path / "native-refinement.json").read_bytes() == previous


def test_selected_geometry_requires_paired_points_window_and_explicit_tool(native_case):
    with pytest.raises(ValueError, match="together"):
        inspect_native_refinement(native_case, selected_entry_mm=[2, 2, -.5])
    with pytest.raises(ValueError, match="explicit access window and tool"):
        inspect_native_refinement(native_case, selected_entry_mm=[2, 2, -.5], selected_target_mm=[2, 2, 3])
