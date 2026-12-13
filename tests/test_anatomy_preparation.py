import json
from pathlib import Path

import nibabel as nib
import numpy as np
import pytest

from resectionlab import anatomy_preparation as preparation
from resectionlab.anatomy_package import open_package, save_package
from resectionlab.patient_anatomy import PatientImagingCollection, file_hash


def _study(tmp_path):
    image = tmp_path / "fixture.nii.gz"
    scan = nib.Nifti1Image(np.ones((5, 5, 5), np.uint8), np.eye(4))
    scan.header.set_xyzt_units("mm")
    nib.save(scan, image)
    study = PatientImagingCollection.create(tmp_path / "study", "fixture")
    study.add_series(image, series_id="s", modality="T1")
    study.save()
    return study


def test_saved_surface_reference_uses_the_matching_digest_from_the_study(tmp_path):
    from resectionlab.surgical_source_surfaces import ASSET_NAME

    study = _study(tmp_path)
    field = study.root / "rehearsal-cache" / ("a" * 64) / "field-v2" / "corridor-b"
    start, pia = field / "start", field / "pia"
    start.mkdir(parents=True)
    pia.mkdir()
    original = pia / ASSET_NAME
    original.write_bytes(b"original surface")
    companion = start / ASSET_NAME
    companion.write_bytes(b"wrong surface")
    reference = preparation.prepared_source(study, start, file_hash(original))
    assert preparation.prepared_surface_asset(reference) == original

    companion.write_bytes(original.read_bytes())
    assert preparation.prepared_surface_asset(reference) == companion
    original.unlink()
    companion.unlink()
    assert preparation.prepared_surface_asset(reference) is None
    assert preparation.prepared_surface_asset({**reference, "start": "../start"}) is None


def test_rebuild_reuses_cached_working_surfaces_and_publishes_the_exact_saved_asset(tmp_path, monkeypatch):
    from resectionlab.surgical_source_surfaces import ASSET_NAME, SCHEMA, write_asset

    study = _study(tmp_path)
    input_key = "a" * 64
    cache = study.root / "rehearsal-cache" / input_key
    field = cache / "field-v2"
    for directory in (cache / "host", field / "opening", field / "surfaces"):
        directory.mkdir(parents=True)
    (cache / "host/host-sources.json").write_text("{}")
    (field / "opening/host-rehearsal.ressectionlab").touch()
    (field / "surfaces" / ASSET_NAME).write_bytes(b"cached working surfaces")
    case_hash = "sha256:" + "b" * 64
    original = tmp_path / ASSET_NAME
    write_asset({"header": {"schema": SCHEMA, "operativeCaseHash": case_hash}, "arrays": {}}, original)
    reference = preparation.prepared_source(study, field / "start", file_hash(original))
    preparation._checkpoint(study, {
        f"rehearsal:{input_key}:field-v2:{name}": {
            "status": "cached", "reason": "Fixture", "inputKey": input_key, "elapsedSeconds": 0.,
            "outputs": [{"id": ASSET_NAME, "sha256": checksum}],
        } for name, checksum in (
            ("surfaces", file_hash(field / "surfaces" / ASSET_NAME)), ("start", reference["sha256"]),
        )
    })

    def rebuild(name, output, paths, *args):
        assert name == "pia"
        assert paths["surfaces"] == field / "surfaces"
        output.mkdir()
        (output / ASSET_NAME).write_bytes(original.read_bytes())

    monkeypatch.setattr(preparation, "_rehearsal_stage", rebuild)
    assert preparation.prepared_surface_asset(reference, case_hash="another-case", rebuild=True) is None
    restored = preparation.prepared_surface_asset(reference, case_hash=case_hash, rebuild=True)
    assert restored == field / "start" / ASSET_NAME
    assert restored.read_bytes() == original.read_bytes()


def _job(job_id, *, environment=1, depends_on=()):
    return dict(id=job_id, capability=job_id, model=job_id, environment=environment,
                series_id="s", options={}, status="ready", reason="", depends_on=list(depends_on))


