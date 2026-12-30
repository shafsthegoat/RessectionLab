# Rehearsal performance · Steady pools and dry wounds (F7, December 21)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Steady pools and dry wounds (F7, December 21)

**What a surgeon would notice.** A vessel that bleeds into a cavity fills it and then spills what keeps bleeding in. From that moment nothing in the pool changes, and the physics used to spend 7 ms of the 25 ms tick re-solving it, 13 to 18 ms in the live session. Now it costs 0.5 ms while nothing touches it, and the field stays responsive however long the pool stands. What they see: a still surface instead of the 0.1 to 0.4 mm flicker at the point where the blood enters. Anything that touches the pool (a tool entering it, suction, irrigation, a cut, the tissue wall moving, a change in the wound's supply) ends the standing pool on that tick and the liquid moves on from where it was, with no jump (largest head change on the first awake tick at most 0.0001 mm for a tool moving and for a changed supply). A wound that bleeds nothing (tamponaded, exhausted, cut off) no longer keeps the field awake at all.

**Receipts and conditions.**
- **Builds.** HEAD `6fb7ad0c` (the unchanged build) and the F7 build, each a private export with its own `_physics_cpp`; the four auxiliary extensions were the working tree's, byte-identical to the I1 pin's. Replays are unpaced, four workers unless stated, `f7/tools/replay.py` (the `native_tick_trace.replay_once` loop).
- **Exactness reference.** The RECORDED digests. Between `9406144f` (attach v4) and `a0ea3c37` HEAD did not reproduce them (bisect on `35cf2665`: `b1d75607` to `71c96d33` reproduce `f6969987…`, `9406144f` gives `fa0fa884…`; only `family:attach` differed, from tick 88: a new archived u32 `supportRevision` = 2, written because a baseline without an attach section restored into a family that took the new-world defaults); my first checks were therefore against HEAD's own replay. With the fix, on HEAD `b8987317` plus F7, `scripts/native_tick_trace.py REC --replay --workers 4` ends with exit 0 and every family equal on d5eb65d8 (`5e432823…`), b818db51 (`6fb55de2…`), cafb93a8 (`15188e40…`) and 830c7a06 (`96225e06…`): revision 0 is exact for old recordings (`ec0b8614`, the revision-0 path of `c8872200` and the restore changes of `3715af0d`).
- **Recorded pool.** `final.bin` of `d5eb65d8` (b1d75607 recording): wound 1 at 77.15 mm³/s, 1,722 mm³ held, 2,118 wet cells, 2,862 nodes, two substeps a tick, restored and ticked with no input, load 3.4 to 6.6 (indicative).

**Item 1: why 185 iterations on an unchanged field (the field is not unchanged).**
- Every tick 500 to 600 cells change, by up to 100 to 200 quanta (0.16 to 0.3 % of a 64,000-quanta cell); 4,000 quanta move against 123,466 bled; held wobbles −94 to +37 quanta; the cells drift 1,145 quanta (1.8 % of one cell) in 300 ticks and are still settling. This is integer truncation of about 4,600 face fluxes (5.1 million quanta moved a tick: 41 times the throughput, the flow along a 41-face path).
- The wound deposits 61.7 k quanta (0.96 of its cell's capacity) into one cell each substep, so the system is a two-substep cycle: that cell holds 47,987 quanta, then 64,000 (full), and its head jumps 0.09 to 0.44 mm; 830 to 920 of 4,600 active faces change conductance each substep (up to 0.78 relative; 83 to 140 upwind flips on near-level faces). Two substeps follow from the stream's own speed (0.025 s × 77 mm/s over one 1 mm cell, CFL 1), not from the cycle.
- The CG starts from the level of each cell and from the stored head only for the 1,341 saturated cells: initial residual 3,702.7 mm³/s against a tolerance of 1.25e-4. From the previous substep's head for every node: 108 to 258 mm³/s, and 10 to 14 iterations for the final system. But a substep is three solves, not one: 127 cells that would fill past their capacity are switched to conduits (27 iterations), the system changes, 54 more switch (32 iterations), a third pass finds none (33 iterations). Passes two and three do start from the previous pass's solution (residuals 232 and 89 mm³/s). Starting every node warm alone changes nothing (185.1 → 185.3 iterations a tick).
- Cost of the 7.4 ms: CG 3.7, graph build 1.15, deformation 0.88, assembly 0.7, publication 0.36, fall routing 0.34, limiter 0.32, sources 0.13.

**Declared revisions (scene numbers; 0 on every earlier scene and archive; new scenes declare the solve revision only, the steady revision is opt-in; fluid archive version 4 only for a world that declares one; reference paths `fluid-cold-start` and `fluid-no-hold` select the present law; `RESECTIONLAB_FLUID_REVISIONS="solve=1,steady=1"` declares them for every world of a process).**

| | Present law | `fluidSolveRevision` 1 | `fluidSteadyRevision` 1 (and 1) |
| --- | ---: | ---: | ---: |
| CG iterations a tick, recorded pool | 185.1 | 24.4 | 0 while carried |
| Fluid ms a tick, same 200 ticks (load 4.0 to 5.4) | 7.02 | 3.87 | 0.46 to 0.51 carried |
| Largest cell difference from the present law | | 227 quanta (0.35 % of a cell) | not compared cell by cell: the pool is carried |
| Largest head difference | | 0.0036 mm | |

- **Solve revision.** The cells a substep switches to conduits are switched from the start of the next, and kept only if the solved head of the cell reaches its ceiling (else the canonical sequence from the unswitched system runs); the first pass starts from the better of the level and the previous heads. The same systems are solved to the same residual tolerance (0.1 quantum per node and substep). On the spilling pool of the small test world: 2,080 → 520 iterations over 520 ticks, worst cell difference 10 quanta.
- **Steady revision (opt-in; not declared by new scenes).** The first version (`c8872200`) compared each tick with the one before and summed the whole field; its review found two blocking defects (a slow trickle into a wide cavity, or a pool filling while another drains, moves under every per-tick limit and was frozen for as long as the hold lasted; the species were ignored and everything that bled in was booked as spilled blood). It is now an ENTRY WINDOW: 40 consecutive ticks (1 s) in which no tool, body or cut changed, no hand drove suction or irrigation and each wound kept its cells, outlet cell and flow (0.1 % from tick to tick), then the liquid at the end of the window is compared with the liquid at its START: every cell, in every species, moved by at most 500 quanta (the recorded pool drifts about 150 in 40 ticks), and every connected pool gained or lost at most the larger of 2,000 quanta and a thousandth of what bled in during the window. A failed window is followed by another that starts where it ended. A hold lasts at most 800 ticks (20 s) and is re-entered through a window (a duty of 40 awake ticks in 840), which bounds what the entry test cannot see to 20 s of its allowance (0.02 % of the inflow). While carried no transport runs, the wounds bleed as before and what bleeds in is booked as spilled in the same substep, so the integer ledger stays exact (residual 0 at every tick) and the held volume constant; with every species steady, what enters is what leaves per species, so the spill ledger's species lines are right (tested against the present law). While carried the tissue wall may move into a wet cell by up to 1/128 of a cell's volume (0.78 %) before the pool wakes. The hold flag, the quiet count, the ticks held and the window's starting liquid are archived (fluid version 5; a version 4 archive restores with the hold it carried, counting its 800 ticks from the restore: checked with an archive made by `c8872200`, two restores tick to the same digest). A world restored from an archive takes the archive's declaration, never the environment hook's; the carried conduit switches are cleared on every restore.
- **Wake events tested** (the tick each happens): a changed supply, a second cut, liquid added, suction switched on, a tool moving in the pool. Largest cell change on the first awake tick: 0 for supply and addition, 4,000 quanta for the tool, 64,000 for the cut (the new space) and for the mouth drawing.. Freeze tests of the review's scenarios (all on the final build, steady revision on): a 0.7 mm³/s trickle into a 672 mm³ cavity beside a steady stream is never carried (0 of 2,400 ticks) and the cavity holds exactly what its wound bled (equal to the quantum, and to the present law within 0.1 %); an irrigant pool with a vessel bleeding into it follows the present law's blood share (0.1 %) and spill ledger by species within 0.1 % of what bled in (in this model the blood runs through the irrigant and the share stays at 0.1 %: the hold is carried for 2,339 of 2,500 ticks and nothing differs); a bipolar seal of the feeding wound ends the hold and the bleeding; a tamponaded wound bleeds again once suction lowers the liquid over it; a restore 20 ticks before the hold and one inside it continue to the same digest. NOT freeze-tested: one pool filling while another drains (covered by the per-pool sums, not by a scenario: a pool of the test world cannot be made to drain slowly), the soft wall moving, a rigid body or free piece entering the pool

**Item 3: a wound that flows nothing sleeps (exact).** `ec0b8614`. Only a wound whose flow is above zero keeps an otherwise resting field awake; a zero step of the bleeding pass writes each wound's pressures and flow every tick, so the report is the one an awake tick would write. The strict expected failure of the tamponade test passes and its marker is removed. A test compares whole-world archives with the old rule (reference path `fluid-wounds-awake`) every 8 ticks and at the end. b818db51, cafb93a8, d5eb65d8 and 830c7a06 end on the same digest as HEAD's build (`e2beb005…`, `c5c5ba62…`, `8bf406f9…`, `d3b85cc4…`).

**Digests and determinism.** The F7 build on the present law ends where HEAD's build ends: d5eb65d8 `8bf406f9…` at six workers with a restore at tick 5,000, b818db51 `e2beb005…`. Default solve revision (`fluidSolveRevision` 1, the carried pool off) on the same recordings: d5eb65d8 ends on `91e302a9…` at 1, 2, 4 and 6 workers and with a restore at tick 5,000; b818db51 on `465326e6…`, cafb93a8 on `2663748a…` and 830c7a06 on `74534701…` at 1 worker and at 6 with a restore. With both revisions (the carried pool opt-in) d5eb65d8 ends on `54f30ebb…` at 1, 4 and 6 workers with a restore. Revision 0 on the recorded digests: see the first bullet above. Fluid, thermal and stream tests on the final build (HEAD `1e29a1c6` plus the restore fix): 76 passed, 1 expected failure (the unbuilt graph reuse, F6 e2); the fluid tests with both revisions declared for every world: 71 passed, 1 expected failure. E1 to E4 (`scripts/physics_reference.py --fast --cases E1,E2,E3,E4a,E4b`) are unchanged on both laws: E1 residual 0 %, E2 0.189 %, E3 0 %, E4a 8.9 %, E4b NOT GATEABLE. The native tick gate on a native episode of the declared scene: PASS, 242 ticks, 0 Python calls on the tick thread.

**The fluid column of `d5eb65d8`, before and after.** HEAD does not replay this session as it was recorded (above), so its replay grows a larger pool (3,692 wet cells at the end, against 2,117) that does not stand still for long; ms are the fluid family's, four workers, load 5.4 to 5.7 before and 2.7 to 4.4 after (indicative; the new law on the old revision measures the same as before at load 4.1).

| revisions | fluid ms mean / p95, before | after | CG iterations a tick, before | after | ticks carried (first entry test) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 801–1200 | 0.56 / 1.23 | 0.51 / 1.10 | 27 | 12 | 0 % |
| 1601–2000 | 1.89 / 2.30 | 1.73 / 2.15 | 52 | 22 | 0 % |
| 3601–4000 | 12.93 / 13.67 | 8.22 / 12.59 | 369 | 160 | 0 % |
| 5601–6000 | 17.08 / 18.53 | 9.43 / 15.89 | 415 | 153 | 0 % |
| 7201–8794 | 21.24 / 22.72 | 11.13 / 20.25 | 450 | 178 | 18 % (42 % of 7201–7700, 0 % after 8200: the pool is still growing) |

Whole tick p50 / p95 / p99: 23.1 / 44.6 / 61.0 ms before, 14.7 / 40.1 / 63.7 after. On the recorded pool (above) the carried tick costs 0.46 to 0.51 ms against 7.02. The 10-minute held run (24,000 ticks) was queued behind other jobs and is NOT MEASURED here: the ledger residual over the tests' 1,300 carried ticks is 0 at every tick.

**Item 4: what the idle fluid tick does.** With nothing moving the family still runs, before any transport: the vessel-cut scan (0.06 ms), the Arrhenius dose of every warm cell (0.65 to 0.69 ms with 12 to 18 thousand warm cells: one `exp` per cell per tick, physics, not redundant; a declared threshold would cut it), the wound pre-evaluation (0.10 to 0.13 ms; needed so a sleeping wound reports exactly what it reported when awake), the tool and tissue checks (0.08 to 0.42 ms; the tissue pass rebuilds the contact faces of every wet cell whenever the liquid changed, and compares the soft field byte for byte when it did not), wound positions (0.04) and the dose rows' publication (0.26 to 0.5 ms). On the b818db51 snapshots at ticks 9,000 and 11,000 the family costs 1.3 and 1.6 ms with no input, 0.5 at 7,000; in b818db51's replay a wound at zero flow now skips its transport but the head is the same, so the family costs 0.2 to 0.6 ms a tick before and after. Not done: caching the transport graph (1.15 ms) and assembly (0.7 ms) between awake ticks with an unchanged wet set. The wet set of the recorded pool flickers by 4 cells and 19 nodes a tick, so it would rarely hit; the carried pool removes the whole tick instead.

**Item 5: what is published (`woundsV1`, `fluid`, `coagulationV1`, `temperatureV1`).** State and digests are untouched. `woundsV1` is written when its content changed (419 of 1,200 ticks while the test pool fills, none for an idle wound). `fluid` rows were already changed rows only; a carried pool changes none. `coagulationV1` rows are written again when the dose moved by a thousandth since the row was last written, or crossed the threshold 1. `temperatureV1` is published as changed rows (keyed upserts and deletions, a full field on the first tick and after a restore) by `Thermal::publish_changes`: a row is written again when its temperature moved by 0.05 K, its dose by 1/64 (floor 0.05 K s) or its seconds at or above 47 °C by 0.5 s since it was last written; a cell that cooled out of the field is deleted. The reader's copy lags the state by less than a quantum, checked at every tick of a heating and cooling run (worst lag 1.00 quanta of 0.05 K, 1.00 of the dose quantum, 0.05 of 0.5 s). In the cooling tail (ticks 700 to 900 of a 5 W bipolar, 2,304 warm cells) 18.6 % of the rows were written against all of them. The stream contract's consequence is in [episode-stream-contract.md](../episode-stream-contract.md#native-wet-field-fields-p5a); the receiving side already merges keyed upserts and drops deleted keys, and re-installs the heat only when the field object changed (`operativeSourceScene`), so a tick that writes nothing installs nothing. `sourcePialBoundaryV1` and `deformation` belong to other families and were not touched: in the idle hold windows of the quiet session every tick publishes both because the soft family is awake (I1 above).

**What still costs time.** The pool while it is still filling (11 ms of the d5eb65d8 replay at the end, mostly the transport graph, assembly and deformation of 2,000 to 3,000 wet cells and 160 CG iterations), the Arrhenius pass over the warm field, and the tissue wall pass. Declared choices are in the record above; nothing was capped or loosened beyond the stated tolerance.

**Closeout (December 21).** A restore inside the carried pool's entry window restarted the quiet count: the restored first tick looked like a changed grid, because the grid revision was remembered only for a world that was already held. `test_arterial_overflow_matches_reference_through_restore` found it when run with both revisions declared for every world (70 passed, 1 failed); a world that declares the steady revision now keeps the grid revision across a restore (revision 0 keeps its old rule, bit for bit), and a per-tick restore test inside the window guards it. After it: fluid, thermal and stream tests 76 passed and 1 expected failure; with both revisions declared 71 passed and 1 expected failure; `--replay` on d5eb65d8, b818db51, cafb93a8 and 830c7a06 exits 0 with every family equal to the recorded digests; both revisions on d5eb65d8 end on `54f30ebb…` at 1, 4 and 6 workers with a restore; the tick gate PASS.

NOT DONE, with the next step of each: (1) the 10-minute held-pool mass residual (gate 0.1 %): run `f7/tools/ten.py` (restore `final.bin` of d5eb65d8, 24,000 ticks on the present law and on both revisions, ledger residual every tick, held volume against the present law) as one lock job; by the entry window's bounds the unseen drift of a hold is at most 20 s of its allowance (about 0.02 % of the inflow); (2) exact caching of the transport graph (1.15 ms) and assembly (0.7 ms) between awake ticks: key `begin_system`'s tables by the grid revision, the wet set and the solid and deformation epochs; the wet set of the recorded pool flickers by about 4 cells a tick, so it would rarely hit, and the carried pool removes the whole tick instead; (3) the hidden 240 s mixed session with the bleeding step, and a look at the held surface in the app.

The carried pool therefore stays opt-in. Before it could be a default it lacks (1), (3), a decision on its tolerances (500 quanta per cell and species per window, 2,000 quanta or a thousandth of the inflow per pool, 800 ticks per hold, 1/128 of a cell for the wall) from a live session, and its freeze tests (trickle beside a stream, irrigant pool, bipolar seal, tamponade restart, rigid body, fill while draining, soft wall, restore) run on the app's own scene rather than a test cavity.

The cost that remains in a loaded cut with liquid in the field (6 ms a tick in the 1050 session at 440 s) is, from the code and not from a measurement, the family running its full awake path every tick: a cut moves the grid revision and displaces liquid every tick, so `solids` and `deformation` rebuild the contact faces of every wet cell, `begin_system` rebuilds the transport graph over the wet set and its neighbours, `settle_excess` walks each displaced cell's neighbourhood, and the fall routing and the pressure solve run on cells whose capacity just changed. None of it can be skipped or reused while the container changes under the liquid, so it scales with the wet set (2,000 to 3,000 cells here) and with the cells the cut opens.

### Suction in a large pool and solids in a dry field (F1, December 27)

The December 27 Windows comparison measured two changes to the fluid stage.

- **Cells by position.** The transport looked each cell up in maps on every substep. It now keeps the tick's cells in an array over the
  tracked box, keeps each cell's total, and recomputes a cell's fill and mixture only after its liquid changed. Reference path
  `fluid-map-cells`. The integrated solver uses the existing sparse index for boxes over 4,194,304 cells and on
  this reference path. `fluid-node-lookups` selects the original node map and head search.
- **Solids drawn when read.** Every moved tool and free body was drawn into the grid on every tick. With no liquid in the field only
  its pose is kept, and it is drawn when open space is next read. Reference path `fluid-eager-solids`.

The same commands on the build before and after, twice each, one job at a time on the Windows PC. The figures are the fluid stage in ms,
p50 / p95, as the range of the two runs. The pool is the declared vessel fixture (90 mmHg, a 2.5 mm Frazier sucker).

| Phase | Ticks per run | Wet cells, min / median / max | Before | After |
| --- | --- | --- | --- | --- |
| Suction, pool bled for 14 s first | 120 | 1,139 / 1,613 / 2,863 | 16.7 / 25.8–27.2 | 14.6–15.1 / 23.3–23.7 |
| Suction, pool bled for 3 s first | 120 | 1,137 / 1,138 / 1,714 | 12.0–12.6 / 14.6–16.6 | 9.4–9.7 / 12.9–14.4 |
| Free piece of 319 boxes moving, no liquid | 60 | 0 | 35.7–36.6 / 43.4–48.2 | 0.01–0.02 / 0.02 |
| The same piece with a pool far below it | 60 | not recorded | 55.7–56.4 / 70.4–70.7 | 51.8–52.1 / 65.1–88.7 |

- **Dry field.** Suction was about 10 to 20 % cheaper. It still takes about 16 substeps a tick over the whole pool, and most of
  the rest is the pressure solve and its assembly.
- **The whole tick in the larger pool** is 26.0 to 26.3 ms at p95 on this PC, against 28.3 to 29.7 before. The gate of 25 ms is for the
  Mac, where this is **NOT MEASURED**.
- **Once any liquid is in the field a moving free piece is still drawn on every tick:** 36 ms for this one, unchanged.

**States.** The Windows build matched every tick digest in 80 tests and 51,548 ticks against the earlier build and both reference paths.
`test_a_dry_field_draws_solids_late_and_reaches_the_reference_states` and
`test_flat_cells_match_the_map_lookups_through_bleeding_and_suction` check these paths. The Windows comparison covered the
fluid tests only. The [integration checks](../current-status/01-sandbox.md#integration-checks) cover the combined build.

### Default renderer on recorded units (R1, December 21)

**What a surgeon would see.** On the units the engine sent during the first five minutes of a mixed session, the default renderer drew 45 to 46 completed frames a second while the tissue kept moving on every tick and liquid stood in the cavity. Every active ten-second stretch stayed at 30 frames or more, except one. In that stretch the engine itself stalled to 17–22 ticks a second and sent only about 19 units a second. The renderer drew 27–31 frames a second from them. The slow figures in A14's quiet sessions belonged to the opt-in direct path, not to the default.

**Method.** [replay-unit-stream.cjs](../../desktop/electron/replay-unit-stream.cjs) recorded the first episode of a hidden mixed 1440 × 900 session on the default renderer, seed 20261203, on a private export of `9406144f` (native `5b849714…`, load 4.26 at launch, swap 0). That session was cut at about nine minutes and gave no gate result. The recording runs to 312 s: 10,913 units, 2.48 GB kept to 301 s. A replay opens the same prepared start in a fresh hidden app with no engine episode. It answers the renderer's own episode request from the file and sends each unit no earlier than its recorded time, within the recorded one-unit credit window. The same units therefore reach every renderer, at the same pace, with the same credits. Frames are completed GPU fences. Windows start at the engine's `started`, because its eight-second preparation sends nothing. Each arm is one hidden launch, launched below a one-minute load of 4, swap 0 throughout. Loads below are start → end. The machine was shared and loads rose to 5–7 during runs, so every row is indicative.

**Three renderers on the same units** (240–300 s, the fluid phase after a hold-cut, displacement on every unit, 2,050 units, no wall rebuild; instrumented with a 1 ms CPU profile and 512 KiB heap sampling on every arm):

| Arm | Load | fps mean / worst 10 s | Page busy ms/s | Pose solve on the page ms/s | Pose worker ms/s | Viewer install ms/s | Frame CPU ms/s | Page allocation MiB/min | Late units / credit wait |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| HEAD default (worker-first) | 5.0 → 6.1 | 40.8 / 26.9 | 618 | 0 | 246 | 226 | 104 | 3,036 | 35 / 6.0 s |
| `06170332` renderer | 3.2 → 2.6 | 34.1 / 28.7 | 604 | 0 | 503 | 210 | 84 | 3,192 | 1,373 / 41.5 s |
| Direct path (`native-first-surface`) | 3.9 → 3.6 | 34.7 / 21.1 | 949 | 353 | 0 | 222 | 99 | 4,828 | 1,908 / 54.3 s |

HEAD's default is not slower than `06170332`'s renderer on the same units. A14's shared normals and lookups halved the pose worker's compute, so it kept pace with the stream. The direct path costs about 330 ms/s more page time and 1.6–1.8 GiB/min more allocation. Its 353 ms/s is `NativeBandPose.prepare`, run on the page from `prepareNativePose` (4806357b). The direct path stays opt-in, unchanged.

**What the worker reply does.** On the default path a unit waits for its pose (`pendingCorticalState`). The reply then runs that unit's own installation (`installAcceptedSurgicalState` → `setSurgical`, 229 ms/s). It is not an extra refresh, and nothing on it is redundant as a whole. Inside it, the head sheets, the depth readout and per-unit storage were the measured costs.

**Changes, each measured uninstrumented over the whole stream at 1440 × 900:**

| Build | Load | fps mean | Worst active 10 s | Windows below 30 | Late units / credit wait |
|---|---|---:|---:|---:|---|
| HEAD default `9406144f` | 4.8 → 4.8 | 45.1 | 27.0 (stall) | 1 | 60 / 3.1 s |
| + head sheets by row index (2db524f9) | 4.3 → 5.3 | 45.3 | 28.7 (stall) | 1 | 59 / 3.8 s |
| + depth ray held per scene revision (03f46014) | 4.3 → 4.3 | 45.7 | 29.8 (stall) | 1 | 50 / 2.2 s |
| + persistent residual, texel and span storage (f29a0fc2) | 3.8 → 4.1 | 45.6 | 30.5 (stall) | 0 | 68 / 2.9 s |
| + gathered gradient block, exact `hypot3`, unboxed lists (a03832ac) | 5.3 → 4.5 | 46.4 | 31.8 (stall) | 0 | 107 / 3.3 s |
| f29a0fc2 at 1050 × 720 | 3.9 → 3.3 | 52.2 | 37.4 (stall) | 0 | 38 / 2.5 s |

The first two rows start their windows at the request, so their first window includes the engine's preparation (13.5 and 15.0 fps). It is excluded above. The frame differences between builds are within run-to-run variation. The changes are bit-for-bit tested reductions of work and storage, not a measured frame gain.
- **Head sheets.** The scalp and dura stencil reads rows through a persistent cell-to-row page index (`DeformationIndex`). It memoises tissue membership per topology and shares support bins between sheets of one tissue. `native-head-pose-maps` restores the maps.
- **Depth readout.** The same ray against the same installed scene returns the previous answer. Revision, origin, direction and clip must agree, and no source motion may be in progress. While tissue moves every unit the scene revision changes on every unit, so this stretch saw no saving (42–44 ms/s). It saves rays only while the field rests. `native-depth-ray-every-call` restores the previous behaviour.
- **Storage.** Accepted residual cells and slots persist across units with a stamp; the displacement atlas keeps a stamped list of corrected texels and reuses its dirty spans. `native-temporary-buffers` restores the per-unit allocation.

**Allocation and memory.** The instrumented 240–300 s pass on a03832ac (load 2.9 → 3.0) allocated 2,386 MiB/min, against 2,646 on f29a0fc2 (load 7.7 → 17.5) and 3,036 on HEAD. The incremental normals' lists and most of `Math.hypot`'s boxing are gone. Top sites on a03832ac, MiB/min: head-sheet `poseVertex` 196, cortical atlas `publish` 172, accepted-surface sampling 92, `Math.hypot` 56. The page was busy 581 ms/s against 618. The f29a0fc2 figures follow. The accepted residual site (195 MiB/min plus its map and pool) is gone. Remaining top sites, MiB/min:
- head-sheet `poseVertex`, 264, with `Math.hypot`, 88;
- the cortical atlas `publish`, 207;
- the pia's incremental normals, 150.

The page was busy 582 ms/s against 618. Over the whole replays, working sets after the first 60 s, MiB/min:
- renderer +1.4, −3.2 and −53.6 at 1440 (b), 1440 (d) and 1050 (d);
- GPU −1.3, −0.0 and −6.3;
- main +7.0, −14.7 and −4.9.

Live V8 heap moved between 190 and 420 MiB with collection, fitting +23 to +32 MiB/min without a monotone rise. That is not proof of bounded storage. The renderer working set swings by up to 600 MiB within minutes on every build; a03832ac's replay fitted +124.9 MiB/min. A five-minute replay cannot measure retained growth; the session row below is the memory evidence.

**Stills.** Each replay captures the field at its last unit. Two runs of identical HEAD code differ by 14.6 % of pixels (more than 8 levels) because the camera settles slightly differently. The difference maps are thin outlines of every edge, including static anatomy. HEAD against f29a0fc2 at the same unit differs by 4.3 % of pixels, mean 1.4 levels, with the same outlines. I opened the HEAD, `06170332`, f29a0fc2 (1440 and 1050) and difference images. All show the same two cavities, the same cut walls and the same stained margins, and the 06170332 still also shows the same overlay readout ("9.6 mm inside tissue · contact limit reached"). Pixel comparison here only confirms the same scene. The viewer tests compare geometry bit for bit.

**Launchers.** `i1/app.sh`, `a14/app.sh`, `a14/cusa.sh` and `a14/stills.sh` default to `native-first-surface`. R1's launcher defaults to no reference paths and prints the active paths first in each receipt.

**First hidden session of the default renderer with the stall fixed.** The session ran on a fresh export of pushed `f29a0fc2`, which contains the Bring fix `1f6d36e7` and the quiet wound `ec0b8614`. It used native `c7e3c143…` (126 gravity and rigid tests passed) and the 600 s mixed programme, seed 20261203, at 1440 × 900. Recording was off. The receipt's first line was `reference paths: none (app defaults)`. Launch load was 3.99 (five-minute 10.2), swap 0 at both ends and end load 4.46. The harness marked it quiet.

| | R1 default, `f29a0fc2` | A14 final1440, direct path, `b1d75607` |
|---|---|---|
| Programme | PASS, 587.5 s active | PASS, 588.6 s |
| Ticks/s overall / worst 10 s | 39.96 / 25.0 (harness 29.5 at 100 s, bleeding) | 36.48 / 3.7 |
| Tick p50 / p95 / p99 ms | 6.5 / 29.2 / 53.8 | – / 31.8 / – |
| Backlog | PASS, +0.47 ticks/min | FAIL, +60.69 |
| Completed fps mean / worst 10 s | 45.5 / 27.8 (harness 28.1 at 530 s, fluid, 40.3 ticks/s) | 36.6 / 6.0 |
| Tool response from input, p50 / p95 ms | 73.7 / 471.0 (420) | 71.7 / 505.4 (346) |
| First contact from the engine change | 99.5 / 406.7 (50) | 91.3 / 258.0 (24) |
| In contact from input | 163.1 / 321.6 (98) | 158.0 / 646.4 (77) |
| Lost / unexplained tool / unexplained A4 | 0 / 9 / 19 of 604 | 0 / 5 / 12 of 478 |
| Stale flag; content audit stale / unproven | 7,283 of 27,042; 0 / 6,276 | 645 of 21,857; 0 / 36 |
| Memory after 120 s, renderer / GPU / main / sidecar MiB/min | +25.0 / −7.1 / +11.1 / −50.8 (V8 used +2.5, backing +9.8) | −22.2 / +8.8 / −23.5 / −5.2 |

**What the session showed.**
- **Tool changes at 470–540 s.** The engine kept 40.0 ticks a second there (mean 16.1 ms a tick, p95 43.8; soft 11.8, contact 2.6, cutting 0.8 ms). A tool change that met something stopped and withdrew with a reason on the card, for example "The right instrument stopped against something in its way … 25 mm short … drawn back out; point at another place and press F". None was driven into tissue.
- **New engine slowdown.** At 100–110 s, in the bleeding step, ticks ran at 29.5 a second with p95 201 ms, in the soft family (two fallbacks). It was not chased here.
- **Renderer's worst window.** At 530–540 s, a wet cavity under irrigation, the engine was healthy and frames fell to 28.1. Per unit, head-sheet posing moved 18,767 vertices across 5,246 displaced scalp and dura cells (18 ms). Viewer installation took 372 ms/s, the depth ray 160 ms/s and head sheets 277 ms/s. The liquid floor was not among the costs.
- **Stale flags.** The 7,283 flags and 6,276 unproven frames belong to the worker-first path. It keeps drawing the previous unit while the next waits for its pose, and it does not emit the ready-content evidence the audit uses. The audit found no stale content. The direct path's ordered draw gives that evidence (A14) at its frame cost.
- **First contact.** p95 rose to 407 ms against 258 on the direct path. In contact it fell to 322 against 646.
- **Stills.** The programme takes one still, `mixed-drill-bore` (2:37). I opened it: two cortical openings with pink tissue exposed, no visible liquid, the tip 13.9 mm above the surface. No wet or end still exists for this run.

**Next.** Head sheets in the vertex stage, read like the cortical atlas, with CPU mirrors for rays only. Ready-content evidence on the worker-first path. The first-contact round trip. Renderer growth of +25 MiB/min after warm-up fails the memory gate. The engine's bleeding slowdown belongs to the soft owner.

The local receipts are under `testcases/outputs/sandbox-20261220/r1/` (`runs/`, `streams/head1440.rlus` with its checksum).
