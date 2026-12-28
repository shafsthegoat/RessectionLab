# Native approach comparison and procedure experiment

The verified workflow is in commit `e6549a66` on `shaf/next-changes-20261117`.
Local evidence is under ignored `testcases/approach-comparison-goal-v1/`.
The prepared source is on the [personal data drive](local-storage-ledger.md).
Its `archive/desktop-builds-20261117/README.md` indexes the retired
working-branch package and build snapshot, with checked restore instructions.

| Milestone | State | Evidence |
| --- | --- | --- |
| Native comparison | Six default comparisons and the 1 mm CTRL_1277 check cold-verified | `eden-source-verification.json` binds the masks. CTRL_0933 was the first sorted remaining DEVELOPMENT host after CTRL_1277 and CTRL_0866. The first profile measured 129 approaches and 34 scenarios per finalist in 23.48 s with 1.29 GiB peak RSS. |
| Generated procedure | Cold engine replay and hidden Electron verified | `procedure-attempt-02/report.json` records the two checked STOPs, source quantities and the inferior/posterior native protection refusal. The superior approach treated 54 of 108 mm³, retained 54 mm³ and exited with checked STOP and zero source neural or bone removal. `procedure-ui-04/report.json` and its captures show the accepted replay and the renderer's live refusal on unchanged state. |
| Generated baseline | 40 of 40 executed traces replay-verified | `baseline-v1/report.json` records five development conditions from four generated groups, four methods and two declared budget tiers. The completed rows used 1,355 physical requests. The 1,384.37 s campaign charge includes two interruption reservations. |
| Gated learning | Closed at the reward/evaluation gate | This campaign made zero optimizer updates. Low-budget greedy and search reached the same overlap state and reward with 23 and 40 billed requests respectively. |
| Corridors under hidden truth (Nov 30) | Real-head post-exposure comparison run on CTRL_1277; held-out host not run | [Section below](#two-corridors-under-sampled-hidden-truth-november-30-2026) and `artifacts/approach-comparison-uncertainty-v1/RESULT.md`. 32 engine runs, 69 minutes. |

## Hidden EDEN verification

Each verification directory contains `report.json` and hidden app captures.
The original CTRL_1277 receipts are under the prepared collection's
`verification/` directory. Use `CTRL_1277-01-v3`, `CTRL_1277-08-v2`, and
`CTRL_1277-cold-v1`. The other receipts and workspaces are under
`testcases/approach-comparison-goal-v1/eden-serial/`.

All three hosts restored both target comparisons in a fresh process. At a
2 mm capsule radius and 15 mm entry patch, the six tasks returned zero
suggestions. CTRL_1277 variant 01 reached the sensitivity stage, where all
eight finalists were vetoed. The other five tasks had no nominal survivors.
The receipts retain the candidate ledgers, both input arms, the shortfalls,
and the separate manual geometry and sensitivity checks.

CTRL_1277 variant 01 at a 1 mm capsule radius retained three distinct
alternatives. The target, entry patch, guards and sensitivity settings match
the 2 mm run. Of 129 samples, 113 met the nominal guards and all eight
shortlisted candidates survived 34 declared scenarios. Each arm nominated three
routes and the shared reference vetoed none. The captures and exact cold reopen
are in `CTRL_1277-01-radius1-serial` and `CTRL_1277-radius1-cold-serial` under
`eden-serial/`. Anatomical coverage remains incomplete. These are geometric
measurements on healthy source anatomy with synthetic targets.

The 1 mm hidden run took 49.6 s from launch to receipt, including 12.81 s
for suggestions, 7.85 s for the paired comparison and 0.17 s for Save.
Its cold Cases-to-Plan check took 3.32 s. The sampled combined Electron and
Python peak was 1.72 GiB for the 1 mm run and 3.20 GiB across all completed
EDEN runs. The final passes used a single job at a time. The CTRL_1277
working copy took 141.60 s to stage at the throttled rate.

Saved workspaces retain their exact manifests, plans and view settings.
Identical imaging copies were reclaimed. Before opening a saved workspace,
restage its `arrays/`, `originals/`, and `revisions/` from the matching
prepared study using the copy step below. The default CTRL_1277 workspace is
`$prepared/verification/CTRL_1277-01-v1/workspace`. The other saved workspaces
are under `eden-serial/workspaces/`. For recovery of local metadata, the drive
holds a checksum-verified copy under
`archive/closed-evidence/eden-approach-comparison-goal-v1-sidecars/`.

For new verification runs, use a fresh output label and one workspace at a time.
Keep the local workspace and renderer transfers on the internal disk and
throttle the read of prepared imaging to 16 MiB/s.

```sh
pnpm --dir desktop build
export RESSECTIONLAB_DATA_ROOT='/Volumes/shafrir/old coding projects/RessectionLabData'
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export EDEN_VERIFICATION_ROOT="$PWD/testcases/approach-comparison-goal-v1/eden-repro"
host=CTRL_0933
prepared=$(.venv/bin/python -c 'from resectionlab.data_root import checked_root; print(checked_root(expected_uuid="9CC3623C-E38B-3EEE-B6BB-B9A06C193700") / "prepared/eden2020-approach-comparison-goal-v1")')
export EDEN_STUDY="$prepared/$host/patient-anatomy.json"
workspace="$EDEN_VERIFICATION_ROOT/workspaces/$host"
mkdir -p "$workspace"
rsync -rt --bwlimit=16384 --exclude='._*' "$prepared/$host/arrays" "$prepared/$host/originals" "$prepared/$host/revisions" "$EDEN_STUDY" "$workspace/"
export EDEN_WORKSPACE="$workspace/patient-anatomy.json"
cmp "$EDEN_STUDY" "$EDEN_WORKSPACE"
electron=desktop/node_modules/.bin/electron
verifier=desktop/electron/verify-eden-comparison.cjs
EDEN_TARGET=synthetic-target EDEN_RUN="$host-01-repro" EDEN_EDIT=1 "$electron" "$verifier"
EDEN_TARGET=synthetic-target-08 EDEN_RUN="$host-08-repro" "$electron" "$verifier"
EDEN_TARGET=synthetic-target-08 EDEN_RUN="$host-cold-repro" EDEN_EXPECTED="$EDEN_VERIFICATION_ROOT/$host-08-repro/report.json" EDEN_OTHER_EXPECTED="$EDEN_VERIFICATION_ROOT/$host-01-repro/report.json" "$electron" "$verifier"
```

For the smaller-capsule check, stage CTRL_1277 in a separate local verification
root with the same preparation commands. Then run these two phases.

```sh
EDEN_TARGET=synthetic-target EDEN_CORRIDOR_RADIUS=1 EDEN_RUN=CTRL_1277-01-radius1-repro "$electron" "$verifier"
EDEN_TARGET=synthetic-target EDEN_RUN=CTRL_1277-radius1-cold-repro EDEN_EXPECTED="$EDEN_VERIFICATION_ROOT/CTRL_1277-01-radius1-repro/report.json" "$electron" "$verifier"
```

## Pre-merge EDEN geometry audit

All six 2 mm tests put a supplied FLAIR streamline inside the spherical end
cap at the target. Five hit at nominal registration. CTRL_1277 target 01 hits
when the FLAIR source shifts 1 mm superior in `registration-09` and
`combined-09`. Those scenarios have the same effect on the streamline.
Boundary padding applies to voxel labels. The independent measurement uses
finite segments from the prepared tract arrays in patient RAS, with native
source binding and registration checked and streamlines kept separate.

| 2 mm task | Nominal guards | Contact inside the fixed target cap |
| --- | --- | --- |
| CTRL_1277 01 | 29 rejected (aslant 22, arcuate 11, both 4). 100 eligible. Eight scenario vetoes and 92 outside the shortlist. | Shifted arcuate 1.786 mm from the target centre. All 100 eligible entries independently fail that scenario. |
| CTRL_1277 08 | 129 rejected. Every candidate hits IFOF and optic radiation. | Optic radiation 0.488 mm and IFOF 1.235 mm |
| CTRL_0866 01 | 129 rejected. Every candidate hits cingulum and IFOF. | IFOF 1.409 mm and cingulum 1.791 mm |
| CTRL_0866 08 | 129 rejected. Every candidate hits IFOF and optic radiation. | Optic radiation 0.210 mm |
| CTRL_0933 01 | 129 rejected. Every candidate hits arcuate, aslant and IFOF. | Aslant 0.326 mm, arcuate 0.896 mm and IFOF 1.154 mm |
| CTRL_0933 08 | 129 rejected. Every candidate hits arcuate. 126 also hit supplied TOF arterial cells. | Arcuate 0.890 mm |

Each ledger evaluated all 129 entries. No entry failed the geometry, superior-entry,
maximum-length, reference-field or selected-target checks. The tasks specify
no additional per-layer exclusions. The prepared entrance is a hypothetical
disk oriented from a local superior estimated head-surface point toward the
fixed target. Cortical and skull access suitability remains unassessed. The
sampled entries all lie at least 28.68 mm above their respective targets.
The disk has one central sample and eight rings 1.875 mm apart with 16
evenly spaced bearings each. The distance from any disk point to its nearest
sample is at most 3.09 mm. Finer sampling can matter for narrower feasible
regions in other tasks. Every route with the same target, radius and
scenario retains the endpoint cap, so changing the patch orientation,
superior-entry scope, candidate order or shortlist budget cannot remove these
six obstructions. The 4 mm entry and 3° axis separations already allow
three distinct candidates in the 1 mm control.

No capsule has full TOF field coverage. The FLAIR field also lacks full coverage
for all entries in CTRL_0866 target 08 and seven entries in CTRL_0933 target 01.
Positive contacts persist in the observed part of a partial field.
CT-measured skull, dura, functional mapping, complete vascular anatomy,
SWI-derived venous labels and independently measured registration accuracy
remain unavailable. Because the near-orthogonal T1 label grid is evaluated
with conservative sheared-cell bounds, six secondary vein readings in
CTRL_1277 target 08 and two each in CTRL_0866 targets 01 and 08 stay unresolved.
CTRL_0866 target 08 has eight confirmed TOF contacts and one historical
TOF clearance-bound-only rejection removed by the exact orthogonal-cell check.
Each of these candidates already fails a known tract contact. The rich and
restricted arms sample the same geometry. The restricted arm lacks the supplied
FLAIR tracts and nominates three routes in each 2 mm task, all refused by the
shared reference.

The final reassessment matched the original anatomy revision, all 129
candidate geometries and all 34 scenario inputs for each task. Counts below
list nominally eligible candidates, shortlisted candidates, scenario vetoes
and suggestions in that order. The archived app timings include its request
overhead. The final timings measure direct backend calls in a fresh
subprocess per task, with suggestion first and the paired comparison reusing
its warmed geometry cache.

| Task | Archived counts | Final counts | Archived suggest / compare (s) | Final backend suggest / compare (s) |
| --- | --- | --- | --- | --- |
| CTRL_1277 01, 2 mm | 100 / 8 / 8 / 0 | 100 / 8 / 8 / 0 | 12.614 / 8.807 | 18.625 / 11.952 |
| CTRL_1277 08, 2 mm | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 11.809 / 15.232 | 18.293 / 15.827 |
| CTRL_0866 01, 2 mm | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 6.661 / 6.306 | 12.120 / 8.401 |
| CTRL_0866 08, 2 mm | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 7.936 / 7.916 | 10.877 / 11.456 |
| CTRL_0933 01, 2 mm | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 7.747 / 8.057 | 12.723 / 11.083 |
| CTRL_0933 08, 2 mm | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 7.475 / 7.532 | 10.141 / 10.376 |
| CTRL_1277 01, 1 mm | 113 / 8 / 0 / 3 | 113 / 8 / 0 / 3 | 12.810 / 7.851 | 19.361 / 10.197 |

All eight 1 mm finalists and all three nominations from each comparison arm
report incomplete coverage. Three distinct static suggestions remain. The
serial reassessment took 187.57 s and peaked at 1.41 GiB per process. The
per-case measurements and fingerprints are in the ignored audit directory's
`backend-reassessment-v4-final/summary.json` and referenced reports. The final
summary SHA-256 is `5045a2c549e9e09e84d62099438e3a6035d279adcfae8e1e4fedc2c9dfa8ec32`.

The assessment repair proves orthogonal clearance against supplied foreground
cells when a circumsphere bound is inconclusive. Coverage includes the requested
margin, and an explicit exclusion with incomplete coverage is refused. A target
endpoint requires support from its backing acquisition. The traversal upper
bound retains cells when target acquisition fails to cover the capsule. Known
contact, unresolved contact and incomplete evidence remain visible. Older
measurements become stale under the new assessment version and can be rerun.
The scenario repair covers all six signed axes for every independent
registration root. An analytic three-root fixture that previously missed a
contact at a worst assessed +0.516 mm now detects it at −0.200 mm. The EDEN
two-root perturbations remain identical. Tail values use the adverse direction
of each metric and require complete measurements of that metric. They describe
equally weighted stress probes with no calibrated clinical probabilities.

Reproduce the archive classification, independently verified tract distances
and serial backend reassessment with the original prepared studies mounted.
Choose fresh output names when repeating the audit.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
evidence=testcases/approach-comparison-goal-v1
audit=testcases/approach-comparison-audit-v1
mkdir -p "$audit"
.venv/bin/python scripts/audit_eden_approach_shortlist.py --prepared "$evidence/eden-studies" --serial "$evidence/eden-serial" --output "$audit/archived-tract-witnesses-final.json" --tract-witnesses
.venv/bin/python scripts/reassess_eden_approaches.py --prepared "$evidence/eden-studies" --serial "$evidence/eden-serial" --output "$audit/backend-reassessment-v4-final"
```

To continue an interrupted reassessment, repeat its command with `--resume`
and the same output directory.

### Pre-merge app evidence

The hidden M2 Pro app opened CTRL_1277 from Cases and displayed source T1,
the supplied anatomy overlays and the missing-anatomy list from the saved
revision. Both 2 mm variants saved justified abstentions. At 1 mm, target 01
saved three static alternatives and reported incomplete reference coverage
for every nomination in both arms. Cold processes restored source identity,
exact plan and view hashes, paired reports, route coordinates and the
selected route. The sampled combined Electron and Python peak was 3.28 GiB.

The ignored `testcases/approach-comparison-audit-v1/eden-ui-v4/` directory holds
the save receipts under `CTRL_1277-01-radius2`, `CTRL_1277-08-radius2` and
`CTRL_1277-01-radius1`. The final cold captures and receipts are under
`CTRL_1277-default-cold-final` and `CTRL_1277-radius1-cold-final`. In the first,
`00b-unavailable-anatomy.png` shows the manifest disclosures and
`other-target-abstention.png` shows the specific arcuate veto and untested
nominal entries. In the second, `reopened.png` shows the three route overlays
and incomplete-evidence cards. The matching saved plan and view sidecars are
in the identically named cold directories without the `-final` suffix.
Use the hidden verification commands above with CTRL_1277 to reproduce them.
To open the exact archived state, restage the prepared source and copy those
two sidecars into the private workspace before the cold check. The temporary
copy of the source imaging was reclaimed after verification.

## Baseline results and recovery

The frozen protocol identity is
`sha256:84732c04c3048761ea6972f7b9f82ffccc9d2af46a0408351d42bb33f7678f1a`.
The final report SHA-256 is
`67accb0b99d3c93dbb90f2592f8cc1ccff7d851dbc90983c0f05cdbdd2c3c4d0`.
All 140 protocol source hashes match commit `e6549a66407c27f887d8d55fae26ccc0145675af`.
The freeze-time HEAD `f6af9575` predates the bound runner and benchmark versions.
The audit also matched the installed C++ binary, profile and all 40 completed
row hashes. It reconciled the stored receipts without re-executing the episodes.
The ignored `testcases/approach-comparison-audit-v1/` directory contains
`audit_frozen_baseline.py` and `frozen-baseline-audit.json`.

| High-budget condition | Fixed narrow then greedy | Conditional | Greedy | Bounded search |
| --- | --- | --- | --- | --- |
| Gated work, 243 mm³ original | 243 mm³ / 48 requests | 243 mm³ / 13 requests | 27 mm³ / 20 requests | 243 mm³ / 95 requests |
| Critical residual, 216 mm³ original | 135 mm³ / 40 requests | 135 mm³ / 10 requests | 27 mm³ / 20 requests | 135 mm³ / 84 requests |
| Off-axis, wide start, 189 mm³ original | 162 mm³ / 44 requests | 189 mm³ / 13 requests | 27 mm³ / 20 requests | 108 mm³ / 54 requests |
| Off-axis, narrow prefix, 189 mm³ original | 162 mm³ / 44 requests | 189 mm³ / 14 requests | 162 mm³ / 44 requests | 189 mm³ / 81 requests |
| Permitted overlap, 189 mm³ original | 81 mm³ / 24 requests | 81 mm³ / 11 requests | 81 mm³ / 23 requests | 81 mm³ / 76 requests |

The conditional controller met or exceeded high-budget search on the frozen
treatment, named harm and withdrawal criteria in four conditions. On gated work
and off-axis narrow prefix, both methods executed the same number of requests
(13 and 14 respectively). The savings came entirely from avoiding previews.
On permitted overlap, all arms retained 108 mm³ of target and removed 54 mm³
each of neural and motor-cortex membership. High-budget search removed zero
CST membership, while the three other arms each removed 54 mm³. The conditional
arm's 11 requests include three refusals and a physical withdrawal at checked STOP.
High-budget search on the off-axis wide-start condition hit its wall limit
and recorded 91.92 s online against a 90 s cap.

Each condition shares a generated source scene, finite inventory, guarded
transitions and endpoint across arms. The fixed-narrow arm always performs
a charged initial 0.4 mm exchange. The other arms share that prescribed exchange
only in the narrow-prefix condition. The conditional controller reads the
supplied anatomy and exact current removed-cell state. Its contact estimates
for both radii use geometry queries whose time is included in online wall time.
Greedy and search also query guarded future transitions, charged as preview
requests. The learned interface receives a reduced feature matrix that omits
the conditional controller's exact alternate-radius contact estimates.
The conditional final state and request count repeat between tiers for each
condition. Both tiers reuse the same generated development geometry and seed.

The ledger has 1,017 speculative and 338 execution requests, including 139
preview refusals and six execution refusals. Each physical
withdrawal is billed. Logical STOPs and whole-tool exterior checks without
motion use wall time, with 26 preview STOPs and 40 execution STOPs recorded
separately. The verifier compared native and primitive-adapter execution and
the final state, endpoint and attempt counts in 676 separate physical requests.
Preview branches are outside that replay scope.

At low budget, greedy and search each executed three physical requests on
overlap, with 20 and 37 additional preview requests respectively. Both reached
the same state and reward of `0.939`. The episode return uses execution attempts
and modeled effects, leaving paid previews out. It also lacks separate named
structure harm terms. The overlap result leaves room for a harm-aware decision
rule. Evidence for learning would require held-out parent groups with consequential
multi-step choices, a harm-aware conditional comparator with the same observations,
and billed-request comparisons at matched treatment, source harm and checked
withdrawal.

The main runner reuses committed rows. The recovery command retries only
infrastructure-interrupted slots once and retains the original interruption
records and reservations, with unchanged caps and source hashes.

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python -u scripts/run_approach_procedure_baselines.py --profile testcases/approach-comparison-goal-v1/baseline-profile.log --output testcases/approach-comparison-goal-v1/baseline-v1
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python -u scripts/resume_approach_baseline_interruptions.py --profile testcases/approach-comparison-goal-v1/baseline-profile.log --output testcases/approach-comparison-goal-v1/baseline-v1
```

Acquired-scene entry, instrument work and exit under `surgicalProcedurePolicyV1`
remain refused. EDEN lacks reviewed complete negative coverage of critical
structures, independent working entry and access evidence, and tissue/effect
evidence across the whole two-hand action domain.

## Generated procedure reproduction

From the primary checkout, use new output directories for new attempts. The
post-access program exercises the shared procedure policy, a deliberate tool
preparation, a two-hand state, target work, and physical withdrawal with checked
STOP. The accepted endpoint retains residual target outside its work compartment.

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python scripts/demonstrate_approach_procedure.py --output testcases/approach-comparison-goal-v1/procedure-repro
PROCEDURE_DEMO_REPORT=testcases/approach-comparison-goal-v1/procedure-repro/report.json PROCEDURE_DEMO_OUTPUT=testcases/approach-comparison-goal-v1/procedure-ui-repro desktop/node_modules/.bin/electron desktop/electron/verify-approach-procedure.cjs
```

Tests used an M2 Pro with 16 GiB RAM and one C++ numerical thread. The backend
identity is `304dea4eae193865a3fcb7e87a288ba58f4812174bfa70dcd7c6e9367e719e78`.
The Python engine owns procedure decisions.

The pre-merge recheck is in
`testcases/approach-comparison-audit-v1/procedure-recheck/report.json`. The
generated post-access control treated 54 of 108 mm³ and passed whole-tool
withdrawal with residual target. The inferior/posterior attempt returned
`PROTECTED_STRUCTURE` with zero target treatment. Both branches replayed
their action histories and checked STOP.

### Pre-merge regression commands

Run one command at a time from the primary checkout. The archived baseline
audit reads the frozen receipts. The generated procedure reproduction above
writes a separate receipt.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python -m pytest -q tests/test_anatomy_approaches.py tests/test_native_approach_sensitivity.py \
  tests/test_geometry.py tests/test_cpp_geometry.py tests/test_anatomy_alignment.py tests/test_patient_anatomy.py \
  tests/test_anatomy_study_workflow.py tests/test_eden2020_anatomy.py tests/test_surgical_procedure_policy.py \
  tests/test_surgical_procedure_comparison.py tests/test_native_procedure_incompatibility.py \
  tests/test_surgical_rl_procedure_stop_codec.py tests/test_surgical_rl_rewards.py tests/test_frozen_surgical_cache_paths.py
.venv/bin/python -m pytest -q tests/test_workspace_persistence.py tests/test_anatomy_import.py \
  tests/test_build_electron_sidecar.py tests/test_surgical_sequential_task.py tests/test_fixed_preparation_control.py
python3 testcases/approach-comparison-audit-v1/audit_frozen_baseline.py
(cd desktop && node --test --test-concurrency=1 electron/*.test.cjs)
(cd desktop && node --experimental-strip-types --test --test-concurrency=1 tests/*.test.mjs)
(cd desktop && node --experimental-strip-types --test --test-concurrency=1 src/viewer/*.test.mjs)
pnpm --dir desktop build
```

## Evidence-aware planning milestone

The new decision rule, `named_harm_pareto_preservation_v1`, retains the full
treatment–harm frontier and shows which declared priority controls selection.
A candidate that increases a prioritized harm must resolve that tradeoff
before continuation. Unknown required evidence triggers reassessment. No
clinical exchange rate or optimizer updates were used. The treatment-first
`max_treatment_within_harm_bounds` rule remains available as the baseline.

Original lesion membership and eligible treatment credit are separate.
Protected target stays in original burden. Source declarations can name
enhancing, nonenhancing and indeterminate compartments and baseline function.
An edema-like or uncertain signal alone supplies no treatment credit. The
decision to continue, reassess or finish is separate from the physical
endpoint. The desktop replays the compared action histories on cold admission
and reruns the canonical zero-motion STOP check on the final withdrawn state.

The geometric planner checks an explicitly sourced ipsilateral supratentorial
cortical access class. Revision-bound hemisphere, cortical entry face, falx,
tentorium and workspace evidence constrain the route. The oblique engineering
control enters below its target in RAS and passes. The same geometric planner
rejects a posterior-fossa shortcut, contralateral crossing and a disk placed
inside the simulated brain. A native study without the required evidence
supports scoped geometry inspection with an incomplete cortical assessment.
The route capsule and target voxel-centre counts do not authorize physical
treatment. Existing acquired-procedure, full-tool and mechanism holds apply.

### Bounded matched results

Three predeclared generated post-access cases, one nominal world each, three
arms with a common finite inventory and observations. The legacy conditional
controller, named preservation controller and bounded search each had a
128-physical-request and 90-second online cap. Independent replay used a
30-second per-row cap. Nine of nine episodes replayed and passed checked
whole-tool STOP. All twelve portable archive branches, including the three
baselines, cold replayed. Values below are simulated treatment and original
residual. Request pairs are execution and preview.

| Case | Original / treated / residual (mm³), all arms | Legacy conditional | Named preservation | Bounded search |
| --- | ---: | ---: | ---: | ---: |
| Gated work | 243 / 243 / 0 | 13 / 0 | 13 / 0 | 13 / 82 |
| Critical residual | 216 / 135 / 81 | 10 / 0 | 11 / 0 | 10 / 74 |
| Permitted overlap | 189 / 81 / 108 | 11 / 0 | 8 / 0 | 6 / 70 |

The overlap controller chose a different continuation at the initial state.
CST membership removal was 54 → 0 mm³ relative to the legacy conditional arm,
and bounded search also removed zero. All three removed 54 mm³ of overlapping
aggregate neural and motor-cortex membership. These quantities describe
annotation membership, with overlap counted once within each named quantity.
The critical-residual controller finished with 81 mm³ left at the declared
generated cerebellar boundary, with no neural membership removal. The
permitted-overlap controller finished under its declared aggregate neural
limit. The gated control continued through complete treatment. Separate
missing-coverage and unresolved-tradeoff controls both reassessed.

Online totals were 321 physical requests, comprising 95 execution and 226
preview calls, with three execution and 41 preview refusals. Logical STOP and
eight preview STOP checks were recorded separately. Replay verification billed
190 additional physical requests. Archive verification replayed 92 accepted
native actions. The preservation controller made extra radius exchanges when
equivalent plans tied across prefixes. Its overlap episode used fewer physical
requests than the conditional arm and ran longer in simulated time
(4.40 versus 3.50 s). Computation is a separate comparison axis.

The historical matched 40-row report remains byte-identical. The new report
lives in `testcases/evidence-aware-planning-v2/report.json` (SHA-256
`b3a29bd74b17b191d59505877ba348316f4fcc3956c40ae3df7e8c72aa07240b`). The
protocol identity is
`sha256:4085a83b53b15c2725d37abee41b0abd98873eb3354f8ada6386d6293556c191`.
The run took 285.3 seconds with peak RSS of 133.5 MB on the M2 Pro. A startup
attempt stopped before engine calls on a mistyped baseline pin. The accepted
run used the corrected pin. Changes to the intent module during integration
were rechecked against all 17 recorded decisions and the two abstention
controls in `intent-source-reaudit.json`. The contact projections and stopping
boundaries are engineering hypotheses for this finite inventory. They do not
establish equivalent exposure for arbitrary routes or acquired anatomy.

### Scientific basis and limits

| Claim | Source and section consulted | Implementation and supporting control | Limit |
| --- | --- | --- | --- |
| The chosen route must respect the hemisphere, exposed surface and meningeal compartment relationships. | [Rhoton, The Cerebrum, pp. S1-1 and S1-7, The Hemispheres and Hemispheric Surfaces](https://doi.org/10.1227/01.NEU.0000028086.48597.4F) | `anatomy_cortical_access.py` checks revision-bound surface and compartment masks. `test_anatomy_approaches.py` covers oblique entry, intracerebral entry, renamed labels, contralateral and posterior-fossa crossings, and source revision invalidation. | Voxel-face entry, capsule containment and boundary padding are declared geometric engineering assumptions. |
| Record absolute residual, respect disease-specific compartment evidence and preserve function. | [EANS–EANO extent of resection guideline, Definitions and EOR recommendations](https://doi.org/10.1093/neuonc/noaf217), [Zakaria and Prabhu, cortical mapping chapter, mapping and monitoring](https://exonpublications.com/index.php/exon/article/view/135) | `surgical_treatment_intent.py` binds original burden, eligibility and named boundaries. `test_surgical_treatment_intent.py` and `test_surgical_procedure_comparison.py` check protected residual, tradeoffs, actual continuation and checked withdrawal/STOP. | The shipped controls have stylized anatomy and declared engineering bounds. No simulated quantity is a guideline threshold. |
| Reconstruction, stimulation response and observed postoperative function answer different questions. | [Maier-Hein et al., tractography challenge results](https://www.nature.com/articles/s41467-017-01285-x), [Sanai et al., awake language mapping and postoperative assessments](https://pubmed.ncbi.nlm.nih.gov/18172171/) | `functional_evidence.py` reports direct removal, cut-source incidence and retained contact separately. `test_functional_consequence_evidence.py` checks overlap accounting and unavailable mechanisms. | Reconstructed streamlines do not count axons. Generated memberships do not imply functional loss. Native probes lack admitted patient mapping or monitoring outcomes. |
| Flow interruption and bleeding require separate observations. Venous outflow can matter independently of arterial supply. | [Gempt et al., ischemia and MEP results](https://pubmed.ncbi.nlm.nih.gov/23829818/), [Ghare et al., vessel preservation](https://pubmed.ncbi.nlm.nih.gov/37178915/), [Biswas et al., vascular complications](https://pmc.ncbi.nlm.nih.gov/articles/PMC11144144/), [Narayan et al., Complications of Venous Injury in Nanda, chapter 20](https://www.us.elsevierhealth.com/media/wysiwyg/us/pdf/sample-chapter-9780323509619.pdf) | `surgical_vascular_graph.py` exposes regional supply and drainage deficit-seconds, segment continuity and individual wound sealing. `test_surgical_vascular_graph.py` distinguishes arterial and venous occlusion and sealed transection. | Declared resistances and interfaces model a partial generated graph. No observed patient conductance, microvasculature, anatomical supply role or infarction probability follows. |
| Retractor contact and sustained load can have different mechanical consequences. Shift validation needs observed landmarks or imaging. | [Kretschmer et al., Retractorless Surgery, §30.1 and retraction discussion](https://link.springer.com/chapter/10.1007/978-981-10-8950-3_30), [Miga et al., model-based intraoperative shift compensation](https://pmc.ncbi.nlm.nih.gov/articles/PMC4834281/) | The opt-in `surgical_mechanical_exposure.py` reports regional peak and integrated load, strain or lattice exposure. `test_surgical_retractor_runtime.py` checks touch before load, sustained loading, separation, ambiguous force attribution and cold replay. | The lattice displacement ratio is dimensionless and supplies no stress estimate. A cumulative peak change does not recover a within-interval peak. Registration perturbations are sensitivity scenarios. |

In the generated vascular control at six modeled seconds, arterial
occlusion had 6.00 supply and 1.28 drainage deficit-seconds. The venous
occlusion reversed these values. Sealing the transected artery stopped
wound flow and left the segment severed, with 6.00 supply deficit-seconds.
In the mechanically loaded slab, a further 0.05 s dwell raised the modeled
force integral from 6.42 to 44.24 µN·s and the stress² volume–time integral
from 1,832 to 12,425 Pa²·mm³·s. The peak stress remained 245 Pa. These are
bounded engineering exposures under declared parameters.

For clinical prediction, the [RHUH label audit](rhuh-outcome-audit.md)
found 26 No, six Transient, six Minor Persistent and two Major Persistent
records. Clinical assessment time, new or worsened deficit relative to
baseline, functional domain and severity rubric are unavailable. The 72-hour
imaging window does not date the clinical label. A future domain-specific
endpoint needs baseline, domain, severity, treatment context, assessment
timing and follow-up. Ninety-day persistence and permanent deficit are
different endpoints. Group all visits and generated siblings by source
patient before splitting.

[ReMIND, Data Records and Technical Validation](https://pmc.ncbi.nlm.nih.gov/articles/PMC11093985/)
supports observed shift and residual geometry experiments. Its released
cohort has 114 cases, 113 preoperative whole-tumor labels, three separate
planned subtotal target labels and 58 intraoperative residual annotations.
These data do not identify a force-to-injury relation. The UCSF-PDGM source
provides preoperative multimodal imaging and tumor labels. EDEN2020 provides
healthy development anatomy, with synthetic lesions added locally. Neither
study comparison is held-out patient validation. [UCSF-PDGM methods](https://pmc.ncbi.nlm.nih.gov/articles/PMC9748624/) · [EDEN2020 source](https://zenodo.org/records/3994749)

An observed-care predictor targets outcomes under the data-generating
treatment practices. Estimating risk under an unperformed plan requires a
specified intervention and additional identification assumptions and
validation data. [Keogh and van Geloven, evaluation under interventions](https://pmc.ncbi.nlm.nih.gov/articles/PMC11332371/) · [van Geloven et al., treatment in prediction](https://pmc.ncbi.nlm.nih.gov/articles/PMC7387325/)
Use [TRIPOD+AI](https://www.bmj.com/content/385/bmj-2023-078378) for transparent
reporting and [PROBAST+AI](https://www.bmj.com/content/388/bmj-2024-082505) for
bias and applicability assessment. Patient-specific deficit probabilities
remain unavailable.

### Launch and reproduce

From the primary checkout, build the desktop and choose fresh ignored output
paths. Run one engine-heavy command at a time.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
pnpm --dir desktop build
.venv/bin/python scripts/demonstrate_evidence_aware_planning.py \
  --output testcases/evidence-aware-repro
desktop/node_modules/.bin/electron desktop --case \
  "$PWD/testcases/evidence-aware-repro/permitted-overlap.ressectionlab"
```

In **Rehearse → Compare**, use **Inspect decision at action 0** to return to
the state where CST preservation changes the continuation. Open
`critical-residual.ressectionlab` in the same way for the residual decision.
The actual hidden desktop runs saved portable copies and opened them in
fresh processes. See `testcases/evidence-aware-planning-desktop-v1/`
under `matched-overlap-cold` and `critical-stop-cold` for decisions, captures
and verification receipts. The `matched-overlap-inspected` capture also
verifies selecting the exact pre-treatment decision state and returning to
the checked endpoint. To reproduce the hidden save and reopen:

```sh
mkdir -p testcases/evidence-aware-ui-repro
PLANNING_INPUT=testcases/evidence-aware-repro/permitted-overlap.ressectionlab \
PLANNING_OUTPUT=testcases/evidence-aware-ui-repro/overlap \
PLANNING_EXPECT=overlap desktop/node_modules/.bin/electron desktop/electron/verify-planning-evidence.cjs
PLANNING_INPUT=testcases/evidence-aware-ui-repro/overlap/saved.ressectionlab \
PLANNING_OUTPUT=testcases/evidence-aware-ui-repro/overlap-cold \
PLANNING_PRIOR=testcases/evidence-aware-ui-repro/overlap/report.json \
PLANNING_EXPECT=overlap desktop/node_modules/.bin/electron desktop/electron/verify-planning-evidence.cjs
```

Use `scripts/stage_planning_evidence.py --output testcases/cortical-access-repro`
for the generated access control. Open the produced `comparison.rsworkspace`
and choose **Plan & compare**. For a completed native study, pass
`--source /path/to/patient-anatomy.json --target <layer-id> --radius 1`.
The script uses a private source copy. It also accepts a previously saved
`.rsworkspace`. For example, these are the exact source and target inputs:

```sh
drive=$(.venv/bin/python -c 'from resectionlab.data_root import checked_root; print(checked_root(expected_uuid="9CC3623C-E38B-3EEE-B6BB-B9A06C193700"))')
.venv/bin/python scripts/stage_planning_evidence.py \
  --source "$drive/prepared/eden2020-approach-comparison-goal-v1/CTRL_1277/patient-anatomy.json" \
  --target synthetic-target --radius 1 --output testcases/eden-1277-evidence-repro
.venv/bin/python scripts/stage_planning_evidence.py \
  --source testcases/outputs/adaptive-patient-usc-0005-20261117.ecg5sS/refresh-v6/patient.rsworkspace \
  --target f59e515c-197f-4d11-ba97-2b0a9ac45ed1-4 --radius 1 --output testcases/ucsf-0005-evidence-repro
```

Cortical receipts now use the v7 geometry evaluator. Older receipts remain
available as historical measurements and require reassessment for current
results. Rich/restricted nomination still freezes each arm using its own
inputs before shared reference assessment. A reference veto is reported
separately from raw nomination. The bounded cohort above is a separate
simulation comparison and makes no rich-versus-restricted performance claim.

### Native and desktop verification

Hidden desktop inspection opened three current geometric alternatives each
for the EDEN CTRL_1277 synthetic target and UCSF-PDGM-0005 supplied enhancing
lesion. The measured label volumes were 9,174.7 and 2,974.0 mm³ respectively.
Both explicitly reported missing cortical surface, compartment and hemisphere
evidence. Residual after treatment was unassessed. No study-owned files were
changed. The EDEN result used a private copy of the native study because its
older manifest references a package in the external collection. The UCSF
comparison is portable. A separate generated cortical workspace reopened with
its supported oblique access assessment and 27 mm³ synthetic lesion label.

In `testcases/evidence-aware-planning-desktop-v1/`, see `eden-1277-view-02`,
`ucsf-0005-view` and `generated-access-reopened` for hidden screenshots and
source bindings. The first EDEN view reached its time limit while the
preparation thread held the reconstruction slot. The bounded rerun passed
using the same measurement and untouched study source.

Focused regressions passed 295 Python tests, including the native geometry,
procedure, source accounting, mechanics, vascular, STOP and C++ geometry
checks. The desktop suite passed 1,400 tests and the production build passed.
An independent integration review led to checking all recorded histories
and canonical STOP on cold admission, tying decisions to executed skill
spans and prefix source removals, and disclosing projection and peak
semantics. The separately probed historical functional suite has two
pre-existing failures, reproduced against the base code, involving the
hard-exclusion admission contract and a closed training entry point.

## Native glioma evidence integration

**Plan & compare** now derives a consequence readout for up to three saved
approaches. Its packet binds the current snapshot, selected lesion, approach
parameters, and measurement hashes. It carries the geometric quantity, unit,
source type, coverage and available source identity. Older v7 measurements stay
readable. A stored positive segment encounter needs reassessment to obtain a
distinct streamline count. Out-of-field or unavailable quantities stay
explicitly qualified. Registration reports separate sampled landmark residual
from unmeasured whole-field error. Perturbation scenarios describe sensitivity
to stated offsets.

| Prepared study | Target membership | Corridor target reach A / B / C (mm³) | Brain traversal upper bound A / B / C (mm³) | Nominal supplied tract encounters |
| --- | ---: | ---: | ---: | --- |
| UCSF-PDGM-0005, enhancing label supplied with the study | 2,974.0 mm³ | 33 / 14 / 21 | 328 / 320 / 311 | Unknown, no supplied bundle |
| EDEN CTRL_1277, generated core + rim on a healthy scan | 9,174.7 mm³ | 24.6 / 51.7 / 29.5 | 16.0 / 20.0 / 8.0 | Zero detected among seven supplied bundles per route |

A has the most geometric reach in the UCSF comparison and the greatest
traversal bound. EDEN B reaches the most labelled centres and C has the lowest
traversal bound. All six routes remain at **reassess before treatment**. The
source masks lack the required cortical-access evidence, and these static
comparisons have unknown treatment, residual, functional, flow, load and
clinical outcomes. Derived brain and vascular labels retain their model
provenance. The supplied glioma label is an imaging compartment with the
annotation limits described in the [UCSF-PDGM methods](https://pmc.ncbi.nlm.nih.gov/articles/PMC9748624/).
Geometric tract encounters cover the supplied reconstructions and their
acquisition fields. [Maier-Hein et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC5677006/)

The bounded generated controller now accepts an explicit named removal
priority. Source membership, treatment eligibility, candidate inventory,
scope of nominal tip contact, and modeled time and attempt limits bind its
projections. Native replay verifies the projection against the recorded
prefix. At the same initial overlap geometry, the motor-cortex priority
returns **reassess**. The measured frontier preserves the 54 mm³ treatment
with 27 mm³ projected motor membership option and the 81/54 option. The
CST-only priority returns **continue**, retaining the same four entries in the
full treatment–harm frontier. Under an explicit motor-cortex priority, the
executed critical-residual control treated 135/216 mm³ and retained 81 mm³ at
its independently declared cerebellar boundary with checked STOP. The matched
conditional/preservation/search executions used 10/11/10 physical requests
and 0/0/74 previews. The evidence-aware controller projects nominal contact,
while search evaluates explicit physical previews. Reports keep these costs,
replay requests and timing separate from the treatment and harm comparison.

The extended consequence vector identifies source and prefix for functional
removal, cut-edge incidence and retained contact. Its revised mechanism rows
include the vascular region and arterial/venous interface, or the mechanical
region and material, with units and aggregation. In the generated controls,
arterial and venous occlusions each produced zero bleeding with different
supply/drainage deficits (2.319/0.244 and 0.244/2.319 deficit-seconds).
Arterial cut generated 1.509 mm³ of modeled blood. An extra 0.05 s of
retraction left peak stress at 245.024 Pa and increased the force integral
from 6.421 to 44.236 µN·s. Ambiguous force attribution across tissue
boundaries remains unknown. The mechanism comparison keeps the v3 archive
reader for earlier vectors.

### Reproduce this integration

The ignored local results are under `testcases/native-glioma-integration-v1/`.
The compact `case-comparison.json` indexes the two native cases, the configured
decisions, and their separate generated mechanism controls. See `final-ucsf`,
`final-eden` and `final-configured-residual-cold` for hidden desktop captures
with the exact candidate build.
Use the prepared study paths from [Launch and reproduce](#launch-and-reproduce)
or the existing local comparison copies. The EDEN copy keeps its manifest,
approach measurements and `restorable-source-payload.json` checksum list.
If its duplicate imaging was cleared, restore `arrays`, `originals` and
`revisions` from the verified CTRL_1277 study using the copy command in
[Hidden EDEN verification](#hidden-eden-verification). If the drive is absent,
run UCSF and the generated checks independently. Choose fresh output directories.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
pnpm --dir desktop build
mkdir -p testcases/native-evidence-repro
PLANNING_NATIVE_COMPARISON=1 PLANNING_EXPECT=incomplete \
  PLANNING_INPUT=testcases/evidence-aware-planning-desktop-v1/ucsf-0005-local/comparison.rsworkspace \
  PLANNING_OUTPUT=testcases/native-evidence-repro/ucsf \
  desktop/node_modules/.bin/electron desktop/electron/verify-planning-evidence.cjs
PLANNING_NATIVE_COMPARISON=1 PLANNING_EXPECT=incomplete \
  PLANNING_INPUT=testcases/evidence-aware-planning-desktop-v1/eden-1277-local/study/patient-anatomy.json \
  PLANNING_OUTPUT=testcases/native-evidence-repro/eden \
  desktop/node_modules/.bin/electron desktop/electron/verify-planning-evidence.cjs
.venv/bin/python scripts/demonstrate_evidence_aware_planning.py --case permitted-overlap \
  --preservation-metric structure:motor-cortex:removedMm3 --projection-only \
  --output testcases/native-evidence-repro/motor-preference
.venv/bin/python scripts/demonstrate_evidence_aware_planning.py --case critical-residual \
  --preservation-metric structure:motor-cortex:removedMm3 \
  --output testcases/native-evidence-repro/configured-residual
RESSECTIONLAB_MECHANISM_RECEIPT=testcases/native-evidence-repro/mechanisms.json \
  .venv/bin/python -m pytest -q tests/test_surgical_mechanism_comparison.py
```

Run the reviewed three-case script from `119b8e68` for historical
reproduction, or omit the case and preservation switches for the default
protocol. The reviewed run independently verified all nine episodes, twelve
portable branches and seventeen decision prefixes. The nine rows agreed in
treatment, harm, physical request counts and verified endpoints. The five
resealed source/coverage/residual/prefix-harm/skill corruptions were refused.
The reviewed snapshot passed the original 295 focused Python tests and 1,400
desktop tests. The candidate passed 344 focused Python tests, 1,400 desktop
tests and the production build. The initial candidate omitted the functional
serializer change, which caused five exact-snapshot failures. The corrected
candidate passed those tests. The separate `test_functional_evidence.py` and
`test_functional_native_bridge.py` probes each reproduced two reviewed failures
under the same source-exclusion and recorded-experience guards.

Clinician review needs case-specific lesion definitions, access and registration
review, and evidence appropriate to tract preservation and vascular territory
assessment. Validating simulated effects needs matched observations of
instrument use, intraoperative function and flow, and tissue response.
Domain-specific outcome validation requires linked baseline, severity, timing
and follow-up, with independent patient-level evaluation. Clinical deficit
probabilities remain unavailable.
## Two corridors under sampled hidden truth (November 30, 2026)

Protocol `manifests/experiments/approach-comparison-uncertainty-v1.json`,
frozen in commit `924e5101` before any comparison outcome was computed;
numbers in [`artifacts/approach-comparison-uncertainty-v1/RESULT.md`](../artifacts/approach-comparison-uncertainty-v1/RESULT.md).
A research comparison of simulated consequences, not a recommendation.

**Read the limits first.**

- One host. CTRL_1277 is a healthy volunteer's head with a generated right
  frontal tumour (13,696 mm³) and estimated skull, cortex, vessels and tracts.
  The planned held-out host was **not run**: the only scripted opening was
  refused on CTRL_0866 (craniotome footplate course) and CTRL_0933 (foot
  seating, `SHAFT_COLLISION`) before the protocol was frozen.
- Post-exposure only. Both arms start from the recorded operation at action
  374 (scalp, bone and dura opened; the recorded corticotomy made; 8 mm³ of
  tumour removed). Both corridors pass through that one craniotomy and its
  18 mm dural opening, so the entries are 12.2 mm apart, not 25 mm: no second
  opening was simulated, and its cost would be unknown. Arm A inherits the
  recorded corticotomy; arm B must make its own. That asymmetry is part of
  what is being compared.
- Short horizon. Each arm had 200 engine actions (about 1.5–3 simulated
  minutes, 600 s and 3,000 mm³ caps never reached). That removes 0–3.5 % of the
  tumour: this compares how each corridor starts the debulking, not a complete
  resection.
- Assumed error. Hidden truth is the operator-environment distribution reused
  unchanged (lesion and tract estimate ±1 mm along the depth axis, rigid
  registration error SD 1.5 mm, capped at 3 mm), labelled assumed-research.
  Vessel estimates are used as segmented; their error is not modelled.
- Tract figures are removal of tract-estimate membership (`membership_harm`,
  accounting revision 2, provenance estimated). They are not function and
  carry no deficit probability.

**What was compared.** The same scripted controller, through the engine's
public actions, with the same 200-action budget and margins (3 mm tract band,
2.4 mm vessel clearance), worked a pivot fan along each corridor:

- **A, entry-column corridor:** the recorded corticotomy column, straight down
  the outward normal (the shortest convexity corridor the scene was built on).
- **B, tract-distal offset corridor:** a new cortical entry 12.2 mm away, 4 mm
  inside the dural rim, tilted 15° toward the lesion centre. The frozen rule
  picked it as the corridor farthest (4.9 mm) from the tract estimate outside
  the lesion, with no vessel estimate within 4.5 mm.

Each arm ran on the same eight seeded truth samples (paired). As a negative
control, each arm ran again on eight other samples. That shows how much one
approach's results move by chance alone.

**Results** (median, with the worst run in brackets; full distributions in the
artifact):

| | A: recorded column | B: offset 12 mm | Larger than chance? |
| --- | ---: | ---: | --- |
| Tumour removed in the window, mm³ | 192 (122) | 75 (0) | No: the same approach moved 156 mm³ between sample sets |
| Cortex removed, mm³ | 69 (118) | 163 (220) | **Yes**: B's own corticotomy |
| Language-tract estimate removed inside the lesion, mm³ | 22 (81) | 0 (37) | No |
| Tract estimate removed outside the lesion, mm³ | 0 (5) | 0 (4) | No |
| Runs stopped by a vessel wall event | 2 of 8 | 0 of 8 | Not established (4 of 16 vs 0 of 16 over both sample sets) |
| Modelled blood loss, mm³ | 78 (623) | 28 (58) | No |
| Lines ended by the shaft meeting the exposure | 0 (0) | 4.5 (43) | Only under the looser reading |

**The tradeoff in plain words.** A begins in a corticotomy that already exists.
It reaches tumour at once and goes deeper (median 13 mm, at most 27 mm). It
passes through the arcuate estimate that lies inside the tumour, and in a
quarter of runs it met a vessel. In one of those runs the wound stayed open,
with 623 mm³ of modelled blood loss. B stays clear of the tract and vessel
estimates early on. It pays with about 80 mm³ more cortex for a second
corticotomy. Near the rim, 1–3 mm of registration error pushes its shaft onto
the cranial layer, so it removed little tumour in this window. Neither corridor
came near the 9,329 mm³ planned extent: every run left more than 13,200 mm³ of
tumour. Eight samples of this error distribution cannot separate the two
corridors on resection, blood loss or tract-membership removal.

**Unknown.**
- Function after any tract-membership removal.
- Vascular territory and perfusion.
- True vessel positions (the vessel-estimate error is not modelled).
- The cost of any opening other than the recorded one.
- Tissue mechanics calibration.
- Behaviour beyond 200 actions.
- Any second host.

**Reproduce.** Restore the action-374 checkpoint from the drive archive named
in the manifest into
`testcases/outputs/approach-comparison-20261130/source/replay-07a/`. Then run,
one job at a time:

```sh
S=testcases/outputs/approach-comparison-20261130/study
.venv/bin/python scripts/compare_approaches_under_uncertainty.py select CTRL_1277 --output $S
.venv/bin/python scripts/dev_job.py run --name approach-A-1-8 --kind replay --wait -- \
  .venv/bin/python scripts/compare_approaches_under_uncertainty.py run CTRL_1277 --arm A --seeds 1-8 --output $S
# likewise: --arm B --seeds 1-8, --arm A --seeds 9-16, --arm B --seeds 9-16
.venv/bin/python scripts/compare_approaches_under_uncertainty.py summarize --output $S
```

Each run records its action list and `finalStateId`. A repeat on the same code
should reproduce them. No repeat was run here.
