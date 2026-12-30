"""Independent failure-oriented checks for the local desktop trust boundary."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

import nibabel as nib
import numpy as np
import pytest

import resectionlab.desktop_bridge as bridge
from resectionlab.imaging import create_synthetic_case, save_case


@pytest.fixture
def runtime(tmp_path):
    events = []
    runtime = bridge.BridgeRuntime(tmp_path / "transfer", events.append)
    yield runtime, events
    runtime.close()


def terminal(events, request_id):
    return [event for event in events if event.get("id") == request_id
            and event["event"] in {"result", "error", "cancelled"}]


def generated_case(tmp_path):
    """A generated case as a file: ``loadCase`` is the supported way in (``createSyntheticCase`` is closed)."""
    return str(save_case(create_synthetic_case((24, 24, 24)), tmp_path / "generated.ressectionlab"))


def install(runtime, tmp_path):
    runtime.submit({"id": "case", "op": "loadCase", "args": {"path": generated_case(tmp_path)}})
    assert runtime.wait_idle(10)
    return next(iter(runtime.session.cases))


def test_nested_json_parse_error_does_not_kill_sidecar(tmp_path):
    # Much smaller than the line byte limit, but beyond Python's recursion limit.
    deep = '[' * 1500 + '0' + ']' * 1500
    ping = json.dumps({"id": "still-alive", "op": "ping", "args": {}})
    shutdown = json.dumps({"id": "close", "op": "shutdown", "args": {}})
    completed = subprocess.run(
        [sys.executable, "-m", "resectionlab.desktop_bridge", "--transfer-dir", str(tmp_path / "wire")],
        input=deep + '\n' + ping + '\n' + shutdown + '\n', text=True,
        capture_output=True, timeout=15,
    )
    events = [json.loads(line) for line in completed.stdout.splitlines()]
    assert completed.returncode == 0, completed.stderr[-2000:]
    assert any(event.get("id") == "still-alive" and event["event"] == "result" for event in events)
    assert any(event["event"] == "error" for event in events)


def test_duplicate_active_id_cannot_terminate_the_original_request(runtime, monkeypatch):
    instance, events = runtime
    entered, release = threading.Event(), threading.Event()

    def slow(*_args):
        entered.set()
        assert release.wait(5)
        return {"realResult": True}

    monkeypatch.setattr(instance.session, "execute", slow)
    instance.submit({"id": "original", "op": "createSyntheticCase", "args": {}})
    assert entered.wait(3)
    try:
        instance.submit({"id": "original", "op": "createSyntheticCase", "args": {}})
    finally:
        release.set()
    assert instance.wait_idle(5)
    results = terminal(events, "original")
    assert len(results) == 1, results
    assert results[0]["event"] == "result"
    assert results[0]["result"] == {"realResult": True}


def test_cancelled_queued_work_still_counts_against_memory_bound(runtime, monkeypatch):
    instance, events = runtime
    entered, release = threading.Event(), threading.Event()

    def blocked(_op, _args, request, _progress):
        entered.set()
        assert release.wait(5)
        request.check()
        return {}

    monkeypatch.setattr(instance.session, "execute", blocked)
    instance.submit({"id": "head", "op": "createSyntheticCase", "args": {}})
    assert entered.wait(3)
    try:
        for number in range(bridge.MAX_PENDING + 3):
            name = f"queued-{number}"
            instance.submit({"id": name, "op": "createSyntheticCase", "args": {}})
            instance.submit({"id": f"cancel-{number}", "op": "cancel", "args": {"requestId": name}})
        busy = [event for event in events if event.get("error", {}).get("code") == "BUSY"]
        assert busy, "Cancelled queued futures bypassed the numerical worker capacity limit"
        assert len(instance._requests) <= bridge.MAX_PENDING
    finally:
        release.set()
    assert instance.wait_idle(5)


def test_timeout_has_exactly_one_terminal_even_when_worker_finishes_late(runtime, monkeypatch):
    instance, events = runtime
    entered, release = threading.Event(), threading.Event()

    def slow(*_args):
        entered.set()
        assert release.wait(5)
        return {"late": True}

    monkeypatch.setattr(instance.session, "execute", slow)
    instance.submit({"id": "timed", "op": "createSyntheticCase", "args": {}, "timeoutMs": 100})
    assert entered.wait(3)
    deadline = time.monotonic() + 3
    while not terminal(events, "timed") and time.monotonic() < deadline:
        time.sleep(.005)
    release.set()
    assert instance.wait_idle(5)
    results = terminal(events, "timed")
    assert len(results) == 1
    assert results[0]["event"] == "error"
    assert results[0]["error"]["code"] == "TIMEOUT"


def test_oversized_nifti_header_rejected_before_any_voxel_read(runtime, monkeypatch, tmp_path):
    import resectionlab.imaging as imaging
    instance, events = runtime
    path = tmp_path / "oversized.nii"
    header = nib.Nifti1Header()
    header.set_data_shape((2048, 2048, 512))
    header.set_data_dtype(np.float32)
    header.set_xyzt_units("mm")
    header.set_sform(np.eye(4), code=1)
    header.set_qform(np.eye(4), code=1)
    header["vox_offset"] = 352
    with path.open("wb") as output:
        header.write_to(output)
        output.write(b'\x00' * 4)
    attempted = []

    def reject_read(source):
        attempted.append(source)
        raise AssertionError("Voxel allocation attempted before header size validation")

    monkeypatch.setattr(imaging, "_read_finite", reject_read)
    instance.submit({"id": "huge", "op": "importNifti", "args": {"structuralPath": str(path)}})
    assert instance.wait_idle(5)
    assert not attempted, "Untrusted header reached the voxel materializer"
    result = terminal(events, "huge")
    assert len(result) == 1 and result[0]["event"] == "error"
    assert not instance.session.cases


def test_imported_case_cannot_supply_clinical_or_removal_claims(runtime, tmp_path):
    instance, events = runtime
    case = create_synthetic_case((24, 24, 24))
    forged = {"case_hash": case.semantic_hash, "route_id": "fabricated",
              "clinical_deficit_probability": .91,
              "simulated_removed_target_volume_mm3": 1e9,
              "geometry": {"feasible": True}}
    source = save_case(case, tmp_path / "edited.ressectionlab", artifacts={
        "workspace": {"case_hash": case.semantic_hash, "routes": [forged]},
    })
    instance.submit({"id": "load", "op": "loadCase", "args": {"path": str(source)}})
    assert instance.wait_idle(5)
    result = terminal(events, "load")[0]
    if result["event"] == "result":
        routes = result["result"].get("artifacts", {}).get("workspace", {}).get("routes", [])
        assert not routes, "Same-case hash alone admitted forged evaluator claims"
    else:
        assert result["event"] == "error"


def test_cancelled_save_never_reports_cancelled_after_committing_destination(runtime, monkeypatch, tmp_path):
    instance, events = runtime
    case_hash = install(instance, tmp_path)
    destination = tmp_path / "cancelled.ressectionlab"
    entered, release = threading.Event(), threading.Event()
    real_replace = bridge.os.replace

    def paused_replace(source, target):
        if Path(target) == destination:
            entered.set()
            assert release.wait(5)
        return real_replace(source, target)

    monkeypatch.setattr(bridge.os, "replace", paused_replace)
    instance.submit({"id": "save", "op": "saveCase", "args": {"caseHash": case_hash, "path": str(destination)}})
    assert entered.wait(5)
    cancel = threading.Thread(target=lambda: instance.submit({
        "id": "cancel-save", "op": "cancel", "args": {"requestId": "save"}}))
    cancel.start()
    # Give cancellation a chance to win; a commit lock may deliberately delay it.
    cancel.join(.05)
    release.set()
    cancel.join(5)
    assert not cancel.is_alive()
    assert instance.wait_idle(5)
    result = terminal(events, "save")
    assert len(result) == 1
    assert not (destination.exists() and result[0]["event"] == "cancelled"), (
        "Save reported cancellation while publishing the destination file")


@pytest.mark.parametrize("label_count", [33, 65])
def test_unmapped_annotation_label_fanout_is_bounded_before_case_masks(runtime, monkeypatch, tmp_path, label_count):
    import resectionlab.imaging as imaging
    instance, events = runtime
    structural = tmp_path / "structural.nii"
    annotation = tmp_path / "labels.nii"
    mri = np.arange(24 ** 3, dtype=np.float32).reshape(24, 24, 24)
    labels = ((np.arange(24 ** 3) % label_count) + 1).astype(np.uint16).reshape(24, 24, 24)
    for path, values in ((structural, mri), (annotation, labels)):
        image = nib.Nifti1Image(values, np.eye(4))
        image.header.set_xyzt_units("mm")
        image.set_qform(np.eye(4), code=1)
        image.set_sform(np.eye(4), code=1)
        nib.save(image, path)
    constructed = []
    original = imaging.CaseData

    def count_masks(*args, **kwargs):
        constructed.append(len(kwargs.get("compartments", {})))
        return original(*args, **kwargs)

    monkeypatch.setattr(imaging, "CaseData", count_masks)
    instance.submit({"id": "labels", "op": "importNifti", "args": {
        "structuralPath": str(structural), "tumorMaskPath": str(annotation)}})
    assert instance.wait_idle(5)
    result = terminal(events, "labels")
    assert len(result) == 1 and result[0]["event"] == "error"
    assert not constructed, "Unbounded label fanout reached full case mask construction"


def test_cancelled_case_install_does_not_leave_unreferenced_binary_assets(runtime, monkeypatch, tmp_path):
    instance, events = runtime
    entered, release = threading.Event(), threading.Event()
    original = instance.session.transfers.array

    def first_binary(*args, **kwargs):
        result = original(*args, **kwargs)
        if not entered.is_set():
            entered.set()
            assert release.wait(5)
        return result

    monkeypatch.setattr(instance.session.transfers, "array", first_binary)
    instance.submit({"id": "cancelled-case", "op": "loadCase", "args": {"path": generated_case(tmp_path)}})
    assert entered.wait(5)
    instance.submit({"id": "cancel-install", "op": "cancel", "args": {"requestId": "cancelled-case"}})
    release.set()
    assert instance.wait_idle(5)
    assert terminal(events, "cancelled-case")[0]["event"] == "cancelled"
    assert not instance.session.cases
    assert not list(instance.session.transfers.root.glob("*.bin")), (
        "Repeated cancelled imports can accumulate binary files outside the case cache bound")


def bridge_request(instance, events, identity, operation, args, *, timeout=20):
    instance.submit({"id": identity, "op": operation, "args": args})
    assert instance.wait_idle(timeout)
    outcomes = terminal(events, identity)
    assert len(outcomes) == 1, outcomes
    return outcomes[0]


@pytest.fixture
def route_runtime(tmp_path):
    events = []
    instance = bridge.BridgeRuntime(tmp_path / "route-transfer", events.append, run_dir=tmp_path / "route-runs")
    case_hash = install(instance, tmp_path)
    outcome = bridge_request(instance, events, "base-search", "generateRoutes", {"caseHash": case_hash})
    assert outcome["event"] == "result", outcome
    yield instance, events, case_hash, outcome["result"]
    instance.close()


def test_native_route_append_preserves_original_models_and_pareto_cohorts(route_runtime):
    instance, events, case_hash, original = route_runtime
    assert len(original["candidates"]) == 54
    initial = {item["route_id"]: item for item in original["candidates"]}
    for number in range(2):
        outcome = bridge_request(instance, events, f"append-{number}", "generateNativeRoutes", {"caseHash": case_hash})
        assert outcome["event"] == "result", outcome
        result = outcome["result"]
        candidates = {item["route_id"]: item for item in result["candidates"]}
        assert len(candidates) == 56 and len(result["search_models"]) == 2
        assert result["combined_models"] is True and result["planning_model_hash"] is None
        assert {identity: candidates[identity] for identity in initial} == initial
        memberships = {}
        for model in result["search_models"]:
            for identity in model["candidate_ids"]:
                assert identity not in memberships
                memberships[identity] = model["planning_model_hash"]
        assert memberships.keys() == candidates.keys()
        for identity, candidate in candidates.items():
            assert candidate["planning_model_hash"] == memberships[identity]
            assert all(memberships[other] == memberships[identity] for other in candidate["dominated_by"])
        assert result["requested_candidates"] == sum(model["requested_candidates"] for model in result["search_models"])


def test_selected_lps_route_preserves_exact_canonical_geometry_and_tool(route_runtime, tmp_path):
    from dataclasses import replace
    instance, events, case_hash, _original = route_runtime
    original_case = instance.session.cases[case_hash].case
    conversion = np.diag([-1., -1., 1., 1.])
    case = replace(original_case, frame="LPS+", affine=conversion @ original_case.affine)
    source = save_case(case, tmp_path / "lps-selection.ressectionlab")
    loaded = bridge_request(instance, events, "load-lps-selected", "loadCase", {"path": str(source)})
    assert loaded["event"] == "result", loaded
    generated = bridge_request(instance, events, "lps-native-search", "generateNativeRoutes", {"caseHash": case.semantic_hash})
    assert generated["event"] == "result", generated
    route = next(item for item in generated["result"]["candidates"] if item["tool"]["tool_id"] == "native-wide-aspiration")
    inspected = bridge_request(instance, events, "inspect-lps-selected", "inspectRefinement",
                               {"caseHash": case.semantic_hash, "routeId": route["route_id"]})
    assert inspected["event"] == "result", inspected
    readiness = inspected["result"]
    assert readiness["status"] == "ready" and readiness["legalNonStopActions"] > 0
    binding = readiness["route_binding"]
    assert binding["geometry_frame"] == "RAS+" and binding["mode"] == "exact_selected_route"
    np.testing.assert_array_equal(binding["candidate_entries_mm"], [np.asarray(route["entry_mm"]) * (-1, -1, 1)])
    np.testing.assert_array_equal(binding["candidate_targets_mm"], [np.asarray(route["target_mm"]) * (-1, -1, 1)])
    for key in ("center_mm", "normal_inward"):
        np.testing.assert_array_equal(binding["access"][key], np.asarray(route["window"][key]) * (-1, -1, 1))
    assert binding["access"]["radius_mm"] == route["window"]["radius_mm"]
    assert binding["tools"] == [route["tool"]]
    assert readiness["clinicalDeficitProbability"] is None
    assert not [path for path in instance.session.run_dir.iterdir() if path.is_dir()]


def test_changed_cached_tool_is_rejected_before_geometry_or_training(route_runtime, monkeypatch):
    from resectionlab.core import freeze_json
    import copy
    instance, events, case_hash, original = route_runtime
    record = copy.deepcopy(original)
    route = next(item for item in record["candidates"] if item["geometry"]["feasible"])
    route["tool"]["shaft_radius_mm"] *= .5
    instance.session.cases[case_hash].routes = freeze_json(record)
    attempts = []

    def forbidden(*_args, **_kwargs):
        attempts.append(True)
        raise AssertionError("Changed cached tool escaped route binding validation")

    monkeypatch.setattr("resectionlab.native_refinement.inspect_native_refinement", forbidden)
    monkeypatch.setattr("resectionlab.native_refinement.run_native_refinement", forbidden)
    result = bridge_request(instance, events, "changed-tool", "inspectRefinement",
                            {"caseHash": case_hash, "routeId": route["route_id"]})
    assert result["event"] == "error" and result["error"]["code"] == "TOOL_UNAVAILABLE"
    assert not attempts
    assert not [path for path in instance.session.run_dir.iterdir() if path.is_dir()]


def test_cancelled_native_append_preserves_original_cache(route_runtime, monkeypatch):
    from resectionlab.native_routes import generate_native_axis_routes
    from resectionlab.core import thaw_json
    instance, events, case_hash, original = route_runtime
    result = generate_native_axis_routes(instance.session.cases[case_hash].case)
    entered, release = threading.Event(), threading.Event()

    def delayed(*_args, **_kwargs):
        entered.set()
        assert release.wait(5)
        return result

    monkeypatch.setattr("resectionlab.native_routes.generate_native_axis_routes", delayed)
    instance.submit({"id": "cancelled-append", "op": "generateNativeRoutes", "args": {"caseHash": case_hash}})
    assert entered.wait(5)
    try:
        instance.submit({"id": "cancel-append", "op": "cancel", "args": {"requestId": "cancelled-append"}})
    finally:
        release.set()
    assert instance.wait_idle(5)
    assert terminal(events, "cancelled-append")[0]["event"] == "cancelled"
    assert thaw_json(instance.session.cases[case_hash].routes) == original


def test_stale_case_cannot_fall_back_to_current_route_or_factory(route_runtime, monkeypatch):
    from resectionlab.core import thaw_json
    instance, events, case_hash, original = route_runtime
    route = original["candidates"][0]
    attempts = []

    def forbidden(*_args, **_kwargs):
        attempts.append(True)
        raise AssertionError("A stale case request reached current anatomy")

    monkeypatch.setattr("resectionlab.native_routes.generate_native_axis_routes", forbidden)
    monkeypatch.setattr("resectionlab.native_refinement.inspect_native_refinement", forbidden)
    monkeypatch.setattr("resectionlab.native_refinement.run_native_refinement", forbidden)
    for operation in ("generateNativeRoutes", "inspectRefinement"):
        args = {"caseHash": "sha256:" + "0" * 64}
        if operation != "generateNativeRoutes":
            args["routeId"] = route["route_id"]
        outcome = bridge_request(instance, events, "stale-" + operation, operation, args)
        assert outcome["event"] == "error", outcome
    assert not attempts
    assert thaw_json(instance.session.cases[case_hash].routes) == original
    assert not [path for path in instance.session.run_dir.iterdir() if path.is_dir()]


@pytest.mark.parametrize("changed_component", ["tool", "window"])
def test_factory_cannot_substitute_selected_tool_or_window(route_runtime, monkeypatch, changed_component):
    from dataclasses import replace
    from resectionlab.native_simulation import NativeSequentialSimulator, make_native_patient_simulator
    instance, events, case_hash, _original = route_runtime
    generated = bridge_request(instance, events, "factory-native-search", "generateNativeRoutes", {"caseHash": case_hash})
    assert generated["event"] == "result", generated
    route = generated["result"]["candidates"][-1]

    def substituted(case, **options):
        original = make_native_patient_simulator(case, **options)
        config = original.native_config
        if changed_component == "tool":
            config = replace(config, tools=(replace(config.tools[0], shaft_radius_mm=.2),))
        else:
            config = replace(config, access=replace(config.access, radius_mm=config.access.radius_mm + 1.))
        return NativeSequentialSimulator(config, original.candidate_tips_mm,
            candidate_entries_mm=original.candidate_entries_mm, max_steps=options["max_steps"],
            max_actions=options["max_actions"], cancelled=options["cancelled"])

    monkeypatch.setattr("resectionlab.native_simulation.make_native_patient_simulator", substituted)
    outcome = bridge_request(instance, events, "substituted-selected-geometry", "inspectRefinement",
                              {"caseHash": case_hash, "routeId": route["route_id"]})
    assert outcome["event"] == "error", "Exact points must not conceal a substituted instrument or access window"
    assert any(word in outcome["error"]["message"].lower() for word in ("tool", "window", "geometry", "access"))
    assert not [path for path in instance.session.run_dir.iterdir() if path.is_dir()]


def saved_run(instance, case, *, report=None, contract=None):
    """A local historical record, with opaque checkpoint bytes and no learner."""
    run_id = str(uuid.uuid4())
    directory = instance.session.run_dir / run_id
    directory.mkdir()
    record = {"case_hash": case.semantic_hash, "final_evaluation": False, "replay": None, **(report or {})}
    files = {"checkpoint.pt": b"weights", "contract.json": json.dumps(contract or {}).encode(),
             "native-refinement.json": json.dumps(record).encode()}
    for name, contents in files.items():
        (directory / name).write_bytes(contents)
    instance.session._write_run(directory, {
        "schema": 1, "runId": run_id, "caseHash": case.semantic_hash, "planningHash": case.planning_hash,
        "createdAt": "2026-10-04T00:00:00Z", "status": "completed", "config": {},
        "replayStatus": record.get("replay_status"),
        **{key: hashlib.sha256(files[name]).hexdigest() for key, name in bridge.RUN_INTEGRITY_FILES.items()
           if name in files}})
    return run_id, directory


@pytest.fixture
def saved_runs(tmp_path):
    events = []
    instance = bridge.BridgeRuntime(tmp_path / "runs-transfer", events.append, run_dir=tmp_path / "runs")
    case_hash = install(instance, tmp_path)
    run_id, directory = saved_run(instance, instance.session.cases[case_hash].case)
    yield instance, events, case_hash, run_id, directory
    instance.close()


@pytest.mark.parametrize("complete", [False, True])
def test_archived_selection_lists_metadata_but_never_loads_weights_or_exports(tmp_path, complete):
    from test_selection_contract import completed_selection
    report, contract = completed_selection()
    report["replay_status"] = "accepted_independent_geometry"
    if not complete:
        report["selection_history"] = []
    events = []
    instance = bridge.BridgeRuntime(tmp_path / "transfer", events.append, run_dir=tmp_path / "runs")
    try:
        case_hash = install(instance, tmp_path)
        run_id, directory = saved_run(instance, instance.session.cases[case_hash].case,
                                      report=report, contract=contract)
        before = {p.name: p.read_bytes() for p in directory.iterdir()}
        transfers = set(instance.session.transfers.root.iterdir())
        listed = bridge_request(instance, events, "history", "listRuns", {"caseHash": case_hash})
        run, = listed["result"]["runs"]
        assert run["runId"] == run_id and run["hasAcceptedReplay"] is complete
        destination = tmp_path / "candidate.json"
        for operation in ("replayTraining", "evaluateCandidate", "exportCandidate"):
            args = {"caseHash": case_hash, "runId": run_id}
            if operation == "exportCandidate":
                args["path"] = str(destination)
            reply = bridge_request(instance, events, operation, operation, args)
            assert reply["error"]["code"] == ("WEIGHT_LINEAGE_UNVERIFIED" if complete else "REPLAY_UNAVAILABLE")
        assert not destination.exists()
        assert {p.name: p.read_bytes() for p in directory.iterdir()} == before
        assert set(instance.session.transfers.root.iterdir()) == transfers
    finally:
        instance.close()


@pytest.mark.parametrize("changed_file", ["bridge-run.json", "checkpoint.pt", "contract.json", "native-refinement.json"])
def test_a_saved_run_changed_outside_the_desktop_is_refused_and_not_rewritten(saved_runs, changed_file):
    instance, events, case_hash, run_id, directory = saved_runs
    args = {"caseHash": case_hash, "runId": run_id}
    listed = bridge_request(instance, events, "listed", "listRuns", {"caseHash": case_hash})["result"]["runs"]
    assert [(run["runId"], run["hasCheckpoint"], run["hasAcceptedReplay"]) for run in listed] == [(run_id, True, False)]
    assert bridge_request(instance, events, "none", "replayTraining", args)["error"]["code"] == "REPLAY_UNAVAILABLE"
    destination = directory.parent.parent / "candidate.json"
    export = bridge_request(instance, events, "export", "exportCandidate", {**args, "path": str(destination)})
    assert export["error"]["code"] == "REPLAY_UNAVAILABLE" and not destination.exists()
    path = directory / changed_file
    path.write_bytes(path.read_bytes().replace(b"completed", b"complete!") + b" ")
    before = path.read_bytes()
    outcome = bridge_request(instance, events, "tampered", "replayTraining", args)
    assert outcome["error"]["code"] == "RUN_INTEGRITY_FAILED", outcome
    assert not bridge_request(instance, events, "relisted", "listRuns", {"caseHash": case_hash})["result"]["runs"]
    assert path.read_bytes() == before


@pytest.mark.parametrize("operation,code", [("trainPatient", "RECORDED_EXPERIENCE_REQUIRED"),
                                            ("nativeTraining", "RECORDED_EXPERIENCE_REQUIRED"),
                                            ("importStructuralEvidence", "SYNTHETIC_MODEL_INELIGIBLE"),
                                            ("createSyntheticCase", "SYNTHETIC_CASE_DISABLED")])
def test_closed_operations_are_refused_and_change_nothing(saved_runs, operation, code):
    instance, events, case_hash, run_id, directory = saved_runs
    capabilities = bridge_request(instance, events, "available", "ping", {})["result"]["operations"]
    assert operation not in capabilities
    assert {"loadCase", "inspectRefinement", "listRuns", "surgicalEpisode"} <= set(capabilities)
    before = {path.name: path.read_bytes() for path in directory.iterdir()}
    for number, args in enumerate(({}, {"caseHash": case_hash, "resumeRunId": run_id, "budgetSeconds": 120},
                                   {"caseHash": case_hash, "finalEvaluationSeeds": [123], "outputDir": "/tmp/other-run"})):
        outcome = bridge_request(instance, events, f"closed-{number}", operation, args)
        assert outcome["error"]["code"] == code, outcome
    assert [path.name for path in instance.session.run_dir.iterdir() if path.is_dir()] == [run_id]
    assert {path.name: path.read_bytes() for path in directory.iterdir()} == before
    assert list(instance.session.cases) == [case_hash]


def test_a_run_id_that_is_a_path_never_leaves_the_run_directory(saved_runs):
    instance, events, case_hash, _run_id, _directory = saved_runs
    outcome = bridge_request(instance, events, "path", "replayTraining", {"caseHash": case_hash, "runId": "../../checkpoint"})
    assert outcome["error"]["code"] == "INVALID_RUN_ID"


def test_a_slow_press_is_answered_first_and_holds_no_bridge_lock(runtime):
    """The publisher's events take the bridge lock: a press that waits for tick boundaries must not hold it. The command
    reader itself is busy until the press is decided, so what is sent during it is read afterwards, in order."""
    instance, events = runtime
    pressing, decided = threading.Event(), threading.Event()

    class Pressing:
        episode_id, engine = "e", "native"

        def post(self, command, *, admitted=None, **payload):
            admitted(7)
            pressing.set()
            assert decided.wait(5)
            return 7

        def stop(self, reason):
            pass

    instance._episode = Pressing()
    press = {"id": "press", "op": "episodeInput",
             "args": {"episodeId": "e", "command": "setGoal", "goal": {"stroke": "touch"}}}
    reader = threading.Thread(target=instance.submit, args=(press,))
    reader.start()
    try:
        assert pressing.wait(3)
        assert [event["result"] for event in terminal(events, "press")] == [
            {"episodeId": "e", "accepted": True, "inputSeq": 7}]
        assert instance._lock.acquire(timeout=1)    # as emit_live does
        instance._lock.release()
    finally:
        decided.set()
        reader.join(5)
        instance._episode = None
    assert len(terminal(events, "press")) == 1
