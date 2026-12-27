# Shared surgical protection

`SurgicalEngine` now owns the critical-structure exclusion checks used by desktop and RL actions. The RL subclass only adds reward ledgers. Supplied masks remain explicit, source-bound research evidence; their names do not create anatomy or establish anatomical completeness.

```python
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_rl_protection import GuardConfig, load_protection

protection = load_protection(scene, "rl-protection.json")
engine = SurgicalEngine(scene, protection=protection, guard_config=GuardConfig(
    require_critical_coverage=True, critical_max_displacement_mm=0.))
```

Both slots' swept working geometry and shafts are checked before each physical microstep, including parked inactive instruments. Before a microstep commits, the shared engine also checks protected source-cell removal, cut endpoints, continuous displacement, displacement of an indirectly grasped fragment, generic thermal exposure, drill temperature/dose increases, and V2 vessel injury. A displaced protected raster is checked against the instruments again. A protected-structure refusal discards the complete proposed action, including any tentative treatment earlier in that stroke. Previously accepted actions remain intact. Ordinary cutting-progress and non-protection contact stops retain their partial-action semantics. RL strain/proximity ledgers update only after the common checks pass.

The default displacement allowance is zero. A nonzero allowance follows the same lattice occupancy used for collision and rendering; it does not certify a displacement as safe. Registered masks may overlap a tumor label, and the protected source membership still wins for exclusion and reward eligibility.

Case anatomy layers can explicitly declare `protected: true` or `critical: true`, with an optional `structure_id`. Explicit mapping regions accept the same flags and optional `structureId`. `from_case` preserves their complete original masks in source-bound `protectedAnatomyV1` records before categorical ownership is assigned. Every engine constructor binds these exclusions automatically, and a supplementary protection manifest cannot erase their membership. Display names and generic brain material never imply anatomical evidence. Missing brainstem/other coverage remains unknown; automatic protection of a declared exclusion does not establish completeness.

An explicit `reviewedTaskDomainV1` restriction is also enforced inside the engine transaction before effects. Direct planner skills and manual desktop commands therefore share the same whole-tool restriction against unreviewed space. The desktop retains its additional capability gates for unsupported autonomous tasks.

## Guarded mode and injury mode

Guarded mode is the default: an unsafe physical microstep is refused and the tissue is untouched (an earlier part of the stroke still commits as `partial`). A scene may instead declare `surgicalInjuryV1` (`src/resectionlab/surgical_injury.py`, defaults from `default_profile()`) with `mode: 'injury'`, so a surgeon sees what the unsafe move does. `mode: 'guarded'` keeps the refusals but carries the empty injury ledger. Without the property every transition, metric and state id is unchanged.

In injury mode, `injury.admit()` converts these physical refusals in `_physical_substep_reference` and the motion continues:

- `SHAFT_COLLISION`, `RETAINED_TISSUE_COLLISION` (passive tip, CUSA body, fluid nozzle), `WITHDRAWAL_PATH_BLOCKED` and `POST_DEFORMATION_SHAFT_COLLISION` are blunt contact. Each touched soft-tissue, tumour, membrane, functional or vessel cell gains a contusion dose (substep seconds x `forceN`, else `defaultForceN`). Past `contusionDoseThresholdNs` the cell is `contused` and stays in place. Once the rigid part has travelled `lacerationTravelMm` through it, the cell is `lacerated` and removed.
- `UNSUPPORTED_MATERIAL` and `OTHER_ACTIVE_TOOL_UNSUPPORTED_MATERIAL` from a cutting or aspirating part (effects remove, incise, transect, kerf, sheet_cut) lacerate the contacted cells at once. A drill or craniotome on dura or cortex is recorded as a `plunge`. Vessel cells are listed by id in `vesselInjured` and added to `state['removed']`, so a bleeding model reading removal can open a wound. A non-cutting part on unsupported soft material is blunt contact.
- `ATTACHMENT_PREVENTS_DISPLACEMENT` and `SEPARATE_ATTACHMENTS_BEFORE_DISPLACEMENT` (tumour forceps pull) avulse the attachment. Its id joins `separatedAttachments`, and its cells are recorded as contused.
- `PROTECTED_STRUCTURE` checks record the named structure and mechanism instead of refusing. Clearance entry is a `protected_clearance` event, and indirect removal, cut, displacement, heat or vessel damage is a `protected_structure_injury` event.

