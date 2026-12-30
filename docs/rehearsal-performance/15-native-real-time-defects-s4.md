# Rehearsal performance · Native real-time defects, S4 (December 14)

Part of [Rehearsal performance](../rehearsal-performance.md).

##### Native real-time defects, S4 (December 14)

The defects S3 found are fixed on the same workload; `native_tick_trace.py --replay` now compares the final archive
family by family and `--rebaseline REASON` records a new expected state with its commit beside the recorded one
(`expected.json` in the recording; the chain is 1c8909f9 at HEAD, 487b5005 after the flecks, a42d946b after the warm
start, e905a817 after rest). Pieces the start left unsupported become rigid bodies when their region activates
(the two dura flecks: bodies at tick 334, asleep by 337; seven more islands at 1,370, asleep by 1,373); the rigid
family's collision work is budgeted (a fleck jittering on a pia-clipped staircase took 88,000 conservative advances
and 1.3 s per tick); the warm start is rank-revealing (brain 26 → 12 iterations); a region rests unless something
acts, and its settle is the dynamic law's quiescent state (the brain's first step after its settle had rebounded
0.043 mm and relaxed for 20 s; resting and full solves from the same state now agree to 1.2e-11 mm on the brain);
the cutting gather is bounded per element (same digest); a runner activates and settles before its first tick.
Five replays at load 3.6–4.1 (4.7–4.0 before): tick p50/p95/max 11.6/57.1/268 → 5.7/18.5/49.8 ms, ticks over 25 ms
268 → 7, soft 8.3/17.7/78 → 2.4/9.3/37 ms (idle p95 2.7), cutting p95 32 → 1.9 ms, rigid max 2.7 ms; workers 1, 2
and 4, a reversed task order and restores at ticks 300, 740 and 1,372 give one digest. Two hidden app runs of the
same programme (indicative, load 3.8–5.2) ran at 1.00x with flat backlogs; the worst 10 s windows were 0.97x and
0.96x (first cutting window), cutting tick p95 44 and 65 ms; their recordings replay to their digests and showed a
dura flicker (two rows alternating each tick, 37 ms per tick), now taken as rest. What remains above 25 ms: the
brain's cut ticks with a topology change (4–8 contact rounds, most of them 3-iteration predictor restarts, each with
its own setup) and dura islands entering through anatomy rows.

##### The session programme on the native world (N2, December 14)

