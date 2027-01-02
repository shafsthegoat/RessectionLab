# RessectionLab developer guide

This is the technical companion to the [project overview](../README.md): setup,
data acquisition, evidence rules and where to start in the docs.

RessectionLab is a local-first research workbench for patient-specific
neurosurgical planning and rehearsal. It follows one patient from acquired scans
and supplied annotations through reconstruction, source-slice inspection,
approach comparison and 3D rehearsal in **Cases → Scans → Anatomy → Plan →
Rehearse**. Every input needs an anatomical contribution or an exclusion reason.
`SurgicalEngine` is authoritative: executed replay shows the instrument actions
and tissue changes it recorded, while the geometric preview only illustrates a
selected route. Search and learned policies are compared under the same inputs,
actions and constraints. This is an experimental research platform, not a
clinically validated medical device.

**Start here:**

- [Current status and working entry points](current-status.md): architecture,
  current demonstrations, verification and evidence limits.
- [Desktop workflow](desktop-workflow.md): scan-to-rehearsal walkthrough,
  practice controls, replay and reproduction commands.
- [Contributor rules](../AGENTS.md) and [command and topic index](agent-index.md).
- [Maintenance policy](../CONTRIBUTING.md): keep current-use material, retire
  obsolete code/docs/artifacts and archive useful history outside the tracked tree.