These still refuse: contact with bone, unknown or fluid material; `TOOL_COLLISION`; `DISPLACEMENT_COLLISION` (occupancy cannot hold two materials in one cell); `VESSEL_COMPLIANT_CONTACT_LIMIT` and `VESSEL_ATTACHMENT_LOAD_LIMIT` (the compliant rod model has no rupture law); `OPERATIVE_REFLECTION_TRACTION_LIMIT` (flap tear lives in the operative exposure module; `injury.tear()` records a hinge or tether tear once that module calls it and breaks its own coupling); `CRANIAL_ACCESS_*` (a cranial-access contract discards the whole action); all operative exterior, fixture, sequence and input-validity guards.

`state['injuryV1']` holds per-cell `contusionDoseNs` and `contactTravelMm`, sorted `contused`, `lacerated` and `vesselInjured` cells, `avulsions`, `protectedCells` by mechanism, an `events` list (kind, code, cell count, structures, regions, time, slot, instrument), `totalsMm3` and `byRegionMm3`. It is JSON data and is restored with the rest of the state when a microstep fails. `metrics()` adds `injuryContusedMm3`, `injuryLaceratedMm3`, `injuryVesselCells`, `injuryAvulsions` and `injuryEvents`. A lacerated cell stays in `state['removed']` and the cavity (it is gone), but tearing is not treatment: `targetRemovedMm3`, and so every planner, consequence vector and treatment-priority rank that reads it, excludes lacerated cells. `injuryLaceratedTargetMm3` reports the torn target volume and `injuryLaceratedByLabelMm3` the injury share of the all-cause `removedByLabelMm3`, so `targetRemovedMm3 + injuryLaceratedTargetMm3 + nonTargetRemovedMm3` is the total removed volume. The consequence source-count check and the modeled-outcome target cross-check apply the same split. Outcome summaries add an `injury` block, and consequence vectors add `injury:*` dimensions. RL ledgers move lacerated cells from resection to injury terms (`InjuryRewardConfig`). In injury scenes, a partial action cut short by a remaining physical refusal costs the same 0.1 as a rejection.

Injury scenes always run the Python reference substep. The resident C++ simulator is declined in Python (`surgical_native_engine.create`), because `simulation_effects_native.hpp` cannot list the property without a rebuild.

Constants and provenance: contusion threshold 0.05 N·s, laceration travel 1.5 mm, default force 1 N; reward weights per 1000 mm³ contused 1, lacerated 4, per vessel cell 0.05, per avulsion 0.5. All are assumed research values chosen to make unsafe motion visible. None comes from a measured tissue tolerance. Limits: whole-voxel injury with no oedema, swelling, delayed haemorrhage, delayed deficit or functional outcome. Contusion is a dose ledger, not a mechanical damage law.

### Closed intracranial access and its footprint