def _layer(candidate, key):
    return candidate.add_layer(np.ones((5, 5, 5), np.uint8), np.eye(4), layer_id=key,
                               source_series="s", kind="brain", role="context", color="#ffffff")


def _output(row):
    return "cached", "fixture mask", [{"id": row["id"], "sha256": row["data"]["sha256"]}]


def test_rehearsal_requires_full_head_even_if_a_lesion_is_available(tmp_path):
    study = _study(tmp_path)
    study.add_layer(np.ones((5, 5, 5), np.uint8), np.eye(4), layer_id="lesion",
                    source_series="s", kind="tumor", role="context", color="#ffffff",
                    provenance={"kind": "observed_source_annotation"})
    study.save()
    result = preparation.prepare_for_rehearsal(study, run=True)
    assert result["status"] == "blocked"
    assert "scalp and skull" in result["reason"]
    assert "defaced or brain-only scan" in result["reason"]
    assert not study.path("rehearsal-cache").exists()


def test_vessel_estimate_uses_the_acquisition_modality_even_with_a_native_display_label():
    from resectionlab.surgical_host_rehearsal import host_role

    estimated = {"kind": "vessels", "label": "Unclassified vessel candidates · vesselfm", "source_modality": "TOF"}
    assert host_role("native-vessel-estimate", estimated) == "angiography_vessel"
    assert host_role("t1-estimate", {"kind": "vessels", "label": "Vein", "source_modality": "T1"}) == "vein"


def test_native_head_roles_support_rehearsal_without_angiography(tmp_path, monkeypatch):
    from resectionlab.surgical_patient import rehearsal_inputs

    study = _study(tmp_path)
    labels = np.zeros((5, 5, 5), np.uint16)
    tissues = [("skin", "scalp", 101), ("cortical_bone", "skull", 201),
               ("cortex", "brain-region", 301), ("white", "brain-region", 401)]
    for index, (role, _, number) in enumerate(tissues):
        labels[index] = number
    for role, kind, number in tissues:
        study.add_layer(labels, np.eye(4), layer_id=role, source_series="s", kind=kind, role="context",
                        color="#ffffff", label_value=number, provenance={
                            "kind": "image_derived_estimate", "model": "alternate-labeled-head",
                            "anatomical_role": role,
                        })
    study.add_layer((labels == 301).astype(np.uint8), np.eye(4), layer_id="target", source_series="s",
                    kind="tumor", role="target", color="#aabbcc",
                    provenance={"kind": "supplied_annotation"})
    study.save()
    _, head, names, evidence = rehearsal_inputs(study)
    assert set(head["rehearsal_roles"]) == {row[0] for row in tissues}
    assert set(names) == {911, 915, 3, 2}
    assert [row["id"] for row, _, _ in evidence] == ["target"]

    def execute(name, output, *args):
        assert name != "vessels"
        output.mkdir()
        for file in next(files for stage, _, files in preparation.REHEARSAL_STAGES if stage == name):
            (output / file).write_text(name)

    monkeypatch.setattr(preparation, "_rehearsal_stage", execute)
    result = preparation.prepare_for_rehearsal(study, run=True)
    assert result["status"] == "prepared"
    assert result["evidence"] == {"headStages": ["alternate-labeled-head"], "lesionStage": "Supplied annotation",
                                  "vesselStage": None}
    assert any("Vessels are UNKNOWN" in notice for notice in result["notices"])
    assert [(item["id"], item["status"]) for item in result["outcomes"] if item["id"] == "vessels"] == [
        ("vessels", "unavailable"),
    ]


