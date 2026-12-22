# Current status and working entry points

Repository upkeep follows the [maintenance policy](../CONTRIBUTING.md): keep current-use material,
retire obsolete code/docs/artifacts, and archive useful history outside the tracked tree.

The maintained application is Electron/React/TypeScript with the Python engine,
an optional compiled C++ backend and, since November 30, 2026, a second optional
extension for the revision-2 world tick. The next section describes the
real-time engine work from November 30 through December 3. The rest of this overview was written on
November 21, 2026: that tree combined the November 16 structure-aware harm and
canonical endpoint work (`b80d2e9e`, PR #20), repository cleanup and archive
restoration support, and the completed
[EDEN2020 segmented synthetic cohort](eden2020-healthy-synthetic.md).

The EDEN collection contains 15 segmented healthy baselines and 120 organic
tumor scenarios, all DEVELOPMENT. Native checks cover all 135 packages; actual
hidden packaged-app checks cover representative synthetic and healthy cases.
Prepared datasets, model assets and detailed receipts remain on Shafrir's
optional personal HDD and are unavailable to collaborators through a clone.
The [storage ledger](local-storage-ledger.md) records discovery and access limits.

Native patient studies accept scans together in Cases. Prepare anatomy
uses the available modalities and records an outcome for each stage.
The patient reconstruction combines aligned sources while preserving native
slices for review. A selected geometric approach can now be replayed from
bone flap through modeled aspiration wherever corresponding tissue exists.
The acquired BITE-09 MRI and its supplied tumor mask exercised all four stages
at 1440 × 900 and 1050 × 720. A fresh app process reopened the saved route.
The reviewed BITE-09 demonstration removes 39 source-checked peripheral components
across seven SIAM estimates. The supplied tumor, vascular estimates and all route-local
label values match the original study. A representative sheet within the estimated
dural band illustrates opening. The 0.3125 mm display grid samples MRI acquired at
1 × 0.547 × 0.547 mm and model inference at 0.75 mm.
See the [scan-to-rehearsal workflow](desktop-workflow.md#from-patient-scans-to-operative-steps).
Plan & compare binds an explicitly selected lesion to its source and revision.
Hidden desktop runs exercised supplied UCSF glioma labels and a meningioma
model candidate through geometric comparison, portable save and cold reopen.
The migrated CTA opens for source and label inspection. The migrated EDEN
study keeps eight synthetic targets separate from its healthy anatomy.
[Use the native workbench](patient-anatomy-workbench.md#prepare-a-patient-study) ·
[Reproduce the desktop checks](fresh-patient-reproduction.md#desktop-workflow-and-smoke-test) ·
[Resume the versioned migration](data-rebuild.md#native-study-migration).

## Sandbox (December 13, 2026)

Branch `shaf/sandbox-mode`. **Sandbox** in the left rail is the free-operation mode of Rehearse: it opens the case's
prepared field, starts the persistent episode with no goal so physics runs while idle, and gives direct mouse and
keyboard control of both hands with Pause, Resume and Reset. No script, procedure setup, score or recording is
required. Sandbox and Rehearse share the episode protocol, renderer and controls. Sandbox defaults to the
resident C++ world with a qualified build. Rehearse and saved practice use the Python engine, which
Sandbox also uses when explicitly selected or when the build is unavailable.
[How to use it](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) ·
[pause, resume and reset contract](episode-stream-contract.md#pause-resume-and-reset). This replaces the paused
two-patient and approach-comparison deliverables of [December 12](patient-to-surgery-gates.md); their replay and
evidence safeguards stay. It is a research prototype: nothing here is clinical validation.

**December 21, mixed session closeout (P1).** Both hidden 240 s runs passed the unpowered bone contact, powered drill and native bleeding checks. Programme acceptance remains open. At 1440 × 900 a vessel blocked the revisit stroke. At 1050 × 720 suction was still mounted for the cutter steps after the fluid step failed.
Commit `9c60b96e` also contains the accessibility unit's documentation hunks, which entered the shared index at the same time.

**December 21, Contact 10 and 11 not made the default (O1).** The aperture law (Contact 10: paired electrodes and blunt
jaws stop on tissue while closing) and the projection law (Contact 11: motion driven by the previous reaction is bounded
before the sweep) stay opt-in (`RESECTIONLAB_NATIVE_APERTURE=2`, `RESECTIONLAB_NATIVE_PROJECTION=2`). They passed:
- the suites of the files they can touch;
- the 11 frozen recordings under their recorded law;
- 9 of the 11 rebaselined under both laws;
- determinism and restore;
- the native tick gate.

They failed the added acceptance: the bipolar sealing the mixed session's wound. Measured natively (`testcases/outputs/sandbox-20261220/o1/probe/seal.py`), the wound flows on at 62–77 mm³/s under either law, whatever the user does:
- **W or R with Space** drives the bipolar 45 mm on through brain, whose reaction to a press is milli-newtons. The 17.9 J goes into brain along that track.
- **Space alone at the opening** closes the jaws on nothing: the scissors' cut emptied the vessel cells.
- **Space alone on the rim** seats the jaws at 0.25–0.375 mm under the aperture law (0 without it). That is about one sample pitch, with no retained sample between the tips, so the electrodes deliver no heat.

While the wound stays open the fluid family costs 1.8 ms per tick with the tool still, and 5.8 ms (p95 9.4) after the plunge. The fix is not started. It would be a declared revision giving the electrodes a heated gap of at least one sample pitch, or letting the seal law take the wound's wall cells, with a frozen case that seals at the seated gap on a real wound.

**December 20, native Sandbox.** [Paired app runs and frozen replay](../artifacts/native-sandbox-20261220/RESULT.md)
still fail the real-time gates on M2 Pro. The six original digests matched with
solver 1. The combined four-worker run measured 157.33 unpaced native ticks/s,
25.39 ms pooled p95 and 8.3 Hz in the hardest modeled 10-second window.
[Repeated work](rehearsal-performance.md#reducing-repeated-sandbox-work-december-20)
was removed from contact, attachment, field publication and the
[viewer](../desktop/src/viewer/README.md#native-wet-floor-bounds-and-texture-ownership).
The existing physics reference failures and missing evidence remain open.

**NOT QUALIFIED.** Target machine: Apple M2 Pro, 16 GB. The goal of December 14, 2026 narrows the work to physics,
speed and efficiency, in five phases: (1) the complete tick and the mutable world resident in C++
([plan](native-core-plan.md)), (2) free cuts, grasps and tool interactions, (3) gravity and dynamics, (4) bone,
(5) the wet field. Each phase requalifies the speed gates; reference tests A to E qualify accuracy last. Evidence is on
the owner's drive under `qc/sandbox-20261213/` and `qc/sandbox-20261214/` ([storage ledger](local-storage-ledger.md)).

[S14, December 19](rehearsal-performance.md#sandbox-contact-and-cut-texture-performance-s14-december-19)
keeps solver 1, reuses rest-space contact candidates and rebuilds
growing clip textures from live cells. The six recorded digests
matched. Two 10-minute mixed runs passed the overall tick p95 gate
at 19.44 and 18.32 ms. Integrated acceptance **failed**. The worst
active windows ran at 36.2 and 11.8 Hz. Frame rate, visible response,
unexplained inputs, stale frames and renderer growth missed their
targets. Neither session demonstrated active bleeding.

[S13, December 19](rehearsal-performance.md#sandbox-solver-and-cut-processing-s13-december-19)
reduces separate passes in solver 1, parallelizes pre-edit cut sampling
and reuses worker storage for the native interior tiles. A sustained
bleed exposed a 2 Hz window. Grouping independent pressure rows and
reusing source searches brought a separate arterial workload from
106.41 to 63.81 ms per tick. All six replay digests matched. The two
final 10-minute sessions **failed** integrated acceptance at 27.74 and
20.90 ms tick p95, with 11.1 and 18.4 Hz minima. Neither reproduced
active bleeding or met the visible-response and frame targets.

[S12, December 19](rehearsal-performance.md#sandbox-mixed-tool-performance-s12-december-19)
keeps solver 1 and the existing physics. It adds a mixed-tool session
and checks rolling windows using native completions and GPU fences.
The simultaneous real-time gates remain open.

[A3, December 15](rehearsal-performance.md#native-field-delivery-and-visible-response-a3-december-15)
figures below are indicative. In order, the five-minute sessions were
1440 × 900 (one-minute load 2.82 → 3.53) and 1050 × 720 (4.11 → 4.00),
both with 1941 MiB swap. The native cutting build changed between runs.

[A6, December 15](rehearsal-performance.md#final-a6-programmes-and-replay)
uses one installation credit for an ordered native pose and field unit.
Its final five-minute sessions used the same native build. In order the
figures below refer to 1440 × 900 (load 3.43 → 3.66) and 1050 × 720
(3.36 → 2.70), swap 1893 MiB throughout. Both are indicative.
The warmed Reset check has its own environment. See
[the A5 comparison](rehearsal-performance.md#confirmation-of-native-presentation-a5).

[A7, December 15](rehearsal-performance.md#confirmation-of-frames-and-visible-response-a7)
ran the hidden native programme for 420 s per size with N4 controls.
Both are indicative. A7 pairs below are 1440 × 900 (one-minute load
2.99 → 4.58, swap 3261 → 3249 MiB) and 1050 × 720 (5.71 → 3.86,
3238 → 4158 MiB). All ten recorded episodes reproduced their digests.
The A7 operator meter additionally recognizes a presented engine-driven
card or depth change for hands parked or wholly outside the field at
input. The earlier meters and the field drawing are unchanged.

| Gate | Target | State | Evidence |
| --- | --- | --- | --- |
| Native tick | zero Python calls or callbacks inside the complete physics tick on every participating thread (command handling, every enabled solve, the state commit); call tracing, not sampling | **PASS on the default Sandbox with a qualified build** (X1, December 15, PTNT_9458, selector unset). Hidden app, four ended episodes per size: 6,099 ticks at 1440 × 900 (load 2.35 → 3.37, swap 1,925 MiB), 3,537 at 1050 × 720 (2.52 → 2.92, 1,925 MiB). Every summary: native, zero tick-thread Python calls, OS id on no Python thread, `pythonEntries` 0. Separate `--native` trace: same result over 242 ticks (3.91, 1,933 MiB). Python posts commands, publishes frames and resolves probe/navigation evidence off the tick thread. `physics_clearance.choose_site` reads native accessors on a restored tick-boundary copy, also off the tick thread. This gate does not cover the Python fallback or qualify the [plain check's grasp](rehearsal-performance.md#plain-sandbox-check-and-tray-coverage-x1-december-15). | `scripts/native_tick_trace.py --native`; `testcases/outputs/sandbox-20261214/x1/switched/` (`gate.json`, `confirm1440/live.json`, `confirm1050/live.json`, `sandbox.episodes[].nativeGate`) |
| Physical time | 40 Hz, 1x within 1 %, no skipped or slowed steps | **Close of December 21: FAIL.** The minute-long collapse is gone since unpointed Brings take only clear ways (`1f6d36e7`). Hidden 600 s mixed sessions with contact steps on the default renderer, both INDICATIVE (swap about 470 MiB; [R2](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21)): 39.89 ticks/s with a worst 10 s window of 29.2 at 1440 × 900 (bleeding step, `8d169015`) and 40.02 with a worst window of 26.2 at 1050 × 720 (loaded cut with liquid in the field, `1e29a1c6`), where the backlog grew by 1.17 ticks/min. The worst windows are the dura's unilateral contact against the brain; see the Tick time row. **[I1](rehearsal-performance.md#combined-build-on-a-quiet-machine-i1-december-21) FAIL, and worse than the rows below say.** The quiet A14 sessions on `b1d75607`, start load 3.07 and 2.92, swap 0: 36.5 and 38.6 ticks/s, worst 10 s windows 3.7 and 18.8 ticks/s at 1440 × 900 and 1050 × 720, backlog growing at 1440 (+61 ticks/min). The 06170332 build gave 29.8 and 29.9 at load about 5. The 60 s collapse at 1440 is a tool-change Bring that drives the tool into soft tissue (1bacc8c6): without those commands the same recorded stretch takes 5.6 ms a tick instead of 33.5. **[S11](rehearsal-performance.md#over-budget-ticks-s11-december-18) FAIL.** The hardest modeled 10 s window fell from 9.0 ticks/s on solver 1 to 0.3 on solver 3 (loads 3.47 / 3.06). Only one of six recordings met 39.6 throughout on either solver. **[S10](rehearsal-performance.md#over-budget-ticks-s10-december-16) FAIL.** The worst modeled 10 s window on the clean recordings improved from 8.5 to 15.1 ticks/s (loads 4.37 / 4.00). Only one of six episodes met 39.6 throughout under either law. **Lead's clean session, December 15: FAIL at 1440 × 900.** It ran at 37.18 ticks/s overall, with worst 10 s windows of 8.5 and 11.1 ticks/s and a backlog of 1,153 owed ticks. From the retractor's placement, every tick paid the cutting family's heat field: the bipolar's warm field reached 31,000 cells with map insertions per cell. Working next to the hold then paid the soft solve with 1,000–2,400 rows. 1050 × 720 held 40.01 ticks/s, worst 37.95. **[S9](rehearsal-performance.md#over-budget-ticks-s9-december-15) FAIL** (paced replay model): worst rolling 10 s windows per episode are 8.3, 39.1, 39.1, 35.3, 39.4 and 40/s. **A7 PASS / FAIL** at 40.01 and 40.02 ticks/s overall, worst windows 39.78 and 37.24, no growing backlog. **A6 FAIL** at 40.01 and 40.00 ticks/s overall, worst 10 s 39.41 and 38.92. **[S8](rehearsal-performance.md#over-budget-ticks-s8-december-15) FAIL** (replay model): the A4 episode's worst rolling 10 s window has 387 ticks (38.7/s) under revision 1 and 381 (38.1/s) under solver revision 2, ending at tick 410 and held by the brain's cut ticks with an edit. A restore at any tick boundary now continues identically on all three recordings (the fluid's tissue intrusion, `370e3b16`). **[S7](rehearsal-performance.md#over-budget-ticks-s7-december-15) FAIL** (replay model, no app run). A4 full1050 first long episode, each tick at max(previous finish, 25 ms × zero-based tick) + its replayed cost: fixed 10 s windows miss only 0–10 s (395 ticks, unchanged by S7); the worst rolling 10 s window is 387 → 387 ticks (38.7/s, ending at tick 410), 302 of its 369 excess ms on the brain's cut ticks with a topology change, 67 on an install. **[S6](rehearsal-performance.md#over-budget-ticks-s6-december-15) FAIL** (December 15). A4 full1050, first long episode (session load 1.99 → 3.16): only 20–30 s below 39.6/s, 372 native completions (POSE meter 37.46/s); 3,051 of 3,242 excess ms on contact-heavy ticks during retractor approach and withdrawal. Later episodes missed 180–190 s (hold, 35.85/s) and 230–240 s (cut, 37.41/s). Model each replay completion as max(previous finish, 25 ms × zero-based tick) + tick cost. Aligned to session start 1,757 ms after native launch, 20–30 s gives 372 → 400 → 400 ticks at replay loads 3.67 → 4.08 → 3.16, no other misses in the selected episode. Aligned to episode launch, only 0–10 s fails (cut, 392 → 392 → 395). No new app run. **[A4](rehearsal-performance.md#first-visible-response-and-geometry-with-its-pose-a4-december-15) FAIL**: worst 10 s windows 37.13 and 35.85 ticks/s, session 40.00 and 40.05. The five-minute sessions were 1440 × 900 at load 2.56 → 2.79 and 1050 × 720 at 1.99 → 3.16; swap was 1925 MiB. **A3 FAIL** in the worst 10 s windows, 38.52 and 31.66 ticks/s. Session rates were 40.00 and 40.06. FAIL on the Python tick (December 13: 0.92x overall, 0.70x while cutting). Native world in the hidden app, hands only, indicative (machine loaded, 4.3 GiB swap): 39.99 ticks/s and 1.00x at both sizes, worst 10 s window 0.97x Native cut session before S3 (lead, clean hidden app, 1440 × 900, load 1.8–3.2): 24.95 ticks/s, 0.62x, worst window 0.43x, owed ticks growing to 572. After S3 (load 3.7–4.3, swap 4.3–4.8 GiB): 30.76 ticks/s, 0.77x, worst window 0.30x at the session's end, owed ticks growing to 351; 1050 × 720 (load 4.2–5.7, swap 4.9 → 8.9 GiB, not quiet) 0.47x, worst window 0.26x. FAIL: a dura fleck the start left unsupported falls through its anatomy rows and never rests ([S3](rehearsal-performance.md#native-soft-tick-on-a-recorded-session-s3-december-14)). After S4 (hidden app, same cut programme, indicative: load 3.8–5.2, swap 2.7 GiB, a build matching the sources run with `RESECTIONLAB_PHYSICS_STALE_SOURCES=1` while the wet-field unit edited its files; engine native): 1440 × 900 40.00 ticks/s, 1.00x, worst 10 s window 0.97x, owed ticks flat (slope 0.37/min, max 17); 1050 × 720 39.99 ticks/s, 1.00x, worst window 0.96x, slope −0.62/min (max 35). The worst window of both is the first 10 s of cutting. FAIL against 0.99 in every window ([S4](rehearsal-performance.md#native-real-time-defects-s4-december-14)). S5 (December 14), the full 5-minute programme on the native world (hidden, seed 20261203, indicative: load 2.6 → 4.6 and 1.5 → 8.9, swap 3.1–3.4 GiB, engine native, build `ac108bff` without the stale switch): 1440 × 900 40.11 ticks/s, 1.00x, worst 10 s window 0.78x (hold and cut at 250 s; N2 0.93x and 0.32x); 1050 × 720 40.00 ticks/s, 1.00x, worst 0.69x (hold at 170 s; N2 0.92x and 0.38x); an earlier pair on `3a2be460` gave 1.00x with worst windows 0.48x and 0.72x. FAIL against 0.99 in every window: the cutting ticks beside a hold and without it remain above 25 ms ([S5](rehearsal-performance.md#loaded-hold-tick-s5-december-14)). | `m4h2/lead-prof3-1440`; `u3/native-1440x900-f`, `u3/native-1050x720-f` |
| Tick time | p95 at most 25 ms (p50, p95, p99 over active 10 s windows) | **Close of December 21: FAIL.** In the two indicative 600 s sessions ([R2](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21)) tick p50 / p95 / p99 were 3.7 / 22.0 / 46.4 ms at 1440 × 900 and 6.6 / 32.5 / 53.0 ms at 1050 × 720. No default law removes the dura stall: coupling 2 is faster but unsound (an independent review found five defects), coupling 3 is sound but slower, and both stay opt-in. **[S18](rehearsal-performance.md#coupling-made-sound-s18-december-21) coupling 3 stays opt-in.** Joint mechanics passed the 12 frozen checks. Timing failed at p95 on held cut (304.21 ms) and scissors (208.12 ms), four workers, load 2.38/3.24, swap 2520 MB. New worlds keep coupling 1 and failure 5. **[S16](rehearsal-performance.md#brain-dura-coupling-and-a-smaller-soft-problem-s16-december-21) opt-in coupling 2** (replay, four workers, load 2.4–3.9): the held cut of `4c1647b9` 81.5 → 33.5 ms p95 (FAIL), `830c7a06` 34.1 → 19.2 ms (bipolar stretch 37.1 → 19.0 ms, PASS; transection 71.1 → 31.1 ms, FAIL). Failure revision 5 (default) takes the bleeding step's dura from 39 fallbacks to 1. **[I1](rehearsal-performance.md#combined-build-on-a-quiet-machine-i1-december-21) FAIL, worse than before.** The quiet sessions on `b1d75607` gave tick p95 31.8 ms (1440) and 36.9 ms (1050), against 23.5 and 21.0 ms on `06170332` at load about 5. Causes: the soft-yield Bring (`1bacc8c6`); failure revision 3 repeating a failed dura solve (`2a62a277`, `2a02a83f`; 97.5 against 44.6 ms on the stalled stretch); an unsealed wound's pool re-solved on every tick (up to 7.5 ms); regions kept awake under a still tool. **[S11](rehearsal-performance.md#over-budget-ticks-s11-december-18) FAIL.** Hard episode p95 rose from 43.56 to 61.85 ms (loads 3.47 / 3.06). Dura compliance took 3,967 ms at tick 4820 (3.06). [Qualification failed](simulator-qualification.md#s11-solver-qualification-december-18), so solver 3 remains opt-in. **[S10](rehearsal-performance.md#over-budget-ticks-s10-december-16) FAIL.** Three unpaced runs per episode and law gave 46.76 → 38.68 ms p95 on the hardest episode (loads 4.37 / 4.00). Held cuts with topology changes still cost 58.77 ms at p95 on revision 4, and 259 held indents without edits exceeded budget (loads 3.50–5.12). **[S9](rehearsal-performance.md#over-budget-ticks-s9-december-15) FAIL** on recordings with today's default laws (the lead's clean session of December 15, six episodes, one pass, load 3.3–6.1). Per-episode p95 before → after: 51.9 → 47.1, 23.2 → 23.6, 22.0 → 22.8, 20.0 → 20.1, 20.9 → 19.7 and 6.7 → 6.4 ms. Over 25 ms / excess fell from 2,011/33,105 to 1,617/29,872 because the heat field under a placed hold now costs a merge instead of map insertions, and the detachment flood caches its lookups (`c549a400`). Digests are unchanged. What remains is the soft solve beside the hold. **[S8](rehearsal-performance.md#over-budget-ticks-s8-december-15) FAIL**. Revision 1 after the strain filter, median-p95 pass of three, p50/p95/max ms (one-minute load): S4 cut 4.34/21.54/49.78 (7.73), S5 programme 7.62/25.72/77.21 (5.92), A4 full1050 2.80/17.58/85.02 (4.52). Over 25 ms / excess 519/3,694 against S7's 534/4,006, with unchanged digests. Opt-in solver revision 2 is not faster: (a)+(c) gives 594/5,053 and programme p95 27.17 ms; (a) alone gives 521/3,788 in one pass. **[S7](rehearsal-performance.md#over-budget-ticks-s7-december-15) FAIL**. S6 baseline rerun → reach-box scan → culled sweep → cover on every chunk, median-p95 pass of three, p50/p95/max ms (one-minute load): S4 cut 4.89/21.84/50.40 (4.33) → 4.98/21.84/49.63 (4.39); S5 programme 8.38/26.69/78.90 (4.82) → 8.03/26.06/78.95 (4.17); A4 full1050 2.93/19.84/83.27 (5.03) → 2.93/17.86/226.07 (4.45; the maximum is one 226 ms instance of the dura's 79 ms first settle, 83–90 ms in the other passes). Ticks over 25 ms / excess ms 573/4,760 → 534/4,006; moving without soft rows 88/995 → 61/366; cut with a topology change 329/1,963 → 326/1,766. All 12 digests exact. The edit tick's solve is not a weaker preconditioner: same contraction per iteration (log10 −0.23) and same ms per iteration as an ordinary tick, Chebyshev bound 8 against a measured λmax(D⁻¹A) of 7.14; it starts further away (36 iterations against 12) through more contact rounds. **[S6](rehearsal-performance.md#over-budget-ticks-s6-december-15) FAIL**. Baseline → sweep → parallel products, median-p95 pass of three, p50/p95/max ms (one-minute load): S4 cut 4.95/22.54/53.96 (3.86) → 4.91/22.46/54.03 (3.67) → 4.89/21.72/50.03 (3.42); S5 programme 8.67/27.31/81.56 (3.81) → 8.59/26.70/80.40 (4.09) → 8.30/26.35/79.55 (4.59); A4 full1050 first long episode 3.06/21.50/154.46 (3.67) → 3.10/21.20/108.00 (4.08) → 2.94/19.91/85.44 (3.16). [Class table](rehearsal-performance.md#over-budget-ticks-s6-december-15): 625/8,807 → 598/5,278 → 559/4,603 ticks/excess ms. All 27 digests exact. FAIL. Python tick, December 13: cut p50 15 ms, p95 578 ms. Native world: p95 0.02 ms with no tissue loaded, and the soft-tissue solve under a moving hold now takes 4.9 ms (p95 8.6) at 1,223 active elements, 12.2 ms (p95 24.5) at 4,112 and 23 to 31 ms (p95 52 to 64) at 8,569 with the piece-aware multigrid of `c5f3a7ab` (10 to 12 iterations, 4 workers, identical bytes for 1 to 4 workers; 62, 283 and 691 ms before it). The tick after a cut takes 10.3, 26.6 and 52.7 ms at those sizes after the incremental rebuild of `45f6b9f3` (19, 57 and 110 ms before; equal bytes to the full rebuild over two 128-edit sequences); what remains is 31 to 42 solver iterations after an edit against 12 on an ordinary tick. The 15 ms cut target at 4,000 elements remains open. S1 at 1,718 elements on PTNT_9458, 4 workers, five-run median p50/p95 (load 3.6–3.7 before and 3.7–4.4 after) reduced the indenting tick from 28.1/35.0 to 21.1/24.0 ms. The next 40 ticks took 15.0/28.5 ms. With a 25 mm command and the cutting family enabled, changing the active set costs 5.14/5.74 ms but the whole tick takes 89.9/134.4 ms (load 4.7–5.2). The tool reaches 24.99 mm with no stiff penetration, but 24 of 79 ticks flag non-convergence. S2 five-run medians on the M2 Pro with four workers (load 1.75–2.89 before, 3.10–4.00 after) give whole-tick p50/p95 86.0/133.3 → 82.3/107.0 ms on region changes and 75.2/203.3 → 64.8/209.9 ms over all 79 ticks. Changes fell from 0.24 to 0.16 per commanded mm, with zero late installs and 25 → 0 flagged ticks on this rerun. Each install needed a new graph after cuts. Soft p95 was 202.6 ms against 20, with 173.4 ms p95 in CG. The 1,718-element press (load 3.04–3.20) took 13.7/15.5 ms, of which soft took 11.1/12.1 ms. The following 40 ticks took 10.5/19.7 ms. These short probes do not qualify the 10 s gate. Native Native A1 cut, 1440 × 900 and 1050 × 720 (three-run medians under load 3.93–9.68 and 3.08–4.83, indicative) took 14.2/44.5/50.1 and 12.7/31.9/41.0 ms p50/p95/p99. S3 (December 14), the recorded 1,397-tick CUSA cut session on PTNT_9458 (`s3/recordings`, replayed unpaced with `native_tick_trace.py --replay`, medians of five, load 3.9–4.2): whole tick p50/p95/max 13.5/62.8/569 → 11.7/57.1/343 ms, soft family 9.7/23.9/453 → 8.3/17.5/80 ms (idle 8.7/13.9 → 7.4/10.0, cutting 12.4/28.6 → 9.4/21.3), ticks over 25 ms 301 → 266. FAIL. In the app after S3 (1440 × 900): idle tick p50/p95 10.1/35.1 ms, cutting 33.0/117.5 ms; the lead's run before: 28/104 and 42 ms p50. The cutting family's 42 ms p95 (max 271) comes from its gather padding the search by the largest soft displacement (the falling fleck, 4–45 mm). S4 (same workload, five replays, load 3.6–4.8 before and 3.6–4.1 after): whole tick p50/p95/max 11.6/57.1/268 → 5.7/18.5/49.8 ms, ticks over 25 ms 268 → 7 (tick 1's settle, the brain's cut ticks 334, 1,378, 1,379 at 3–8 contact rounds, the dura's islands entering at 1,370–1,371), soft family 8.3/17.7/78 → 2.4/9.3/37 ms (idle p95 9.9 → 2.7), cutting family p95 32 → 1.9 ms, rigid p95 0.01 ms (max 2.7). The app's own sessions, replayed: tick p95 25.8 and 26.4 ms (93 and 103 ticks over 25 ms of about 1,670, all soft: brain cut ticks with a topology change at 4–8 rounds, and the dura's islands). In the app tick p95 44 ms (1440 × 900) and 65 ms (1050 × 720) while cutting. FAIL. S5 (December 14), the N2 sessions replayed (medians of five, the pre-S5 build `6e8493d7` in the same period, load 5.4–7.1): the longest 1440 × 900 session (5,579 ticks, retractor loaded for 4,395) tick p50/p95/max 24.8/41.5/118 → 11.0/27.0/84.9 ms, ticks over 25 ms 2,662 → 324, soft 14.3/21.9 → 4.5/14.3, contact 8.3/14.2 → 5.3/10.1; with the hold loaded and nothing else moving 24.3/35.4 → 8.0/14.5 ms (soft p95 8.5 while the 20 s branch relaxes; at rest 0.01, whole tick 1.75 ms on a 180 s probe), working beside it (indent, cut) p50 21–23, p95 30–35 ms (target 10/20: FAIL), cutting without it 23.4/39.5 ms (236 ticks over 25 ms: 3–4 contact rounds of 3-iteration predictor restarts). The S4 cut workload is not slower: 6.4/19.8/64.7 → 6.5/16.2/54.2 ms, ticks over 25 ms 23 → 6. FAIL ([S5](rehearsal-performance.md#loaded-hold-tick-s5-december-14)). [Q2](simulator-qualification.md#q2-solver-and-contact-measurements), whole-tick five-replay medians in ms with the original laws and identical digests, cut 5.06/13.94 → 4.98/13.97 and programme 8.69/23.14 → 8.59/22.93. The new opt-in soft 4 and contact 3 cost 17.61/81.80 and 11.06/69.02 respectively and include unconverged ticks. FAIL. | `a1/large-*` and `a1/small-*`, same; `tests/test_physics_soft.py` (`RESECTIONLAB_SOFT_PERF=1`) and `tests/test_physics_contact.py` (`RESECTIONLAB_CONTACT_PERF=1`) |
| Completed frames | at least 30 FPS at 1440 × 900 and 1050 × 720 | **[R2 sessions](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21) with `--contact-steps`, default renderer, 600 s mixed, INDICATIVE (swap about 470 MiB). 1050 × 720 PASS, 1440 × 900 FAIL.** At 1050 (`1e29a1c6`) the session drew 52.6 fps and its worst 10 s was 43.8: the first time this row is met at either size. At 1440 (`8d169015`) it drew 48.9 fps with a worst window of 25.1 at 250 s, in a hold step. Stale geometry stayed FAIL: 3,803 of 29,308 frames at 1440 (13 %) and 7,442 of 31,463 at 1050 (24 %), on the content-attested measure. In the stills of both runs no instrument is drawn while the tool is inserted. The cause is the automatic Inspect cut, fixed in `0be2a92b` after these runs. **[R1](rehearsal-performance.md#default-renderer-on-recorded-units-r1-december-21) default renderer, first quiet session with the Bring fix: FAIL by one window.** The session ran on pushed `f29a0fc2` (native `c7e3c143`), 1440 × 900, at launch load 3.99, swap 0, and the harness marked it quiet. It drew 45.5 fps overall, and its worst active 10 s was 27.8 (harness 28.1 at 530 s). That window is the renderer's own: the engine ran 40.3 ticks/s while 18,767 head-sheet vertices moved per unit. **Replay evidence on recorded units, indicative, not a session.** The first 300 s of a recorded session's units were replayed into hidden apps, uninstrumented, loads 3.8–5.5. The default renderer drew 45.1–46.4 fps at 1440 (52.2 at 1050). Every active 10 s window reached at least 30 fps except one, where the engine itself stalled to 17–22 ticks/s: 27.0 fps there on HEAD, 31.8 on `a03832ac`. On the same units at 240–300 s the default drew 40.8 fps against 34.1 for `06170332`'s renderer and 34.7 for the opt-in direct path. **[I1](rehearsal-performance.md#combined-build-on-a-quiet-machine-i1-december-21)** The quiet sessions' frame numbers (worst 6.0 and 12.6 fps), and I1's own recording (worst 1 fps), ran the opt-in direct path (`native-first-surface`). The default worker-first renderer in a quiet session is NOT MEASURED. On replayed recorded units (I1 240–300 s, instrumented, one run) it gave 40.8 fps mean and 26.9 in the worst 10 s, so the gate still FAILs. **[A14](rehearsal-performance.md#first-drawn-contact-a14-december-20) direct path FAIL** in both quiet-start runs on `b1d75607` (native `f9a4dd40`). At 1440 / 1050, worst active 10 s 6.0 / 12.6 fps, session 36.6 / 44.2. Start load 3.07 / 2.92, swap zero throughout sampled endpoints. Every measured wall change had a draw at its own revision. Stale flags 645 / 639, verified behind by content 0 / 0 with 36 / 76 unproven. The worker-first path remains the default. **[A13](rehearsal-performance.md#install-proportional-to-change-a13-december-20) indicative PASS** at 1440 / 1050 on export `06170332` (native `47c1ea0a`), worst active 10 s 33.5 / 40.9 fps, session 47.6 / 53.1. Load 4.98 → 5.02 / 4.84 → 3.93, swap 887 MiB. Staleness FAIL at 6630/28415 and 10302/31519, with no measured wall older than the drawn pose. Median install still rises from 4.2 / 4.3 ms below 50 tiles to 12.6 / 10.4 at 150–199. **[A12](rehearsal-performance.md#main-thread-work-proportional-to-change-a12-december-20) final FAIL** worst active 10 s 20.4 / 27.8 fps (session 42.2 / 48.4) on 600 s mixed sessions of the `b7a1894e` world with every A12 desktop change. Load 5.29 → 5.01 / 4.41 → 6.48, swap 895 MiB, indicative. At 1440 the native tick fell to 11.8 ticks/s after the drill. Cut installs still grow with the drawn wall (p50 9 → 77 ms at 1440, 9 → 29 ms at 1050). Tool-motion frames take 2.6 / 3.3 ms CPU to submit p50 / p95. The tumour rim is posed in the vertex stage. **[A11](rehearsal-performance.md#drawn-physical-effect-a11-december-20) final FAIL** worst active 10 s 14.9 / 26.9 fps (session 41.1 / 45.8) on 600 s mixed sessions, 1440 indicative (load 6.73), 1050 quiet (2.77). Late-session cuts carry 44–48 ms of unit install per frame (band re-pose, accepted surfaces, sliver protection). Wall films, program recompiles on replaced bone walls and full head-index uploads were removed. Six against four workers trades frames for ticks in drilling. **[A11](rehearsal-performance.md#drawn-physical-effect-a11-december-20) baseline PASS** worst active 10 s 33.3 / 33.1 fps (session 49.8 / 49.4) on 240 s mixed sessions of `c19ce1a3`, quiet, load 2.94 → 3.76 / 3.38 → 3.91, swap 927 MiB. **[A10](rehearsal-performance.md#sixteen-milliseconds-of-scripting-per-frame-a10-december-18) FAIL** worst 10 s cuts at 280 / 190 s gave 17.6 / 29.6 FPS. All 23 / 7 long tasks there overlapped viewer installs. Original stale 1812/20323 and 1487/21226, older wall 0/20156 and 0/21046. Indicative at 1440 / 1050, load 2.96 → 3.34 / 3.28 → 3.09, swap MiB 1393 → 1345 / 1337. **[A9](rehearsal-performance.md#changed-native-blocks-and-pose-updates-a9-december-18) FAIL** worst 10 s at 1440 and 1050 were cuts at 410 and 170 s, 26.4 and 27.1 FPS. Original stale 1737/20572 and 1573/20268, older wall 0/20437 and 0/20010. Indicative, load 2.81 → 2.94 and 3.35 → 2.71, swap MiB 969 → 961 and 961 → 961. **[A8](rehearsal-performance.md#native-renderer-tasks-and-first-response-a8-december-16) FAIL** worst 10 s 25.8 and 25 FPS with no long tasks in either minimum. Active maxima 103 and 82 ms. Original stale 1374/18190 and 1600/18907, wall older than drawn pose 0/18078 and 0/18718. Indicative at 1440 / 1050, load 2.28 → 6.17 / 4.14 → 3.04, swap MiB 1168 → 3777 / 3364 → 3951. **A7 FAIL** worst 10 s 24.96 and 26.2 FPS on return cuts. Original stale 1714/17539 and 1106/17919, wall older than drawn pose 0/17353 and 0/17772. Steady contact held 7/115 and 0/57. **A6 FAIL** worst 10 s 14.47 and 27.29 fenced FPS, 1034/13073 and 999/12613 stale. Zero older walls in 13073 and 12578 comparisons. Held 1068/13273 and 1044/12742 frames, waits 14.7/32.5 and 14.6/32.8 ms p50/p95. Steady contact met the 5% limit at 0/85 and 1/84 held. **[A4](rehearsal-performance.md#first-visible-response-and-geometry-with-its-pose-a4-december-15)**: the worst 10 s windows were 28.9 fenced FPS (FAIL) and 33.8 (PASS). No presented frame drew a POSE newer than its geometry: the wall older than the drawn POSE was **0 of 11,717 and 0 of 13,737** frames (A3: 1,438 and 1,565). The original stale flag still counts 886 and 910 frames. The viewer held pose and geometry together at the older tick in 7,140 and 6,474 frames. The hold wait was 58 / 273 and 45 / 152 ms (p50 / p95). **A3 PASS for throughput** at 31.5 and 34.3 fenced FPS in the worst 10 s. **Freshness FAIL** with 890/12688 and 934/13138 flagged stale. The additional wall check found 1017 and 1124 older walls without flags. NOT MEASURED in a qualifying session. Native world, hands only, indicative: 40.5 and 41.1 FPS, worst 10 s windows 31.2 and 30.4. Native A1 cut, 1440 × 900 and 1050 × 720 (three-run medians under load 3.93–9.68 and 3.08–4.83, indicative) gave 40.7 and 39.3 FPS, with 32.8 and 32.5 in the worst active windows. Native V1 filtered cut at the same sizes gave 46.7 and 48.0 FPS, worst full 10 s windows 32.8 and 32.7 (indicative medians of three). V2 gave 45.3 and 45.8 FPS, with 48.4 and 46.3 in the lowest full 10 s windows including idle time (three-run medians, filtered session under shared load). S5 full programme (indicative, as for physical time): 1440 × 900 39.2 FPS, worst window 22.4 (cutting, with a view); 1050 × 720 29.4 FPS, worst window 8.0 (fluid at 200 s, the load reaching 8.9). FAIL. A2 traced the two largest installation costs to full-sheet posing and accepted surface sampling. The native path now indexes both by rest position. [Delivery measurements](rehearsal-performance.md#native-frame-delivery-a2-december-14). A2 final native programmes, indicative, 1440 / 1050, reached 41.26 / 40.57 FPS, worst windows 23.2 / 28.7. Stale 3,297 of 12,321 and 2,577 of 12,796. FAIL. [Delivery and replay](rehearsal-performance.md#native-frame-delivery-a2-december-14). | `a1/large-*` and `a1/small-*`, `u3/native-*-f`, [V1 timing and load](rehearsal-performance.md#native-continuous-cut-v1-december-14), [V2 timing and load](rehearsal-performance.md#native-rim-and-field-pacing-v2-december-14) |
| Input to visible response | two clocks, each p95 under 100 ms (owner, December 20): tool response from every input; physical effect from the engine tick that first produced it, or from the input when the tool was already in contact; approach is its own stage; every input outcome counted, none lost, no growing backlog | **[R2 sessions](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21) FAIL, indicative, 1440 / 1050, p50 / p95 ms.** Tool response 64 / 192 and 65 / 239 ms. First contact, from the effect tick, 91 / 179 (50 inputs) and 88 / 204 (86); its largest stage is the cut's wall rebuild (27 / 71 and 29 / 107). Unloaded cutting 143 / 463 (9) and 145 / 239 (20); at 1440 the install-credit hold is 40 / 148. The sustained and loaded classes are NOT MEASURED: the retractor's hold was not kept in either run (`holdKept` false; step d failed in all four 1050 cycles), so their inputs were not under a real hold. Lost 0 and 0. Engine-response unexplained 4 and 1. At 1440, 3 were bipolar heat applies, fixed by `30645f31`, and 1 was the programme's aim. Tip-in-view (A3) unexplained 30 and 45, almost all tips off screen while the camera was in the automatic inspection (see the frames row). The backlog grew at 1050: 1.17 ticks/min, a peak mean of 86 owed at 450 s in a hold-cut with liquid (soft 15 ms plus fluid 6 ms per tick). **[R2](rehearsal-performance.md#contact-round-trip-on-the-default-renderer-r2-december-21) split of the same quiet session, p50 / p95 ms.** First contact 104 / 407: largest stages the cut's wall rebuild in the band worker (22 / 131) and a later unit drawn instead (0 / 142). Sustained manipulation 74 / 155 (12 inputs). Loaded cutting 159 / 305 (8 inputs, too few for a p95): the engine's tick (30 / 79) and the wait for it (10 / 58) dominate. Unloaded cutting 158 / 299: wall rebuild 21 / 66 and install-credit wait 10 / 70. In contact the engine side averages about 81 ms before the unit leaves. **[R1](rehearsal-performance.md#default-renderer-on-recorded-units-r1-december-21) default renderer, quiet session FAIL.** Tool response p50 / p95 73.7 / 471.0 ms (420). First contact from the engine change 99.5 / 406.7 ms (50), against 258 on the direct path. In contact from input 163.1 / 321.6 ms (98), against 646. Lost 0, unexplained 9 (tool) and 19 (A4) of 604. Replays carry no inputs and do not measure this row. **[A14](rehearsal-performance.md#first-drawn-contact-a14-december-20) direct path FAIL** on the same quiet-start runs. Tool p95 505 / 362 ms, physical p95 624 / 416 ms. First contact 258 / 300 ms from the effect tick, further contact 646 / 437 ms from input. In-contact cuts took 571 / 206 ms from the effect tick. No lost inputs, 12 / 22 unexplained in A4, 5 / 16 for tool response. The backlog grew at 1440. **[A13](rehearsal-performance.md#install-proportional-to-change-a13-december-20) FAIL** tool response p95 329 / 235 ms and physical effect 303 / 338 ms (first contact 261 / 274, already in contact 378 / 350) at 1440 / 1050. No lost inputs. A4 unexplained 13 / 28, response unexplained 11 / 21. Indicative 600 s runs under the loads in the frames row. **[A12](rehearsal-performance.md#main-thread-work-proportional-to-change-a12-december-20) final FAIL** clock 1 p50/p95/p99 80/746/1817 and 70/461/2587 ms, clock 2 106/655/746 and 117/323/589 ms (in contact p95 746 / 323) at 1440 / 1050. The 1440 run lost its physics tick after the drill (124 ms mean). Unexplained 1 / 48, lost 0. At 1050: 30 off-screen moves from late-cycle aims outside the view, and 14 hidden-drill withdrawals, a class fixed after the run. The pre-stroke query is 62–68 ms p50 of Python `choose_stroke` plus a 15 ms view-world restore, and gates the command (physics side). **[A11](rehearsal-performance.md#drawn-physical-effect-a11-december-20) final FAIL** clock 1 p50/p95/p99 76/301/618 and 62/338/3710 ms, clock 2 123/347/607 and 94/423/614 ms (first contact p95 164 / 180, in contact 347 / 423). Unexplained 6 / 5, lost 0. One credit kept, because a two-credit pipelined variant raised clock 2 p95 to 2,568 ms. The largest in-contact stage is the pre-stroke query on Space (78–96 ms). **[A11](rehearsal-performance.md#drawn-physical-effect-a11-december-20) baseline FAIL** clock 1 (tool response) p50/p95/p99 54/213/616 and 54/216/327 ms, clock 2 (physical effect) 106/312/593 and 105/285/599 ms at 1440 / 1050; unexplained 2 / 2, lost 0. Quiet, load 2.94 → 3.76 / 3.38 → 3.91, swap 927 MiB. **[A10](rehearsal-performance.md#sixteen-milliseconds-of-scripting-per-frame-a10-december-18) FAIL** engine response p95 215.9 / 240.6 ms, unexplained 10 / 11, lost 0. A7 524.7 / 667.8, A4 907.7 / 1359.7, A3 907.7 / 1048.2 ms. A preceding wall install still dominates the cut publication tail. Indicative at 1440 / 1050, load 2.96 → 3.34 / 3.28 → 3.09, swap MiB 1393 → 1345 / 1337. **[A9](rehearsal-performance.md#changed-native-blocks-and-pose-updates-a9-december-18) FAIL** first engine response p95 242.7 and 253 ms, unexplained 7 and 8, lost 0. A7 585.4 and 598.7, A4 703.8 and 898.2, A3 905.9 and 928.3. Prior install credit still dominates cut publication. Indicative, load 2.81 → 2.94 and 3.35 → 2.71, swap MiB 969 → 961 and 961 → 961. **[A8](rehearsal-performance.md#native-renderer-tasks-and-first-response-a8-december-16) FAIL** p95 313.7 and 240.1 ms to presented engine motion, card or effect. Losses 0, unexplained 5 and 6. A7 p95 594.7 and 374.4, A4 726.3 and 984.6, A3 918 and 994.1 ms. Indicative at 1440 / 1050, load 2.28 → 6.17 / 4.14 → 3.04, swap MiB 1168 → 3777 / 3364 → 3951. **A7 FAIL** p95 field or card 649 and 636.6 ms, field only 1058.7 and 1319.3, tip in view 919.2 and 1222.5. A7 lost zero, unexplained 6 and 5. **[N4](rehearsal-performance.md#native-cutting-strokes-and-grasp-approach-n4-december-15)** FAIL. First-visible p95 was 1173.2 ms with 5 unexplained (1 hidden) at 1440, load 3.72 → 2.97, swap 2715 MiB. At 1050 it was 1057.5 ms with 3 unexplained (2 hidden), load 3.21 → 3.71, swap 2715 → 2707 MiB. None lost. **A6 FAIL** first-visible p95 1147.2 and 590.6 ms, tip-in-view 561.9 and 656.8 ms, cut 291.2 and 290 ms. Zero lost, seven unexplained per size on the first meter. Every episode ended at zero owed ticks. Backlog PASS and NOT MEASURED respectively. **[A4](rehearsal-performance.md#first-visible-response-and-geometry-with-its-pose-a4-december-15) FAIL**: input to first visible response was 630.1 ms p95 at both sizes (p50 152.2 and 106.7). A3's tip-in-view meter is kept beside it at 638.3 and 711.1. Unexplained inputs were 17 and 15 (A3 meter 17 and 18), none lost. A move with nothing else happening passes at p50 46.0 and p95 70.6 ms. The tail is a tool outside the view volume, a parked exchanged tool and the geometry hold. **A3 FAIL** at 554.1 and 724.1 ms p95. Each had eight unexplained and zero lost inputs. Backlog passed. Tool exchanges waited for a visible tip and holds waited for an effect. FAIL on the Python tick (December 13: p50 74 ms, p95 1,264 ms; 4 of 57 unexplained). Native world, hands only, indicative: p50 40.7 and 37.8 ms, p95 75.6 and 88.6 ms at the two sizes; 5 and 2 of 60 inputs unexplained. Native A1 cut, 1440 × 900 and 1050 × 720 (three-run medians under load 3.93–9.68 and 3.08–4.83, indicative) gave p50/p95 98.2/974.5 and 82.4/930.2 ms, with one of 45 inputs unexplained at each size. Native V1 filtered cut at the same sizes gave 65.0/232.3 and 59.4/204.8 ms, one of 45 unexplained in every run. Both sizes had 10.4% stale frames and backlog growth in two of three runs. FIELD to settled frame took 51.6/120.8 and 55.1/113.6 ms (indicative medians of three). V2 FAIL at both sizes, indicative medians of three. Input p50/p95 was 76.3/388.2 and 67.9/388.5 ms, FIELD to settled frame 117.4/630.0 and 157.7/404.4 ms, stale frames 45.1% and 39.8%. Backlog grew in one large run. One input was unexplained in one run at each size, none lost. Native cut session, 1440 × 900: before S3 (lead) p50/p95 112/325 ms; after S3 90.1/335.9 ms (39 matched); 1050 × 720 106.5/5,242.7 ms under swap growth. After S4 (indicative, as for physical time): p50/p95 80.4/526.4 ms (37 matched) and 79.5/307.3 ms (38 matched); one unexplained input of 45 at each size, none lost. FAIL, following the tick. S5 full programme (indicative): 1440 × 900 p50/p95 63.6/1,057 ms over 111 matched inputs, 47 of 198 unexplained, stale geometry 2,453 of 11,061 frames, owed ticks mean 5.8 (max 96; N2 217 and 858); 1050 × 720 75.7/727 ms over 110, 59 of 217 unexplained, stale 2,378 of 8,611, owed ticks mean 11.4 (max 187), none lost. FAIL. A2 distinguishes an invisible or missing fence from a missing effect and requires the installed mesh to agree with the accepted POSE. [Input record](rehearsal-performance.md#native-frame-delivery-a2-december-14). A2 1440 / 1050 p50 77.8 / 89.8 ms, p95 1,271 / 753 ms. None lost, 15 of 209 / 17 of 249 unexplained. Owed ticks grew at both sizes. FAIL. [Breakdown](rehearsal-performance.md#native-frame-delivery-a2-december-14). N3 (confirmation sessions, 1440 × 900 and 1050 × 720, indicative at load 4.5 to 6.0): 251 and 257 inputs, none lost, 30 and 13 unexplained (N2: 69 and 70), 16 and 11 counted as `outside-view` (an accepted placement, withdrawal or exchange the viewer marks off screen, never a measured response); what remains is a `move` with the tip off screen (17 and 3), the hidden mesh of a withdrawn or released tool (6 and 4), and `apply` or `release` rows without a fenced change. FAIL. [Accounting by class](rehearsal-performance.md#the-session-programme-completes-on-the-native-world-n3-december-14). | `a1/large-*` and `a1/small-*`, same, [V1 timing and load](rehearsal-performance.md#native-continuous-cut-v1-december-14), [V2 timing and load](rehearsal-performance.md#native-rim-and-field-pacing-v2-december-14) |
| Memory | at most 10 MiB/min per process over at least 120 s | **[R2 sessions](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21), after 120 s: FAIL at 1440, PASS at 1050, indicative.** Renderer / GPU / main / sidecar MiB/min were +22.7 / +2.3 / +4.5 / −0.8 at 1440 and −43.6 / −3.1 / +8.2 / −3.9 at 1050. The renderer's identified retainer is the dense native cavity clip, which grows with the bounding box of all cuts. The sparse clip that bounds it by the cut cells is parked, unproven in WebGL ([record](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21)). **[R1](rehearsal-performance.md#default-renderer-on-recorded-units-r1-december-21) default renderer, quiet session FAIL.** After 120 s, renderer / GPU / main / sidecar slopes were +25.0 / −7.1 / +11.1 / −50.8 MiB/min, V8 used +2.5 and backing +9.8. Over the budget span they were +61.5 / −9.6 / +18.1 / −37.8. On replays the renderer working set was +1.4 and −3.2 MiB/min at 1440 and −53.6 at 1050 after 60 s. The page allocated 2.4 GiB/min at 240–300 s on `a03832ac` against 3.0 for HEAD. **[A14](rehearsal-performance.md#first-drawn-contact-a14-december-20) direct path FAIL at 1440, PASS at 1050** on the same runs. Budget renderer slopes +32.05 / −103.95 MiB/min. Post-120 s renderer / GPU / main / sidecar slopes −22.2 / +8.8 / −23.5 / −5.2 and −147.1 / −7.1 / −24.7 / −76.1 MiB/min. High allocation continues. **[A13](rehearsal-performance.md#install-proportional-to-change-a13-december-20) FAIL** at 1440 / 1050 after the first 120 s. Renderer / GPU / main / sidecar MiB/min +70.5 / +0.8 / −1.3 / +8.6 and +81.5 / +4.8 / +2.5 / +21.8. V8 used +3.8 / +5.9. Sampled peaks 4431 / 4835 MiB. Same indicative sessions as the frames row. **[A12](rehearsal-performance.md#main-thread-work-proportional-to-change-a12-december-20) final FAIL** renderer / GPU / main / sidecar MiB/min −17.1 / −0.6 / −11.3 / −11.5 (1440, 617 s, physics-limited) and +15.0 / −6.6 / +19.1 / −46.5 (1050, 570 s). A11 had +78 / +66 renderer. Boxed doubles in the per-unit hot loops are gone: tile reader 1,237 → 6, protection 973 → 1.4, `poseVertex` 483 → 67, probe 435 → 7 MiB/min. The liquid level search went from 3.5 MB to 0.26 MB per record. The page still allocates 6.5 GiB/min, led by the deformation record and the liquid record. **[A11](rehearsal-performance.md#drawn-physical-effect-a11-december-20) final FAIL** renderer / GPU / main / sidecar working set +78 / −8 / +22 / −10 and +66 / −2 / +21 / −6 MiB/min over 570 s. The owner is V8 heap capacity in the page and the material band worker (dump: worker total 21 → 93 MiB, used 20 → 23), not textures, buffers or retained units. JS live growth after warm-up is about 6.6 MiB/min. **[A11](rehearsal-performance.md#drawn-physical-effect-a11-december-20) baseline FAIL** renderer +173 / +116 MiB/min over 210 s (GPU −9 / −1, main +34 / +34, sidecar −38 / +12), quiet, load 2.94 → 3.76 / 3.38 → 3.91, swap 927 MiB. **[A10](rehearsal-performance.md#sixteen-milliseconds-of-scripting-per-frame-a10-december-18) FAIL** renderer / GPU / main / sidecar slopes +116.38 / +0.13 / +29.97 / +1.99 and +82.53 / +0.37 / +33.54 / +4.87 MiB/min. Known draw storage fell in both. Indicative at 1440 / 1050, load 2.96 → 3.34 / 3.28 → 3.09, swap MiB 1393 → 1345 / 1337. **[A9](rehearsal-performance.md#changed-native-blocks-and-pose-updates-a9-december-18) FAIL** renderer / GPU / main / sidecar MiB/min +127.67 / +0.07 / +26.46 / −18.77 and +88.25 / +0.82 / +16.23 / +2.04 over 452.22 and 451.95 s. Indicative, load 2.81 → 2.94 and 3.35 → 2.71, swap MiB 969 → 961 and 961 → 961. **[A8](rehearsal-performance.md#native-renderer-tasks-and-first-response-a8-december-16) FAIL** renderer / GPU / main / sidecar MiB/min −250.38 / −28.22 / −32.90 / −123.11 and +11.67 / −1.69 / −6.29 / +4.91. Late pressure drove the larger window below zero. Over seconds 30–240 there, renderer +56.63 and main +29.45. Indicative at 1440 / 1050, load 2.28 → 6.17 / 4.14 → 3.04, swap MiB 1168 → 3777 / 3364 → 3951. **[M2 FAIL](rehearsal-performance.md#final-m2-memory-gate)**. Both 420 s programmes completed with recording off. Renderer / GPU / main / sidecar working set in MiB/min. 1440 × 900, load 4.02 → 4.71, swap 5004 → 4788 MiB, −39.17 / −3.05 / −7.08 / −7.70. 1050 × 720, 3.91 → 4.53, 4748 → 4548 MiB, **+77.12** / −20.15 / +4.97 / **+22.09**. Largest sampled totals 4452 and 4278 MiB. [Attribution](rehearsal-performance.md#native-renderer-allocations-and-warmed-resets-m2-december-15) and [ordered stream ownership](rehearsal-performance.md#ordered-native-stream-storage-m2-december-15). **[M1 FAIL](rehearsal-performance.md#final-m1-memory-gate)** with recording off, after streaming the verifier histories and reusing native wet-floor probes. Renderer / GPU / main / sidecar in MiB/min. 1440 × 900, 395 s fit, load 4.29 → 6.60, swap 5018 → 5717 MiB, **+24.78** / −13.54 / −1.34 / −4.60. 1050 × 720, 397 s, 3.55 → 3.88, 5461 → 5403 MiB, −52.96 / −7.13 / −10.29 / −4.04 (NOT MEASURED under load, no hold formed). | `testcases/outputs/sandbox-20261214/m2/` and `m1/` |
| Footprint | app and engine at most 8 GiB physical | **M1 within limit** at 4656.1 / 4574.2 MiB peak under the loads and swap in the Memory row. **A7 PASS** peaks 4664.2 and 5013.2 MiB. Renderer working-set slopes **FAIL** at +37.72 and +190.21 MiB/min. **A6 PASS** sampled footprint peaks 5169.1 and 4604.1 MiB. Renderer working-set slope **FAIL** at +187.36 and +31.10 MiB/min after releasing obsolete wall revisions. **A3 PASS** at 4545.1 and 4717.2 MiB peak. All process slopes passed including renderer −40.47 and −38.03 and GPU −23.87 and −21.76 MiB/min. MET in the N2 sessions (December 14, indicative, `footprint` of every process): 1440 × 900 peak sidecar 1,189 MiB, renderer 2,562, GPU 1,180, main 144, sum 4,610 MiB; 1050 × 720 sidecar 1,124, renderer 2,505, GPU 1,029, main 218, sum 4,284 MiB ([N2](rehearsal-performance.md#the-session-programme-on-the-native-world-n2-december-14)). Earlier working-set peaks, indicative: sidecar 290 MiB, renderer 1.0 to 1.3 GiB, GPU 0.28 GiB, main 0.2 GiB. In the V1 cut, peak renderer working sets were 2,467 and 2,428 MiB at the two sizes (indicative medians of three). | same, [V1 timing and load](rehearsal-performance.md#native-continuous-cut-v1-december-14) |
| Reset | visible within 2 s; at most 100 MiB retained growth over 10 identical warmed resets | **[M2 PASS](rehearsal-performance.md#final-m2-memory-gate)** at 1440 × 900, recording off. Three consecutive ten-Reset runs finished −575, −721 and −597 MiB from warm-up. Worst 846.4 ms, all baseline ids and digests matched. Load / swap MiB 3.88 → 4.36 / 4548 → 4540, 3.94 → 4.08 / 4540 → 4516, 3.93 → 6.63 / 4508 → 4460. **[M1 FAIL](rehearsal-performance.md#final-m1-memory-gate)** at 1440 × 900, recording off. Load 3.78 → 5.04, swap 5403 → 5364 MiB. Median 838.3 ms, maximum 1057.7 ms, baseline matched every time. Ten warmed Resets ended +274.9 MiB above warm-up (+318.9 from cycle one). A repeat ended −70.1 MiB (3.75 → 3.15, 5024 → 5156 MiB). **A6 PASS** hidden native 1440 × 900, load 2.25 → 3.92, swap 1893 MiB (indicative). Ten warmed Resets took at most 742 ms to visible, with total footprint 331.1 MiB below warm-up at the end and a peak of 4463.3 MiB. **A3 PASS for Reset** at 1440 × 900 (load 2.62 → 3.84, swap 1941 MiB, indicative). Ten warmed cycles, worst 794 ms, −723.1 MiB retained. The fixed cycles ended before the programme duration target and the slope window was too short. N2 (December 14, native world, indicative, load 3.7): ten warmed resets with the same short cut between them. Reset-to-visible median 1.08 s but two of the ten 5.9 s (max 5.98 s): FAIL at the maximum, the other eight 0.99 to 1.11 s. Footprint sum after the warm-up 4,139 MiB, after the tenth 4,078 MiB (−61 MiB, the bound is met against the warm-up); from reset 1 to 10 +373 MiB (renderer sawtooth 1,792 to 2,200 MiB, sidecar +41, slope 5 MiB per reset), so retained growth is not shown. Every Reset: 600 emptied cells, 0 removed sub-samples, no hold, one baseline digest S5 (December 14): the session keeps the native scene and the settled baseline of its committed start, and a Reset restores it in a new runner with no scene build and no settle. Ten resets through the bridge on the real start (stop, `resetPractice`, new episode, first frame; load 5.4): median 217 ms, max 234 ms (rebuilt each time, `episode-rebuild-reset`: 389 and 443 ms); identical baseline bytes to a rebuild (`tests/test_physics_episode.py`). In the four S5 app sessions (indicative, load 2.6–8.9) ten Resets reached a running field in 0.7 to 1.2 s (median 0.9 s) except one at 9.1 s, when the desktop stopped the episode because the renderer had not consumed an episode FIELD; the engine's own part is under 0.5 s, so that outlier and N2's 5.9 s ones lie in the desktop's field delivery under load. FAIL at the maximum. A2 reproduced a discarded FIELD left outstanding until the five-second main-process timeout. A native Reset now retires the old display queue while joining the writer. [Delivery measurements](rehearsal-performance.md#native-frame-delivery-a2-december-14). A2 ten warmed Resets, indicative, median 786 ms and maximum 855 ms. Same baseline every time. Footprint +32.9 MiB from warm-up, +104.9 MiB from Reset 1. Fixed cycles completed before the duration gate. [Measurements](rehearsal-performance.md#native-frame-delivery-a2-december-14). | same |
| Persistence | physics continues idle; cuts, history, holds, fragments, injury and fluids survive tool changes and A → B → A; Pause freezes time, Resume adds no catch-up | **A7** both programmes completed all steps and three Resets each. Measured removal, hold, liquid, further growth and Reset rows passed. This covers only those sampled effects. **A6 PASS** for persistence of removal, hold and liquid and further cutting at A at both sizes. PASS on the Python engine (history restored from the dormant store, holds survive tool changes, ledger closes, reset equality). PARTIAL on the native world. N2 (December 14) measures the session rows from the native world in the hidden app (removal and hold kept across A → B → A, the liquid ledger, Reset to the baseline digest) and a retractor hold survives its hand changing tool from the tray. A 5 mm side press held 18.187 mN with a 0.00034% range over 20 s after relaxation. The same arm stayed loaded through A → B → A and the other hand's press. A jaw grip and parked tool also survived 120 s idle. Pause, restore, command-log replay and reset passed. Other families still need joint qualification. Gravity (P3a): the settle is in the baseline snapshot, so Reset restores it without re-settling. A settled region skips its solve while nothing acts on it. Snapshot, restore and digest are equal mid-fall and mid-swing, with identical bytes at 1, 2 and 4 workers. Command-log replay from a mid-fall snapshot gives the same digest. Fluids (P5a): snapshot, restore and a fresh world give equal digests mid-flow; runner command-log replay with irrigation and suction gives the same digest and Reset returns the baseline liquid (the solve's warm-start heads are archived; a substep that moves nothing changes no state, so skipping rest is exact); single-threaded, so worker counts do not apply. | `tests/test_surgical_episode_persistence.py`, [P2c tests](../tests/test_physics_grasp.py), [P3a tests](../tests/test_physics_gravity.py), [P5a tests](../tests/test_physics_fluid.py) |
| Free interaction (phase 2) | free cuts, grasps and tool interactions on available anatomy; resistance and damage from tool geometry and material response; no authored seams, grip points, procedure gates or erase brush | **Close of December 21, open gaps a user meets.** (1) Retraction cannot yet be shown to change what can be reached: vessels and the tumour rim are fixed stiff labels, so a blade beside them stops after a fraction of a millimetre of cortex. The hold law itself is sound: a retractor placed with G stays a fixed obstacle that keeps its soft load; the 2.5 N in the X2 probe was the hand pressing a vein (the card now says so, `03d209ca`). A placed retraction on soft cortex clear of stiff labels is NOT MEASURED. (2) A retractor pushed past 10 kPa (ASSUMED) removes cortex, because the puncture rule applies to every tool but dissectors and elevators; not changed. (3) The light-press key (R) is not in the app: its check through the keys failed and it is parked as a patch, so a scalp incision by ordinary keys is still NOT DONE. (4) Unpointed Brings take only clear ways, pointed Brings stay where they met tissue (`d4c1ec17`), the planner sweeps the tissue as it is now (`603424c2`); the first-contact stop is off by default. (5) Any hand input ends the cut inspection and shows the instruments (`0be2a92b`, `777430d5`). **[X2 accessibility](rehearsal-performance.md#accessibility-demonstrated-physically-x2-december-21) half FAIL.** On PTNT_9458 a drawn tumour place (C1) is physically unreachable through ordinary controls: the CUSA stops 5.52 mm short on a reconstructed Vein at the 10 N cap and Space is refused ("a vessel blocks the cutter"), while the Bring query offers the place; 0 of 6 tilts (31–72°) reach it. A hand-pushed retractor met a vein too (target moved 0.007 mm); a retractor held with G keeps its pose but carried 2.3 mN. Reach after a change of exposure, removal there and persistence are NOT DONE: vessels and the tumour rim cannot be displaced in this model (a model limit, not anatomy), and the hold law is with the bone unit. **[P3c](rehearsal-performance.md#free-deformable-pieces-p3c-december-20) FAIL in the app.** Forceps lifted a free fixture by 4.972 mm, carried it clear and extracted 4096 samples. Neither of two CUSA attempts on PTNT_9458 freed a resolved cortical or tumor component. No free brain grip or extraction was demonstrated there. **[S10 contact](simulator-qualification.md#s10-contact-qualification-december-16) remains opt-in.** The 20 s hold preserved load (load 2.55), but B1 blade transmission rose to 23.99% (load 3.48–3.55), mesh refinement still failed and five of six recordings exceeded 0.1 mm sampled soft overlap (loads 3.20–8.19). No default change. **[N4](rehearsal-performance.md#native-cutting-strokes-and-grasp-approach-n4-december-15)** Native CUSA checks the feed for retained fragmentable tissue before powering. The plain check passed 65/65 at 1440 (load 3.81 → 5.91, swap 1885 MiB). At 1050 the repeat passed 64/65 (load 3.35 → 4.67, swap 2739 MiB). The forceps arrived but found no material between the jaws. P6: native fixation and sutures carry load and fail, scalp clips press wounds, dressings are nonabsorbent rigid pads (assumed device parameters, `tests/test_physics_grasp.py`). The dissector and elevator open one sample along labelled interfaces by tangential work (assumed toughness; Cutting v7). Native probe and pointer apply outcomes carry site evidence or unknown and registered navigation respectively (`tests/test_physics_episode.py`). STARTED (P2a, native world): tools no longer pass through anatomy. Bone and other static material stop a tool within 0.05 mm with the hand's force capped (10 N default, `CONTACT_FORCE_LIMIT`); soft tissue deforms under a tool and pushes back with the solver's force (Hertz and flat-punch force within 21 % on the Sandbox's 2 mm elements); each hand reports its contact force and the app shows contact on the hand card. P2c grasps between closing jaws, places a tool under load, seals a suction mouth and extracts detached objects beyond the exterior bounds. Cutting v8 uses the same element-centre tensile strain for damage and release on the distributed grip patch, including its breaking tick. The v6–7 local indentation check had torn the patch before slip and clamp overload. Synthetic slip, tear and clamp loads are 2.047, 4.861 and 2.052 mN against 2.000, 4.766 and 2.000 mN; seal failure was within 1%. On PTNT_9458 the retractor still carried 0.459 mN while the neighbouring inactive CUSA carried 0.351 mN. The desktop hand bits report grips and holds. Native commands support exchanges under load, but the desktop tool picker still requires release. Earlier P2a limits included cutting, removal, vessels and membranes. In that version an insertion deeper than the 12 mm active soft box is stopped by the tissue left outside it; the indenting tick is 37 ms p50 at load 6.4. P2b cuts by law on any anatomy: the CUSA removes cortex at its rate law wherever it is held and the cavity is drawn; a scalpel cuts by one energy balance on the area it sweeps, whether pushed, drawn or closed as scissors (P2b2). P4a charges every cleared sample to its own material within the paid blade pose. The layered B2 coupon retains all bone under 0.1–5 N draws. Under Cutting v9, blunt indentation tests local tensile strain only at Gauss points inside the loaded piece and splits that piece through the failure site. The inactive CUSA at 2.999 mm on prepared PTNT_9458 moves the cortex 2.744 mm (v8: 1.131 mm); all 48 same-state comparisons converge within 9.36e−7 relative displacement. Sharp contacts keep the v8 split. All six intact pass-depth checks at 4 N pass without removing bone, but median hand force is often zero; monotonicity under a force sweep is unqualified. The active burr and side cutter also remove soft tissue and record rotary laceration. The hand card reports removal or why none happened. In the Python engine the scalpel still cuts the planned incision (or anywhere under `exposureGateRevision: 1`), flaps fold about a hinge chosen by rule, grips are published points N3: where a hand works is asked of the world, not of a fixed separation from the other tip: the nearest reachable registered site from which the hand's tool has a clear approach given every other tool in the field now (the other hand's tool and each placed instrument), the corridor's axis first, a way in from outside when the straight line meets the rim of the opening, and a sentence on the card when no way is clear ([how](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate), `src/resectionlab/physics_clearance.py`, `tests/test_physics_clearance.py`). | `tests/test_physics_contact.py`, `tests/test_sandbox_intact_start.py`, [P2c tests](../tests/test_physics_grasp.py), [P2b tests](../tests/test_physics_cutting.py) |
| Gravity and dynamics (phase 3, reference C) | one gravity vector in patient coordinates; free fall 49.03325 mm and 0.980665 m/s after 0.1 s, hinge torque, momentum and energy within 1 %; penetration at most 0.1 mm; no tunnelling at 0.1, 1 and 5 m/s | **Deformable after separation FAIL.** [P3c](simulator-qualification.md#free-deformable-pieces-p3c) is opt-in for new default-law worlds. The synthetic block fell 49.03325 mm in 0.1 s and landed within 0.000058 mm of its floor. A staged cortical element gave a worst 1.1 ticks/s outside held cuts and 250 failed brain solves in 1441 ticks. [D2](rehearsal-performance.md#thin-stiff-layers-d2-december-20) gives new worlds an explicit whole-step stop on failure. The opt-in sheet met the bipolar and off-plan incision timing targets in replay. It still fails held cutting (34.6 ticks/s), [scalp strength and dura refinement](simulator-qualification.md#thin-stiff-layers-d2-december-20). With free-soft 2 the 120 s sessions needed 128 and 1 fallback ticks. The default still rigidifies detached pieces. PARTIAL. Q1 ([Q1 table](simulator-qualification.md#qualification-status-q1-december-14)): C1–C4 4 PASS, 0 FAIL, 0 NOT MEASURED (the frozen dt sweep is the refinement; rigid primitives have no mesh). R1 passes C1–C4 on the rigid core. P3a: one vector from the posture drives the soft, rigid and grasp families, and the camera is no input. Tissue has per-label density, buoyancy in CSF and a settle at activation: a column matches ρgL²/2E within 0.34 %, and a rotated posture rotates the sag to 1.3e-8. Scalp and dura are deformable tied layers. Material cut free becomes rigid bodies: free fall 49.03325 mm at 0.1 s, rest on dura without penetration, grasp and lift, and a soft cube onto its kerf floor. P3b2 restores the six prepared drop, floor and press checks. **Two-way contact of free bodies with soft tissue FAIL**. Rigid archive 8 defaults to one-way support (`bodySoftRevision=1`) and checks bodies before soft contact and before cutting. Experimental revision 2 remains unstable on the prepared head. Revision 3 passes the block but rejected all three exposed-field impacts and missed the tick budget on scalp. Soft tissue in air rests on anatomy: hinge torque within 0.0001 %, and a scalp flap swings back to rest with penetration at most 5.1e-6 mm, synthetic and on the intact start. The earlier 24-sample bone loss and shallower repeat pass did not recur in the six Cutting v9 intact-start draws (see Free interaction). [Let go or L](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) releases the native hand tool. P3b adds carry and [impact checks](simulator-qualification.md#released-instruments-and-coupled-impact-p3b). The forceps still tear a flap tongue before lifting the 22.5 MPa scalp. Open items are the bridge reaction, soft self-contact and prestress. Two 120 s P3b coupled runs gave 6.24 and 6.08 ticks/s. With cached grid queries, one-way runs sustained 40 overall and 39.2 and 39.6 in the worst 10 s outside held cuts. Prepared forceps pickup lifted 8.25 mm, with excessive overlap during placement. | [R1](../tests/test_physics_rigid.py), [P3a](../tests/test_physics_gravity.py) and [measurements](native-core-plan.md#the-resident-world-of-december-14-_physics_cpp) |
| Bone (phase 4, reference D) | arbitrary kerfs, drilling, fracture, fragments; calibrated work, resistance and heat; parietal drilling peak force 1.44 to 2.16 N (Hollensteiner 2017) | **B1 (December 20), what a user can do on the intact head:** point anywhere and bring a tool there (F); drill burr holes where they choose, which removes bone and heats it, and feel the breakthrough (natively, thrust rises to 4.9 N in the table and falls to 0 as the inner table goes, while feed surges from 2.6 to 8.4 mm/s). Not yet through the keys: an incision through the scalp to bone (no control holds a light, steady press: holding W saturates the 10 N cap, tapping it lets the scalp lift the blade, so the bone tools work through unreflected scalp); the craniotome's entry into a burr hole through that scalp; a flap held by the flap holder (its 12 mm jaws straddle islands, not a flap's edge); dural scissors (no native law). Natively the last bridge cut by the drill frees a 24 mm flap (a 2.75 g rigid body, in 2 s), and a lever on a 2 mm bridge breaks it at −5.9 % of beam theory (h/2 0.81 %). Fresh D3 (Tsiagadigui 2022 thrust): **FAIL**, +62 to +148 %. D3T (its temperature): **FAIL**, 1 of 8, with no speed-dependent heat source. Opt-in liquid cooling of wetted bone. [Record](rehearsal-performance.md#opening-the-skull-from-the-intact-head-b1-december-20). Before B1: P4a implemented; Q3 rotary revision 2, **D1 FAIL** (evaluated twice). Q3 ([table](simulator-qualification.md#qualification-status-q1-december-14)): 0 PASS, 2 FAIL. D2 (bovine calibration) is within 20 % at 11 of 12 readings through the world (3.2 mm at 1 mm/s +20.6 %; revision 1 −55 to +117 %). The law projects the edge force on the feed by the tool's profile and adds a drill point's indentation thrust, which a burr does not have. D1's second evaluation, frozen on D2 before the run: 1.376 N against 1.8 ± 0.5 N (−23.6 %; window 1.44–2.16 N; the 4.07–6.55 mm thickness band 1.372–1.376 N). First evaluation (revision 1): 11.504 N (+539 %). Refinement ≤ 0.76 %, breakouts resolved (3 at every resolution). The sub-micrometre chip load of a 40,000 rpm burr lies outside D2's range, and its size effect is not represented. Local bending and shear failure, conduction and irrigation are approximate. On PTNT_9458 a 270° cut remained attached and a longer cut released a 0.192 g island lifted 12 mm. The cuts also removed assumed dura. Kerf p95 exceeded 25 ms and settling took seconds. No crack propagation or human heat validation. | [Tests](../tests/test_physics_bone.py), [law, assumptions and measurements](simulator-qualification.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026) |
| Wet field (phase 5, reference E) | pressure-, wound- and treatment-responsive bleeding; transient transport; 10 mL in, 3 aspirated, 2 spilled leaves 5 with residual at most 0.1 %; referenced pressure-flow responses | **Close of December 21: treatment FAIL.** On the prepared start the bipolar cannot seal the session's wound under either jaw law (flow stays 62 to 77 mm³/s): pressing drives the tool through brain, Space at the opening closes on emptied cells, and on the rim the jaws seat at about one sample pitch with nothing between the tips to heat (see the Contact 10 and 11 record). Visible bleeding and pooling: NOT SHOWN in any capture. **Seen by a user ([R2](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21)): NOT SEEN; out of sight, no display defect shown.** The programme unit's 240 s session on `56bc7b6a` (1050 × 720, `p1/runs/s1050-final`) recorded each fluid body with its stills, both taken in the working view. At `session-bleeding` (171.4 s) one blood body held 268.6 mm³ in 942 cells, surface level 78.6 mm, against 93.7 mm for the cortex at the working site. At `session-wet-field` (243.1 s) it held 293.1 mm³ (93 % blood), level 79.2. Laterally both lie in the camera's field, but about 15 mm below the visible surface: under the cortex, reached through the two openings about 3 mm wide that the stills show dark. The irrigant bodies (at most 1.8 mm³, films about 0.1 mm thick) are too thin to see. A user sees blood only where a body's surface is in the line of sight: on the exposed cortex, or near the mouth of an opening. PARTIAL on the native world (P5a). Q1 and Q3 ([table](simulator-qualification.md#qualification-status-q1-december-14)): 4 PASS (E1, E2, E3 analytic; E4a calibration), 1 NOT GATEABLE (E4b), measured device and in vivo responses NOT MEASURED. E1 PASS: 10/3/2/5 mL, residual 0 quanta (0 %) at 25, 12.5 and 5 ms, no negative cell; E1b clipped. E2 bleeding and E3 suction PASS against the analytic law (0.000 %; bled and drawn volume within 0.19 %); the measured device and in vivo responses stay NOT MEASURED, so bleeding is not qualified by them. Treatment responses: flow rises with pressure and opening (nick 0.0625 mm² against transection 0.196 mm²), stops when back-pressure reaches the vessel pressure; a venous wound 1.03 mmHg above heart level stops under 20 mm of irrigant (1.60 mmHg) while an arterial one bleeds; the wound follows a 1.6 mm retraction exactly; coagulation seals in 2 ticks at 5 W and the blood ledger stops; an under-dosed seal bursts at 278 against a predicted 276.5 mmHg. Q3: the seal strength is fitted on all three E4a groups (0.0531 N/mm; +4.4, +3.4, −8.9 %; E4a's exponent −0.90 ± 0.05 supports the 1/r Laplace form). E4b is held out and **NOT GATEABLE** (SDs not readable; its means are not monotone in calibre). Second evaluation +148.9, −70.6, −72.3 %; first +138, −72, −74 %. Bipolar sealing of sub-millimetre cortical vessels, the Sandbox's default, is NOT MEASURED. Transport: tilted pools level within 2e-4 mm and re-level when the posture rotates, dam-break front within 7.6 % of the similarity solution, rim spill at the notch, drain through a later cut within 3 % under substep refinement. Real start, fluid family p50/p95, clean builds: before F2 (one run, load 3.0–3.2): pour 10 mL/s 47.6/55.3 ms, sloshing 5.6/42.7, irrigation at 4 mL/min 8.3/9.7, liquid never at rest 2.3/2.3. After F2 (five-run medians, load 3.4–5.4): pour 16.4/22.1 ms (**FAIL**, target 8; no tick over 22.6), sloshing 2.6/10.1, irrigation 2.6/3.2 (**FAIL**, target 3), bleeding wound under suction 1.4/1.7 (PASS), exact rest after 195 s of drainage at 0.11/0.13 (**FAIL**, target 0.05; that time is the soft displacement query), dry 0.001. F3 (December 14), PTNT_9458, clean builds, five-run median p50/p95 ms (one-minute load): pour 16.30/22.72 (7.17) → 15.04/20.47 (6.87), worst 29.94 (9.31) → 28.29 (6.09), **FAIL** 8 p95 and 15 maximum. The 10 mL/s request over 40 cells is clipped to room: 1.426 → 1.429 mL admitted in 1 s. Irrigation 4 mL/min 2.62/3.19 (8.61) → 2.60/3.34 (6.87), **FAIL** 3 p95. Exact rest 0.097/0.116 (8.61) → 0.002/0.002 (6.87), **PASS** 0.05; the nodal field and topology guard replaces the resting displacement query. F4 (December 15, `750561ef`) displaces liquid by the union of posed tools, parked instruments and rigid bodies. A 1 mm radius capsule raised an 8 × 8 mm pool within 0.013 mm of analytic levels at three depths. Brim spill matched the displaced samples exactly. A 48 mm³ block raised the level 0.75 mm. At rest the solver skips every tick. PTNT_9458 clean build, five-run median fluid p50/p95 ms (load) at 15 mm/s 0.002/1.021 (5.59) → 1.051/1.489 (5.80), **PASS** +0.468 ms against +1.5 ms. [Pool and cost table](simulator-qualification.md#solid-displacement-f4). S5 (December 14): the brain follows its fluid. `Soft::set_submerged_fraction` (body force (rho − f rho_fluid) V g through the dynamic step) and the fluid side's coupling (once the start declared CSF and the region's surroundings held liquid): on a synthetic skull, dura and brain a dura opened at the lowest point drains the gap, the immersed fraction falls 1 → 0.161 in 200 ticks and the brain moves −0.019 → −0.428 mm along gravity; opened at the top nothing drains and the brain does not move; a mid-drain restore reaches the same digest. The real PTNT_9458 start labels no CSF space: it never couples and keeps its declared immersion (fraction 1.0 at the end of every session, no cost), so brain shift by drainage is not exercised there. F6 and F6e (December 20): a wound bleeds what its vessel's feeders deliver. `bleedingSupplyRevision` 2 solves the wounds of a vessel as one network with one unseen tree per inlet; revision 1 gave each wound a whole tree. [Checks](simulator-qualification.md#bleeding-network-f6e) pass at 0.000 % against an independent network solve. On PTNT_9458 one wound bleeds 77.5 mm³/s and two wounds on one vessel 77.5 in total (154.9 under revision 1). The vessel calibre at the site is UNKNOWN (the 1 mm grid floor), so the rate carries a declared range of 9.7–619 mm³/s for 0.5–2 mm, and each wound reports it. ASSUMED: the arterial reference tree for veins and UNKNOWN vessels (from one measured STA cut flow), the calibre exponent, the reference pressure and a retrograde fraction of 0.5 (range 0–1). The balance is exact. Clotting is NOT MEASURED and not modelled. Bipolar sealing in the app still fails: its jaws close through tissue (a native contact defect, handed over). F7 (December 21): a wound that flows nothing sleeps (exact); `fluidSolveRevision` 1 solves a pool's pressure in 24 instead of 185 CG iterations a tick (7.0 → 3.9 ms on the recorded pool, cells within 0.35 % of a cell and heads within 0.0036 mm of the present law) and `fluidSteadyRevision` 1 (opt-in, not declared by new scenes) carries a pool that spills what bleeds in (0.5 ms a tick, ledger exact); E1 to E4 unchanged on both laws; [record](rehearsal-performance.md#steady-pools-and-dry-wounds-f7-december-21) | [P5a tests](../tests/test_physics_fluid.py), [E results](simulator-qualification.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026) |
| Tissue response (references A and B) | held-out NRMSE and peak force or work error at most 20 %, at most 5 % change under finer time step and spatial resolution; a retained bridge carries load, a severed attachment transmits at most 1 %; a 0.1 to 5 N scalpel stroke does not cut through a 2 mm cortical-bone coupon while soft controls cut | FAIL. [Q2](simulator-qualification.md#q2-solver-and-contact-measurements) has 3 PASS (A1b, rigid B1, drawn B2), 4 gating FAIL (A1a and A1c brain response, A2a spatial refinement, A3 strength) and 5 NOT MEASURED (A1d, A2b, A4a, A4b, A5). The literal wedge still fails as a non-gating variant. Indentation fails at 15.96% and 17.90% under refinement (Q1 had 44.9% and 18.3%). The strip instability is corrected, material can tear without a tool and adjacent active layers transmit compression. The puncture and layered probe traces include failed solves. Q1 had two passes and a +2.36% B1 error from the soft grips. [Q4](simulator-qualification.md#q4-regional-ogden-brain-december-15) keeps Ogden opt-in. The stability block passed. A1b curve error was 36.61%, A1c peak error was −21.66%, spatial changes reached 7.22% and cut p95 was 52.62 ms. The linear default stands. | [P2b tests](../tests/test_physics_cutting.py), [Reference runner](../scripts/physics_reference.py) |
| Sessions | 10 minutes, mixed tools, all systems active, 20 genuine cuts (10 off-plan, three orientations), loaded retraction, bone, bleeding, revisits, resets; both sizes; machine otherwise idle, recording off | **Close of December 21: FAIL at both sizes; no session passed its programme on the closing build.** The 600 s sessions with contact steps ([R2](rehearsal-performance.md#r2-sessions-with-contact-steps-december-21)) and the programme unit's 240 s finals (`p1/runs/s1440-final`, `s1050-final`): the held cut loses its hold in every cycle (the retractor is placed on stiff anatomy), a refused tray change cascades into later steps at 1050 × 720, the return to the first site ends at a vessel the cutter refuses, and one of three scheduled Resets was missed in each final. Passing in the finals: hard impact, powered drilling after a pointed Bring to bone, native bleeding (63.1 and 46.1 mm³). Loaded cutting and sustained manipulation latency: NOT MEASURED (no real hold). No session ran on a quiet machine: swap was in use all afternoon. **[I1](rehearsal-performance.md#combined-build-on-a-quiet-machine-i1-december-21)** Hidden 600 s mixed sessions on `b1d75607`: A14's quiet pair (programme PASS at both sizes, simulation, tick and backlog FAIL; direct-path renderer) and I1's recorded 1440 run (programme PASS, indicative at load 4.29 → 5.74, worst 10 s 9.5 ticks/s). The quiet numbers are worse than the A13 session above. **[A12](rehearsal-performance.md#main-thread-work-proportional-to-change-a12-december-20)** 600 s mixed, hidden, recording off, pinned `b7a1894e` world: programme NOT MEASURED at both sizes. At 1440 the native tick averaged 124 ms after the drill and hard impact (11.8 ticks/s, backlog growing). At 1050 physics held 40 ticks/s (tick p95 25 ms), with a Reset at 360 s. **[A11](rehearsal-performance.md#drawn-physical-effect-a11-december-20)** 600 s mixed, hidden, recording off: programme PASS (3/3 Resets) at both sizes; 1050 physics fell to 26.8 ticks/s (tick p95 122 ms, backlog growing), 1440 indicative under load. **[A10](rehearsal-performance.md#sixteen-milliseconds-of-scripting-per-frame-a10-december-18)** Both hidden recording-off 480 s programmes completed every step and three resets across cycles. Later at 1440 one stroke timed out, the return missed A and a retractor blocked another stroke. Neither trace had `NOT_HOLDING`. Ten minutes still open. Indicative at 1440 / 1050, load 2.96 → 3.34 / 3.28 → 3.09, swap MiB 1393 → 1345 / 1337. **[A9](rehearsal-performance.md#changed-native-blocks-and-pose-updates-a9-december-18)** Both hidden recording-off 480 s programmes completed all steps and three resets, load 2.81 → 2.94 and 3.35 → 2.71, swap MiB 969 → 961 and 961 → 961. Left release 6463 at 1050 returned `NOT_HOLDING` after a release and exchange. Ten-minute gate still open. **[A8](rehearsal-performance.md#native-renderer-tasks-and-first-response-a8-december-16)** Both recording-off 480 s programmes passed the programme, persistence, backlog and three Reset checks. Later attempts failed holds. Worst 10 s simulation 31.17 and 39.41 ticks/s. Ten minutes and the full mixed procedure remain open. Indicative at 1440 / 1050, load 2.28 → 6.17 / 4.14 → 3.04, swap MiB 1168 → 3777 / 3364 → 3951. **[N4](rehearsal-performance.md#native-cutting-strokes-and-grasp-approach-n4-december-15)** Both five-minute programmes were NOT MEASURED with 2/3 resets. The measured persistence rows including cut adds removal passed at 1440 (load 3.72 → 2.97, swap 2715 MiB) and 1050 (load 3.21 → 3.71, swap 2715 → 2707 MiB). **[A6](rehearsal-performance.md#final-a6-programmes-and-replay)** passed the 1440 programme. The 1050 programme was NOT MEASURED with two of three required Resets. All nine episodes matched their recorded digests. Neither session qualifies the ten-minute gate. **[A4](rehearsal-performance.md#first-visible-response-and-geometry-with-its-pose-a4-december-15)**: both five-minute sessions completed a to j and x. The 1050 × 720 programme PASSED with 3 of 3 Resets; 1440 × 900 fitted 2 of 3 (NOT MEASURED). The removal, hold and liquid rows PASS. Cut adds removal PASSED at 1440 and FAILED at 1050. The renderer memory slope FAILED at +37 and +196 MiB/min, with samples swinging up to 900 MiB. All nine recorded episodes replay to their digests. The sessions are indicative and are not the 10-minute session. **A3 FAIL** overall. Both completed the five-minute programme including three Resets. Removal, hold and liquid survived revisits. Further cutting added no removal at 1440 × 900. A3 episode 1 replay (digest `97f3ce79…`): the B approach hit the retractor (nearest fragmentable sample 2.312 mm ahead), and the return to A stopped on a vein (zero rate; cortex ≥4.982 mm ahead). At half amplitude and aspiration the mouth reaches 0.553 mm. Check the entire stroke for tool and stiff-material clearance, reuse the original A shaft line and power the inward move. From the pre-placement states an alternative B line 8 mm lateral to A and the original A line removed 2,145 and 917 samples respectively; the programme still needs a control change. Time, latency, input accounting and freshness still fail at both sizes. 10-minute session NOT RUN. N2 (December 14): the 5-minute programme runs end to end on the native world through the production controls at both sizes (steps a to j and x; the return to A, step g, stopped 4.5 mm short of A). Indicative (load 2.6 to 7.2): simulation 37.0 ticks/s (0.93x) at 1440 × 900 and 37.0 (0.92x) at 1050 × 720 with worst 10 s windows 0.32x and 0.38x (a retractor loaded on tissue holds the tick at about 26 ms), fps 35.8 and 36.6, input p95 568 and 484 ms, 69 and 70 of about 190 inputs unexplained, stale frames 2,106 of 10,396 and 2,150 of 10,733. Persistence rows: removal kept PASS, hold kept PASS, liquid ledger PASS, Reset PASS; cut-adds-removal NOT MEASURED (no cut after the return). Both programmes are FAIL, so the measured rows are not a pass ([tables](rehearsal-performance.md#the-session-programme-on-the-native-world-n2-december-14)) **N3 (December 14): the 5-minute programme passes on the native world at both sizes through the production controls** (steps a to j and x, 3 of 3 Resets, a retractor hold in every cycle, the return to A within 3 mm and a further cut there in every cycle; indicative, load 4.5 to 6.0 and swap 7.3 to 9.0 GiB). Persistence rows removal kept, hold kept, liquid ledger (31.0 and 28.6 mm³ at 1440 × 900, 32.0 and 42.1 mm³ at 1050 × 720, both ends equal or nearly) and cut-adds-removal PASS, Reset PASS. The speed rows still FAIL under that load (simulation 40.08 and 40.06 ticks/s, worst windows 0.87x and 0.95x; fps 43.4 and 42.0, worst windows 28.1 and 24.1; input p95 2,430 and 1,233 ms; stale geometry 1,870 of 13,121 and 2,073 of 12,187; memory growth: GPU process 19 MiB/min at 1440 × 900, renderer 44 MiB/min at 1050 × 720) and belong to other units; backlog PASS. Replays of all ten episodes reproduce their digests. The 10-minute session is NOT RUN ([N3](rehearsal-performance.md#the-session-programme-completes-on-the-native-world-n3-december-14)). | [protocol](rehearsal-performance.md#free-sandbox-session) |
| Independent motion review | actual footage, named, both sizes | FAIL on `7ac8cd8b` (December 13, lead and Astra 6.3 High): unreadable cut, untouched cortex breaking up, ambiguous contact; none since | `astra/REPORT.md`, `review-20261213/` |

Earlier Python-engine baseline (December 13, by hand unless stated): opens the intact head from the
rail in 13 s; Pause, Resume and Reset (engine tests on both starts); a switched-off CUSA stops at the surface; a
retractor hold at the default site with a CUSA cut beside it; CUSA removal; the scalp incision is drawn as it is cut. At
engine level under the opt-in `exposureGateRevision: 1`: the scalpel completes the incision (1,303 of 1,303 edges), the
scalp flap reflects, the drill removes bone at a chosen hole, the craniotome cuts 466 of 848 kerf edges and then its
shaft meets the flap's own bone. Not confirmed from the controls: suction of liquid, scissors, bipolar on a bleeding
vessel (the engine seals an open wound only), drill, craniotome. A hold at a pointer-chosen cortex point is refused
(`UNSUPPORTED_MATERIAL`). The cortex breaks into creases within a minute of idle (the Python engine's background
interpolation at Hex8 support boundaries; the unfinished `backgroundShiftRevision: 1` fix is saved as
`paused-work/opus-background-shift-in-progress-20261214.patch` under the drive's `qc/sandbox-20261213/`).

Growth of the branch since `cc88892b` at `25671310`: 58 commits, 104 files, +14,675/−465 lines; no new dependencies.

Known limits: the Sandbox needs the binary state stream, which only the unpackaged app provides. The two worlds are
built by the preparation scripts for one patient (EDEN2020 PTNT_9458); the intact variant is not yet a stage of the
in-app patient preparation. The scalpel cuts only the planned incision, and the clip applier and periosteal elevator
have nothing to act on (no scalp vessel evidence, no authored attachments). Timing measured while another heavy job
runs on this machine is not valid: the same session went from 0.33x to 0.92x once the machine was free. Tracts, function and
vessel completeness are UNKNOWN on this patient and are labelled so.

## Real-time engine work (November 30, 2026)

**Patient-to-surgery work paused December 12, 2026.** Preserve the branch for later work.
See the [preservation notice](../DO-NOT-DELETE.md) and [gate table](patient-to-surgery-gates.md).

**Closed December 12, 2026.** The branch was closed with its real-time gates unmet. The state at the close,
the gate table, the known defects and the order to resume are in
[Real-time engine branch closed](operative-rehearsal-resume.md#real-time-engine-branch-closed-december-12-2026).
The summary below is the record up to December 11.

Branch `shaf/the-game-engine-branch` works toward real-time simulator
infrastructure on the paused CTRL_1277 operation: an acquired healthy head with a generated tumour and estimated
skull, cortex, vessels and tracts. The timed interactive workloads use one Apple M2 Pro and CTRL_1277. The separate access experiment also uses CTRL_1686. It is a research
prototype, not a medical device. The authoritative statement of what is met is the
[exit-gates table](operative-rehearsal-resume.md#exit-gates-for-the-engine-speed-and-real-time-work-set-november-30-2026);
this section summarises it.

**December 3.** In the registered CTRL_1277 microscope, six native drags moved the
inactive CUSA and all three reversals returned to the starting tip. Matching visible
frames took 138–559 ms. With the Frazier, a checked 0.25 mm draw moved two held
tissue owners by 0.462 and 0.476 mm. Both returned within 0.009 mm of their starting
positions after deactivation. The 31-second desktop recordings at both sizes show four
progressive cuts, irrigation, aspiration, held traction and reversal, release and checked
withdrawal in one episode. The filmed grip ran at 5.53–6.04 completed frames/s and
8.08–8.99 physical ticks/s (0.202–0.225 simulated seconds per wall second). The first
cut removed 16 sub-samples 1.88–1.95 mm from the accepted tip, beyond the visible
metal. The pale cut rim also differs from the posed pial contact surface in places.
[Hands-on controls](rehearsal-performance.md#native-drag-completion-and-the-oblique-frazier-view-december-3) · [Progressive cut and reversal](rehearsal-performance.md#progressive-cut-and-held-direction-reversal-december-3) · [Cut-wall registration evidence](../desktop/src/viewer/README.md#shared-source-pial-contact)

An optional inactive CUSA model distinguishes verified hardware contact from proximity
of the wider treatment envelope. On the registered test sequence, three exterior moves
added no contusion. The subsequent move still produced shaft contact and a visible
contusion. Selecting **Move tool** in the compact app reproduced that exact action and
displayed both shaft contact and effect-range proximity. [Inactive CUSA contact](cusa-contact-model.md#inactive-hardware-contact)

On the separate registered 12-notch CUSA cut, the December 3 production build
rendered 8.88–9.21 frames/s. The visible tool pose or tissue removal changed
1.81–1.84 times/s. Physics advanced 13.05–13.72 ticks/s (0.326–0.343× real
time). The slowest of four inputs at each window size first became visible
after 0.77–1.22 s. Both runs reached the same cut and withdrew successfully.
[Accepted motion, visible updates and throughput](rehearsal-performance.md#matched-quiet-live-performance-with-the-combined-build-december-3)

**December 1.** The practice pad now steers an instrument in the camera plane, through depth and in rotation while the user applies it. Matched films and stills at both window sizes show a cut on the exposed CTRL_1277 cavity wall and fluid leaving under Frazier suction. The two initial CUSA gestures measured 22–23 FPS and 18–19 physical ticks per wall second. A later pair with the same 100 ms quantum measured 16–18 physical ticks per wall second. Input and geometry latency remain open. On a separate registered full-head episode the Frazier acquired cortical tissue, loaded it and released it under local hex mechanics. A 0.5 mm withdrawal moved the held cortical owner by 0.146 mm. The initial desktop grip films put the shaft in front of the measured tissue. In five additional frozen camera views a neighboring wall surface obscured it. The shared pial boundary and hex law are explicit episode declarations. [Desktop gesture measurements](rehearsal-performance.md#direct-live-manipulation-on-the-stage-6-recording-december-1) · [Local tissue mechanics](surgical-physics-v2.md#tissue-mechanics-revision-3) · [Shared source pia](../desktop/src/viewer/README.md#shared-source-pial-contact)

**What exists.** Unless marked opt-in, the recorded laws are unchanged and every recorded state id is reproduced.
- Bit-exact speedups of the reference law (engine-speed batches 1, 2 and 3a). Each replaced path stays selectable
  through `RESECTIONLAB_REFERENCE_PATHS`. See the [engine speed handoff](operative-rehearsal-resume.md#engine-speed-handoff).
- Opt-in stepping revision 2 adds a world clock beside the motion clock, with contact-free flight
  ([design](surgical-physics-v2.md#stepping-revision-2-world-clock-and-free-flight)). Under it run a resident world
  state with an occupancy memo, an optional native field kernel (`_world_cpp`), redo-journal rollback, pinned
  unchanged-world occupancy and a `fork()` of 1.75 ms on the haemostasis checkpoint
  ([resident state](surgical-physics-v2.md#resident-world-state-and-native-field-tick),
  [scopes, journal and forks](surgical-physics-v2.md#unchanged-world-scopes-journaled-rollback-and-forks)).
- Opt-in sub-cell CUSA removal field `removalFieldV1` ([law and renderer contract](cusa-contact-model.md#sub-cell-removal-field-removalfieldv1)).
- Opt-in fluid law revision 2: hydrostatic fill and spill per liquid body
  ([law](surgical-physics-v2.md#fluid-law-revision-2-hydrostatic-fill-and-spill-per-body)).
- Closure readiness revisions 2 and 3: angled views, and the clear-irrigation standard. Revision 3 counts wall under
  a lining as unseen, with the bed beneath UNKNOWN ([batch record](operative-rehearsal-resume.md#1-second-engine-batch-for-closure-done-november-30-closure-refused)).
- Segmented parallel verification and warm reopen ([verifying and reopening](operative-rehearsal-resume.md#verifying-and-reopening-the-recording)).
- Live practice from a saved late state (resumed from that state, not replay-verified), field-level view deltas,
  the live simulation loop and tiered renderer admission
  ([how to start](desktop-workflow.md#start-a-real-time-practice-episode-from-a-saved-late-state),
  [measurements](rehearsal-performance.md#live-practice-on-a-late-real-head-state-november-30)).
- Display: a cavity wall drawn from the removal field, cut-wall tissue materials and level-surface liquid
  ([viewer contracts](../desktop/src/viewer/README.md#source-resolution-surfaces)).
- Tract-membership harm accounting (revision 2). Function stays UNKNOWN
  ([contract](functional_evidence.md#stimulation-mapping-estimate-and-structure-aware-harm-functionalmappingv1)).
  An operator-observation environment and one shared action contract ([observation](rl-observation-gap.md#operator-observation-and-hidden-truth-november-30)).
- A two-corridor comparison under sampled hidden truth. It covers one host, starts after exposure and runs 200 actions
  per arm ([results and limits](approach-comparison-checkpoint.md#two-corridors-under-sampled-hidden-truth-november-30-2026)).

**Headline numbers.**
- Reference law under legacy stepping: a `git archive` export of `84309f3e` against the branch head on a quiet
  machine, with every state id equal. A early opening 75.0 → 54.0 s (1.39×), B debulking 61.5 → 19.5 s (3.16×),
  C field control 59.8 → 11.7 s (5.12×), D late field control 252.9 → 37.5 s (6.74×), E haemostasis
  110.8 → 12.0 s (9.26×) ([table](rehearsal-performance.md#clean-final-comparison-of-the-reference-law-november-30)).
- Stepping revision 2 at 40 Hz, headless, is a different stepping law: 1.12–1.73 simulated seconds per wall second
  on B–E. Under the legacy law C, D and E run at 0.30–0.56.
- The November 30 held-step workload in the hidden desktop ran 35–38 world ticks per wall second and 0.88–0.94 simulated seconds per
  wall second, at 64–83 fps. Every state the loop sends is shown, with 12–13 ms renderer admission.
- On the 459-action package, a warm bridge open takes 4.89–5.24 s. Segmented verification takes 157–205 s with
  five workers, against 768 s sequentially.
- A frozen December 3 engine at `0dc8ed62` reproduced all 1,897 Run 9 actions and
  1,898 state IDs. Three fresh processes reopened the fully verified endpoint in
  6.99–7.24 s. [Replay proof and warm opens](operative-rehearsal-resume.md#verifying-and-reopening-the-recording)

**Not met** (from the exit gates):
- 5× on every workload: A and B fall short (1.39× and 3.16×).
- Real time under the legacy law: not met on C, D and E.
- Input-to-visible p95 under 100 ms: not met. Press-to-visible is 165–210 ms; on a CUSA advance, received-to-visible
  is 39 / 82 ms (median / p95).
- No pre-change latency baseline exists.
- On one liquid-heavy frozen state the GPU p95 is 13.4 ms, against the 12 ms target.
- The full Run 9 proof exceeded the 15-minute cold target. Its verification jobs
  occupied the heavy-job lock for 51.6 minutes.
- Whole-cell cuts made before the removal-field declaration retain terraces. The legacy raster missed the source cortex by about
  1.9 mm at p95. The registered pial law uses the source triangles for intact contact. In episodes declaring
  cut-boundary transport, the engine tests locally retained sub-cells in their deformed positions and the renderer uses
  the same support to pose the smoothed wall. The registered two-size desktop trial carved 11.17 mm³. Its first settled
  cut took 7.30–7.78 seconds from activation. Liquid still uses raster cells, and the renderer draws deep grey matter,
  cerebellum and brainstem from cells. [Filmed cut and retraction](rehearsal-performance.md#filmed-cusa-contact-with-cut-boundary-transport)
- Patient-specific constitutive parameters, vessel anchoring and injury calibration remain unknown. The local hex model has
  been tested on a registered head and on generated controls.
- On the second head, CTRL_1686, the operator parked the flap, secured the dura at 100° of reflection and reached a superficial tumour sector. At action 476 the first treatment stage had removed 103 mm³ of generated tumour and 104 mm³ of additional non-target tissue on the whole-cell ledger. Slow ooze persisted and deeper wall findings remained unknown. The route comparisons and procedure receipts are in the
  [frozen access experiment](../artifacts/access-planning-v1/RESULT.md).

**Owner decisions, November 30, 2026.**
- This goal is real-time simulator infrastructure, with no RL training.
- The wall-stop v1 experiment stands as a recorded degenerate result: all three learned policies stop immediately.
  No v2 was run ([record](rl-readiness.md#wall-stop-skill-experiment-harness)).
- Open: whether the readiness thresholds or the operative approach should change. That is the owner's clinical
  decision.

Finished evidence is archived on the owner's drive under `qc/engine-speed-20261130/`
([ledger](local-storage-ledger.md)).

## Operative realism gap ledger

**Paused on November 30, 2026 for engine speed.** A cold replay of the recorded 1,897-action operation took more than
four hours. The engine-speed prerequisite of the [resume guide](operative-rehearsal-resume.md#0-prerequisite-engine-speed)
is only partly met (see the section above):
- the warm open is under 10 s on the 459-action package;
- the reference law is 5× faster or more on C, D and E, but not on A or B;
- run 9 exceeded the cold-time limit and stopped at signed action 500. Two resumptions sealed all 1,897 actions on the archived December 1 source. Three authenticated opens took 11.75, 11.79 and 11.99 s. [Verification record](operative-rehearsal-resume.md#verifying-and-reopening-the-recording)

The operation has ended in honest closure refusals twice. Both runs stopped resection at about 23 percent for limited
exposure through the corticotomy, and the readiness law refused closure on observable criteria:
- run 10, legacy laws, action 2,346: 23.5 percent removed, revision-2 readiness;
- run 11, all new models, action 2,171: 23.0 percent removed, revision-3 readiness.

No gap below has been accepted or deferred by the owner, and the final films, latency gate and attending review
have not been run. The [resume guide](operative-rehearsal-resume.md) gives the exact state, the gap ledger as of the
pause, the engine-speed evidence and where the files are. The dated ledgers below record earlier iterations and are
true only of the runs they name.

Work on branch `shaf/surgical-realism` aims at one complete, realistic rehearsal,
positioning to closure. The needs it serves (N1–N7) are listed in the
[surgeon rehearsal guide](surgeon-rehearsal.md#what-the-surgeon-needs-the-night-before).
The integration case is EDEN2020 CTRL_1277, synthetic tumour 02 on an acquired
healthy host. The healthy T1 is acquired. The rehearsal changes the T1 signal
inside generated compartments and resamples the image on a 1 mm grid. The
skull, cortex, vessel candidates and tract memberships are estimates. The tumour
is generated and the dura and epidural
plane are assumed. No reviewed tumour-patient procedure declaration was found.
The 368-row integrated catalog reports no subject with matched tumour MRI, skull
CT and dedicated angiography. The newer restricted EDEN collection has tumour
imaging and 29 native TOFs, but its 30 native study manifests have no procedure
declaration. See the [admission contract](supratentorial-procedure-policy.md).
The November 27 owner decision allows manual practice on prepared reconstructions
and removes the source-class blanket refusal for search. The procedure-specific
bindings and evidence checks still apply. [Iteration 06 results and outstanding gates](#solid-tissue-and-vessel-wall-inspection)

**Recovered comparison, November 28, 2026.** The `run-z12` job continued after
the last progress message in Claude. The portable package under
`testcases/outputs/surgical-realism-20261127/run-z12/` has SHA-256
`8434939893ad69848f917b513e2d6a5ea5007c3803fdcc7bcab259310ca78723`.
Its recorded uncached replay reproduced 2,928 actions and its closed endpoint
`b1baa10ae5cd93c18465bba57555655a2887b80a93f2b92219d39d8557c9fbcb`.
A fresh bridge process returned that same endpoint in 20 min 59 s. The reopen
script shared the development verifier's disk cache. The case begins with
inspection of an already positioned head. It ends with both tools outside,
the cottonoid retrieved, dura and scalp closed, and the bone fixed.
A separate hidden 1440 × 900 desktop subsequently opened the same saved
episode from a verified empty cache. Launch to its first rendered overview
took 23 min 41 s. This includes desktop and rendering startup.

| Gap and surgeon need | Implementation and tests before continuation | Enabled and exercised in the recovered episode | Visual evidence and open issue |
| --- | --- | --- | --- |
| 1. Injury and guards (N4, N7) | Opt-in injury events and guarded controls have focused tests. | The host records 910 partial actions. No injury profile is declared. | Separate scenario captures exist. Injury and guarded refusal still need a matched demonstration on this host. |
| 2. Observations (N6, N7) | The engine supports a navigation pointer and a privileged evaluation channel. | No pointer profile. The treatment script read exact residual material labels. | Earlier scenario stills do not establish operator-visible uncertainty here. |
| 3. Operative shift (N6) | An opening-dependent shift scenario is implemented separately from local deformation. | No shift profile or recorded patient-position action. | There is no shift observation in this episode. Corresponding intraoperative scans for this synthetic tumour do not exist. |
| 4. Bleeding and haemostasis (N5) | Separate scenario tests cover perfused vessel segments, wound flow and tumour-bed ooze. | No bleeding profile, wound or generated blood. The 20 mm³ added to the field was irrigant. | Cottonoid and suction actions can be verified. The recorded episode lacks an active bleed. |
| 5. Functional risk and stopping (N2, N7) | Named tract estimates, stimulation observations and structure-specific harm accounting exist. | Mapping was UNKNOWN. Aspiration included 456 mm³ assigned to four tract estimates. A response-size budget skipped 125 planned strokes. | No observed functional stopping decision was recorded. Neurological outcome and vascular territory remain UNKNOWN. |
| 6. Complete workflow and removal (N1–N3) | Source-resolution scalp, skull and brain surfaces, cut faces, tool actions and closure exist. | Of 13,696 mm³ of tumour, 9,522 mm³ was aspirated and 4,174 mm³ remained. Non-target removal was 2,680 mm³ aspirated and 1,361 mm³ drilled. | The polished microscope stills show an earlier opening. The dural edge is continuous, the leaf sits upright, and the field is dry. Progressive bone rendering and picking need verification before lift. |
| 7. Instruments and bimanual work (N4, N5) | Selective CUSA and suction traction exist in opt-in profiles. | This scene uses CUSA V3. Low-power wall passes removed 229 mm³ target and 1 mm³ non-target. The assistant was parked through aspiration. | Pressure-dependent release and bimanual counter-traction remain unverified here. |
| 8. Interaction and native execution (all) | Verified reopen and compiled numerical kernels support the Python-authoritative operative scene. | Total tool travel was 25,289 mm. The recorded script spent 7,348 s inside bridge steps. | The historical 89.9/247.1 ms median/p95 is input-to-visible on a smaller control. The host's 647/1,732 ms is bridge-step timing on an earlier action set. |

On November 28, a fresh hidden 1440 × 900 desktop measured a median/p95 of
264.25/969.60 ms from 24 trusted guided-action clicks to the GPU fence of the
matching accepted frame on the intact host. Seventeen scalp-cut commands took
258.90/1,039.70 ms. The initial observation and tool preparation account for the
other seven commands. All 24 state IDs matched the recovered sequence. This is
a capture-free opening-prefix benchmark on an M2 Pro with 16 GiB, DPR 1.
Its receipt is under `testcases/outputs/surgical-realism-20261128-continuation/interaction/`.

The November 21 package has a separate 427-action audit and 28 of 523 mm³ target
removed. Its scalp-scout film shows the stepped incision through the last 12
seconds. Its contact-preflight film shows a retractor against a separate block
control. Neither film depicts the entire saved operation. The HDD timeline is
`qc/surgical-realism-20261127/`. Entry 02 contains stills at both sizes.
Its promised short film is absent.

**Tests on the November 28 integration source.** The new scene uses the same
entry and tumour. Its case hash is
`be9ac282dc8aeeb73d30a54f9baeb6c1535e98d9b71e29f16d34106ca8276a0d`.
The eight gaps above describe the recovered episode. On the new scene:

- **Injury and guards (N4, N7).** A separate matched control replayed the
  first eight opening actions and reused the first incision path with an
  inactive instrument. Guarded mode stopped at 10.8% with zero damage.
  Injury mode accepted the motion and charged 53 mm³ of laceration and
  5 mm³ of contusion, with zero target treatment credit. Each arm reproduced
  its own endpoint. These are model outputs on the same anatomy under the
  respective injury declarations. They are separate from the main operation.
- **Corridor and exposure (N1–N3).** The new anatomical mask includes 3,057
  intratumoural working-grid cells in the arcuate estimate. A registered
  probe over one such cell reports zero anatomical distance and UNKNOWN
  function. In the new opening the surgeon actually positions the head and
  raises the bone flap. A previous attempt halted because local deformation
  put reflected scalp back into the kerf. Correcting transformed-body ownership
  completed the same stroke in both numerical backends. The original placement
  and the absent-revision replay are covered by a regression control.

**Iteration 04 material-frame rehearsal and controls.** This CTRL_1277 source uses
case hash `5396f6c055c45a60a20e34e6f836eec6bbecb898d93d0a4a180e38f56e457161`.
The earlier exclusive-body scene above and the recovered closed episode are
separate recordings. The new branch reached its closed and counted endpoint at action 459. Its saved package hash is
`c4b9a191fb2f30a7e67b5ff3321c703629e6ed991d11e3a117a66c27fe83941a` and endpoint is
`abcddd630efdd6fac44d691d814e69bd595c8679c8b48b3eb00dc6cebf801310`.
A fresh desktop bridge replayed all 459 inputs from an empty verification cache
in 892.54 s. A separate process loaded the signed result in 4.84 s. Both
returned the same ordered history digest
`6ceec3ec151af3792a9f6fb896b1ab46395bd46ad3846930fceeab751ecfcde0`.
The times cover case loading and surgical inspection on the local SSD. A forced-reference numerical replay matched all 460 boundary states, accepted and partial actions, events and the full terminal snapshot against the recording made with compiled geometry.

The following evidence has been checked on November 28.

| Gap | Implemented and exercised | Inspection and outstanding evidence |
| --- | --- | --- |
| 1. Consequences | The inactive-tool control above gives different physical outcomes in guarded and injury mode. The treatment probes also expose harm from inactive travel. | An earlier Frazier approach to the tumour bed caused 40 mm³ of new modeled laceration on its first descent. A later route on that identical state approached a reachable surface without new injury. In the complete operation, suction countertraction at action 351 produced 1 mm³ of modeled cortical contusion, with no laceration or vessel injury. |
| 2. Observations | The operative HUD and the entry and margin policy use measured surface columns, the reported preoperative pointer position and registered tract estimates. The exact state stays available for replay and teaching audit. | In the opaque microscope, a genuinely exposed simulated rim preserves its surface geometry. Ordinary optics withhold its planning colour and the derivative MRI’s synthetic lesion brightness across the cortical field and cavity. Both remain inspectable in the registered source views. The true residual and local shift are unavailable to the operator. Commanded physical coordinates and reported image coordinates reveal the rigid discrepancy at a sampled point. The generated host is ineligible for the acquired-case RL benchmark because a required brainstem annotation is missing. |
| 3. Shift | At action 286 the same two visible columns had moved 1 mm over 7.15 s. The repeated survey, pointer and stimulation sampled the revised entry before the first aspiration. The observed difference was then 0 mm over 6.45 s. | This is a change in cortical height at two fixed columns. CSF loss and the patient's response remain UNKNOWN. The opening-driven scenario also shifts with zero fluid removal. |
| 4. Bleeding | Tumour-bed ooze and mixed-fluid optics are active. In a failed earlier treatment, four bipolar attempts delivered no tissue effect. The last 20 s observation rose from 6.85 to 9.86 mm³ within the inspection patch. The branch stopped before closure. | The modeled tissue bled despite the treatment labels. Discrete source perfusion, patient-specific flow and the amount of blood in any mixed-fluid collection remain unmeasured. At action 372 the surgeon placed one retained topical haemostat at an observed site. It controlled 5 of 17 ooze sites. The exposed patch still gained 0.850 and 0.830 mm³ in successive 20 s observations. At closure cumulative modeled loss was 10.03 mm³ and the remaining rate was 0.0551 mm³/s. Bleeding under the pad was UNKNOWN to the operator. A separate matched scissors control at action 286 divided an exposed but unclassified angiographic component. Three of 24 sampled columns became obscured on the active arm. The inactive arm remained clear. Modeled active loss was 353.89 mm³ under the assumed arterial law and 40.36 mm³ under its venous alternative. Almost all observed fluid concentrated in one model column. |
| 5. Function and stopping | The new entry decision records redirection after movement and continuation after repeat navigation and stimulation. The predicted rim depth changed from 6.5 to 5.5 mm. | A registered proximity is an anatomical estimate. Stimulation supplies no patient language or motor response on this host. The recorded stop at action 380 cites the sampled inner wall, uncompensated navigation, absent functional evidence and observed fluid gain. Neurological outcome is UNKNOWN. |
| 6. Full workflow | The new branch starts with actual head positioning. Two-size matched films of the recovered anatomy show accepted scalp edges, the progressive burr hole and the kerf before lifting the flap. | The older full film has an upright dural leaf and a poorly visible cavity wall. The new branch sampled 8 mm³ of rim and 71 mm³ of non-target brain, left 13,688 mm³ of generated tumour, and reclosed dura, bone and scalp. An independent review of both complete 118 s edits found a small angular cavity, poor visual depth cues and a stiff reflected dural leaf. The uncached reference replay matched all 460 states. |
| 7. Instruments | Material-frame selective CUSA, suction hold and zero-vacuum release have matched source controls. A dedicated withdrawal avoided collateral damage caused by passive motion through tissue. The new operator contact test reports simulated bilateral bipolar engagement at zero power. | A one-cell suction hold changes a local displacement in the control. It supplies no measured tactile feedback or validated patient tissue response. The older placement failed contact at each of its four candidate sites. In the new branch, the left hand held two cells during the right CUSA pass, peak modeled reaction 0.943 mN. Zero vacuum released both. The low-power pass earned no additional tumour removal. A boundary-by-boundary check placed the stationary left and working right tips 7.22 mm apart in their recorded positions. The suction spring on this branch counts local displacement only. Its recorded load omits the last increment of global settling during action 356. Applying that increment to the recorded configuration gives 31.72 mN against a 16.75 mN vacuum limit. Release in a re-solved configuration requires a separate control. |
| 8. Interaction | With 18 trusted manual initiations per arm on the same recorded host, median/p95 input-to-visible was 199.7/238.5 ms before and 199.7/238.8 ms after the incision rendering change. On the new source the paired 25-input sequence measured 340.4/941.6 and 339.2/929.8 ms. | Held-proposal p95 rose from 216.4 to 310.1 ms. The 17 new-source scalp inputs rose from 327.5/1,249.0 to 329.3/1,341.9 ms. These intermediate regressions remain in the comparison. The delivered transport brought held-proposal p95 to 210.2 ms. The new-source 25-input and 17-scalpel median/p95 were 319.0/871.7 and 309.7/1,222.7 ms. A separate recovered-host 24-input p95 was 760.0 ms against frozen controls of 969.6 and 750.5 ms. The authoritative solver uses Python with C++ geometry on supported paths. [Rehearsal performance](rehearsal-performance.md) |

The drive timeline `qc/surgical-realism-20261127/` preserves the recovered
2,928-action episode under `2026-11-28-03-recovered-episode/`. The complete
459-action episode, paired 36-excerpt films, source MRI key, three recorded
decisions with readable evidence, clinician packet and independent AI proxy
review are under `2026-11-28-04-corridor-rehearsal/`. All 331 payload files
were read back and hashed after copying. The manifest SHA-256 is
`76262a69ddacbbedac6590e7de977cc586f1df25f2dd25daf9662d865644e0ad`.
The proxy scored opening 3, resection 3, haemostasis 2, tissue behaviour 2
and instruments 3 out of 5. The two visible shafts give little evidence of
the assistant's tissue purchase, and the exposed rim alone gives little
evidence about bleeding under the dressing. The compact preoperative scan
has overlapping provenance and scale labels.

**Shift-aware suction on the same operation.** Iteration 05 shares every
action and state through 349 with iteration 04. The new left-hand grip at 350
continues to load its spring when the tissue settles during the right-hand
CUSA stroke. The operator can see the simulated grip and its release reason
in the observed readout. Force, hidden cell identities and the exact
remaining target belong to the simulator debrief. The head and gravity
setting, generated lesion, healthy anatomy and public mapping evidence stay
the same across the comparison. Only the structural T1 is an observed image
reference inside this portable package. Its MRA-derived vessel references
are estimates. The synthetic case has no tumour-patient procedure declaration
or training admission.

Under the same movement, the revised 20% vacuum grip reached 5.265 mN
against its assumed 16.754 mN limit and remained engaged. The operator
deactivated the suction at 357 and withdrew both tools. In a separately saved
control, changing only aspiration to 5% lowered the limit to 4.188 mN. The
grip released during action 356 and the engine assigned a two-cell cortical
avulsion. The scripted operator received the completed action about 9.85
simulated seconds later. The observed release and model injury describe the
assumed suction law. A patient's tissue-failure load is unknown.

The operator inspected the covered centre, then twice measured the exposed
edge before stopping resection at action 379. The two 20 s intervals gained
0.850 and 0.831 mm³. The 458-action branch then completed closure. Twelve of seventeen
tumour-bed ooze sites still emitted at closure, with 9.957 mm³ cumulative
model blood loss and a final rate of 0.0551 mm³/s. Haemostasis beneath the
dressing remained unknown. The episode sampled 8 mm³ of generated rim and
removed 71 mm³ of access brain. Neither the unchanged 13,688 mm³ residual
nor the hidden flow rate was available to the operator. The saved case
SHA-256 is `438617888d964db360f161a385340955031f4b86768e22e1d45544dbb7dd74b0`.

The forced-reference replay reproduced all 459 boundary states, the ordered
actions and the complete closure snapshot. The two 118 s native recordings
show 47 excerpts from positioning through closure at 1440 × 900 and 1050 × 720.
The oblique view of action 356 shows both shafts and the sampled cortical lip.
The 20% and 5% fields appear nearly identical. The visible grip readout reports
the different outcomes. The two contused cells in the lower-vacuum trial can
be identified in the simulator debrief. On the compact view the grip readout
obscures the end of the previous surface observation at actions 350, 351, 356
and 357. The separately captured stop panel at 379 shows the covered centre,
recurrent edge fluid and uncertainty under the dressing.

Iteration 05 is on the research drive under
`qc/surgical-realism-20261127/2026-11-28-05-shift-aware-rehearsal/`.
All 360 payload files passed readback. The independent AI proxy scored
opening 3, resection 2, haemostasis 2, tissue behaviour 2 and instruments 3
out of five. It could follow the bone lift and the decision to stop, but
could not identify the inner-wall tissue, verify suction purchase or judge
refill directly from the field. No clinician score is available. The
pooled guided median and p95 improved against the contemporaneous control,
while the scalp-only p95 rose 9.5 ms. The latency and face-validity gates
remain open. [Timing protocol and results](rehearsal-performance.md)

### Solid tissue and vessel wall inspection

Iteration 06 uses the same
healthy host and generated tumour. Its material section samples accepted
occupancy in RAS millimetres. A through-hole exposes the material behind it.
In the hidden desktop at both review sizes, the pilot centre picked cortical
bone at action 106 and became an open sample at 119. The engine had removed
58 mm³ of bone by that point. The preoperative MRI still shows the source
anatomy. The corrected 1050 × 720 layout keeps the inset above the hole.
On the accepted deep section at actions 267 and 325, 171 sample points
changed from solid to open while 26 neighbouring points remained solid.
The operation removed 60 mm³ of cortex, 11 mm³ of white matter and 8 mm³
of generated tumour rim. Returning the flap did not refill the burr hole.

The registered angiographic fit contains 536 paths. The first derivative
assigned a model bore and an assumed wall to 260 paths. A shaft brushing
the distal end of path 521 at action 123 recorded a contusion in a source
cell more than 4.6 mm away. The fitted end had no local wall owner. That
459-action run is retained as a regression control. The corrected derivative
declares `localWallSupportRevision: 1` and has case hash
`f2a8b3b38efc8d1e154fe3797942e188c5d9a7cfe78c5b592787117332668ccd`.
The anatomy, physical frame and selected pressure experiment are identical.
The corrected operation finished at action 459, with 447 fully accepted
and 12 partial actions. Its package SHA-256 is
`8f0d2d05f9f89e163f9b9e3edc4e8f5a21d4258075e9e34c14bdccc0d2b13d4f`.
Its terminal state is `b7c7eb9707fde1174e913fc1e871800879d25b27e1a5ea837ceaec5a01cf6ca2`.
No fitted vessel was wounded in that operation. Local source evidence
supports a modeled bore on portions of 258 paths. Only path 494 has assigned
pressures, over an interval of 2.932 mm. In a separate control, opening its
sidewall delivered 0.585 mm³ into the visible field while downstream flow
continued. A differently aimed cut divided the same vessel and stopped axial
flow. Both cut ends faced occupied tissue, so their combined 65.375 mm³
remained in outlet reservoirs. The inactive sidewall control injured a
neighbouring coarse vessel cell and cannot establish an injury-free field.
Patient blood flow, wall thickness and downstream territory remain unknown.
The forced-reference replay matched the signed actions, all 460 boundary
states and the full terminal snapshot. A fresh C++ desktop bridge reproduced
the ordered history `1b8ff2bfbedd18d85d6b76d03c25cf48a97352a34826a27b5424fc5c326ec087`
from an empty cache in 993.84 s. A second process reopened the same case in
5.51 s with two authenticated cache hits. The two 118 s films show 48
matching excerpts. Both reviewers inspected the entire sequence. In the
ordinary microscope the source-bound vessel has a continuous exterior
across the coverage transition at actions 304 and 332. A detached distal
source estimate remains unresolved. In the separate inspection plane,
eight wall picks surround an open centre. The drilled skull and excavated
brain likewise retain a pickable floor or neighbouring material. The
microscope at the sampled inner wall still gives little indication of which
tissue is present, whether the suction tip has purchase, or how much fluid
is returning at the dressing edge.
[Vessel geometry and pressure experiment](vascular-graph.md#hollow-vessels-in-the-ctrl_1277-research-rehearsal)

Two contact checks qualify those images. During flap transport at actions
182–185 the visible holder remains at least 1.08 mm from the transported
bone surface. At action 182 the separation projects to 13.6 pixels in the
wide film and 10.9 in the compact film. The broader collision envelope
admits the recorded grasp. At actions 304 and 327 the same unobscured axial
sightline through the planned corridor reaches solid material 9 mm deeper
after excavation. That comparison includes any tissue motion. The separate
pale disc in the ordinary 327 image is retained generated rim. At 332
the folded dura occludes the disc from the new camera angle.
[Flap and jaw measurements](../testcases/outputs/surgical-realism-20261128-continuation/material-followup/bone-holder/renderer-geometry.json) · [Native depth readback](../testcases/outputs/surgical-realism-20261128-continuation/cavity-disc-audit/readback.json)

| Gap | Evidence on the corrected rehearsal | Remaining limit |
| --- | --- | --- |
| 1. Injury and guards | A shaft contact at 123 no longer assigns an injury several millimetres from the tool. Suction countertraction at 351 produced a 1 mm³ cortical contusion. The earlier matched guarded/injury control above used the same host anatomy. | Tissue failure loads and clinical injury severity are unknown. |
| 2. Observations | The operator surveyed the covered centre and the exposed edge independently. The stop record carries the measured edge fluid gain and identifies the covered field as unknown. The registered MRI and intraoperative material section remain individually labelled. | The surface observation cannot identify the blood fraction in mixed fluid or see through the dressing. |
| 3. Brain shift | The complete operation uses opening-dependent shift. The pointer at 332 reported preoperative coordinates. Ray tests on the operated cavity recover shifted source tissue at both window sizes. | The host has no corresponding intraoperative scan for this generated tumour. |
| 4. Bleeding and haemostasis | The ordinary operation ended with 10.032 mm³ cumulative modeled blood loss and 12 active bed-ooze sites. The separate sidewall opening and complete cut above exercise different vascular outlets under assumed pressure. | Twelve sites still emitted a combined 0.0551 mm³/s at closure. The visible measurements establish neither haemostasis under the dressing nor individual vessel pressures. |
| 5. Functional risk and stopping | Cortical and subcortical stimulation returned anatomy-only evidence. At 380 the operator stopped at the sampled inner wall after two 20 s observations of recurrent fluid. The exact residual was available in the debrief. | Local function, the true tumour boundary and the patient's neurological outcome remain unknown. |
| 6. Opening, removal and closure | The signed history records positioning, incision, 1,361 mm³ drilled bone, transport and return of the flap, dural opening, corticotomy, aspiration, margin sampling and layered closure. The final count includes one dressing, four sutures and two anchors. | Bone and tissue occupy a 1 mm material grid. Interfaces in the magnified section are visibly stepped. The tumour and dura are synthetic. |
| 7. Instruments and bimanual work | CUSA fragmented and aspirated 79 mm³. The left suction's spherical query created a modeled hold during the low-power pass. The assumed spring load reached 5.265 mN before release. The hands travelled 9,940.7 mm in aggregate across the operation. | At hold creation (#350), the closest corners of the two held cortical cells were 0.648 and 1.049 mm beyond the displayed suction mouth after continuous displacement. No adjacent retained cell intersected the bore or rim, either in continuously displaced geometry or on the accepted raster. The spherical query therefore recorded a hold across a gap. The spring force lacks patient-specific calibration. |
| 8. Interaction and replay | The compiled annulus kernel and reference implementation agree on the three vascular control branches. In two hidden apps, seven actual guided clicks per arm reproduced the signed action and state and reached the matching microscope frame. Unedited guide actions preserve signed numeric types. | The geometry kernel uses C++, the procedure loop uses Python and the hydraulic solver uses SciPy. Cold verification of this 459-action package takes 16 min 34 s. |

The fresh independent AI proxy scored opening **3/5**, resection **2/5**,
haemostasis **2/5**, tissue behaviour **3/5** and instruments **3/5**.
Tissue behaviour rose one point from iteration 05. The opening transferred
a solid bone flap and exposed cortex. The clinical limitations were most
apparent at the angular cavity wall, during suction contact, and during
refill under partial occlusion. All five domains remain below the owner’s
4/5 threshold. Patient-specific wall strength, intraoperative shift, functional
margin and haemostasis beneath the dressing remain unmeasured. The five-page
surgeon packet includes ten questions to assess those limits on the two films.
[Rehearsal evidence](local-storage-ledger.md)

The 96 matched opening clicks per build improved from 244.7/909.6 ms to
229.9/852.4 ms median/p95. The scalp-only p95 increased 11.4 ms. The
separate 25-click canonical control rose from 959.7 to 1,019.6 ms at p95.
On the separate exposed-vessel comparison, the same seven requests on the
05 and 06 material models took 1.061/8.994 s and 1.440/9.727 s median/p95.
The physical outcome changed on one scissors application. Both the focal cost
and the opening-tail increases remain open. A follow-up optimization of the
06 wall-owner calculation reduced the exposed-vessel median/p95 from
1.301/8.724 s to 1.144/8.074 s on a clean matched comparison and reproduced
the same 293-action snapshot. The owner retained both the
4/5 minimum in each realism domain and the input-to-visible no-regression gate.
[Opening and exposed-vessel measurements](rehearsal-performance.md#opening-response-on-the-source-supported-lumen-release)

The subsequently qualified capsule and JSON changes brought the recovered
opening to 170.1 / 739.5 ms median / p95, versus 233.9 / 819.6 ms in the
matched baseline. The scalp subset reached 169.3 / 1,011.1 ms versus
220.5 / 1,069.9 ms. Both cleared their historical tail thresholds. The
25-input canonical control still exceeded its best historical p95 by
29.7 ms overall and 7.2 ms for scalp applications. At the same accepted
excavation, a separate renderer correction turned the wall's lighting
normals toward the cavity. The margin remained difficult to identify in
the ordinary microscope at both sizes.
[Matched opening measurements](rehearsal-performance.md#opening-response-on-the-source-supported-lumen-release) · [Cavity images](../testcases/outputs/surgical-realism-20261128-continuation/material-followup/cavity-lighting-ab/native-optical-review/native-cavity-crop-pairs.png)

The next run uses the same acquired CTRL_1277 anatomy, estimated skull and
generated lesion. Its intact case hash is
`4607feffcbc45eb6ac2d97b6cc3aff701e1fa7e81ee9973f23ccd42d23251d44`.
The 83 source surface arrays and the volume archive match iteration 06.
The release enables opposed bone-holder contact, finite suction-mouth contact
and source tracking for deposited liquid. The ordinary operator reflected the
scalp at action 106, completed the kerf at 176, and closed both holder cups
around opposite faces of retained bone at 181. It transported the level flap
and withdrew from the parked bone at 187. The edge route was planned from the
simulated bone geometry and checked against the complete assembly during
execution. The first 07 run paused at action 374 with an unresolved field; its
continuation is described below.

**Iteration 07 continuation, November 29.** The paused 374-action branch
replays to its saved identity on the current tree, as does the 459-action
iteration 06 package (all boundaries and terminal snapshots identical). The
continuation is driven by `scripts/host_staged_operation.py` through the
desktop bridge. At the pause the Frazier could not reach the visible pool in
the 3 mm corticotomy, so the operator recorded a redirect (its note at action
376 quotes "about 1.2 mm³" per 20 s from an earlier driver's canned text, not
from this run's windows; the driver now quotes only recorded windows),
re-registered (the visible cortex lay 5.0 mm below its preoperative position
over 248 columns; the plan applies 4 mm, four 1 mm cells, at depth), opened
the corridor with the running aspirator, then cleared the field and
coagulated recurring columns wet. Resection continued in stages through the
existing corticotomy: two pivot-fan stages for the core, then target-driven
extent stages through a corticotomy widened to an 8 mm cone after the first
of them. The scripted operator plans from the case's exact segmentation with
no segmentation error; only registration error and intra-operative shift are
modelled, so its residual estimate is close to the hidden truth. After three extent stages (3 to 5) a probe reading inside the 3 mm band closed a third wall sector and the operator stopped for functional risk at action 1,577. Removal events record 3,108 of 13,696 mm³ of generated tumour (core 1,223 of 2,542, rim 1,885 of 11,154), 3,023 of the 9,329 mm³ planned extent (6,306 mm³ left), 497 mm³ of cortex and white matter and no tract-estimate cell outside the lesion beyond the 23 skull-kerf cells. The cavity is one component with 46 one-cell septa left inside the extent.

Engine additions are opt-in by action field; episodes without them, and
revision 2 dressings, keep their committed law and identities. They are a
conforming haemostatic lining (field dressing revision 3) and a pressed
cottonoid patty (revision 5) that spread only through vacated cells from the
delivery face (at most 30 mm along that open path) with an assumed-research
ooze response, the superseded patty walk (revision 4, kept so the recorded
stage patties replay), an opt-in wider axial look (`fieldRadiusMm`, up to
20 mm) that records its column footprint, and the `assessClosure` readiness
record. The record gates closure on observable criteria only: a recorded stop
decision and the operator's residual estimate; a footprint containing every
current cavity column; at every end of two matched 20 s windows at least 0.9
of the footprint and of the cavity seen (hardware and pooled liquid count
against it); per-column signed return with gross gain under 1 mm³ per window
(an implied 0.05 mm³/s) and under 0.1 mm³ lost out of view; retained
haemostats with the bed beneath UNKNOWN; removable items counted out. It is
bound to a digest of the removed cells and wound identifiers and valid for
120 s; in guarded mode every closure transition taken while the dura is open
is refused without a current passing record. The engine ledger (wounds,
reservoirs, active ooze) is recorded beside it but never gates closure or
reaches the operator; closure over it is recorded as unseen bleeding, a
postoperative haematoma risk. In run 9 (resumed from that stop; the cold replay reached the recorded identity) the tail lined 1,611 mm³ of wall, pressed and retrieved a patty for 6 min and swept 44 tunnels. Six guarded records then failed on observable criteria while visible return was zero: three cavity columns of tumour rim removed at action 1,043 lie under the retained dural margin, outside any axial footprint, and 88 cavity columns stayed under static liquid one re-angled suction pass could not clear (0.80 of the cavity seen). Closure was refused by the engine; the episode ends at action 1,897 without closure.

**Second engine batch, November 30 (run 10).** Readiness revision 2 judges the cavity wall instead of axial columns:
windows along declared microscope directions within 30° of the entry normal, sightlines through vacated cells only,
liquid clear by the operator observation's occlusion law applied to the field-wide tint (an upper bound under the
fluid ledger's one uniform mixture), up to four direction pairs bound to one state digest, wall no admissible
direction sees capped at 2 percent, and a pair failing when the visible level or blood content rises. Revision 1 and
the recorded runs replay to identical ids. Resumed in process from action 1,513, a closed sector now stops only its
own sector; after one extent stage and two corticotomy extensions to the edge of the opened dura the operator stopped
for limited exposure at action 1,741 with 3,218 mm³ (23.5 percent) of tumour removed. After haemostasis, three guarded
records refused closure at actions 2,144–2,346: 0.27 of the wall seen, 20.5 percent of it unseeable from any
admissible direction, and the visible blood content rising 0.65 mm³ per window. Closure was not attempted. The
operator still plans from exact segmentation. Details: [resume guide](operative-rehearsal-resume.md#where-the-operation-stands).

On this intact case both backends found solid interior contact in the skull,
cortex, white matter and generated tumour rim and core. At the middle of the
short pressure-assigned interval on path 494, eight radial samples passed
from a clear bore into vessel wall. Its model flow was 0.3998 mm³/s under
the assigned pressures. No other path has assigned flow. Reinspection of
iteration 06 identified 1.680 mm³ of exposed liquid return in two separate
20 s windows, 22 s apart. Each window fell below the earlier operator's
single-window threshold. Four of the same columns refilled. The revised
operator must account for that recurrence before closing. A dressing can
hide the bed beneath it, so even a stable exposed edge leaves central
haemostasis unknown.
[Intact-material readback](../testcases/outputs/surgical-realism-20261128-continuation/material-followup/intact-material-cpp.json) · [Exposed-field readback](../testcases/outputs/surgical-realism-20261128-continuation/material-followup/exposed-return-f3-audit.json)

## Interactive operative practice

A verified generated checkpoint can start a separate editable episode. The child retains its source, target, physical model, action prefix and original target volume. In Rehearse, mouse or keyboard input proposes an instrument pose. Place, move, activate, apply and withdraw send checked actions to the engine. A contact-limited advance leaves the instrument at its accepted endpoint. Saving and reopening restores the independent episode. [Practice from an accepted state](desktop-workflow.md#practice-from-an-accepted-engine-state)

The complete generated task begins after bone evacuation and the membrane perimeter cut, at boundary 99. Over 121 manual commands, the operator inspects the target and approach, lifts and extracts 49 mm³ of membrane, treats the entire original 27 mm³ target, clears 236 mm³ of kerf debris and withdraws both instruments. A fresh desktop process reproduced all 121 new boundaries, and an independent uncached replay reproduced the 220-action snapshot. **Hold controls** repeats a checked axial move or a short application at the tip as each accepted state reaches the microscope. The deliberate jog and commit controls remain available. The native forceps path preserves the numeric representation of an unguarded jaw request so that placing the instrument and reopening its history give the same state identity. The earlier protected-checkpoint encoding remains readable. [Open and perform the task](desktop-workflow.md#practice-from-an-accepted-engine-state)

The BITE-09 geometric microscope exposes the registered gray-matter estimate through a 14.03 mm dural window. The retained planning surface contributes 4,152 native vertices. The detached estimated membrane and the opening lip now meet on a source-derived sheet. Target conditioning preserved the signs of all source cells through 4,741 geometric cell removals. The earlier five-shell result included a spurious enclosed pocket. The updated mesh has four closed shells, comprising two residual solids and two source-supported voids. The smaller 15-cell focus touched the main component along a voxel edge in the raw mesh. All 91,764 edges of the updated mesh have two incident faces. The whole-residual raw-to-conditioned p95 distance fell from 0.508 to 0.140 mm. [Fixed-camera comparisons and physical measurements](local-storage-ledger.md)

On the recorded UCSF-PDGM-0004 withdrawal, the renderer now reconstructs the junction between removed cells and the original material interface. A half-voxel physical bound and local orientation and intersection checks limit the fit. Raw picking and removal counts still come from the accepted grid. Within the measured cut, sharp-edge curvature fell 26% on brain and 33% on tumor. Raw source, protected vessel buffers and the measured residual of 15,556 mm³ stayed the same. The lower rim and floor appear rounder, while the upper and right walls retain angular edges at this acquisition and engine resolution. The separate TopCoW-014 comparison retains its own named vascular classes. Acquired episodes keep their source-specific inspection permissions.

During local soft-tissue motion, uniquely registered surface points can sample their resting MRI coordinates. Ambiguous correspondences suppress that signal locally. Lighting follows the accepted deformation and recovery. On the generated control, the measured peak correction beyond the raster was 0.233 mm with a 17.15° maximum normal rotation. The generated control has no measured MRI. On a separate source-bound UCSF-PDGM-0007 read-only short hold, 456 displayed vertices moved on a surface with measured T1CE. At the subvoxel displacement tested, the maximum error in the recovered source coordinates was below 0.000007 mm. Free fluid and outlet reservoirs now have separate HUD readouts, with visible wetting confined to the modeled free field. [Geometry, deformation and mixed-fluid recordings](local-storage-ledger.md)

On the generated vascular and tissue control, four held cells reached 0.692 mm peak displacement, falling to 0.066 mm one modeled second after release. Two modeled wound ports emitted 5.979 mm³ before cumulative bipolar contact dose sealed them. Irrigation added 5 mm³ and suction removed 5 mm³. A fresh engine process reproduced the committed history and terminal state. These measurements describe the declared control. Held-out tension RMSE was 0.590 mN against 0.485 mN for zero force. Both frozen 16-to-20 mm stress-stability gates still fail. [Donor benchmark](continuum-donor-transfer.md) · [Stability results](continuum-domain-sensitivity.md). Functional risk on acquired studies remains unknown.

On the M2 Pro with 16 GiB, the matched 1440 × 900 desktop benchmark measured median/p95 input-to-visible time of 90.5/107.5 ms on the cranial control, compared with 79.9/99.3 ms previously. On the 33-command tissue and wound control, native response measured 37.1/224.4 ms and visible response improved from 76.1/329.6 to 64.5/250.4 ms. The wound-case p95 remains above the 150 ms target. Twelve consecutive held cranial steps took 77.2/93.0 ms from each visible proposal to its accepted frame, with 100.0/114.7 ms between accepted frames. GPU execution was 1.59/19.01 ms on the cranial control and 0.65/1.04 ms on the wound control. [Desktop timings and replay evidence](local-storage-ledger.md)

## Continuous operative rehearsal

The previous milestone established four-channel MRI preparation, revision-bound
playback and a retained acquired refusal. Its films showed that native anatomy
was difficult to read and the recording held one image between action boundaries.
The selected four-sequence route lacked an intact-state decision, and the
generated opening left debris. The desktop now exposes the following outcomes.
[Workflow and reproduction](desktop-workflow.md#reproduce-continuous-rehearsal) · [Private evidence index](local-storage-ledger.md).

| Starting evidence | What the desktop demonstrates | Evidence boundary |
| --- | --- | --- |
| UCSF-PDGM-0004, preprocessed T1CE/T1/T2/FLAIR, supplied enhancing target (label 4), MONAI BraTS 0.5.4 | Three entry windows measured 16.32, 26.36 and 59.15 mm. The shortest left-superior corridor contains 151 mm³ of sampled non-target tissue. Its revision, target, route and preparation bind to an intact STOP that reopens with both tools outside, zero actions and all 15,672 mm³ of engine-grid target remaining. | No physical treatment candidate was evaluated on this revision. No reviewed acquired case qualified for a full procedure. [Admission requirements](supratentorial-procedure-policy.md) |
| Original UCSF-0004 recording, separate revision and trajectory | Over 43.2 simulated seconds, 53 actions removed 66 mm³ of mapped non-target tissue and zero enhancing target. Purple identifies the supplied target. Magenta on the slices identifies a vesselFM estimate. | The historical refusal measures a different preparation. Vascular clearance and postoperative function remain unknown. |
| Generated post-scalp square shell | The planner compares immediate STOP with complete access, treatment, suction and exit. Its accepted 200-action branch charges 285 mm³ bone and 49 mm³ membrane, treats 27/27 mm³ target, clears 236 mm³ debris and withdraws both tools. It satisfies the frozen canonical endpoint. | The original 119-action alternative still fails with 236 mm³ retained debris. Scalp exposure cost is outside this starting state. |
| BITE-09 MRI, supplied tumor and SIAM DS715_NODA fold 1 estimates | The whole-head view links to native slices. Operative Steps offers raw or conditioned surfaces, a registered exterior and an optional teaching cutaway. The original spiral contacts 3,224 display cells (98.39 mm³). Overlapping passes contact 4,741 (144.68 mm³) and preserve both original residual components. | Opening, retraction and aspiration here are geometric illustrations. Most tissue boundaries come from an unreviewed estimate. |
| UCSF-0005 same-patient acquisition addition | Adding T1 and FLAIR to T1CE and T2 preserved 35 masks and marked three routes stale. At RAS (−97, 113, 85) mm the supplied enhancing label is positive at T1CE voxel (97, 126, 85). Each other acquisition explains why registration review is required there. | A newly listed scan need not change a mask. Source grid, coverage and provenance remain available after reopening. [Source comparison](fresh-patient-reproduction.md) |
| TopCoW-001, a separate patient's CTA and supplied masks | The superior sagittal sinus has one 26-neighbor component and ten face-connected components. The geometry retains the sampled diagonal links. | Empty anterior communicating artery masks leave presence unknown. This CTA supplies no evidence for UCSF. [Vascular review](native-vascular-geometry.md) |

**Recorded motion.** Live playback and MP4 export seek accepted observations at
their recorded times. The completed shell has 862 observations, 462 inside
actions, with 309 interior pose changes and 25 interior removal changes. An
attempted exchange with an inserted tool preserves the rejected state. Backward
seeks reproduce the earlier tool, tissue and cumulative ledger.

**Display accuracy and cost.** On the curved generated fixture, mean cap-normal
error went from 7.11° to 6.47°. Mean tangent-plane error increased from 0.069
to 0.107 mm. Groove depth remained underestimated (2.96 mm displayed, 3.48 mm
analytic). All 87 branch samples, the 1 mm membrane, both target components
and 1,377 coincident material-interface vertices were preserved. On an Apple
M2 Pro with 16 GiB, a 15,180-triangle CPU benchmark went from 77.77 to 11.31 ms
for a full rebuild and 52.59 to 13.99 ms for a local update. The curved case
settled in 167.26 ms against a 166.73 ms target with 50 ms sampling. A repeat on the integrated build took
111 ms for the curved case, 1,403 ms for the square and 181 ms for the acquired case. These
measurements assess the display. Anatomical and biomechanical validity require
independent evidence.

**Held-out planning.** Six generated comparisons used a prospectively committed
freeze and the existing seed-17 actor. On both unseen 22 mm³ targets in the
known square shell, the actor and one-ply search chose the central route,
treated 14 mm³ and retained 8 mm³. Each run paid for the same opening, cleared
236 mm³ debris, recorded 1 mm³ of overlapping neural/motor/CST removal, stopped
and withdrew both tools. Opening, cleanup and exit used shared scripted skills.
Across four post-access layouts, the actor treated 459 mm³ versus 297 mm³ for
search, using 50 versus 23 physical requests. On the neural-overlap case it
removed more neural tissue (54 versus 27 mm³). These results do not establish
an overall advantage. Vascular and observed functional outcomes were unavailable.
A stable-source repetition reproduced all 12 trajectories, including refusals and
endpoints. Neither method was tested on a patient.

The annotated CTA comparison preserves the supplied right M2 branches as
separately inspectable layers. All five vessel inference alternatives failed
selection, and the highest-ranked diagnostic alternative failed verification.
The default remains Gaussian patch blending at a 0.50 threshold.
[Measurements and native viewing instructions](data-rebuild.md#annotated-cta-vessel-comparison).

Next work requires independently reviewed acquired operative compartments,
positive and negative coverage, task permissions and swept access and exit
evidence with corresponding admission and refusal controls. Independent geometry
and functional references, source-resolution fold recovery and interactive
frame-time tails remain open.

## Fixed-target procedure comparison

UCSF-PDGM-0004 supports a post-exposure, source-bound comparison on a
supplied enhancing tumor. The prospective objective was 100 mm³ of owned
target removal followed by withdrawal, with the same 160 mm³ non-target
cap and 150 s aspiration budget per arm. A deterministic geometric search
selected two corridors with entries 31.8 mm apart. Each started from the
same zero-action state and used five 15 s scripted CUSA applications.
Neither trajectory advanced to the end of its requested path.

| Engine measure | Short access | Alternate entry |
| --- | ---: | ---: |
| Requested length / recorded tip advance, mm | 15.5 / 10.20 | 24.0 / 10.63 |
| Owned target removed, mm³ | 103 | 116 |
| Whole original annotation remaining, mm³ | 15,569 | 15,556 |
| Non-target brain removed, mm³ | 46 | 33 |
| Elapsed simulated time, s | 77.1 | 77.1 |
| Goal reached and withdrawn | Yes | Yes |

Both arms assumed scalp, skull and dural exposure. Zero removed cells in
mapped vessels and named exclusions describes the available masks. Dedicated
angiography, skull-opening cost and patient-specific functional outcomes
remain unknown. Less than 1% of the original 15,672 mm³ annotation was
removed on either route. The frozen patient CUSA policy requires a different
prepared starting state, action space and budget.

The standardized native viewer comparison favors BITE-09 for cortical folds
with a supplied tumor, TopCoW-014 for arteries and major venous channels,
CADS-465 for CT skull, and IXI265 for deep MRI structures. Meningioma
sub-06 retains a conflict at the MRI envelope and CT skull boundary.
Among reviewed holdings, no accepted glioma case combines tumor MRI, skull
CT and dedicated angiography in a compatible operative state.
[Viewing and comparison](desktop-workflow.md#compare-two-recorded-procedures-on-one-target) ·
[Studies and recordings](local-storage-ledger.md).

## Acquired scan-to-procedure demonstration

IXI077 joins acquired T1 MRI and a partial-coverage MRA to a recorded
post-exposure ultrasonic aspirator (CUSA) rehearsal. The native plan and
the recording identify the same 30 mm approach and synthetic target. A
fixed script configured and placed the instrument, applied aspiration, then
withdrew it. The 10 actions span 211.1 simulated seconds. The engine
removed 27 of 282 target cells (28.48 mm³) and 314 other tissue cells
(331.17 mm³), leaving 255 target cells (268.94 mm³). This episode is a
baseline for testing whether a different action sequence can reduce the
cost to surrounding tissue.

The desktop export captured 1,075 engine observations. An independent
check compared the painted source cells and instrument poses at all 11
boundaries and 42 intermediate observations with the recorded actions.
Separate fresh processes reopened the selected plan, the mid-procedure save
at 42 removed cells and the endpoint at 341 removed cells.

The scalp, bone and dural opening are assumed. The MRA registration
supports visual inspection. Its uncertainty and the partial slab leave
vascular clearance unknown. The evaluated frozen policy has a generated
case contract. The IXI077 episode uses the recorded script.
[Watch or reproduce the episode](desktop-workflow.md#replay-the-ixi077-t1-and-mra-case).

The earlier demonstration at `b05a5534` used preoperative **UCSF-PDGM-0004**, revision
`557b567cecdc3b109cd86873cc74c30c957b35876532a63f882eb8cca62c5844`.
Four preprocessed structural MRI volumes and supplied tumor labels are available.
The four-channel preparation produced revision
`4ffe2dc58f994485f092da208be175dad432f0f1372881448dc33ccad838cd34`.
That portable study holds all four acquisitions, the supplied target, three
additional model estimates and the selected geometric window together.
It cold reopened in the engine at boundary zero. Loading the historical
preparation against this newer revision was refused. The original revision
reproduced all 54 recorded boundaries, including a fresh-process midpoint
at action 26 with 46 mm³ of mapped non-target removal.
The selected target is `enhancing_target` (label 4). Core and FLAIR signal
remain separate. No paired CT, dedicated angiography or patient-specific motor
and second functional maps qualify this case.

| Acceptance item | Demonstrated result | Remaining boundary |
| --- | --- | --- |
| MRI preparation | MONAI BraTS 0.5.4 produced 14,023 enhancing, 22,561 core and 37,595 whole-abnormality voxels. All three estimates reopened alongside the supplied labels. Missing FLAIR, cropped T2 and unreviewed shifted T1 each withheld inference. | The masks are nested. The case overlaps BraTS2021. Membership in the checkpoint's training set is unresolved. |
| Incremental same-patient evidence | On separate meningioma sub-13, adding CT revealed 341,425.75 mm³ of density-labelled tissue. The two CT reconstructions disagreed at 699,679 thresholded voxels. Deliberately mismatched landmarks had residuals of 42.30, 42.30 and 41.40 mm. Refusal preserved the revision. | The proposal includes teeth and extracranial bone. The CT reconstructions are correlated. Cross-frame quantitative fusion remains withheld. Automatic local source precedence currently covers bone. Other structure disagreements remain available for review. |
| Distinct entry windows | The left-superior, posterior-superior and anterior-superior routes measured 16.32, 26.36 and 59.15 mm. Their capsule samples contained 151, 213 and 559 mm³ of estimated non-target brain and 44, 94 and 103 mm³ of target, respectively. The shortest window was selected for inspection and cold reopened. | These geometric intersections do not establish vascular clearance, injury or treatment. |
| Geometric playback | BITE-09 contributed a gadolinium T1 and source tumor mask. SIAM DS715_NODA fold 1 supported illustrative flap, dura, retraction and aspiration. The 0.3125 mm display grid sampled MRI acquired at 1 × 0.547 × 0.547 mm and model output from 0.75 mm inference. | The original spiral removed 98.39 mm³ of local display labels. The overlapping sweep removed 144.68 mm³. Whole-lesion removal and physical response remain unassessed. |
| Acquired engine recording | The separate UCSF preparation on `prepared-task-1` replayed 53 actions over 43.2 simulated seconds. It removed 66 mm³ of mapped non-target tissue and 0 mm³ of target. Both instruments withdrew. All 15,672 mm³ of the original engine-grid target remained. | The comparison stopped because no tested two-tool continuation was admissible. The newly inspected left-superior window has no executed trajectory. |
| Controlled treatment and refusal | A generated post-access superior route treated 54 of 108 mm³ and withdrew. The inferior/posterior attempt hit protected clearance. The rejected preview retained its state. | This control starts after access. Acquired exterior-to-target treatment remains open. |
| Opening through treatment | A separate generated, post-scalp alternative replayed 119 actions. Bone and membrane opening cost 285 mm³ bone and 49 mm³ other tissue. It removed 27/27 mm³ of target and mechanically withdrew. The hidden desktop verified all 120 boundaries and matched all 42 states in the cutaway-off film. | The current planner recommended STOP. The alternative retained 236 mm³ of debris and failed the canonical withdrawal endpoint. Scalp exposure cost was unknown. |
| Vascular consequences | On a generated arterial-occlusion control, the shared evaluator recorded 2.319 supply-deficit seconds and 0.244 drainage-deficit seconds with zero bleeding. Venous occlusion reversed the values. | The reward requires a declared graph with supply/drainage regions; since 2026-11-27 any source class is admitted and labelled. The acquired preparations lack vascular and functional outcome evidence. |
| Matched RL and search | On previously evaluated generated parent 200, the frozen seed-17 actor treated 243/243 mm³ in 14 physical calls. One-ply search treated 27/243 in eight calls with two refusals. Both stopped and withdrew. Each had 56 calls and 25 s available and saw the same 28 features and legal-action mask. | This single result establishes no patient-level advantage. Acquired policy inference was refused. |

Full acquired completion remains **0**. It requires an independently reviewed
procedure contract with intracranial coverage, brainstem and cerebellar exclusion,
permitted entry and compartment, treatment and work domains, operative
prerequisites and swept instrument access. Since the owner decision of
2026-11-27, the policy, planners, search and RL environment admit acquired
sources under the same structural checks and report the source class and role;
no acquired case has that declaration yet. Postoperative deficits, perfusion and outcome probabilities
remain unvalidated. The source build passed 277 integrated Python tests
and 1,460 desktop tests. A forward-scrub repair also passed 64 stage and
replay tests and 60 integration checks. [Demonstration files](local-storage-ledger.md) ·
[Reproduction commands](desktop-workflow.md#reproduce-the-acquired-replay-and-generated-comparison).

The November 18 evidence-aware planning milestone adds an opt-in cortical
access assessment and named preservation decisions. The matched generated
overlap control retained the same treatment and residual with less CST
membership removal. The critical-residual control recorded a supported
boundary and checked withdrawal. [Results and reproduction](approach-comparison-checkpoint.md#evidence-aware-planning-milestone).
The subsequent native integration displays source-bound comparisons for
UCSF-PDGM and EDEN, with explicit reassessment and unavailable procedural
outcomes. [Native glioma evidence](approach-comparison-checkpoint.md#native-glioma-evidence-integration).

| Need | Entry point |
| --- | --- |
| Objective, capability boundaries and next dependencies | [Decision-system objective](decision-system-objective.md), [progress and evidence](decision-system-progress.md), [procedure policy](supratentorial-procedure-policy.md) |
| Current architecture and backend limits | [Desktop architecture/workflow](desktop-workflow.md), [C++ delivery](cpp-acceleration.md), [packaging](electron-packaging.md) |
| Native comparison, generated procedure controls and matched baseline | [Verified results and reproduction](approach-comparison-checkpoint.md) |
| Build and ordinary verification | [README development commands](../README.md#local-development); `pnpm --dir desktop test`, `pnpm --dir desktop build`; focused Python tests for the touched subsystem |
| Independent replay/monitor tooling | [Maintained rehearsal support](../scripts/rehearsal_support/README.md) |
| Source collections and data-root workflow | [Local HDD ledger and access limits](local-storage-ledger.md), [EDEN segmented cohort](eden2020-healthy-synthetic.md), [data rebuild](data-rebuild.md); ignored `testcases/README.md` and HDD `catalog/START-HERE.md` |
| Experimental features | [Neighboring paths integration contract](neighboring-paths-panel.md), [continuum](voxel-continuum.md), [research planning](research-planning.md), [interactive approaches](interactive-patient-planning.md) |
| Historical steering, requirements and negative results | [Master plan](../MASTER_PLAN.md), [experiment log](../EXPERIMENT_LOG.md), [retired steering, handoff and status diaries](retired-docs-20261126.md) |
| Topic index for agents and new contributors | [AGENTS.md](../AGENTS.md) |

SurgicalEngine remains authoritative. Source ownership/admission, anatomical
exclusions, cumulative harm, vascular consequences, STOP/withdrawal, residual
target and replay/save compatibility remain required across both backends.
Historical disabled planners and the optional Qt prototype remain available;
`app/reslice.py` is also used by current registration. Do not reopen guarded
planning/training paths while reproducing earlier work.

The [cleanup execution record](cleanup-execution-20261116.md) explains the verified
historical archives, checkout reduction, restoration and remaining KEEP decisions.
Superseded steering prompts, handoffs, status diaries and unlinked one-off notes
are listed with restore commands in the [retired documentation index](retired-docs-20261126.md).