Before access is open (scalp and dura reflected to 90 degrees, bone parked), an intracranial or cutting tool whose tip is
more than 0.5 mm below the dural plane is refused with `OPERATIVE_INTRACRANIAL_ACCESS_CLOSED`
(`surgical_operative_exposure.closed_access_depth`, also the world clock's access check). On a curved head the scalp
beyond the craniotomy lies below that plane, so a scene may bound the test to `accessDepthFootprintMm` (the host builder
declares the bone-flap radius plus 2 mm). The footprint is centred on the dura's rest centre. The opt-in
`accessFootprintRevision: 1`, declared in the operative exposure with `accessFootprintCenterMm`, centres it on the
planned craniotomy axis instead (along the dural outward) with the same radius and depth rule. The intact host start
declares it at the entry column the bone flap is cut around: on PTNT_9458 corridor 1 the dura's rest centre is 5.0 mm
off that axis, so 168 of the 1,286 scalp seam edges outside the flap fell inside the old footprint and the scalpel was
refused there. Scenes without the key are unchanged (the first 80 actions of the recorded glioma walkthrough, its scalp
incision, replay with every id equal). The prepared-exposure start opens with access already open and does not declare it.

### A carried sheet against the anatomy, and the authored fold

A held scalp or dural flap moves only if every sample of its sweep, a third of a cell apart at its farthest cell, lands
on cells it owns or on free space, inside the grid and clear of the bone rest (`OPERATIVE_CARRIED_BODY_COLLISION`,
`…_OUTSIDE_GRID`; then the hands, jaws and placed objects). There is no tolerance: a flap cannot pass through retained
tissue. `surgical_operative_exposure.fold_sweep_refusal` applies the same sample test (`_check_carried_sample`, shared
with the carry) to a sheet's whole fold about its authored hinge with no hand taking part. It is read-only and serves
authoring: the intact opening keeps a scalp or dural hinge only when that sweep is admitted to the retaining-stay angle
(see the *Intact start* paragraph of the [desktop workflow](desktop-workflow.md)).

### Procedural gates lifted: `exposureGateRevision: 1`

A configure action `{'operation': 'configure', 'exposureGateRevision': 1}` (operative scenes only; recorded in the state,
so states without it replay unchanged) lifts the exposure's procedural gates and keeps its physical ones
(`surgical_operative_exposure.free_operation`). Lifted: the dural scissors' `OPERATIVE_DURA_COVERED` (bone not yet
parked), the bone cutters' `OPERATIVE_SKULL_COVERED` (scalp short of 90 degrees), the drill's port-only work (it removes
any bone its burr meets), the guarded cutter's authored corridor and port (`OPERATIVE_BONE_OUTSIDE_AUTHORED_CUT`; it
cuts bone it meets next to bone already removed, else `OPERATIVE_PILOT_REQUIRED`), the closure order on a grasp
(`OPERATIVE_REPLACE_BONE_BEFORE_SCALP`, `…_CLOSE_DURA_BEFORE_REPLACEMENT`, `…_REMOVE_COUNTED_COTTONOID`), the stay a
released sheet required (`OPERATIVE_REFLECTED_SHEET_REQUIRES_STAY`: past upright it rests where it is put; short of it
it falls back onto its bed if the carry's sweep test admits the way back), the closed-access depth rule and the
intracranial tools' access stage (`OPERATIVE_INTRACRANIAL_ACCESS_CLOSED`), and, in `integrated_rehearsal.setup_blockers`,
the dural opening before the tissue patch may be declared. Kept: every collision (tip, shaft, carried body, objects),
material compatibility (`OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER`, `UNSUPPORTED_MATERIAL`), a body still attached by
uncut seams, the drive and feed laws of the cutters, the jaws-closed rule of scissors and forceps, the traction limit,
the bone flap's need of a support to be released, the injury booking and the blunt-contact law. The intact Sandbox
start declares it.

## Persistence and explicit missing evidence

`snapshot().protectionContract` contains the exact annotation cells, source binding, provenance, review status, required identities, clearance, and `GuardConfig`. A content digest binds that contract into the engine state identity. `SurgicalEngine.restore(scene, record)` reconstructs and verifies it before replay; changing or omitting it cannot silently reproduce the saved guarded identity. The contract travels inside the native archive, so it does not depend on an external JSON/NPZ file remaining available.

New guarded snapshots mark `hardConstraintPolicy: atomic-protection-v1`. Historical guarded partial actions may be reconstructed only during internal verified restore/branch/cursor replay; their exact action indices are retained as `legacyGuardPartialActions` on subsequent saves. This preserves recorded causal state without authorizing a new unsafe partial proposal. Live continuation uses atomic protection.

`fresh()`, `reset()`, `branch()`, and `replay()` preserve the contract. Desktop reset now uses `fresh()`. `SurgicalRLEnv.from_patient()` reads an embedded native contract automatically and rejects a conflicting supplied protection file or guard configuration. Historical engine snapshots with no contract retain their original replay interpretation and state identities.

`view.protection` and `observe().protection` report:

- `strict-research`: required masks, including brainstem, are present; only declared masks are guarded.
- `relaxed-research`: missing required evidence was explicitly permitted. Any supplied masks remain guarded.
- `unconfigured-research`: a historical/bare engine was constructed without protection configuration. Missing critical evidence remains unknown.

Fresh desktop scenes explicitly record relaxed research mode. All modes report unknown anatomical completeness and no clinical validation. This work does not infer functional cortex, tracts, optic pathways, cranial nerves, or other missing structures. Unreviewed imported estimates retain their review status.

## Verification and timing

The [patient receipt](../artifacts/shared-surgical-guards-performance/patient-guard-verification.json) replays the acquired sub-06 brain-exclusion approach from intact anatomy through the bare engine. Its final action stops partially at the supplied exclusion region. Preview equals commit, and native Save/Open in a fresh process reproduces the state and next transition. Reset retains the same protection evidence. The local native file is named in the receipt and is ignored by Git.

`tests/test_shared_surgical_guards.py` covers bare/RL equality, guarded partial replay, preview isolation, branch/reset, native fresh-process continuation, dropped/tampered contracts, explicit missing evidence, swept shaft rotation, inactive other-slot checks, remote fragment extraction, and atomic rollback of injected indirect physical effects. Existing RL tests additionally exercise real grasped-fragment displacement and reward accounting. Fault-injection checks establish guard coverage, not a claim that every injected injury is generated by the current physics.

Run the bounded benchmark with:

```sh
.venv/bin/python scripts/benchmark_surgical_actions.py \
  --output artifacts/shared-surgical-guards-performance/recheck.json --repeats 5
```

Exact grids, source hashes, protection identities, seed, setup, measured action, individual samples, and cumulative profiles are retained in [before.json](../artifacts/shared-surgical-guards-performance/before.json), [shared-guard-before-optimization.json](../artifacts/shared-surgical-guards-performance/shared-guard-before-optimization.json), and [after.json](../artifacts/shared-surgical-guards-performance/after.json). [comparison.json](../artifacts/shared-surgical-guards-performance/comparison.json) verifies unchanged input contracts, identical physical state to the original engine, and identical guarded state before/after optimization.

Median / p95 milliseconds, five repeats on this Mac:

| Case / operation | Original RL guard | Shared guard before optimization | Shared guard after optimization |
|---|---:|---:|---:|
| Small reset | 2.50 / 6.19 | 3.97 / 5.16 | 2.51 / 3.86 |
| Small step | 79.34 / 83.22 | 89.63 / 102.98 | 85.78 / 88.97 |
| Small preview | 85.83 / 92.24 | 91.33 / 115.45 | 82.23 / 84.58 |
| Sub-06 reset | 59.54 / 63.51 | 133.64 / 167.81 | 117.42 / 120.28 |
| Sub-06 step | 1605.05 / 2191.78 | 2023.80 / 2321.71 | 1409.91 / 1554.96 |
| Sub-06 preview | 1885.36 / 2063.96 | 2510.14 / 2748.88 | 1286.67 / 1313.77 |
| Sub-06 full sweep query | 0.48 / 0.65 | 0.46 / 0.67 | 0.46 / 0.60 |
| Sub-06 clone | 0.07 / 0.09 | 0.07 / 0.11 | 0.07 / 0.09 |

The profile identified repeated serialization of the same completed physical state as a substantial patient-action cost. The only optimization reuses that exact digest across result/history and preview/view assembly. There is no persistent state-digest cache and no change to collision resolution, physics integration, or microsteps. The measured step includes cloning the fixed starting engine and checking its resulting identity. The sweep query measures full action geometry against protection and excludes indirect postchecks. Reset now verifies and hashes self-contained protection evidence, which adds patient overhead. Five samples describe this fixed workload; they do not establish general interactive latency or training throughput.

The separate [full RL transition receipt](../artifacts/shared-surgical-guards-performance/full-rl-step.json) measures current `step_action()` including action validation, engine transition, reward accounting, observation construction, and info assembly. Each of its five repeats reconstructs the identical seeded prefix outside the timer. Median / p95 is **106.21 / 110.08 ms** for the small case and **1455.40 / 1548.32 ms** for sub-06. States, observations, rewards, terms, and episode flags match across repeats. These measurements have no pre-optimization full-wrapper baseline and are distinct from the engine-step timings above. Reproduce with the same benchmark command plus `--rl-step-only`. All benchmark actions are fixed engineering checks; no policy or training loop runs.

## Preview candidate ownership, 2026-10-30

The native preview now consumes its already prepared candidate instead of
copying through an outer speculative engine. The bridge omits its additional
public engine clone for native pure preview. Public clone, subclass-owned
ledgers and patched public-method dispatch retain their prior behavior.
Validation/execution rejection, microstep rollback, finalization/cancellation
checks, detached public payloads, history and publication-before-metrics order
remain intact. Archive copying, renderer work, physics, solvers, planners and
replay formats are outside this change.

`scripts/benchmark_surgical_preview.py` measures direct engine preview with its
complete view/history and the actual `BridgeSession.execute` preview handler,
including its real response and budget checks. The fixed generated numerical
control uses 4/122 accepted inspect actions. The existing UCSF-PDGM-0007
operative-demo source uses canonical branch-7 prefixes of 16/122 actions; the
long checkpoint has 5,849 removed source cells and substantial retained effects.
Its original endpoint, prefix snapshots, source identity and full response
hashes agree before/after. No patient effect state was fabricated. The source
long response is 1,080,822 bytes directly and 1,080,907 bytes through the handler.

Each cell below has **25 unprofiled samples after 3 warmups**, with preparation,
canonical restore/seek and final JSON encoding outside timing. Source-backed
archives here have `fullCase=false`; history-omitting full-case responses are
not the measured workload. Raw samples, complete response JSON, hardware,
source/checkpoint/code hashes and separate profiles are under ignored
`testcases/outputs/preview-ownership-20261030/`. Frozen before/after source
archives preserve the actual checkout, including identical contact-mechanics
work in progress; they are source archives, not Git worktrees.

Hardware: Apple M2 Pro, 10 cores, 16 GiB, macOS 26.5.2 arm64, Python 3.12.12;
BLAS thread counts fixed to one. This was a sequential shared-desktop-host run
with unrelated background activity, not a randomized or isolated-host trial.

| Input / actions | API | Before p50 / p95 ms | After p50 / p95 ms | Fresh-process OS peak MiB before → after |
|---|---|---:|---:|---:|
| Generated / 4 | Engine | 1.187 / 1.294 | 1.183 / 1.274 | 106.6 → 106.4 |
| Generated / 4 | Handler | 2.264 / 2.401 | 2.216 / 2.537 | 98.9 → 97.8 |
| Generated / 122 | Engine | 2.350 / 2.498 | 2.407 / 2.625 | 100.1 → 99.5 |
| Generated / 122 | Handler | 8.503 / 8.949 | 7.360 / 7.767 | 99.6 → 99.9 |
| Source / 16 | Engine | 13.021 / 13.199 | 12.564 / 13.647 | 491.1 → 497.4 |
| Source / 16 | Handler | 225.780 / 246.183 | 225.521 / 245.640 | 454.1 → 501.9 |
| Source / 122 | Engine | 294.356 / 313.728 | 294.951 / 318.891 | 494.9 → 495.1 |
| Source / 122 | Handler | 586.252 / 597.262 | 561.429 / 576.586 | 496.6 → 484.4 |

Each memory value is one fresh worker's **lifetime** peak including identical
preparation/admission and outside-timer encoding, not preview-only allocation.
No consistent memory reduction is established. Direct previews are flat/mixed,
including a generated-long p50/p95 regression and higher source-direct p95s.
The long source handler's measured p50/p95 is 4.23%/3.46% lower in this run;
the short source handler is essentially unchanged. These are backend timings,
not time until Electron displays a result. No display-speed claim is made.

Separate three-call cProfile runs confirm direct clone counts 6→3 and handler
counts 9→3. Source handler clone cumulative time falls 252.50→28.66 ms, while
archive/view deepcopy retains 1,684,410 calls (1647.80→1721.13 ms profiled).
Nested cumulative costs overlap and cannot be added. The unchanged archive
copying is substantial; profiling times are not endpoint latency samples.

Reproduce with fresh output directories; the source-backed input must already
be present. The saved source archives reproduce the measured code versions:

```sh
.venv/bin/python scripts/benchmark_surgical_preview.py \
  --source-root testcases/outputs/preview-ownership-20261030/before-source/src \
  --label before --output testcases/outputs/preview-ownership-20261030/recheck-before --profiles
.venv/bin/python scripts/benchmark_surgical_preview.py \
  --source-root testcases/outputs/preview-ownership-20261030/after-source/src \
  --label after --output testcases/outputs/preview-ownership-20261030/recheck-after --profiles
```

For a current-checkout run, omit `--source-root`. The driver refuses existing
outputs and writes generated evidence only under `testcases/`. The measured
driver and its later output-safety-only revision are both preserved and hashed.
All 12 paired unprofiled/profile response and checkpoint comparisons are exact.
The controls verify software transaction behavior, not physiological validity.
Validation passed 253 focused regressions and 56 checks against an exported
source archive of only the staged goal changes. Coverage includes rejected and
partial transitions, detached payloads, subclass/patched hooks, cancellation in
execution/finalization, committed history, replay and restore. A pre-existing
cursor test counted two state checks; frozen-before reproduction confirmed its
failure after readiness added a third. The assertion now requires all three;
no correctness check was removed.