def test_rehearsal_resumes_stages_and_rebuilds_changed_artifacts(tmp_path, monkeypatch):
    study = _study(tmp_path)
    from resectionlab import surgical_patient

    preparation._checkpoint(study, {"brain-regions": {
        "status": "failed", "reason": "MemoryError: worker exceeded its budget",
        "inputKey": "a" * 64, "outputs": [], "elapsedSeconds": 1.,
    }})
    monkeypatch.setattr(surgical_patient, "rehearsal_inputs", lambda *_, **_options: (
        {"id": "s"}, {"id": "head"}, {}, [({"id": "lesion"}, None, "observed"), ({"id": "vessels"}, None, "estimated")],
    ))
    calls = []
    interrupted = False
    opening_blocker = None

    def check():
        if interrupted:
            raise InterruptedError("cancelled")

    def execute(name, output, *args):
        nonlocal interrupted
        calls.append(name)
        if opening_blocker and name == "opening":
            from scripts.plan_opening_by_rule import PreparedOpeningRefused
            raise PreparedOpeningRefused([{"reason": opening_blocker}])
        output.mkdir()
        for artifact in next(files for stage, _, files in preparation.REHEARSAL_STAGES if stage == name):
            (output / artifact).write_text(name)
        if calls == ["host", "opening"]:
            interrupted = True

    monkeypatch.setattr(preparation, "_rehearsal_stage", execute)
    with pytest.raises(InterruptedError, match="cancelled"):
        preparation.prepare_for_rehearsal(study, run=True, check=check)
    interrupted = False
    updates = []
    result = preparation.prepare_for_rehearsal(
        study, run=True, check=check,
        progress=lambda fraction, message, details: updates.append((fraction, message, details["rehearsalStages"])),
    )
    assert result["status"] == "prepared"
    assert result["notices"] == ["Brain-region reconstruction did not complete. Rehearsal preparation can continue "
                                 "with the full-head reconstruction. Missing region labels remain unknown."]
    names = [name for name, _, _ in preparation.REHEARSAL_STAGES]
    assert [stage["id"] for stage in updates[0][2]] == names
    assert {stage["status"] for stage in updates[0][2]} == {"ready"}
    assert [stage["id"] for _, _, rows in updates for stage in rows if stage["status"] == "running"] == names
    assert updates[-1][0] == 1.
    assert updates[-1][2] == result["outcomes"]
    assert all(stage["elapsedSeconds"] >= 0. for stage in result["outcomes"])
    assert [stage["status"] for stage in result["outcomes"]] == ["cached"] + ["complete"] * 5
    assert calls == ["host", "opening", "opening", "surfaces", "vessels", "pia", "start"]
    start = Path(result["packagePath"]).parent
    assert start == next(study.root.glob(f"rehearsal-cache/*/field-v2/{preparation.PREPARED_START_CACHE}"))
    for version in ("start", "start-site-v2", "start-site-v3"):
        reference = preparation.prepared_source(study, start.with_name(version), "a" * 64)
        assert preparation.prepared_source_location(reference) == (study.root, start.with_name(version))
    assert preparation.prepared_source_location({**reference, "start": reference["start"] + "/.."}) is None
    warm = preparation.prepare_for_rehearsal(study, run=True)
    assert [stage["status"] for stage in warm["outcomes"]] == ["cached"] * 6
    (start.parent / "pia/source-pial-boundary.ressectionlab").write_text("changed")
    preparation.prepare_for_rehearsal(study, run=True)
    assert calls[-2:] == ["pia", "start"]
    (start.parent / "opening/opening-rule.json").unlink()
    opening_blocker = "PREPARED_CORRIDOR_BLOCKED: REFLECTED_OR_PARKED:Scalp skin"
    blocked = preparation.prepare_for_rehearsal(study, run=True)
    assert blocked["status"] == "failed"
    assert blocked["outcomes"][1]["reason"] == (
        "Tissue moved aside for the assumed opening still blocks this corridor. Choose another corridor in Plan."
    )
    assert all(stage["status"] == "blocked" for stage in blocked["outcomes"][2:])
    opening_blocker = "PREPARED_CORRIDOR_BLOCKED: OUTSIDE_DURAL_FOOTPRINT"
    blocked = preparation.prepare_for_rehearsal(study, run=True)
    assert blocked["outcomes"][1]["reason"] == (
        "The instrument's path falls outside the assumed opening in the dura. Choose another corridor in Plan."
    )


