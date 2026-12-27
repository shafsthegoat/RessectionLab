# Operative rehearsal: paused state and how to resume

Work toward one complete, realistic operative rehearsal on a real head
(positioning to closure) was paused by the owner on November 30, 2026. The
reason is engine speed: one cold replay of the recorded operation takes more
than four hours, so each engine change costs hours to verify. The owner is
working on engine speed first. This guide records what exists, what is
incomplete, and the order in which to continue. It is a research prototype
record, not a medical device claim.

Read this with [current status](current-status/02-real-time-engine-work.md#operative-realism-gap-ledger),
the [surgeon rehearsal guide](surgeon-rehearsal.md) and
[rehearsal performance](rehearsal-performance.md#development-workflow-warm-opens-and-long-jobs).

## Real-time engine branch closed (December 12, 2026)

The owner closed `shaf/the-game-engine-branch` on December 12, 2026 with pull request #31 into `main`. The real-time
gates were not met. This section is the state at the close; the dated sections below and in
[rehearsal performance](rehearsal-performance.md) keep their measurements.

**What runs.** Revision-3 practice in the desktop is one persistent episode driven by the ordinary controls
([guide](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#the-episode-stream-completed-and-the-episode-in-the-desktop-controls-december-12),
[stream contract](episode-stream-contract.md)). Headless on late CTRL_1277, a vessel wall loss bleeds into the
cavity, pools, is suctioned and is sealed with a balanced ledger and an equal replay
([guide](surgical-physics-v2/06-fluid-law-revision-5-revision-4-inside-the-bound.md#finite-unknown-space-fluidboundaryrevision-2-and-wall-loss-revision-2-december-12)).
The label boundary's drawn rows are the contact rows
([guide](cusa-contact-model.md#label-boundary-of-pia-clipped-v3-labelboundary-law-label-net-v1)).

**Gates at the close.**

| Gate | Target | Last measurement | Met |
| --- | --- | --- | --- |
| Physics rate in the app | 40 ticks/s, 1x real time | about 24 ticks/s (0.6x) on late CTRL_1277, both sizes, loaded machine with recording | No |
| Frame rate | at least 30 FPS | 51 (1440 x 900) and 61 (1050 x 720) fenced frames/s in the same sessions | Yes in those 70 s sessions |
| Input to visible physical response | p95 under 100 ms | 274 and 229 ms on matched inputs, 37 and 42 of 166 inputs unmatched; not re-measured after the review fixes | No |
| Ten-minute sessions, two anatomies, both sizes | one configuration | not run; longest app session 180 s on one head | No |
| Warm open | under 10 s | 6.99 s on the pinned run 9; 10.5 s and 6.4 s on the December 11 episode saves | Partly |
| Full replay of the 1,897-action operation | under 15 min | 51 min 38 s of lock-held work | No |
| 5x on every baseline workload | all ids equal | 1.39x to 9.26x; two of five workloads below 5x | No |
| Native share of the tick | state owned natively | 4 to 14 % of the late-state tick is native; state is still Python-owned | No |

**The one configuration was not formed.** `desktop/src/integrated-configuration.json` still declares stepping
revision 2, `pia-clipped-v1`, Frazier contact 1 and fluid law 4. Declared and tested but outside it: stepping
revision 3, `pia-clipped-v3` with `labelBoundary`, `tubeContactRevision`, `frazierContactRevision 2`,
persistence, fracture, multi-patch, fluid law 5 with `fluidBoundaryRevision 2`, `vesselWallLossRevision 2`. A
joint coupon scenario under the candidate set exists only as an archived script; it was not rerun.

**Known defects.**

- The cavity in the app is a faceted pit, and dark square notches and patches remain on the cortex and the
  pale shelf. The label boundary that removes the plates and blocks was never shown on a real head in the app.
- Instruments are plain cylinders with no readable bore. No blood, pool or suction has been seen in the app.
- The acquired-lesion cases (PTNT_4509, PAT05) stop during the kerf; neither has open dura
  ([table](desktop-workflow.md#opening-by-rule-and-an-exposed-field-on-other-cases-december-12)).
- Separation of a tissue bridge on the real head was attempted twice and did not divide the neck.
- Detached fragments do not move, and tissue in a second mechanics patch is rigid to the CUSA. Both have a
  written specification and failing tests, archived, and no runtime code.
- A Frazier hold was shown on generated coupons only.

**Specified and not built.** The archive of this round holds the specifications: fragment motion and
second-patch coupling; scene proof once per run of ticks, the rest snapshot and the vessel block (about 5 ms,
2 ms and 3.5 ms per tick measured); native fluid and brain shift; steps 2 to 6 of material-store ownership.
The plan for moving material and mechanical state into the native core, in ten ordered units with their proof
obligations, is tracked: [native core plan](native-core-plan.md).

**Where the evidence is.** On the owner's drive under `qc/surgical-sandbox-20261210/`: `captures-20261211/`
and `captures-20261212/` (stills and both session videos, each with an `INDEX.md`), `round-2-20261211/` and
`round-3-20261212/` (specifications, hand-backs, saved packages, receipts, job logs). The
[storage ledger](local-storage-ledger.md) has the entries.

**To resume.** Read the native core plan first; start with its unit 1 (frozen complete-tick workloads and the
inventory of identity-keyed caches). Form the one configuration and rerun the joint scenario before any new
law. Re-measure the app session on a quiet machine with recording off. Run long work under the supervision
lease and its watchdog ([development workflow](rehearsal-performance.md#development-workflow-warm-opens-and-long-jobs)).

## Where the operation stands

The case is EDEN2020 CTRL_1277 (acquired healthy head, generated right frontal
tumour of 13,696 mm³, estimated skull, cortex, vessels and tracts, assumed
dura). The scripted operator works through the desktop bridge's public actions
(`scripts/rehearse_host_glioma.py`, continuation stages in
`scripts/host_staged_operation.py`).

| Stage | State |
| --- | --- |
| Positioning, incision, craniotomy, dural opening, corticotomy | Recorded and replayed. Iteration 06 (459 actions) is the only run that reaches closure; it removed 79 mm³ and is on the drive timeline. |
| Debulking and margin work | Run 10 (second engine batch) resumed from action 1,513 with a closed sector stopping work in that sector only. The third sector closed at action 1,577; extent stage 6 worked 4 lines through a corticotomy extended to a 10 mm cone; at stage 7 the corridor reached the edge of the opened dura (11.5 mm) and no straight line opened 12 mm³, so the operator stopped for limited exposure at action 1,741. 3,218 of 13,696 mm³ of tumour removed (23.5 percent); 3,091 of the 9,329 mm³ planned extent. Non-target: cortex 603, white matter 182, dura 62 mm³ (plus the 1,361 mm³ craniotomy). Tract-membership removal (estimated, function UNKNOWN): arcuate 503 mm³ inside the lesion and 13 outside, IFOF 218 inside, aslant 10 outside. |
| Haemostasis | Run 10, actions 1,742–1,979: field control did not go quiet; lining over 1,676 mm² of wall, a patty pressed 360 s and retrieved, 48 tunnels swept. |
| Closure | **Refused (honest refusal).** Three guarded revision-2 records (actions 2,144, 2,276, 2,346), each after irrigation until clear (bounded), the axial pair and three angled pairs at 30°. At action 2,346: 0.27 of 1,637 wall cells seen (needs 0.90); 335 wall cells (20.5 percent) no admissible direction sees (cap 2 percent); visible blood content rose 0.65 mm³ per 20 s window (tolerance 0.1) with gross gain 0.51 mm³. The hidden ledger held 27 ooze sites at 0.036 mm³/s. Record in `run10/OPERATION.md`. |
| Integrated laws (run 11, November 30) | A fork of `run8/stage-5-controlled` (action 1,513; resumed from a saved state, not replay-verified) whose first actions declare stepping revision 2 at 40 Hz, the removal field and fluid law 2 (`rehearse_host_glioma.py … --direct --declare-models integrated`), then clears the field, resects, controls bleeding, clears again and runs the revision-3 readiness tail. Liquid: 2,979 mm³ adopted as one body (blood share 0.148); six suction passes at 250 mm³/s removed 1,668 mm³ (level 52.8 → 42.5 mm) but the axial look never ran clear, because from pass 3 about 70 pools lay under the corticotomy's overhang where the Frazier cannot reach. Resection: the same stop as run 10 (`limited-exposure` at stage 7, corridor at the 11.5 mm dural edge), tumour 3,147 of 13,696 mm³ (23.0 percent), cortex 476, white matter 167, dura 41 mm³; the removal field carved 332 mm³ in stage 6 at removed/swept 1.00 with nothing beyond tip plus margin. Closure **refused** by three revision-3 records (actions 2,030, 2,101, 2,171): 0.028 of 1,579 wall cells seen because the retained lining covers 1,403 of them (bed beneath UNKNOWN), 346 (21.9 percent) unseeable, blood content rising 0.33 mm³ per window; 20 ooze sites at 0.029 mm³/s; 956 mm³ of liquid left (share 0.052). All 658 new actions replay to their ids. Record in `engine-speed-20261130/integrated/OPERATION.md`. |
| Exact replay, cold and warm reopen of the full operation | Not run, because the operation is incomplete. The cold replay of `run8/resected` did reach its recorded identity at action 1,577. Run 10's 833 new actions (1,514–2,346) re-execute from the `run8/stage-5-controlled` checkpoint to every recorded state id (`engine_segment_bench.py`, 1,715 s). |
| Final films at both sizes, latency gate, independent attending review, surgeon packet | Not run. |

Checkpoints kept locally under
`testcases/outputs/surgical-realism-20261129/operation/`: `run8/` (stage 4 and
5 wet and controlled pairs, `resected` at 1,577), `run9/` (`haemostasis` at
1,807, `last-accepted` at 1,897), `replay-06/` (the complete 459-action
operation), `replay-07a/landmarks.json` and `OPERATION.md`. Run 10 is under
`testcases/outputs/engine-speed-20261130/operation/run10/` (`resection-stage-5`
and `-6`, the stage 6 wet and controlled pair, `resected` at 1,741,
`haemostasis` at 1,979, `closure-refused` at 2,346, a superseded first tail and
`OPERATION.md`). Everything else is on the drive (see
[storage](#where-the-files-are)).

**All 1,897 recorded actions are signed on the archived December 1 source.**
The first empty-cache run exceeded the cold limit and stopped with the intact
chain signed through action 500. Two resumptions on internal APFS reproduced
the remaining state IDs and sealed the endpoint with source fingerprint
`236f5951f09c`. Three fresh bridge processes opened that signed endpoint,
with a median of 11.79 s against the 10 s target. The current checkout has a
later engine fingerprint. Saved checkpoints display their verification status
when opened directly. [Verifying and reopening](#verifying-and-reopening-the-recording)

## Exit criteria

| Criterion | State |
| --- | --- |
| One rehearsal from positioning to closure in the app, replaying exactly and reopening cold | Open. Resection is 23.5 percent and the revision-2 readiness law refuses closure (run 10). |
| Gaps 1–5 closed or accepted by the owner; 6–8 improved or deferred with agreement | Open. No acceptance or deferral is recorded. The table below gives the honest state. |
| Attending-neurosurgeon review of the final films, at least 4 of 5 in each domain | Not run. |
| Input-to-visible latency no worse than baseline | Not re-run. The last canonical p95 was 901.4 ms against 871.7 ms; the gate is predeclared in `interaction-canonical-final-gate/predeclared.json` (archived). |
| Dated still-and-film timeline on the drive | Entries 00–06 exist; entry 07 holds stills and records only, no film. |

### Exit gates for the engine-speed and real-time work (set November 30, 2026)

These gates apply to branch `shaf/the-game-engine-branch`. Three quantities are
measured separately and never substituted for each other: **rendering rate**
(frames per second of the viewer), **physics throughput** (world ticks per wall
second and simulated seconds per wall second) and **input-to-visible latency**
(trusted input to the GPU fence of the first admitted frame that reflects it, in
the hidden desktop). A gate is met only by a measurement on acquired anatomy,
reported as median and p95. States below are as of the last measurement on this
branch; the tables are in [rehearsal performance](rehearsal-performance.md).

| Gate | Requirement | State |
| --- | --- | --- |
| Pre-change baseline | Timings and stills taken on the code of `84309f3e`, not on the working tree. | **Met for timings and stills.** The five timing workloads were repeated on a quiet machine from a `git archive` export of `84309f3e` against HEAD (`final-bench/summary.txt`); 70 baseline stills and render timings are archived. **Not met for latency:** the baseline code cannot reach the late state without a multi-hour cold replay, so no pre-change input-to-visible number exists. |
| Physics throughput, reference law | At least 5 times the baseline on every frozen workload (A–E), with identical state ids. | **Partly met.** Export of `84309f3e` against HEAD, legacy stepping, all ids equal: A early opening 75.0 → 54.0 s (1.39×), B debulking 61.5 → 19.5 s (3.16×), C field control 59.8 → 11.7 s (5.12×), D late field control 252.9 → 37.5 s (6.74×), E haemostasis 110.8 → 12.0 s (9.26×). Peak memory 690–720 MB before and after. |
| Real time | At least 1 simulated second per wall second on late-stage work. | **Open in the registered desktop.** The final two-size December 3 CUSA run advanced 0.343× and 0.326× simulated time. **Met headless under stepping revision 2** (opt-in, a different stepping law): 1.12–1.73 at the converged 40 Hz world clock on B–E, with a thin margin on E. The integrated run under all new models averaged 2.06 over 658 actions. **Not met under the legacy law** on C, D and E (0.30–0.56). |
| Live instrument–tissue manipulation | In the desktop on a late state of the real operation, p95 input-to-visible under 100 ms, at least 30 physical updates per wall second, every sent state shown. | **Open for speed.** In the registered CUSA run, all 15 wide and 14 compact states sent reached their matching frame. At 1440 × 900 and 1050 × 720, the four depth inputs took 556 and 474 ms p95 to first accepted motion and 1,217 and 768 ms p95 to first visible motion. Physics ran at 13.72 and 13.05 ticks/s. Six separate manual drags and reversals took 138–559 ms to reach their matching frame. [Registered input measurements](rehearsal-performance/04-registered-cusa-after-source-covered-mesh-omissi.md#matched-quiet-live-performance-with-the-combined-build-december-3) |
| Rendering rate | At least 30 fps (aim 60) at 1440 × 900 and 1050 × 720. | **Open during direct carving.** The two final registered CUSA runs rendered 8.88 and 9.21 completed GPU frames/s with capture off. In the 31-second progressive-cut film, Frazier traction rendered 6.04 and 5.53 frames/s at the same window sizes. [Integrated recording](rehearsal-performance/04-registered-cusa-after-source-covered-mesh-omissi.md#progressive-cut-and-held-direction-reversal-december-3) |
| Verification and reopen | Full cold verification of the 1,897-action recording under 15 minutes, warm authenticated bridge open under 10 s. | **Warm target met on `0dc8ed62`. Cold target open.** The December 3 replay executed all 1,897 actions and signed all 1,898 recorded state IDs. Three authenticated bridge opens took 7.02, 6.99 and 7.24 s. The bounded replay used 51 min 38 s of lock-held work and took 2 h 3 min 4 s from first start to final seal, including shared-job waits. Earlier signed states supplied candidate seams. [Verification protocol](#verifying-and-reopening-the-recording) |
| Visual fidelity | No visible voxel steps, preserved scan-derived anatomy outside the operative field, and agreement between the drawn cavity and physical collision. | An earlier removal-field comparison measured 0.13 mm p95. On the registered full head, 68 paired rays through the suction site differed from the rounded collision surface by 0.215 mm at the median and 0.469 mm at p95. In the earlier grip recording the wall stayed fixed as the held owner moved. With cut-boundary transport enabled, local contact tests the deformed retained sub-cells and the renderer poses the smoothed wall on their support. The opt-in shared pia uses the same source triangles for display and intact cortical contact. On 50 crown probes the engine met every sampled surface, and exterior contacts at 0.25 mm fell from 18 to one. Whole-cell cuts before the field declaration and rasterized deep anatomy remain visible limits. At action 1,680, 144.18 of 1,296.63 mm³ of liquid still falls outside the drawn cut. [Source boundary](../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#shared-source-pial-contact) |
| Mechanical fidelity | Performance changes reproduce recorded state IDs, and each changed law is versioned and checked before use. | Revision 3 replaces the lattice in an opt-in local hex patch. On the registered full head an ordinary Frazier grip and 0.5 mm withdrawal displaced the acquired cortical owner by 0.146 mm. After release and 0.4 simulated seconds the residual was 0.0065 mm. CUSA removed 10.5 mm³ in the same exposed head. Cold replay of this 286-action branch matched all 287 state IDs. Its initial desktop views did not resolve the held tissue moving beneath the instrument. The cropped control and its CUSA replay are recorded separately. The source labels and geometry come from the rehearsal, while material properties and support are assumed. [Hex mechanics and limits](surgical-physics-v2/01-opt-in-and-patient-identity.md#tissue-mechanics-revision-3) |
| Paused rehearsal | The CTRL_1277 operation continues to closure, or ends in a recorded honest refusal, without loosening the readiness law. | **Ended in honest refusals, twice.** Legacy laws (run 10, action 2,346) and all new models together (run 11, action 2,171) both stop resection at about 23% for limited exposure through the corticotomy, and closure is refused on observable criteria. Under readiness revision 3 a retained lining covers 1,403 of 1,579 wall cells, so the coverage criterion cannot pass; whether that threshold or the operative approach should change is a clinical decision for the owner. |
| Live demonstration of sub-cell carving | The cavity changes from the removal field in the real app during a live CUSA stroke. | **Demonstrated at both sizes.** The stage-6 exposed-wall trajectory changed 1,099 / 1,070 sub-samples and emptied ten source cells per clean run. Matched unobstructed microscope stills show the wall receding. A subsequent filmed Frazier hold lowered free liquid by approximately 15.8 mm³ and exposed the edge of the pool. On the separately registered full head with cut-boundary transport, a guarded 3 mm CUSA feed and retraction exposed an 11.17 mm³ cut at both sizes. The first settled cut took 7.78 / 7.30 s from activation. The original streams fenced 15/16 and 15/15 submitted states. [Film and still locations](rehearsal-performance/03-live-step-fixed-cost.md#direct-live-manipulation-on-the-stage-6-recording-december-1) |
| Held-out case | The same engine workloads and comparison on a second head. | **Treatment reached and replayed on CTRL_1686.** Exploratory C01 opened the dura and completed a 13-line first stage with 103 mm³ of generated tumour removal. Replay from intact matched all 476 action IDs. A separate child completed 11 further guarded lines at action 572, added 892 mm³ of whole-cell target removal, and closed one tract-stop sector. Replay of all 96 child actions matched from the verified parent. The normal app showed case-bound source anatomy at both sizes. The six added C22 fits and four C40 stock screens refused. Paired late-stage workloads and closure remain open. [Access experiment](../artifacts/access-planning-v1/RESULT.md) |

## Gap ledger as of the pause

| Gap | State | Largest remaining item |
| --- | --- | --- |
| 1. Injury in place of refusal | Partly closed | Many refusals remain, including the field-cover refusals (a lining in run 10's second readiness attempt was refused with `FIELD_COVER_NO_UNCOVERED_WALL`). |
| 2. Honest observation | Partly closed | The scripted operator plans from the case's exact segmentation with no segmentation error; only registration error and intra-operative shift are modelled. The RL environment still reads exact labels (`surgical_rl_env.py`, `surgical_sequential_task.py`). No 5-ALA or ultrasound. |
| 3. Brain shift | Partly closed | A fixed assumed sag (5 mm) applied by the engine's lattice; not patient-specific. |
| 4. Bleeding and haemostasis | Partly closed | Vessel flow is a scaled surrogate on one assigned path; tumour-bed ooze, lining and patty laws are assumed-research. In run 10 two linings and three patties left 27 ooze sites (0.036 mm³/s) and a visible blood-content rise of 0.65 mm³ per 20 s; the field tint is a ledger-wide mixture, not a local composition. Under fluid law 2 (run 11) each body carries its own blood share (0.230 after haemostasis, 0.052 after the irrigation tail), but the readiness `visibleReturn` criterion still uses the ledger-wide tint; liquid under the corticotomy's overhang is beyond Frazier reach, so irrigation adds faster than suction removes (177 → 956 mm³ over the tail). |
| 5. Functional harm and stimulation | Partly closed | Accounting only; the stimulation response law has no confirmed source, and RL weights are unchanged. Run 10 records tract-membership removal per stage (arcuate estimate 503 mm³ inside the lesion, 13 outside; estimated, function UNKNOWN). |
| 6. Full procedure on an acquired head | Partly closed | One host only; arachnoid is display-only; the cortex is drawn about 2.0 mm (p95) from the engine surface because of 1 mm grid registration. |
| 7. Instruments | Partly closed | The debulking rate (94 mm³ per simulated minute) is assumed; straight tools through a small corticotomy leave most of the extent unreachable: run 10 stopped at 23.5 percent after extending the corridor to the edge of the opened dura (11.5 mm). Run 11 under the removal field (no over-reach: 0.99–1.00 removed per swept, nothing beyond tip plus 0.5 mm) stopped at the same place with 23.0 percent; the binding limit on extent is straight-tool exposure, not the removal law. |
| 8. Interaction and speed | **Blocking** | The engine runs about 7 times slower than simulated time and the cost grows with depth. See [engine speed](#engine-speed-handoff). |

## Continue in this order

### 0. Prerequisite: engine speed

Do not resume the operation until a cold verification of the 1,897-action
recording is practical. The owner's targets are a full cold verification under
15 minutes, an authenticated checkpoint reopen under 10 seconds at the bridge,
and 5–10 times on the dominant bottlenecks, with identical state ids and no
loss of physical fidelity. The evidence and tools are in
[engine speed](#engine-speed-handoff).

### 1. Second engine batch for closure (done November 30; closure refused)

**Outcome.** Implemented as specified (commits `bddf7077`, `32a2bd55`,
`a6d7e1e2`) and run from `run8/stage-5-controlled` (run 10, see
[where the operation stands](#where-the-operation-stands)). The resection ended
at action 1,741 on the no-admissible-line rule after one extent stage and two
recorded corticotomy extensions; three guarded revision-2 records then refused
closure. How it is built:

- A readiness window is an `inspect` carrying `closureReadiness: {revision: 2,
  viewDirectionRas}` (the engine routes that field to the readiness module, so
  no engine file changed). At both ends the engine records which **wall cells**
  (occupied, face-adjacent to the vacated cavity) are seen: a ray from each
  exposed face, only from in front of it, through vacated cells until it leaves
  the grid, crossing the aim plane inside the field disc, clear of hardware and
  of opaque liquid. The record unions up to four pairs bound to one digest;
  unseeable wall uses 37 sampled directions within 30° (geometry only).
- Liquid is opaque when its blood-equivalent thickness (thickness times the
  field share) reaches one voxel-equivalent per column, the operator
  observation's law. The share is an upper bound under the ledger's one
  uniform mixture: blood present before keeps at most `exp(-removed / most
  liquid present)` between samples, new and unexplained liquid count as blood.
  A pair fails when gross gain reaches 1 mm³, 0.1 mm³ leaves the view, or the
  visible blood content rises by 0.1 mm³.
- **Revision-2 defect, fixed in revision 3.** Revision 2 lets a sightline pass
  a retained lining (it hides the tissue beneath, not the sightline above) but
  never removes the lined wall cells from the seen set and reports no lined
  count, so covered, possibly bleeding wall counts as seen in `fieldVisible`
  and `wallSeenFraction`. Run 10's records (actions 2,144, 2,276 and 2,346; linings
  of 1,676 and 721 mm²) were taken under it; they refused on other criteria
  and keep replaying to their ids, so revision 2 is unchanged. Revision 3
  (`closureReadiness: {revision: 3, ...}` on the windows and the record; a
  record consumes only windows of its own revision) does not see a wall cell
  whose source cell is under a retained lining or a placed patty
  (`coveredCells`), reports it as `coveredWallCells` with the bed beneath
  UNKNOWN, and counts it against the 0.90 coverage exactly as unseen wall.
  `scripts/host_staged_operation.py` requests revision 3 for new runs
  (`READINESS_REVISION`). Under revision 3 a lined cavity cannot pass on the
  axial and angled views alone: the lining has to come out of the seen field
  or the bed under it has to be judged by another observation.
- The driver resumes a package from its embedded state in process (`--direct`,
  2.7 s) and writes bridge-format packages on the same branch; the bench
  re-executes them. Not done: the field-cover refusals that reject an injuring
  delivery are in `surgical_field_dressing.py` and `surgical_cavity_lining.py`
  (outside this batch's files) and remain.

Decisions already taken by the lead, with their reasons:

- **Angled views count toward readiness.** A surgeon inspects an undercut by
  re-angling the microscope; excluding the cavity under the dural margin would
  hide the place bleeding collects. In `surgical_closure_readiness.py`,
  generalise the axial column test to visibility along a declared microscope
  direction (ray through vacated cells only). A record accumulates matched
  window pairs from up to four directions within 30° of the entry normal
  (assumed-research), bound to one state digest; coverage applies to the union.
  Wall no admissible direction can see is listed as `unseeableWallCells`, capped
  at 2 percent of wall cells and named in the debrief.
- **The standard is clear irrigation, not a dry cavity.** A column under liquid
  is assessable when the liquid over it is clear by the occlusion law the
  operator observation already uses, and the pair fails if the visible liquid's
  blood content or level rises. The fluid ledger has one field-wide mixture; use
  it as a field-wide tint and say so. Irrigant counters are in
  `surgical_effects.py` and `surgical_cusa_v4.py`.
- **A closed sector stops work in that sector only.** Resume the resection from
  `run8/stage-5-controlled.ressectionlab` (action 1,513, before the stop;
  `resume_index` accepts it). End when no admissible line opens at least
  12 mm³ of planned extent, when every sector with remaining extent is closed,
  on vascular risk or uncontrolled bleeding, or when a budget of 14 extent
  stages is spent (recorded as `declared-budget-spent`). Take thin septa first.
  If straight-tool access ends early with most of the extent left, extend the
  corticotomy within the planned entry zone and record the decision.
- **Tail.** Irrigate until clear as a bounded loop, lining and patty as before,
  readiness with the axial pair first and angled pairs only for wall it cannot
  see, then closure. Do not loosen the readiness law to pass it.

Files: `scripts/host_staged_operation.py` (`extent_stages`, the closure
readiness stage), `src/resectionlab/surgical_closure_readiness.py`,
`src/resectionlab/surgical_resection_assessment.py`.

Open items from the independent code review of November 29 that were recorded
and not fixed: the operator's exact-segmentation planning (gap 2 above), the
canned note that remains in the recording at action 376, and the field-cover
refusals that reject an injuring delivery instead of recording the injury.

### 2. Display defects, using the frozen-state workflow

Renderer work no longer needs a replay (see
[the workflow](#fast-renderer-workflow)). Still wrong on the stage 4 states
(actions 1,243 wet and 1,309 controlled):

- **Pool optics.** Redrawn on November 30 from the recorded state: Beer–Lambert
  transmission over the liquid thickness the engine records per column (zero at
  the contact line) and the turbid mixture's backscatter. Pass 3: the lamp is
  taken 4° off the viewing axis (assumed) and its image is a small Gaussian spot
  tone-mapped to a bounded peak, screen-blended; backscatter and reflection
  follow the wall's depth law, so a deep pool is dark red. No pool pixel is
  saturated in any of the 26 pool stills (before: up to 17 %, regions 2.8 mm
  across). Still wrong: the deep pool now reads dark and mottled where its
  recorded column depth varies over the olive-grey tumour wall beneath, and
  red stair-stepped blocks remain where pool cells lie outside the sheet's
  top-layer footprint (drawn as free liquid).
- **Open-order race.** Fixed: when the source surfaces arrived after the state,
  bed ooze beads and a white free-field lattice were drawn instead of the pool
  (3 of 29 studio opens); 56 opens after the fix showed none. Two opens still
  differed from their reopen by at most 17 levels in the cavity (cause open).
- **White disc mid-cavity.** Fixed: free liquid is tinted by the ledger share
  and cells under a pool sheet are not drawn again. Every recorded pool of 2
  cells or more is now a sheet over its own face-connected cells (the 4-cell
  pool at action 1,577 included). The stair-stepped red block there is not
  that pool: it is big-pool cells outside the sheet's footprint (above).
- **Cut-wall material (November 30, material pass).** The wall is coloured by the
  tissue at the cut (smoothed, sharpened labels; ~0.4 mm boundaries) and lit by the
  lamp alone in its white; depth acts only by the lamp's inverse square. The "grey
  rectangle" and the olive/khaki blobs were white matter and the tumour core under
  cyan fill light, a depth multiplier, a per-channel finish grain and a broad grey
  sheen; all removed. Still wrong: surfaces smoother than an aspirated bed, tumour
  core bands read too red, white matter still a little putty-like at grazing angles.
- **Pale capsules at the mouth.** Fixed: pia 1–3 mm over a sulcal gap above wholly
  removed tumour, never reached by the open space over the cut; the opening now
  reaches the pia. Torn pia: recorded laceration is drawn on the newly exposed wall
  as a ragged dark-red margin.
- **Terraces on the lower wall.** Engine geometry: cells removed whole before the
  removal field was declared (1 mm boxes). A field-gradient shading normal softens
  the terraces. Starting the field before first CUSA contact avoids the older
  whole-cell CUSA geometry. On frozen action 1,680, the fourth deep-wall test
  rejected all 824 proposed local repairs before geometry verification. It required
  the stock and proposed phases to agree across the transition and kept the pial
  and fine-edit collars fixed. Admitting a repair also requires the full
  bidirectional 0.4 mm distance check. See
  `qc/engine-continuation-20261201/legacy-terrace/deep-seam-v4/deep-seam-receipt.json`
  on the [optional drive](local-storage-ledger.md).
- **Cut-wall finish at the CUSA focus (December 1).** Fine relief follows the displayed wall as the scope moves.
  The material weights set its amplitude, reflectance and roughness. The removed procedural capillary blush
  leaves the recorded films and injury marks as the sources of blood tint. Compared with the previous shader,
  the pale sidewall shows finer neutral detail and the wet reflections read separately from the tissue sheen.
  The 12 mm and 45° views of frozen action 1,752 at 1440 × 900 and 1050 × 720 have identical position, normal,
  index, label-weight and tint buffers. All changed pixels lie within the measured wall and projected liquid
  bounds. A higher threshold for the wall-mask image excludes 11 one-level pixels across both oblique frames.
  CUSA-view median elapsed GPU queries were 31.1 → 31.2 ms and 31.4 → 30.4 ms, respectively. See the captures,
  masks and audit at `qc/engine-continuation-20261201/cut-wall/` on the [optional drive](local-storage-ledger.md).
- **Cut-wall injury and sheen (December 3).** On the sub-cell wall the injury
  texture is sampled in source coordinates before deformation. Contusion reads
  toward retained tissue and laceration toward removed tissue. Mark eligibility is
  checked against the accepted removal set, so tissue taken by a later operation
  does not keep a contusion mark. Fine neutral relief varies with the labeled
  tissue. The same relief breaks up the existing liquid reflection. Colour and
  relief are illustrative. White-light resection footage shows small moving glints
  across the wet, uneven bed, with a darker controlled recess at 6:10.
  [Schupper et al., operative footage](https://stream.cadmore.media/r10.3171/2021.10.FOCVID21174).
  On frozen action 1,752, both sizes and camera angles matched all wall buffers and
  the injury texture exactly. No pixels changed outside the measured wall and
  projected liquid support. The 12 mm view gained finer neutral shading at both
  sizes. The oblique view shows separated glints and a more distinct red margin
  where the ledger records torn tissue. Disabling wall injury in the compact
  oblique shader changed 5,283 pixels by more than six 8-bit levels in the new
  finish, compared with 4,130 in the old one. Full-frame GPU query medians for
  1440 × 900 were 29.0 → 30.2 ms (12 mm) and 30.3 → 31.7 ms (oblique). At
  1050 × 720 they were 27.1 → 30.2 ms and 31.8 → 30.0 ms. The wall remains smoother
  than the filmed bed, and coarse deep terraces remain visible. Stills, mask
  captures, controls and audit are at `qc/engine-continuation-20261203/cut-wall/`
  on the [optional drive](local-storage-ledger.md).
- **Liquid under the hydrostatic law, finish pass (November 30).** The dark rectangles in the round sulcal
  domes were liquid in whole engine cells outside the removal field (bodies of 1–5 cells), drawn as a plane
  clipped to cell faces and darkened by a march through the cells; a body is now a smooth domain (cells dilated
  1 mm and filtered, thinning over about 1 mm where it ends in open space), cut by the drawn cavity wall and by
  depth; bodies of a few drops are wall films. The lower basin of a spilling body (`subLevelMm`) was never drawn:
  at 1,680 and 1,991 that is most of the liquid, so the wet and controlled stills now differ (a full dark pool
  against small deep pockets in a lined cavity). The peach oval at 1,991 was `hemostat-6`, a lining recorded over
  1,493 wall cells, drawn as a 1.25 mm ellipsoid; it is now a thin sheet on the wall over its footprint. Isolated
  drops of the legacy law (the red disc beside the CUSA) are wall films in the ordinary microscope (not yet seen
  in a live legacy run). Still wrong: the straight edge at the lower boundary at 1,629 is not liquid (unchanged
  with the liquid redrawn and the vacancy clip off) and is not fixed; the lining reads smooth and waxy at this
  magnification (its knit fades out); fresh blood at inflow cells is a uniform bright patch at 45°; no lamp glint
  is visible on a level surface in the stills (the flat-surface glint falls about 11 mm off the axis, outside the
  liquid). The live carving strip (tip camera) records 7.4 mm³
  removed in a 2 s advance, but at the saved state the tunnel point lies about 10 mm under the pool: nothing is
  seen receding.
- **Liquid contact with the displaced wall (December 1).** The shader now samples the cavity through the inverse
  of the wall's displayed brain shift. The frozen action 1,680 body was vacant in the working grid across all
  1,339 wet cells. It held 733.90 mm³ over source IDs marked removed and 562.73 mm³ over labelled, unremoved
  source coordinates now vacant in the working grid. Sampling the cut at 64 points per wet cell and weighting by its recorded
  fill increased overlap from 698.25 to 1,152.45 mm³ of 1,296.63 mm³. The 144.18 mm³ residual still disagrees with
  the continuous wall. The top view showed contact glints aligned with the upper pockets, while the 45° view
  kept the exposed cut visible. Matched captures at 1440 × 900 and 1050 × 720 had zero changed pixels outside the
  projected liquid support with a 12-pixel lens and antialiasing margin. Full-frame elapsed GPU queries at 45°
  gave medians of 31.3 → 31.5 ms and 31.9 → 32.6 ms respectively. Plans and audit are under
  `qc/engine-continuation-20261201/liquid/` on the [optional drive](local-storage-ledger.md).
  At 4:20–4:56 in the exoscope recording, small bright reflections break across the uneven wet tissue. At 6:07,
  the controlled cavity has a dark recess and wet tissue around its edge. The simulation's aligned highlights
  follow the pocket walls, with a smoother bed and a largely uniform deep pool in the wet state.
  [Schupper et al., operative footage](https://stream.cadmore.media/r10.3171/2021.10.FOCVID21174).
  Medivis demonstrates registered anatomical geometry in its cranial navigation workflow. The published Doom Eternal
  water pipeline provides a graphics reference for locating the liquid surface with camera depth and separating its
  shading from geometry. [Medivis cranial navigation](https://www.medivis.com/navigation/cranial) ·
  [id Software, SIGGRAPH 2020](https://advances.realtimerendering.com/s2020/RenderingDoomEternal.pdf#page=59).
- **Pool under the hydrostatic law.** Now drawn as each body's level surface
  (`liquidLevel.ts`): a level change is a uniform, the surface ends on the drawn
  wall along the cavity field, Beer–Lambert of the body's own share through its
  cells, whole blood at recorded inflow cells, a soft bounded lamp sheen and a
  darker contact line. On the settled a1243 bundle (one body, 14 % blood, full to
  the mouth) the lake reads as a liquid surface with a sheen gradient and a
  translucent shallow margin over the submerged wall; 0 % saturated pixels in the
  pool. Still wrong: the deep lake is a uniform dark crimson (nothing in the record
  varies under 2 mm of 14 % blood), the sheen is a broad gradient rather than a
  crisp lamp image, and no live state under the law can be shown yet (a state
  whose last action is the law's configure has no viewable `fluidBodiesV2`).
- **The pial junction.** On the isolated source geometry at action 1,680, the
  nearest pial vertex was a poor cut limit where its tangent plane missed the actual
  registered triangle. The removal-field wall now uses the triangle distance for its
  existing 2.5-cell pial band. At the 1,270 paired near-pia wall-edge crossings,
  distance to the triangulated pia fell from 0.043 to 0.007 mm at p95, with identical
  cut-wall vertices and scalar fields. Matched oblique 12 mm microscope captures at
  1440 × 900 and 1050 × 720 showed smaller rim slivers and preserved the coarse
  ledges. The worker benchmark on eight changed chunks measured 22–27 ms more
  attribute work for the triangle distance. The liquid discrepancy is deeper in the
  cavity. An isolated reconstruction placed 141.74 of 144.30 residual mm³ at least
  5 mm from the pia. Rounding at the pre-field whole-cell cut and the difference
  between raster vacancy and continuously displaced tissue remain evidence limits.
  See the isolated geometry and receipts at `qc/engine-continuation-20261201/junction/`
  on the [optional drive](local-storage-ledger.md).
- **Earlier passes.** The burr hole joins the rim as a pointed notch (the
  engine records no perforator circle). The lifted flap edge is not yet checked in stills.
- Wet and controlled stills must be distinguishable without captions before any
  film is made. Not met: after pass 3 they differ less (top view: 4.1 % of
  pixels by more than 10 levels, 6.9 % after pass 2), because the darker pool
  compresses the difference. The bundles explain why: 1,174 of the 1,184
  active sites at action 1,243 lie under the pool's free surface (median
  11.5 mm deep), where the uniformly mixed 13.5 % pool hides them beyond
  about 2 mm; only 10 sites are above it and draw rivulets to the pool level.
  The engine records no local composition or flow in the pool, so fresh blood
  welling from a submerged site cannot be drawn from recorded state.
- **Cavity wall reading.** Pass 3 shading (wrap, ambient from the mouth,
  warm floor); vertex positions unchanged. At 45° the steep near wall is now
  dark brown instead of a grey specular wash: orientation reads, tissue
  identity is lost there (too dark).
- **Cavity wall under the removal field.** Done November 30 (`removalFieldWall.ts`): a state with
  `removalFieldV1` draws its wall from the field's sub-samples (p95 0.13 mm from the collision surface where
  the field carved). Still wrong there: the part of the cavity removed before the field was declared is
  1 mm cell boxes in the engine and is drawn smoothed (p95 0.35, max 0.57 mm off its collision surface);
  white free-liquid discs show on the pool in the top view. Wall updates run in a worker (deferred admission
  tier): 76 / 147 ms per changed step on the 58-step fork, pending window 118 / 139 ms live on a held CUSA
  advance; the 30 ms target is not met (band distance transform and blur 40 %, tissue attributes 17 %,
  chunk meshing 15 %, whole-cell blend 12 %).
- **The 1 mm cell fallback.** The operative view draws engine cells when the source-surface asset is
  missing, refused (another working grid, a construction error) or not yet built; the first two now carry
  the "Source surfaces unavailable" notice. Layers the asset does not replace (deep grey matter,
  cerebellum, brainstem) are still drawn from cells when a cavity exposes them.

### 3. Final verification, once

Exact independent replay, cold and warm reopen, hidden-app inspection at
1440 × 900 and 1050 × 720, the latency gate on a quiet machine, films at both
sizes, a fresh attending-neurosurgeon review, the surgeon packet, drive
timeline entry, and the gap ledger with the owner's acceptance decisions.

## Engine speed handoff

**Cost model** (recorded live times of the 1,897 actions and cold-replay times
of positions 1–1,670; tables in
`testcases/outputs/surgical-realism-20261129/perf/`):

- Live total 4.85 h, median 4.67 s per action, p95 38.4 s. Cold replay is about
  0.75 of live. Mean cost per action rises from 0.8 s (actions 1–100) to 14.7 s
  (1,301–1,400) and 27.4 s (1,601–1,700).
- Cost follows the number of substeps and the state present, not simulated
  time. Substeps per segment are `max(ceil((distance + 40·angle) / 0.333 mm),
  ceil(duration / 0.1 s))` (`surgical_engine.py`, near line 1355): a 50 mm
  withdrawal is about 150 substeps at about 0.9 s each, a 30 s hold is 300
  substeps at about 0.22 s each. Every action also carries a fixed 4–6 s.
- Eight action kinds hold 77 percent of live time: Frazier withdrawals
  (15.6 percent, median 62 s), fragmenting CUSA (15.2), suction-only CUSA
  (14.4), tamponade holds (10.5), CUSA moves (7.2), Frazier moves (6.7), CUSA
  withdrawals (5.0), Frazier inspections (2.6). The single costliest action is
  parking the idle assistant: 1.5 simulated seconds at 134–244 s of wall time.
- Correlation with wall time is weak for any single quantity (action index
  0.37, removed volume 0.36, fluid present 0.35, simulated seconds 0.31); the
  action kind dominates.

**Ranked hotspots** (from code reading and state measurements; none confirmed
by a function-level profile on the real case):

1. Rollback copy every substep (`surgical_engine.py`, `_microstep_checkpoint`).
   Most of it was the append-only `observations` list, and from about action
   1,800 the state exceeded the native copier's budget, so every substep fell
   back to Python deepcopy (89 percent of the E profile). Batch 1 (below)
   shares the append-only ledgers with the live state.
2. Occupancy rebuilt every substep (`surgical_engine.py` lines 786–831,
   `surgical_brain_shift.py` `occupancy`). The key includes the deformation,
   which changes each substep. Build incrementally; a whole-substep C++
   candidate.
3. Per-substep field work (`surgical_effects.py` `tick_fields`). The profile
   showed scalar shifted-occupancy lookups and NumPy neighbour generation in
   the overflow pass, not the bleeding model (dressing cover and ooze scan were
   under 1 percent in B, D and E). Batch 2 (November 30) batched those lookups
   and shortened the overflow and posture-relaxation passes; see below. What
   remains is O(fluid cells) Python per substep, the candidate for a resident
   C++ field stage.
4. Collision checks against placed objects every substep
   (`surgical_operative_exposure.py` `check_motion`,
   `surgical_field_dressing.py` `check_loaded_step`). Cache object envelopes per
   deformation revision. This is the likely cause of 45–90 s forceps actions
   once a patty or lining is placed.
5. Fixed cost per action: measured on the 1,807 state at 42 ms per state id,
   73 ms per transition clone and 32 ms for `metrics()`, so under 1 percent of a
   late action; batch 1 cut the first two. The "fixed 4–6 s" per action above
   is the substep floor `ceil(duration / 0.1 s)`, not bookkeeping.
6. `view()` and `observe()` deep-copy observations (live runs only).

**Batch 2: field tick and occupancy lookups (November 30).** The overflow pass
visits only cells over capacity (plus later cells that received fluid), in
the original order, with stride neighbours and one batched occupancy query
per substep; posture relaxation decides its choices in arrays; the exposed
patch uses stride neighbours; a shifted occupancy that has answered a grid's
worth of cells keeps its whole value array. Every original stays selectable
with `RESECTIONLAB_REFERENCE_PATHS=fields,occupancy-lookup,fluid-relax,exposed-patch`
(`src/resectionlab/reference_paths.py`), and `tests/test_surgical_field_tick_speed.py`
compares the two paths substep by substep, on generated scenes and on the
real checkpoints. Benchmarks on the same workloads (outputs in
`testcases/outputs/engine-speed-20261130/batch2/`; the tree also held the
concurrent engine-core work, so "reference" switches only these paths back):

| Workload | Baseline | Batch 2 paths on reference | After | Simulated s per wall s |
| --- | ---: | ---: | ---: | ---: |
| B debulk, 15 actions from 1,184 | 60.6 s | not run | 24.0 s | 0.58 → 1.45 |
| C field, 15 from 1,243 | 58.5 s | 57.5 s | 15.3 s | 0.11 → 0.43 |
| D late park, 15 from 1,513 | 237.2 s | 209.5 s | 42.2 s | 0.047 → 0.26 |
| E haemostasis, 9 from 1,807 | 103.5 s | not run | 14.6 s | 0.040 → 0.28 |

All 54 recorded state ids matched; peak RSS stayed at 660–715 MB. In the D
profile after both batches (64 s), the field tick is 31 percent (overflow pass
16, posture relaxation 11); `touched` 19, the lattice tick 18, the rollback
checkpoint 11 and the occupancy cache key 10 percent. The shifted occupancy
rebuild (`surgical_brain_shift.py` `occupancy`) is described under batch 3a.

**Batch 3a: lattice tick, CUSA contact search, scene metadata (November 30).**
The lattice tick keeps its removed, cut-bond, material and node-key views
while their sources are provably unchanged and writes its maps from one
`tolist()` per array; a CUSA contact search asks `touched` once per point
(not twice) and shares each lumen section's wall geometry across its
bisection (`surgical_vessel_lumen.unchanged_state`); the free-cell and
shifted `material_ids` lookups read occupancy in one batched call; and
`require_cache_source` proves unchanged scene metadata from a marshal encoding
before falling back to the digest. Originals:
`RESECTIONLAB_REFERENCE_PATHS=lattice-tick,cusa-contacts,material-ids,scene-metadata`;
`tests/test_surgical_engine_speed_batch3a.py` holds the dual-run and
checkpoint tests. Outputs in `testcases/outputs/engine-speed-20261130/batch3a/`
(`summary.py`); the tree again held concurrent engine-core work, so "paths on
reference" switches only these paths back:

| Workload | Batch 2 | Batch 3a paths on reference | After | Simulated s per wall s |
| --- | ---: | ---: | ---: | ---: |
| A early, 120 from source | 78.8 s (baseline) | 72.7 s | 67.0 s | 2.13 → 2.51 |
| B debulk | 24.0 s | 22.6 s | 18.1 s | 1.45 → 1.93 |
| C field | 15.3 s | not run | 13.0 s | 0.43 → 0.50 |
| D late park | 42.2 s | 39.4 s | 35.2 s | 0.26 → 0.32 |
| E haemostasis | 14.6 s | not run | 11.8 s | 0.28 → 0.35 |

All 174 recorded state ids matched. Profiles after batch 3a: D (55 s) field
tick 34 percent (overflow 18, relaxation 12), `touched` 20, lattice tick 12,
rollback checkpoint 11, engine occupancy key and rebuild 11, cell-cover query
6; B (26 s) field tick 28, engine occupancy 24 (the shifted rebuild 19 of it,
mostly reached from `_free_cell`), lattice tick 20, `touched` 20, contact
search 9. The shifted rebuild costs about 21 ms on the real state: roughly
5,600 local soft pairs and 23,000 exposure-body pairs, of which the Python
loops are about 10 ms and the rest is `exposure.moved`, set updates and the
owner's sorted arrays. A vectorised rebuild that kept the loops' exception
and insertion order measured 25 ms, so it was not kept; the gain must come
from not rebuilding (a revision key in `SurgicalEngine.occupancy`) or from
caching each body's moved pairs by pose.

**Batch 1: engine bookkeeping (November 30).** The substep rollback shares
`observations`, `injuryV1.events` and `navigationV1.readings` with the live
state and restores exactly the entries they held; the state id is encoded by
the native writer in chunks (each field, each observation entry) and hashed
once, with the reference path for anything unusual; the verified-cache writer
reuses the step's id; the transition clone shares those ledgers' entries in
new lists; the exposure body map is built once per scene. Reference names:
`rollback,digest,shared-observations` (`tests/test_surgical_engine_speed_batch1.py`
forces mid-stroke rollbacks and compares both paths). Benchmarks ran on one
isolated copy of the source (other agents' uncommitted files at `HEAD`),
reference names on and off (outputs in
`testcases/outputs/engine-speed-20261130/batch1/`):

| Workload | Reference | Batch 1 | Max action | Simulated s per wall s |
| --- | ---: | ---: | ---: | ---: |
| A early, 120 from source | 73.0 s | 73.3 s | 3.2 → 3.0 s | 2.30 → 2.29 |
| B debulk, 15 from 1,184 | 33.3 s | 23.9 s | 6.0 → 3.5 s | 1.05 → 1.46 |
| C field, 15 from 1,243 | 23.2 s | 15.6 s | 7.7 → 4.8 s | 0.28 → 0.42 |
| D late park, 15 from 1,513 | 88.7 s | 45.3 s | 39.2 → 20.2 s | 0.13 → 0.24 |
| E haemostasis, 9 from 1,807 | 103.2 s | 13.3 s | 38.7 → 4.4 s | 0.040 → 0.31 |

All recorded ids matched; peak RSS 680–720 MB. On the 1,807 state (221,105
items, 178,484 of them observations): substep checkpoint 118 → 2 ms,
transition clone 73 → 2 ms, state id 42 → 26 ms; `clone()` stays 79–104 ms
(it detaches every entry), `fresh()` about 70 ms and a fork from scratch
about 175 ms. Caching `metrics()` showed no gain and was not kept.

**Tools that exist and are tested:**

- `scripts/engine_segment_bench.py PACKAGE (--count K [--start N] | --segments
  S:K,...) [--from source|checkpoint|cache] [--cache ROOT] [--profile OUT.prof]`
  re-executes recorded actions, times each and exits 1 on any state id that
  differs from the recording. This is the correctness oracle for every
  optimisation.
- `scripts/verified_cache_status.py PACKAGE --cache DIR` reports hit or miss and
  why, without replaying.
- `scripts/dev_job.py run --name N --kind replay|capture|test -- CMD` allows one
  expensive job at a time and keeps `testcases/outputs/dev-jobs/status.jsonl`;
  `dev_job.py status` prints the table.
- `scripts/segmented_verify.py` and `scripts/bridge_warm_open.py`: see
  [verifying and reopening](#verifying-and-reopening-the-recording).

**First experiments** (with `P=testcases/outputs/surgical-realism-20261129/operation`).
No cache entry exists, so start segments from saved checkpoints, which load in
about 3 s. `--from checkpoint` needs a checkpoint on the same branch whose
action count equals `--start`: `run8/stage-4-wet` (1,243), `stage-4-controlled`
(1,309), `resection-stage-4` (1,374), `stage-5-wet` (1,392),
`stage-5-controlled` (1,513), `resected` (1,577) and `run9/haemostasis` (1,807).
This command was run at the pause and reproduced both recorded state ids
(1.0 s and 26.3 s for the two actions):

```bash
.venv/bin/python scripts/engine_segment_bench.py $P/run9/last-accepted.ressectionlab --from checkpoint --checkpoint $P/run8/resection-stage-4.ressectionlab --start 1374 --count 2
```

Baselines with profiles for late resection, field control and the closure
windows (add `--profile OUT.prof --json OUT.json`; run one at a time through
`dev_job.py`):

```bash
.venv/bin/python scripts/engine_segment_bench.py $P/run9/last-accepted.ressectionlab --from checkpoint --checkpoint $P/run8/stage-5-controlled.ressectionlab --start 1513 --count 12 --profile testcases/outputs/surgical-realism-20261129/perf/base-1513.prof
```

```bash
.venv/bin/python scripts/engine_segment_bench.py $P/run9/last-accepted.ressectionlab --from checkpoint --checkpoint $P/run9/haemostasis.ressectionlab --start 1807 --count 9 --profile testcases/outputs/surgical-realism-20261129/perf/base-1807.prof
```

The costliest single action, parking the assistant, is at position 1,671 and
has no checkpoint beside it; reach it with `--from checkpoint --checkpoint
$P/run8/resected.ressectionlab --start 1577 --count 95` or after a sealed entry
exists (`--from cache --cache $P/bridge-cache --start 1670 --count 1`).

The cache-resume batch, `segmented_verify.py`, `replay_publish_profile.py`
and `cache_probe.py` that were prepared at the pause were superseded on
November 30 by the verifier below and removed from `perf/handoff/`. The
prepared narrowing of the fingerprint to the engine's import closure was not
applied (below).

### Verifying and reopening the recording

`scripts/segmented_verify.py` (module `surgical_segmented_verification.py`)
verifies a recording under the checkout's code in up to five processes and
seals it as an ordinary signed entry, so the bridge then opens it warm. It is
one heavy job: run it through `dev_job.py`.

**The proof.** Segment 0 starts from intact anatomy, or from the longest sealed
head of this implementation. Segment i > 0 starts from a snapshot whose state
digest must equal the recorded id at its position (a snapshot that does not is
rejected). Sources are, in order of preference: an entry sealed under other
code (every position, exact history), a compact snapshot, a saved checkpoint
package, a states file. Each segment replays with the step loop of
`SurgicalEngine.restore` (same legacy-guard flags) and must reproduce every
recorded id on the way, including its end. The parent then requires at each
seam: equal state ids; equal insertion-order digests (the id sorts keys, the
engine iterates dicts in insertion order); an end state of exact JSON types
with no shared containers, so the JSON-loaded start is the same Python value
(a NumPy scalar is rejected unless its path has a justified entry in
`NUMPY_FLOAT64_ALLOWLIST`, which is empty: a sequential replay holding float64
where a JSON-rebuilt segment holds float could branch differently at the
exact-type gates `type(x) is float` in `surgical_world_state` and
`surgical_effects`; the one such path the operation had,
`operativeExposureV1/objects/*/surfaceOffsetMm`, is now written as a built-in
float with the same IEEE value and the same id; history-row digests still
accept float64, since transitions read only their logged fields); and one
overlap action past the seam, replayed
by the earlier segment with its warm process caches, giving the later
segment's id. History rows before a segment are seed rows: every field a
transition reads is logged, a field the source lacks stops the segment, and
each logged value must equal, type for type, the row the earlier segment
replayed. All workers must report the parent's fingerprint, which is checked
again before sealing. Only then is the whole record sealed
(`segmented-canonical-replay`), with `proof-ENTRY.json` beside the entry
(segments, sources, positions, ids, seconds per action, RSS, fingerprint); its
SHA-256 is in the signed manifest.

**State outside the id.** An engine rebuilt from (state, actions, history)
differs from the one that computed the state only in attributes that are
memos or per-step scratch. A replayed CTRL_1277 engine at position 80 holds
`_occupancy_cache`, `_removed_ids_proof`, `_lattice_removed_view`,
`_lattice_node_keys` (content-validated memos: each is reused only when its
key equals the current list or ids), `_patient_position_patch_signature` (a
memo whose signature covers every input of the patch, whose recomputation
reproduces the stored patch), `_drill_step_powers` (reset at every step
boundary), `_cell_cover_cache` and the native resident owner (keyed by
content; the native path is off during replay because the loop sets
`_restoring_legacy_guard_partial`), and `_legacy_guard_partial_actions` (not
read while that flag is set). Actions are the record's. History is read by
transitions: `metrics()` reads every row's `status` and `reason`, which is why
seed rows exist; on the 459-action package those were the only fields read.
No engine module draws from a global RNG or clock. Evidence: 30 actions from a
JSON-rebuilt engine at position 80 matched a continuous replay in ids and
history rows, and every seam's overlap action matched.

**Partial sealing, resume and edits.** Segment 0 seals a head
(`canonical-replay-partial`) every `--seal-every` actions (100) and keeps only
the longest; a later run resumes there. A run with no head of this
implementation stops with the reason and the modules changed since entries of
other code, unless `--allow-cold`. Every action a stamp of
`src/resectionlab/*.py` (names, sizes, times) is compared; on a change the
fingerprint is recomputed, and if it differs the run stops at that action with
the changed modules, keeping the sealed head. The fingerprint was not narrowed
to the engine's import closure: the closure, which includes function-level
imports, reaches both bridges and 317 of 428 modules, and an import-time patch
from a module outside it into a closure module that is not code-hashed, or a
computed `import_module` name, would go unseen. Early stopping removes the
cost of the hazard instead.

The implementation fingerprint also covers the loaded pial and flat-tip contact
laws, material boundary, Hex8 revisions 3 and 4, and the vessel and membrane
coupling code. It binds NumPy linear algebra and SciPy sparse solver binaries.
The optional world-tick and flat-tip adapters check the loaded binary, build
receipt and selected entry points. With the same verified build and runtime, an
immutable source export and the primary checkout share the cache identity.

**Snapshots.** Every segment writes a gzip snapshot (state, id, action-prefix
digest and the exact history rows it holds) every `--snapshot-every` actions
(50) to `ROOT/snapshots`, and a followed live engine in the bridge does the
same (`session.surgical_snapshot_every`, `RESSECTIONLAB_SEGMENT_SNAPSHOT_EVERY`;
0 disables), so every later recording can be verified in even segments.
Snapshots are untrusted inputs: a verifier admits one only through the checks
above.

**Measured on `replay-06/complete` (459 actions, November 30)**, outputs in
`testcases/outputs/segmented-verification-20261130/` (78 MB):

| Run | Wall | Peak RSS |
| --- | ---: | ---: |
| Sequential cold (one segment, live time 21.9 min) | 768 s | 645 MB |
| 5 segments from the sequential run's snapshots, cut on recorded live time | 205 s | 2,603 MB total |
| 5 segments re-verifying after a code change, from the older entry, cut on measured seconds | 157 s (segments 141–150 s) | 2,681 MB total |
| Warm bridge open (`bridge_warm_open.py`, fresh process each) | 4.89, 4.98, 5.24 s (median 4.98; 5.8 s with imports) | 773–834 MB |

All 459 ids reproduced in every run. Snapshots with full history were 28–317 KB
each; the sealed entry is 25 MB. The first segmented run stopped at its first
seam on the float64 above; nothing was sealed but its head at 150, as
designed. A warm open had spent 1.9 s hard-linking the entry for the live
writer; that now happens at the first save.

**The 1,897-action recording.** The first verification starts from intact
anatomy. Its receipt (`run9/last-accepted.json`) carries a state ID at every
position and the `status` and `reason` needed to seed history at each seam.
The eight local checkpoint packages start at action 1,184. The retired
November 29 archive also holds exact prefixes at 374, 730, 736, 1,047,
1,090 and 1,178. Their selected branches have the same scene, every action
through the checkpoint and the recorded ID at the checkpoint. Restore just
those packages to a scratch directory to give the verifier more cut points.
The local-only estimate was 35–55 minutes and 3.5–4 GB of total process RSS.
The archived prefixes permit a shorter first segment. The 230 actions from
1,577 to 1,807 have 78 minutes of recorded live time and no known intermediate
checkpoint. Measure the cold gate with one run and an empty cache. The active
cache needs a filesystem that supports hard links, such as APFS. Use the HDD
for the archive and the sealed evidence tar.

On December 1 an empty-cache attempt on HDD-backed APFS exceeded the 15-minute
target. Four checkpoint workers reported their end positions. The intact worker
had authenticated positions 0–500 at interruption, 1,768.15 s into the job.
The verifier stopped before assembling those later lanes. The signed head and
the exact same source and binaries were copied to bounded internal APFS
storage. One worker used `--seal-every 250` and reached authenticated position
1,500 in 2,019.81 s. It yielded the replay slot there, with at most one action
in flight. A separate one-worker resume checked all 397 remaining action IDs
and sealed the full proof in 962.15 s of subprocess wall time (1,027.7 MiB
sampled total peak RSS). The two timings measure resumed work.

Three fresh `bridge_warm_open.py` processes had exact cache hits at position
1,897. Their `loadCase` and `inspect` together took 11.75, 11.79 and 11.99 s.
These measurements use the archived `236f5951f09c` engine fingerprint. The
owner's drive holds the sealed proof and frozen source in
`qc/engine-speed-20261130/run9-verification-20261201/run9-resumed-a6ce991ff596da05.tar`.
The same directory holds the separate timing and interruption receipts.
[Archive and readback](local-storage-ledger.md)

A timing run can set `--seal-every 0` to skip periodic head publication while
keeping compact snapshots, overlap checks and the atomic final seal. An
interruption then leaves the original authenticated head as the resume point.
New snapshots can seed seams and still need replay proof.

Once the source and selected binaries are stable, run this from the primary
checkout or run the two verifier scripts from an immutable source export and
keep `dev_job.py` in the primary checkout for the shared lock.

```bash
P=testcases/outputs/surgical-realism-20261129/operation
R=$(mktemp -d)
A='/Volumes/shafrir/old coding projects/RessectionLabData/archive/closed-evidence/surgical-realism-local-outputs-20261130/surgical-realism-20261129-retired.tar'
tar -xf "$A" -C "$R" \
  "$P/replay-07a/last-accepted.ressectionlab" "$P/run/resection-stage-2.ressectionlab" \
  "$P/run6/first-cusa-contact.ressectionlab" "$P/run6/stage-3-wet.ressectionlab" \
  "$P/run6/stage-3-controlled.ressectionlab" "$P/run6/resection-stage-3.ressectionlab"
C=$(mktemp -d)
.venv/bin/python scripts/dev_job.py run --name verify-1897 --kind replay --wait -- \
  .venv/bin/python scripts/segmented_verify.py "$P/run9/last-accepted.ressectionlab" --cache "$C" \
  --workers 5 --allow-cold --max-disk-gb 2 \
  --checkpoint "$R/$P/replay-07a/last-accepted.ressectionlab" \
  --checkpoint "$R/$P/run/resection-stage-2.ressectionlab" \
  --checkpoint "$R/$P/run6/first-cusa-contact.ressectionlab" --checkpoint "$R/$P/run6/stage-3-wet.ressectionlab" \
  --checkpoint "$R/$P/run6/stage-3-controlled.ressectionlab" --checkpoint "$R/$P/run6/resection-stage-3.ressectionlab" \
  --checkpoint "$P/run8/first-cusa-contact.ressectionlab" --checkpoint "$P/run8/stage-4-wet.ressectionlab" \
  --checkpoint "$P/run8/stage-4-controlled.ressectionlab" --checkpoint "$P/run8/resection-stage-4.ressectionlab" \
  --checkpoint "$P/run8/stage-5-wet.ressectionlab" --checkpoint "$P/run8/stage-5-controlled.ressectionlab" \
  --checkpoint "$P/run8/resected.ressectionlab" --checkpoint "$P/run9/haemostasis.ressectionlab" \
  --output "$C/verify-1897-proof.json"
.venv/bin/python scripts/dev_job.py run --name warm-open-1897 --kind replay --wait -- \
  .venv/bin/python scripts/bridge_warm_open.py "$P/run9/last-accepted.ressectionlab" --cache "$C" --repeat 3 \
  --json "$C/warm-open-1897.json"
```

If it stops, keep the same cache path for a retry. An unchanged fingerprint
resumes from its sealed partial head. A changed fingerprint can use the older
head or complete entry as seam input while replaying from intact anatomy.
After the first seal, a re-verification can cut on the measured action times
in its proof. Record the source revision, implementation fingerprint, proof
receipt and all three authenticated bridge timings alongside the archived
cache. A resumed attempt's wall time measures the remaining work.

When the selected cursor is the authenticated branch endpoint, the bridge
uses the state it just admitted and gives the timeline its own history copy.
`RESECTIONLAB_REFERENCE_PATHS=warm-verified-endpoint` restores the endpoint
again through the reference cursor path. Each selection needs a seal under its
own fingerprint. The December 1 warm timings above predate this change.

On December 3, fresh-process profiling of the same signed 1,897-action archive
measured 11.07 s using its original bridge and two authenticated restores. An
isolated cursor adapter reused the first authenticated endpoint in 9.77, 9.82
and 10.18 s, with 3.16–3.31 s spent cloning the newly restored engine for
inspection. The paired ownership probe used that fresh engine directly and
opened in 6.77 s. Both arms used the original archive's implementation
fingerprint and returned the same full display reply digest at action 1,897.

The bridge now inspects a newly restored private engine directly when the
selected cursor is its exact authenticated endpoint. An inspection of an
already committed engine still detaches it because the view can fill mutable
caches. `RESECTIONLAB_REFERENCE_PATHS=warm-verified-inspect-clone` selects the
original copy independently of cursor admission. An isolated snapshot of the
current source (`ed8359006eb1459b…`) replayed the first 12 recorded actions of
the same case from intact anatomy and sealed its own proof. A fresh standard
bridge opened that proof in 3.51 s with one exact authenticated restore at
action 12. The bound profiling receipts and the short proof are under
`qc/engine-continuation-20261203/warm-reopen/` on the owner's data drive.

A separate December 3 source export at `0dc8ed625e3c` authenticated the full
run-9 recording under fingerprint `b58c4e2c7cc4…`. It started from intact
anatomy with no previously sealed head for that fingerprint. Across 24 admitted
APFS waves, every one of the 1,897 actions executed on the pinned engine and
all 1,898 state IDs matched. The December 1 archive supplied 91 candidate seam
starts, each with a checked overlap. The verifier rejected a proposed seam at
1,861 because the closure record shared a list that a JSON round trip could
not preserve. The accepted final run executed the closure segment from 1,840
to the real saved checkpoint in one lane.

Three fresh bridge processes authenticated the new seal at action 1,897.
`loadCase` and `inspect` together took 7.02, 6.99 and 7.24 s (median 7.02 s).
An independent APFS restore of the archive used its own copy of the key and
reopened the same checkpoint in 6.97 s. The result applies to the recorded
engine fingerprint and bundled binaries.
The verification took 3,098.2 s of held-lock work and 7,384.2 s elapsed from
first start to final seal, including other shared jobs and pauses. The maintained
archive includes the exact source, signed proof, timing breakdown and restore
instructions. [Archive and readback](local-storage-ledger.md)

The action intervals in the busiest lane of each admitted wave summed to
989.23 s. The remaining time through verification checks was 1,387.37 s and
included planning, worker setup, state capture and overlap. Measured assembly,
publication and cleanup added
496.3 s. Shared-job gaps and explicit pauses added 4,286.0 s. The action
intervals across all lanes totaled 4,066.31 s. The longest recorded action was
the 29.66 s withdrawal at 1,179. The full breakdown identifies recovered and
rejected attempts separately.

Retaining 21 fully sealed prefixes in the active cache added 271,755 directory
names and 24,733,078 bytes after deduplicating hard-linked files. The ordinary
partial-head cleanup recognizes incomplete proofs and leaves separately sealed
checkpoints. Moving the earlier signed entries to sibling APFS history reduced
one exact disk-budget scan from 7.95 to 0.59 s. The verifier kept the current
authenticated head and the older source of seam candidates in its active cache.

On systems with descriptor-relative directory traversal, the cache now counts
regular files by device and inode using one metadata read per name. The budget
still counts hard-linked parts once. It skips symbolic links and propagates an
unreadable-directory error. On a 34,775-name fixture matching the compact
catalog, six alternating orders gave a median 739 ms for the original scan
and 264 ms for the descriptor-based scan. Both counted 208,786,042 bytes. A
directory exchanged for a symlink during traversal also left the external
files outside the count. `RESECTIONLAB_REFERENCE_PATHS=verified-cache-byte-scan`
selects the original scanner. These timings cover a disk-budget check. The
full replay and warm-open timings above used the earlier pinned scanner.

In a matched five-action replay plus one overlap, a catalog with 341,710 file
names took 45.03 s, compared with 20.84 s with 34,609 names and the same
authenticated start. Both arms reproduced the recorded IDs and made 43 writes
and three budget scans. Those scans took 30.66 and 4.07 s respectively. A
separate read-only scan of the smaller catalog counted the same 196,645,296
bytes with the shipped scanner and a no-follow `os.scandir` prototype.
The median was 0.99 s for the shipped scanner and 0.30 s for the prototype.

The historical archive offered 1,896 candidate starting positions. Of these,
91 distinct starts passed the seam checks in the admitted proof. The measured
action costs project 842.69 s for five balanced lanes cut at already checked
positions 530, 960, 1,312 and 1,566, leaving about 57 s for scene setup, state
capture, overlap, and final publication under the 15-minute limit. Four lanes
exceed 15 minutes on the action intervals alone. Repeating the same bounded
wave layout would exceed the limit before cache work. The timed gate remains
open for a compact catalog with a single final publication.

## Fast renderer workflow

A recorded state is written once as the replies the renderer consumed and then
drawn by the production renderer with no engine session. It is labelled
"Frozen recorded state · not replay-verified" and its actions are refused. A
frozen capture is display evidence only; it never validates changed physics.

- Verbatim bundle from a warm session: `scripts/dump_drawn_material_state.py
  PACKAGE --frozen-state DIR [--position N | --positions a,b,c] --cache-root ROOT`.
  A cache miss stops with `CACHE_MISS` unless `--allow-cold-replay` is given.
- Assembled bundle from a saved checkpoint, no replay, about 8 s: add
  `--assemble`. Its label says it is assembled and not recorded replies.
- Draw it: `electron . --frozen-state DIR` from `desktop/`.
- Persistent studio: `electron desktop/electron/frozen-studio.cjs PLAN.json`,
  driven by `desktop/scripts/frozen-studio-client.mjs` (`reload`, `baseline`,
  `compare`, `compareDirs`, `eval`).

Measured on the stage 4 states: a renderer edit reaches a compared still in
15–17 s (before: a 76–90 minute cold open), and a matched three-look set with
difference images takes 5–6 s. Details are in the
[viewer contracts](../desktop/src/viewer/README.md).

## What went wrong, so it is not repeated

- **The verified cache never held an entry for this operation.** A runtime memo
  named like a constant changed the implementation fingerprint mid-replay, and
  every publication was dropped silently. Every resume and every app open was a
  cold replay. Fixed, with a regression test and explicit miss reasons.
- **Renderer changes were inspected through cold opens** of 65–90 minutes per
  state, and a backward seek hung a capture for hours. The frozen-state
  workflow replaces this.
- **Closure was first justified by a law that could pass on a bleeding field.**
  An independent review found a fixed 8 mm footprint, silently dropped hidden
  columns, drainage read as zero gain, and a hidden wound ledger steering the
  operator. All fixed; the corrected law then refused closure, which is the
  current blocker and the reason for the second batch above.
- **A haemostatic lining spread through solid tissue** and a committed dressing
  revision was changed in place. Both fixed.
- **The resection stopped early twice** (9 percent as "goal reached", then
  22.7 percent on a three-sector rule). The stop rules above replace both.
- **Long jobs gave no progress signal** and agents polled logs. Progress
  receipts exist in `dev_job.py`, and verification now seals partial heads and
  stops at the first action after a source edit.

## Where the files are

Kept locally (git-ignored) under `testcases/outputs/surgical-realism-20261129/`:
the operation checkpoints listed above, `operation/bridge-cache/` (key only, no
entry), `perf/` (cost model and the handoff material) and
`testcases/outputs/dev-jobs/`.

On the owner's drive (not available to collaborators):

- `qc/surgical-realism-20261127/` is the dated timeline; entry
  `2026-11-30-07-staged-resection-and-throughput/` holds the stills, the
  operation record and the handoff material from this pause.
- `archive/closed-evidence/surgical-realism-local-outputs-20261130/` holds the
  local output folders of November 27–29 as verified tar archives with member
  checksums, receipts and restore commands. Paths cited elsewhere in the docs
  under `testcases/outputs/surgical-realism-20261127/`,
  `surgical-realism-20261128-continuation/` and
  `surgical-realism-20261129/display*` restore from there.
- `qc/engine-speed-20261130/` holds the finished November 30 evidence as
  verified tar archives: run 10 and run 11 packages, stage 3,
  `segmented-verification-20261130/`, `approach-comparison-20261130/`, the
  mechanics evaluation, the frozen pre-change stills and the renderer sets.
  Paths cited in this guide under those folders restore from there. The
  restore pointer is `testcases/outputs/engine-speed-20261130/RESTORE-POINTER.txt`.

See the [local storage ledger](local-storage-ledger.md).

## Decisions that are the owner's

- Accept or defer each of gaps 1–5, and defer or continue 6–8.
- The source for the stimulation response law.
- Which head the final rehearsal uses.