`--sandbox --session` now runs every step of the programme above (a to j and x) on the native world through the production controls
(`RESECTIONLAB_SANDBOX_WORLD=native`; the episode summary says `engine: native`, and a run that fell back to Python is void). What it took, in the
order of the programme: a hand holding with a retractor changes tool from the tray with no release and no withdrawal (the instrument stays a hold,
the card says so, choosing it again takes it back); a move or withdrawal that the hand's force cap holds in one place for 1.5 s is stopped by the
desktop and told as a refusal (without it the sequence waited for its 90 s watchdog and the tray change never finished); the irrigator's `flowMm3PerSecond`
is the native family's `irrigationMlPerMin` (1 mm³/s = 0.06 mL/min; before it an irrigation Space was an honest `NOT_YET_NATIVE`); the persistence views
(`removed`, `holds`, `fluid`, `cusaV4`, `nativeWorldV1`) read a copy of the native world made at a tick boundary, so *removal kept at A*, *hold kept*,
*liquid ledger* and *cut adds removal* are measured on the engine that ran, and a Reset is judged by the world's baseline digest (identical after
every one of the {13} Resets of this record) beside zero removal, no hold and the clock; the runner joins the outcomes and goal events of a frame a slow
reader skipped to the next frame (a goal end lost this way left a tray change waiting for 90 s and counted as an unexplained input). Defects
found on the way and fixed in the harness: the hold check read the pose before the pose that carries the hold (`poseAtLeast`), a goal that
names a closing-stroke `pose` is not a path (`holdGoalWithoutPath` compared against `pose`, and failed on the Python engine too), a control behind the sticky hand
band at 1050 × 720 (the tray's Brain retractor, the same on the Python engine) is scrolled to the first alignment at which it is clickable, and a Reset is no longer
taken between b and f (it wiped what the revisit reads back). New options: `--reset-cycles N` (the same short cut, a Reset and a footprint reading of every
process by cycle, cycle 0 a warm-up), `footprints` (macOS `footprint` of every process every 30 s in `live.json`).

Two sessions, seed 20261203, 300 s, hidden, `RESECTIONLAB_NATIVE_RECORD_DIR` set, a build matching its sources without the stale-sources switch, the machine
never quiet (the table says *indicative*): 1440 × 900 started at load 2.64 and ended at 5.51 (swap 2.65 GiB), 1050 × 720 started at 3.57 and ended at 7.22
(swap 2.1 GiB). Both programmes ran a, b, c, d, e, f, h, i, j and x and failed g (the return to A by F stopped 4.5 mm from it, the bound is 3 mm: probably
because the engine's site search keeps `siteSeparationMm` = 6 mm from the other hand's tip and the hold is taken 6 mm from A; not isolated), so the programme row is FAIL and every measurement inside its bound is
NOT MEASURED. Recordings replay to their final digests (`native_tick_trace.py --replay`, all eight episodes); the longest episode of each size replays at
whole-tick p50/p95 25.9/41.7 ms (idle 25.4/34.3: soft 13.6 ms and contact 8.6 ms of it, a retractor loaded on tissue) and 5,439 ticks at 1050 × 720 (idle 20.3/26.5).

1440 × 900:

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ · resets 2/3 · hold: brain_retractor | FAIL | FAIL |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 37.03 ticks/s, 0.93x; worst window 12.62 ticks/s, 0.32x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 216.6, p95 672, max 858; slope -69.73 ticks/min, last third − first third -243.65 | NOT MEASURED | NOT MEASURED |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 35.82 fps; worst window 23.1 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 79 matched inputs: p50 81.8, p95 568.1, max 771.4 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 189 inputs: applied 79, superseded 2, cancelled 32, refused 1, no-effect-by-law 6, unexplained 69, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 2106 of 10396 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 271.48 s: renderer 126.87 MiB/min (2178.75 → 2623.25); gpu 7.17 MiB/min (331.2 → 350.61); main 3.1 MiB/min (238.27 → 223.61); sidecar -19.02 MiB/min (685.36 → 405.22) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | leaving A 16799 sub-samples / 611 cells; back at A 16884 / 611; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | liquid 0.000 mm³ leaving A, 0.000 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | no cut after the return to A | NOT MEASURED | NOT MEASURED |
| Reset | baseline state, no removal, no holds, clock < 6 s | 2 resets | PASS | PASS |

1050 × 720:

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ · resets 2/3 · hold: brain_retractor | FAIL | FAIL |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 36.98 ticks/s, 0.92x; worst window 15.12 ticks/s, 0.38x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 253.83, p95 697, max 880; slope -90.83 ticks/min, last third − first third -335.58 | NOT MEASURED | NOT MEASURED |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 36.64 fps; worst window 15.3 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 78 matched inputs: p50 92.8, p95 483.9, max 3409.2 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 193 inputs: applied 78, superseded 2, cancelled 38, refused 1, no-effect-by-law 4, unexplained 70, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 2150 of 10733 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 274.87 s: renderer 48.4 MiB/min (1318.64 → 1427.41); gpu 1.7 MiB/min (293.11 → 305.81); main 2.02 MiB/min (167.91 → 152.75); sidecar 6.8 MiB/min (191.53 → 173.86) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | leaving A 14370 sub-samples / 618 cells; back at A 14714 / 618; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | liquid 0.000 mm³ leaving A, 0.000 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | no cut after the return to A | NOT MEASURED | NOT MEASURED |
| Reset | baseline state, no removal, no holds, clock < 6 s | 2 resets | PASS | PASS |

**Footprint.** Physical footprint (`footprint`, app plus engine) peaks over the two sessions: 1440 × 900 sidecar 1,189 MiB, renderer 2,562, GPU 1,180, main 144,
sum 4,610 MiB; 1050 × 720 sidecar 1,124, renderer 2,505, GPU 1,029, main 218, sum 4,284 MiB; the owner's bound is 8 GiB (met). Working-set peaks (the
earlier tables' measure) were 2,688 and 1,674 MiB for the renderer. **Ten warmed resets** (`--reset-cycles 10`, 1440 × 900, load 3.68 at the start): after the warm-up
reset the footprint sum was 4,139 MiB and after the tenth 4,078 MiB (−61 MiB; sidecar 711 → 691, GPU 1,123 → 1,120, main 112 → 105, renderer 2,186 → 2,155), but the
series is a sawtooth in the renderer (1,792 to 2,200 MiB, a +300 MiB step at reset 6) and from reset 1 to reset 10 it grows 373 MiB (renderer +336, sidecar +41, slope
5 MiB per reset). The 100 MiB bound is met against the warm-up and not shown against reset 1: renderer collections hide the engine's own growth, and a clean verdict
needs a forced collection between readings. Every Reset returned 600 emptied cells, zero removed sub-samples, no hold and one baseline digest. **Reset-to-visible**: median
1.08 s, but two of the ten took 5.9 s (resets 4 and 5, the world's running field itself 5.9 s later), so the 2 s bound fails at its maximum (the other eight: 0.99 to 1.11 s;
the two long ones fell in a load of 4 to 6). **Native gate in the real session** (`RESECTIONLAB_NATIVE_TICK_TRACE=1`, 220 s, four episodes of the full programme: loaded,
cutting, irrigating): Python calls on the tick thread 0, the tick thread's OS id belongs to no Python thread, `pythonEntries` 0, in every episode. The publisher thread made
about 1.1 million Python calls per long episode (I/O and encoding, never the tick). **Why the programme still fails**: g (above); the world's tick with a loaded retractor is
over its 25 ms budget (p50 about 26 ms), so the rate gate fails in every phase that has the hold, and the owed-tick backlog and stale frames follow it; 49 to 70 inputs of
about 190 are unexplained (the meter's *engine reported an effect without a matching completed frame*, mostly the tray changes' place, withdraw and move goals while the
engine was 10 to 20 s behind); the right hand's way to A is often stopped at contact by the retractor's shaft (the video `n2/runs/video/session.mp4`, the card says *Touching ·
contact limit reached*). Recordings, videos and stills are under `testcases/outputs/sandbox-20261214/n2/` (and on the owner's drive when mounted).

##### Loaded hold tick, S5 (December 14)

Workloads: the two longest N2 episodes of each size (`s5/recordings/`, copied from the owner's drive and replayed to their digests before
any change) and S4's cut session. `native_tick_trace.py --replay` now splits ticks by situation: `hold` (a placed or holding instrument) or
`none`, then what the other tools do (`still`, `free`, `indent`, `cut`, `irrigate`). Diagnosis on the longest 1440 × 900 episode (5,579 ticks,
4,395 with the retractor loaded, HEAD `6e8493d7`, load 4.2–5.1): with the hold and nothing else moving the tick took 24.3/35.4 ms p50/p95
(soft 14.0, contact 8.1); the brain solved on every hold tick and never rested (7 contact rounds, six 3-iteration predictor restarts, 40
iterations, setup 2.7 and CG 9.8 ms); the contact family regathered 29,754 candidate samples a tick for a tool that did not move (6.7 ms);
the grasp family cost 0.001 ms. Cause: the blade (six 0.54 mm capsules) sits inside tissue and gave 4,105 rows; P2a's 1,024-row budget merged
them per cell into 322 means whose membership and normals followed the field, a contact limit cycle (with persistent planes alone, an exact
two-tick cycle of 0.083 mm). Fixes, each remeasured: the merge budget 16,384 and a still tool's contact plane kept per sample within 0.01 mm
(contact version 2; `contact-p2a-rows` keeps P2a's rows): the brain relaxes in one round of 0–10 iterations; rest under acting rows that come
back unchanged (soft version 7) and, on entry, the rows of the rest field taken once (version 9): a 180 s probe of that hold rests after 122 s
at soft p95 0.01 ms and 1.75 ms per tick, 2 ms of soft while the 20 s branch relaxes; exact caches with the same bytes (scan and rows of a
still tool, the gather in fixed chunks on the soft workers, the cover's unchanged inputs, emptiness per element, marked window and labelled
elements, the attach check's word-level local flood): contact on cut ticks 6.3 → 4.5 ms, cover 3.8 → 0.86 ms, attach 2.8 → 0.05 ms; and the
cover's emptiness now ignores cells owned by a body, as the pieces are sampled (a moved flap re-declared scalp and dura every four ticks).
Two materially different attempts at the cut ticks' 3-iteration restarts (the initial active set at the step's warm start; the predictor's
first test at iteration 6) changed nothing measurable and are not kept. Medians of five against the pre-S5 build in the same period
(load 5.4–7.1): longest 1440 × 900 tick p50/p95/max 24.8/41.5/118 → 11.0/27.0/84.9 ms, ticks over 25 ms 2,662 → 324, soft 14.3/21.9 →
4.5/14.3, contact 8.3/14.2 → 5.3/10.1, brain rounds p50 7 → 1; by situation: hold and still 8.0/14.5, beside the hold free 12.8/18.4,
indenting 21.0/30.5, cutting 22.9/35.2, cutting without it 23.4/39.5 ms (236 ticks over 25 ms). Longest 1050 × 720 8.4/25.1/81.4 ms;
S4's cut session 6.4/19.8/64.7 → 6.5/16.2/54.2 ms (over 25 ms 23 → 6). Workers 1, 2 and 4, a reversed task order and restores at three ticks
give one digest on both. Re-baselines (each its own commit, `expected.json` of each recording): `d714aa86` (planes, budget, rest under rows),
`864c2a9f` (soft and fluid archive versions; the sessions declare no CSF, only those sections change), `3a2be460` (soft version 9).
Reset: the session keeps the scene and the settled baseline; ten resets through the bridge 217/234 ms median/max (rebuilt 389/443).
The brain follows its fluid (soft version 8, fluid version 2): synthetic skull, dura and brain drained at the lowest point, immersed fraction
1 → 0.161 and the brain −0.019 → −0.428 mm along gravity; through the top, no change; the real start labels no CSF and keeps its immersion.
App, full programme, hidden, `ac108bff`, indicative (load 2.6 → 4.6 and 1.5 → 8.9, swap 3.1–3.4 GiB, engine native): 1440 × 900 1.00x,
worst window 0.78x, 39.2 FPS (worst 22.4), input p95 1,057 ms, 47 unexplained of 198, resets 9.1, 0.8 and 1.0 s (the 9.1 s one with the
desktop's *renderer did not consume an episode FIELD*), no hold formed (the retractor's route to the site met stiff anatomy at the hand's
10 N cap and the desktop withdrew it, so `hold` was refused `TOOL_NOT_INSERTED`); 1050 × 720 1.00x, worst 0.69x, 29.4 FPS (worst 8.0 at
load 8.9), input p95 727 ms, resets 0.9 to 1.1 s, g failed as in N2. What remains above budget: cutting ticks (3–4 contact rounds, the
soft solve 9–14 ms with the suction tube or the CUSA's 1,000–2,000 unmerged rows) and the first seconds of a placed hold.

##### Over-budget ticks, S6 (December 15)

`scripts/native_tick_trace.py RUN --out R.json --replay --repeat 3`, four workers, default linear law.
Use S4's `s3/recordings/workload` (the two app captures in `s4/recordings` already differ in C1),
`s5/recordings/t1440-a` and A4 full1050 episode `d816655b` on the owner's drive. The
[gate table](../current-status/01-sandbox.md#sandbox) uses the median-p95 pass of each triple,
so every count and excess can be traced to the same ticks. In `s6/before/`, `classified.json`
joins the family, region, round and contact reports to a separate timer build by recording and tick.
On the 350 slow unheld cuts with a topology change and no install, V-cycles took 2,758 of 3,770 ms
of CG (probe loads 2.94, 3.98, 4.42). Later rounds already start from the preceding solution.

At A4 tick 938 the retractor advanced 0.26 mm yet the stiff sweep took 705 substeps and gathered
69,353 samples. `f8bdb89e` shares a half-millimetre candidate skin within that hand's sweep, invalidated
by endpoint travel; each chunk recomputes its exact mask in order. First burst (ticks 921–960,
over 100 substeps): stiff median 101.05 → 29.85 ms at loads 3.67 → 4.08. `34cdec73` schedules
products with at least 4,096 blocks in 64-row tasks, including coarse levels formerly serial below
600 nodes. Reduction order and convergence tests stay fixed. Select the old paths independently with
`RESECTIONLAB_REFERENCE_PATHS=contact-fresh-sweep,soft-serial-coarse-products`.

Ticks over 25 ms / summed excess ms (rounded independently). Installs take precedence, then the
trace situation; edit means a region reported topology change. Stage assigns the excess to the
largest family then its largest measured part, not a counterfactual saving. No fluid-dominant ticks.
Loads (cut, programme, app): 3.86/3.81/3.67 → 3.67/4.09/4.08 → 3.42/4.59/3.16.

| Situation | Baseline | Sweep | Products | Main stage |
| --- | ---: | ---: | ---: | --- |
| Moving without soft rows | 100/4154 | 96/1106 | 88/1020 | Stiff sweep |
| Cut, edit | 350/2153 | 344/2158 | 321/1847 | CG, cutting |
| Region install | 48/1318 | 48/1169 | 47/1019 | CG |
| Hold + cut, edit | 46/368 | 45/371 | 42/332 | CG |
| Hold + free motion | 27/260 | 17/206 | 17/172 | CG |
| Still, no hold | 5/242 | 3/39 | 3/38 | Stiff sweep, other soft |
| Hold alone | 15/148 | 12/96 | 12/73 | CG |
| Hold + indent | 8/55 | 7/21 | 6/17 | CG |
| Indent | 6/52 | 6/53 | 5/39 | CG |
| Hold + cut, no edit | 14/38 | 13/39 | 14/33 | CG, cutting |
| Cut, no edit | 6/19 | 7/22 | 4/14 | CG |
| Total | 625/8807 | 598/5278 | 559/4603 | Stiff sweep → CG |

Over-budget counts by recording: 39/348/238 → 38/327/233 → 32/314/213. All 27 digests match.
Summed component iterations / region rounds remain 27,260/1,699, 140,053/7,929 and 171,520/5,999.
On the same 772 unheld edited cuts without installation, total CG time was 6,495 → 6,473 → 6,044 ms.
The remaining costs include repeated clearance probes within each sweep and V-cycles on changing
pressure sets. Replay excludes desktop contention; the live rate and tick gates remain FAIL.

See the [December 20 qualification report](../../artifacts/native-sandbox-20261220/RESULT.md)
for the combined build, paired sessions, host pressure and regression results.

##### Native replay budget (December 20)

Use the six [S9 recordings](16-over-budget-ticks-s11.md#over-budget-ticks-s9-december-15) under
`testcases/outputs/sandbox-20261214/lead/clean2/recordings/full*` on a local
M2 Pro with 16 GiB. The [A–E case definitions](../../manifests/physics-reference-cases-v1.json)
and solver 1 remain fixed. Keep the recorded expectations and use one
speed pass per file. Run expensive commands serially through
`scripts/dev_job.py run --kind replay --wait --name NAME -- COMMAND`.

```sh
.venv/bin/python scripts/native_tick_trace.py RECORDING --replay --workers 4 --out REPORT.json
.venv/bin/python scripts/native_replay_budget.py REPORT.json OTHER.json.gz > budget.json
.venv/bin/python -m pytest tests/test_native_replay_budget.py -q
```

The [analyzer](../../scripts/native_replay_budget.py) requires the original
digest and all sections, a common build, worker count and task order.
Keep permutation, restore, repeats and penetration audits in separate runs.
The replay receipt records the clock and solver revision on new runs.
For older receipts verify the assumed 40 Hz and revision 1 separately.
Unpaced throughput divides tick count by summed native tick time including
publication. Applying commands, draining publication, inspecting the state
and writing the report are outside that clock.

Release tick *i* at 25*i* ms from zero, starting it only after its predecessor
has completed. `modeledWorstRolling10sTicksPerSecond` reproduces the S9
completion-aligned estimate. `modeledWorstAny10sTicksPerSecond` also checks
the first full window and every instant a completion leaves the open-left
window. A full 10 s stall can give zero even when the first estimate is
positive. Both are serial cost models. Actual pace, GPU completions and
input latency require the hidden app.

Install takes precedence over the hold and activity classes. A cut is
an edit when soft topology changed. The over-budget subset is fixed at
ticks above 25 ms. Excess sums only the amount above 25 ms. Stage times
use the entire duration of those ticks. Soft setup includes assembly.
Do not add inclusive region step, settlement or trial timers to the
breakdown. The thermal timer separates diffusion and cooling from the
cutting family, excluding publication. Older receipts report this as
unknown. Each Amdahl limit is 1/(1−share) assuming only that stage becomes
free. It does not predict a tail percentile.

**Clean reference.** Built the native world and desktop from an archive
of `12421993` on the M2 Pro, independent of the working directory's
uncommitted changes. Binary `8dfd5dab` had zero Python symbols in its
physics objects. The separate 243-tick native trace counted zero Python
entries. The local inputs, SHA-256 list and timing receipts are in
`testcases/outputs/sandbox-20261220/{frozen.sha256,six,head-six2.log}`.
The 1-minute load at replay completion ranged from 5.62 to 8.54. Swap
was 1,143–1,151 MiB. These are single, loaded runs. No speed comparison
to a quieter historical run can be inferred.

| Recorded episode | Native ticks/s | Tick p95 ms | Over 25 ms | S9 worst 10 s Hz |
|---|---:|---:|---:|---:|
| 02d3d177 | 106.09 | 31.99 | 400 | 31.2 |
| 4c1647b9 | 69.88 | 54.50 | 1,023 | 8.1 |
| 94347450 | 325.31 | 9.74 | 7 | 39.9 |
| afa3872c | 216.76 | 23.94 | 375 | 30.3 |
| bda8d72f | 204.63 | 21.33 | 204 | 39.2 |
| cea67453 | 155.51 | 25.70 | 238 | 39.0 |

All six original digests matched. Across 31,686 ticks the pooled rate
was 133.18 native ticks/s and p95 was 29.50 ms. 2,247 ticks incurred
43.76 s of excess. Held cuts with edits incurred 15.97 s, held
indentation 8.63 s, installs 6.15 s and unheld cuts with edits 4.90 s.
Slow held edits averaged 6.2 reported rounds and 151 component
iterations. CG took 32.75% of all time and 42.77% of slow tick time,
limiting isolated speedups to 1.49× and 1.75× respectively. The next
largest slow tick shares were cutting 21.08%, contact 13.57%, soft
setup 7.41% and publication 5.00%. The old binary cannot isolate heat.

##### Hidden native session budget (December 20)

Launch the hidden verifier with `--sandbox --session --stepping r3-40
--size 1050x720 --seed 20261203` and `RESSECTIONLAB_EPISODE_LATENCY=1`.
Use a fresh directory per run, recording off and no reference paths.
Serialize captures and large analyses through `scripts/dev_job.py`.
Keep the entire directory including any numbered trace pages.

```sh
.venv/bin/python scripts/native_session_budget.py --stages RUN_DIR
.venv/bin/python scripts/native_session_budget.py --clocks RUN_DIR
.venv/bin/python scripts/native_session_budget.py RUN_DIR --recorded PAIRED_RECORDING_DIR
node desktop/scripts/summarize-live-practice.mjs --text RUN_DIR
node --test desktop/electron/live-render-metrics.test.cjs desktop/tests/summarize-live-practice.test.mjs
.venv/bin/python -m pytest tests/test_native_session_budget.py -q
```

The [shared calculation](../../desktop/electron/live-render-metrics.cjs)
rebuilds `activeWindows` from raw ticks and fences. Legacy buckets are
diagnostics. Each half-open 10 s interval inside a continuous active span
must contain 396–404 completed ticks and at least 300 observed GPU fence
completions. The sweep checks both sides of every count transition. Never
bridge a Reset or pause. A shorter span supplies no rate evidence.
The report also shows running-case rates across operator decisions.
Each episode needs a complete, ordered sequence through its terminal count.

Inspect `byActivity`, `perCase`, `worstP95` and the deadline counts.
Use unrounded nearest-rank p50/p95/p99 over individual observations.
Tick p95 must be at most 25 ms. Each response p95 must be under 100 ms.
The meter checks each case, the whole run and the worst nonempty sliding
10 s window for each clock. A window with one response uses that response.
If no full window contains a sample, that clock is NOT MEASURED.
`inputWindows` reports the minimum witness count and a window start for
each clock. Any empty window leaves full-window coverage NOT MEASURED
without hiding slow responses in other windows. Check `inputAdmission`
for revision 2 counts from every episode. Either a warning-band admission
or a refusal for excessive debt fails this timing check.
Both start at the first ordinary app event, after automation has decided
what to do. Include the app queue. Once the event arrives, the response
clock continues to the first matching GPU fence. In particular, an exchange
can be accepted while the instrument is withdrawn and only become visible
after a subsequent placement. Inspect overlaps with `session.decision`
before attributing the entire interval to rendering. Follow
`stages.responseLinks` by episode,
hand and event through dispatch, native tick, effect revision, field,
POSE, wall, submission and first completed matching frame. An action
can cause both tool motion and physical change. Card changes cannot
stand in for a drawn tool. Check clock uncertainty, exclusions, refusals
and unexplained inputs alongside the matched distributions. A press can send
several commands. Inspect `lostCommandRows` by episode and command ordinal.
Mailbox refusal, a failed send or a missing acknowledgement count as
loss. A command still queued at the end is unexplained. On older traces
without transport evidence, a null sequence counts as loss unless the
renderer recorded a safety-queue cancellation or supersession. For a missed
move or steer, inspect the command's `classificationEvidence.motion` for
the accepted starting pose, target or velocity and eligible frame count.
Frame age uses the drawn field's tick. Inspect coherence with drawn POSE separately
from lag behind the newest delivered engine wall. Fence polling can see
completion late. A hidden compositor can emit `Display::FrameDisplayed`
at predicted display times without the app's frame serial. Keep those
events separate from renderer fences. Presentation, worst display gap
and pixel occlusion remain **NOT MEASURED**.

On macOS, sample physical footprint per PID, including utilities. The
largest simultaneous sample gives a lower bound on peak. Summed kernel
lifetime maxima give a conservative upper bound. A peak straddling
8 GiB is unresolved. Exclude the first 60 s of each case, then fit
30 s low points over at least 120 s per process. Check raw and endpoint
trends for contradictions before accepting at most 10 MiB/min.
`oppositeSigns` flags a raw slope that disagrees in sign with the low
points. A low fit under the limit cannot certify a pass if the raw fit or
the endpoint rate exceeds it, or the retained points span under 120 s. For
`--reset-cycles 10`, warm once, then require ten identical baselines
visible within 2 s each and at most 100 MiB growth between the warm and
last resting totals. No forced collection. A longer warm-up is a fixed number declared
in the command (`--reset-warm-ups N`) and written into the record (`resetWarmUps`); the gate then
counts the ten after it. The fitted growth and `resetStillRising` are diagnostics beside the gate.
The 60 s are `--memory-warm-up-s` (`warmUpMs`), and a case is what lies between two Resets (`caseSpans`).

A process may begin or end during the run. `processesSeen` holds when each was first and last seen, the first
row without it (`goneAt`), and its lifetime peak as last read. A row is complete when it holds every process alive then. The peak bound sums the
peaks of all of them, read at the end. The kernel answers for no process that has ended, and its last reading is up to one round (10 s) old and no bound,
so a run in which one ended has its peak NOT MEASURED; `activeWindows.footprint.ended` names it, with its last reading and that reading's age.

The session reads that count from the kernel for all processes at once (`desktop/electron/session-footprint.cjs`, 2 s at most) and never calls
`/usr/bin/footprint`, whose task inspection can hang on the whole machine. A process that is gone or unreadable is `null`, and so is the sum;
a round that falls due while the last is out is left out and counted (`footprintsSkipped`). At the end of a session the episode is stopped and
its recording written before memory, the film's file and the environment are waited for.

Review load and swap at both ends. Compare recording separately with the
same programme and build. Compare the capture count, missed frames, active
seconds and observation counts. Different requested steps, unequal case
counts and missing or failed capture metadata leave overhead unmeasured.
Reference, diagnostic and indicative runs
cannot certify endurance. Require a continuous 1800 active seconds and
four such cases in one process with ordinary Resets between. Check
opening, loaded deep work, exchanges and revisits in each case together
with no fallback, growing backlog, reduced frames or unaccounted inputs.
Missing evidence remains **NOT MEASURED**.

##### Compact thermal diffusion (December 20)

The [thermal step](../../src/resectionlab/physics/thermal_box.cpp) scatters
from the ordered dose map into reusable contiguous storage. It preserves
the order of sources, each source's six subtractions, the addition of
the centre contribution and the ascending inventory pass. A substep
cannot propagate heat from a newly reached cell. The box caches the
occupancy of individual cells, invalidated by grid edits and completely
invalidated on journal overflow or restore. It holds no authoritative
state. With fewer than 128 cells, over 524,288 slots or more than 16
slots per tracked cell, the ordered merge handles the step. Active
scratch payload is bounded by 4.5 MiB per box, excluding allocator
capacity. Use `RESECTIONLAB_REFERENCE_PATHS=cutting-stream-heat` for the
prior merge or `cutting-map-heat` for the earlier ordered reduction.

Run [thermal differential tests](../../tests/test_physics_thermal_box.py)
and the [native replay checks](#native-replay-budget-december-20).
The same four-worker clean build with this change and stage timing
(`f453f1fe`) matched all six frozen expectations. Across 31,686 ticks
the hand, removal and situation reports agreed. Across 95,058 regional
reports convergence, counts, residuals, round iteration lists, contact
counts, peak displacement and topology flags agreed. No unconverged
region was reported. The native trace counted zero Python calls.

| Episode | Native ticks/s | Tick p95 ms | Over 25 ms | Worst sliding 10 s Hz, modeled |
|---|---:|---:|---:|---:|
| 02d3d177 | 148.48 | 22.86 | 166 | 39.2 |
| 4c1647b9 | 89.58 | 39.58 | 706 | 8.8 |
| 94347450 | 403.78 | 7.31 | 2 | 39.9 |
| afa3872c | 248.32 | 20.56 | 273 | 35.1 |
| bda8d72f | 194.64 | 22.53 | 255 | 38.4 |
| cea67453 | 164.57 | 23.56 | 181 | 38.6 |

Pooled throughput was 157.91 ticks/s, p95 24.992 ms with 1,583 overruns
and 27.29 s excess. The loaded sessions still **FAIL**. Only one
recording met both timing thresholds. CG took 33.78% of all time and
46.52% of over-budget time (isolated speedup bounds 1.51× and 1.87×).
Heat took 1.02% and 0.79% respectively. Load ranged from 4.57 to 10.19
and swap from 3,106 to 3,154 MiB. Run order and pressure differ from
the initial reference. One replay even slowed down (bda8d72f).

An interleaved box / merge / merge / box pass over 4c1647b9 ticks
4,660–4,839 gave byte-identical end snapshots and mean thermal costs
of 0.400 / 4.062 / 3.813 / 0.398 ms. Mean complete ticks were 108.49 /
105.26 / 91.80 / 90.25 ms with 1-minute load 8.64–12.86. The stage
saving is repeatable. The whole-session effect is confounded. See
local `testcases/outputs/sandbox-20261220/{candidate,heat-diff.log,sessions-a.log}`.

##### Contact and multigrid replay checks

Capture the same recording once with each build. Use the same number
of workers and task order on both runs. Keep the receipts outside Git.

```sh
.venv/bin/python scripts/native_tick_trace.py RECORDING --replay --workers 4 --out BEFORE.json
# After building the candidate, repeat with --out AFTER.json.
.venv/bin/python scripts/native_replay_budget.py --against BEFORE.json AFTER.json
.venv/bin/python scripts/native_replay_budget.py --against BEFORE.json AFTER.json --ticks 4661 4840
```

The [paired comparison](../../scripts/native_replay_budget.py) checks both
original final digests and every tick's hand, removal and solve statistics,
even when timing a shorter interval (one-based, inclusive). Traces,
overrides, audits and restores belong in separate runs. Independent brain
and dura work can overlap. Use the enclosing soft and contact wall times.
The slowest and fastest ten-second windows model a 25 ms release schedule
with backlog starting empty at the first selected tick. The upper rate
captures catch-up, including after a slow first tick. A short interval may have no
complete window. These unpaced measurements exclude display and input lag.

For a wall-clock check, capture both receipts with
[`--replay --pace`](../../scripts/native_tick_trace.py). Use the app's
worker count on each build (`--workers 6` on a Mac with six performance
cores). Tick one starts immediately. The driver releases successive ticks
25 ms apart on a 40 Hz recording, runs overdue ticks back to back and
timestamps each completion after taking its publication. The paired report's
`observedFullReplay10s` counts completions over all full ten-second windows
of the **entire** run, including stalls and catch-up. It includes the cost of
replay bookkeeping. For the native target, check 39.6–40.4 Hz and a tick p95
of at most 25 ms. This does not measure desktop interaction or rendering.

```sh
.venv/bin/python scripts/native_replay_budget.py --against PACED_BEFORE.json PACED_AFTER.json --require-40hz
```

The command prints the verdict for each build. Exit 0 means the candidate
meets both limits, 1 means it misses at least one and 2 means the comparison
is ineligible. The gate requires the full run, at least one complete
ten-second window and matching recorded physics on both builds.

For a separate accuracy run, add `--audit-states 4661 4840` to both
unpaced capture commands and compare them with `--against`. The range
uses one-based ticks and includes both endpoints. Each tick in the range
gets two SHA-256 digests. One covers the full native archive. The other
covers both hands' total and soft force and torque vectors, each region's
anatomy and layer force totals and each reported contact normal force
in row order, in double precision. The comparison reports the first
disagreement, including one that disappears by the end of the session.
It excludes timing because serializing a world can affect the next tick.

The [contact tests](../../tests/test_physics_contact.py) exercise thin layers
across 64-bit mask boundaries and check candidate counts, sample origins and
forces through movement, cuts and restores. The [soft tissue tests](../../tests/test_physics_soft.py) compare the
per-tick archive, contact forces, iteration counts and residuals as the
load crosses a slit. They also check all pressure set changes and CG
coefficients through an edit and a restore.

```sh
.venv/bin/python -m pytest tests/test_physics_soft.py -q -k 'converged_pieces or contact_changes_replay or dense_contact_rank or worker_count_and_task_order or regions_solved_at'
.venv/bin/python -m pytest tests/test_physics_contact.py -q -k 'moving_contact_scan or sparse_tool_cover or independent_tool_windows'
.venv/bin/python -m pytest tests/test_physics_loose_material.py -q -k 'start_islands or vessel_bed'
```

Use these comma-separated names in `RESECTIONLAB_REFERENCE_PATHS` to
select the earlier computations independently.

| Name | Earlier computation |
| --- | --- |
| `attach-cell-islands` | Look up the starting mask cell by cell, materialize each part list and finish scanning even after a component has enough support. |
| `contact-repeat-axes` | Recompute each tool segment's axis at every sample and evaluate every segment at cell centres. Swept intermediate poses always use their own axes. |
| `contact-scan-samples` | Alias for `grid-scan-samples`. Decode each retained sample separately in contact, attachment, grip and impact. |
| `soft-cover-cells` | Scan the tool window one cell at a time with a byte per mark. Sort and deduplicate after every pass. |
| `soft-serial-follow` | Update the independent regions' tool windows one at a time. Coupled regions always keep that order. |
| `soft-repeat-ranges` | Search the mesh's sorted element ids at every sample, even within a batch of points in one element. Split pieces and shape weights are always resolved individually. |
| `soft-serial-gaps` | Interpolate each row's normal displacement serially. Pressure decisions, line-search reductions and reaction sums always use the original order. |
| `soft-all-components` | Visit every disconnected component even after its own conjugate gradient recurrence stops. Paired and rigid projections always keep the joint solve. |
| `soft-single-blocks` | Restore the original sparse row partitions and the original multigrid transfer chunks. |
| `soft-separate-history` | Apply each warm start correction and then compute the next dot product in a separate pass. Both paths use two passes of modified Gram-Schmidt and the same ordered 256-node partial sums. |
| `soft-dense-projection` | Multiply all entries of the trilinear interpolation matrix, including exact zeros, in the coarse element projection. |
| `soft-column-solve` | Read Cholesky columns directly during back substitution. The fast path mirrors large terminal factors into the unused upper triangle and skips trailing structural zeros when that leaves the result unchanged. |
| `soft-full-contact-assembly` or `soft-round-rebuild` | Restore all contact blocks and assemble the full coarse hierarchy on every pressure round. |
| `soft-size-lanes` | Give the larger worker pool to the region with the most elements and keep both pools fixed until both finish. |

The incremental assembly lives for one linearization. Adding, moving
or removing a constraint invalidates its eight fine node rows and the
containing coarse element at each level. Each changed row starts from
the matrix without the penalties, then receives **all** its contributions
in their original order. This includes unchanged neighbours. Projection
and factor paths that require provisional assemblies keep the full path.

Independent regions use the previous number of shared CG passes and the
current node count to choose between the existing worker pools. Each
region also uses its own pool during a contact line search. When one lane
finishes, the other can use the full pool starting at the next operation.
Sparse products group adjacent whole rows by the number of 3 × 3 blocks,
in multiples of twelve ranges for even dispatch on four or six workers.
Restoring without a previous solve report only affects scheduling.

##### Held cut contact diagnosis (S15, December 20)

Four-worker replay of `4c1647b9` with
[`--contact-history 4582 4864`](../simulator-qualification/03-qualification-status-q1.md#released-instruments-and-coupled-impact-p3b)
matched the frozen digest. Tick 4582 supplies the first preceding
cut. Times over 4583–4864 include tracing (load 4.34 to 4.41, swap
895 MiB). CG is inside step. Iterations sum over components.

| Region | Elements median / max | Rounds | Iterations | Step s | CG s | Setup s |
| --- | --- | --- | --- | --- | --- | --- |
| Dura | 162 / 541 | 2,345 | 72,568 | 6.30 | 5.26 | 0.84 |
| Brain | 1,937 / 2,570 | 1,188 | 21,563 | 7.44 | 5.97 | 0.78 |
| Scalp | 6 / 272 | 51 | 552 | 0.021 | 0.009 | 0.010 |

The thin dura repeatedly gains and loses penalty support. Of 168,631
active changes, 167,842 came from anatomy. Just one round returned to
the distinct set of two rounds earlier. Even 235 unchanged-topology
ticks needed a median nine rounds. The largest observed component Ritz
ratio per tick was 38.55 at the median. The multigrid V-cycle leaves
low modes to resolve on each new set. At 4589 there were no tool rows,
yet the first three rounds took 47, 40 and 36 iterations. Active rows
fell from 862 after round one to 361 after 21 rounds with seven damped
steps. In particular, tool row count alone understates this work.

| Dura tick | Tool / anatomy rows | Rounds | Initial → final relative residual | Extremal Ritz values | Ratio |
| --- | --- | --- | --- | --- | --- |
| 4589 | 0 / 1,889 | 21 | 7.07 → 9.14e-9 | 0.01739–1.0000 | 57.50 |
| 4610 | 25 / 1,709 | 17 | 399.80 → 9.46e-9 | 0.01684–1.0456 | 62.10 |
| 4789 | 79 / 1,344 | 19 | 492.51 → 8.90e-9 | 0.01913–0.9997 | 52.25 |

These are lower estimates for the spectral condition number in the
worst observed component and round, subject to finite precision. For
each component in `cgSteps` use diagonal 1/αᵢ + βᵢ/αᵢ₋₁ (first term
alone on step one) and off-diagonal √βᵢ/αᵢ₋₁ in the Lanczos
tridiagonal. βᵢ is the incoming coefficient. Each round also reports
the complete active index set after updating and the residual history.

On the 22 brain ticks taking 9–12 rounds the moving right hand changed
8,399 rows, the left retractor 75. Of the right hand's changes 1,677
were surface samples face-adjacent to material cleared the previous
tick, 361 were inside and 6,361 were other surface samples. At 4725
the right changed 198 fresh and 428 other surface rows, the left nine.
Changing unilateral support on the large edited field drove repeated
solves (median 204 component iterations across the long ticks).

**Small contact solves.** Two trials paired 4583–4864 one tick at a
time. Each pair started from the same solver-1 archive and commands.
First, factor the assembled tangent synchronously every round up to
1,600 nodes. Dura iterations fell from 72,568 to 4,428, but factoring
took 8.54 s. Step time rose from 7.17 to 9.50 s. Above 500 nodes only
6/104 solves improved. Two dura pressure differences exceeded 1e-6 N
(maximum 1.90e-6 N). Load 4.69 to 6.42, swap 895 MiB.

The second trial, **opt-in solver 4**, uses the same Cholesky code and
CG loop at 1e-8 with a true residual check on the free nodes. Factor the
first active set in each linearization, then apply signed rank-one
inverse corrections in the factor basis. Add before removing. Rebuild
if more than eight rows change from the factored set or a pivot fails.
All physical rows stay in the operator. Only dynamic linear contact up
to 400 nodes qualifies, excluding floating components, impact and trial
solves. Each region owns one temporary factor and up to eight correction
vectors. Restore rebuilds them. The [thin-sheet test](../../tests/test_physics_soft.py)
checks forces, fields and snapshot bytes.

This worked on part of the thin sheet. Of 117 eligible dura solves, 78
improved. Median step time fell from 6.78 to 6.48 ms for 257–320 nodes
(51/88 faster) and from 3.73 to 2.21 ms for 321–400 (26/28). Both
scalp solves in the latter band slowed. Dura took 665 factorizations,
0.46 s including corrections, 53,679 iterations and 2,289 rounds. Step
time fell from 6.65 to 6.33 s. Load 10.40 to 7.65, swap 895 MiB.
All paired steps converged. Maximum dura differences were 4.66e-7 mm
and 4.99e-7 N. The largest edited brain systems still use multigrid.

**Full replays.** Solver 4 is experimental. The [field comparison](../simulator-qualification/03-qualification-status-q1.md#s15-solver-qualification-december-20)
fails on `4c1647b9`. Replaying the complete command streams at four
workers (build `a6afeddd`) gave the following p95 and minimum rate over
any sliding 10 s with backlog. Each column pair shows solver 1 then 4.
One-minute loads are from before each replay, swap 895 MiB. All six
original solver-1 digests matched. All six solver-4 replays converged
and matched their reordered two-worker run with restore halfway.

| Recording | Load | p95 ms | Worst ticks/s |
| --- | --- | --- | --- |
| 4c1647b9 | 6.08 / 2.96 | 24.75 / 25.54 | 11.7 / 19.6 |
| cea67453 | 6.70 / 4.61 | 12.58 / 12.46 | 39.7 / 39.7 |
| 02d3d177 | 5.95 / 4.84 | 13.89 / 13.22 | 39.6 / 39.8 |
| 94347450 | 6.38 / 4.01 | 4.87 / 4.77 | 39.9 / 39.9 |
| bda8d72f | 6.38 / 3.85 | 12.34 / 12.19 | 39.7 / 39.7 |
| afa3872c | 5.92 / 13.46 | 13.61 / 12.26 | 39.7 / 39.7 |

Peak reported storage for one factor and its corrections was 1,308,308
bytes. The held cut missed both gates (25 ms and 39.6 ticks/s). Its
changed removal mask prevents claiming a speedup on the same work.

##### Solver and hardware evidence (December 20)

Keep solver 1 and the portable CPU implementation. No experimental kernel shipped. A change to the initial guess can alter the sequence of unilateral contact sets. Check the full nodal and contact force histories, including rejected sets, before considering a numerical revision.

**Source facts and bounded A/B tests.** No third-party solver entered the tree. Reviewed code carries copyleft licenses ([SOFA asynchronous factor](https://github.com/sofa-framework/sofa/blob/master/Sofa/Component/LinearSolver/Direct/src/sofa/component/linearsolver/direct/AsyncSparseLDLSolver.inl) LGPL 2.1 or later, [CHOLMOD update implementation](https://github.com/DrTimothyAldenDavis/SuiteSparse/blob/dev/CHOLMOD/Modify/cholmod_updown.c) GPL 2.0 or later). Untested candidates require bounded solver-1 comparisons.

| Method | Bounded comparison with solver 1 |
|---|---|
| [AMPS](https://arxiv.org/abs/1811.00328) and [progressive Cholesky](https://www.tiantianliu.cn/papers/li21chol/li21chol.html) | Count changed rows and tree ancestors after edits, comparing full factor time against update, ordering, wait, and extra memory. |
| [Localized Schur complement](https://pmc.ncbi.nlm.nih.gov/articles/PMC6485523/) | Hold contact sets fixed on 4c1647b9 edits, counting reached columns, solves, and dense storage while noting S11's 1,408-row stall. |
| [MAS-PNCG](https://arxiv.org/html/2604.19892v1) | Test local Woodbury preconditioning on an 8–32 node patch with the existing outer operator, contact tests, and stopping criterion. |
| [POD-augmented CG](https://arxiv.org/abs/1512.05820) | Compare four stored solutions with up to eight directions on unchanged topology, rejecting when projection costs exceed saved iterations. |

**Local experimental evidence.** All Metal, SIMD, and allocation experiments used private local S13–S14 kernels before the heat change. Logs sit under `testcases/outputs/sandbox-20261220/{probe,capture.log,metal.log,metal-app.log,products2.log,reuse.log,cortical2.log}`.

*Metal V-cycle (`probe.mm`, `kernels.metal`).* The prototype ran a resident FP32 preconditioner inside an FP64 CPU outer solve with a recomputed true relative residual. It used matrices from tick 4,660 of 4c1647b9 on M2 Pro (8 warmups, 100 repeats). Metal wall includes encode, launch, wait, and readback, and CPU medians group FP64 V-cycles. Three repeats measured contention with the 1440 × 900 app (load 5.35–5.93, swap 3,097.88 MiB). Reject Metal because isolated GPU exceeded CPU time on all sizes, tails reached 2,881.75 µs, and full-episode parity stays **NOT MEASURED**.

| Nodes | CPU µs | GPU µs (isolated) | Metal wall µs (isolated) | Refresh µs (isolated) | Contention wall µs (p95) | Resident MiB | Iters | True rel |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3,591 | 178.94 | 766.25 | 951.04 | 114.83 | 914.75–942.58 (1,501.00–2,881.75) | 4.27 | 34 | 9.41e−9 |
| 3,818 | 183.02 | 757.38 | 940.71 | 117.46 | 1,000.96–1,041.33 (1,667.38–1,718.38) | 4.56 | 38 | 9.53e−9 |
| 363 | 43.79 | 437.33 | 591.96 | 11.29 | 603.79–673.92 (990.42–1,009.12) | 0.46 | 42 | 9.12e−9 |

*CPU block-SpMV (`products2.log`).* Symmetric `0, 1, 2, 2, 1, 0` on ticks 4,660–4,839 compared `vld3q_f64` (`PRODUCT=0`), `vld1q_f64`/`vpaddq_f64` (`PRODUCT=1`), and repacked `L.packed` (`PRODUCT=2`). Digest-identical tick sums were 12,660.0 and 11,387.1 ms (`PRODUCT=0`), 13,322.4 and 11,295.2 ms (`PRODUCT=1`), and 11,629.3 and 11,458.5 ms (`PRODUCT=2`). Host load fluctuated between 6.22 and 7.64 (swap 3,097.88 MiB). The second `PRODUCT=0` (11.42 s) matched or beat `PRODUCT=2` (11.66, 11.49 s), and `PRODUCT=2` added repack cost (7.52, 7.42 vs 6.03–7.24 ms) and buffer memory.

*Experimental scratch reuse (`reuse.log`).* ABBA runs (`fresh`, `reuse`, `reuse2`, `fresh2`, 2,565 solves) kept digest parity while cutting `solve` allocations from 50,758 (245.2 MiB) and 48,698 (231.0 MiB) to 13,279 (108.1 MiB) and 12,625 (116.1 MiB), and `cg` allocations from 37,205 (32.6 MiB) and 35,417 (25.1 MiB) to 5,518 (19.5 MiB) and 4,457 (20.6 MiB). Setup stayed at 146,603–155,382 (468.3–476.0 MiB), and tick sums showed no consistent improvement (11,648.5, 11,637.2 ms fresh vs 12,818.6, 11,601.8 ms reuse, load 3.74–5.84, swap 3,153.94 MiB).

*Cortical sliver prebinding (`cortical2.log`).* Alternating A/B over 880 wire units (686 `protect()`, 3,005 corrections) matched `RESECTIONLAB_REFERENCE_PATHS=cortical-motion-bindings` bit-for-bit. `BoundCorner` saved 115.24 ms across 459 steady updates (269.39 vs 384.63 ms) yet added 190.75 ms across 227 cold rebuilds (387.66 vs 196.91 ms), ending 75.51 ms (13.0%) slower (657.05 vs 581.54 ms).

**Validation limits.** Retraction [pressure histories](https://pubmed.ncbi.nlm.nih.gov/3806207/)
and [ex vivo relaxation](https://pubmed.ncbi.nlm.nih.gov/28756040/)
motivate comparing force and displacement over a hold and after release.
The [wire cutting study](https://arxiv.org/abs/2102.11268) motivates
checking force, fracture work and the resulting separation. For
[ultrasonic aspiration](https://pubmed.ncbi.nlm.nih.gov/8701547/),
compare the cut, debris, fluid and heat accounts through contact and
withdrawal. A matching simulation cannot establish human intraoperative
relaxation, scalpel toughness or a CUSA removal rate. The [frozen
qualification cases](../simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026)
retain their own gates and missing measurements.

##### Reducing repeated Sandbox work (December 20)

Select the original paths by listing the names below in `RESECTIONLAB_REFERENCE_PATHS`.
The timings describe individual stages. Hidden session gates are measured separately.
Local receipts are in `testcases/outputs/sandbox-20261220/` under `publish-sol/verify.log`,
`verify-peak-nodes-r2.log`, `solcpu/attach/focus.log` and `contact-sol/mixed-ab.log`.

In [soft.cpp](../../src/resectionlab/physics/soft.cpp), `Soft::publish` replaces per-tick `std::map` builds for `sourcePialBoundaryV1` and `deformation` with `SoftPublicationRows`, stably merging key-sorted region runs via `std::inplace_merge` (`soft-publication-map` in [reference_paths.py](../../src/resectionlab/reference_paths.py)). Four focused checks in [soft tests](../../tests/test_physics_soft.py) passed and all 60 tick snapshots and native deltas matched across a restore and full publication. For the 58 incremental ticks, publication p50 fell from 2.99–3.01 ms to 1.47 ms and p95 from 3.45–3.71 ms to 1.89–1.91 ms. Instrumented `operator new` calls fell from 1,208,381 to 11,686 while requested bytes fell from 347.91 to 333.84 MB.

In [physics_episode.py](../../src/resectionlab/physics_episode.py), `_coagulation_rows` merges ascending `coagulationV1` upserts via `np.searchsorted` while keeping retained snapshot arrays immutable (`episode-coagulation-merge`). Over 30 archived ticks, coagulation-ingest p50/p95 fell from 3.69/3.97 ms to 0.67/0.74 ms, with [episode tests](../../tests/test_physics_episode.py) verifying `KEYED`/`FULL` bytes, NaN payloads, and `EPISODE_FIELD_KEY` bounds.

In [attach.cpp](../../src/resectionlab/physics/attach.cpp), start-state queries and supported components (`far` or `tied`) skip building the cell map after traversal (`attach-materialize-supported`), matching 6 detachment fixtures using [gravity tests](../../tests/test_physics_gravity.py) across 20 global floods while reducing materialized maps from 20 to 7 and map-node allocations from 2,188 to 1,345 (untimed).

In [contact.cpp](../../src/resectionlab/physics/contact.cpp), the stiff sweep cell cover skips voxels overlapping the prior station box before sorting labelled cells (`contact-repeated-cover-cells`), with [contact tests](../../tests/test_physics_contact.py) checking identical `stiffSamples`, `substeps`, and snapshots across 49 ticks with clears and restores.
Consecutive boxes visit the same immutable labels in their intersection. The final
sort and unique pass handles overlaps with all earlier boxes. The 4,469-tick
cea67453 comparison retained all 423,216 stiff samples and 28,891 sweep substeps.
The stiff stage took 1,062 ms versus 1,814 ms with the repeated reads.
A separate 937-tick interleaved test improved this stage by 38% with no
consistent improvement in overall p95.

##### Exact native tick optimizations

The fast paths keep the recorded laws, step size, solve tolerance and summation order.
The simulator derives all lookup tables from the recorded state and its scene.
Time measurements and task assignments stay outside the snapshot. Build the [native world](../agent-index.md#build-and-test)
before running these small synthetic checks. They need no local cases.

```sh
.venv/bin/python -m pytest -q \
  tests/test_physics_soft.py::test_incremental_edits_equal_full_rebuild_and_fresh_restore \
  tests/test_physics_soft.py::test_independent_pcg_components_stop_and_wake_with_identical_histories \
  tests/test_physics_soft.py::test_regions_solved_at_the_same_time_give_the_bytes_of_one_after_another \
  tests/test_physics_soft.py::test_soft_publication_reference_on_shared_pia_and_skipped_samples \
  tests/test_physics_grid.py::test_mask_index_matches_search_across_sparse_pages_edits_and_owner_restore \
  tests/test_physics_world.py::test_publication_repeated_keys_and_erases_match_the_row_merge \
  tests/test_physics_grasp.py::test_grip_sample_order_matches_the_original_scan \
  tests/test_physics_gravity.py::test_attachment_flood_rows_match_the_reference_path \
  tests/test_physics_contact.py::test_moving_contact_scan_matches_fixed_scan_through_cut_and_restore \
  tests/test_physics_cutting.py::test_draw_on_deformed_sheet_replays_every_tick_with_the_original_edge_search \
  tests/test_physics_fluid.py::test_arterial_overflow_matches_reference_through_restore \
  tests/test_physics_contact.py::test_coordinate_batches_match_face_search_for_strides_and_element_boundaries \
  tests/test_physics_contact.py::test_way_query_batches_preserve_deformed_samples_labels_and_read_only_state \
  tests/test_physics_cutting.py::test_puncture_front_matches_serial_samples_after_restore \
  tests/test_physics_clearance.py::test_surface_direction_order_and_projected_distances_match_the_scalar_tests \
  tests/test_physics_clearance.py::test_standing_grid_skips_only_regions_that_cannot_reach_the_displacement_threshold \
  tests/test_cpp_predicate_contacts.py::test_diagonal_separation_keeps_the_guard_band_and_any_conflicting_pair \
  tests/test_surgical_material_field_store.py::test_optional_row_probes_keep_missing_distinct_from_stored_zero \
  tests/test_physics_thermal_box.py
```

| Operation | Basis for reuse or parallel work |
| --- | --- |
| [Soft tissue](../../src/resectionlab/physics/soft.cpp) and [solver](../../src/resectionlab/physics/soft_solver.cpp) | Assign the larger pool by node count and the previous solve’s iteration counts. Stop applying the preconditioner to converged independent components. Keep full passes when constraints couple components. The trilinear projection reuses equal weights and keeps the original addition order. Adjacent balanced row blocks can share a task. The moving mesh visits labelled elements in order by scanning the existing bit mask. |
| [Grid](../../src/resectionlab/physics/grid.cpp) and [attachments](../../src/resectionlab/physics/attach.cpp) | Two bit counts locate a cell in the sorted pia table. Edit and owner bits only rule out absent keys. Restore rebuilds both filters. The local attachment search marks the union of edit neighborhoods in its existing scratch array. |
| [Contact](../../src/resectionlab/physics/contact.cpp) and [cutting](../../src/resectionlab/physics/cutting.cpp) | Contact reuses the tool axes for a fixed pose. Contact, grips, attachment and rigid impacts decode each cell once and visit retained samples in ascending order. Assign each cell an output range before parallel gathering. A new sequence of pieces rebuilds the element index. Each query still chooses its own split piece and interpolation weights. |
| [Tissue queries](../../src/resectionlab/physics/soft_queries.hpp) and [damage](../../src/resectionlab/physics/grid_front.cpp) | Read and write coordinate triples directly. Points strictly between element faces can belong to just one element. Filter strain views by loaded element and keep the original piece numbers for split elements. |
| [Placement](../../src/resectionlab/physics/way_query.cpp) and [clearance](../../src/resectionlab/physics_clearance.py) | Test membership once per retained cell. Preserve sample and label order. The nodal bound skips a search only if every interpolated displacement is safely below the movement threshold. Scalar dot products decide close angular comparisons. |
| [Saved actions](../../src/resectionlab/surgical_engine.py) and [material fields](../../src/resectionlab/surgical_material_native.py) | Try fixed diagonal directions after the axis-aligned box test. All capsule pairs must clear the guard band to bypass the existing predicates. A missing mask or front still returns the caller's default. |
| [Heat](../../src/resectionlab/physics/thermal_box.cpp) | Traverse occupied spans with a one-cell diffusion halo. Edits invalidate conductance at the changed cell and its neighbors. |
| [Fluid](../../src/resectionlab/physics/fluid_solver.hpp) and [wet faces](../../src/resectionlab/physics/fluid_solids.hpp) | Preserve node order and ordered pressure sums. Retain face counts only for matching cells, open masks and grid revisions. Recompute displacement at every moving wall. |
| [Publication](../../src/resectionlab/physics/soft_publish.hpp) | Skip pial and deformation deltas only when both the mapping and the exact displacement bytes are unchanged. A full publication always rebuilds both fields. The [field store](../../src/resectionlab/physics/publication.hpp) transfers unchanged key sets and disjoint deletions without recopying rows. |

For a paired [native replay](#native-replay-budget-december-20), leave
`RESECTIONLAB_REFERENCE_PATHS` unset for the fast run. Start the comparison
in a fresh process with the desired [reference switches](../../src/resectionlab/reference_paths.py)
joined by commas. Use the same recording and worker count. For saved actions run
[`engine_segment_bench.py`](../../scripts/engine_segment_bench.py) from the recorded
source and check every state ID. For the native world compare the digest,
the fields and the per-tick distribution. The [hidden session](#hidden-native-session-budget-december-20)
measures response and display timing separately.

**Paired check on December 29, 2026.** The M2 Pro was shared with other work.
The table shows unpaced tick time in milliseconds, original → optimized,
on three deliberately busy intervals. Each pair used four workers and the
same saved state and commands. The run order was original, optimized,
optimized, original. Each column pools two passes. Percentiles use nearest rank. Tick indices start at zero.

| Recording | Inclusive ticks | Mean ms | p95 ms | Ticks above 25 ms |
| --- | ---: | ---: | ---: | ---: |
| `830c7a06` | 3100–3249 | 38.80 → 30.26 | 53.41 → 41.99 | 300 → 206 |
| `4c1647b9` | 4660–4839 | 75.96 → 74.28 | 156.89 → 168.34 | 314 → 291 |
| `f189ebd3` | 13900–13941 | 155.17 → 151.70 | 222.17 → 233.99 | 84 → 84 |

Across 744 timed ticks per build the mean fell from 69.92 to 65.27 ms.
Ticks over budget fell from 698 to 581. The 95th percentile increased on
two of the three intervals. One-minute system load averages at the ends
of the runs ranged from 11.5 to 14.4, so treat these times as indicative.

The original binary (`0beeb7dab07b`) and optimized binary
(`29e58a085261`) both included the same pre-existing local engine
changes on top of `632a42e2f6fb`. The intervals matched on final digest,
action outcomes and per-tick solve histories. Across a separate 108 ticks,
snapshot bytes, published fields, outcomes and solver reports also matched
after save and restore, with six workers in reverse task order and with one
worker on the reference paths.

A separate build of `b170be0d59de` excluded those local changes. Both that
build and the optimized local build reproduced all 12 and 13 saved action
IDs from the two corridor packages. Long tissue solves still exceed
the 25 ms budget. Sustained 40 Hz remains unverified.