In **Rehearse**, play the recorded instrument motion and tissue changes together
or export the observed engine frames as a movie. The generated cranial example
supports a separate editable practice episode after verified opening.
[Practice controls and starting case](desktop-workflow.md#practice-from-an-accepted-engine-state).
The selected acquired glioma route ends at an intact STOP before access, and
full acquired-patient completion remains zero.
[See the demonstration and its evidence limits](current-status/04-interactive-operative-practice.md#continuous-operative-rehearsal).

Additional datasets, models and historical archives may be on Shafrir's optional
HDD. The [local storage ledger](local-storage-ledger.md) records its location
and contents. This storage is unavailable to Sayem Kamal and other collaborators.

For the active Sandbox goal, see [current status](current-status.md).
Earlier work on the POC workbench, patient corpus, integrated rehearsal and
learning pilots is recorded in the [experiment log](../EXPERIMENT_LOG.md)
and the [topic index](agent-index.md#documentation-by-topic). Superseded steering prompts, handoffs and status diaries
are listed with restore commands in the
[retired documentation index](retired-docs-20261126.md). The
[cleanup execution record](cleanup-execution-20261116.md) documents the
archived historical data and verified restoration.

## Find a feature and its tests

| What you are working on | Start in the implementation | Focused checks |
| --- | --- | --- |
| [Cases · open a study](desktop-workflow.md#open-and-inspect-a-study) | [Case library](../desktop/electron/case-library.cjs) | [Library discovery and selection](../desktop/electron/case-library.test.cjs) |
| [Scans · import images and annotations](patient-anatomy-workbench.md#prepare-a-patient-study) | [Grouped intake](../src/resectionlab/anatomy_intake.py) | [Scan grouping, annotation binding and geometry](../tests/test_anatomy_intake.py) |
| [Anatomy · prepare a patient study](fresh-patient-reproduction.md#desktop-workflow-and-smoke-test) | [Anatomy preparation](../src/resectionlab/anatomy_preparation.py) | [Preparation and saved outputs](../tests/test_anatomy_preparation.py) |
| [Viewer · display anatomy and linked slices](../desktop/src/viewer/docs/01-anatomical-workspace-display.md#anatomical-workspace-display) | [Volume renderer](../desktop/src/viewer/VolumeRenderer.ts) | [Anatomy workspace rendering](../desktop/src/viewer/anatomyWorkspace.test.mjs) |
| [Anatomy · inspect saved brain proposals](brain_extraction.md) | [Structural evidence](../src/resectionlab/structural_evidence.py) | [Review and model provenance](../tests/test_structural_evidence_adversarial.py) and [bundle integrity](../tests/test_structural_evidence_io.py) |
| [Plan · native route preflight and history](native-simulation.md#local-api) | [Native refinement](../src/resectionlab/native_refinement.py) and [Refine panel](../desktop/src/RefinementPanel.tsx) | [Source geometry](../tests/test_native_refinement.py) and [sealed event checks](../tests/test_native_functional_evaluation.py) |
| [Plan · compare approaches](interactive-patient-planning.md#reproduce) | [Approach generation](../src/resectionlab/surgical_interactive_planning.py) and [renderer data binding](../desktop/src/interactive-planning-data.ts) | [Engine planning](../tests/test_surgical_interactive_planning.py) and [desktop plan selection](../desktop/tests/interactive-planning.test.mjs) |
| [Rehearse · inspect recorded actions](surgical-toolbox-api.md#state-observation-and-replay) | [Surgical engine](../src/resectionlab/surgical_engine.py) and [frame replay](../src/resectionlab/surgical_frame_replay.py) | [Replayed frames and state boundaries](../tests/test_surgical_frame_replay.py) |
| [Sandbox · intact head, opening planned](desktop-workflow.md#opening-by-rule-and-an-exposed-field-on-other-cases-december-12) | [Build the start](../scripts/rehearse_host_glioma.py) (`intact-start`), [host layers](../src/resectionlab/surgical_host_rehearsal.py), [native materials](../src/resectionlab/physics_world.py), [drawn walls](../src/resectionlab/surgical_source_surfaces.py) | [Layer roles and missing inputs](../tests/test_surgical_host_rehearsal.py), [resume and opening](../tests/test_sandbox_intact_start.py) (requires the local intact start) |
| Intact start with declared cortical veins, position and corrected surfaces ([Intact start](desktop-workflow.md#opening-by-rule-and-an-exposed-field-on-other-cases-december-12)) | [Vein estimate](../src/resectionlab/surgical_vein_estimate.py), [brain surface and dura](../src/resectionlab/surgical_brain_surface.py), [scalp layers](../src/resectionlab/surgical_scalp_layers.py), [host builder](../src/resectionlab/surgical_host_rehearsal.py), [drawn walls](../src/resectionlab/surgical_source_surfaces.py) | [Vein estimate](../tests/test_vein_estimate.py), [brain surface and dura](../tests/test_brain_surface.py), [scalp layers](../tests/test_scalp_layers.py), [drawn sheets](../tests/test_surgical_source_surfaces.py) |
| [Rehearse · prepared exposure](desktop-workflow.md#opening-by-rule-and-an-exposed-field-on-other-cases-december-12) | [Opening selection](../scripts/plan_opening_by_rule.py), [exposure validation](../src/resectionlab/surgical_operative_exposure.py), and [recording the prepared start](../scripts/rehearse_host_glioma.py) | [Prepared state and accounting](../tests/test_prepared_exposure.py) and [opening rule](../tests/test_plan_opening_by_rule.py) |
| [Sandbox · free operation on an intact head or prepared field](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) | [Controls](../desktop/src/SandboxControls.tsx), [rules](../desktop/src/sandbox.ts), [what each tool touches](../desktop/src/sandbox-touch.ts), [episode lifecycle](../desktop/src/use-surgical.ts), [pause and resume](../src/resectionlab/surgical_live_loop.py), [reset to the retained start](../src/resectionlab/surgical_bridge.py) | [Pause, resume and reset](../tests/test_surgical_episode_pause_reset.py), [per-instrument live matrix](../tests/test_surgical_episode_tool_matrix.py), [native tray outcomes](../tests/test_physics_episode.py) (`-s -k native_tray`), [Sandbox rules](../desktop/tests/sandbox.test.mjs) and the hidden check `verify-live-practice.cjs --sandbox` (needs a prepared start package). See [mixed-tool runs and rolling 10 s windows](rehearsal-performance/25-sandbox-contact-and-cut-texture-performance-s14.md#sandbox-contact-and-cut-texture-performance-s14-december-19) |
| [Sandbox · prepared field declared on an intact start](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) | [Declaration and what it may take](../src/resectionlab/surgical_start_edits.py), [start script](../scripts/rehearse_host_glioma.py) `intact-start --start-edits`, [card and cover](../desktop/src/sandbox.ts) | [Refusals, digest equality, Reset](../tests/test_surgical_start_edits.py), [words and World switch](../desktop/tests/sandbox.test.mjs) |
| [Sandbox · tissue drawn and touched](rehearsal-performance/36-surface-agreement.md) | [One-command G19 check](../scripts/sandbox_surface_agreement.py), [hidden probe](../desktop/electron/live-surface-agreement.cjs), [retained cells and solid witnesses](../src/resectionlab/surface_agreement.py) | [Ray and scoring tests](../tests/test_surface_agreement.py), [camera census](../desktop/electron/live-surface-agreement.test.cjs), [native sweep](../tests/test_physics_way_query.py), [returned cavities and flaps](../desktop/src/viewer/retainedHead.test.mjs), [rim geometry and flap support](../desktop/src/viewer/retainedSurface.test.mjs), [visual review](../desktop/src/viewer/docs/07-source-quality-and-validation.md#prepared-surface-review), [contact stream](../tests/test_contact_witness.py) and [marker visibility](../desktop/tests/sandbox-contact-visibility.test.mjs). Full comparison needs prepared packages and their local surfaces. |
| [Sandbox · compare reach](desktop-workflow.md#compare-reach-at-the-prepared-start) | [Rigid sweep](../src/resectionlab/reach_geometry.py), [outline and vessel variants](../src/resectionlab/reach_outline.py), [receipt](../src/resectionlab/sandbox_reach.py), [panel](../desktop/src/SandboxReach.tsx), [linked 3D view](../desktop/src/viewer/ReachOutline.tsx) | [Commands and PTNT_9458](rehearsal-performance/37-prepared-reach.md), [CLI](../scripts/sandbox_reach_map.py), [geometry and sidecar tests](../tests/test_sandbox_reach.py), [viewer tests](../desktop/tests/sandbox-reach.test.mjs), [physical check](../scripts/sandbox_reach_check.py), [stop criteria](../desktop/electron/live-reach-map.test.cjs) |
| [Sandbox · unassisted and assisted display](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) | [Mode and naming rules](../desktop/src/field-display.ts), [colour from the scan](../desktop/src/viewer/scanTissue.ts) | [Settings, words and panel](../desktop/tests/field-display.test.mjs), [hidden GPU comparison](../desktop/tests/unassisted-pixels.cjs), [no lesion label on the page](../desktop/src/viewer/unassistedLesion.test.mjs), [same field with two lesion masks, in the real window](../scripts/unassisted_label_check.py) and [its rules](../tests/test_unassisted_label_check.py) |
| [Sandbox · navigation pointer and the scan panes](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) | [Reading and what of it the page keeps](../desktop/src/pointer-reading.ts), [publisher](../src/resectionlab/physics_episode.py) (`_tip_readout`), [panes under steering hands](../desktop/src/viewer/paneHands.ts), [slice controls](../desktop/src/viewer/SliceScrubber.tsx), [measuring in a pane](../desktop/src/viewer/paneMeasure.ts) and its [ruler and line](../desktop/src/viewer/PaneRuler.tsx) | [Reading, slices, words](../desktop/tests/pointer-reading.test.mjs), [real window: no hold dropped](../desktop/tests/pane-hands.test.mjs), [lengths and framing](../desktop/src/viewer/paneMeasure.test.mjs), [real window: measuring](../desktop/tests/pane-measure.test.mjs), [touch without a key](../tests/test_physics_episode.py) (`-k navigation_pointer`) |
| [Sandbox · Let go and throw (L)](simulator-qualification/03-qualification-status-q1.md#released-instruments-and-coupled-impact-p3b) | [Dynamics](../src/resectionlab/physics/rigid.cpp), [operative meshes](../desktop/src/viewer/releasedInstruments.ts), [stream](episode-stream-contract.md#goal-kinds-and-the-order-of-input) | [Free bodies](../tests/test_physics_rigid.py), [loaded tissue](../tests/test_physics_gravity.py), [display](../desktop/src/viewer/releasedInstruments.test.mjs), [native trace](../scripts/native_tick_trace.py) `--native --release` |
| [Sandbox · Freed pieces of bone and tissue](../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md) | [Detachment](../src/resectionlab/physics/attach.cpp), [cells on the stream](episode-stream-contract.md), [drawn bodies](../desktop/src/viewer/freeBodies.ts) | [Rows and the hole](../tests/test_physics_gravity.py) `-k free_body`, [loose tissue among bone and pieces](../tests/test_physics_loose_material.py), [surface and pose](../desktop/src/viewer/freeBodies.test.mjs) |
| [Sandbox · instruments drawn out of the engine's solids](../desktop/src/viewer/docs/04-material-band-under-pia-clipped-v3-the-lamp-shad.md#sandbox-microscope-and-material-landmarks) | [Forms](../desktop/src/viewer/instrumentForms.ts), [meshes and their state](../desktop/src/viewer/operativeInstrument.ts), [jaw opening and drive in POSE](episode-stream-contract.md) | [Agreement with every profile and the flat router](../desktop/src/viewer/instrumentForms.test.mjs), [thin blade through roll, jaws, lamp and heads](../desktop/src/viewer/operativeInstrument.test.mjs), [stream fields](../tests/test_surgical_state_stream.py) |
| [Sandbox · Bring to the working point (F and tray changes)](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) | [Assisted starts](../desktop/src/sandbox-line.ts), [Bring](../desktop/src/sandbox.ts), [Bridge](../src/resectionlab/desktop_bridge.py), [candidate search](../src/resectionlab/physics_sites.py), [column index](../src/resectionlab/physics/site_index.cpp), [clearance](../src/resectionlab/physics_clearance.py) | [Opening targets](../desktop/tests/sandbox-line.test.mjs), [Stand-off and feedback](../desktop/tests/sandbox-standoff.test.mjs), [Candidate parity](../tests/test_physics_sites.py), [live clearance](../tests/test_physics_clearance.py), [any surface](../tests/test_physics_surface_bring.py), `tests/test_physics_episode.py -k working_site`, `verify-live-practice.cjs --sandbox --usability` |
| [Rehearse · run live practice](rehearsal-performance/02-real-head-field-tick-on.md#live-practice-on-a-late-real-head-state-november-30) | [Simulation loop](../src/resectionlab/surgical_live_loop.py) | [Generated-case loop](../tests/test_surgical_live_loop.py) and [hidden Electron verifier](../desktop/electron/verify-live-practice.cjs) |
| [Live tick · stage profile and live transaction](rehearsal-performance/05-occupancy-and-pial-edit-checks-during-a-register.md#live-tick-stage-profile-and-the-live-transaction-december-10) | [Profile driver](../scripts/live_tick_profile.py), [live loop](../src/resectionlab/surgical_live_loop.py), [`LiveTransaction`](../src/resectionlab/surgical_bridge.py) and [stage timers](../src/resectionlab/rehearsal_timing.py) | [Transaction against the reference](../tests/test_surgical_live_transaction.py) and [profile driver](../tests/test_live_tick_profile.py) |
| [Sandbox and Rehearse · exact tick, placement and action optimizations](rehearsal-performance/15-native-real-time-defects-s4.md#exact-native-tick-optimizations) | [Soft solve](../src/resectionlab/physics/soft_solver.cpp), [grid](../src/resectionlab/physics/grid.cpp), [reference switches](../src/resectionlab/reference_paths.py) | [Independent components and worker order](../tests/test_physics_soft.py), [cell queries and restore](../tests/test_physics_grid.py). The focused comparisons use synthetic scenes. |
| [Sandbox · native replay budget](rehearsal-performance/15-native-real-time-defects-s4.md#native-replay-budget-december-20) | [Capture with optional `--pace` or `--audit-states`](../scripts/native_tick_trace.py), [stage shares, throughput and paced windows](../scripts/native_replay_budget.py), [paired contact and solver comparison](rehearsal-performance/15-native-real-time-defects-s4.md#contact-and-multigrid-replay-checks) | [Synthetic receipts, reaction audits and stalls](../tests/test_native_replay_budget.py). Full comparisons need the corresponding local recordings. |
| [Sandbox · scoring a recorded session](rehearsal-performance/34-accessibility-demonstrated-physically-x2.md#scoring-a-recorded-session) | [Trace, scores, material table, comparison and stress tests](../scripts/score_sandbox_session.py) on the replay of [the tick trace](../scripts/native_tick_trace.py) | [Known views, holes, distances, sample classes, verdicts and one tiny recording](../tests/test_score_sandbox_session.py) |
| [Sandbox · post-take material ledger](desktop-workflow.md#score-material-after-a-native-take) | [Native replay, material states and independent recount](../scripts/sandbox_material_ledger.py) | [Vessel tie lists, held and released bodies, crumbs, shared cells, local geometry and a broken source identity](../tests/test_sandbox_material_ledger.py). A real score requires a native recording and its matching library. |
| [Sandbox · development extraction attempt](rehearsal-performance/24-sandbox-mixed-tool-performance-s12.md) | [Hidden operator](../desktop/electron/live-sandbox-session.cjs) | Prepared CUSA start, `--session --steps x --extract-pixel X,Y --extraction-take --recover` |
| [Sandbox · hidden native sessions](rehearsal-performance/15-native-real-time-defects-s4.md#hidden-native-session-budget-december-20) | [Sliding active windows and linked clocks](../scripts/native_session_budget.py), [First removal credit](../desktop/src/viewer/docs/07-source-quality-and-validation.md#first-removal-credit) | [Coverage and clock tests](../tests/test_native_session_budget.py), [raw window and footprint tests](../desktop/electron/live-render-metrics.test.cjs), [footprint samples](../desktop/electron/session-footprint.test.cjs) |
| [Sandbox · review a recorded take](#sandbox-film-evidence) | [Film verification, sheets and event timeline](../scripts/sandbox_take_film.py) | [Synthetic films and clock joins](../tests/test_sandbox_take_film.py) (`ffmpeg`, `ffprobe`) |
| [Sandbox · wall rebuild and facing vertices](../desktop/src/viewer/docs/05-one-outstanding-build-under-continuous-cuts.md#rebuilding-the-native-cavity-wall) | [Native wall](../src/resectionlab/physics/wall.cpp), [head wall search](../desktop/src/viewer/cutGap.ts) | [Wire bytes and Reset](../tests/test_physics_grid.py) (`-k native_wall_wire`) and [facing vertices](../desktop/src/viewer/cutGap.test.mjs). Both use synthetic data. |
| [Sandbox · independent poses](episode-stream-contract.md#ordered-native-tick-units-a6) | [Runner](../src/resectionlab/physics/runner.cpp), [publication](../src/resectionlab/physics_episode.py), [reader](../desktop/src/surgical-episode-run.ts) | [Pose order and overflow](../tests/test_physics_episode.py), [sidecar](../tests/test_surgical_episode_bridge.py) and [renderer](../desktop/tests/surgical-episode.test.mjs). Enable with `RESECTIONLAB_SANDBOX_POSE_LANE=1`. |
| [Sandbox · physical membrane section](rehearsal-performance/29-opening-the-skull-from-the-intact-head-b1.md#physical-section-of-a-membrane) | [Fit](../src/resectionlab/physics/section.cpp), [element](../src/resectionlab/physics/soft_section.hpp), [cut front](../src/resectionlab/physics/grid_front.cpp) | [Section and material lookups](../tests/test_physics_section.py) |
| [Sandbox · stationary and swept aperture](episode-stream-contract.md#stationary-jaw-commands) | [Move control](../src/resectionlab/physics/hands.cpp), [contact](../src/resectionlab/physics/contact.cpp) | [Slit, closure, reversal, no jaws and restore](../tests/test_physics_jaw_move.py) |
| [Sandbox · native navigation pointer](episode-stream-contract.md#native-navigation-pointer) | [Ball and shaft](../src/resectionlab/surgical_tool_profiles.py), [scene selection](../src/resectionlab/physics_world.py) | [Contact and tip reading](../tests/test_physics_episode.py), [drawn pole](../desktop/src/viewer/surgicalRenderer.test.mjs) |
| [Sandbox · tracking under load](episode-stream-contract.md#hand-tracking-under-load) | [Scene](../src/resectionlab/physics_world.py), [grip](../src/resectionlab/physics/grasp.cpp) | [Load, grip, suction, roll and tracked retreat](../tests/test_physics_hand_hold.py) |
| [Sandbox · halting a tracked pose](episode-stream-contract.md#halting-a-tracked-pose) | [Mapping](../desktop/src/hand-stream.ts), [goal lifetime](../src/resectionlab/physics/hands.cpp) | [Silence and repetition](../tests/test_physics_pose_sample.py) |
| [Hand steering](episode-stream-contract.md#two-local-hand-sources) | [Pen response](../tracker/resectionlab_tracker/pen_bench.py), [static jitter](../tracker/resectionlab_tracker/still.py), [acquisition spacing](../desktop/src/hand-stream.ts), [command limits](../src/resectionlab/physics/hands.cpp), [live expiry](../src/resectionlab/physics/runner.cpp) | [Native samples](../tests/test_physics_pose_sample.py), [reference checks](../tests/test_physics_reference.py), [device](../desktop/tests/sandbox-device.test.mjs), [measure the endpoint](../desktop/electron/verify-hands.cjs) with `--steering-2`, [compare command records](../desktop/scripts/summarize-hand-stream.mjs) |
| [One pen and a selected surface](desktop-workflow.md#pick-a-place-on-the-head) | [Setup](../desktop/src/HandsSetup.tsx), [tip checks](../tracker/resectionlab_tracker/pen_calibration.py), [selection](../desktop/src/sandbox-probe.ts) | [Tracker](../tracker/tests/test_calibrate.py), [saved-fit fixture](../tracker/tests/saved_pen_fixture.py), [hidden placements](../desktop/electron/hands-sites.cjs), [commands](agent-index.md#build-and-test) |
| [Sandbox profiles](desktop-workflow.md#sandbox-profiles) | [Launch](../desktop/electron/simulation-profile.cjs), [resolution and replay](../src/resectionlab/simulation_profile.py), [override display](../desktop/src/SimulationProfileDetails.tsx) | [Native declarations, cache and portable replay](../tests/test_simulation_profile.py), [desktop defaults and overrides](../desktop/electron/simulation-profile.test.cjs) |
| [Hands · work plane, pickup, scalpel motion and set-down](desktop-workflow.md#pick-up-and-set-down-instruments) | [Plane controls](../desktop/src/HandsPlane.tsx), [how to adjust](desktop-workflow.md#adjust-the-work-plane), [pen controls](../desktop/src/HandsOperating.tsx), [registration](../desktop/src/hands-position.ts), [hand outlines](../desktop/src/viewer/handSkeleton.ts), [ownership](../desktop/src/hands-operation.ts), [native placement](../desktop/src/hands-placement.ts), [3D tray](../desktop/src/viewer/handsTray.ts), [bare grip](../desktop/src/hands-grip.ts) | [Plane geometry](../desktop/tests/hands-plane.test.mjs), [controls and input](../desktop/tests/hands-operation.test.mjs), [gesture](../desktop/tests/hands-grip.test.mjs), [native placement](../tests/test_hands_placement.py), [scalpel cuts](../tests/test_hands_scalpel.py), [stationary board](../desktop/src/viewer/handOverlay.test.mjs), [hand drawing](../desktop/src/viewer/handSkeleton.test.mjs), [hidden pen exercise](../desktop/electron/verify-hands.cjs) with `--freehand-cut` and [material check](agent-index.md#build-and-test), [3D geometry](../desktop/src/viewer/handsTray.test.mjs) |
| [Hands · offline input accounting](../tracker/README.md#check-recorded-input-accounting-offline) | [Response meter](../desktop/src/surgical-episode.ts), [pose capture](../desktop/electron/live-session-page.cjs) | [Synthetic evidence](../desktop/tests/surgical-episode.test.mjs), [archived streams](../desktop/tests/hand-accounting-replay.test.mjs), [capture checks](../desktop/electron/live-episode-session.test.cjs) |
| [Hands session and scores](../tracker/README.md#sustained-session-and-scores) | [Frame meter](../desktop/electron/measure-hands.cjs), [engine scores](../scripts/hands_session_scores.py), [budget](../tracker/resectionlab_tracker/budget.py) | [Frame counts](../desktop/electron/measure-hands.test.cjs), [native scoring](../tests/test_hands_session_scores.py), [budget checks](../tracker/tests/test_budget.py) |
| [Pen session at the desk](pen-session.md) | [Launcher and scorer](../scripts/pen_session.py), [camera recording](../tracker/resectionlab_tracker/frames.py), [screen delay](../tracker/resectionlab_tracker/delay.py), [its page](../desktop/electron/marker-delay.cjs) | [Scores](../tests/test_pen_session.py), [same pen from the recorded pictures](../tracker/tests/test_frames.py), [known delays](../tracker/tests/test_delay.py) |
| [Pen tracking](rehearsal-performance/35-realtime-rehearsal.md#pen-response) | [Wrist ownership](../tracker/resectionlab_tracker/hands.py), [pose delivery](../tracker/resectionlab_tracker/vision.py) | [Detection loss](../tracker/tests/test_pen_tie.py), [filter response](../tracker/tests/test_pen_bench.py) |
| [Hands · disengagement and displayed state](rehearsal-performance/35-realtime-rehearsal.md#disengagement-under-debt) | [Native mailbox](../src/resectionlab/physics/runner.cpp), [admission](../src/resectionlab/physics_episode.py), [feedback](../desktop/src/hands-feedback.ts) | [Controlled debt](../scripts/realtime_disengagement.py), [fixtures](../tests/test_realtime_disengagement.py), [drawn poses](../desktop/tests/hands-feedback.test.mjs) |
| [Scalp stroke checks](rehearsal-performance/35-realtime-rehearsal.md#scalp-stroke-checks) | [Ten strokes](../desktop/electron/hands-incisions.cjs), [clocks and grid measurements](../scripts/realtime_strokes.py) | [Pattern](../desktop/electron/hands-incisions.test.cjs), [connectivity](../tests/test_realtime_strokes.py) |
| [H1 and P1](rehearsal-performance/35-realtime-rehearsal.md) | [Hidden workloads](../scripts/realtime_workloads.py), [pen sequence](../desktop/electron/hands-workload.cjs), [two clocks and cost table](../scripts/realtime_report.py), [requested tools](../scripts/realtime_arrivals.py), [responses by clock state](../scripts/realtime_clock.py), [P1 in a visible window, started by a person](../scripts/shown_rehearsal.py), [two display paths on the same work](../scripts/realtime_compare.py) | [Meter](../desktop/electron/measure-hands.test.cjs), [stage sums](../tests/test_realtime_workloads.py), [answers and arrivals](../tests/test_realtime_arrivals.py), [comparison](../tests/test_realtime_compare.py), [visible run's report](../tests/test_shown_rehearsal.py). Full runs need the private intact or prepared start. |
| [Display latency](episode-stream-contract.md#checking-the-drawn-pair) | [Frame receipts](../desktop/electron/live-session-page.cjs), [pose and surface check](../scripts/realtime_display.py), [depth](../desktop/src/SandboxDepth.tsx) | [Wall and fence timing](../tests/test_realtime_display.py), [drawn hands](../desktop/tests/sandbox-drawn.test.mjs) |
| [Hands in Sandbox](desktop-workflow.md#hands-in-sandbox) | [External tracker](../tracker/README.md), [pen sampling](../tracker/resectionlab_tracker/adapter.py), [blade solver selection](../desktop/electron/sidecar.cjs), [checkerboard pivot calibration](../tracker/resectionlab_tracker/pen_calibration.py), [camera preview](../desktop/src/CalibrationPreview.tsx), [frame annotation](../tracker/resectionlab_tracker/preview.py), [stereo](../tracker/resectionlab_tracker/stereo.py), [survey and drift](../tracker/resectionlab_tracker/measurements.py), [status](../desktop/electron/hands-telemetry.cjs), [panel](../desktop/src/HandsPanel.tsx), [clutch](../desktop/src/hands-camera.ts), [pinch](../tracker/resectionlab_tracker/pinch.py), [overlay](../desktop/src/viewer/handOverlay.ts) | [Tracker tests](../tracker/tests/), [capture spacing](../tracker/tests/test_adapter.py), [solver launch](../desktop/electron/sidecar-lifecycle.test.cjs), [pen calibration](../tracker/tests/test_calibrate.py), [folded paper cubes](../tracker/tests/test_pens.py), [camera preview](../tracker/tests/test_preview.py), [stereo geometry](../tracker/tests/test_stereo.py), [survey](../tracker/tests/test_measurements.py), [pedals](../desktop/tests/hands-input.test.mjs), [panel](../desktop/tests/hands-panel.test.mjs), [overlay](../desktop/src/viewer/handOverlay.test.mjs), [socket](../desktop/electron/hands-telemetry.test.cjs), [hidden layout](../desktop/electron/verify-hands.cjs) with a Sandbox start and `--hands --layout-only` |
| [Sandbox · two local sources](episode-stream-contract.md#two-local-hand-sources) | [Local sockets](../desktop/electron/sandbox-hand-sources.cjs), [desk frame](../desktop/src/desk-mapping.mjs), [player and receipt bridge](../desktop/electron/sandbox-hand-stream.cjs) | [Connection and transfer tests](../desktop/electron/sandbox-hand-sources.test.cjs), [50 Hz socket to drawn tip](../desktop/electron/verify-hands.cjs) with a prepared start |
| [Sandbox · device input](episode-stream-contract.md#hand-samples-in-operate) and [direct mapping](episode-stream-contract.md#direct-hand-samples) | [Mapping](../desktop/src/hand-stream.ts), [input](../desktop/src/LiveManipulation.tsx) | [Independent sources, reversals and aperture after takeover](../desktop/tests/sandbox-device.test.mjs), [interrupting a drag](../desktop/tests/sandbox-two-hands.test.mjs) |
| [Sandbox · two-hand trials](episode-stream-contract.md#hidden-hand-trials) | [Player](../desktop/electron/sandbox-hand-stream.cjs), [generator](../desktop/electron/hand-trials.cjs), [report](../desktop/scripts/summarize-hand-stream.mjs) | [Lease, cancellation, clocks and calibration](../desktop/electron/sandbox-hand-stream.test.cjs) |
| Sandbox · hook and suture load | [Drawn line and force](../desktop/src/viewer/stays.ts), [hand cards](../desktop/src/SandboxControls.tsx) | [Tip match](../desktop/src/viewer/stays.test.mjs), [displayed frame](../desktop/tests/sandbox-drawn.test.mjs), [release feedback](../tests/test_physics_episode.py) |
| [Sandbox · live operator](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) | [Bridge and the list of what it shows](../desktop/electron/sandbox-operator.cjs), [operator's client](../desktop/scripts/sandbox-operator-client.mjs) | [Timelines, refusals, delayed injury warnings, visible jaw ends, bounded moves and the spool loop](../desktop/electron/sandbox-operator.test.cjs), [every card sentence against the rule that ends a command](../desktop/tests/sandbox-operator-words.test.mjs); in the app `verify-live-practice.cjs START OUT --sandbox --session --steps p --operator DIR` |
| [Sandbox · skull opening on the intact head (B1)](simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026) | [Opening guide](rehearsal-performance/29-opening-the-skull-from-the-intact-head-b1.md), [Opening driver, ordinary controls only](../desktop/electron/sandbox-opening.cjs) (`verify-live-practice.cjs START OUT --sandbox --session --steps o --opening SPEC.json`), [session harness](../desktop/electron/live-episode-session.cjs), [rotary law](../src/resectionlab/physics/rotary.cpp), [bridges](../src/resectionlab/physics/bridge.cpp), [elastic stays](../src/resectionlab/physics/stay.cpp), [heat and liquid cooling](../src/resectionlab/physics/thermal.hpp) | [Interface peel and bond refresh](../tests/test_physics_gravity.py) (`-k peel`), [elastic stays](../tests/test_physics_grasp.py) (`-k "stay or strip"`) and [their drawing](../desktop/src/viewer/stays.test.mjs), [Anatomy search](../tests/test_physics_soft.py) (`-k anatomy_nearest_centres`), [blade and closing-edge search](../tests/test_physics_cutting.py) (`-k "draw_on_deformed_sheet or closing_edge"`), [Bone checks: D3, D3T, bridge search, lever fracture, impact, cooling, breakthrough speed, power-off unloading, powered guard contact, rotary contact before puncture, guarded through-cut, edge leverage, inclined flap pickup, continuous retry and cup release clearance](../tests/test_physics_bone.py), [Kerrison bite and retained ledge](../tests/test_physics_bone_punch.py), [mixed bone rows](../desktop/electron/live-episode-session.test.cjs) |
| [Sandbox · working end and overload](episode-stream-contract.md#4-per-hand-outcomes-in-pose) | [Contact readings](../src/resectionlab/physics/runner.cpp), [hand card](../desktop/src/sandbox-touch.ts) | [Contact and framing](../tests/test_margin_readings.py), [both hands](../desktop/tests/margin-readings.test.mjs), [hidden drill angle](../desktop/tests/burr-contact-session.test.mjs)  [Burr depth](../desktop/src/bore-depth.ts) and [tests](../desktop/tests/bore-depth.test.mjs). |
| Sandbox · supported cuts and fresh lips | [Blade revision 3](rehearsal-performance/29-opening-the-skull-from-the-intact-head-b1.md), [edge law](../src/resectionlab/physics/cutting.cpp), [scene declarations](../src/resectionlab/physics_world.py), [reflected surfaces](../desktop/src/viewer/scalpBed.ts) | [Strip separation, indentation, load controls and peel](../tests/test_physics_cutting.py) (`-k "blade_3 or fresh_cut or indentation"`), [depth on exposed sheets and cut edges](../desktop/src/viewer/scalpBed.test.mjs) |
| [Native · compact thermal diffusion](rehearsal-performance/15-native-real-time-defects-s4.md#compact-thermal-diffusion-december-20) | [Ordered heat scatter](../src/resectionlab/physics/thermal_box.cpp) | [Exact diffusion, edits and restore](../tests/test_physics_thermal_box.py) |
| [Sandbox · repeated work](rehearsal-performance/15-native-real-time-defects-s4.md#reducing-repeated-sandbox-work-december-20) | [Soft publication](../src/resectionlab/physics/soft_publish.hpp), [anatomy contact](../src/resectionlab/physics/soft_anatomy.hpp), [cut geometry](../src/resectionlab/physics/soft_queries.hpp), [coagulation](../src/resectionlab/physics_episode.py), [attachment](../src/resectionlab/physics/attach.cpp), [stiff cover](../src/resectionlab/physics/contact.cpp) | [Publication and anatomy contacts](../tests/test_physics_soft.py), [oblique cuts](../tests/test_physics_cutting.py), [wire bytes](../tests/test_physics_episode.py), [floods](../tests/test_physics_gravity.py), [contact](../tests/test_physics_contact.py) |
| [Viewer · wet floor bounds, texture reuse and disposal](../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#native-wet-floor-bounds-and-texture-ownership) | [Field optics](../desktop/src/viewer/surgicalFieldOptics.ts), [source scene](../desktop/src/viewer/operativeSourceScene.ts), [reference flags](../desktop/src/viewer/referencePaths.ts) and [preload exposure](../desktop/electron/preload.cjs) | [Ray parity](../desktop/src/viewer/nativeRim.test.mjs), [wet bounds](../desktop/src/viewer/wetFloorBounds.test.mjs), [texture reuse](../desktop/src/viewer/liquidAdmission.test.mjs), [resource disposal](../desktop/src/viewer/incrementalAdmission.test.mjs) and [preload allowlist](../desktop/electron/preload-surgical-receipt.test.cjs) (`RESECTIONLAB_REFERENCE_PATHS` with `wet-floor-bounds`, `native-wet-texture` and `native-probe-full-wall-pose`, build with `pnpm --dir desktop build`) |
| [Viewer · thin cut bone](../desktop/src/viewer/docs/02-source-resolution-surfaces.md) | [Local sample grid](../desktop/src/viewer/nativeHeadBand.ts), [cut finish](../desktop/src/viewer/thinBone.ts) | [Masks](../desktop/src/viewer/headCutExposure.test.mjs), [material](../desktop/src/viewer/boneBedFinish.test.mjs), [hidden GPU wedge](../desktop/electron/verify-thin-bone.cjs) |
| [Episode · frozen complete ticks](rehearsal-performance/05-occupancy-and-pial-edit-checks-during-a-register.md#frozen-complete-episode-ticks) | [`live_tick_profile.py --scenario`](../scripts/live_tick_profile.py) and [episode loop](../src/resectionlab/surgical_episode_loop.py) | [Commit comparison and stage attribution](../tests/test_live_tick_profile.py) |
| [Episode · publication preparation and reader backpressure](rehearsal-performance/05-occupancy-and-pial-edit-checks-during-a-register.md#episode-publication-preparation-and-reader-backpressure-december-12) | [Publisher](../src/resectionlab/surgical_live_loop.py), [pial projection](../src/resectionlab/surgical_pial_boundary.py) and [wall changes](../src/resectionlab/surgical_material_boundary.py) | [Episode frames and delayed acknowledgement](../tests/test_surgical_episode_bridge.py), [owned-field bridge replies](../tests/test_surgical_view_dependencies.py) |
| [Live tick · native coverage and tick shares on the late real head](rehearsal-performance/07-persistent-episodes-in-rehearse.md#carving-stationary-and-idle-ticks-on-late-ctrl_1277-native-coverage-and-an-exact-container-lookup-december-11) | [`NativeCoverage` in the profile driver](../scripts/live_tick_profile.py) and [`source_cells`](../src/resectionlab/surgical_fluid_container.py) | [Profile driver](../tests/test_live_tick_profile.py) and [container lookup against the scan](../tests/test_surgical_fluid_container_speed.py) |
| [Slivers between cuts](simulator-qualification/05-slivers-between-cuts.md) (`RESECTIONLAB_NATIVE_STRANDS=1`, off) | [Fine smoother, `struct Strand`](../src/resectionlab/physics/soft_solver.cpp) | `.venv/bin/python -m pytest tests/test_physics_soft.py -q -k strand`, then `--ten-cuts` or `--twenty-cuts` ([scalp strokes](rehearsal-performance/35-realtime-rehearsal.md#scalp-stroke-checks)) |
| [Layer under the whole field](simulator-qualification/06-whole-field-layer.md) (`RESECTIONLAB_NATIVE_FIELD=1`, off) | [`soft_field.hpp`](../src/resectionlab/physics/soft_field.hpp) | `.venv/bin/python -m pytest tests/test_physics_field.py -q -s` |
| [Cuts without a width](simulator-qualification/07-cuts-without-a-width.md), knives and scissors (`RESECTIONLAB_NATIVE_EDGE_SPLIT=2`, off) | [`cutting.cpp` section 1b](../src/resectionlab/physics/cutting.cpp), [links in `grid.cpp`](../src/resectionlab/physics/grid.cpp), [drawing](../desktop/src/viewer/splitCut.ts) | `.venv/bin/python -m pytest tests/test_physics_split.py -q`; `node --experimental-strip-types --test src/viewer/splitCut.test.mjs` in `desktop/` |
| [Elastic brain and instrument probes](simulator-qualification/04-s11-solver-qualification.md#elastic-ogden-brain-and-hand-probes), [loaded region growth](simulator-qualification/04-s11-solver-qualification.md#ogden-region-growth) | [Regional law](../src/resectionlab/physics_world.py), [coupons](../scripts/physics_brain_manipulation.py), [frozen cases](../scripts/physics_reference.py) | [Reference and solver checks](../tests/test_physics_reference.py) |
| [Tissue mechanics · persistence and force separation](surgical-physics-v2/01-opt-in-and-patient-identity.md#persistent-tissue-state-and-sub-cell-force-separation-hex8-revision-4-options) | [Hex8 revision 4](../src/resectionlab/surgical_tissue_mechanics_v4.py) | [Dormant store, re-entry and holds](../tests/test_surgical_tissue_persistence.py) [pieces, bridges and patch size](../tests/test_surgical_tissue_fracture.py) [fragments, debris, aspiration and tears](../tests/test_surgical_tissue_fragments.py) [two resident patches](../tests/test_surgical_tissue_multi_patch.py) and [what survives region A → B → A on the real prepared field](../tests/test_surgical_episode_persistence.py) |
| [Coupled mechanics · resident membrane, vessel and assembly blocks](surgical-physics-v2/03-one-material-boundary-and-one-transport-removal.md#resident-coupled-blocks-with-identical-results-december-10) | [Coupling seam](../src/resectionlab/surgical_mechanics_coupling.py), [membranes](../src/resectionlab/surgical_membranes.py) and [vessel rods](../src/resectionlab/surgical_embedded_vessels.py) | [State ids and matrices against each reference path](../tests/test_surgical_coupling_speed.py) |
| [Live publication · dirty-set view and typed field records](rehearsal-performance/05-occupancy-and-pial-edit-checks-during-a-register.md#dirty-set-view-building-and-typed-field-records-december-10) | [View delta](../src/resectionlab/surgical_view_delta.py), [state stream](../src/resectionlab/surgical_state_stream.py) and [renderer decoder](../desktop/src/surgical-state-stream.ts) | [Records against the full view](../tests/test_surgical_field_records.py), [stream frames](../tests/test_surgical_state_stream.py) and [decoder](../desktop/tests/surgical-state-stream.test.mjs) |
| [Desktop · integrated practice configuration and scenario harness](desktop-workflow.md#integrated-practice-configuration) | [Declarations](../desktop/src/practice-input.ts), [panel](../desktop/src/SurgicalPanel.tsx), [scenario driver](../desktop/electron/live-scenario.cjs) and [harness](../desktop/electron/verify-live-practice.cjs) | [Declarations](../desktop/tests/practice-input.test.mjs), [scenario](../desktop/electron/live-scenario.test.cjs) and [summary gates](../desktop/tests/summarize-live-practice.test.mjs) |
| [Resident replay and guarded checkpoints](cpp-acceleration.md#replay-compatibility-on-the-full-resection-branch) | [C++ admission](../src/resectionlab/surgical_native_engine.py) and [cranial guards](../src/resectionlab/surgical_cranial_guards.py) | [Replay formats](../tests/test_cpp_resident.py) and [unknown attachment evidence](../tests/test_surgical_bone_transport.py) |
| [Engine speed · replay scope](rehearsal-performance/07-persistent-episodes-in-rehearse.md#replay-scope-one-id-per-committed-state-metrics-on-request-one-scene-proof-per-action-december-11) | [`replaying()` and its three scopes](../src/resectionlab/surgical_engine.py) | [Ids, metrics and scene proof](../tests/test_surgical_step_zero.py) |
| [Field fluid · known-field boundary (law 5) and wall-loss revision 2](surgical-physics-v2/06-fluid-law-revision-5-revision-4-inside-the-bound.md#fluid-law-revision-5-revision-4-inside-the-boundaries-of-the-known-field) | [Fluid law](../src/resectionlab/surgical_fluid_hydrostatic.py), [lumen wall loss](../src/resectionlab/surgical_vessel_lumen.py) and [bleeding](../src/resectionlab/surgical_vessel_bleeding.py) | [Boundary outlets and finite pockets](../tests/test_surgical_fluid_boundary.py), [wall-loss revision 1](../tests/test_surgical_vessel_wall_loss.py), [revision 2 and safe upgrades](../tests/test_surgical_wall_loss_merge.py) and [operator sight through liquid](../tests/test_surgical_operator_liquid_sight.py) |
| [Tissue mechanics · shared vessel membership after brain shift](surgical-physics-v2/01-opt-in-and-patient-identity.md#shared-vessel-membership-after-brain-shift) | [Shifted occupancy](../src/resectionlab/surgical_brain_shift.py) and [Hex8 declaration](../src/resectionlab/surgical_tissue_mechanics_v4.py) | [Shared and new claims](../tests/test_surgical_brain_shift.py) and [declaration and cold reopen](../tests/test_surgical_tissue_mechanics_v4.py) |
| [Tissue mechanics · tube-wall indentation (`tubeContactRevision: 1`)](surgical-physics-v2/02-tube-wall-indentation-tubecontactrevision-1-hex8.md#tube-wall-indentation-tubecontactrevision-1-hex8-revision-4) | [Tube witnesses and admission](../src/resectionlab/surgical_passive_contact.py) on [Hex8 revision 4](../src/resectionlab/surgical_tissue_mechanics_v4.py) | [Tube contact](../tests/test_surgical_tube_contact.py) |
| [Stepping revision 3 · moving-hand contact on the motion clock, quanta, advances and rest](surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#stepping-revision-3-the-moving-hands-contact-on-the-motion-clock-everything-else-on-world-ticks) | [World clock](../src/resectionlab/surgical_world_clock.py) and the [engine's `quantum`, `quanta` and `advance`](../src/resectionlab/surgical_engine.py) | [Revision 3](../tests/test_surgical_stepping_revision_3.py), [world clock](../tests/test_surgical_world_clock.py) and the [bridge upgrade](../tests/test_surgical_live_practice.py) |
| [Proof-cache implementation epoch](rehearsal-performance.md#development-workflow-warm-opens-and-long-jobs) | [Proof cache](../src/resectionlab/surgical_proof_cache.py) | [What the epoch accepts and refuses](../tests/test_surgical_proof_epoch_pins.py), [proof authority](../tests/test_surgical_strategy_proof_authority.py), [cache identity](../tests/test_surgical_native_cache_identity.py) |
| [One heavy job at a time and the supervision lease](rehearsal-performance.md#development-workflow-warm-opens-and-long-jobs) | [Job runner](../scripts/dev_job.py) | [Lock, status and lease](../tests/test_dev_job.py) |
| [Episode stream contract · records, wall rows and the wall change journal](episode-stream-contract.md) | [Stream](../src/resectionlab/surgical_live_loop.py), [frames](../src/resectionlab/surgical_state_stream.py), [wall rows and journal](../src/resectionlab/surgical_material_boundary.py) | [Bridge and consumer equality](../tests/test_surgical_episode_bridge.py), [frames](../tests/test_surgical_state_stream.py), [incremental wall](../tests/test_surgical_label_boundary.py) |
| [Rehearse · the persistent episode in the desktop controls](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#the-episode-stream-completed-and-the-episode-in-the-desktop-controls-december-12) | [Episode run](../desktop/src/surgical-episode-run.ts), [stream logic](../desktop/src/surgical-episode.ts), [main-process ownership](../desktop/electron/surgical-episode-ipc.cjs), [hidden session harness](../desktop/electron/live-sandbox-session.cjs) | [Goals, fields and response meter](../desktop/tests/surgical-episode.test.mjs), [ownership and bounded delivery](../desktop/electron/surgical-episode-ipc.test.cjs), [drawn frames, projection and session gates](../desktop/electron/live-episode-session.test.cjs), [cross-stack decode](../desktop/tests/surgical-episode-crossstack.mjs) |
| [Frazier open tube: tissue stop and seated capture (`frazierContactRevision` 2)](surgical-physics-v2/03-one-material-boundary-and-one-transport-removal.md#frazier-open-tube-that-stops-at-tissue-and-grips-it-fraziercontactrevision-2-december-12) | [Contact](../src/resectionlab/surgical_frazier_contact.py), [capture](../src/resectionlab/surgical_suction_acquisition.py), [traction](../src/resectionlab/surgical_suction_traction.py), [tube law](../src/resectionlab/surgical_passive_contact.py) | [Stop, seating, channels, holds and replay](../tests/test_surgical_frazier_contact_revision_2.py) |
| [Persistent episode loop (stepping revision 3)](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#the-persistent-episode-loop-of-stepping-revision-3-december-11) | [Episode loop](../src/resectionlab/surgical_episode_loop.py) over the [engine's uncommitted ticks](../src/resectionlab/surgical_engine.py) | [Goals, recording, replay and idle bleed](../tests/test_surgical_episode_loop.py) |
| [Sandbox declaration set and declaration state](desktop-workflow.md#the-same-configuration-in-the-scripts-on-any-case) | [Rules](../scripts/integrated_rehearsal.py), [configuration](../desktop/src/integrated-configuration.json), [opening replay](../scripts/rehearse_host_glioma.py), [pia binding](../scripts/build_operative_source_surfaces.py) | [Declaration rules](../tests/test_integrated_rehearsal_rules.py), [source surfaces](../tests/test_surgical_source_surfaces.py) |
| [Opening by rule, registered patch site and stand-off on any case](desktop-workflow.md#opening-by-rule-and-an-exposed-field-on-other-cases-december-12) | [Opening planner](../scripts/plan_opening_by_rule.py), [operator path](../scripts/host_rehearsal_actions.py), [site rule](../src/resectionlab/surgical_patch_centre.py), [stand-off and probe](../scripts/rehearse_host_glioma.py) | [Kerf, flute sweep and seating](../tests/test_host_rehearsal_kerf.py), [opening on generated heads](../tests/test_plan_opening_by_rule.py), [patch centre](../tests/test_surgical_patch_centre.py) |
| [Host study from a head model and source layers](desktop-workflow.md#preparing-an-acquired-case-as-a-host-study) | [Converter](../src/resectionlab/host_conversion.py), [entry point](../scripts/build_host_from_head_model.py), [patch centre and static-lattice rule](../src/resectionlab/surgical_patch_centre.py) | [Conversion and provenance](../tests/test_host_conversion.py), [patch centre](../tests/test_surgical_patch_centre.py), [source surfaces from a sources file](../tests/test_surgical_source_surfaces.py) |
| [Viewer · cavity band of the material boundary, lamp shadow](../desktop/src/viewer/docs/04-material-band-under-pia-clipped-v3-the-lamp-shad.md#material-band-under-pia-clipped-v3-the-lamp-shadow-and-wall-normals-december-11) | [Band build](../desktop/src/viewer/materialBoundarySurface.ts), [worker](../desktop/src/viewer/materialBoundary.worker.ts), [shadow box](../desktop/src/viewer/operativeShadow.ts); [measurements](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#incremental-cavity-surface-and-the-state-stream-in-the-app-december-11) | [Band against the reference and the engine rule](../desktop/src/viewer/materialBoundarySurface.test.mjs), [shadow box](../desktop/src/viewer/operativeShadow.test.mjs) |
| [Viewer · cavity band kept between builds, wall posed in place](../desktop/src/viewer/docs/04-material-band-under-pia-clipped-v3-the-lamp-shad.md#response-gate-the-band-build-kept-local-december-11) | [Band builder](../desktop/src/viewer/materialBoundarySurface.ts), [display](../desktop/src/viewer/materialBoundaryDisplay.ts), [the same build in C++](../src/resectionlab/physics/wall.hpp) and its [reader](../desktop/src/viewer/nativeWallRecord.ts) | [In-place pose and fluid floor](../desktop/src/viewer/materialBoundaryDisplay.test.mjs), [C++ against the page](../tests/test_physics_grid.py) |
| [Episode loop through the bridge (headless)](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#the-episode-through-the-bridge-headless-december-11) | [Runner, publisher and reference consumer](../src/resectionlab/surgical_live_loop.py), [admission and commit](../src/resectionlab/surgical_bridge.py) | [Paced runner, cumulative records, save, failure](../tests/test_surgical_episode_bridge.py) |
| [Episode through the sidecar: message contract](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#the-episode-through-the-sidecar-message-contract-stable-pial-rows-and-measurements-december-11) | [Routing](../src/resectionlab/desktop_bridge.py), [runner, publisher, pial band](../src/resectionlab/surgical_live_loop.py) | [Sidecar protocol, final frame, stable rows, warm reopen](../tests/test_surgical_episode_bridge.py) |
| [Tissue mechanics · declaring over a static displaced lattice](surgical-physics-v2/02-tube-wall-indentation-tubecontactrevision-1-hex8.md#staticlatticerevision-1-declaring-over-a-displaced-but-static-legacy-lattice-december-11) | [Hex8 revision 4](../src/resectionlab/surgical_tissue_mechanics_v4.py) | [Static lattice carried, refusals, replay](../tests/test_surgical_static_lattice.py) |
| [Field fluid · open-space container](surgical-physics-v2/05-fluid-law-revision-2-hydrostatic-fill-and-spill.md#fluid-law-revision-4-the-open-space-of-the-material-field-as-container) | [Container capacities](../src/resectionlab/surgical_fluid_container.py) and [hydrostatic bodies](../src/resectionlab/surgical_fluid_hydrostatic.py) | [Capacity, ledger, aperture suction and replay](../tests/test_surgical_fluid_container.py), [visibility](../tests/test_surgical_fluid_sight.py), [injury path](../tests/test_surgical_fluid_injury.py), [pia-clipped container](../tests/test_surgical_fluid_pia.py), [bleeding complication](../tests/test_surgical_fluid_complication.py), [default path against the reference](../tests/test_surgical_fluid_container_speed.py) and [drawn volume](../desktop/src/viewer/liquidLevel.test.mjs) |
| [Instrument physics · flat CUSA tip](cusa-contact-model.md#flat-cusa-tip-and-pia-clipped-material-removal-field-revision-2) | [Tip contact law](../src/resectionlab/surgical_cusa_flat_tip.py) | [Contact, removal and replay compatibility](../tests/test_surgical_cusa_flat_tip.py) |
| [Instrument physics · contact on the drawn zero set (`pia-clipped-v3`)](cusa-contact-model.md#material-boundary-pia-clipped-v3-the-open-tube-against-the-drawn-zero-set) | [Drawn polytopes](../src/resectionlab/surgical_material_boundary.py), [tip law](../src/resectionlab/surgical_cusa_flat_tip.py) and [native kernels](../src/resectionlab/contact_native.cpp) | [Polytopes, kernels, removal and acquisition](../tests/test_surgical_material_v3.py) |
| [Instrument physics · label boundary of `pia-clipped-v3`](cusa-contact-model.md#label-boundary-of-pia-clipped-v3-labelboundary-law-label-net-v1) | [Surface nets of the labels](../src/resectionlab/surgical_label_boundary.py) and [label table and vacant rows](../src/resectionlab/surgical_material_boundary.py) | [Sulcus and vacancy coupons, native against Python, parked flaps](../tests/test_surgical_label_boundary.py) |
| [Native core · polytope builder of the material lattice](cpp-acceleration.md#native-polytope-builder-of-the-material-lattice-_material_cpp-december-10) | [Builder](../src/resectionlab/material_native.cpp), [mirror and selection](../src/resectionlab/surgical_material_native.py) and [build](../src/resectionlab/build_material_native.py) | [Bit equality and mirror invalidation](../tests/test_surgical_material_native.py), [split transport at shared faces, gaps and relocated geometry](../tests/test_material_split_transport.py) |
| [Native core · owned material field columns](cpp-acceleration.md#owned-material-field-columns-december-12) | [Native store](../src/resectionlab/material_native.cpp) and [NumPy fallback and ordered views](../src/resectionlab/surgical_material_native.py) | [Full reconstruction, pinned views and fork isolation](../tests/test_surgical_material_field_store.py) |
| [Coupled structures · piece-aware hosts and rod split](surgical-physics-v2/03-one-material-boundary-and-one-transport-removal.md#piece-aware-coupled-hosts-on-a-fracture-patch) | [Host view](../src/resectionlab/surgical_mechanics_coupling.py) and [rods](../src/resectionlab/surgical_embedded_vessels.py) | [Pieces, release and rod split](../tests/test_surgical_coupling_pieces.py) |
| [Instrument physics · open CUSA tube and Frazier acquisition material](cusa-contact-model.md#open-cusa-tube-cusatiprevision-3-and-frazier-acquisition-on-the-drawn-material) | [Tip law](../src/resectionlab/surgical_cusa_flat_tip.py), [CUSA apply](../src/resectionlab/surgical_cusa_v4.py), [acquisition](../src/resectionlab/surgical_suction_acquisition.py) and [drawn tube](../desktop/src/viewer/operativeInstrument.ts) | [Tip revision 3](../tests/test_surgical_cusa_tip_revision_3.py), [acquisition material](../tests/test_surgical_suction_material_acquisition.py) and [drawn metal](../desktop/src/viewer/operativeInstrument.test.mjs) |
| [Policies · operator observations](rl-observation-gap.md#operator-observation-and-hidden-truth-november-30) | [Operator environment](../src/resectionlab/surgical_operator_env.py) | [Observation isolation and hidden truth](../tests/test_surgical_operator_env.py) |
| [Electron ↔ Python sidecar](electron-packaging.md#reproduce-locally) | [Electron client](../desktop/electron/sidecar.cjs) and [Python bridge](../src/resectionlab/desktop_bridge.py) | [Lifecycle and policy refusals](../desktop/electron/sidecar-lifecycle.test.cjs), [what the page is told when the engine stops](../desktop/tests/engine-stop.test.mjs) and [bridge requests](../tests/test_desktop_bridge.py) |

After [local setup](#local-development), run a focused check from the repository
root. These examples exercise scan intake and desktop plan selection.

```sh
.venv/bin/python -m pytest tests/test_anatomy_intake.py -q
pnpm --dir desktop exec node --experimental-strip-types --test tests/interactive-planning.test.mjs
```

To run a desktop suite, use `pnpm --dir desktop` followed by `test:main`
(`desktop/electron/`), `test:renderer` (`desktop/tests/`) or `test:viewer`
(`desktop/src/viewer/`). See the [package scripts](../desktop/package.json).

For a real app check, follow the feature guide for the hidden verifier and its
inputs. To inspect a rendering change at a saved rehearsal step, use a
[frozen display state](../desktop/src/README.md#frozen-recorded-states-for-visual-development).
For engine performance changes, use the [recorded state-ID benchmark](agent-index.md#build-and-test).
Prepared cases are listed in the local `testcases/README.md` when present.
The [storage ledger](local-storage-ledger.md) identifies assets on the optional drive.

For another feature, search filenames by topic, or search file contents for an
exact symbol, action or UI label. Substitute your term in either example.

```sh
rg --files docs src desktop scripts tests | rg -i 'bipolar'
rg -l -F 'viewToken' src desktop/src desktop/electron desktop/tests tests scripts docs
```

## Sandbox film evidence

Use the original `session.mp4` from the hidden Sandbox harness. Keep its sibling
`live.json` and `session-trace.json` with any trace pages. For live-operator takes,
wait for the room's `spool/ended.json` and for the harness to finish writing the
movie and trace. Use a fresh evidence output directory.

```sh
.venv/bin/python scripts/sandbox_take_film.py verify "$TAKE/movie/session.mp4" \
  --json "$OUT/verify.json" --table "$OUT/VERIFY.md"
.venv/bin/python scripts/sandbox_take_film.py events "$TAKE" --room "$ROOM" --out "$OUT"
.venv/bin/python scripts/sandbox_take_film.py sheets "$TAKE/movie/session.mp4" "$OUT/sheets" \
  --events "$OUT/EVENTS.json" --every 2 --dense 20:23:0.1
.venv/bin/python -m pytest tests/test_sandbox_take_film.py -q
```

The verifier checks decoded presentation timestamps, gaps, adjacent full-frame
hashes and a separate near-duplicate threshold. The nominal container frame rate
is advisory. Any gap over 250 ms, decode errors and disagreement with recorded
wall time beyond the stated tolerance fail verification, wherever
in the film they are. When per-frame capture times place the app session in the film,
the report also states its interval and lists the gaps before, in and after it. An acceptance film needs the recorder's own time of each frame (`captureTimes.epochMs` in
`live.json`): without it `verify` fails, because a film made again at a steady rate shows
the gaps of its source only as repeated pictures, as a field at rest does. `--file-only`
checks an excerpt or an older film without it and never says PASS. When
per-frame capture epochs are unavailable, a wall duration comparison cannot establish
local 1× timing. Supply `--anchors` with an `anchors` array of measured `filmS` and `epochS`
pairs, or match a film HUD reading `appS` against the session trace. The first
capture request is a timing proxy in older takes. The simulated clock can stall
or reset, so the trace is used to label app time and wall time is used to check speed.
The end of a session waits for its film only so long: 10 s for the filming window, then 30 s, and a second more for every
20 MiB, for ffmpeg to close the file. Then ffmpeg is ended (TERM, KILL after 2 s), so that nothing writes to the drive after the session.
`recording.unfinished` in `live.json` is null, or says why the film lacks its end, how many frames and bytes it was given and how many
bytes are on the drive; the file is then `session.partial.mp4`.

Watch the original at 1×. Use the window and field sheets to inspect adjacent
frames at event times. The sheet index names the actual sampled seconds and lists
unsampled bins. The timeline preserves operator commands and their stated reasons,
and shows any app records that overlap their dispatch windows by wall time. Keep
the source records when interpreting that overlap.

## Local development

The initial tested dependency environment is Apple Silicon, macOS 26.6 and
Python 3.12. Use an isolated environment:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m pip install -e . --no-deps
.venv/bin/python -m pytest tests/test_real_observation_policy.py -q
```

The command above checks the installed historical policy refusals. See
[retired training entry points](artifact-reproducibility.md#retired-training-entry-points)
for the remaining inspection tests and the source of earlier implementations. Generated
development tests may verify software and simulator behavior, but do not establish
real-patient transfer or physical fidelity. Each new real-case slice needs its own
source-bound checks.

`requirements-lock.txt` pins the current numerical engine, research tools,
tests and build tools without Qt. It includes VTK 9.7.0 for native anatomy
surface preparation, matching the existing `anatomy` extra and installed runtime.
The Electron interface uses Three.js; the packaged numerical engine includes
the VTK geometry modules without Qt. Versions were
retained from the installed development
environment; a new clean-environment installation of this separated lock has not
been performed. See [dependency validation](dependency-lock-separation.md)
for the import checks and their limits. Mac packaging remains a separate
acceptance gate for each complete app snapshot.

For the current desktop interface, install Node and pnpm, then run:

```sh
cd desktop
pnpm install --frozen-lockfile
pnpm test
pnpm build
pnpm start
```

The development app uses the repository's isolated Python environment. The
packaged app bundles its own numerical engine. `pnpm dev` serves an explicitly
read-only browser preview when an ignored public-case export is available;
native open/save and scientific operations run in Electron.

## Public development cases

The [EDEN2020 segmented synthetic-cohort guide](eden2020-healthy-synthetic.md)
describes 15 healthy baselines and 120 organic-tumor projects, their segmentation
layers, preparation commands and verified desktop workflow. The prepared files
are optional assets on Shafrir's personal HDD; cloning this repository does not
provide them. They are DEVELOPMENT engineering rehearsals with estimated
anatomy, not clinically validated cases or admitted training data.

The creator-source BTC case can be acquired and prepared with:

```sh
.venv/bin/python scripts/acquire_btc_case.py
.venv/bin/python scripts/prepare_btc_case.py --annotation-threshold 0.5
```

This writes `outputs/cases/BTC-sub-PAT28.ressectionlab`. Its T1 includes the full
head, so hypothetical route generation remains blocked without reviewed
research support. A reviewed brain envelope alone does not certify cortical
access. The source annotation is fractional; 0.5 is a recorded
research threshold, not a clinical probability. Unknown-timed context is withheld.

For the limited UCSF structural mirror used in viewer/route development:

```sh
.venv/bin/python scripts/acquire_public_case.py --inspect-nifti
.venv/bin/python scripts/prepare_case.py
```

The resulting bundle is `outputs/cases/UCSF-PDGM-0004.ressectionlab`. Its source
equivalence remains unverified. See the acquisition guides in `docs/` for
pinned releases, licenses, checksums, coordinates and missing evidence.

## Evidence and interpretation

- Source imaging, supplied annotations, estimated anatomy, population priors and
  simulator-generated experience have separate provenance.
- Route accessibility is distinct from tissue removed in a legal simulated
  sequence. All geometry uses a declared physical frame and millimeters.
- Motor/language proximity and modeled structural encounters are research
  surrogates. Clinical neurological-deficit probabilities are unavailable.
- Missing diffusion, functional mapping, vessels or skull anatomy remain
  unassessed. Public MRI plus a plausible visualization does not establish
  surgical safety or clinical readiness.
- Learning records must distinguish observed patient experience from generated
  simulator experience and search-generated imitation labels. Record model
  ancestry and simulator assumptions; keep hidden simulator properties out of
  deployment inputs. Claims about recorded offline RL require actual actions,
  successor observations, timing, censoring and supported observed endpoints.
  Search remains a required comparator and may be the better planner.

## Data and privacy

Raw public imaging, local case bundles and checkpoints are excluded from Git.
Download only named cases under verified terms and retain source checksums.
Mirrored data is identified as such; a mirror checksum does not prove byte
equivalence to an authoritative release. The application is local-first; no
cloud processing or paid infrastructure is required.

The interface is original. Medivis supplies workflow inspiration only; no
affiliation, compatibility, endorsement or device clearance is implied.
