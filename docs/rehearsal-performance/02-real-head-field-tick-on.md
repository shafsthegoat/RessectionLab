# Rehearsal performance · Real-head field tick on November 30

Part of [Rehearsal performance](../rehearsal-performance.md).

### Real-head field tick on November 30

On the paused EDEN2020 CTRL_1277 operation, cProfile put 58–78 percent of
substep time in `tick_fields`: per-cell scalar shifted-occupancy lookups (7.2
million in 15 late actions) and NumPy neighbour generation in the fluid
overflow pass, and a Python choice loop in posture relaxation. Engine-speed
batch 2 visits only overflowing cells in the same order with stride
neighbours and one batched occupancy query per substep, decides relaxation
choices in arrays, and keeps a long-lived shifted occupancy's value array.
The original paths stay selectable (`RESECTIONLAB_REFERENCE_PATHS`), a
differential test compares the state after every substep, and every recorded
state id is reproduced. Segment wall time: debulking 60.6 → 24.0 s, field
control 58.5 → 15.3 s, late suction and parking 237.2 → 42.2 s, haemostasis
103.5 → 14.6 s (the last two also include the concurrent rollback-copy work;
the table and the attribution are in the
[engine speed handoff](../operative-rehearsal-resume.md#engine-speed-handoff)).
Batch 3a (same day) kept the lattice tick's ledger and material views between
substeps, halved the CUSA contact search's `touched` calls and shared each
lumen section's geometry across that search, and proved unchanged scene
metadata without re-digesting it: debulking 24.0 → 18.1 s, field control
15.3 → 13.0 s, late suction and parking 42.2 → 35.2 s, haemostasis
14.6 → 11.8 s and the first 120 actions from source 78.8 → 67.0 s, every
state id reproduced.

These mid-day batch figures were measured in the shared working tree while
other agents' engine-core edits were present: batch 1 in a copy of the source
that held their uncommitted files, batches 2 and 3a in the tree itself, where
"reference" switched back only that batch's paths. They show each batch's
share, not a clean before and after. The clean comparison follows.

### Clean final comparison of the reference law (November 30)

Measured on the evening of November 30 on a quiet machine
(`testcases/outputs/engine-speed-20261130/final-bench/`, `run-final.sh`,
`summary.txt`, per-workload `*.json` and `*.log`). `scripts/engine_segment_bench.py`
re-executed the same recorded actions twice: from a `git archive` export of
`84309f3e` ("before"), and from the branch head ("after"; code of
`9ac07d29`, the later commits are documentation). Both used legacy stepping,
with no revision-2, removal-field or fluid-law declaration. Every recorded
state id was equal in both trees. Per-action times are in seconds.

| Workload (actions) | Total s | Median s | p95 s | Max s | Simulated s per wall s | Peak RSS MB | Speedup |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A early opening, from source (120) | 75.0 → 54.0 | 0.35 → 0.20 | 2.04 → 1.72 | 3.1 → 3.0 | 2.241 → 3.116 | 707 / 688 | 1.39× |
| B debulking from 1,184 (15) | 61.5 → 19.5 | 2.95 → 0.83 | 7.99 → 2.58 | 9.3 → 3.0 | 0.567 → 1.789 | 709 / 719 | 3.16× |
| C field control from 1,243 (15) | 59.8 → 11.7 | 1.46 → 0.40 | 16.93 → 2.73 | 22.7 → 4.3 | 0.109 → 0.557 | 702 / 713 | 5.12× |
| D late field control and parking from 1,513 (15) | 252.9 → 37.5 | 3.36 → 0.66 | 32.67 → 4.77 | 123.8 → 17.0 | 0.044 → 0.295 | 706 / 711 | 6.74× |
| E haemostasis from 1,807 (9) | 110.8 → 12.0 | 1.81 → 0.67 | 42.28 → 4.15 | 42.3 → 4.2 | 0.037 → 0.343 | 706 / 717 | 9.26× |

The exit gate asks for at least 5× on every workload, so it is met on C, D and
E and not on A or B. Real time (1 simulated second per wall second) under the
legacy law is reached on A and B but not on C, D or E. The baseline column is
the reference for the gate. The batch tables above and in the
[engine speed handoff](../operative-rehearsal-resume.md#engine-speed-handoff) used
other "before" figures, such as D at 237.2 s, measured on other sessions and
trees. Those figures are not substitutes for this comparison.

### Stepping revision 2: a world clock beside the motion clock (November 30)

Revision 1 advances the whole world once per spatial substep of the moving
tool (`max(ceil((distance + 40·angle) / 0.333 mm), ceil(duration / 0.1 s))`),
so the cost of passive physics follows tool travel, not simulated time. An
instrumented re-execution of the frozen workloads
(`testcases/outputs/engine-speed-20261130/world-clock/measure_step1.py`,
`step1-summary.txt`; walls inflated about 1.7× by the instrumentation) gave:

| Workload | Substeps | Simulated s | Free flight (substeps / wall) | World work | dt median | World updates at 10 / 20 / 60 Hz |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B debulk 1,184 | 360 | 34.8 | 0 % / 0 % | 56 % | 97 ms | 349 / 697 / 2,091 |
| C field 1,243 | 509 | 6.5 | 95 % / 78 % | 68 % | 3.9 ms | 66 / 131 / 391 |
| D late park 1,513 | 2,537 | 11.1 | 87 % / 75 % | 67 % | 1.2 ms | 111 / 222 / 665 |
| E haemostasis 1,807 | 837 | 4.1 | 98 % / 82 % | 63 % | 3.1 ms | 41 / 82 / 246 |

"Free flight" is an inactive move or withdrawal, nothing held, no other active
instrument and no swept contact. World work is the field tick, lattice,
vascular graph, thermal end steps, suction support and post-deformation shaft
recheck. B is all CUSA holds already sampled at 10 Hz, so any world rate above
10 Hz would make it slower; that fixed the declared rate.

`surgical_world_clock.py` (opt-in `configure` with `steppingRevision: 2`) keeps
the revision-1 substeps for everything coupled to a contact and moves passive
physics onto a 10 Hz world clock; an inactive move is tested by one batched
swept-cover query per world interval and its contact-free prefix advances
kinematically (design and guarantees in
[surgical physics V2](../surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#stepping-revision-2-world-clock-and-free-flight)).
Matched comparison on forks of the saved checkpoints, revision 2 declared on
the fork, the same recorded actions (`matched_run.py`, `compare_matched.py`,
`*-compare.txt`):

| Workload | Wall s rev 1 → 2 | Median / p95 / max per action (s) | Simulated s per wall s | Legacy substeps → world ticks |
| --- | ---: | --- | ---: | ---: |
| B debulk | 18.2 → 17.8 | 0.79/2.54/2.87 → 0.75/2.48/2.82 | 1.92 → 1.95 | 360 → 348 |
| C field | 11.0 → 3.9 | 0.38/3.00/4.08 → 0.27/0.46/0.62 | 0.59 → 1.67 | 509 → 65 |
| D late park | 34.8 → 7.3 | 0.63/7.80/15.80 → 0.37/1.03/1.18 | 0.32 → 1.51 | 2,537 → 110 |
| E haemostasis | 11.3 → 3.9 | 0.66/3.34/3.91 → 0.45/0.80/0.86 | 0.36 → 1.06 | 837 → 41 |

Every action status, reason and end pose, every removed cell, injury event,
deformation node (0.0000 mm difference) and material-exposure ledger matched.
The liquid differs by at most 0.2 mm³ of about 3,000 mm³ (B, C): the world
clock lags the motion clock by less than one 0.1 s period, so the last
fraction of a period of ooze has not yet been emitted (B: 0.21 mm³ less added,
every ooze entry correspondingly smaller). Liquid balance is exact in both.
Peak RSS 658–698 MB in both. Without the declaration the recorded ids are
unchanged (A: 120 of 120 from source, B 15, C 15, D 15, E 9).

The worst workload, E, runs at 1.06 simulated seconds per wall second: real
time is reached, without margin. Profile of D under revision 2 (9.9 s
profiled): a world tick costs about 31 ms (field tick 13, lattice 12, the rest
vascular graph, occupancy and shaft recheck), 35 percent of the total; a
narrow-phase contact substep about 6–7 ms of motion work (contacts, vessel-lumen
refinement, rollback checkpoint 2.4 ms); the broad phase 15 ms per world
interval, most of it the per-capsule vessel-lumen refinement when a lumen
section lies within the run's bounds; state ids 0.7 s. The next step is a
resident typed-array world state (fluid and debris as dense float arrays over
the free cells, lattice nodes and velocities as arrays, occupancy as a
revisioned integer raster) with a native field and lattice tick and a journaled
rollback: that removes the 31 ms Python world tick (target under 3 ms, allowing
20–40 Hz) and the per-substep checkpoint, and is what a 10× margin needs.

### Resident world state and native field tick (November 30)

Stage 2 (`surgical_world_state.py`, `world_native.cpp`; design, sync and
exactness contracts in
[surgical physics V2](../surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#resident-world-state-and-native-field-tick),
build in [C++ acceleration](../cpp-acceleration.md#native-world-tick-of-stepping-revision-2-_world_cpp-november-30)).
Matched runs on forks of the same checkpoints, revision 2 declared on the
fork, the Python tick (`RESECTIONLAB_REFERENCE_PATHS=world-tick-native,world-state-resident`)
against the resident arrays and native kernel, run back to back
(`testcases/outputs/engine-speed-20261130/world-state/run-matched.sh`,
`matched_ws.py`, `compare_ws.py`, `compare.txt`). The state id after every
action is the same at 10 Hz on all 54 actions; the differential tests compare
it after every world tick.

| Workload | Wall s | Median / p95 / max per action (s) | Simulated s per wall s | ms per world tick | ms per contact substep | Broad phase ms per run | Peak RSS MB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B debulk | 22.6 → 18.6 | 1.05/3.09/3.25 → 0.92/2.67/2.93 | 1.54 → 1.88 | 35.4 → 23.7 | 23.4 → 23.6 | – | 660 / 680 |
| C field | 5.0 → 4.0 | 0.36/0.59/0.68 → 0.26/0.48/0.63 | 1.30 → 1.64 | 37.7 → 24.3 | 9.9 → 9.9 | 10.6 → 7.3 | 647 / 646 |
| D late park | 8.7 → 7.9 | 0.47/1.24/1.26 → 0.44/1.23/1.27 | 1.27 → 1.40 | 32.0 → 21.4 | 4.6 → 5.0 | 8.6 → 8.6 | 656 / 680 |
| E haemostasis | 4.4 → 4.2 | 0.49/0.88/0.95 → 0.39/0.90/0.92 | 0.93 → 0.98 | 28.0 → 21.2 | 9.8 → 10.3 | 20.3 → 16.4 | 637 / 630 |

(Walls include about 3 % timer overhead; machine-to-session variance is about
10 %, so the stage-1 table above is not directly comparable.) Of the world tick
the field part fell from 10–14 to 5–7 ms (the kernel itself 1.4 ms; the rest is
ooze and the vascular graph interval) and the lattice from 12–13 to 6–7 ms (the
obstacle test). Under cProfile (D) the remaining 16.5 ms tick is the lattice
7.4 ms (solve, exposed-patch activation, system), the post-deformation shaft
recheck 5.1 ms (`touched`, which recomputes the occupancy key per envelope),
fields 2.6 ms and the vessel graph 0.8 ms. A contact substep is unchanged
(4.6–23 ms; its rollback checkpoint 2.5 ms). The broad phase memo of section
geometry helps where many sections are in reach (C, E) and not in D, where the
per-capsule `refine_contacts` calls (0.17 ms each, 3,676 in D) remain.

World rate. Delivering the same actions at 20, 40, 80 and 160 Hz:

| Workload | Simulated s per wall s at 10 / 20 / 40 / 80 / 160 Hz | ms per tick at 10 / 40 / 160 Hz |
| --- | --- | --- |
| B | 1.88 / 1.37 / 0.91 / 0.54 / 0.32 | 23.7 / 19.7 / 17.7 |
| C | 1.64 / 1.23 / 0.75 / 0.50 / 0.27 | 24.3 / 21.6 / 18.9 |
| D | 1.40 / 1.14 / 0.79 / 0.50 / 0.28 | 21.4 / 17.8 / 17.2 |
| E | 0.98 / 0.87 / 0.62 / 0.43 / 0.25 | 21.2 / 18.1 / 16.9 |

Against 160 Hz every rate gives the same statuses, reasons, end poses, removed
cells, injury events and deformation (0.0000 mm), ooze entries within 6·10⁻¹¹
relative, and liquid within 0.01 % (L1; B 0.35 mm³ at 10 Hz, 0.08 at 40 Hz of
2,912 mm³; D and E identical): on these workloads the liquid is near its
structural steady state, so the rate barely matters. The generated released
slug is the binding transient (13.7 / 5.6 / 2.3 / 0.7 % at 10 / 20 / 40 / 80 Hz),
so the lowest rate under 3 % on every comparison is 40 Hz, and at 40 Hz all
four workloads fall below real time (0.62–0.91). The default therefore stays
10 Hz pending a decision; the rate is now a declared parameter (`configure`
with `steppingRevision: 2, worldClockHz: N`, 1–1000) recorded in the state, so
a recording replays at its own rate. The per-tick cost no longer falls with a
faster kernel: about 17 ms remains at any rate, almost all outside the field
laws.

Unchanged by stage 2: recorded revision-1 ids (A 120 of 120 from source, B 15,
D 15, `*-legacy-ids.json`); clone of the haemostasis checkpoint 71 → 78 ms
(noise), a fresh engine over a decoded state 73 → 73 ms, a JSON reset 48 → 49 ms
(`forkbench.py`, `fork-*.json`). A fork's first tick costs 1.4 ms more than its
second (its key cache); the 14.5 MB occupancy memo is per scene, not per fork.

### Fluid law revision 2 tick cost (November 30)

The opt-in hydrostatic fluid law (`fluidLawRevision: 2`; law and evidence in
[surgical physics V2](../surgical-physics-v2/05-fluid-law-revision-2-hydrostatic-fill-and-spill.md#fluid-law-revision-2-hydrostatic-fill-and-spill-per-body))
replaces the native field kernel's relocation, overflow and relaxation. Its
Python tick on settled real states is 2.9 / 3.0–3.2 / 1.8 ms (C / D / E)
against the kernel's 1.0 / 0.8 / 0.4 ms; on D the recorded actions run at 1.99
and 1.46 simulated s per wall s at 20 and 40 Hz, against 2.37 and 1.85 without
the law. A native kernel is not built yet.

### Stage 3: unchanged-world scopes, journaled rollback and forks (November 30)

Revision 2 only (design and safety arguments in
[surgical physics V2](../surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#unchanged-world-scopes-journaled-rollback-and-forks)):
occupancy owners pinned inside provably write-free scopes instead of re-keyed
per query, a batched post-deformation shaft recheck, one rollback copy per
eight journaled steps with a redo journal, per-section lumen support points,
a cheaper `clone()` and a public `fork()`. Evidence under
`testcases/outputs/engine-speed-20261130/stage3/` (`run-*.sh`, `matched_s3.py`,
`compare_s3.py`, `compare-*.txt`).

Harness correction. The matched-run harness of stages 1 and 2 timed
`SurgicalEngine._substep` by replacing it, which made `_stock_graph_transition`
false, so the vascular-graph helpers re-verified the scene metadata (a 2.5 ms
`marshal` encoding of the properties) four times per world tick and per
substep: 3.6 s of a 22 s profile of B. Production steps were never affected.
`matched_s3.py` admits its timer as stock; every number below uses it.
A second, environmental bias: `native_backend._check_live` stats 34 backend
files on each native call outside the bounded executor, 0.04 ms from a copied
tree and 0.10 ms from `src/` on this Mac. The before/after table therefore runs
both versions from copied trees (`before-src`, `final-src`), interleaved.

Identity. Revision-2 state ids equal to the previous implementation after
every action of B, C, D and E at 10, 20 and 40 Hz (162 of 162). Recorded
revision-1 ids equal on A (120 from source), B, C, D and E. Dual-run journal
check (`RESECTIONLAB_VERIFY_ROLLBACK_JOURNAL=1`, with
`RESECTIONLAB_VERIFY_OCCUPANCY_PIN=1`) on B–E at 10 Hz: a forced journal
rollback at every journaled step, 862 rollbacks replaying 2,569 steps, every
journal-restored id equal to the copy's and every action id equal; every
pinned occupancy answer equal to the re-keyed owner. The real workloads
contain no narrow-phase refusal, so the tests force them (tissue contact, tool
collision, protected structure, injury mode, narrow and free flight).

Simulated seconds per wall second, before → after (fair A/B, copied trees):

| Workload | 10 Hz | 20 Hz | 40 Hz | ms per world tick at 10 / 40 Hz (after) | ms per contact substep (after) | Rollback copies at 10 Hz |
| --- | --- | --- | --- | --- | ---: | --- |
| B debulk | 2.45 → 2.51 | 2.06 → 2.09 | 1.52 → 1.73 | 15.9 / 8.8 | 20.1 | 360 → 53 (0.69 → 0.11 s) |
| C field | 2.19 → 2.33 | 1.79 → 1.89 | 1.20 → 1.33 | 11.3 / 9.7 | 4.2 | 64 → 19 |
| D late park | 1.88 → 2.19 | 1.59 → 1.95 | 1.27 → 1.56 | 10.2 / 6.7 | 3.5 | 397 → 64 (0.86 → 0.16 s) |
| E haemostasis | 1.44 → 1.51 | 1.26 → 1.35 | 1.02 → 1.12 | 10.4 / 6.8 | 5.9 | 41 → 12 |

Run from `src/` (the production layout on this Mac, slower file stats) the
after column at 40 Hz is B 1.68, C 1.39, D 1.41, E 0.95. The shaft recheck is
2.0–2.5 ms of the tick (5.1 ms before, under cProfile).

World rate decision. 40 Hz, the lowest rate whose released-slug error is under
3 %, is now real time on all four workloads (1.12–1.73), with a margin of 12 %
on E, which falls just below real time (0.95) when the integrity check stats
from `src/`. Recommendation: make 40 Hz the default for new revision-2
declarations (no recording declares revision 2 yet, so the change is free)
once the per-call integrity stat is batched, which on its own restores E's
margin; until then 20 Hz (5.6 % slug error, 1.35–2.09) is the safe real-time
choice. The default stays 10 Hz until the owner decides. Later the same day two
things changed. The disk part of the integrity check now runs once per action
([C++ acceleration](../cpp-acceleration.md#native-world-tick-of-stepping-revision-2-_world_cpp-november-30)).
Recordings that declare revision 2 now exist: run 11 and the desktop practice
episodes. All of them name `worldClockHz` (40 Hz, or 20 Hz in practice), so a
new default would still not change them. The default is still 10 Hz.

Forks (haemostasis checkpoint, median of 7, from `src/`, `forkbench.py`,
`fork-*.json`): `clone()` 73 → 46 ms (the whole-state native attempt that was
always declined is skipped; the rest is the observation entries and one
integrity check per native call); `fork()` 1.75 ms (target under 10 ms; it is
the transition clone, 1.7 ms before and after); a fresh engine over a decoded
state 75 → 74 ms and a JSON reset 48 → 49 ms, unchanged (both rebuild from
JSON).

Profile at 40 Hz after stage 3 (final tree, cProfile). B (29.6 s): world ticks
17.8 s, 12.8 ms each = field laws 5.1 ms (the ooze/bleeding tick alone 3.6 ms,
Python), lattice 4.5 ms (of which exposed-patch activation 1.4 ms), shaft
recheck 2.7 ms; the brain-shift occupancy owner is rebuilt after every CUSA
removal (116 rebuilds, 46 ms each, 5.3 s); CUSA instrument advance 5.7 s.
D (10.1 s): ticks 8.7 ms (lattice 3.9, shaft 2.4, fields 1.8), free flight
3.0 s, drilling heat integration 1.5 ms per call (0.9 s), integrity checks
0.6 s, state ids for the harness 1.1 s. Next: an incremental brain-shift owner
(update for removed cells instead of rebuilding), the ooze tick and the lattice
step in the world kernel, and one integrity check per tick instead of per
native call.

### Live practice on a late real-head state (November 30)

The live desktop can now start a practice episode on a late state with
stepping revision 2 ([how to start one](../desktop-workflow.md#start-a-real-time-practice-episode-from-a-saved-late-state)).
The workload is CTRL_1277 run 8 `stage-5-controlled` (action 1,513). The
episode is resumed from the package's embedded engine state. It is **resumed
from a saved state, not replay-verified**. The scene draws the production
operative source surfaces from `baseline-images/source-asset-run8` (found
through `RESSECTIONLAB_SOURCE_SURFACE_DIRS`, with a case-hash check).

Protocol (`desktop/electron/verify-live-practice.cjs`, summary
`desktop/scripts/summarize-live-practice.mjs`). Each arm used a fresh hidden
Electron at DPR 1 with the window never shown, run through `dev_job.py`. The
same trusted CDP inputs on the production controls ran in this order:

1. Suction: place, align, lower, hold to apply ×8, then a second hold while
   the viewing angle changes every animation frame (the rendering
   measurement), lift and withdraw.
2. CUSA: place on the planned line, descend (2.94 s), activate, hold to
   advance ×8, hold to apply ×8, deactivate, withdraw, re-place and re-enter.

The control's own eight-second limit ends a hold early, so each held sequence
had 6–8 ticks. Input-to-visible ends at the completed GPU fence of the frame
that published the matching accepted state. It starts at the trusted input
for clicks and the first held tick, and at the tick's request for later held
ticks. The rendering hold is excluded from latency.

Rendering, while a hold is stepping and the camera moves every frame. The
hidden window drives requestAnimationFrame at about 100 Hz.

| Arm | 1440 × 900 fps | GPU ms median / p95 | 1050 × 720 fps | GPU ms median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Legacy | 62.7 | 7.0 / 8.7 | 69.0 | 6.9 / 8.7 |
| Revision 2, 20 Hz | 66.6 | 7.0 / 8.4 | 68.2 | 6.9 / 8.4 |
| Revision 2, 40 Hz | 64.8 | 7.0 / 8.1 | 69.1 | 6.9 / 8.3 |

Physics, during the held ticks. Rates are per wall second of the held
sequences, end to end, with the engine-only rate in brackets. Bridge-step ms
are median / p95, split into the engine (`simulationStep`), Python view,
display fields and encoding (dispatch minus engine, plus serialize and write),
and transport (main-process handler minus Python time).

| Arm, size | Substeps / s | World ticks / s | Simulated s / wall s | Engine ms | View + encode ms | Transport ms | Whole bridge ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Legacy, 1440 × 900 | 1.06 [11.6] | — | 0.08 [0.90] | 110 / 129 | 397 / 490 | 36 / 46 | 550 / 631 |
| R2 20 Hz, 1440 × 900 | 1.15 [12.8] | 1.79 [20.0] | 0.09 [1.00] | 96 / 143 | 379 / 401 | 32 / 37 | 508 / 536 |
| R2 40 Hz, 1440 × 900 | 1.16 [12.3] | 3.58 [37.9] | 0.09 [0.95] | 105 / 117 | 373 / 393 | 32 / 37 | 510 / 534 |
| Legacy, 1050 × 720 | 1.19 [12.6] | — | 0.09 [0.98] | 96 / 132 | 357 / 376 | 32 / 35 | 488 / 511 |
| R2 20 Hz, 1050 × 720 | 1.18 [13.2] | 1.83 [20.4] | 0.09 [1.02] | 94 / 138 | 366 / 384 | 32 / 36 | 498 / 513 |
| R2 40 Hz, 1050 × 720 | 1.17 [11.7] | 3.64 [36.3] | 0.09 [0.91] | 103 / 156 | 362 / 391 | 35 / 36 | 501 / 530 |

Substeps are `SurgicalEngine._substep` calls. Free-flight motion substeps of
revision 2 are not counted. A held 0.1 s tick is one substep. In the engine,
40 Hz gives 4 world ticks per 0.1 s tick, whatever the time spent. The
committed long moves differ much more. The CUSA re-entry down the line
(2.94 s) took 3.19 s of engine time under the legacy law, against 0.69 s at
20 Hz and 1.04 s at 40 Hz. The CUSA withdrawal took 3.30 s, against 0.35 s
at 20 Hz and 0.51 s at 40 Hz (all at 1440 × 900). Click-to-visible for moves was 4.25 / 4.32 s (legacy) against 1.41 /
1.97 s (40 Hz). For withdrawal it was 4.37 / 4.39 s against 1.39 / 1.41 s.

Input-to-visible (ms, median / p95). No accepted state was dropped or
skipped: every accepted held state reached a GPU fence (21–24 per arm).

| Arm, size | Trusted inputs (clicks and hold starts) | Held ticks | Response to fence | Held CUSA advance tick | Held suction tick |
| --- | ---: | ---: | ---: | ---: | ---: |
| Legacy, 1440 × 900 | 1,530 / 4,391 | 1,077 / 1,279 | 557 / 723 | 1,039 / 1,208 | 1,076 / 1,279 |
| R2 20 Hz, 1440 × 900 | 1,219 / 1,760 | 1,020 / 1,079 | 515 / 664 | 1,019 / 1,020 | 1,070 / 1,180 |
| R2 40 Hz, 1440 × 900 | 1,331 / 1,970 | 1,010 / 1,089 | 505 / 683 | 1,010 / 1,079 | 1,059 / 1,159 |
| Legacy, 1050 × 720 | 1,429 / 4,301 | 989 / 1,021 | 505 / 631 | 991 / 1,021 | 989 / 1,118 |
| R2 20 Hz, 1050 × 720 | 1,230 / 1,690 | 1,000 / 1,069 | 532 / 641 | 999 / 1,010 | 1,031 / 1,139 |
| R2 40 Hz, 1050 × 720 | 1,300 / 1,983 | 1,018 / 1,119 | 507 / 655 | 1,011 / 1,050 | 1,030 / 1,160 |

Gates. **Rendering at least 30 fps: met** (62.7–69.1 fps while stepping).
**Input-to-visible p95 under 100 ms: not met.** It is 10–20 times too slow.
**At least 30 physical updates per wall second: not met** end to end, at
1.1–1.2 substeps and 1.8–3.6 world ticks per second. The engine alone
reaches 37.9 world ticks per engine second at 40 Hz, so the stepping itself
is not the limit. A held tick waits for its accepted frame before the next is
sent. Each 0.1 s tick then costs about 1.0 s:

- Python view, display fields and encoding: about 375 ms. This includes
  `engine.view` at 216 ms, with 76 ms for the `observations` deep copy alone,
  JSON serialization at 64 ms and the pipe write at 37 ms.
- Renderer from response to fence: about 510 ms, mostly admission and
  source-surface rebuild. CPU frame submission is 1.5 ms and GPU time is 7 ms.
- Engine: about 100 ms, including two state digests at 51 ms.
- Transport: about 34 ms (Electron parse, asset exposure and forwarding).

Each reply is 5.7 MB. Only 16 of its 56 view fields change per held step.
Bridge-only probe (`delta-probe.log`): a field-level delta would be 0.21 MB
and encode in 2.4 ms instead of 64.7 ms. It would also save most of the
37 ms write and 31 ms Electron parse/forward. The view could skip building
the 40 unchanged fields: `observations` at 2.5 MB, `operativeExposureV1` at
1.7 MB, `vesselLumenV1` at 0.46 MB and `moved` at 0.42 MB. The field-level
delta that followed is described below; no binary protocol was needed.

Bridge changes measured headless on the same state, revision 2 at 40 Hz,
median per held step (`ab-*.log`). Deferring the per-step snapshot and
archive freeze to the next reader cut 596–669 ms to 397–422 ms. The same
31-action sequence fell from 24.55 to 17.59 s. Checking the backend files once
per bridge action instead of per native call was 17.59 s against 18.74 s with
`RESECTIONLAB_REFERENCE_PATHS=native-file-check`. That difference is within
run-to-run noise on held steps.

Stills. Each arm and size wrote before, after-suction and after-sequence
stills (`source/<arm>-<size>/*.png`). The revision-2 and legacy stills are
pixel-identical at both sizes. At the default microscope camera, the
reflected dural flap hides the cavity, so the liquid step is not visible in
these stills. They confirm the same field and camera, not the pool. The
episodes differ in state: each arm reached its own final state id and 0.3–0.4
simulated seconds more or fewer, because the hold limit gives different tick
counts.

Footnote, the earlier fallback: before the asset was resolved, the legacy
arm at 1440 × 900 drew the 1 mm engine-cell fallback. Its figures were
39.1 fps, GPU 16 / 21 ms, held ticks 834 / 1,164 ms, response to fence
269 / 579 ms. They are not the operative scene and are kept only under
`live/fallback/`.

Not done: a pre-change latency baseline from a `git archive` export of
`84309f3e`. That code has neither the saved-state resume nor the control. It
can reach this state only by a cold replay of 1,513 actions, more than an
hour on current code and several hours on that code. No older number is
substituted. Evidence: `testcases/outputs/engine-speed-20261130/live/`
(`run-arms.sh`, `source/summary.json`).

### Live view delta (November 30)

A live practice step now answers with only what changed
(`resectionlab.view-delta.v1`; `src/resectionlab/surgical_view_delta.py`,
`desktop/src/surgical-view-delta.ts`). The desktop sends `viewBase` with a
practice start, resume, inspect and step. Every reply to such a request carries
a `viewToken`. A step that names the token of the reply the session last sent
receives:

- the changed top-level view fields, always including `stateId`;
- `observations`, `history` and the reply's `timeline` as tails after the
  base's first `from` entries;
- `viewDelta`: the `changed`, `removed`, `ledgers` and `carried` reply fields
  (`planningAdmission`, `practiceMetrics`, `timeline`), plus `removedCells`
  (`added`, `dropped`) when `removed` changed.

The renderer rebuilds the complete response before any check or consumer reads
it. Unchanged fields stay the base's own objects, and the view gains
non-enumerable `changedFields`. Anything else gets a full reply with a new
token. That includes another token, an intervening writer or archive navigation,
a reconnect (tokens carry a random per-session nonce), another case
or episode, a subclassed or resident engine, or a ledger whose prefix is not the
base's. A client that does not send `viewBase` gets the same replies as before.
Saved packages are unchanged.

Loading the same case's operative source surfaces preserves the live view token.
The asset reader reads the case and writes display transfers. The bridge still
flushes pending snapshots and clears its cached action identity on that request.
On the first grip after a source load, reusing the displayed base reduced the
response from 7.98 MB to 92 KB. Across two quiet pairs at 1440 × 900, median
view preparation fell from 286 to 35 ms and G-down to the first visible held
frame from 901 to 388 ms. At 1050 × 720 the corresponding times fell from
285 to 36 ms and from 950 to 375 ms. All eight runs reproduced the same seven
accepted states and acknowledged the terminal neutral state. One compact
reference frame coalesced while the tool was stationary. Two initial wide runs
overlapped unrelated tests and are excluded from the quiet timings. Release
timing showed no improvement in this comparison.
`RESECTIONLAB_REFERENCE_PATHS=source-read-view-base` restores the full reply.
The native receipts are in the three `first-grip-source-view-base-*` directories
under `qc/engine-continuation-20261203/` on the owner drive.

The bridge does not build what it will not send. It compares each top-level
state key of the new state with the base engine's (identity first, then value:
0.2–0.4 ms). It then omits from `SurgicalEngine.view` every field whose audited
state keys did not change, when the scene, guards and scenario declarations are
the same objects. These are the direct state copies, `scene`, `catalog`,
`protection`, `brainShiftV1`, `moved`, `deformation` and
`originalTargetResidualMm3`. Other fields are built and compared with the
client's value; only unequal ones are sent. The step forks the cached engine
(1.8 ms, against 42 ms for `clone()`). It passes `step()` the previous step's
own state id under the bridge's sole-writer flag, and reuses the step's metrics
for the view. `step()` now runs inside `native_backend.action_scope` for every
caller. Exactness checks:

- a 40-step generated-case test with removal, bleeding, mapping, a refusal and
  injury (`tests/test_surgical_view_delta.py`);
- every step of the 27-step late-state probe (`delta/probe-verify.log`): the
  rebuilt view equals, field for field, the view built without deltas;
- frozen workloads A, B and D: every recorded state id is unchanged.

Headless, late state, revision 2 at 40 Hz, median of 18 held steps
(`delta/time-1.log` before, `delta/probe-delta-3.log` after): bridge dispatch
fell from 399 to 159 ms. The engine step fell from 119 to 91 ms (one digest
instead of two). The reply fell from 5.71 to 0.18 MB, and encoding from 64 to
2.3 ms.

Hidden harness after the change (`delta/live/`, `run-arms.sh`,
`summary.json`), same protocol as above. Every held tick was a delta reply
(32 of 32 per arm). Values are median / p95 ms. The "before" rows are the table
above, taken before both this change and the viewer's incremental admission
(`76d83641`). Its transport column did not include the main-to-renderer IPC.

| Arm, size | Engine | View + encode | Transport | Main → renderer | Merge | Reply MB | Beyond engine | Held tick input-to-visible |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Legacy, 1440 × 900, before | 110 / 129 | 397 / 490 | 36 / 46 | — | — | 5.7 | — | 1,077 / 1,279 |
| Legacy, 1440 × 900 | 72 / 130 | 71 / 107 | 4.1 / 5.3 | 14.6 / 25.3 | < 0.1 | 0.60 | 90 / 127 | 203 / 244 |
| R2 40 Hz, 1440 × 900, before | 105 / 117 | 373 / 393 | 32 / 37 | — | — | 5.7 | — | 1,010 / 1,089 |
| R2 40 Hz, 1440 × 900 | 76 / 97 | 59 / 100 | 2.1 / 2.8 | 5.7 / 14.5 | < 0.1 | 0.14 | 67 / 109 | 184 / 224 |
| Legacy, 1050 × 720, before | 96 / 132 | 357 / 376 | 32 / 35 | — | — | 5.7 | — | 989 / 1,021 |
| Legacy, 1050 × 720 | 72 / 130 | 70 / 108 | 4.0 / 5.4 | 14.6 / 25.3 | < 0.1 | 0.60 | 90 / 126 | 203 / 234 |
| R2 40 Hz, 1050 × 720, before | 103 / 156 | 362 / 391 | 35 / 36 | — | — | 5.7 | — | 1,018 / 1,119 |
| R2 40 Hz, 1050 × 720 | 80 / 87 | 60 / 104 | 2.2 / 2.8 | 5.9 / 15.2 | < 0.1 | 0.14 | 69 / 112 | 184 / 223 |

Response to fence is now 39–52 ms (median). The held sequences ran
0.32–0.34 simulated seconds per wall second end to end, against 0.08–0.09
before. The engine alone ran 1.24–1.25. That is 4.0–4.2 substeps per wall
second, and 13.4 world ticks per wall second at 40 Hz. Trusted clicks and hold
starts were 409 / 1,100 ms (revision 2) and 916–926 / 3,423–3,511 ms (legacy).
Rendering while stepping was 52–53 fps for revision 2 and 65–69 fps for legacy.

Gates:

- **Reply under 0.3 MB:** met for revision 2. Not met for legacy:
  `vesselLumenV1` (0.49 MB) changes on every legacy held step, so it is sent
  whole.
- **View, encode, transport and merge under 40 ms median and 60 ms p95 beyond
  the engine step:** not met (67–90 / 109–127 ms).
- **Held-tick input-to-visible under 100 ms p95:** not met (223–244 ms).

The remaining Python time is the fields that are rebuilt every step and then
compared. On the late state these are `displayFieldPoolsV1` (14 ms),
`vesselLumenV1` (13 ms; it reads `vascularGraphV1`, which changes on every held
step), the physics descriptor (9 ms) and the `operativeExposureV1` summary
(7 ms). The display fields take another 6 ms. Skipping those would need audited
dependencies inside the lumen, pool and exposure modules. Each held tick still
waits for its accepted frame before the next request.