def test_prepare_resumes_after_cancellation_and_retries_failed_stage(tmp_path, monkeypatch):
    study = _study(tmp_path)
    versions = {"brain": 1, "optional": 1}

    def jobs(_study, _options):
        return [_job(key, environment=version) for key, version in versions.items()]

    calls = []

    def run(candidate, stage, _cancelled, _progress):
        key = stage["id"]
        calls.append(key)
        if key == "optional":
            raise RuntimeError("fixture worker failed")
        return _output(_layer(candidate, "brain"))

    monkeypatch.setattr(preparation, "_jobs", jobs)
    monkeypatch.setattr(preparation, "_run_stage", run)
    done = []
    with pytest.raises(InterruptedError):
        preparation.prepare_anatomy(study, on_stage=done.append, cancelled=lambda: bool(done))
    assert calls == ["brain"] and study.layer("brain")["review_status"] == "unreviewed"
    assert done[0]["status"] == "complete"
    result = preparation.prepare_anatomy(study)
    assert [s["status"] for s in result["outcomes"]] == ["cached", "failed"]
    assert calls == ["brain", "optional"]
    archive = tmp_path / "study.rsworkspace"
    save_package(study, archive)
    copy = PatientImagingCollection(open_package(archive, tmp_path / "copies").parent)
    warm = preparation.prepare_anatomy(copy)
    assert calls == ["brain", "optional"] and warm["document"]["snapshot_id"] == study.identity()
    prior = warm["plan"]["id"]
    versions["optional"] = 2
    with pytest.raises(ValueError, match="inputs changed"):
        preparation.prepare_anatomy(copy, plan_id=prior)
    preparation.prepare_anatomy(copy)
    assert calls == ["brain", "optional", "optional"]
    preparation.prepare_anatomy(copy, retry_failed=True)
    assert calls == ["brain", "optional", "optional", "optional"]


def test_interrupted_stage_remains_resumable_without_admitting_partial_layer(tmp_path, monkeypatch):
    study = _study(tmp_path)
    monkeypatch.setattr(preparation, "_jobs", lambda *_: [_job("brain"), _job("next")])
    calls = []

    def run(candidate, stage, _cancelled, _progress):
        key = stage["id"]
        calls.append(key)
        row = _layer(candidate, key)
        if calls == ["brain", "next"]:
            raise InterruptedError("fixture worker interrupted")
        return _output(row)

    monkeypatch.setattr(preparation, "_run_stage", run)
    with pytest.raises(InterruptedError, match="completed stages"):
        preparation.prepare_anatomy(study)
    reopened = PatientImagingCollection(study.root)
    assert [row["id"] for row in reopened.document["layers"]] == ["brain"]
    plan = preparation.preparation_plan(reopened)
    assert [s["status"] for s in plan["stages"]] == ["cached", "interrupted"]
    resumed = preparation.prepare_anatomy(reopened, plan_id=plan["id"])
    assert calls == ["brain", "next", "next"]
    assert [s["status"] for s in resumed["outcomes"]] == ["cached", "complete"]
    assert [s["status"] for s in resumed["plan"]["stages"]] == ["cached", "cached"]


