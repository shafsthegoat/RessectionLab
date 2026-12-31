# Renderer contracts

Repository upkeep follows the [maintenance policy](../../CONTRIBUTING.md): keep current-use material,
retire obsolete code/docs/artifacts, and archive useful history outside the tracked tree.

The React shell owns case review, source visibility, route comparison and preflight controls. Numerical computation runs in the Python sidecar through the named `window.resectionApi` methods; the renderer never receives an arbitrary file path or executable operation.

## Desktop UI principles

The Medivis reference that shaped this workspace was its desktop planning view. A large reconstruction and three linked slices let the user check the same anatomy in 3D and in the acquired images. Use that workflow as the reference when deciding what deserves screen space.

- **Give each task one home.** Cases, Scans, Anatomy, Plan and Rehearse share one navigation rail. The header identifies the current study and series. Put a new action in the stage where the user needs it. For example, a new approach comparison belongs beside the selected plan. It can use the existing Plan destination.
- **Give the image the most space.** In Anatomy, keep the large 3D view beside labeled axial, coronal and sagittal slices linked by one physical cursor. Put camera and clipping controls in the viewport toolbar and structure controls in the inspector. Let users collapse the inspector or expand a pane and return to the linked layout.
- **Put controls beside what they change.** Cases opens to a searchable list with a direct open action and optional row details. Scans uses thumbnails from the selected series. In Anatomy, group related structures and keep visibility, opacity and evidence with the selected layer. A long inventory should scroll within its panel while the study identity and image stay in view.
- **Reveal detail when it helps a decision.** Show the current selection, the next action and any blocker that affects it. Put provenance records, numerical settings and research diagnostics in a labeled disclosure. For example, a missing input that blocks rehearsal belongs beside the disabled action, with the reason visible even when details are closed.
- **Use a quiet, consistent visual hierarchy.** Reuse the flat dark surfaces, spacing, typography, dividers and focus styles in the [shared stylesheet](studio.css). Group related controls with alignment and spacing before adding a box. Reserve mint for interaction and selection, and preserve the meanings of anatomy and evidence colors. Use short action labels. Remove decorative gradients, badges, repeated headings and copy that merely restates a control.
- **Make each state legible and operable.** Distinguish loading, an empty library, no search matches and a failed load. Give the user a relevant next action. Name icon buttons, show keyboard focus, and make selection apparent through text, shape or position as well as color. Use motion sparingly and respect reduced-motion preferences.
- **Preserve the evidence and the user's place.** Start new acquired MRI and CT studies in Scan with restrained overlays. Identify estimates, generated content and missing coverage where they affect interpretation. A new presentation must respect the source's field of view and physical coordinates. Restore saved views. Temporary inspection modes need a visible way back, as **Exit section** restores the previous clipping settings.

### Reviewing a visible change

**Never regress visual fidelity without the owner's explicit approval for that
specific change.** This includes motion, loading, temporary previews and
performance fallbacks. Judge each against its last accepted appearance.
An already degraded build cannot establish a new quality baseline.

