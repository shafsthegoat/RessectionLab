"""Independent saved-JSON and mocked-boundary review; no patient/native execution."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from resectionlab.core import array_digest, freeze_json
from resectionlab.simulation import RewardSpec

REPOSITORY = Path(__file__).resolve().parents[1]
ORIGINAL_PATH = REPOSITORY / "artifacts/pat05-real-geometric-learning-v1/declaration-input.json"
RECEIPT_PATH = REPOSITORY / "artifacts/pat05-real-geometric-learning-v1/receipt.json"
ORIGINAL = json.loads(ORIGINAL_PATH.read_text())
SAVED_BYTES = RECEIPT_PATH.read_bytes()
SAVED_GRID = json.loads(SAVED_BYTES)["initial_task_metrics"]["native_grid_reconciliation"]
GRID_FIELDS = tuple(sorted(SAVED_GRID))




def fake_task(grid=None, objective=None, max_steps=3):
    return SimpleNamespace(case=SimpleNamespace(_grid_record=freeze_json(copy.deepcopy(SAVED_GRID if grid is None else grid))),
        reward_spec=RewardSpec(**(ORIGINAL["objective"] if objective is None else objective)), max_steps=max_steps)




def record_with_binding(binding):
    return {"members": {"sub-PAT05": {"member": copy.deepcopy(ORIGINAL["member"]),
                                     "complete_native_grid_binding": binding}}}


def changed(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, float):
        return float(np.nextafter(value, np.inf))
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "-changed"
    if isinstance(value, list):
        result = copy.deepcopy(value)
        result[0] = changed(result[0])
        return result
    raise AssertionError("Uncovered grid-field type")




def test_matrix_hash_is_not_the_composite_structural_frame_hash():
    matrix = np.asarray(SAVED_GRID["original_affine_ras_mm"], dtype=np.float64)
    assert array_digest(matrix) == SAVED_GRID["original_affine_hash"]
    assert SAVED_GRID["original_affine_hash"] != ORIGINAL["member"]["research_support_acknowledgment"]["source_frame_hash"]
    assert SAVED_GRID["source_image_hash"] == ORIGINAL["member"]["research_support_acknowledgment"]["source_image_hash"]
    assert SAVED_GRID["support_hash"] == ORIGINAL["member"]["research_support_acknowledgment"]["mask_hash"]























