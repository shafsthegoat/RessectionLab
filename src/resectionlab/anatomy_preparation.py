"""Incremental native-study preparation shared by desktop and dataset adapters."""
from contextlib import contextmanager
import fcntl
import json
import math
import os
import re
from pathlib import Path
import tempfile
import time

from . import anatomy_models
from .anatomy_qa import empty_tumor_reason
from .anatomy_alignment import alignment_pairs, ensure_alignment, input_key, matches_alignment_key
from .patient_anatomy import PatientImagingCollection, digest
from .anatomy_synthstrip_fallback import CPU_MODEL, CPU_RETRY_STATUS, offer_cpu_retry

RECEIPTS = "anatomy-preparation.json"
SCHEMA = "native-anatomy-preparation-v1"


MAX_CHECKPOINT_BYTES = 4 * 1024**2
MAX_STAGE_REASON = 1500
CHECKPOINT_STATUSES = {"cached", "failed", "empty_output", "interrupted"}
RETRY_STATUSES = {"failed", "empty_output"}
RUNNABLE_STATUSES = {"ready", "interrupted"}
SATISFIED_STATUSES = {"cached", "available"}


def _receipt_key(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _unique_object(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate preparation checkpoint field")
    return values


def _validate_receipts(record, patient):
    if not isinstance(record, dict) or set(record) != {"schema", "patient", "stages"}:
        raise ValueError("Invalid preparation checkpoint")
    if record["schema"] != SCHEMA or record["patient"] != patient:
        raise ValueError("Preparation checkpoint belongs to a different study")
    receipts = record["stages"]
    if not isinstance(receipts, dict):
        raise ValueError("Invalid preparation checkpoint stage list")
    for stage_id, receipt in receipts.items():
        if not isinstance(stage_id, str) or not stage_id.strip() or not isinstance(receipt, dict) or set(receipt) != {
            "status", "reason", "inputKey", "outputs", "elapsedSeconds",
        }:
            raise ValueError("Invalid preparation checkpoint stage")
        status, reason, elapsed = receipt["status"], receipt["reason"], receipt["elapsedSeconds"]
        if (not isinstance(status, str) or status not in CHECKPOINT_STATUSES
                or not isinstance(reason, str) or len(reason) > MAX_STAGE_REASON
                or not _receipt_key(receipt["inputKey"]) or type(elapsed) not in {int, float}
                or elapsed < 0 or (isinstance(elapsed, float) and not math.isfinite(elapsed))):
            raise ValueError("Invalid preparation checkpoint stage status or identity")
        outputs = receipt["outputs"]
        if not isinstance(outputs, list) or (status in {"failed", "interrupted"} and outputs):
            raise ValueError("Invalid preparation checkpoint outputs")
        seen = set()
        for output in outputs:
            if not isinstance(output, dict) or set(output) != {"id", "sha256"}:
                raise ValueError("Invalid preparation checkpoint output")
            layer_id = output["id"]
            if (not isinstance(layer_id, str) or not layer_id.strip() or layer_id in seen
                    or not _receipt_key(output["sha256"])):
                raise ValueError("Invalid or duplicate preparation checkpoint output")
            seen.add(layer_id)
    return receipts


def _receipts(collection):
    try:
        with collection.path(RECEIPTS).open("rb") as checkpoint:
            payload = checkpoint.read(MAX_CHECKPOINT_BYTES + 1)
    except FileNotFoundError:
        return {}
    if len(payload) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Preparation checkpoint exceeds its size budget")
    try:
        record = json.loads(payload, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid preparation checkpoint JSON") from error
    return _validate_receipts(record, collection.document["patient_id"])


def _checkpoint(collection, receipts):
    patient = collection.document["patient_id"]
    record = {"schema": SCHEMA, "patient": patient, "stages": receipts}
    _validate_receipts(record, patient)
    payload = json.dumps(record, allow_nan=False, separators=(",", ":")).encode()
    if len(payload) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Preparation checkpoint exceeds its size budget")
    with tempfile.NamedTemporaryFile(dir=collection.root, mode="wb", delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
            out.close()  # Windows cannot replace an open file
            os.replace(temporary, collection.path(RECEIPTS))
        finally:
            temporary.unlink(missing_ok=True)


@contextmanager
def _exclusive(collection):
    with collection.path(".preparation.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Preparation is already running for this study") from exc
        yield


def _environment_identity(environment):
    if not isinstance(environment, dict):
        return environment
    configuration = {key: value for key, value in environment.items() if key != "file_paths"}
    if isinstance(configuration.get("files"), dict):
        from .anatomy_model_identity import preparation_asset_identities

        configuration["files"] = preparation_asset_identities(configuration["files"])
    return configuration


def _model_input(collection, job):
    sid = job.get("series_id")
    source = collection.series(sid) if sid else {}
    inputs = {k: source.get(k) for k in ("id", "modality", "original", "data", "timepoint", "affine")}
    # Native models are independent of display registrations.
    dependencies = {}
    for key, value in job.get("options", {}).items():
        if key.endswith("_layer_id") and value:
            row = collection.layer(value)
            dependencies[key] = {k: row.get(k) for k in ("id", "revision", "data", "affine", "label_value")}
    return digest({"service": SCHEMA, "source": inputs, "model": job.get("model"),
                   "environment": _environment_identity(job.get("environment")), "options": job.get("options", {}),
                   "layers": dependencies, "transforms": job.get("transform_dependencies", {})})


def _stage(collection, job, receipts):
    stage = dict(job)
    stage.setdefault("label", stage.get("capability", stage["id"]).replace("_", " ").capitalize())
    stage["seriesId"] = stage.get("series_id")
    environment = stage.get("environment")
    if stage.get("model") == "rigid-registration":
        row = collection.series(stage["series_id"])
        parent = collection.series(stage["parent"])
        stage["inputKey"] = input_key(collection, row, parent)
        transform = collection.document["transforms"].get(row["id"], {})
        if (transform.get("status") in {"source-provided", "reviewed"}
                or matches_alignment_key(collection, row, parent, stage["inputKey"])):
            try:
                collection.registration_matrix(row["id"])
            except ValueError:
                pass
            else:
                stage.update(status="cached", reason="Source-bound " + transform["status"] + " alignment")
                return stage
    else:
        stage["inputKey"] = _model_input(collection, stage)
        if "environment" in stage:
            stage["environment"] = _environment_identity(environment)
    receipt = receipts.get(stage["id"], {})
    matches = receipt.get("inputKey") == stage["inputKey"]
    if not matches and receipt and stage.get("model") != "rigid-registration":
        from .anatomy_model_cache import legacy_model_environments

        output_ids = {output["id"] for output in receipt.get("outputs", [])}
        lineage = (row for row in collection.document["layers"] if row["id"] in output_ids
                   and row.get("source_series") == stage["seriesId"]
                   and row.get("preparation_input") == receipt["inputKey"])
        matches = any(receipt["inputKey"] == _model_input(collection, {**stage, "environment": legacy})
                      for legacy in legacy_model_environments(stage.get("model"), environment, lineage))
    if matches:
        if (stage.get("model") == "totalsegmentator-skull" and receipt["status"] == "failed"
                and receipt["reason"].startswith(("RuntimeError: worker_output_not_closed;",
                                                  "worker_output_not_closed;"))
                and stage["status"] in {"ready", "available"}):
            if stage["status"] == "ready":
                stage["reason"] = "Validate any retained zero-exit CT worker outputs before starting a new attempt"
            return stage
        if receipt["status"] in RETRY_STATUSES and stage["status"] in {"ready", "available"}:
            stage.update(status=receipt["status"], reason=receipt["reason"])
            if receipt["status"] == "empty_output" and stage.get("capability") == "tumor":
                # Older checkpoints saved only a generic message. Recover the
                # measurements from the original output bound to this attempt.
                outputs = {item["id"]: item["sha256"] for item in receipt["outputs"]}
                for layer in collection.document["layers"]:
                    if (layer["kind"] == "tumor" and layer["source_series"] == stage["seriesId"]
                            and layer.get("preparation_input") == receipt["inputKey"]
                            and outputs.get(layer["id"]) == layer.get("original_data", layer["data"])["sha256"]):
                        provenance = layer.get("provenance", {})
                        reason = empty_tumor_reason(provenance.get("native_rerun", provenance),
                                                    collection.series(stage["seriesId"])["modality"])
                        if reason:
                            stage["reason"] = reason
                            break
        elif receipt["status"] == "interrupted" and stage["status"] == "ready":
            stage.update(status="interrupted", reason=receipt["reason"])
        elif receipt["status"] == "cached" and receipt["outputs"]:
            rows = {r["id"]: r for r in collection.document["layers"]}
            try:
                for output in receipt["outputs"]:
                    row = rows[output["id"]]
                    stored = row.get("original_data", row["data"])
                    if output["sha256"] != stored["sha256"]:
                        raise ValueError("Output identity changed")
                    collection.array(stored)
            except (KeyError, OSError, ValueError):
                if stage["status"] == "ready":
                    stage["reason"] = "Previously prepared output is missing or changed; recompute from the source"
            else:
                stage.update(status="cached", reason="Prepared layers retained", outputs=receipt["outputs"])
    return stage


def _jobs(collection, options):
    from .anatomy_model_registry import preparation_model_jobs
    from .anatomy_tumor_coverage import retained_crop_jobs

    jobs = [*retained_crop_jobs(collection), *preparation_model_jobs(collection, **options)]
    if collection.document.get("reference_series"):
        for row, parent in alignment_pairs(collection):
            jobs.append({"id": "align-" + row["id"], "capability": "registration",
                         "model": "rigid-registration", "label": "Align " + row.get("label", row["modality"]),
                         "series_id": row["id"], "parent": parent["id"], "status": "ready",
                         "reason": "Estimate rigid display alignment; quantitative use requires review",
                         "depends_on": [] if parent["id"] == collection.document["reference_series"]
                         else ["align-" + parent["id"]]})
    if len({j["id"] for j in jobs}) != len(jobs):
        raise ValueError("Duplicate preparation stage identity")
    return jobs


def _source_jobs(collection, options, receipts):
    """Keep the original single-source stage ID bound across incremental imports."""
    jobs = _jobs(collection, options)
    renamed = {}
    for base in ("ct-skull", "vascular", "siam-tissues"):
        receipt = receipts.get(base)
        if not receipt:
            continue
        family = [job for job in jobs if job["id"] == base or job["id"].startswith(base + ":")]
        if len(family) < 2:
            continue
        output_ids = {item["id"] for item in receipt["outputs"]}
        owners = {row["source_series"] for row in collection.document["layers"] if row["id"] in output_ids}
        if not owners:
            # Failed and interrupted attempts have no output layer lineage.
            owners = {job["series_id"] for job in family if _model_input(collection, job) == receipt["inputKey"]}
        previous = next((job for job in family if owners == {job["series_id"]}), None)
        if previous is None or previous["id"] == base:
            continue
        preferred = next(job for job in family if job["id"] == base)
        renamed[base] = base + ":" + preferred["series_id"]
        renamed[previous["id"]] = base
    if renamed:
        for job in jobs:
            job["id"] = renamed.get(job["id"], job["id"])
            job["depends_on"] = [renamed.get(dep, dep) for dep in job.get("depends_on", [])]
    return jobs


def _plan(collection, options, receipts):
    stages = []
    for job in _source_jobs(collection, options, receipts):
        stage = _stage(collection, job, receipts)
        stages.append(stage)
        if fallback := offer_cpu_retry(collection, stage, receipts, _stage):
            stages.append(fallback)
    by_id = {stage["id"]: stage for stage in stages}
    for stage in stages:
        if stage["status"] not in RUNNABLE_STATUSES:
            continue
        for dependency in stage.get("depends_on", []):
            parent = by_id[dependency]
            if parent["status"] not in RUNNABLE_STATUSES | SATISFIED_STATUSES:
                stage.update(status="blocked", reason="Requires usable output from " + parent["label"])
                break
    return {"id": digest({"snapshot": collection.identity(), "options": options,
                          "stages": [(s["id"], s["inputKey"], s["status"]) for s in stages]}),
            "stages": stages}


def preparation_plan(collection, *, indication=None, include_dural_proxy=False, full_head_confirmed=False):
    options = dict(indication=indication, include_dural_proxy=include_dural_proxy,
                   full_head_confirmed=full_head_confirmed)
    return _plan(collection, options, _receipts(collection))


def _run_stage(candidate, stage, cancelled, progress):
    if stage["model"] == "monai-brats-0.5.4":
        from . import anatomy_brats
        return anatomy_brats.run(candidate, stage, cancelled)
    if stage["model"] == "restore-tumor-crop-coverage":
        from .anatomy_tumor_coverage import restore_retained_crop

        output = restore_retained_crop(candidate, stage["options"]["proposal_layer_id"])
        return "cached", "Recorded the native model crop from retained evidence", [output]
    if stage["model"] == "rigid-registration":
        ensure_alignment(candidate, series_id=stage["series_id"], cancelled=cancelled, progress=progress)
        return "cached", "Source-bound display alignment prepared", []
    if stage["model"] == CPU_MODEL:
        from .anatomy_synthstrip_fallback import reconstruct_cpu

        record = reconstruct_cpu(candidate, stage, cancelled=cancelled)
    else:
        record = anatomy_models.reconstruct(candidate, stage["series_id"], stage["model"],
                                            cancelled=cancelled, **stage.get("options", {}))
    before = {row["id"] for row in candidate.document["layers"]}
    result = anatomy_models.import_proposal(candidate, stage["series_id"], record)
    outputs = []
    extras = {(item["kind"], item["output_sha256"]) for item in record.get("extra_outputs", [])}
    for row in candidate.document["layers"]:
        provenance = row.get("provenance", {})
        checksum = provenance.get("output_sha256")
        same_model = row["source_series"] == stage["series_id"] and provenance.get("model") == record["model"]
        # Categorical adapters return a shared array. Binary adapters return
        # the layer ID and may also admit separately hashed companion masks.
        categorical = isinstance(result, dict) and checksum == record["output_sha256"]
        if (row["id"] not in before or row["id"] == result
                or (same_model and (categorical or (row["kind"], checksum) in extras))):
            outputs.append({"id": row["id"], "sha256": row.get("original_data", row["data"])["sha256"]})
            if row["id"] not in before:
                row["preparation_input"] = stage["inputKey"]
                if stage["model"] == CPU_MODEL:
                    row["label"] = "Brain envelope · SynthStrip CPU"
    if not outputs or record.get("foreground_voxels") == 0 or record.get("availability") == "empty_output":
        reason = empty_tumor_reason(record, candidate.series(stage["series_id"])["modality"]) if record.get("kind") == "tumor" else None
        return "empty_output", reason or "Model returned no labeled anatomy in its output field", outputs
    if len(outputs) == 1 and not candidate.mask(candidate.layer(outputs[0]["id"])).any():
        return "empty_output", "Layer is empty; anatomy remains unassessed", outputs
    return "cached", "Prepared " + str(len(outputs)) + " layer(s) for review", outputs


def prepare_anatomy(collection, *, on_stage=None, cancelled=None, retry_failed=False,
                    indication=None, include_dural_proxy=False, full_head_confirmed=False,
                    progress=None, plan_id=None):
    """Commit completed stages independently, keeping prior revisions on interruption."""
    cancelled = cancelled or (lambda: False)
    progress = progress or (lambda *args: None)
    options = dict(indication=indication, include_dural_proxy=include_dural_proxy,
                   full_head_confirmed=full_head_confirmed)
    outcomes = []
    with _exclusive(collection):
        current = PatientImagingCollection(collection.root)
        if current.identity() != collection.identity():
            raise ValueError("Patient changed; refresh preparation before running")
        receipts = _receipts(collection)
        plan = _plan(collection, options, receipts)
        if plan_id is not None and plan["id"] != plan_id:
            raise ValueError("Preparation inputs changed; refresh the proposed stages")
        completed = {}
        for index, initial in enumerate(plan["stages"]):
            if cancelled():
                raise InterruptedError("Preparation cancelled; completed stages are saved")
            if initial.get("depends_on") or initial.get("model") == "rigid-registration":
                jobs = {j["id"]: j for j in _source_jobs(collection, options, receipts)}
                stage = _stage(collection, jobs.get(initial["id"], initial), receipts)
            else:
                stage = initial
            state = stage["status"]
            reason = stage.get("reason") or ""
            published = False
            can_run = stage.get("retryable") is not False and (
                state in RUNNABLE_STATUSES or (retry_failed and state in RETRY_STATUSES | {CPU_RETRY_STATUS})
            )
            if can_run:
                if any(completed.get(dep) not in SATISFIED_STATUSES for dep in stage.get("depends_on", [])):
                    state, reason = "blocked", "A required preparation stage did not produce usable anatomy"
                else:
                    started = time.monotonic()
                    progress(index / len(plan["stages"]), stage["label"])
                    candidate = PatientImagingCollection(collection.root, collection.document)
                    expected = collection.identity()
                    interrupted = None
                    if stage["model"] == CPU_MODEL:
                        # An abandoned or interrupted supervisor is also an
                        # attempt. Persist the one-use budget before launch.
                        receipts[stage["id"]] = {
                            "status": "failed", "reason": "The one CPU retry was started",
                            "inputKey": stage["inputKey"], "outputs": [], "elapsedSeconds": 0,
                        }
                        _checkpoint(collection, receipts)
                    try:
                        state, reason, outputs = _run_stage(candidate, stage, cancelled,
                            lambda f, m: progress((index + f) / len(plan["stages"]), m))
                    except InterruptedError as error:
                        interrupted = error
                    except Exception as error:
                        # The adapter is isolated from revision and checkpoint commits.
                        # A failed optional worker cannot suppress independent stages.
                        state, reason, outputs = "failed", f"{type(error).__name__}: {error}"[:MAX_STAGE_REASON], []
                    if interrupted is not None or cancelled():
                        receipts[stage["id"]] = {
                            "status": "interrupted", "reason": "Previous attempt interrupted; resume to finish this stage",
                            "inputKey": stage["inputKey"], "outputs": [], "elapsedSeconds": time.monotonic() - started,
                        }
                        _checkpoint(collection, receipts)
                        raise InterruptedError("Preparation cancelled; completed stages are saved") from interrupted
                    if state != "failed" and candidate.identity() != expected:
                        from .anatomy_workspace import read_view, save_view
                        view = read_view(collection)
                        candidate.save("Prepare anatomy · " + stage["label"], expected=expected)
                        collection.document = candidate.document
                        collection._base_snapshot = candidate.document["snapshot_id"]
                        published = True
                        if view:
                            save_view(collection, {**view, "snapshotId": collection.identity()})
                    elif PatientImagingCollection(collection.root).identity() != expected:
                        raise ValueError("Patient changed during preparation; refresh the study")
                    receipts[stage["id"]] = {"status": state, "reason": reason, "inputKey": stage["inputKey"],
                                               "outputs": outputs, "elapsedSeconds": time.monotonic() - started}
                    _checkpoint(collection, receipts)
            completed[stage["id"]] = state
            outcome_status = "complete" if state == "cached" and published else state
            outcome = {"id": stage["id"], "label": stage["label"], "status": outcome_status, "reason": reason}
            if "device" in stage:
                outcome["device"] = stage["device"]
            outcomes.append(outcome)
            if on_stage:
                on_stage(outcome)
        return {"document": collection.document, "plan": _plan(collection, options, receipts), "outcomes": outcomes}


REHEARSAL_STAGES = (
    ("host", "Prepare registered anatomy", ("host.ressectionlab", "host-sources.json")),
    ("opening", "Check the assumed opening", ("host-rehearsal.ressectionlab", "landmarks.json", "opening-rule.json")),
    ("surfaces", "Build working surfaces", ("operative-source-surfaces.npz",)),
    ("vessels", "Fit vessel boundaries", ("host-rehearsal.ressectionlab", "operative-source-surfaces.npz", "landmarks.json")),
    ("pia", "Connect the cortical surface", ("source-pial-boundary.ressectionlab", "operative-source-surfaces.npz", "landmarks.json")),
    ("start", "Position the instruments", ("cusa-standoff.ressectionlab", "operative-source-surfaces.npz", "prepared-start.json")),
)

PREPARED_SOURCE = "preparedRehearsalSource"
# The full CUSA profile is checked at the start stage. Older saves still
# reference their original source mesh and never inherit a new tool pose.
PREPARED_START_CACHE = "start-site-v3"


def prepared_source(collection, start, sha256):
    """Reference the study's existing surface asset without duplicating it in a save."""
    scan = next((row for row in collection.document["series"]
                 if row["id"] == collection.document.get("reference_series")), {})
    label = str(scan.get("label") or scan.get("modality") or "Source imaging")[:256]
    return {"studyRoot": str(collection.root), "start": start.relative_to(collection.root).as_posix(),
            "sha256": sha256, "scanLabel": label}


def prepared_source_location(reference):
    if not isinstance(reference, dict) or set(reference) != {"studyRoot", "start", "sha256", "scanLabel"}:
        return None
    if not all(isinstance(value, str) for value in reference.values()):
        return None
    root = Path(reference["studyRoot"])
    if (not root.is_absolute() or not _receipt_key(reference["sha256"]) or len(reference["scanLabel"]) > 256
            or not re.fullmatch(r"rehearsal-cache/[a-f0-9]{64}/(?:field-v2/)?(?:corridor-b/)?start(?:-site-v[23])?",
                                reference["start"])):
        return None
    start = root / reference["start"]
    try:
        inside = start.resolve().is_relative_to(root.resolve())
    except (OSError, RuntimeError):
        return None
    if not inside:
        return None
    return root, start


def recover_prepared_source(case, package):
    """Locate an older save's study cache using the exact asset case identity."""
    from .surgical_source_surfaces import ASSET_NAME, source_asset_header

    if not case.metadata.get("surgical_properties", {}).get("preparedExposureV1"):
        return None
    cache = next((parent for parent in package.parents if parent.name == "rehearsal-cache"), None)
    if cache is None or not (cache.parent / "patient-anatomy.json").is_file():
        return None
    collection = PatientImagingCollection(cache.parent)
    for key, receipt in _receipts(collection).items():
        parts = key.split(":")
        if parts[0] != "rehearsal" or parts[-1] not in {"start", "start-site-v2", PREPARED_START_CACHE} or receipt["status"] != "cached":
            continue
        variant = ("field-v2/" if "field-v2" in parts else "") + ("corridor-b/" if "b" in parts else "")
        start = cache / parts[1] / variant / parts[-1]
        sha256 = next((row["sha256"] for row in receipt["outputs"] if row["id"] == ASSET_NAME), None)
        reference = prepared_source(collection, start, sha256)
        if not prepared_source_location(reference):
            continue
        summary = start / "prepared-start.json"
        if summary.is_file() and summary.stat().st_size <= 1024 ** 2:
            try:
                saved_case = json.loads(summary.read_text()).get("caseHash")
            except (OSError, ValueError, AttributeError):
                saved_case = None
            if saved_case == case.semantic_hash:
                return reference
        for directory in (start, start.parent / "pia"):
            try:
                header = source_asset_header(directory / ASSET_NAME)
            except (OSError, ValueError):
                continue
            if header.get("operativeCaseHash") == case.semantic_hash:
                return reference
    return None


def prepared_surface_asset(reference, *, case_hash=None, rebuild=False, check=lambda: None, progress=lambda *_: None):
    """Resolve the exact asset, or rebuild just the display stages from the cached opening."""
    from .patient_anatomy import file_hash
    from .surgical_source_surfaces import ASSET_NAME, source_asset_header

    location = prepared_source_location(reference)
    if location is None:
        return None
    root, start = location
    stage_root = start.parent
    destination = start / ASSET_NAME

    def matches(path):
        try:
            return (not path.is_symlink() and path.is_file() and path.stat().st_size <= 1024 ** 3
                    and file_hash(path, check=check) == reference["sha256"])
        except OSError:
            return False

    for path in (destination, stage_root / "pia" / ASSET_NAME):
        if matches(path):
            return path
    if not rebuild or not (root / "patient-anatomy.json").is_file():
        return None
    collection = PatientImagingCollection(root)
    paths = {name: stage_root / name for name, _, _ in REHEARSAL_STAGES}
    relative = Path(reference["start"])
    paths["host"] = root / "rehearsal-cache" / relative.parts[1] / "host"
    if not (paths["opening"] / "host-rehearsal.ressectionlab").is_file():
        return None

    with _exclusive(collection), tempfile.TemporaryDirectory(dir=stage_root) as scratch:
        progress(.1, "Rebuilding the patient’s operative surfaces")
        scratch = Path(scratch)
        key = f"rehearsal:{relative.parts[1]}:" + ("field-v2:" if "field-v2" in relative.parts else "")
        if "corridor-b" in relative.parts:
            key += "b:"
        receipts = _receipts(collection)
        if not any(row["id"] == ASSET_NAME and row["sha256"] == reference["sha256"]
                   for row in receipts.get(key + relative.name, {}).get("outputs", [])):
            return None
        vessels = "vesselMask" in json.loads((paths["host"] / "host-sources.json").read_text())
        # Reuse the closest checked predecessor. A lost final asset must not
        # invalidate a saved physical state or its preparation receipts.
        cached = None
        for name, _, outputs in reversed(REHEARSAL_STAGES[2:4]):
            if name == "vessels" and not vessels:
                continue
            expected = {row["id"]: row["sha256"] for row in receipts.get(key + name, {}).get("outputs", [])}
            if expected.keys() == set(outputs) and all(
                    (paths[name] / member).is_file() and file_hash(paths[name] / member, check=check) == expected[member]
                    for member in outputs):
                cached = name
                break
        stages = {"vessels": ("pia",), "surfaces": ("vessels", "pia"), None: ("surfaces", "vessels", "pia")}
        for name in stages[cached]:
            if name == "vessels" and not vessels:
                continue
            paths[name] = scratch / name
            _rehearsal_stage(name, paths[name], paths, collection, None, check,
                             lambda: progress({"surfaces": .2, "vessels": .5, "pia": .7}[name],
                                              "Rebuilding the patient’s operative surfaces"))
        rebuilt = paths["pia"] / ASSET_NAME
        if not matches(rebuilt) or source_asset_header(rebuilt).get("operativeCaseHash") != case_hash:
            return None
        check()
        start.mkdir(exist_ok=True)
        os.replace(rebuilt, destination)
        return destination


def _rehearsal_stage(name, output, paths, collection, inputs, check, log, candidate=None):
    from argparse import Namespace
    # These are the same chain entry points used by the command-line reproductions.
    from scripts import (build_operative_source_surfaces as surfaces, plan_opening_by_rule as opening,
                         prepare_host_vessel_lumens as vessels, rehearse_host_glioma as rehearsal)
    from .surgical_patient import prepare_rehearsal_host

    if name == "host":
        prepare_rehearsal_host(collection, inputs, output, check=check)
    elif name == "opening":
        opening.plan_opening(Namespace(
            host=paths["host"] / "host.ressectionlab", directory=output,
            margin_mm=5., radius_range=(18., 30.), separation_deg=0., first=None,
            tilts=(3., 6., 9.), bearings=8, radius_step=2., corridors=1,
            budget_seconds=900., prepared_exposure=True, dural_margin_mm=7., candidate_rule=None,
        ), check=check, log=lambda message: log(), compact=candidate is None, candidate=candidate, working_field=True)
    elif name == "surfaces":
        def surface_progress(_message):
            check()
            log()

        surfaces.build_source_surfaces(
            paths["opening"] / "host-rehearsal.ressectionlab",
            surfaces.converted_host_paths(paths["host"] / "host-sources.json"), output,
            log=surface_progress, check=check,
        )
    elif name == "vessels":
        vessels.bind_vessel_lumens(paths["opening"] / "host-rehearsal.ressectionlab",
                                 paths["surfaces"] / "operative-source-surfaces.npz",
                                 paths["opening"] / "landmarks.json", output, check=check)
    elif name == "pia":
        bound_vessels = "vesselMask" in json.loads((paths["host"] / "host-sources.json").read_text())
        anatomy = paths["vessels" if bound_vessels else "opening"]
        asset = paths["vessels" if bound_vessels else "surfaces"]
        surfaces.bind_pial_boundary(anatomy / "host-rehearsal.ressectionlab",
                                    asset / "operative-source-surfaces.npz", output,
                                    anatomy / "landmarks.json", check=check)
    elif name == "start":
        landmarks = json.loads((paths["pia"] / "landmarks.json").read_text())
        rehearsal.prepare_start(paths["pia"] / "source-pial-boundary.ressectionlab", output,
                                landmarks, stepping_revision=3, check=check)


def prepare_for_rehearsal(collection, *, target_layer_id=None, vessel_layer_id=None, run=False, explore=False,
                          corridor_id=None, check=None, progress=None):
    """Resume the operative derivative without changing the patient's native study."""
    from contextlib import nullcontext
    import shutil
    from .patient_anatomy import file_hash
    from .surgical_patient import rehearsal_inputs

    check = check or (lambda: None)
    progress = progress or (lambda *args: None)
    started = time.monotonic()
    with _exclusive(collection) if run or explore else nullcontext():
        check()
        current = PatientImagingCollection(collection.root)
        if current.identity() != collection.identity():
            raise ValueError("Patient changed; refresh preparation before running")
        try:
            inputs = rehearsal_inputs(collection, target_layer_id, vessel_layer_id=vessel_layer_id)
        except ValueError as error:
            return {"status": "blocked", "reason": str(error), "outcomes": []}
        reference, head, _, selected = inputs
        vessel = selected[1][0] if len(selected) > 1 else None
        head_layers = [member[0] for member in head.get("rehearsal_members", ())]
        def stage_name(layer):
            provenance = layer.get("provenance", {})
            model = provenance.get("model")
            if isinstance(model, dict):
                model = model.get("name")
            if isinstance(model, str) and model:
                return model
            return "Model estimate" if provenance.get("kind") == "image_derived_estimate" else "Supplied annotation"

        evidence = {"headStages": list(dict.fromkeys(str(stage_name(layer)) for layer in head_layers)),
                    "lesionStage": str(stage_name(selected[0][0])),
                    "vesselStage": str(stage_name(vessel)) if vessel else None}
        configuration = Path(__file__).resolve().parents[2] / "desktop/src/integrated-configuration.json"
        input_key = digest({"operation": "prepare-for-rehearsal-v2", "configuration": file_hash(configuration),
                            "patient": current.identity(), "reference": reference["id"], "head": head["id"],
                            "lesion": selected[0][0]["id"], "vessels": vessel["id"] if vessel else None})
        root = collection.path(f"rehearsal-cache/{input_key}")
        receipts = _receipts(collection)
        region_status = receipts.get("brain-regions", {}).get("status")
        notices = (["Brain-region reconstruction did not complete. Rehearsal preparation can continue "
                    "with the full-head reconstruction. Missing region labels remain unknown."]
                   if region_status in RETRY_STATUSES else [])
        unknown_vessels_notice = ("Vessels are UNKNOWN. There is no usable angiography layer selected for this rehearsal. "
                                  "Preparation can show the modeled anatomy without checking vessel clearance.")
        if vessel is None:
            notices.append(unknown_vessels_notice)
        if head_layers and "csf" not in head["rehearsal_roles"]:
            notices.append("Cerebrospinal fluid labels are UNKNOWN. The prepared field uses the available brain and skull labels.")
        proposal = root / "corridors.json"
        record = json.loads(proposal.read_text()) if proposal.is_file() else None
        corridors = record["corridors"] if record else []
        corridor = next((row for row in corridors if row["id"] == corridor_id), None)
        if corridor_id is not None and not corridor:
            return {"status": "blocked", "reason": "Review the available rehearsal corridors again.", "outcomes": []}
        candidate = {"hostCaseHash": record["hostCaseHash"], "chosen": corridor["candidate"]} if corridor else None
        alternative = corridor_id == "b"
        def variant(corridor):
            return "field-v2/corridor-b" if corridor == "b" else "field-v2"

        paths = {name: root / name if name == "host" else root / variant(corridor_id) / (
                 PREPARED_START_CACHE if name == "start" else name)
                 for name, _, _ in REHEARSAL_STAGES}

        def published_corridor(row):
            result = {k: v for k, v in row.items() if k != "candidate"}
            prefix = root / variant(row["id"])
            key = f"rehearsal:{input_key}:field-v2:{'b:' if row['id'] == 'b' else ''}"
            proof = receipts.get(key + PREPARED_START_CACHE, {})
            start = prefix / PREPARED_START_CACHE
            package = start / "cusa-standoff.ressectionlab"
            if proof.get("status") == "cached" and package.is_file():
                from scripts.plan_opening_by_rule import prepared_corridor
                from .imaging import load_case

                check()
                result["prepared"] = prepared_corridor(
                    load_case(paths["host"] / "host.ressectionlab"), package,
                    json.loads((start / "prepared-start.json").read_text()),
                    json.loads((prefix / "opening/opening-rule.json").read_text()), row,
                )
            else:
                keys = [key + name for name, _, _ in REHEARSAL_STAGES[1:-1]] + [key + PREPARED_START_CACHE]
                failure = next((receipts[item]["reason"] for item in keys
                                if receipts.get(item, {}).get("status") == "failed"), None)
                if failure:
                    result["refusal"] = failure
            return result

        def stage_key(name):
            if name == "host":
                return f"rehearsal:{input_key}:host"
            key = PREPARED_START_CACHE if name == "start" else name
            return f"rehearsal:{input_key}:field-v2:{'b:' if alternative else ''}{key}"

        outcomes = []
        ready = True
        rebuild = False
        stages = REHEARSAL_STAGES[:1] if explore else REHEARSAL_STAGES
        find_corridors = ("corridors", "Find distinct rehearsal corridors", ())
        progress_stages = [*stages, find_corridors] if explore else stages
        stage_rows = {name: {"id": name, "label": label, "status": "ready"}
                      for name, label, _ in progress_stages}

        def publish(fraction, message, row=None):
            if row is not None:
                stage_rows[row["id"]] = row
            progress(fraction, message, {"rehearsalStages": list(stage_rows.values())})

        if run or explore:
            publish(0., "Checking the study for rehearsal")
        for index, (name, label, artifacts) in enumerate(stages):
            check()
            if name == "vessels" and not vessel:
                row = {"id": name, "label": label, "status": "unavailable",
                       "reason": "Vessels are UNKNOWN", "elapsedSeconds": 0.}
                outcomes.append(row)
                if run:
                    publish((index + 1) / len(progress_stages), row["reason"], row)
                continue
            stage_started = time.monotonic()
            stage_id = stage_key(name)
            output = paths[name]
            previous = receipts.get(stage_id, {})
            expected = {item["id"]: item["sha256"] for item in previous.get("outputs", [])}
            cached = (ready and not rebuild and previous.get("status") == "cached" and expected.keys() == set(artifacts)
                      and all((output / file).is_file() and not (output / file).is_symlink() for file in artifacts))
            if ready and (run or explore):
                publish(index / len(progress_stages), label, {"id": name, "label": label, "status": "running"})
            if cached and (run or explore):
                cached = all(file_hash(output / file, check=check) == expected[file] for file in artifacts)
            status, reason = ("cached", "Prepared output retained") if cached else ("ready", "")
            if not ready:
                status, reason = "blocked", "Requires the previous preparation stage"
            elif (run or explore) and not cached:
                # Clear downstream receipts before publishing new upstream files.
                # A subsequent resume must never accept an older derivative.
                if not rebuild:
                    for downstream, _, _ in REHEARSAL_STAGES[index + 1:]:
                        receipts.pop(stage_key(downstream), None)
                        if name == "host":
                            for corridor_prefix in ("", "b:"):
                                key = PREPARED_START_CACHE if downstream == "start" else downstream
                                receipts.pop(f"rehearsal:{input_key}:field-v2:{corridor_prefix}{key}", None)
                    if name == "host":
                        proposal.unlink(missing_ok=True)
                    _checkpoint(collection, receipts)
                    rebuild = True
                if output.exists():
                    def tolerate_removed_sidecar(_function, _path, error):
                        # On exFAT, macOS can unlink a file's AppleDouble sidecar
                        # before the directory walk reaches that entry.
                        if not isinstance(error, FileNotFoundError):
                            raise error

                    shutil.rmtree(output, onexc=tolerate_removed_sidecar)
                output.parent.mkdir(parents=True, exist_ok=True)

                try:
                    _rehearsal_stage(name, output, paths, collection, inputs, check,
                                     lambda: publish(index / len(progress_stages), label), candidate)
                    check()
                    if PatientImagingCollection(collection.root).identity() != current.identity():
                        raise ValueError("Patient changed during preparation")
                    hashes = [{"id": file, "sha256": file_hash(output / file, check=check)} for file in artifacts]
                    status, reason = "complete", "Prepared output saved"
                except InterruptedError:
                    receipts[stage_id] = {"status": "interrupted", "reason": "Resume to finish this stage",
                                          "inputKey": input_key, "outputs": [],
                                          "elapsedSeconds": time.monotonic() - stage_started}
                    _checkpoint(collection, receipts)
                    raise
                except (ValueError, OSError, RuntimeError) as error:
                    import logging
                    logging.getLogger(__name__).exception("Rehearsal preparation failed during %s", name)
                    status = "failed"
                    if name == "opening":
                        from scripts.plan_opening_by_rule import PreparedOpeningRefused

                        if isinstance(error, PreparedOpeningRefused) and error.reflected_tissue_blocked:
                            reason = ("Tissue moved aside for the assumed opening still blocks this corridor. "
                                      "Choose another corridor in Plan.")
                        elif isinstance(error, PreparedOpeningRefused) and error.outside_dural_footprint:
                            reason = ("The instrument's path falls outside the assumed opening in the dura. "
                                      "Choose another corridor in Plan.")
                        else:
                            reason = "The opening search could not establish a stable exposure from the available anatomy."
                    elif name == "vessels" and str(error) == "VESSEL_LUMEN_SOURCE_PATHS_REQUIRED":
                        reason = ("The selected angiography estimate could not support a vessel boundary in this "
                                  "working field. Preparation stopped at this corridor.")
                    elif name == "start":
                        if str(error).startswith(("PATCH_CENTRE_UNKNOWN:", "STANDOFF_SURFACE_UNKNOWN:")):
                            reason = ("Preparation could not find a supported site on the registered cortical "
                                      "surface inside this opening for the instrument.")
                        else:
                            reason = "The instruments could not be placed at the prepared field with the required clearance."
                    else:
                        reason = f"{label} could not finish. Check the source reconstruction and alignment, then retry."
                    hashes = []
                receipts[stage_id] = {"status": "cached" if status == "complete" else status,
                                      "reason": reason, "inputKey": input_key, "outputs": hashes,
                                      "elapsedSeconds": time.monotonic() - stage_started}
                _checkpoint(collection, receipts)
            elif previous.get("status") in {"failed", "interrupted"}:
                status, reason = previous["status"], previous["reason"]
            elapsed = (time.monotonic() - stage_started if run or explore
                       else previous.get("elapsedSeconds", 0.))
            outcomes.append({"id": name, "label": label, "status": status, "reason": reason,
                             "elapsedSeconds": elapsed if status != "blocked" else 0.})
            ready = status in {"complete", "cached"}
            if name == "host" and ready and vessel and head_layers:
                source_paths = json.loads((output / "host-sources.json").read_text())
                if "vesselMask" not in source_paths:
                    vessel = None
                    evidence["vesselStage"] = None
                    notices.append(unknown_vessels_notice)
            if run or explore:
                message = f"{label} · {reason}" if ready else "Preparation stopped"
                publish((index + int(ready)) / len(progress_stages), message, outcomes[-1])
        if explore and ready and (record is None or rebuild):
            from scripts.plan_opening_by_rule import explore_openings
            search_started = time.monotonic()
            publish(.5, find_corridors[1], {"id": "corridors", "label": find_corridors[1], "status": "running"})
            record = explore_openings(paths["host"] / "host.ressectionlab", check=check)
            corridors = record["corridors"]
            with tempfile.NamedTemporaryFile(dir=root, mode="w", delete=False) as out:
                temporary = Path(out.name)
                try:
                    json.dump(record, out, allow_nan=False)
                    out.close()
                    os.replace(temporary, proposal)
                finally:
                    temporary.unlink(missing_ok=True)
            outcomes.append({"id": "corridors", "label": find_corridors[1], "status": "complete",
                             "elapsedSeconds": time.monotonic() - search_started})
            publish(1., "Rehearsal corridors ready", outcomes[-1])
        elif explore and ready:
            outcomes.append({"id": "corridors", "label": find_corridors[1], "status": "cached", "elapsedSeconds": 0.})
            publish(1., "Rehearsal corridors ready", outcomes[-1])
        if explore:
            published = [published_corridor(row) for row in corridors]
            return {"status": "available" if ready else "failed", "outcomes": outcomes, "notices": notices, "evidence": evidence,
                    "corridors": published, "preparedCorridorIds": [row["id"] for row in published if "prepared" in row],
                    "wallSeconds": time.monotonic() - started}
        result = {"status": "prepared" if ready else "failed" if run else "available", "notices": notices, "evidence": evidence,
                  "outcomes": outcomes, "wallSeconds": time.monotonic() - started}
        if ready:
            result["packagePath"] = str(paths["start"] / "cusa-standoff.ressectionlab")
            surface_sha = next(row["sha256"] for row in receipts[stage_key("start")]["outputs"]
                               if row["id"] == "operative-source-surfaces.npz")
            result[PREPARED_SOURCE] = prepared_source(collection, paths["start"], surface_sha)
        if run and corridor is not None:
            result["corridors"] = [published_corridor(corridor)]
        if ready and run:
            prepared = result.get("corridors", [{}])[0].get("prepared", {})
            access = (prepared.get("workingField") or {}).get("cusaAccess")
            publish(1., "Opening prepared · view only" if access == "view-only" else "Ready to rehearse")
        return result
