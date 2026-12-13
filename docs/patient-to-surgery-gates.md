# Patient to surgery: gates, shared contract and rolling handoff

One page for the goal set on December 12, 2026 on branch `shaf/its-not-rocket-surgery`: two anatomies, one of them
an acquired-lesion case not used before, taken through import, QC and reconstruction, a physical world, exposure,
free surgery in the desktop, save, reopen and continue, and a comparison of two approaches. It is a research
prototype record, not a medical device claim. The state it starts from is
[Real-time engine branch closed](operative-rehearsal-resume.md#real-time-engine-branch-closed-december-12-2026).
Detailed receipts, recordings and packages are on the owner's drive under `qc/patient-to-surgery-20261212/`
([storage ledger](local-storage-ledger.md)); this page holds pointers only.

Words used here: **implemented** (code and tests exist), **integrated** (reached through the ordinary desktop
controls under the one configuration), **measured** (a receipt on the target machine at the named commit).

## Product state: what a surgeon can do today

RessectionLab is a patient-specific rehearsal application: a surgeon imports the patient's scans, inspects the
reconstruction, explores approaches, establishes an exposure, operates freely on that anatomy, saves, resumes and
reviews. This is the intended research experience, not a claim of clinical validity. Work is chosen and reported
by what it adds to that experience (owner's direction of December 12). The gates below are unchanged.

| Step of the workflow | Through the ordinary app today | Evidence | Largest limitation |
| --- | --- | --- | --- |
| Import scans, registration and QC, reconstruction | Fresh PTNT_6225 through Cases → Scans → Anatomy. Three original NIfTIs, 33 unreviewed layers including brain regions and unclassified vessel candidates. The app shows estimated alignment and 83.2% coverage. | `fresh-intake-6225-01/`, diagnostic only, 1600 × 1000. Scripted roles, unspecified visit and association from the source inventory. | FLAIR and TOF alignment need review. No full-head confirmation or tumor indication. This study cannot yet reproduce the separately reconstructed surgical field. |
| Approach exploration | Plan distinguishes proposed and prepared windows, reach, tilt and visible area. PTNT_8532 A has 96% projected reach but no clear CUSA start. B has 358 mm² visible cortex and 25° modeled tilt. | `b9/view-8532a-save-*/`, `b9/profile-8532b-save-1050x720/` | Projection does not imply usable access. Alignment disagreement is 6.04 mm and vessels remain UNKNOWN. |
| Preparation and exposure | PTNT_6225 A opens a 47.8 mm bone and 33.8 mm dural window. PTNT_8532 A gives a view-only field with both hands withdrawn. B supports cutting without angiography. | `b9/`, untimed | A has only 98 mm² visible cortex and a blocked handpiece. PTNT_6225 B refused vessel fitting. A brain-only study cannot supply head layers. |
| Interactive surgery | PTNT_9458 A cuts, withdraws, idles for ≥10 simulated seconds and removes more tissue on return. The inserted tool stays visible. | `v2/candidate/patient-*/episode.mp4`, opt-in `v2/support/patient-*/episode.mp4` | Visual FAIL. The experimental law reduces a crease, but contact, cavity depth and discontinuous motion still fail. |
| Second anatomy | CTRL_1686 has short integrated runs. CTRL_1277 is a separate regression case with an older declaration. | `b6/ctrl1686/`, `v2/review/ctrl1277-*/` | Earlier return had one unconfirmed subsample wide and none compact. Ordinary framing and repeat removal now work in both regression runs. |
| Save and resume | Reopened registered source surfaces and continued after a first cut on PTNT_6225 A at both sizes and PTNT_8532 B at compact size. | `b9/settled-6225a-*/`, `b9/profile-8532b-*-1050x720/` | The tip obscures local differences. Repeat the new uncovered check on the final build. |
| Rehearsal review and comparison of approaches | No. A frozen research protocol and a pilot exist outside the app | `manifests/experiments/approach-comparison-uncertainty-v2.json` | Nothing is shown to the user; multi-seed runs are paused until interactive surgery is stable |

**Next blockers, in order of value to the user.** (1) A believable operative field: a cortex that stays intact
away from the tool, visible tissue response at contact, a cavity that reads as one, instruments always drawn
with the steering feedback off the working point, liquid shown when the engine has it. (2) The same in-app path
on an unfamiliar patient, timed from opening the study. (3) Response and physics rate on the patient's active
interaction (both corridors) and opening the field in under 10 s. (4) A small, reproducible comparison of the two
prepared approaches, shown in the app. (5) The full qualification sessions and the paused multi-seed comparison.

## Gate table

Target machine: Apple M2 Pro (Mac14,9, 10 cores, 16 GB), macOS 26.7.3. All required gates apply together to one
configuration, both anatomies, at 1440 × 900 and 1050 × 720. **NOT QUALIFIED.** Each measurement
applies to its stated revision and workload. Untimed visual checks cannot replace performance runs.

| Gate | Target | State on this branch | Evidence |
| --- | --- | --- | --- |
| Physical time | at least 1x, 40 Hz world clock, 25 ms per tick | FAIL. App, 60 s, `3484aa3e`: CTRL_1277 39.1 ticks/s at 1440 × 900 (backlog 59 at the end, tick p50 15 / p95 64 ms); PTNT_9458 corridor 2 17.1 ticks/s at 1050 × 720 (tick p50 36 / p95 177 ms). CTRL_1686 last 38.4–38.8. Headless replay of the app sessions: p95 51, 29 and 164 ms on CTRL_1277, CTRL_1686 and the patient | drive `qc/patient-to-surgery-20261212/a6/` |
| Completed frames | at least 30 FPS, GPU-fenced | CTRL_1277, 60 s, `c6d3ef3e`: 32.1 and 35.7 FPS with no long task; a 180 s run at 1050 × 720 gave 29.2 FPS with one 52 ms task. CTRL_1686 last measured 22.8 and 25.9 before this change. Not yet a pass: 180 s is under 30, the second anatomy is unmeasured, the machine was not quiet | drive `qc/patient-to-surgery-20261212/a4/` |
| Input to visible physical response | p95 under 100 ms, every input accounted | FAIL. 60 s, `ac172b42`: CTRL_1277 p50 110 / p95 214 ms (1440 × 900) and p50 94 / p95 187 ms (1050 × 720); CTRL_1686 p50 106 / p95 163 ms (1050 × 720). Inputs: 91/92/86 applied, 58/57/58 cancelled, 24/26/27 no effect by law, 1/0/2 superseded, 7/6/7 unexplained. The consuming tick is 77 ms at p95 and a frame takes about 30 ms | drive `qc/patient-to-surgery-20261212/a5/` |
| Warm reopen | under 10 s | FAIL. PTNT_9458 corridor 1 after an app session: 13.4 and 14.0 s from a signed cache in a fresh process; 14–17 s from a saved checkpoint on all three starts. Engine-level reopen of a start is 2.5–2.7 s | local `b6/*/app-*/`; drive `b6/` |
| Frozen visual iteration | under 30 s | NOT MEASURED | |
| Continuous free session | at least 10 min on both anatomies, both sizes | NOT RUN. The 180 s scripted sessions ended without an error but failed the harness's coverage check: late activations refused, several deactivations and (at 1050 × 720) three right-hand gestures without physical travel | same |
| Boundary agreement (drawn, contact, fluid) | p99 at most 0.05 mm in a domain declared beforehand | NOT MEASURED | |
| Acquired-lesion case, unused before | import to exposed field, free surgery, save, reopen, continue | EDEN2020 PTNT_9458 (`46c30226`, digest `50f924e2…`): both prepared starts rebuilt (12 and 13 ids replay equal, 120 s idle, corridor 2 no longer stops on the false collision). App, 60 s: corridor 1 15 and 14 of 16 checks, 37.2 and 38.1 ticks/s, 44.6 and 53.4 FPS, response p50 78 and 81 ms, p95 450 and 887 ms; corridor 2 15 of 16, 14.0 and 16.2 ticks/s, p95 899 and 848 ms. All four saved, reopened and continued. FAIL on rate (corridor 2), response and coverage | local `b6/`; drive `qc/patient-to-surgery-20261212/b6/` |
| Second anatomy | same sequence | CTRL_1686 rebuilt under the one configuration (digest `50f924e2…`, 276 ids replay equal, all 270 opening statuses reproduced). App, 60 s, both sizes: 15 of 16 checks, cut, saved, reopened from the checkpoint and continued. FAIL on rate (24.6 and 25.3 ticks/s), frames (24.4 and 28.1) and response (p95 2.2 and 3.4 s) in these runs, taken while the machine was swapping | local `b6/ctrl1686/`; drive `b6/ctrl1686/` |
| Two-approach comparison with uncertainty | separately saved starts, matched laws | Protocol frozen and amended on December 12 before any seed outcome (rebuilt packages, one digest). Only seed-0 pilots have run. Seeds 1–16 paused by the owner until interactive surgery is stable; a small nominal comparison comes first | `manifests/experiments/approach-comparison-uncertainty-v2.json` |
| Visual review by the lead and an independent reviewer | each milestone, both sizes, three views, motion | FAIL through V2. Both reviewers find abrupt cortical changes, weak contact response and no readable cavity despite better tool visibility and framing | drive `qc/patient-to-surgery-20261212/v2/candidate/`, findings below |
| Tracked separately: 5x matched workloads | all ids equal | closed branch: 1.39x to 9.26x | |
| Tracked separately: full replay | under 15 min | closed branch: 51 min 38 s | |

## Shared contract

The lead owns changes to these interfaces. A worker proposes a change before editing a shared file.

1. **Source study.** A native patient study (`patient-anatomy.json` or `.rsworkspace`) with its study revision,
   patient and visit identity, and one declared transform per source into RAS+ millimetres. LPS converts once.
2. **Prepared world.** The host study, the source-surface asset and the pial binding, identified by the engine's
   scene identity plus the digests of the study revision and the asset. Source-resolution volumes and surfaces stay
   separate from the mechanical discretization.
3. **Memberships.** Every material and anatomical membership carries its provenance class: source imaging, supplied
   annotation, model estimate, population prior or simulator-generated. Missing evidence is UNKNOWN.
4. **Configuration.** `desktop/src/integrated-configuration.json` is the one declared configuration. A run records
   that file's digest and the effective declarations read back from the saved state. No implicit upgrade.
5. **Ownership.** One owner per mutable field. The [removal field](native-core-plan.md) has native or NumPy
   ownership and an ordered codec. SurgicalEngine retains action and replay authority. The full tick is not resident.
6. **Saved physical state.** The existing `.ressectionlab` package and `.rsworkspace`; no new format. A prepared
   exposure is a recorded preparation assumption with provenance, never a simulated opening.
7. **Display.** Stream and view-delta revisions as in the [episode stream contract](episode-stream-contract.md);
   immutable assets are referenced by digest and shared, not copied per run.

File ownership while both workstreams run: workstream A (integrated session, native execution) owns
`surgical_engine.py`, the world clock, live and episode loops, material, mechanics, fluid and vessel modules,
`reference_paths.py`, `scripts/live_tick_profile.py` and the desktop episode files. Workstream B (patient
preparation, persistence) owns `host_conversion.py`, `anatomy_*.py`, `surgical_patient.py`,
`surgical_host_rehearsal.py`, `surgical_patch_centre.py`, the host preparation scripts and the Cases, Scans and
Anatomy panels.

## Budgets

Measured at the start (December 12): 10,710 tracked files, 276.6 MiB (artifacts 223.5, src 10.7, tests 10.5,
scripts 8.9, docs 6.6), pack 340 MiB. Internal disk 19 GiB free of 460; drive 832 GiB free. Local `testcases/`
19 GiB, `.venv` 1.7 GiB.

| Volume | Budget | Floor |
| --- | --- | --- |
| Internal disk, `testcases/outputs/patient-to-surgery-20261212/` | 6 GiB working total, 1 GiB per run | stop heavy generation below 10 GiB free |
| Drive, `qc/patient-to-surgery-20261212/` | 40 GiB retained evidence | 700 GiB free |
| Git | code, tests, this page and guide updates; no media | review staged paths and bytes per commit |

## Rolling handoff

Updated at each milestone and before long jobs. Goal text: the `/goal` of December 12 and its supplement in the
lead thread.

**Paused December 12, 2026.** [Do not delete this branch](../DO-NOT-DELETE.md).
The last implementation commit is `eeb92884`. The integrated configuration remains
`50f924e2…`. The experimental transport in `7f7b1942` is separate. Restore archived
working packages before following local paths below. See the [storage ledger](local-storage-ledger.md).
The desktop build, 164 focused Node tests and 63 focused Python tests passed at pause.
The last review covers the preceding recordings. Repeat the six-moment motion check
and uncovered save/reopen on the final build. Keep comparison sweeps paused.

### Dated findings and evidence (oldest first)

- **Branch and HEAD:** `shaf/its-not-rocket-surgery` at `cb684a45` (equal to `main`), clean at the start.
- **Lead:** Fable 5.2 High. Succession: Astra 6.3 High, Sol 6.2 High, Hydrogen High; the owner switches the
  composer. Delegates verified available: `gpt-6.2-sol`, `gpt-6.3-astra` (Codex), `gemini-4-hydrogen` (Antigravity).
- **Baseline images opened by the lead:** drive `qc/surgical-sandbox-20261210/captures-20261212/desk7-episode-session/`
  `1440x900-cut.jpg` and `1050x720-committed.jpg`. Seen: folded cortex, bone edge and MRI panels intact; the CUSA is
  a plain cylinder with no bore; small dark square notches on the cortex; a magenta sliver lying on the surface;
  the cut is barely readable as a cavity; no blood or liquid.
- **Baseline motion inspected by the lead:** timestamped frames cut from both session videos of that folder
  (1440 × 900 every 6 s over 0–66 s; 1050 × 720 every second over 14–26 s). Seen: the simulated clock advances
  about 6 s in 11 wall seconds; the cortical relief near the tool changes shape between consecutive seconds
  (21–23 s) without a visible cause; grey squares and a pale flake appear on the right of the field from 30 s;
  the steering gizmo hides the tip; no visible tissue response at contact. Limit: the videos hold 6.25 frames
  per second, so they cannot show latency or liquid motion. Master recordings of this goal are taken at normal
  speed.
- **Independent baseline audit (Astra 6.3 High, December 12):** native video was not available to Astra through
  Codex, so it decoded all 883 frames of both videos and opened them. Ranked defects: (1) large areas of cortex
  change shape in one frame, far from the tip (1440: 11.4, 21.4, 38.4, 44.0 s; 1050: 12.2, 36.2, 38.2, 43.2 s);
  (2) the cut is a small angular brown mosaic, not a cavity with walls; (3) no readable indentation or contact
  shadow where tools touch; (4) square notches and pale patches remote from the tip, some vanishing at commit;
  (5) the ghost and a retained older display linger, and the view changes again at commit; (6) steering arrows hide
  the tip; (7) dry field; (8) no readable bore; (9) at 1050 × 720 names truncate and warnings are faint. To keep:
  folds, bone edge, MRI panels, continuous tool paths, the honest status and UNKNOWN labels.
- **Case decision (lead, December 12):** the new acquired-lesion case is one of the 29 unused EDEN2020 glioma
  patients, chosen by rule (full head, TOF and diffusion present, superficial supratentorial lesion); its lesion
  outline is a model estimate and is labelled so. Reason: the unused cases with a supplied annotation have no
  scalp, skull, vessel or diffusion evidence. BTC-PAT22 (supplied annotation, T1 only, CC0) is refused by head
  coverage because it is defaced (`HOST_REHEARSAL_MISSING_ANATOMY`), and the unused UCSF-PDGM cases are
  skull-stripped. BTC-PAT22 stays the supplied-annotation alternative once a prepared exposure exists. The second
  anatomy is an existing acquired host (CTRL_1277 or CTRL_1686).
- **New patient (December 12):** EDEN2020 PTNT_9458, chosen by rule from 29 candidates (12 eligible; rule and
  values in `b2/selection-rule.json`). Lesion: model estimate on FLAIR, 48.0 cm³, one component, at the convexity.
  Reaching the host study: the lesion estimate and the TOF vessel estimate with its probability map (both
  `estimated`, unreviewed). Registration QC is recorded and unreviewed; TOF covers 87.6 % (warning). Tracts and
  function are UNKNOWN: the patient archives hold no streamlines and no tractography tool is installed, so the
  access planner refuses the case (`ACCESS_PLANNING_MISSING_TRACT_ESTIMATE_MEMBERSHIP`). Two corridors from
  `plan_opening_by_rule`: entries 37.2 mm and axes 57.4° apart; corridor 1 passes 7.5 mm from the nearest vessel
  estimate, corridor 2 passes 0.07 mm from one. Preparation to a bound scene takes about 5 minutes; an opening
  search takes 16–194 s.
- **Prepared exposure (lead decision after an Astra 6.3 architecture review, December 12):** the scene keeps the
  engine's existing `operativeExposureV1` bodies and initialises them in the opened configuration (scalp and dura
  reflected on their stays, bone flap parked on its supports, both hands parked) from the opening chosen by
  `plan_opening_by_rule`. One opt-in scene property records it: `surgical_properties.preparedExposureV1`
  (`schema resectionlab.prepared-exposure.v1`, `mode: supported-bodies`, `provenance: assumed-research`,
  `openingActions: 0`, the rule and its candidate rank, the planned opening, the dural footprint, the initial
  angles and kerf, carved volumes, missing layers, unknowns) with `integrated_rehearsal.stage =
  prepared_exposure_assumed`. It is part of the scene identity; old scenes carry no such field and replay
  unchanged. Preparation volume is reported apart from simulated removal. The app labels it "Prepared exposure ·
  assumed before rehearsal · 0 opening actions". Guards, integrated setup, closure and its refusal work as on a
  simulated opening. An inconsistent prepared state is refused and the next candidate tried. A second mode for
  heads with no scalp or skull (`conditional-aperture`, bodies empty) is specified and deferred; the first
  patient has a full head.
- **Host handoff (`4cd64ea4`):** the converter now forwards a CT skull, a vessel probability map, tract
  streamlines and a non-T1 reference modality. Still dropped: a direct read of `patient-anatomy.json`, more than
  one scalar volume, more than one vessel layer, scalar diffusion maps.
- **Workstream A, unit 1 (`eed22f53`, `3fc3e964`):** `scripts/live_tick_profile.py` has an episode mode with
  frozen workloads; three exact savings (scene proof once per trusted run, rest snapshot, vessel contacts) save
  11.4 ms per tick combined, all eight switch combinations matching 77 commit ids and 85 replay ids, plus the wet
  run (86), the CTRL_1686 witness and 160 legacy quantum ids. Remaining late-carve stages: material gather 39.6 ms,
  narrow contact 14.3, publication 7.5, Hex8 build 3.7, state copy 2.9. The helper and loaded scenarios are
  uncovered (`TOOL_COLLISION:right`, no hold retained). Machine load average was near 3.8 during these runs.
- **App session on this branch.** It did not start on the merged code: `App.tsx` did not forward
  `episodeFieldConsumed`, so Live manipulation was hidden and the harness recorded an ordinary step (found by an
  Astra 6.3 diagnosis; fixed in `5c500fee`, and the harness now refuses a missing live mode). Measurements are
  taken from a `git archive` snapshot of the commit under `testcases/outputs/patient-to-surgery-20261212/snapshot/`
  so that other agents' uncommitted edits cannot enter them. First result, a 45 s probe at `36111c93`,
  1440 × 900, recording off, other agents active (indicative, not a gate measurement): passed its checks;
  31.9 ticks/s (0.8x, backlog 410 ticks), 33.4 fenced FPS, response p50 128 / p95 290 ms on matched inputs, 61 of
  126 inputs matched (unmatched are `apply` commands with no matching physical change in a fenced frame), 20 of
  1,708 frames with stale geometry, renderer long tasks median 109 ms, renderer memory +319 MiB in 52 s.
  Receipt: drive `qc/patient-to-surgery-20261212/desk-36111c93-probe/`. Failed attempts are kept beside it.
- **App sessions of 180 s (`36111c93`, snapshot, recording off, load average about 3, so not a quiet machine).**
  Numbers are in the gate table. Stale geometry 22 of 4,470 and 23 of 5,118 frames (longest wait 217 ms). Memory
  over 3 min: renderer −49 MiB at 1440 × 900 and +374 MiB at 1050 × 720; sidecar −155 and +153 MiB. Open desktop
  items no workstream owns yet: classify every input, the 105 ms renderer tasks, the frame rate, and the
  refused activations and missing deactivations late in a session.
- **Workstream A, unit 2 (`7cf3a9a8` … `36111c93`):** the native store owns the removal field (cells, masks, uncut
  distances, emptied ids, revisions), with a NumPy store of the same layout and the old dict selectable
  (`material-field-store`). Late carve p50 54.0 → 40.6 ms, p95 117.5 → 99.7 ms (21.3 ticks/s); 9.05 → 2.59 MB of
  array output per carve tick; all id sets, 800,431 ordered snapshot bytes and 36 cache files equal. Next:
  publication (163 of the 179 slowest ticks) and a 1.9 s first-use pial table.
- **Prepared exposure built (`71e58b7d`, `40ae76eb`, reviewed and corrected in `713f28da`, `9c98e839`).** The
  Hydrogen implementer stopped on its Antigravity quota; a Sol 6.2 High implementer reviewed its commits, fixed a
  burr-port dependency, the kerf message and a vessel reclassification, and tightened the validator. Oracle on
  CTRL_1686: the prepared position zero has the recorded opening's attachment declarations and all 879 cut
  edges, fold angles within 5e-9 rad, stays within 1.5e-7 mm, parked bone within 0.038 mm; 715 assumed kerf cells
  are reported as preparation, with simulated removal starting at zero. Legacy check: 12 recorded ids equal;
  181 + 13 focused tests passed (implementer's report).
- **PTNT_9458 prepared starts (implemented, not yet usable for surgery).** Two saved CUSA stand-offs under
  `testcases/outputs/patient-to-surgery-20261212/b3/prepared-corridor-{1-folds,2}/start-guarded/`, same
  configuration digest, 12 recorded ids replaying equal, warm bridge open 5.2 and 4.5 s, save → reopen → next
  action equal. Nothing has been cut: corridor 1 stops 8 mm above the pia and its one apply was in the air;
  corridor 2 meets assumed dura inside the opening (`OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER`). Lead's reading
  of the stills (drive `qc/patient-to-surgery-20261212/b3/corridor-1-final/overview-1440x900.png`,
  `operative-1440x900.png`, `corridor-2-final/operative-1050x720.png`): corridor 1 shows the reflected scalp, bone
  rim, an open dural window with a folded flap and a band of exposed cortex, with the label "Prepared exposure ·
  assumed before rehearsal · 0 opening actions", footprint and UNKNOWN layers; the overview is filled by a dense
  unreviewed TOF vessel estimate; corridor 2's operative camera looks along the wound edge and shows no cortex.
- **Workstream A, unit 3 (`b9850670` … `c00df376`):** publication made incremental and the first-use pial table
  moved to admission. Headless late carve p50 40.6 → 35.1 ms, p95 97.6 → 42.1 ms (27.5 ticks/s); whole late
  episode p95 57.4 → 32.7 ms, max 2,037 → 207 ms, 87.5 ticks/s unpaced; publication p95 48 → 4.3 ms. All 12
  switch configurations match every id set, snapshot bytes and cache parts; a frame oracle checks 128 ticks and
  96 decoded FIELD frames; the bridge resume is tested with native and NumPy stores. **The app did not follow:**
  a paired 45 s session went 34.25 → 34.85 ticks/s. The frozen headless workloads are mostly idle and do not
  represent the app's continuous two-hand steering, where the tick costs 15 ms p50 and 76 ms p95. A 534 ms
  publication tick remains when pial rows are cold after the Hex8 patch moves.
- **Renderer finding (lead, from the 180 s receipts):** applying a FIELD update takes 104–121 ms on the
  renderer's main thread about every other update (`fieldApplyMs`), which matches the 105 ms long tasks and by
  itself keeps the response above 100 ms and the frame rate under 30.
- **Controls going dead mid-session (Astra 6.3 Medium diagnosis; fixes in `4942a88a`).** Not the tick backlog:
  the loop drains its mailbox before each tick. (a) Product defect: each new full view superseded the pending
  one before its GPU fence, so the panel, hand cards and exchange stayed on an old view for 5–10 s; now one full
  view awaits admission and only its queued successor is replaced. (b) Meter: a completed activation first fenced
  after its goal ended was not attributed; fixed with a test. (c) Harness: after a refused activation it never
  pressed Release tool, so later gestures were correctly held; it now releases, and the refusal still fails
  coverage. (d) Real engine refusals on late CTRL_1277: `UNSUPPORTED_MATERIAL` and
  `OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER` at the seeded activation sites. Open: the tool mesh was invisible
  for about 10 s while slot geometry refreshed (`VolumeRenderer.ts`). Astra's out-of-tree patched 60 s sessions
  passed 16 of 16 checks on CTRL_1686 and CTRL_1277 at 1440 × 900; the lead's rerun on the committed code is
  pending.
- **PTNT_9458 in the app (B4, `30a05ed9` … `49a7b992`, before the fixes of `4942a88a`).** Corridor 1 had met
  13 structural-model vein cells above the pia, corridor 2 the reflected dural flap; the preparation now picks a
  registered-pia column with shaft clearance and a hinge that folds clear. Engine probes: corridor 1 removed
  3.19 mm³ of estimated cortex (26 ids replay equal), corridor 2 6.39 mm³ of the lesion estimate (38 ids), no
  vessel encounters, with `TISSUE_ASPIRATION_IN_PROGRESS` partial stops. Vessel QC by the existing EDEN CTRL
  rule (within 2 mm of estimated brain or CSF) excluded 9.49 of 30.96 cm³; still an unreviewed estimate. App
  sessions, 60 s, recording off: corridor 1 5 of 14 checks at both sizes, 16.7 and 17.1 ticks/s, ending on
  `EPISODE_TICK_REFUSED: OPERATIVE_DISPLACEMENT_COLLISION` (a displaced structural-model vein meets the
  reflected dura after 400 idle ticks, no instrument involved); corridor 2 10 and 9 of 14, 8.7 and 7.0 ticks/s,
  response p95 470 and 1,110 ms on 23 of 121 and 18 of 117 inputs. Saved-checkpoint resume 13–14 s; verified warm
  bridge open 6.1 and 6.9 s. Lead's reading of `b4/corridor-2-1440x900/episode.mp4` (frames every 5 s over
  0–30 s; 6 frames per second) and `operative-1440x900.png`: the handpiece body covers the left half of the
  operative view and hides the working point; folded cortex and two vessel-estimate tubes are drawn; a grey
  square appears on the cortex at 20–25 s and dark translucent patches at 30 s; no cavity is readable; the
  clock advances 14 s in 30 s.
- **CTRL sessions after the control fixes (`4942a88a`, 60 s, snapshot, recording off; load average 4–10 because
  two implementers were working, so indicative only).** CTRL_1277 passes the harness's coverage at both sizes:
  25.7 and 35.8 ticks/s, 45.2 and 35.4 FPS, response p50 124 and 102 ms, p95 264 and 222 ms, 74 and 72 of 153
  inputs matched, long tasks median 89 and 96 ms. CTRL_1686: see the gate table; stale geometry up to 804 ms.
  Qualifying measurements need the machine quiet: delegates are paused for them.
- **Workstream A, unit 4 (`2ad72b26` … `c6d3ef3e`, renderer).** The 105 ms was the pial overlay rebuilding
  about 243,000 rows as base64 on each FIELD; shared-pia installs reached 93 ms and wall posing 13 ms. Typed rows,
  in-place updates and worker-prepared poses bring the binary FIELD apply to 2 ms p95 and remove the long tasks
  and the stale-geometry frames in 60 s sessions. FIELD flush plus the first viewer install is still 33–37 ms
  p95 (exposure geometry 18–29 ms on removal revisions), over the 8 ms target. Display equality: incremental
  against fresh build through removal, relocation and commit flush in a renderer test; zero changed pixels in two
  frozen-studio comparisons. Memory over a 180 s run: +41 MiB process (was +374). Next: the median response is
  itself above 100 ms, so the delay is in the path, hop by hop (unit 5).
- **PTNT_9458 after B5 (`3b6950b8` … `f2b242b1`).** Cause of the idle collision: the old fold put assumed dura
  inside the settling envelope (median flap-to-cortex gap 7.7 mm against 12.0 mm in the simulated CTRL_1686
  opening); the declared shift moved an estimated vein cell 0.76 mm into it at 10 s. Preparation now runs the
  passive clock on a fork and refuses a candidate by name (`PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE`), trying the
  next fold or radius; accepted: 24 mm bone radius with a 115° fold (corridor 1), 18 mm with 100° (corridor 2).
  Only rods with movable nodes in the working column are embedded (6 → 0 and 10 → 5 paths). Headless carve tick:
  corridor 1 p50 17.7 / p95 39.2 ms; corridor 2 p50 39.7 / p95 119.8 ms, dominated by fluid redistribution
  (24.5 ms mean, 1.39 s peak), then Hex8 (13.9 ms) and pial rows. Open: the episode goal parser turns a
  declared revision 1 into 1.0, so every grip is refused (`INVALID_SUCTION_TRACTION_SHIFT_REVISION`; sent to
  the latency implementer to fix); the harness assumes an inserted left hand and immediate cutting contact; the
  left hand of a fresh prepared start is still the cranial drill; `return-to-field` on corridor 2 stops on
  `DISPLACEMENT_COLLISION`; the grey square and dark patches of the B4 recording were not reproduced or
  attributed. Lead's reading of drive `b5/corridor-1-folds-1440x900/operative-1440x900.png` and
  `b5/corridor-1-folds-1050x720/episode.mp4` (frames every 3 s over 0–33 s; 6 frames per second): the view now
  looks through the dural window with the shaft entering from the side; scalp fat, bone edge, reflected dura and
  a band of folded cortex are readable; the simulated clock keeps pace with the wall clock from 12 s; a ball-tipped
  drill (the left hand) sweeps across the field at 12–18 s; a small dark notch appears at the CUSA tip at 24 s and
  dark crack-like lines spread over the cortex from 18 s to 33 s, far from the tip; no liquid is visible.
- **Workstream A, unit 5 (`f08ec1d0` … `ac172b42`): the latency budget.** Per hop for a matched move
  (p50/p95 ms, 1440 × 900, after): input to matching intent 20/67, mailbox to consuming tick 8/17, the consuming
  tick 23/78, frame submission to observed GPU fence 39/47. First removal: publication 5/13 after the change, but
  FIELD readiness to frame start 85/198. POSE already precedes FIELD and is drawn without an interpolation
  hold. Two exact changes landed (fence polling between refreshes; a complete wall sample at the first
  confirmed cut). The stream now carries ephemeral per-hand engine effects keyed to tick and input sequence
  (`surgical_engine.py`, engine-only commit `96038edf`; all id sets, 800,431 snapshot bytes, 36 cache parts and
  11 non-episode ids equal). The grip parser keeps integer revisions (`a1973792`); grips are accepted. What
  stands between the measurement and 100 ms: the tick under steering (77 ms p95) and the frame time (about
  30 ms, so the fence lands one to two frames later). Unit 6 freezes the app session itself as a headless
  workload and attacks the steering tick and the patient's fluid redistribution.
- **Approach comparison, pilot (C1, `78e8a7b8` … `da09b219`).** The existing runner takes per-arm start
  packages, refuses arms whose declarations or configuration digest differ, reports tract outcomes as UNKNOWN
  when no tract estimate exists, and computes the v2 outcomes (14 tests). Nominal straight-tool reach through
  the dural window: 13,846 of 47,617 mm³ of the lesion estimate (0.29) on corridor 1 and 4,669 of 47,567 mm³
  (0.10) on corridor 2. Seed 0: arm A ran 158 actions in 19.5 min to the removal cap but, sweeping wide tilts
  with the tip running, removed 524 mm³ of scalp and galea and lacerated 2,598 cells (a controller fault, being
  fixed before the seeds: inactive reorientation, lines admitted by the engine's own checks, an access stop on
  any exposure-layer removal). Arm B stopped at action 19 on an unexpected `DISPLACEMENT_COLLISION` partial
  (under read-only diagnosis; the same code stops corridor 2's return to the field in the app). Estimated wall
  time for seeds 1–8 paired: 3–5 hours; with the negative control 6–11 hours.
- **`DISPLACEMENT_COLLISION` on corridor 2 (Astra 6.3 Medium diagnosis, reproduced from clean HEAD).** A
  bookkeeping defect, not a contact: two adjacent cells of one embedded vessel estimate share a brain-shift
  destination voxel; when the Hex8 patch recentres with one of them inside and one just outside, `_soft_claims`
  rejects the existing membership. No bone, dura, fragment or rod is involved and there is no new penetration.
  Arm A has no embedded path, which is why it never met it. Lead decision: fix as an opt-in versioned
  declaration (`shiftMembershipRevision: 1`; recordings without it replay unchanged), sent to the engine
  implementer as its own commit. Adding it to the integrated configuration changes the configuration digest, so
  both prepared starts are rebuilt and the comparison protocol gets a dated amendment with new package ids
  before any outcome of seeds 1–16 exists. Until then the comparison runs only the corrected arm A pilot.
- **Comparison controller corrected after the pilot (C2, `998e72b9`; 18 tests).** For prepared-exposure arms
  only: a fan line is admitted by the engine's own sweep and preview against the exposure bodies and the wound
  edge; the tip is inactive while reorienting, between lines and through the opening; any operator removal of
  scalp, galea, bone or dura or any laceration of an exposure body ends the arm with a named access stop; a
  manifest whose state id does not match the package is refused. Corrected arm A pilot (seed 0, excluded from
  tables): 189 actions to the simulated-time budget, 36 of 129 lines admissible, 3,759 mm³ of the lesion
  estimate removed, 143 mm³ non-target (cortex 126, white matter 17), no exposure-layer removal, 2,248
  lacerated cells inside the brain, no refusals, 24.7 min. Estimated wall time for seeds 1–8 paired at the
  current tick speed: 8–11 hours (arm B 40–55 min per seed), so the seeds wait for the rebuilt starts and the
  engine's tick work. `shiftMembershipRevision` landed in the engine as `0a278804`; the configuration and the
  starts on both anatomies are being rebuilt (B6).
- **Workstream A, unit 6 (`95efc7ec` … `303c1c7d`), stopped at the disk floor.** `live_tick_profile.py` now
  replays an app session's own mailbox commands at their recorded tick boundaries; three such workloads are
  frozen (2,544, 2,687 and 855 ticks). Slow-tick leaders: CTRL_1277 Hex8 build and polytope build; CTRL_1686
  world tick, rest-ledger digest, occupancy, state copy and identity; the patient exterior pia, pial nearest
  points, fluid flood, contact queries and occupancy. Completed trials (ids equal on 195, 199 and 117 commits):
  CTRL_1277 tick p50/p95 15.9/56.7 → 13.3/50.8 ms, CTRL_1686 18.2/37.7 → 15.3/29.2 ms, patient 78.7/189.9 →
  57.9/164.2 ms. App pairs: CTRL_1277 37.2 → 39.1 ticks/s, response p95 196 → 203 ms; patient corridor 2 12.3 →
  17.1 ticks/s. NOT verified: the final combined build `303c1c7d` has no paired captures, no full switch matrix
  and no tick-id comparison on CTRL_1686 or the patient. The opt-in `shiftMembershipRevision` (`0a278804`) has
  12 tests and a patient probe.
- **Disk (December 12, 14:00).** Free space fell to 9.2 GiB: the goal's working folder holds 1.7 GiB; the rest is
  swap (6.8 of 8 GiB in use with several agents, the app and Python running). One unreferenced closed folder
  (`registered-q6-source`, 1.5 GiB) was archived to the drive with every file and symlink compared after a full
  restore, then removed locally ([ledger](local-storage-ledger.md)); finished diagnoses' temporary folders were
  deleted. Free: 11 GiB.
- **B6 interrupted again by the Antigravity quota (reset about 16:50).** Committed before the stop: `e884d4a4`
  (the revision in `integrated-configuration.json` and its consumers; the left hand exchanged at the prepared
  start), unreviewed. The rebuilt starts are incomplete. Handed to a Sol 6.2 High implementer.
- **Engine verification and the visible-cut delay (A7, no code change).** On the patient's lateral corridor at
  `3484aa3e`, 1050 × 720: all seven matched first cuts were published on the effect tick and applied by the
  renderer within 53 ms at p95, but the first completed frame showing the cut came 904 ms after the effect at
  p95. The delay a surgeon sees is therefore in the renderer after publication (assigned to V1). Occupancy memo
  misses on that workload fell from 12.1 to 2.7 million in A6's build; the patient's worst tick is the left-hand
  move at the first brain-shift transition (Hex8, exterior pia, flood and nearest-point work coincide); a cold
  right-hand move still costs 409 ms. A7 stopped twice at the disk floor.
- **One configuration on both anatomies (B6b, `e884d4a4` reviewed, `46c30226`; 33 Python and 2,070 desktop
  tests).** Three starts share digest `sha256:50f924e2…`, with `shiftMembershipRevision 1` and stepping revision
  3 at 40 Hz read back from each state. The patient's left hand now starts with Frazier suction, withdrawn; the
  CTRL hosts keep their recorded Raney clip applier. Unexplained inputs rose in these sessions (20–54 of
  124–152), and several left-hand gestures and a withdrawal had no visible match and no engine refusal. The
  operator entry is not acceptable for a surgeon: Open → Rehearse shows `OPERATION_FAILED: CACHE_MISS` with a
  hash and an action count, then needs "Resume saved state for practice" (10–12 s), a stepping-law choice,
  "Live manipulation" and taking the instrument, with revision numbers on the way. Preparation outside the app
  is six scripts with a hand-written spec (measured stages total about 4 minutes on corridor 1; the full
  import-to-ready time is unmeasured). Both are assigned to B7. Not done because of the disk floor: four signed
  warm reopens, the rest of the preparation timings and the motion recordings. Lead's reading of drive
  `b6/corridor-1/operative-1440x900.png` and `b6/ctrl1686/operative-1050x720.png`: on the patient the cut is now
  a dark red faceted pit at the tip with pale flakes beside it; the cortex around it looks crumpled, with pale
  irregular patches and a flat rectangular plate lower in the field; on CTRL_1686 the handpiece covers the upper
  field, the wound edge of the scalp is drawn in voxel blocks and the view is too wide to read the cortex.
- **Operative field, first change (V1, `1eec2db2`; 2,071 desktop tests).** The 904 ms cut delay was the renderer:
  the first install still carried an older revision, the newer band request was posted 352 ms after the FIELD and
  took 416 ms to build. Removal now starts band work at FIELD application and may supersede a queued view; frames
  awaiting acknowledged geometry omit the tools and count as stale (0 → 170–220 stale frames per 60 s session,
  now counted honestly). The wall is shaded from its posed normals. Cut to fenced frame p50: patient 96 → 84 and
  77 → 62 ms, CTRL_1277 89 → 103 and 93 → 90 ms; response p95 still 197–835 ms; band round trips 66–159 ms p95.
  The two-frame target is not met. Lead's reading of drive `v1/candidate2-patient-1440x900-recorded/episode.mp4`
  (three frames per second over 1.5–5.2 s, one per second over 44–49 s) against the `before-` clip: the first
  mark at the tip appears about 1.5 s after contact as a faint scratch; at 44–49 s the cut is a dark red pit with
  pale facets at the tip, readable as a small cavity; but the cortical band, smooth and folded at 2 s, is by
  then covered with angular pale and dark facets, creases and small plates, densest along the dural edge and far
  from the tip. The cortex degrading through a session is not fixed. V1's layer isolation implicates the
  registered pia composed from fields of different instants (assigned to V2). Independent audit by Astra 6.3
  High is running on the same eight clips. V1 wrote 4.0 GiB of evidence to the drive.
- **Independent visual audit of V1 (Astra 6.3 High, 2,949 decoded frames; every frame through 5.5 s and from
  40 s, both sizes, both anatomies): V1 does NOT pass the visual gate.** Per defect class, before → after:
  contact unchanged (a rigid shaft over stationary tissue, no indentation or contact shadow, on both anatomies);
  cut onset unchanged (first scratches about 0.7 s and a clear opening about 1.7 s after contact on the patient),
  growth in discrete jumps; cavity WORSE on the patient (a sharply bounded burgundy polygon appears beside the
  striped facets at 26.6–27.1 s and persists: it reads as a separate solid object, with no rim, walls or lit
  floor) and unchanged on CTRL_1277; remote cortical defects unchanged (four groups by 20 s, six by 40 s, eight
  or more by 49.7 s on the patient; whole folds changing in one captured step on CTRL_1277); tools disappear for
  several frames around contact and cut in every clip; the second shaft crosses the lower field at 12–23 s; the
  steering arrows and ghost cover the wound through withdrawal; at 1440 × 900 the reflected sheet hides the
  working point on CTRL_1277 for the whole session; no liquid of any kind. To preserve: the initial folds, the
  scalp, bone and dura layers, the reflected flaps, the vessel estimates. Its three priorities: stabilise the
  untouched cortex (V2, running); make contact, indentation and removal continuous at the tip with the
  instrument always present and the steering feedback away from the working point; a coherent cavity with rim,
  shaded walls and a readable floor that the camera can see at both sizes.
  **Lead's correction:** my earlier reading that the patient's cut was "readable as a small cavity" came from a
  400-pixel frame sheet. At full resolution (`v1/candidate2-patient-1440x900-recorded/exposed-floor-reviewed.jpg`)
  the reviewer is right: a striped faceted patch with a dark red lump beside it, and the panel itself reports
  "Cavity wall last sampled 662 ticks earlier". The wall shading of V1 is not an improvement a surgeon would see.
- **Patient preparation in the app (B7, `76cd3257`, `1e4c34ed`, `2e0ed4ab`, `96812474`; 14 Python, 9 Electron
  transport and 79 renderer tests).** The prepared package matches the scripted b6 start in all 32 named arrays,
  the region mapping, its 12 actions, declarations, configuration, stand-off pose and passive-settle result; its
  case, scene and state ids differ because it carries the native study's source references. Hidden walkthrough at
  both sizes, cached preparation: open study 16 s, Plan 0.6 s, prepare 6 s, Rehearse opens the field 12.6 s, take
  CUSA, first cut 1.3 s (1 mm³ of modelled non-target tissue). BTC-PAT22 is refused in Plan. Lead's reading of
  drive `b7/ptnt-9458-final-1440x900/plan.png`, `b7/ptnt-9458-final-1050x720/rehearse.png` and
  `b7/btc-pat22-1050x720/refusal.png`: Plan lists corridors A and B with their numbers and provenance beside the
  head, brain and lilac lesion estimate with both axes drawn, a banner warns that the estimated scan alignment
  disagrees by 3.57 mm, and "Prepare for rehearsal" and "Prepare both" are the actions; Rehearse shows "Prepared
  field · Saved state · replay not verified", the hand cards, the assumed-exposure label and "Take instrument"
  over the exposed cortex; the refusal reads "A full-head reconstruction with scalp and skull is needed for this
  opening. A defaced or brain-only scan cannot supply it."
- **Cortical coherence (V2, `896fa573` … `4bc945ba`; 94 Python and 740 viewer tests; ids equal on 155 patient and
  674 other positions).** Cause of the cortex degrading: the live pia advanced while brain shift and vacancy
  stayed at their opening values, so the renderer composed fields of different instants; swapping in the current
  brain shift alone removed the creases, plates and dark patches and matched a fresh view byte for byte. The
  stream now publishes the cortical families against one acknowledged sample and the renderer holds the previous
  complete surface while the new wall builds (stale frames 160 → 75, 253 → 78, 296 → 121 per session;
  publication 0.7–2.0 → 1.0–1.4 ms per tick). The dark red polygon is real: 128 removed vein-estimate samples
  forming a separate component from the 720-sample cortical cut. Tools are now kept at their accepted poses
  while tissue catches up and the steering feedback moved beside the tip (not yet seen in motion). The
  cut-idle-revisit recordings were NOT taken: the capture preflight refuses above 2 GiB of swap and the owner's
  browser held about 7 GiB. Lead's full-resolution reading of `v2/pilot-patient-1440x900/episode.mp4` at 2.6,
  4.5, 20 and 45 s against `v2/before-patient-1440x900` at 45 s: the cortex stays smooth and folded at 20 s
  (improved); at 20 s the left-hand shaft is drawn very large across the lower third of the field; at 45 s the
  camera has swung off the dural window to an oblique view with black background, hiding the cut; the gizmo is
  still on the tip in this pilot. Milestone not reached; continued in the same thread.
- **Unfamiliar patients in the app (B8, `3f68801d`; 26 Python and 14 desktop tests).** PTNT_6225 reached a first
  cut, saved and reopened; PTNT_8532, which has no angiography, prepared and opened with vessels UNKNOWN. Two
  general fixes came out of it (scalp-fold retry at the supported maximum; instrument site searched within the
  saved dural footprint). Reach on PTNT_9458: 58.3 % is the proposed axis projection; the research receipt's
  29.1 % is sampled CUSA reach with modelled clearance; both are now labelled. Reconstructed study to first cut
  on PTNT_6225 with preparation reused: 86.6 s; first preparation 444 s (opening check 164 s, surfaces 239 s).
  Raw-scan intake was not re-measured. Lead's full-resolution reading of `b8/guarded-compact-untimed/prepared.png`
  and `saved-field.png`, `b8/no-angiography-8532/rehearse-vessels-unknown.png` and
  `b8/reopen-untimed-1050x720/reopened-field.png`: Plan and its plain-language notes are right; the saved and
  the no-angiography fields are filled by the dural sheet and scalp with the cortex a sliver at the edge; the
  reopened field is voxel shards with an asset-not-found message. Assigned to B9.
- **Desktop tests (`b9ae20e2`).** Eight renderer tests that slice `App.tsx` source failed after the preparation
  commits moved code (`WORKSPACE_SAVED_MESSAGE`, an effect after `installCase`); repaired in the tests; 914 pass.
- **V2 continued (`0ad242ba`, `e5600002`; 2,079 desktop tests in a clean export; no engine law changed).** The
  45 s camera swing was the harness's oblique still entering the video; capture now pauses for that still and
  restores the operative camera. The spare hand is drawn faint; the steering controls sit beside the working
  point; the cavity's main rim joins the wall and is lit from the posed 0.25 mm field (three of eight loops still
  cap; the lip is jagged). The dark red polygon is 128 removal samples in two vein-labelled cells that bind to no
  registered vessel (nearest wall vertex 14.2 mm away). Untimed cut-idle-revisit runs: both patient sizes and
  compact CTRL_1277 cut further on revisit; wide CTRL_1277 returned to the cut with no further removal in two
  attempts. An explicit starting angle clears the reflected dura on CTRL_1277; the default framing is not yet
  changed.
- **B9 and first full motion review.** The prepared field now takes the saved source surface by digest and
  checks operative sight lines. The first pool could add an undefined object to an empty group. The regression
  and fix are in `8c6ad575`. In `v2/review/`, the lead and independent Astra reviewer opened all four
  `episode.mp4` recordings, native-resolution sequences and paired stills, including overview and oblique views.
  Local FFmpeg frame sampling, untimed scripted runs. The comparison with V1 has different poses and removal
  histories. At 1440 × 900 / 1050 × 720, PTNT_9458 shows little indentation around 5.82 / 9.00 s, striped
  exposed tissue at 22.8–23.3 / 23.2–24.3 s and an abrupt fold at 40.7–41.2 / 40.5–40.8 s. CTRL_1277 folds
  flatten at 23.7 / 23.0 s, reappear at 39.6–40.1 / 38.1–38.7 s and the retractor turns opaque on commit.
  No convincing mobile liquid. Both reviewers reject V2. These runs lack a replay control trace.
- **Traced V2, `08e02fd1`.** The lead and independent reviewer opened all four `v2/candidate/`
  recordings at native resolution, sampled motion with local FFmpeg and inspected overview, operative
  and oblique stills. Both reject. At 1440 × 900 / 1050 × 720 the PTNT_9458 shaft shows weak contact
  around 3.5 s, striped marks after withdrawal at 23.7 / 24.4 s and folds appearing at 39.5–39.9 /
  38.6 and 41.0 s. CTRL_1277 now frames the site with the ordinary button, preserving the retractor.
  Its tiny notch is hard to see. Folds flatten near 23.8 / 25.0 s and return around 39.3 / 40.1 s.
  Further removal after re-entry reached a drawn wall in each run (256 / 90 and 9 / 35 new subsamples).
  Each run has 6–17 unexplained inputs. These untimed sessions differ in gestures and camera from the
  earlier review. Neither the exposure comparison nor the timings qualify.
- **Transport diagnostic, `7f7b1942`.** The wide patient reproduced all 46 app commit IDs over 1,741
  ticks (`v2/candidate/cortical-return-witness-patient.json`). With unchanged global shift, reacquiring
  support moved vertices up to 2.89 and 2.75 mm at ticks 1518 and 1529. The same mailbox sequence under
  `backgroundShiftRevision: 1` gave zero movement on those two ticks, 25 matching FIELD comparisons
  and 46 new commit IDs replayed (`v2/transport-start/same.json`). A separate scheduled shift step still
  moves vertices by up to 0.74 mm. The model change has no real-time or visual qualification.
- **Prepared access and reopen, through `56a6a5fc`.** PTNT_6225 A restored gross anatomy in
  both GPU-completed pairs. There were 19 / 14 strongly changed pixels. The older PTNT_8532 A
  start removed 39 scalp cells (`b9/rebound-8532a-*-1050x720`). The full-profile guard now
  identifies reflected galea and blocks a surgical start at both sizes. The lead inspected the
  blocked opening at each size. Both reviewers inspected the compact A and B fields. B reopened
  at the same state with two changed pixels out of 286,442, neither strongly changed. The saved
  ledger attributes all 367 subsamples to the cerebral cortex label. Continued cutting brought the
  total to 719 without recorded exposure-body loss. This is a model label on a reconstructed study.
- **Opt-in support, `v2/support/patient-*/`.** Lead and independent review of both 55 s
  recordings by native-resolution FFmpeg sampling plus overview, operative and oblique stills.
  The parked shaft no longer crosses the field. The sharp crease is smaller, but the tissue still
  steps at 40.42 / 40.21 s. Withdrawal near 24.73 / 24.33 s exposes a jagged mark. The tip
  obscures contact and the floor. Matched removal spans 5.38 / 8.57 s on the first pass (FAIL,
  minimum 10 s), with 19 / 17 removal matches after return and 5 / 6 unexplained inputs.
  Swap and capture gaps preclude timing claims. CTRL_1277 was a regression fixture, not CTRL_1686.
- **Replay, `d29ad467`.** Source replay checked every action ID in both patient starts (12 and
  13), CTRL_1686 (276) and the experimental start (12). All matched. The optimized projection
  retained all 46 experimental commit IDs, 25 FIELD comparisons, goals and sampled transitions
  (`v2/transport-start/{same,fast}.json` and `*-replay.json`). No throughput claim.
- **Pending visual check, `eeb92884`.** The viewer bounds joins and omits caps across unmatched
  openings. Check for exposed seams. The accepted CUSA rim and finish changed. The harness now
  checks a second withdrawal and can back the inactive tip away before saving. No footage at this
  revision has been reviewed. Prior receipts use the five-moment protocol.
