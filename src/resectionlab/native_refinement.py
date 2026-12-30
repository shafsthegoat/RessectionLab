"""Native route preflight and independent geometry checks for saved sequences."""
from __future__ import annotations

import json
import copy
from dataclasses import asdict
import math
from pathlib import Path
import time
from typing import Any, NoReturn

import numpy as np

from .data_policy import DataPolicyError, LEGACY_OPERATION_EXCLUSIONS
from .selection_contract import has_completed_selection
from .worlds import content_hash


def _write(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def replay_artifact_hash(replay: dict[str, Any]) -> str:
    return content_hash({key: value for key, value in replay.items() if key != "artifact_hash"})


def require_completed_selection_replay(report: dict[str, Any], contract: dict[str, Any]) -> None:
    """Gate fresh and historical desktop replay against its frozen learner contract."""
    replay = report.get("replay")
    if replay is None:
        return
    partitions = contract.get("partitions", {})
    selection = partitions.get("selection", {}) if isinstance(partitions, dict) else {}
    if (not isinstance(replay, dict) or not isinstance(selection, dict)
            or report.get("status") in {"cancelled", "failed", "running", "incomplete_selection"}
            or not has_completed_selection(report, selection)
            or not isinstance(selection.get("partition_hash"), str) or not selection["partition_hash"]
            or replay.get("checkpoint_hash") != report.get("selected_checkpoint_hash")
            or replay.get("selection_partition_hash") != selection.get("partition_hash")):
        raise ValueError("Replay requires a completed selection panel for its frozen checkpoint and worlds")


def _point(value: Any, name: str) -> list[float] | None:
    if value is None:
        return None
    array = np.asarray(value, float)
    if array.shape != (3,) or not np.isfinite(array).all():
        raise ValueError(f"{name} must be a finite canonical RAS+ three-vector")
    return array.tolist()


def _access_record(access: Any) -> dict[str, Any] | None:
    if access is None:
        return None
    return {"center_mm": np.asarray(access.center_mm).tolist(),
            "normal_inward": np.asarray(access.normal_inward).tolist(),
            "radius_mm": float(access.radius_mm), "window_id": access.window_id}


def _geometry_request(*, access, tools, selected_entry_mm, selected_target_mm,
                      candidate_count: int, max_steps: int, max_actions: int) -> dict[str, Any]:
    entry = _point(selected_entry_mm, "Selected entry")
    target = _point(selected_target_mm, "Selected target")
    if (entry is None) != (target is None):
        raise ValueError("Selected entry and target must be supplied together")
    if entry is not None and (access is None or not tools):
        raise ValueError("A selected route requires its explicit access window and tool geometry")
    return {"geometry_frame": "RAS+", "selected_entry_mm": entry, "selected_target_mm": target,
        "access": _access_record(access), "tools": None if tools is None else [asdict(tool) for tool in tools],
        "candidate_count": candidate_count, "max_steps": max_steps, "max_actions": max_actions}


def _prepare_native(case: Any, *, access, tools, selected_entry_mm, selected_target_mm,
                    candidate_count: int, max_steps: int, max_actions: int, cancelled,
                    world_generator=None, hard_exclusion=None, hard_exclusion_provenance=None):
    from .native_simulation import make_native_patient_simulator
    from .route_native_diagnostics import initial_native_action_diagnostic

    evidence_request = _evidence_request(case, world_generator=world_generator,
        hard_exclusion=hard_exclusion, hard_exclusion_provenance=hard_exclusion_provenance)
    requested = _geometry_request(access=access, tools=tools, selected_entry_mm=selected_entry_mm,
        selected_target_mm=selected_target_mm, candidate_count=candidate_count, max_steps=max_steps,
        max_actions=max_actions)
    template = make_native_patient_simulator(case, access=access, tools=tools,
        selected_entry_mm=requested["selected_entry_mm"], selected_target_mm=requested["selected_target_mm"],
        candidate_count=candidate_count, max_steps=max_steps, max_actions=max_actions, cancelled=cancelled,
        world_generator=world_generator, hard_exclusion=hard_exclusion)
    actual_access = _access_record(template.native_config.access)
    actual_tools = [asdict(tool) for tool in template.native_config.tools]
    if requested["selected_entry_mm"] is not None:
        if (len(template.candidate_tips_mm) != 1 or len(template.candidate_entries_mm) != 1
                or not np.array_equal(template.candidate_entries_mm[0], requested["selected_entry_mm"])
                or not np.array_equal(template.candidate_tips_mm[0], requested["selected_target_mm"])):
            raise ValueError("Native factory did not preserve the exact selected entry/target pair")
        if actual_access != requested["access"]:
            raise ValueError("Native factory did not preserve the exact selected access window")
        if actual_tools != requested["tools"]:
            raise ValueError("Native factory did not preserve the complete selected tool geometry")
    binding = {"version": "native-route-binding-v1", "geometry_frame": "RAS+",
        "mode": "exact_selected_route" if requested["selected_entry_mm"] is not None else "default_candidate_set",
        "requested_geometry": requested, "access": actual_access, "tools": actual_tools,
        "candidate_entries_mm": template.candidate_entries_mm.tolist(),
        "candidate_targets_mm": template.candidate_tips_mm.tolist(),
        "decision_model_hash": template.decision_model_hash}
    if evidence_request:
        binding["evidence_and_constraints"] = evidence_request
    binding["binding_hash"] = content_hash(binding)
    diagnostic = initial_native_action_diagnostic(template)
    legal = diagnostic["non_stop_action_count"]
    readiness = {"status": "ready" if legal else "no_actionable_moves", "role": "preflight", "legalNonStopActions": legal,
        "action_ids": diagnostic["non_stop_action_ids"], "reasons": sorted(diagnostic["rejection_counts"]),
        "diagnostic": diagnostic, "decision_model_hash": template.decision_model_hash,
        "case_hash": case.semantic_hash, "route_binding": binding, "clinical_deficit_probability": None}
    if not legal and not readiness["reasons"]:
        readiness["reasons"] = ["no_legal_native_nonstop_action"]
    return template, readiness


def _evidence_request(case, *, world_generator, hard_exclusion, hard_exclusion_provenance):
    from .core import array_digest
    from .worlds import WorldGeneratorConfig
    if world_generator is not None and not isinstance(world_generator, WorldGeneratorConfig):
        raise TypeError("World assumptions must be a frozen WorldGeneratorConfig")
    from .critical_evidence import canonical_hard_exclusion
    supplied = hard_exclusion is not None
    hard_exclusion, critical = canonical_hard_exclusion(case, hard_exclusion)
    if supplied and hard_exclusion_provenance != critical.fingerprint:
        raise ValueError("Hard exclusion provenance differs from canonical critical evidence")
    if hard_exclusion is not None:
        hard_exclusion_provenance = critical.fingerprint
    if (hard_exclusion is None) != (hard_exclusion_provenance is None):
        raise ValueError("Hard exclusions require both a source-grid mask and provenance")
    result = {}
    if critical.planning_binding is not None:
        result["critical_evidence"] = critical.planning_binding
    if hard_exclusion is not None:
        array = np.asarray(hard_exclusion)
        if (array.shape != case.mri.shape or not np.isin(array, (0, 1)).all()
                or not isinstance(hard_exclusion_provenance, str) or not hard_exclusion_provenance.strip()):
            raise ValueError("Hard exclusions must be aligned binary anatomy with explicit provenance")
        result["hard_exclusion"] = {"mask_hash": array_digest(array.astype(bool)),
                                    "provenance": hard_exclusion_provenance}
    evidence = getattr(case, "functional_evidence", None)
    if evidence is not None:
        evidence.assert_matches(case)
        result["functional_evidence"] = evidence.to_manifest()
        if world_generator is not None and world_generator.fingerprint != evidence.uncertainty.fingerprint:
            raise ValueError("Uncertainty differs from selected functional evidence")
        world_generator = evidence.uncertainty
    if world_generator is not None:
        result["world_generator"] = world_generator.to_dict()
        result["world_generator_hash"] = world_generator.fingerprint
    from .core import freeze_json, thaw_json
    return thaw_json(freeze_json(result))


def inspect_native_refinement(case: Any, *, access=None, tools=None, selected_entry_mm=None,
                              selected_target_mm=None, candidate_count: int = 4, max_steps: int = 3,
                              max_actions: int = 7, cancelled=None, world_generator=None,
                              hard_exclusion=None, hard_exclusion_provenance=None) -> dict[str, Any]:
    """Geometry-only preflight; no optimizer, checkpoint, policy rollout or removal."""
    started = time.perf_counter()
    _, readiness = _prepare_native(case, access=access, tools=tools, selected_entry_mm=selected_entry_mm,
        selected_target_mm=selected_target_mm, candidate_count=candidate_count, max_steps=max_steps,
        max_actions=max_actions, cancelled=cancelled, world_generator=world_generator,
        hard_exclusion=hard_exclusion, hard_exclusion_provenance=hard_exclusion_provenance)
    readiness["preparation_seconds"] = time.perf_counter() - started
    return readiness


def native_replay_mask(replay: dict[str, Any], step: int) -> np.ndarray:
    """Only fully contained, actually removed source cells enter the visible cavity."""
    history = replay["metrics"]["history"]
    if type(step) is not int or not 0 <= step <= len(history):
        raise ValueError("Replay step is outside the retained removal history")
    mask = np.zeros(tuple(replay["shape"]), bool)
    for record in history[:step]:
        indices = np.asarray(record.get("removed_indices_native", []))
        if not indices.size:
            continue
        if (indices.ndim != 2 or indices.shape[1] != 3 or indices.dtype.kind not in "iu"
                or np.any(indices < 0) or np.any(indices >= np.asarray(mask.shape))):
            raise ValueError("Invalid native removal indices")
        if mask[tuple(indices.T)].any() or len(np.unique(indices, axis=0)) != len(indices):
            raise ValueError("Replay repeats already removed source cells")
        mask[tuple(indices.T)] = True
    return mask


def native_partial_contact_accounting(case: Any, history: list[dict[str, Any]]) -> dict[str, float]:
    """Separate ever partially contacted normal cells from those still retained."""
    removed: set[tuple[int, int, int]] = set()
    partial: set[tuple[int, int, int]] = set()
    for record in history:
        current = {tuple(point) for point in record.get("removed_indices_native", [])}
        contact = {tuple(point) for point in record.get("contact_indices_native", [])}
        partial |= contact - removed - current
        removed |= current
    normal = {point for point in partial if not any(mask[point] for mask in case.compartments.values())}
    volume = case.voxel_volume_mm3
    return {"cumulative_partial_normal_contact_mm3": float(len(normal) * volume),
            "currently_retained_partial_normal_contact_mm3": float(len(normal - removed) * volume),
            "previously_partial_normal_later_removed_mm3": float(len(normal & removed) * volume)}


def _validate_critical_replay_binding(case: Any, binding: dict | None) -> None:
    """Check claimed consumption against current canonical source evidence."""
    from .core import array_digest
    from .critical_evidence import canonical_hard_exclusion

    hard_exclusion, critical = canonical_hard_exclusion(case)
    expected_receipt = critical.planning_binding
    if expected_receipt is not None and binding is None:
        raise ValueError("Native replay requires a route binding for critical evidence")
    record = {} if binding is None else binding.get("evidence_and_constraints", {})
    if record.get("critical_evidence") != expected_receipt:
        raise ValueError("Native replay critical evidence differs from the current case")
    expected_hard = None if hard_exclusion is None else {
        "mask_hash": array_digest(hard_exclusion), "provenance": critical.fingerprint}
    if record.get("hard_exclusion") != expected_hard:
        raise ValueError("Native replay hard exclusion differs from canonical critical evidence")


def validate_native_replay(case: Any, replay: dict[str, Any]) -> bool:
    if replay.get("case_hash") != case.semantic_hash or replay.get("role") != "selection" or replay.get("final_evaluation") is not False:
        raise ValueError("Native replay is stale or is not a selection artifact")
    if replay.get("artifact_hash") != replay_artifact_hash(replay):
        raise ValueError("Native replay artifact changed after independent checking")
    certificate = replay.get("native_certificate", {})
    if not all(certificate.get(key) is True for key in ("feasible", "complete_tool_checked", "frontier_checked")):
        raise ValueError("Native replay lacks complete independent geometry checks")
    if certificate.get("source_case_hash") != case.semantic_hash:
        raise ValueError("Native certificate belongs to another source case")
    if tuple(replay.get("shape", ())) != case.mri.shape:
        raise ValueError("Native replay grid differs from source")
    affine = np.asarray(replay.get("affine"))
    expected = np.asarray(case.affine) if case.frame == "RAS+" else np.diag([-1., -1., 1., 1.]) @ case.affine
    if affine.shape != (4, 4) or not np.allclose(affine, expected, rtol=0, atol=1e-7):
        raise ValueError("Native replay physical frame differs from source")
    metrics = replay["metrics"]
    binding = replay.get("route_binding")
    _validate_critical_replay_binding(case, binding)
    if binding is not None:
        if binding.get("binding_hash") != content_hash({key: value for key, value in binding.items() if key != "binding_hash"}):
            raise ValueError("Native route binding changed after preparation")
        if binding.get("decision_model_hash") != replay.get("decision_model_hash"):
            raise ValueError("Native route binding belongs to a different decision model")
        evidence_record = binding.get("evidence_and_constraints", {})
        if replay.get("evidence_and_constraints", {}) != evidence_record:
            raise ValueError("Native replay evidence or constraints differ from its route binding")
        current_evidence = getattr(case, "functional_evidence", None)
        expected_evidence = None if current_evidence is None else current_evidence.to_manifest()
        if evidence_record.get("functional_evidence") != expected_evidence:
            raise ValueError("Native replay functional evidence differs from the current case")
        entries = np.asarray(binding["candidate_entries_mm"], float)
        targets = np.asarray(binding["candidate_targets_mm"], float)
        allowed_tools = {tool["tool_id"] for tool in binding["tools"]}
        for record in metrics["history"]:
            matches = np.all(np.isclose(entries, record.get("entry_mm"), rtol=0, atol=1e-7), axis=1)
            matches &= np.all(np.isclose(targets, record.get("tip_mm"), rtol=0, atol=1e-7), axis=1)
            if not matches.any() or record.get("tool_id") not in allowed_tools:
                raise ValueError("Native replay departed from its retained entry, target or tool choices")
    if any(record.get("source_hash") != case.semantic_hash for record in metrics["history"]):
        raise ValueError("Native removal history belongs to another source case")
    removed = native_replay_mask(replay, len(metrics["history"]))
    target = np.zeros(case.mri.shape, bool)
    for mask in case.compartments.values():
        target |= mask
    volume = case.voxel_volume_mm3
    expected_totals = {"simulated_removed_target_volume_mm3": float((removed & target).sum() * volume),
        "simulated_removed_normal_volume_mm3": float((removed & ~target).sum() * volume),
        "modeled_residual_target_volume_mm3": float((target & ~removed).sum() * volume)}
    if any(not np.isclose(metrics.get(key, -1), value, rtol=1e-7, atol=1e-6) for key, value in expected_totals.items()):
        raise ValueError("Native replay volume totals disagree with source-cell removal")
    if not np.isclose(certificate.get("contained_source_tissue_volume_mm3", -1), removed.sum() * volume,
                      rtol=1e-7, atol=1e-6):
        raise ValueError("Native certificate volume differs from retained removal")
    contacts = native_partial_contact_accounting(case, metrics["history"])
    if any(not np.isclose(metrics.get(key, -1), value, rtol=1e-7, atol=1e-6) for key, value in contacts.items()):
        raise ValueError("Native partial-contact totals disagree with retained source history")
    if metrics.get("clinical_deficit_probability") is not None:
        raise ValueError("Clinical deficit probabilities are unsupported")
    if replay.get("functional_assessment") is not None:
        from .native_functional_evaluation import validate_assessment_binding
        validate_assessment_binding(case, replay)
    return True


def recheck_native_replay(case: Any, replay: dict[str, Any], *, access=None, tools=None,
                         cancelled=None, candidate_count: int = 4, max_steps: int = 3,
                         max_actions: int = 7, selected_entry_mm=None,
                         selected_target_mm=None, world_generator=None, hard_exclusion=None,
                         hard_exclusion_provenance=None) -> dict[str, Any]:
    """Reopen disk artifacts without trusting their claimed certificate or digest.

    Fresh model replay must reproduce the saved native removal history. The
    independent checker then certifies that history anew. Policy provenance is a
    separate checkpoint-weight check for the caller; geometry cannot prove it.
    """
    from .evaluation import independent_check_native_history

    if replay.get("case_hash") != case.semantic_hash or replay.get("role") != "selection":
        raise ValueError("Saved native replay has a stale case or wrong world role")
    selected_seed = replay.get("selection_seed")
    if type(selected_seed) is not int or selected_seed < 0:
        raise ValueError("Saved native replay requires its selection seed")
    template, readiness = _prepare_native(case, access=access, tools=tools,
        selected_entry_mm=selected_entry_mm, selected_target_mm=selected_target_mm,
        candidate_count=candidate_count, max_steps=max_steps, max_actions=max_actions, cancelled=cancelled,
        world_generator=world_generator, hard_exclusion=hard_exclusion,
        hard_exclusion_provenance=hard_exclusion_provenance)
    if replay.get("route_binding") is not None:
        if replay["route_binding"] != readiness["route_binding"]:
            raise ValueError("Saved native replay route binding differs from the selected entry, target, window or tool")
    elif selected_entry_mm is not None:
        raise ValueError("Historical replay has no exact selected-route binding")
    if template.decision_model_hash != replay.get("decision_model_hash"):
        raise ValueError("Saved replay decision model differs from current native model")
    template.replay(replay["actions"], selected_seed)
    current = template.metrics()
    if content_hash(current["history"]) != content_hash(replay["metrics"]["history"]):
        raise ValueError("Saved history differs from current native action replay")
    native = template.native_config
    # The checker resolves the case evidence itself. The simulator also uses
    # an all-false working grid when no vessel annotation was supplied.
    certificate = independent_check_native_history(case, native.tools, current["history"],
        tissue_mask=native.tissue_mask, access=native.access, hard_exclusion=hard_exclusion,
        geometry_frame="RAS+", cancelled=cancelled)
    refreshed = copy.deepcopy(replay)
    refreshed["native_certificate"] = certificate.to_dict()
    refreshed["artifact_hash"] = replay_artifact_hash(refreshed)
    validate_native_replay(case, refreshed)
    if refreshed.get("functional_assessment") is not None:
        from .native_functional_evaluation import verify_selected_native_assessment
        verify_selected_native_assessment(case, refreshed, native, cancelled=cancelled)
    return refreshed


def evaluate_native_refinement_candidate(case: Any, output_dir: str | Path,
                                        replay: dict[str, Any], *, cancelled=None,
                                        on_seal=None, **options) -> NoReturn:
    """Check the saved request, then refuse unverified weights before sealing worlds."""
    directory = Path(output_dir)
    evidence = getattr(case, "functional_evidence", None)
    if evidence is None:
        raise ValueError("Select functional evidence before sealing sensitivity evaluation; structural-only anatomy remains unassessed")
    request = json.loads((directory / "native-request.json").read_text())["request"]
    if request.get("case_hash") != case.semantic_hash or request.get("planning_hash") != case.planning_hash:
        raise ValueError("Native evaluation request belongs to a different case")
    raise DataPolicyError("WEIGHT_LINEAGE_UNVERIFIED", "load_policy")


def run_native_refinement(case: Any, output_dir: str | Path, *, budget_seconds: float = 30.,
                          seed: int = 0, resume: bool = False, cancelled=None, progress=None,
                          access=None, tools=None, candidate_count: int = 4,
                          max_steps: int = 3, max_actions: int = 7, selected_entry_mm=None,
                          selected_target_mm=None, world_generator=None, hard_exclusion=None,
                          hard_exclusion_provenance=None) -> dict[str, Any]:
    """Preserve STOP-only preflight reports and guard historical run directories.

    An actionable route would require the retired patient trainer. Refuse that
    path before creating a request, partitions or checkpoint.
    """
    cancelled = cancelled or (lambda: False)
    if type(seed) is not int or seed < 0 or not math.isfinite(budget_seconds) or budget_seconds <= 0:
        raise ValueError("Native refinement needs a nonnegative seed and positive finite budget")
    directory = Path(output_dir)
    if resume and (directory / "native-functional-freeze.json").exists():
        raise ValueError("FUNCTIONAL_EVALUATION_SEALED: independent worlds have been sealed for this candidate; optimizer resume is unavailable. Resume the same evaluation or keep the frozen result.")
    request_path = directory / "native-request.json"
    request = {"schema_version": 1, "case_hash": case.semantic_hash, "planning_hash": case.planning_hash,
        "seed": seed, "budget_seconds": float(budget_seconds),
        "geometry": _geometry_request(access=access, tools=tools, selected_entry_mm=selected_entry_mm,
            selected_target_mm=selected_target_mm, candidate_count=candidate_count, max_steps=max_steps,
            max_actions=max_actions)}
    evidence_request = _evidence_request(case, world_generator=world_generator,
        hard_exclusion=hard_exclusion, hard_exclusion_provenance=hard_exclusion_provenance)
    if evidence_request:
        request["evidence_and_constraints"] = evidence_request
    previous = None
    if resume:
        if not request_path.is_file() or not (directory / "checkpoint.pt").is_file():
            raise ValueError("No matching native route request and optimizer checkpoint exist to resume")
        previous = json.loads(request_path.read_text())
        if previous.get("request") != request:
            raise ValueError("Resume route or settings changed; use a new run for edited geometry or budget")
        from .learning import numerical_source_hashes
        contract_path = directory / "contract.json"
        if not contract_path.is_file() or json.loads(contract_path.read_text()).get("numerical_source_sha256") != numerical_source_hashes():
            raise ValueError("Resume numerical source changed; historical native results remain preserved")
    elif any((directory / name).exists() for name in ("native-request.json", "native-refinement.json", "checkpoint.pt")):
        raise FileExistsError("Native refinement run exists; resume its exact request or use a new directory")
    started = time.perf_counter()
    template, readiness = _prepare_native(case, access=access, tools=tools,
        selected_entry_mm=selected_entry_mm, selected_target_mm=selected_target_mm,
        candidate_count=candidate_count, max_steps=max_steps, max_actions=max_actions, cancelled=cancelled,
        world_generator=world_generator, hard_exclusion=hard_exclusion,
        hard_exclusion_provenance=hard_exclusion_provenance)
    preparation_seconds = time.perf_counter() - started
    if previous is not None and previous.get("route_binding") != readiness["route_binding"]:
        raise ValueError("Resume native route model changed; retained source geometry cannot be substituted")
    if readiness["status"] == "no_actionable_moves":
        if not resume:
            directory.mkdir(parents=True, exist_ok=True)
            _write(request_path, {"request": request, "route_binding": readiness["route_binding"]})
        report = {"status": "no_actionable_moves", "replay_status": "no_actionable_moves", "replay": None,
            "optimizer_mode": None, "requested_optimizer_mode": "PATIENT_SCRATCH_RL",
            "gradient_steps": 0, "optimization_environment_steps": 0, "selection_environment_steps": 0,
            "actor_parameters_changed": False, "initial_selection_return": None, "selected_selection_return": None,
            "case_hash": case.semantic_hash, "planning_hash": case.planning_hash, "role": "preflight",
            "final_evaluation": False, "elapsed_seconds": 0., "preparation_seconds": preparation_seconds,
            "decision_model_hash": template.decision_model_hash, "readiness": readiness,
            "route_binding": readiness["route_binding"], "selection_history": [], "optimization_history": [],
            "clinical_deficit_probability": None}
        _write(directory / "native-refinement.json", report)
        return report
    raise DataPolicyError(LEGACY_OPERATION_EXCLUSIONS["nativeTraining"], "train_patient_policy")
