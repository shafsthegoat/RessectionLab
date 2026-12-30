"""Saved structural evidence stays reviewable when the old model import is closed."""
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import nibabel as nib
import numpy as np
import pytest

from resectionlab.core import array_digest
from resectionlab.data_policy import DataPolicyError
from resectionlab.imaging import (
    ImagingError, file_sha256, import_brain_extraction_evidence, load_case,
    load_nifti_case, save_case,
)
from resectionlab.structural_evidence import BrainEnvelopeReview, StructuralEvidence, structural_frame_hash


def write(path, values, affine=None):
    image = nib.Nifti1Image(np.asarray(values, np.float32), np.eye(4) if affine is None else affine)
    image.header.set_xyzt_units("mm")
    nib.save(image, path)
    return path


@pytest.fixture
def inputs(tmp_path):
    shape = (8, 9, 10)
    source = write(tmp_path / "t1.nii.gz", np.indices(shape)[0])
    target = np.zeros(shape)
    target[2:4, 3:5, 4:6] = 1
    target_path = write(tmp_path / "target.nii.gz", target)
    mask = np.ones(shape)
    mask[2, 3, 4] = 0
    mask_path = write(tmp_path / "main_mask.nii.gz", mask)
    report_path = tmp_path / "brain_extraction_report.json"
    report_path.write_text(json.dumps({"fixture": "simulated structural envelope"}))
    case = load_nifti_case(source, target_path, metadata={"structural_coverage": "full_head",
                                                        "allow_nonzero_mri_access_support": False})
    evidence = StructuralEvidence(
        "generated-envelope", mask, array_digest(case.mri), structural_frame_hash(case),
        file_sha256(source), None, file_sha256(report_path), "generated test envelope",
        provenance="simulated",
    )
    return case, {"source_image_path": source, "mask_path": mask_path,
                  "report_path": report_path, "variant": "main"}, evidence


def test_saved_envelope_is_display_only_and_source_bound(inputs):
    case, _, evidence = inputs
    updated = case.revised(structural_evidence={evidence.evidence_id: evidence})
    assert updated.brain_mask is None
    assert updated.planning_hash == case.planning_hash
    assert updated.semantic_hash != case.semantic_hash
    assert updated.revision == case.revision + 1
    assert not case.structural_evidence
    assert evidence.review_status == "review_required"
    assert evidence.cortical_access_permitted is False
    assert updated.metadata["allow_nonzero_mri_access_support"] is False
    with pytest.raises(ValueError):
        evidence.mask.setflags(write=True)


def test_current_case_image_or_frame_change_rejects_stale_extraction(inputs):
    case, _, evidence = inputs
    changed_mri = case.mri.copy()
    changed_mri[1, 1, 1] += 1
    changed_affine = case.affine.copy()
    changed_affine[0, 3] = 1
    for changed in (case.revised(mri=changed_mri), case.revised(affine=changed_affine)):
        with pytest.raises(ValueError, match="another source image or physical frame"):
            evidence.assert_matches(changed)
    with pytest.raises(ValueError, match="source file is absent"):
        replace(evidence, source_file_sha256="e" * 64).assert_matches(case)


def test_legacy_import_refuses_before_reading_artifacts(tmp_path):
    with pytest.raises(DataPolicyError, match="SYNTHETIC_MODEL_INELIGIBLE"):
        import_brain_extraction_evidence(None, source_image_path=tmp_path / "absent.nii.gz",
            mask_path=tmp_path / "mask.nii.gz", report_path=tmp_path / "report.json", variant="main")
    assert not list(tmp_path.iterdir())


def test_bundle_preserves_unreviewed_evidence_and_hash_bound_review(inputs, tmp_path):
    case, _, evidence = inputs
    proposed = case.revised(structural_evidence={evidence.evidence_id: evidence})
    path = save_case(proposed, tmp_path / "evidence.rslcase")
    reopened = load_case(path)
    assert reopened.semantic_hash == proposed.semantic_hash
    assert reopened.planning_hash == case.planning_hash
    evidence = next(iter(reopened.structural_evidence.values()))
    assert evidence.review_status == "review_required" and reopened.brain_mask is None
    review = BrainEnvelopeReview(evidence.evidence_hash, "synthetic-test-reviewer",
                                  datetime(2026, 10, 4, tzinfo=timezone.utc), "accepted",
                                  "Synthetic persistence test only; no patient review occurred")
    reviewed_evidence = replace(evidence, review=review)
    reviewed = reopened.revised(structural_evidence={evidence.evidence_id: reviewed_evidence})
    restored = load_case(save_case(reviewed, tmp_path / "reviewed-fixture.rslcase"))
    assert restored.structural_evidence[evidence.evidence_id].review_status == "accepted"
    assert restored.structural_evidence[evidence.evidence_id].cortical_access_permitted is False
    assert restored.brain_mask is None
    assert restored.planning_hash == case.planning_hash


def test_bundle_rejects_forged_review_status(inputs, tmp_path):
    case, _, evidence = inputs
    path = save_case(case.revised(structural_evidence={evidence.evidence_id: evidence}), tmp_path / "forged.rslcase")
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        arrays = archive.read("arrays.npz")
    next(iter(manifest["structural_evidence"].values()))["manifest"]["review_status"] = "accepted"
    with ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("arrays.npz", arrays)
    with pytest.raises(ImagingError, match="INVALID_BUNDLE_DATA"):
        load_case(path)


def test_attach_cli_refuses_before_reading_source_or_creating_output(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts/attach_brain_evidence.py"
    output = tmp_path / "exports" / "with_evidence.rslcase"
    result = subprocess.run([sys.executable, str(script), "--case", str(tmp_path / "missing.rslcase"),
                             "--source-image", str(tmp_path / "missing.nii.gz"),
                             "--report", str(tmp_path / "missing.json"), "--output", str(output)],
                            text=True, capture_output=True)
    assert result.returncode == 2 and "SYNTHETIC_MODEL_INELIGIBLE" in result.stderr
    assert not output.parent.exists()


@pytest.mark.parametrize("alias", ["case", "source", "report", "mask"])
def test_attach_cli_rejects_overwriting_known_source_artifacts(inputs, tmp_path, alias):
    case, kwargs, _ = inputs
    original = save_case(case, tmp_path / "original.rslcase")
    protected = {"case": original, "source": kwargs["source_image_path"],
                 "report": kwargs["report_path"], "mask": kwargs["mask_path"]}
    before = {name: path.read_bytes() for name, path in protected.items()}
    script = Path(__file__).resolve().parents[1] / "scripts/attach_brain_evidence.py"
    result = subprocess.run([sys.executable, str(script), "--case", str(original),
                             "--source-image", str(kwargs["source_image_path"]),
                             "--report", str(kwargs["report_path"]), "--output", str(protected[alias])],
                            text=True, capture_output=True)
    assert result.returncode == 2
    assert all(path.read_bytes() == before[name] for name, path in protected.items())
