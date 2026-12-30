"""Analytic integration controls for sealing and independent full-tool outcomes."""
import copy
import json

import pytest

from resectionlab.data_policy import DataPolicyError
from resectionlab.geometry import AccessWindow
from resectionlab.native_resection import NATIVE_GENERIC_TOOLS
from resectionlab import native_functional_evaluation as events
from resectionlab.native_refinement import (evaluate_native_refinement_candidate,
    recheck_native_replay, replay_artifact_hash, run_native_refinement)
from resectionlab.worlds import content_hash
from test_functional_native_bridge import case_with_evidence
from test_native_refinement import analytic_selection


@pytest.fixture
def selected(tmp_path):
    case = case_with_evidence()
    directory = tmp_path / "run"
    directory.mkdir()
    options = dict(access=AccessWindow((3., 3., -.5), (0., 0., 1.), 4.),
        tools=(NATIVE_GENERIC_TOOLS[0],), selected_entry_mm=(3., 3., -.5),
        selected_target_mm=(3., 3., 4.), candidate_count=1, max_steps=1, max_actions=2)
    replay, native, partitions = analytic_selection(case, **options)
    assert replay["metrics"]["functional_evidence_available"] == {"motor": True, "language": False}
    return case, directory, options, replay, native, partitions


def test_interruption_durably_seals_worlds_and_only_same_evaluation_can_resume(selected, monkeypatch):
    case, directory, options, replay, native, partitions = selected
    seen = []
    original = events._evaluate
    def interrupt(*args, **kwargs):
        assert (directory / events.SEAL_FILE).is_file()
        assert (directory.parent / events.LEDGER_FILE).is_file()
        assert seen, "External caller must receive the durable seal before outcomes"
        raise InterruptedError("analytical interruption before first outcome")
    monkeypatch.setattr(events, "_evaluate", interrupt)
    with pytest.raises(InterruptedError, match="first outcome"):
        events.evaluate_selected_native_sequence(case, replay, native, partitions, directory, on_seal=seen.append)
    assert not (directory / events.REPORT_FILE).exists()
    with pytest.raises(ValueError, match="FUNCTIONAL_EVALUATION_SEALED"):
        run_native_refinement(case, directory, budget_seconds=1., seed=11, resume=True, **options)
    seal_before = (directory / events.SEAL_FILE).read_bytes()
    monkeypatch.setattr(events, "_evaluate", original)
    result = events.evaluate_selected_native_sequence(case, replay, native, partitions, directory)
    assert (directory / events.SEAL_FILE).read_bytes() == seal_before
    again = events.evaluate_selected_native_sequence(case, replay, native, partitions, directory)
    assert again == result
    report = result["event_report"]
    assert report["nonidentical_worlds_verified"]
    assert report["world_partition"]["role"] == "final_evaluation"
    assert all(event["denominator"] == 3 for event in report["candidates"][0]["model_events"])
    assert "language_evidence_unavailable" in report["candidates"][0]["unknowns"]
    assert "vascular_anatomy_unassessed" in report["candidates"][0]["unknowns"]


def test_reopening_recomputes_events_even_if_a_forged_report_has_new_hashes(selected):
    case, directory, options, replay, native, partitions = selected
    assessment = events.evaluate_selected_native_sequence(case, replay, native, partitions, directory)
    altered = copy.deepcopy(replay)
    altered["functional_assessment"] = assessment
    event = assessment["event_report"]["candidates"][0]["model_events"][0]
    event["numerator"] = (event["numerator"] + 1) % (event["denominator"] + 1)
    assessment["assessment_hash"] = content_hash({k: v for k, v in assessment.items() if k != "assessment_hash"})
    altered["artifact_hash"] = replay_artifact_hash(altered)
    with pytest.raises(ValueError, match="outcomes do not reproduce"):
        recheck_native_replay(case, altered, **options)


def test_shared_ledger_rejects_a_new_candidate_on_already_revealed_worlds(selected):
    case, directory, _, replay, native, partitions = selected
    completed = events.evaluate_selected_native_sequence(case, replay, native, partitions, directory)
    partitions = events.partitions_from_record(completed["seal"]["partitions"])
    changed = copy.deepcopy(replay)
    changed["checkpoint_hash"] = "different-candidate-checkpoint-control"
    next_directory = directory.parent / "new-run"
    next_directory.mkdir()
    with pytest.raises(ValueError, match="EVALUATION_WORLDS_REVEALED"):
        events.evaluate_selected_native_sequence(case, changed, native, partitions, next_directory)
    assert not (next_directory / events.REPORT_FILE).exists()


def test_changed_final_seeds_cannot_reuse_a_sealed_evaluation(selected):
    case, directory, _, replay, native, partitions = selected
    result = events.evaluate_selected_native_sequence(case, replay, native, partitions, directory)
    record = copy.deepcopy(result["seal"]["partitions"])
    record["final_evaluation"]["seeds"][0] += 1
    changed = events.partitions_from_record(record)
    before = (directory / events.REPORT_FILE).read_bytes()
    with pytest.raises(ValueError, match="different candidate, evidence or world configuration"):
        events.evaluate_selected_native_sequence(case, replay, native, changed, directory)
    assert (directory / events.REPORT_FILE).read_bytes() == before


def test_checkpoint_evaluation_refuses_unverified_weights_before_sealing(selected):
    case, directory, options, replay, _, _ = selected
    request = {"case_hash": case.semantic_hash, "planning_hash": case.planning_hash}
    (directory / "native-request.json").write_text(json.dumps({"request": request}))
    with pytest.raises(DataPolicyError, match="WEIGHT_LINEAGE_UNVERIFIED"):
        evaluate_native_refinement_candidate(case, directory, replay, **options)
    assert not (directory / events.SEAL_FILE).exists()
    assert not (directory.parent / events.LEDGER_FILE).exists()