def test_default_preparation_retries_only_historical_ct_pipe_failure(tmp_path, monkeypatch):
    study = _study(tmp_path)
    jobs = [{**_job("pipe"), "model": "totalsegmentator-skull"},
            {**_job("timeout"), "model": "totalsegmentator-skull"}]
    monkeypatch.setattr(preparation, "_jobs", lambda *_: jobs)
    calls = []

    def run(candidate, stage, _cancelled, _progress):
        calls.append(stage["id"])
        if calls == ["pipe"]:
            raise RuntimeError("worker_output_not_closed; inspect prior log")
        if stage["id"] == "timeout":
            raise RuntimeError("time_budget_exceeded; inspect prior log")
        return _output(_layer(candidate, "brain"))

    monkeypatch.setattr(preparation, "_run_stage", run)
    first = preparation.prepare_anatomy(study)
    assert [row["status"] for row in first["outcomes"]] == ["failed", "failed"]
    resumed = preparation.prepare_anatomy(PatientImagingCollection(study.root))
    assert [row["status"] for row in resumed["outcomes"]] == ["complete", "failed"]
    assert calls == ["pipe", "timeout", "pipe"]


def test_optional_adapter_failure_preserves_independent_stages_and_blocks_dependents(tmp_path, monkeypatch):
    study = _study(tmp_path)
    monkeypatch.setattr(preparation, "_jobs", lambda *_: [
        _job("parent"), _job("dependent", depends_on=["parent"]), _job("independent"),
    ])
    calls = []

    def run(candidate, stage, _cancelled, _progress):
        key = stage["id"]
        calls.append(key)
        row = _layer(candidate, key)
        if calls == ["parent"]:
            raise nib.filebasedimages.ImageFileError("fixture model output unreadable")
        return _output(row)

    monkeypatch.setattr(preparation, "_run_stage", run)
    first = preparation.prepare_anatomy(study)
    assert [s["status"] for s in first["outcomes"]] == ["failed", "blocked", "complete"]
    assert [s["status"] for s in first["plan"]["stages"]] == ["failed", "blocked", "cached"]
    assert "ImageFileError" in first["outcomes"][0]["reason"]
    assert [layer["id"] for layer in study.document["layers"]] == ["independent"]
    retried = preparation.prepare_anatomy(study, plan_id=first["plan"]["id"], retry_failed=True)
    assert calls == ["parent", "independent", "parent", "dependent"]
    assert [s["status"] for s in retried["outcomes"]] == ["complete", "complete", "cached"]


@pytest.mark.parametrize("change", [
    {"inputKey": "bad-checksum"},
    {"status": "complete"},
    {"reason": None},
    {"elapsedSeconds": float("nan")},
    {"outputs": {"id": "brain", "sha256": "a" * 64}},
    {"outputs": [{"id": "brain", "sha256": "a" * 64}] * 2},
])
def test_malformed_preparation_checkpoint_is_rejected_before_planning(tmp_path, change):
    study = _study(tmp_path)
    receipt = {"status": "cached", "reason": "completed", "inputKey": "b" * 64,
               "outputs": [{"id": "brain", "sha256": "a" * 64}], "elapsedSeconds": 1.0, **change}
    study.path(preparation.RECEIPTS).write_text(json.dumps({
        "schema": preparation.SCHEMA, "patient": "fixture", "stages": {"brain": receipt},
    }))
    with pytest.raises(ValueError, match="preparation checkpoint"):
        preparation.preparation_plan(study)


def test_empty_stage_requires_explicit_retry(tmp_path, monkeypatch):
    study = _study(tmp_path)
    monkeypatch.setattr(preparation, "_jobs", lambda *_: [_job("brain")])
    calls = []

    def run(candidate, stage, _cancelled, _progress):
        calls.append(stage["id"])
        return _output(_layer(candidate, "brain")) if len(calls) > 1 else ("empty_output", "No supported label", [])

    monkeypatch.setattr(preparation, "_run_stage", run)
    assert preparation.prepare_anatomy(study)["outcomes"][0]["status"] == "empty_output"
    resumed = PatientImagingCollection(study.root)
    assert preparation.prepare_anatomy(resumed)["outcomes"][0]["status"] == "empty_output"
    assert calls == ["brain"]
    assert preparation.prepare_anatomy(resumed, retry_failed=True)["outcomes"][0]["status"] == "complete"
    assert calls == ["brain", "brain"]
