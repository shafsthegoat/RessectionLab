"""Generated controls only: no acquired images, private labels or models.

The small fabricated manifests exercise the acquired-source adapter contract;
they are not evidence of patient QC. Optional historical-file parity is invoked
by the owning source test command, without changing the import path in this test.
"""
from dataclasses import replace

import numpy as np

from resectionlab.core import semantic_digest
from resectionlab import native_spatial_task as native
from resectionlab.native_proposals import SUPPLIED_GOAL_REGION, NominalCavityProposalConfig

UNION = native.SUPPLIED_TUMOR_UNION_OCCUPANCY
RAW = native.RAW_CEREBRUM_OCCUPANCY






def contract(built, inputs):
    case, binding, qc, protocol = built
    return case, dict(cohort_bytes=inputs["cohort_bytes"], source_binding=binding,
        qc_receipt=qc, protocol=protocol)


def rebind(args):
    digest = semantic_digest(args["source_binding"])
    args["qc_receipt"]["public_source_binding_hash"] = digest
    args["protocol"]["public_source_binding_hash"] = digest
    args["protocol"]["qc_receipt_hash"] = semantic_digest(args["qc_receipt"])




















def test_exact_union_native_removal_changes_only_declared_removable_domain():
    old = native.make_native_opening_task().case
    target = np.zeros(old.observed_support.shape, np.float32); target[4, 4, 4:7] = 1
    common = dict(track="annotation_assisted", target_source_kind="supplied_annotation",
        target_derivation="generated supplied target control", nominal_target=target, reference_target=target,
        target_semantics=SUPPLIED_GOAL_REGION, proposal_mode="nominal_cavity_v1",
        proposal_config=NominalCavityProposalConfig(tuple((a, b) for a in (-1, 0, 1) for b in (-1, 0, 1))))
    raw = replace(old, support_source_kind="supplied_annotation", **common)
    union = replace(raw, observed_support=raw.observed_support | (target > 0),
        occupancy_source_support=raw.observed_support, support_source_kind=native.DERIVED_OCCUPANCY_SOURCE_KIND,
        support_derivation="generated explicit S union T material assumption")
    tasks = [native.NativeSpatialTask(case, max_steps=2) for case in (raw, union)]
    for task, last in zip(tasks, (5, 6)):
        def pick(tool, voxel):
            return next(r["action_id"] for r in task.candidate_inventory()["emitted"]
                if r["feasible"] and r["tool_id"] == tool and r["voxel"] == list(voxel))
        task.step(pick("short-wide-opener", (4, 4, 1)))
        task.step(pick("long-narrow-cutter", (4, 4, last)))
        assert not np.any(task._engine.removed_mask & ~task.case.observed_support)
        assert task.independent_geometry_check().feasible
        assert task.metrics()["supplied_goal_region"]["full_region_membership_mm3"] == 3
    assert not tasks[0]._engine.removed_mask[4, 4, 6]
    assert tasks[1]._engine.removed_mask[4, 4, 6]
    assert tasks[0].metrics()["target_removed_mm3"] == 2
    assert tasks[1].metrics()["target_removed_mm3"] == 3
