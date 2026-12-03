# Spatial observations and the remaining transfer gap

The existing native learner is an annotation-assisted procedural policy. It does not infer anatomy from uploaded scans. Its MLP receives action summaries and compact state ([learning.py](../src/resectionlab/learning.py#L238), [feature schema](../src/resectionlab/policy_inputs.py#L14)). This is compatible with the specification's annotation-assisted track; it does not establish the separate end-to-end inference track or unseen-patient generalization ([MASTER_PLAN](../MASTER_PLAN.md#L195)).

Before action selection, target benefit, normal volume and remaining-target fraction use supplied target fractions and exact simulator remaining tissue. Adjacent-target fraction reads endpoint-neighborhood labels ([simulation.py](../src/resectionlab/simulation.py#L378)). Additional native features describe predicted partial contacts after excluding previously charged/removed cells ([native_simulation.py](../src/resectionlab/native_simulation.py#L252)). Expanded-axis proposal endpoints themselves depend on remaining target labels; native previews filter candidates and provide removal/contact footprints ([native_proposals.py](../src/resectionlab/native_proposals.py#L297), [native_axis_simulation.py](../src/resectionlab/native_axis_simulation.py#L265)). Adding a scan encoder to these rows would preserve these privileged shortcuts.

Nominal functional evidence is separated from sampled hidden functional rewards ([native_simulation.py](../src/resectionlab/native_simulation.py#L274)). Availability flags indicate whether nominal arrays were supplied; absent fields become zero internally. Missing-evidence reports retain null functional metrics and null clinical probabilities, but the flags do not force abstention, infer unknown hazards, or calibrate safety ([construction](../src/resectionlab/native_simulation.py#L99), [reporting](../src/resectionlab/simulation.py#L475)).

The native environment does model sequential removal: contained source cells, connected frontier, and shaft clearance through the prior cavity are checked at each microstep. It assumes an intracranial aperture and rigid tissue; it does not simulate scalp/skull opening, deformation or clinical injury ([native_resection.py](../src/resectionlab/native_resection.py#L371)). The retained feature-unit study used zero human pretraining patients and one previously explored structural case; no learned arm exceeded search ([completed result](../artifacts/learning/procedural-native-feature-units-v1/RESULT.md)).

The new [spatial observation contract](../src/resectionlab/spatial_observations.py) separates six image/estimate/state channels, voxel coverage, channel availability, physical affine, complete tool/action geometry, and observed cavity/access/budget. Primary synthetic-scan and inference-only tracks reject supplied annotation channels. Optional estimates must declare scan-only derivation; this declaration alone cannot prove upstream causality. Missing structural scan or observed cavity is an explicit gate. Uncovered values are erased. No future reward, reference mask, predicted removal/contact summary, or caller-supplied action mask enters this adapter. Its mask expresses only STOP and the observed action budget; tool feasibility remains the task's responsibility. Intensities are preserved without normalization. Its fingerprint identifies tensors/provenance; source receipts must additionally join `source_id`.

The October 4 [steering](retired-docs-20261126.md) supersedes the previously proposed procedural training experiment. Paid-opening and hidden-reference-swap fixtures now serve only as software controls; no synthetic population training ran. The common opt-in [nominal/cavity provider](native-spatial-task.md) uses explicit permitted target evidence and observed tissue state, with zero engine target labels and complete-tool validation. Independent controls preserve actor observations, proposals and search decisions when private reference truth changes, including after a cut. Supplied annotations remain explicit inputs in the annotation-assisted track; these tests do not establish a scan-only tumor estimator.

The next training inputs are the frozen real BTC development cohort. PAT05's first successful spatial profile exposed a shallow action catalog and limited image context; it performed no updates. Broader proposals and crop coverage must be measured before declaring search or training budgets. Search can read the full nominal field while the actor sees a bounded crop, so shared action IDs alone do not establish equal available context. Report that representation gap and independent-patient performance explicitly.

All six TRAIN roles remain fixed. Current estimated support conflicts with supplied annotations for PAT16 and PAT20; do not repair those masks using target labels, drop failures from cohort totals, or fabricate STOP teachers. A prospectively declared partial-contribution on-policy pilot can retain both input failures and report the actual contributors among the other four patients. The existing six-patient imitation sampler remains gated on six valid histories. SELECT26/27 may select checkpoints, never provide population gradients; PAT29/31 and the external final cohort remain unopened. Neither current software checks nor the prior feature-unit result demonstrate real-patient spatial learning or transfer.

## Operator observation and hidden truth (November 30)

`SurgicalRLEnv` remains the `privileged-annotation-assisted` observation:
- its local channels read exact labels, target and protected membership, temperature, displacement and cut edges at depth;
- `metrics`, `goal` and `cleanup` are exact ledgers, including the remaining-target fraction and active bleeding-source counts;
- procedure mode adds the full source arrays and the exact removal mask;
- `info` carries the whole evaluation.

`surgical_operator_env.OperatorSurgicalEnv` (schema `resectionlab.surgical-rl.operator.v1`) gives a controller only what a surgeon could see or measure:
- commanded tool state, budgets, counters and the last outcome status;
- the preoperative estimate (material, lesion and tract membership) sampled around the *reported* tip;
- the visible cavity (removed cells with an open line of sight along the declared viewing axis), measured from the real instrument;
- visible fluid and debris;
- navigation: the reported tip's distance to the estimated tract, and whether it lies inside the estimated lesion;
- the last stimulation result, labelled a model-estimate sensor.

Its public `info` holds only the schema, ids, outcome status and reason code, and attempt counters. Everything else (the sampled truth, exact ledgers, the full inner `info` and structure-harm v2) is returned only by `evaluation()`. `action_masks_from_observation(obs)` uses the observation alone.

**Hidden truth.** Each reset draws a declared, seeded `TruthDistribution`: whole-cell lesion and tract-estimate shifts along one axis, and a rigid registration offset. The engine runs on that perturbed scene. The estimate is fixed, and air stays air. The reward is computed from the truth; it is a training signal, never a policy input. Termination on a hidden damage budget also depends on the truth; the leakage check treats it as a terminal flag.

**Leakage check.** `counterfactual_leakage(env_a, env_b, actions, seed_a=, seed_b=)` is reusable for any environment exposing `reset`/`step_action`/`evaluation`. It runs one action prefix on two episodes with the same estimate and different hidden truth. It returns the first step and fields where observations, `info` or masks differ, and lists as leaks any field that is not a declared sensor:
- navigation and `estimate_local` read the registration;
- stimulation, the visible cavity, field fluid and the last outcome read tissue response.

Two limits of that check, which stay because `surgical_operator_env.py` is pinned by SHA-256 in the finished `wall-stop-skill-v1` experiment:
- **It stops at the first divergence.** With any registration offset in the truth distribution, navigation and `estimate_local` already differ at reset, so it returns `divergedAt: 0` with no leaks and checks no step after the reset. A leak in a non-sensor channel later in the episode is not seen.
- **The outcome code is compared raw and excused with the outcome.** At the first divergence an `info` difference is accepted whenever `last_outcome` also differs, and `info.outcome.reasonCode` is the engine's raw code, which can name the true material behind a stop (`PROTECTED_STRUCTURE`, `VESSEL_WALL_SWEEP_*` or `RETAINED_TISSUE_COLLISION`). A policy reading `info` can learn what it hit, which an operator only feels as a stop.

`surgical_observation_leakage.strict_counterfactual_leakage` (a separate module, so the pinned file is unchanged) runs the same pair past legitimate sensor differences and compares every non-sensor channel (observation fields outside the declared sensors, the action mask, `info` other than its outcome) at every step until the episodes end or their termination flags differ. It judges the outcome by an operator-observable class (`refusal_class`: every contact, collision, protected-structure, vessel and aspiration stop is one class, an assumed-research observation model): a raw code that differs within one class, or a class that differs with the same status, is a leak. `tests/test_surgical_observation_leakage.py` shows both limits on scripted pairs and that the strict check reports them. The wall-stop results were produced under the pinned check and have not been re-checked with the strict one.

`surgical_wall_stop_task.controller_leakage` applies the same test to a controller's choices. Identical features with different choices are a leak. The tests confirm that a deliberately leaky observation and a truth-reading controller are both caught.

**Not modelled yet.** Tissue appearance at the cavity wall (tumour versus brain), sensor noise beyond registration, and intraoperative shift beyond whole-cell offsets.

**Privileged fields still reaching the human UI and the scripted operator.** These need gating in a later change; none was changed here.

From `SurgicalEngine.view()` / `observe()` through the bridge:
- `metrics`: `targetRemovedMm3`, `nonTargetRemovedMm3`, `removedByLabelMm3`, injury `ByRegion` and laceration shares, and bleeding/ooze totals;
- `originalTargetResidualMm3`;
- raw `observations` mapping rows, which carry true retained-tract distances (the projected `operatorObservationV1` is the operator version);
- `removed`, `moved`, `cuts`, `cutEdges`, `transectedEdges`, `deformation` and `debris`;
- `sources`, `vesselWounds`, `vesselBleedingV1` (the hidden ooze ledger), `vesselsV2` and `vascularGraphV1`;
- `thermal`, `contact`, `drillingV2` temperatures and `cusaV3` pending work;
- `brainShiftV1` (the true shift) and `navigationV1.privilegedTruth`;
- the `protection` guard report;
- `history` receipts.

The renderer needs the geometry fields to draw the visible surface. Gating must separate display geometry from numbers shown in panels.

The ordinary desktop practice HUD can show passive instrument contact from the current committed action receipt. The existing swept-envelope guard supplies only the hand and instrument part for fully accepted inactive moves and withdrawals. The reading is transient and matches the state installed in the viewport. It uses neither the injury ledger nor a force estimate, and stays outside saved actions, replay history and `operatorObservationV1`.

**Live loop operator projection (December 3).** A `surgicalLiveLoop` request with `projection: 'operator'` gates the outcome channel of a held control:
- each shown state's `outcome` is replaced by `{status, refusalClass}`;
- the terminal summary omits the engine `outcome` and each quantum's `stop` text, keeps `operatorOutcome {status, refusalClass}` and a per-quantum `outcomeClass`, and replaces any reason that is not one of the loop's own with `Stopped (<class>).`;
- the bridge keeps the privileged summary and releases it once to an explicit `surgicalLiveDebrief {loopId}` request (the newest eight loops are held).

Without the projection every summary also carries `operatorOutcome` and `outcomeClass`. POSE frames of the binary state stream carry only the class (`surgical_state_stream.outcome_class`). The classes follow the declared observation model of `surgical_observation_leakage`: every code with a contact marker (protected structure, vessel, collision, tissue, aspiration and the like) is one contact class, split only by the visible status. So a stop at the corticospinal tract and one at retained tissue look the same. `tests/test_surgical_state_stream.py` checks this.

The projection does not yet gate the view fields listed above, nor `timeline`/`history` receipts. Those still carry raw outcomes and travel in the same reply. Gating them needs a projected view in the view-delta builder, with both the base and the delta projected. `OperatorSurgicalEnv` would need two changes to use these classes, and neither is made here: its public `info.outcome.reasonCode` would become the class, and `last_outcome` would be compared by class. `surgical_operator_env.py` is pinned by SHA-256.

Desktop panels that show these values:
- `RehearsalPanel.tsx` (target removed, residual target);
- `operative-scenarios.ts` (`originalTargetResidualMm3`);
- `SurgicalPanel.tsx` (exit-recovery target and non-target metrics);
- `ConsequenceComparisonPanel.tsx` and `InteractivePlanningPanel.tsx` (target removal).

The scripted operator (`scripts/rehearse_glioma_walkthrough.py` `DesktopEpisode.step`) records `view['metrics']` in its receipts. `scripts/host_staged_operation.py` and `host_resection_plan.py` plan from the exact scene labels, as their docstrings disclose.