1. Name the task that gets easier. For each new always-visible control, explain why the existing toolbar, row or disclosure cannot serve it. Remove any duplicate action or explanation introduced by the change.
2. Exercise the affected task in the actual Electron app using the hidden verifier. Inspect both 1440 × 900 and 1050 × 720. Check the affected keyboard path, visible focus, readable labels and reachable controls. For a library or loading change, exercise the relevant empty, busy or failure state too.
3. Compare full-resolution before and after captures at the same size and pixel ratio. For imaging changes, hold study, series, camera, magnification, lighting, cursor, visible layers and simulation state fixed. Inspect the 3D pane and linked slices at native pixels. Check the affected interaction in motion, after settling and on return.
4. For anatomy, inspect the overview and a working close-up. Follow the [viewer quality checks](viewer/README.md#visual-fidelity) for changed surfaces. A pixel count, thumbnail, timing or contact score alone cannot establish visual quality. Keep captures private and out of Git. Record the comparison and any remaining differences in the change description.

See the [desktop workflow](../../docs/desktop-workflow.md#open-and-inspect-a-study) for the user-facing sequence and the [viewer contracts](viewer/README.md) for rendering and coordinate conventions.

## Renderer components

- `App.tsx`: workspace state, operation status, native menu actions, case lifecycle and A/B route choices. A newer case load invalidates older hydration; route results must match the active source fingerprint.
- `case-data.ts`: validates array encoding, shape, physical affine, source volumes and finite values before exposing typed arrays to the viewer. It converts LPS+ physical coordinates to RAS+ without resampling source voxels.
- `route-selection.ts`: preserves A/B comparison identity when one slot is empty; compacting visible routes never changes their labels or colors.
- `case-support.ts` and `StructuralEvidenceInventory.tsx`: keep estimated whole-brain proposals separate from usable research tissue support. Only the sidecar's explicit, source-bound support status can unlock hypothetical route generation; cortical access is never inferred.
- `viewer/`: linked WebGL MRI planes, source-derived annotation surfaces, complete instrument geometry and physical camera framing. Display meshes approximate voxel boundaries; quantitative volume uses original source cells. The viewer has its own geometry and surface tests.
- [RefinementPanel.tsx](RefinementPanel.tsx) checks the selected route and lists local runs. A completed historical selection can appear in the list even when [weight lineage prevents checkpoint access](../../docs/artifact-reproducibility.md#retired-training-entry-points).
- `prior-data.ts` and `PriorInventory.tsx`: inspect one stored population-prior layer at a time, keeping scalar values and atlas field-of-view coverage separate. Source image/frame/planning identity, raw and semantic hashes, native-grid bounds, binary structural membership, unknown coverage and fixed review gates are checked before display. The linked cursor uses the same prior-affine sampling as the MRI renderer: functional maps interpolate only when every contributing corner is covered; binary masks use nearest membership. It distinguishes covered zero from missing atlas/interpolation support; patient function and language dominance remain unknown. No prior enters route scoring.
- `source-integrity.ts`: shared source-array and physical-frame digests used by structural estimates and population priors. Original data are never resampled by these gates.
- `structural-proposal-data.ts`: lazily transfers only a selected display estimate after binding it to the visible source MRI bytes and physical-frame hash. It verifies raw and semantic mask digests, exact grid, binary values, bounds and review-record identity. Outside-annotation navigation counts the source target union and selects an actual mismatched source cell, without editing it.
- [refinement-readiness.ts](refinement-readiness.ts) checks the returned entry, target, access window and complete tool against the selected route, including LPS-to-RAS conversion. A blocked stroke retains the rejection reasons.
- `full-case-readiness.ts`: binds full-rehearsal availability to the accepted case, scene and state. The panel shows short blockers, optional details and supported recovery; explicit protection attachment uses the main-process JSON picker and preserves prior branches. See `docs/surgical-toolbox-api.md` for contracts and bounded verification.
- `SurgicalPanel.tsx`: standard Rehearse order is current state, selected hands, primary/manual actions, replay, and one `SurgicalOutcomeSummary`. Native disclosures keep tool/setup/research drafts mounted. Only large read-only records use deferred rendering. Preview, refusals, partial state, computation and inspection notices stay outside technical disclosures. Cancel stays available during pending actions. In live practice the steering pad precedes status rows so changing messages leave the Take and Put down controls in place.
- `LiveManipulation.tsx` owns the operative viewport and pad input for the selected hand while steering is armed in an editable revision-2 practice episode. Primary drag is instrument input and right drag stays with the camera. The displayed perspective defines RAS directions and millimetres per pixel. The requested pose drives the ghost and the accepted slots drive the solid tools, checked actions and saves. The sidecar samples the latest target and apply switch each quantum, while input sequence and gesture counters distinguish a new request from a held key at contact. Releasing motion during apply or grip sends a stationary intent at the current engine pose. The Frazier grip uses a separate expiring input lease, checked stationary release before publishing each gripped state, and an ordinary deactivation at the endpoint. Revision-2 operative withdrawal uses the common inactive axial action and its exterior checks, including on saved-state resumes.
- `field-display.ts` holds the Sandbox's Unassisted or Assisted choice and the rules for what Unassisted may name. A new readout, tint or outline that uses a tissue label or the opening plan must be hidden there ([test](../tests/field-display.test.mjs)). So must a surface that is there only because of the lesion label, even in the brain's own colour ([test](viewer/unassistedLesion.test.mjs)).
- [Compare reach](SandboxReach.tsx) belongs below the hand cards in Assisted Sandbox. It uses the [named sidecar receipt](sandbox-reach.ts) and [registered points](viewer/ReachOutline.tsx) only in a paused, matching prepared session. See [directions and uncertainty](../../docs/rehearsal-performance/37-prepared-reach.md).
- `SandboxControls.tsx` and `sandbox.ts` are the Sandbox mode of Rehearse (a `sandbox` flag on the Rehearse tab, never a new tab value): the status line (running or paused, the session clock), Pause/Resume and Reset, Operate/Navigate, the hand cards (tool, holding, last effect) with the tool tray of the selected hand, and the pure rules behind them (which world opens, the tray's groups from the episode catalogue, the keys each tool has from its `effect`, the withdraw-then-exchange sequence and its refusal words, the last-effect text of the engine's `inputEffects` rows, what each tool touches as the engine's tick names it (`sandbox-touch.ts`), the session clock, the retained prepared start a reset must return to, and the order of every transition). It uses the same `useSurgical` hook, episode controller and `LiveManipulation`, which it arms in Operate mode instead of a Take button. `use-surgical.ts` starts the idle episode, follows the engine's `paused` and `resumed` events, and sends `resumeSavedState` with `retainBaseline` and `resetPractice`. Leaving the tab pauses the session and `App.tsx` keeps its source so no state is wiped. See [Sandbox](../../docs/desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate).
- `SurgeonViewControls.tsx` frames the generated scalp opening from its source axes. The operator can center the microscope once on either accepted tip, including during replay, or enter an exact RAS focus in millimetres. **Expand operative field** enlarges the existing 3D viewport, and Escape restores its tools and linked sections.
- `viewer/operativeExposureScene.ts` projects the accepted flap centers, severed edges and fixture locations into patient RAS. The source mesh carries its finite thickness and conditioned lighting normals through the locally rotated material frames. The linked sections retain numerical raster occupancy. The skin exterior is conditioned within half the shortest voxel altitude. The generated scalp uses native skin/air faces where tetrahedral diagonals would expose deeper material. Matching source ownership clips protruding fragments and their shadows. Changed cells withdraw only their touching face patches, and the raw and inspection views retain their original geometry. Material grain is illustrative, and closure spans use the engine’s two attachment points.
- `PlanarBladeManeuverPanel.tsx`: opt-in native approach/indent/hold/withdraw actions, contact/reaction/displacement summary and mounted numerical details. Backend-owned rectangular pad/shaft primitives and source Q1 boundary corners drive the matching geometry. First microscope entry uses the declared face frame; later tool actions never move the camera. See `docs/planar-blade-maneuver.md` for numerical limitations and source compatibility refusals.
- `ConsequenceComparisonPanel.tsx` and `consequence-comparison-data.ts`: explicit policy reassessment of one source-bound frozen comparison, with local drafts, compact cost/exclusion cards and verified native replay. Separate sealed user-analysis revisions bind the exact common checkpoint, programs and worlds; branch changes and observed frames make them historical. Unknown required evidence excludes continuation. This operation generates no optimized route or clinical-risk score; see `docs/consequence-comparison.md`.
- `surgical-view-delta.ts`: the live practice view delta (`resectionlab.view-delta.v1`, Python side in `src/resectionlab/surgical_view_delta.py`). `use-surgical.ts` sends `viewBase: ''` with a practice start, resume or inspect and the held reply's `viewToken` with each step. A delta reply carries only the changed view fields, with `observations`, `history` and the reply's `timeline` as tails after the base's first `from` entries. The store rebuilds the complete response before any check or consumer sees it. Unchanged fields stay the base's own objects. The rebuilt view also has non-enumerable `changedFields` (and `removedAdded`/`removedDropped` when `removed` changed); `surgicalViewChange(view)` returns the base view and the same names. A delta that is not of the held reply throws `LIVE_VIEW_DELTA_INVALID` and clears the store, so the next step gets a full reply. Full replies have no `changedFields`. Each such reply dispatches a `surgical-view-delta` document event with the renderer receipt, merge and hand-over times for the live harness.
- [ReplayStepControl.tsx](ReplayStepControl.tsx) shows the current recorded frame for generated episodes and public contact comparisons. The slider, label and accessible value share one step. Check them with [the renderer test](../tests/structural-evidence-view.test.mjs).
- `preview-api.ts`: explicitly read-only development adapter for an ignored local export of a real public case. It cannot train, search, save or substitute invented results. Patient preview assets are excluded from production packaging.

Rehearse disclosure verification uses `electron/verify-rehearse-disclosure.cjs`
with `DISCLOSURE_AFTER=1`, `DISCLOSURE_CASE` pointing to a source-bound case,
and `DISCLOSURE_OUTPUT` set to a fresh directory under `testcases/outputs/`.
It keeps Electron hidden, records source preservation and request/state invariants,
and captures the source-backed workspace at 1440×900 and 1050×720. The layout
follows [progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/);
native summary controls retain [Enter/Space keyboard operation](https://www.w3.org/WAI/ARIA/apg/patterns/disclosure/).

For fractional source annotations, the binary target is labeled threshold-derived and the recorded threshold is shown in the evidence inspector. Structural proposal inventories display review status and annotation-exclusion flags without presenting those metrics as segmentation accuracy. An explicit View on MRI action adds a separate lavender contour to the original MRI panels. Estimates never replace working anatomy or source target masks, and clearing the view, changing cases or entering modeled replay invalidates pending proposal transfers. No review/acceptance or cortical-permission action is exposed.

The current route-conditioned prototype learns STOP versus the declared fixed native stroke. It does not optimize a free-form trajectory or entry. Native-action alternatives are generated only through an explicit action, with their new hypothetical geometry visible and their search models recorded separately. Mixed-model retained sets do not constitute one shared Pareto front.

Source annotations and modeled removal remain separate. Static route accessibility is not removal. A recorded selection score does not establish a final evaluation result. Clinical deficit probability is unavailable. Unknown functional and vascular anatomy stays unknown.

Saved view settings can reopen. Scientific route results are restored only when the sidecar marks them as matching its current-session evaluation. Results reopened in a new engine session are withheld until a fresh search. Saved native runs require the sidecar's integrity and independent replay checks before a removal mask is returned.

Run renderer boundary checks with `npm run test:renderer`; run `npm run build` for the strict TypeScript and production bundle checks. Native Electron workflow checks are documented in the repository's packaging and experiment records.

## Frozen recorded states for visual development

A renderer-only change should not replay a surgical case. A *frozen recorded state* holds the bridge's own
replies to the requests the renderer makes when it opens one rehearsal state. The replies are stored verbatim
in `manifest.json`, and the transfer arrays are stored by sha256 under `assets/`. The production renderer
draws that state again with no engine and no replay.

- **Dump.** `scripts/dump_drawn_material_state.py` provides `write_frozen_display_state(session, out_dir, position=…, case_path=…)`.
  `session` is a `BridgeSession` whose rehearsal is already admitted, warm from a verified cache entry or
  after one replay. The function seeks to `position`, records the replies and seeks back. The CLI form,
  `PACKAGE --frozen-state DIR --position N --cache-root ROOT`, writes one state. The request list,
  `scripts/frozen_display_requests.json`, was recorded from live app traffic. Regenerate it with
  `desktop/scripts/frozen-request-template.mjs` when the renderer's opening requests change.
- **Load.** `electron . --frozen-state DIR` is a development-only flag. Main runs
  `electron/frozen-bridge.cjs` in place of the Python bridge. It answers recorded requests verbatim and
  refuses any action (`FROZEN_STATE_READ_ONLY`) or any request that was not recorded
  (`FROZEN_STATE_NOT_RECORDED`). The preload pins the banner *Frozen recorded state · not replay-verified ·
  action N* over the window.
- **Iterate.** `electron electron/frozen-studio.cjs PLAN.json` keeps one hidden window alive. Send it JSON
  commands with `node scripts/frozen-studio-client.mjs SOCKET '{…}'`; the socket path is in
  `OUTPUT/socket.txt`. The commands are:
  - `capture`: stills of the plan's named looks.
  - `reload`: rebuilds the production bundle (about 1 s) unless the plan uses the dev server, reloads the
    renderer and reopens the state.
  - `baseline` then `compare`: a matched look set with side-by-side and difference images and
    `compare.json` changed-pixel fractions.
  - `compareDirs`: compares any two still sets.
  - `freeze`: from a live session recorded with `plan.record`.

  A live plan must name a warm route (`cacheRoot` with a verified entry) or set `allowColdReplay`. Without
  `allowColdReplay` the sidecar runs with `RESSECTIONLAB_REQUIRE_WARM_OPEN=1`, so a cache miss raises
  `CACHE_MISS` instead of replaying. The dump CLI does the same with `--cache-root` and replays only with
  `--allow-cold-replay`. Every wait has a hard timeout, and an idle studio exits.
- **Jobs.** Start a live studio or a dump through
  `scripts/dev_job.py run --kind capture --name NAME -- …`, because these take the machine-wide
  expensive-job lock. A frozen studio runs no engine; start it with `--kind test`. Read
  `dev_job.py status` instead of tailing logs.
- **What it does not prove.** A frozen state is recorded engine output. It can show how a renderer change
  draws that output. It cannot validate an engine, physics or bridge change, and its stills and `set.json`
  say so. Check those changes with a replay-verified live open.

In a frozen state, the anatomy surface workers' results also persist across reloads in IndexedDB
(`viewer/surfaceWorkerCache.ts`). Each result is keyed by the hashed production worker script and a SHA-256
of the request. For the stateful modelled-surface worker, the key chains over that worker's whole request
history. A miss runs the worker as usual, and ordinary sessions never use the cache. Re-meshing was about
20 s of each reopen; the IPC transfer of about 193 MB of arrays takes only about 2 s.

On edition 06, action 350, the frozen and live renders are pixel-identical apart from the banner and a lifted
flap edge. The edge differs because the flap code changed between the two builds. Dev-server,
production-bundle and cached renders of the frozen state are identical. With a warm surface cache, the
studio is ready about 9 s after starting. A renderer edit is rebuilt (about 1 s) and reopened in about 9.5 s,
and the first still is ready about 17 s after the edit. A matched three-look comparison takes about 6 s.

## Hydration microbenchmark

`node --experimental-strip-types desktop/tests/benchmark-hydration.mjs <report.json>` (from repository root) requires the optional local public-case preview export. It checks all recorded source checksums outside the timed renderer work and reports three sequential warm-cache Node/V8 runs. This is a CPU/filesystem microbenchmark, not GPU or application responsiveness evidence.

For the 62,496,000-byte UCSF-PDGM-0004 export, replacing typed-array iterator/callback validation with indexed loops reduced median hydration-plus-cursor time from 351.65 ms to 134.23 ms in the first comparison (62% reduction). A subsequent source-checksum-verified run measured 113.36 ms. Both retain identical finite-MRI, binary-mask, affine, identity, byte-count and physical-volume gates; the cursor remained identical. Raw reports are under `artifacts/desktop-renderer/`. These development measurements are specific to this local machine and warm-cache workload.

Numerical reports and the live `ucsf-seven-prior-hydration.json` verifier input
remain in the checkout. Most historical renderer images and recordings are in
the [visual evidence archive](../../docs/visual-evidence-archive-20261116.md).
Shared desktop verifiers and the interaction benchmark default to unique ignored
runs under `testcases/outputs/desktop-verification/`. Use `--report-dir` or the
verifier's documented output environment variable to choose another location;
review and explicitly promote evidence intended for version control.

## Registered prior display

Prior titles and value legends follow `docs/prior-registration.md`: four functional concordance maps (unitless 0–1) and three released structural network masks (binary membership). The atlas field of view is not patient functional coverage. Cursor readouts share the renderer’s coverage-aware sampler; tiny positive values use scientific notation rather than rounding to a displayed zero. Historical registration case identity is retained separately from the enriched current case; current MRI, physical frame and planning-input identity must still match. A small recorded prior/source affine difference is preserved explicitly, with the existing 0.01 mm source-corner bound checked before display. This is an integrity tolerance, not alignment validation.

Every stored layer in this workflow remains `alignment_review_required`, view-only, not eligible for scoring, and not patient-specific function. Original MRI/annotations, brain-envelope estimates, atlas priors and modeled removal are separate buffers and modes. The active prior is cleared on source restoration, case change, structural-estimate selection and replay. Local saved template rights remain unresolved; template arrays are not embedded by this UI.
