# Agent guide and documentation index

Start with [Find a feature and its tests](docs/developer-guide.md#find-a-feature-and-its-tests)
for implementation files, focused checks and commands. Use the [code map](#code-map)
for subsystem entry points, the [topic index](#documentation-by-topic) for
detailed guides and [current status](docs/current-status.md) for what works today.

## Project in one paragraph

RessectionLab is a local-first research workbench for patient-specific
neurosurgical planning and rehearsal: **Cases → Scans → Anatomy → Plan →
Rehearse**, plus **Sandbox**, the free-operation mode of Rehearse on a prepared field. The Electron/React/TypeScript desktop (`desktop/`) talks to a Python
engine (`src/resectionlab/`) through a sidecar, with an optional pybind11 C++
backend. `SurgicalEngine` is authoritative for actions, tissue state, replay and
save/reopen. Search and learned policies must share observations, actions,
constraints and evaluation. It is a research prototype, not a medical device.

## Rules that apply to every change

- When a feature, test entry point or guide is added, moved, renamed or retired,
  update its guide and affected index links in the same change. Follow the
  [documentation maintenance policy](CONTRIBUTING.md#documentation-maintenance).
- Keep provenance separate: source imaging, supplied annotations, model estimates,
  population priors and simulator-generated experience. Missing evidence stays
  UNKNOWN, never zero risk. See [README › Evidence and interpretation](README.md#evidence-and-interpretation).
- Geometry uses a declared physical frame in millimeters (RAS+ in the desktop;
  LPS sources convert once). See [viewer contracts](desktop/src/viewer/README.md).
- Do not reopen guarded legacy planning/training paths when reproducing earlier work.
- For visible desktop changes, follow the
  [UI principles and review checklist](desktop/src/README.md#desktop-ui-principles)
  and inspect the real app at 1440 × 900 and 1050 × 720.
- Patient data, models and many receipts live on the owner's optional HDD, not in
  Git. See the [local storage ledger](docs/local-storage-ledger.md). Ordinary
  development must not require that drive; report missing inputs explicitly.
- An engine performance change must reproduce every recorded state id
  (`scripts/engine_segment_bench.py` exits 1 on any difference). It must keep
  the replaced path selectable through `RESECTIONLAB_REFERENCE_PATHS`. A changed
  physical model is an opt-in, versioned declaration recorded in the state, such
  as `steppingRevision`, `removalField`, `fluidLawRevision` or a
  `closureReadiness` revision. Recordings without it must replay unchanged.
- The primary checkout is shared by several agents. Stage and commit only
  explicit paths (`git add <paths>`, then check `git diff --cached --stat`).
  Never stash, switch branches or reset another agent's work.

## Build and test

| Task | Command or guide |
| --- | --- |
| Python environment | [README › Local development](README.md#local-development) (`requirements-lock.txt`, `pip install -e . --no-deps`); full setup, public cases and data rules in the [developer guide](docs/developer-guide.md) |
| Desktop | `pnpm --dir desktop install --frozen-lockfile`, `pnpm --dir desktop test`, `pnpm --dir desktop build`, `pnpm --dir desktop start` |
| Python tests | `.venv/bin/python -m pytest tests/<focused files> -q`; run the subsystem you touched |
| C++ backend | [C++ acceleration record](docs/cpp-acceleration.md) |
| Native physics world | `.venv/bin/python -m resectionlab.build_physics_native` rebuilds `_physics_cpp` in place (git-ignored; the receipt proves the physics objects reference no Python symbol). `pnpm --dir desktop start` first runs `scripts/ensure_physics_native.py`; [packaging](docs/electron-packaging.md#build-and-scientific-scope) builds it from captured sources. `.venv/bin/python -m pytest tests/test_physics_world.py tests/test_physics_grid.py tests/test_physics_episode.py -q` (`-s -k native_tray` for [tray coverage](docs/rehearsal-performance.md#plain-sandbox-check-and-tray-coverage-x1-december-15); the grid's real-start tests cache the pia table under `testcases/outputs/physics-material-cache`) |
| Optional world-tick extension | `.venv/bin/python -m resectionlab.build_world_native` builds `_world_cpp` in place. It is git-ignored, and without it the Python reference tick gives the same ids. See [the record](docs/cpp-acceleration.md#native-world-tick-of-stepping-revision-2-_world_cpp-november-30) |
| Engine state-id oracle | `scripts/engine_segment_bench.py PACKAGE --from source\|checkpoint\|cache …` re-executes recorded actions, times them and fails on any changed state id. Run heavy jobs one at a time through `scripts/dev_job.py`. See the [engine speed handoff](docs/operative-rehearsal-resume.md#engine-speed-handoff) |
| Verification and warm open | `scripts/segmented_verify.py` and `scripts/bridge_warm_open.py`; see [verifying and reopening](docs/operative-rehearsal-resume.md#verifying-and-reopening-the-recording) |
| Native tick gate | `scripts/native_tick_trace.py PACKAGE --out R.json [--scenario idle\|cut]` counts, by call tracing on every thread, the Python functions entered inside one complete tick; it exits 1 unless the count is zero. `--native` runs the same gate on a native-world episode in the real process (the default Sandbox runner; the tick thread's OS id, Python calls per thread). Add `--release` to require a right-hand release after Resume and a later tick. `--replay RECORDING` replays a native episode recorded in the app with `RESECTIONLAB_NATIVE_RECORD_DIR` unpaced, timing each family and the soft family's regions by stage, and exits 1 unless it reproduces the recorded digest (family by family; or the last `--rebaseline REASON` entry of the recording's `expected.json`, written when a declared change of the physics changes the session) (`--workers`, `--permute`, `--restore-at`, `--repeat`). `--law-override solver-2` replays the recorded start under the soft family's declared solver revision 2 (S8) against its own `expected-solver-2.json`, never the original expectation. [S10](docs/rehearsal-performance.md#over-budget-ticks-s10-december-16) adds `--law-override contact-4` with its own `expected-contact-4.json`, preserving the sampling surface and clock even on a resumed start. Use `--audit-penetration` in a separate pass for soft and stiff overlap and isolated thermal publication time. See the [Sandbox gates](docs/current-status.md#sandbox-december-13-2026) and the [resident world plan](docs/native-core-plan.md#the-resident-world-of-december-14-_physics_cpp). [S11](docs/rehearsal-performance.md#over-budget-ticks-s11-december-18) adds `--law-override solver-3` for factor-preconditioned contact on the original or resumed start with separate `expected-solver-3.json` and per-run factor and wait measurements. [S15](docs/rehearsal-performance.md#held-cut-contact-diagnosis-s15-december-20) adds `--law-override solver-4` for synchronous small contact systems with `expected-solver-4.json`. |
| Native replay budget | `scripts/native_replay_budget.py REPORT.json …` combines exact single-run replay receipts. See the [budget and attribution rules](docs/rehearsal-performance.md#native-replay-budget-december-20) and [focused tests](tests/test_native_replay_budget.py). |
| Hidden native session budget | `scripts/native_session_budget.py RUN_DIR …` checks complete active windows, first drawn response and sampled memory. See the [measurement rules](docs/rehearsal-performance.md#hidden-native-session-budget-december-20) and [tests](tests/test_native_session_budget.py). |
| Live tick profile | `scripts/live_tick_profile.py PACKAGE --out R.json` times the live loop by stage on a saved package and, with `--compare`, fails on any changed per-quantum state id. See the [record](docs/rehearsal-performance.md#live-tick-stage-profile-and-the-live-transaction-december-10) |
| Live practice harness | `desktop/electron/verify-live-practice.cjs` (hidden, `--loop` for the live simulation loop, `--scenario --configuration integrated` for a scripted free-manipulation [session](docs/rehearsal-performance.md#scenario-mode-of-the-hidden-harness-december-10)), summarised by `desktop/scripts/summarize-live-practice.mjs`. See the [protocol](docs/rehearsal-performance.md#live-practice-on-a-late-real-head-state-november-30) |
| Sandbox check | `desktop/electron/verify-live-practice.cjs PACKAGE OUT --sandbox --stepping r3-40 --size 1440x900` (hidden; needs a prepared start; unset `RESECTIONLAB_SANDBOX_WORLD` and check `sandbox.episodes` for `native`). [Mixed-tool timing and warmed Resets](docs/rehearsal-performance.md#sandbox-contact-and-cut-texture-performance-s14-december-19) use `--session --duration 600 --mixed-session` or `--session --reset-cycles 10`, `tests/test_surgical_episode_pause_reset.py`, `tests/test_surgical_episode_tool_matrix.py`. See [Sandbox](docs/desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) |
| Reference qualification | `scripts/physics_reference.py` runs every frozen case A to E of `manifests/physics-reference-cases-v1.json` through the native world and writes, per case, the response, the reference, the metric, PASS / FAIL / NOT MEASURED, the resolution and the change under dt/2 and h/2 (`--fast`, `--cases A1a,B1`, `--merge`; results in `testcases/outputs/sandbox-20261214/q1/`); `tests/test_physics_reference.py` asserts today's status of the fast cases. Use `--contact-revision 4` for the [S10 comparison](docs/simulator-qualification.md#s10-contact-qualification-december-16) on the fixtures’ original surfaces. See the [qualification status](docs/simulator-qualification.md#qualification-status-q1-december-14) and [Q4 brain comparison](docs/simulator-qualification.md#q4-regional-ogden-brain-december-15) (`--brain-law both --cases A1d --fast`, `--brain-law ogden-1 --cases STABILITY,HOLD,VESSEL,TRANSFER`, replay `--law-override`). Use `--solver-revision 3` for [S11 qualification](docs/simulator-qualification.md#s11-solver-qualification-december-18) on the original surfaces. Use `--solver-revision 4 --fast` for [S15](docs/simulator-qualification.md#s15-solver-qualification-december-20). [Thin-layer measurements](docs/rehearsal-performance.md#thin-stiff-layers-d2-december-20) include `tests/test_physics_soft.py -k "layer_cantilever or sheet_ or anatomy_box_search"`. Select `--sheet-revision 2` for references. Replay with `--law-override sheet-2` or exercise the failure policy alone with `--law-override atomic-3` (`atomic-2` without the cold restart). |
| Packaging | [Electron packaging](docs/electron-packaging.md), [dependency notices](docs/dependency-notices.md), [dependency locks](docs/dependency-lock-separation.md) |
| Reproducing reports | [Artifact reproducibility](docs/artifact-reproducibility.md), [rehearsal support scripts](scripts/rehearsal_support/README.md) |

## Code map

| Path | Contents |
| --- | --- |
| `src/resectionlab/surgical_engine.py` | Authoritative engine: actions, tissue state, replay, snapshots |
| `src/resectionlab/surgical_*.py` | Instruments, physics, planning, cranial/joint search, procedure policy, RL wrapper (`surgical_rl_env.py`) |
| `src/resectionlab/surgical_native_*.py`, `native_backend.py`, `geometry_native.cpp` | Optional compiled backend and its control layer |
| `src/resectionlab/surgical_world_clock.py`, `surgical_world_state.py`, `surgical_rollback_journal.py`, `world_native.cpp`, `build_world_native.py` | Opt-in stepping revisions 2 and 3: the world clock with contact-free flight (revision 3 adds the moving hand's own contact on the motion clock, `quantum`, `quanta`, `advance` and a declared rest law), the resident world state and its optional native field kernel (`_world_cpp`), and journaled rollback |
| `src/resectionlab/surgical_tissue_mechanics_v3.py`, `surgical_tissue_mechanics_v4.py`, `surgical_pial_boundary.py`, `surgical_passive_contact.py` | Local hex mechanics (revision 4 with opt-in [persistent tissue state and sub-cell force separation](docs/surgical-physics-v2.md#persistent-tissue-state-and-sub-cell-force-separation-hex8-revision-4-options)), the registered cortical boundary and opt-in [passive dissector indentation](docs/surgical-physics-v2.md#passive-dissector-indentation-on-registered-pia) |
| `src/resectionlab/surgical_removal_field.py`, `surgical_fluid_hydrostatic.py`, `surgical_fluid_container.py` | Opt-in versioned models: the sub-cell CUSA removal field (`removalFieldV1`), fluid law revision 2 and [fluid law revision 4](docs/surgical-physics-v2.md#fluid-law-revision-4-the-open-space-of-the-material-field-as-container), whose container is the open space of the carved cavity |
| `src/resectionlab/surgical_embedded_vessels.py`, `surgical_membranes.py` | Opt-in [embedded vessel rods and tensioned membranes](docs/surgical-physics-v2.md#embedded-vessels-and-tensioned-membranes) (`embeddedVesselsV1`, arachnoid record) tied to the Hex8 revision-4 solve through the coupling seam |
| `src/resectionlab/surgical_cusa_flat_tip.py`, `surgical_material_boundary.py`, `surgical_label_boundary.py` | Removal field revision 2: the [flat-faced CUSA tip law and the pia-clipped material field](docs/cusa-contact-model.md#flat-cusa-tip-and-pia-clipped-material-removal-field-revision-2) shared by contact, removal, pial transport and display, and the opt-in [open tube of tip revision 3](docs/cusa-contact-model.md#open-cusa-tube-cusatiprevision-3-and-frazier-acquisition-on-the-drawn-material) and [label boundary](docs/cusa-contact-model.md#label-boundary-of-pia-clipped-v3-labelboundary-law-label-net-v1) (a constrained surface net of the labels; vacant points are carried by labelled ones) |
| `src/resectionlab/surgical_material_native.py`, `material_native.cpp`, `build_material_native.py` | First slice of the resident native core: the [native polytope builder](docs/cpp-acceleration.md#native-polytope-builder-of-the-material-lattice-_material_cpp-december-10) over a typed mirror of the material lattice (`_material_cpp`, built with `.venv/bin/python -m resectionlab.build_material_native`, git-ignored; the Python builder gives the same results) |
| `src/resectionlab/physics/`, `physics_world.py`, `physics_episode.py`, `physics_clearance.py`, `build_physics_native.py` | Resident native physics world `_physics_cpp` (unit U0 of the native Sandbox tick): immutable scene, clock, hands with the episode loop's goals and steering law in free flight, a tick thread that never runs Python (mailbox, pacing, pause/resume/reset, command log, frames), canonical snapshot/restore/digest, and the `Family` hook later units register their state through; only `bindings.cpp` includes pybind11. `desktop_bridge.py` selects `physics_episode.py` only for `surgicalEpisode` with `sandbox: true`, by default when `physics_world.available()`. `RESECTIONLAB_SANDBOX_WORLD=python` or an unavailable build selects Python; the status names the engine. Rehearse always uses Python. `physics/stroke_query.cpp` answers the Space-key stroke query on the tick thread. `physics_clearance.py` is the read-only query behind "Bring to the working point" on a native episode: the nearest registered site from which the hand's tool has a clear approach given the other tools in the field, and where none is offered (`choose_surface`) the pointed place on any surface the world holds ([how](docs/desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate), `tests/test_physics_clearance.py`, `tests/test_physics_surface_bring.py`). `physics_vessel_targets.py` lists the bleed-capable vessel cells near the site, with what covers them, for the hidden session's bleeding step ([record](docs/rehearsal-performance.md#bleeding-supply-and-steady-flow-f6-december-20), `tests/test_physics_vessel_targets.py`) |
| `src/resectionlab/reference_paths.py`, `surgical_segmented_verification.py` | Selection of the original implementations for differential runs (`RESECTIONLAB_REFERENCE_PATHS`), and resumable parallel verification sealed into the verified cache |
| `src/resectionlab/surgical_view_delta.py`, `surgical_live_loop.py`, `surgical_episode_loop.py` | Live practice: field-level view deltas, the sidecar simulation loop, and the [persistent episode loop](docs/rehearsal-performance.md#the-persistent-episode-loop-of-stepping-revision-3-december-11) of stepping revision 3 (one writer per episode, goals per hand, compact recording). What the episode publishes to the desktop is the [episode stream contract](docs/episode-stream-contract.md); the desktop side is `desktop/src/surgical-episode.ts`, `surgical-episode-run.ts` and `desktop/electron/surgical-episode-ipc.cjs` |
| `src/resectionlab/surgical_action_contract.py`, `surgical_operator_env.py` | One action contract for every controller, and operator-observation episodes with sampled hidden truth |
| `src/resectionlab/anatomy_*.py`, `patient_*.py`, `scan_*.py` | Scan intake, reconstruction, patient studies |
| `src/resectionlab/host_conversion.py`, `surgical_patch_centre.py`, `scripts/integrated_rehearsal.py` | [Host study from a head model and a case's source layers](docs/desktop-workflow.md#preparing-an-acquired-case-as-a-host-study), and the rules that place the tissue patch and find the [declaration state](docs/desktop-workflow.md#the-same-configuration-in-the-scripts-on-any-case) on any case |
| `src/resectionlab/desktop_bridge.py` | Python sidecar entry point used by `desktop/electron/sidecar.cjs` |
| `src/resectionlab/app/` | Historical Qt prototype; `app/reslice.py` is still used by registration |
| `desktop/src/` | React renderer; component contracts in [desktop/src/README.md](desktop/src/README.md) |
| `desktop/src/viewer/` | Three.js viewer, coordinate and rendering conventions in [viewer/README.md](desktop/src/viewer/README.md) |
| `desktop/electron/` | Main process, sidecar, packaging and hidden-app `verify-*.cjs` checks |
| `scripts/` | Acquisition, preparation, benchmark and verification entry points |
| `tests/` | Python tests (the `test_surgical_*` group covers the engine) |
| `manifests/` | Dataset acquisition records, experiment declarations, archive index |
| `artifacts/` | Small committed evidence and result summaries (`RESULT.md`) from dated milestones |
| `testcases/`, `outputs/` | Git-ignored local data and run outputs (a few legacy outputs are tracked) |

## Documentation by topic

**Status, goals and planning**
- [Current status](docs/current-status.md): maintained entry point and evidence limits
- [Patient to surgery: gates, shared contract and handoff](docs/patient-to-surgery-gates.md) and [paused branch preservation notice](DO-NOT-DELETE.md)
- [Decision-system objective](docs/decision-system-objective.md) and [progress](docs/decision-system-progress.md)
- [Supratentorial procedure policy](docs/supratentorial-procedure-policy.md): what an acquired case needs before a full procedure
- [Approach comparison checkpoint](docs/approach-comparison-checkpoint.md): native comparisons and evidence-aware planning
- [Next milestone: motor risk and planning evaluation](docs/motor-risk-and-planning-evaluation-next.md)
- [Research claims and evidence](docs/MEDIVIS_RESEARCH_TARGET.md), [innovation ledger](docs/INNOVATION_LEDGER.md), [environment and model card](docs/environment-card.md)
- Original research plan and references: [MASTER_PLAN.md](MASTER_PLAN.md), [ANNOTATED_REFERENCES.md](ANNOTATED_REFERENCES.md), [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md)
- Results history: [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md); retired steering and diaries: [retired documentation index](docs/retired-docs-20261126.md)

**Desktop workflow**
- [Using the Mac workspace](docs/desktop-workflow.md): scan-to-rehearsal, practice, replay, reproduction
- [Native patient anatomy workbench](docs/patient-anatomy-workbench.md), [fresh patient reproduction](docs/fresh-patient-reproduction.md)
- [Interactive patient planning](docs/interactive-patient-planning.md), [research planning](docs/research-planning.md), [neighboring paths panel](docs/neighboring-paths-panel.md)
- [Rehearsal performance](docs/rehearsal-performance.md), [surgeon rehearsal](docs/surgeon-rehearsal.md), [operative demonstration](docs/operative-demonstration.md)
- Sandbox (December 13): [open a prepared patient and operate](docs/desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate), [gates and limits](docs/current-status.md#sandbox-december-13-2026), [pause, resume and reset](docs/episode-stream-contract.md#pause-resume-and-reset)
- Persistent episode in the app (December 12): [stream completed and desktop controls](docs/rehearsal-performance.md#the-episode-stream-completed-and-the-episode-in-the-desktop-controls-december-12), [episode stream contract](docs/episode-stream-contract.md)
- [Real-time engine branch closed, December 12](docs/operative-rehearsal-resume.md#real-time-engine-branch-closed-december-12-2026): gates at the close, known defects, what is specified and not built; [native core plan](docs/native-core-plan.md) for moving state ownership into C++
- [Operative rehearsal: paused state and how to resume](docs/operative-rehearsal-resume.md): where the real-head rehearsal stopped (runs 10 and 11 refused closure), the [exit gates of the real-time work](docs/operative-rehearsal-resume.md#exit-gates-for-the-engine-speed-and-real-time-work-set-november-30-2026), the engine-speed evidence and the frozen-state renderer workflow
- Real-time engine (November 30): [clean reference-law comparison](docs/rehearsal-performance.md#clean-final-comparison-of-the-reference-law-november-30), [stepping revision 2](docs/surgical-physics-v2.md#stepping-revision-2-world-clock-and-free-flight) and its [measurements](docs/rehearsal-performance.md#stepping-revision-2-a-world-clock-beside-the-motion-clock-november-30), [live practice, view delta, live loop and tiered admission](docs/rehearsal-performance.md#live-practice-on-a-late-real-head-state-november-30), [starting a real-time practice episode](docs/desktop-workflow.md#start-a-real-time-practice-episode-from-a-saved-late-state)
- [Vascular rendering parity plan](docs/MEDIVIS-PARITY-PLAN.md): phases, gates and measurements for the vessel display work
- [POC A workbench](docs/poc-a-workbench.md) and [first-release gate ledger](docs/poc-first-gate-ledger.md) (October foundation)

**Data, cohorts and reconstruction**
- [Data rebuild and native study migration](docs/data-rebuild.md), [local storage ledger](docs/local-storage-ledger.md)
- [Dataset research catalog](docs/DATASET_ACQUISITION_ADDENDUM.md), [cohort registry](docs/cohort-registry.md), [patient corpus plan](docs/patient-corpus-plan.md)
- EDEN2020: [segmented synthetic cohort](docs/eden2020-healthy-synthetic.md), [local intake and vessel review](docs/eden2020-integration.md)
- Acquisition records: [public cases](docs/data_acquisition.md), [PAT05](docs/data_acquisition_pat05.md), [PAT16/PAT20](docs/data_acquisition_pat16_pat20.md), [BTC recovery](docs/btc-recovery-workspace.md), [Lausanne](docs/lausanne-original-ingestion.md), [ReMIND-001](docs/remind-001-development-acquisition.md), [RESECT](docs/resect-selective-acquisition.md)
- Brain extraction: [method](docs/brain_extraction.md) and its independent reviews (`docs/brain-extraction-*`)
- Vessels: [acquired vascular geometry](docs/native-vascular-geometry.md), [vascular graph](docs/vascular-graph.md)
- Diffusion and function: [diffusion pipeline](docs/diffusion-pipeline.md), [functional evidence contract](docs/functional_evidence.md), [population-prior sensitivity](docs/functional-evidence-integration.md), [critical structure evidence](docs/critical-structure-evidence.md), [prior registration](docs/prior-registration.md)

**Engine, instruments and physics**
- [Surgical toolbox API](docs/surgical-toolbox-api.md), [environment format](docs/surgical-environment-format.md), [shared guards](docs/shared-surgical-guards.md), [instrument audit](docs/surgeon-tool-audit.md)
- [Surgical physics V2](docs/surgical-physics-v2.md), [simulator qualification](docs/simulator-qualification.md) and its [frozen reference cases A–E](docs/simulator-qualification.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026) ([manifest](manifests/physics-reference-cases-v1.json)), [CUSA contact model](docs/cusa-contact-model.md), [bipolar heat](docs/bipolar-thermal.md), [planar blade](docs/planar-blade-maneuver.md)
- Opt-in models of November 30: [stepping revision 2, resident world state, journaled rollback and forks](docs/surgical-physics-v2.md#stepping-revision-2-world-clock-and-free-flight), [fluid law revision 2](docs/surgical-physics-v2.md#fluid-law-revision-2-hydrostatic-fill-and-spill-per-body) and [revision 4](docs/surgical-physics-v2.md#fluid-law-revision-4-the-open-space-of-the-material-field-as-container), [sub-cell removal field](docs/cusa-contact-model.md#sub-cell-removal-field-removalfieldv1), [closure readiness revisions 2–3](docs/operative-rehearsal-resume.md#1-second-engine-batch-for-closure-done-november-30-closure-refused)
- Continuum mechanics: [voxel continuum](docs/voxel-continuum.md), [donor transfer](docs/continuum-donor-transfer.md), [domain sensitivity](docs/continuum-domain-sensitivity.md), [contact reference](docs/continuum-contact-reference.md), [performance](docs/continuum-performance.md) and the other `docs/continuum-*` records
- Tissue mechanics evidence: [validation contract](docs/tissue-mechanics-validation.md), [measurements](docs/tissue-mechanics-measurements.md), [frameworks](docs/tissue-mechanics-frameworks.md), HBE/FEBio records (`docs/hbe-*`, `docs/mechanics-*`)
- Surface quality: [local surface audits](docs/local-surface-audits.md), [local surface filter](docs/local-surface-filter.md)

**Planning, search and RL**
- [Surgical RL environment](docs/surgical-rl-environment.md), [RL readiness](docs/rl-readiness.md), [bounded RL pilot](docs/surgical-pilot.md). Owner decision of November 30, 2026: no RL training for the real-time engine goal. The [wall-stop v1 result](docs/rl-readiness.md#wall-stop-skill-experiment-harness) is recorded as degenerate.
- [Operator observation and hidden truth](docs/rl-observation-gap.md#operator-observation-and-hidden-truth-november-30), [membership harm accounting](docs/functional_evidence.md#stimulation-mapping-estimate-and-structure-aware-harm-functionalmappingv1), [two corridors under sampled hidden truth](docs/approach-comparison-checkpoint.md#two-corridors-under-sampled-hidden-truth-november-30-2026)
- [Generated sequential benchmark](docs/generated-sequential-benchmark.md), [sequential milestone results](docs/sequential-milestone-results.md) and [execution record](docs/sequential-milestone-execution.md), [canonical endpoint](docs/canonical-endpoint-control-execution.md)
- [Consequence comparison](docs/consequence-comparison.md), [joint corridor/sector strategies](docs/joint-anatomy-strategies.md), [sector strategies](docs/sector-strategies.md), [coordinated burring](docs/coordinated-burring.md), [planning budget](docs/planning-budget.md)
- Research framing: [RL optimization hypotheses](docs/rl-optimization-hypotheses.md), [clinical inputs and RL utility](docs/rl-clinical-inputs-and-utility.md), [observation gap](docs/rl-observation-gap.md), [neurological outcome contract](docs/neurological-outcome-contract.md) and [limits](docs/neurological-outcome-inference-limits.md)
- Earlier native-task learning: [native simulation](docs/native-simulation.md), [native spatial task](docs/native-spatial-task.md), [native opening learning](docs/native-opening-learning.md), `docs/native-axis-*`

**Clinical and product research**
- [Glioma operative research dossier](docs/glioma-operative-research-dossier.md), [clinical feasibility review](docs/glioma-simulation-clinical-feasibility-review.md), [operative workflow model](docs/operative-workflow-model.md), [patient position model](docs/patient-position-model.md)
- [Medivis project blueprint](docs/medivis-project-blueprint.md), [Medivis patent review](docs/medivis-patent-opportunity-review.md)

For a topic without an index entry, use the [feature search](docs/developer-guide.md#find-a-feature-and-its-tests).
Dated run and audit records describe the revision and inputs they exercised.
