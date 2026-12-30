"""Check the distinct matrix, frame and source hashes in the saved receipt."""
import json
from pathlib import Path

import numpy as np

from resectionlab.core import array_digest

REPOSITORY = Path(__file__).resolve().parents[1]
ORIGINAL_PATH = REPOSITORY / "artifacts/pat05-real-geometric-learning-v1/declaration-input.json"
RECEIPT_PATH = REPOSITORY / "artifacts/pat05-real-geometric-learning-v1/receipt.json"
ORIGINAL = json.loads(ORIGINAL_PATH.read_text())
SAVED_GRID = json.loads(RECEIPT_PATH.read_bytes())["initial_task_metrics"]["native_grid_reconciliation"]


def test_matrix_hash_is_not_the_composite_structural_frame_hash():
    matrix = np.asarray(SAVED_GRID["original_affine_ras_mm"], dtype=np.float64)
    assert array_digest(matrix) == SAVED_GRID["original_affine_hash"]
    assert SAVED_GRID["original_affine_hash"] != ORIGINAL["member"]["research_support_acknowledgment"]["source_frame_hash"]
    assert SAVED_GRID["source_image_hash"] == ORIGINAL["member"]["research_support_acknowledgment"]["source_image_hash"]
    assert SAVED_GRID["support_hash"] == ORIGINAL["member"]["research_support_acknowledgment"]["mask_hash"]
