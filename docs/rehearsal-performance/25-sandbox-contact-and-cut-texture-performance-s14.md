# Rehearsal performance · Sandbox contact and cut texture performance (S14, December 19)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Sandbox contact and cut texture performance (S14, December 19)

On the M2 Pro with 16 GiB, this pass starts at `d97f2a0f` with the
S13 changes in place. The initial native build was `78fc8f7a` and the
new build is `7572c18f`. Solver 1, the contact law, solve tolerance,
steering, field ordering and display resolution are unchanged.

**Contact.** The broad phase stores rest-space cell centres within a
padded capsule for each tool solid. A Hex8 displacement at a centre is
a convex combination of nodal displacements, or zero outside the
region. Its norm is therefore bounded by the largest nodal norm,
including when a cut has split an element. A centre must pass both
the original rest search and the displaced clearance test. The smaller
of those two bounds, plus a roundoff guard and 1 mm of padding,
suffices for the candidate scan. A tube fits inside its capsule.

Reuse requires containment of the active element box. At the same
parameter on each old and new segment, travel is at most the larger
endpoint displacement. Charge that motion, the current radius and
the current bound against the **original** scan. Workers filter the
centres, reapply the original rest predicate and read the current
owner, active elements, retained bits and six neighbouring masks.
The ordered sub-sample and contact row traversal is unchanged.
Storage belongs to a live owner and region and is erased on departure.

Use `RESECTIONLAB_REFERENCE_PATHS=contact-fixed-scan` for the previous
pose-specific gather. `contact-full-scan` also disables the capsule
box restriction. The paced native runner uses six workers including
the caller on Apple Silicon reporting at least six performance cores.
`runner-four-workers` selects four. Unpaced worlds and explicit replay
worker counts retain their original settings.

**Loaded trials.** On the same 180 ticks starting at checkpoint 4660
of `4c1647b9`, the S13 control averaged 69.51 ms, including 8.31 ms
in contact. The padded scan averaged 67.19 ms with 5.41 ms in contact.
Six workers took 60.00 ms per tick and eight took 70.98 ms. Each run
matched the checkpoint's final digest and the per-tick fingerprint
of contact counts, iteration counts by round, initial and final
residuals and convergence flags. The moving-scan regression compares
every digest with both original scans across a cut, sliding, a
margin change, restore and reordered tasks.

Two trials were discarded. Interleaved neighbouring sparse rows cost
43.61 ms in CG versus 44.07 ms for independent rows. Packing applied
to only about 30% of blocks across the unique layouts inspected.
A hashed piece lookup averaged 68.28 ms per tick versus 68.11 ms for
binary search with the new scan. Additional per-solid bounding boxes
saved only 0.12 ms in contact and were also left out. These differences
are small relative to repeat variation.

| Loaded recording, 6,313 ticks | Native seconds | Tick p95, ms | Over 25 ms | Worst 10 s, ticks/s |
|---|---:|---:|---:|---:|
| S13, four workers | 54.72 | 29.06 | 467 | 10.9 |
| S14, four workers | 47.98 | 25.66 | 336 | 11.4 |
| S14, six workers | 44.37 | 23.56 | 292 | 15.4 |

All six original digests matched at four workers, as did the permuted
restore at tick 500 of `94347450` and the loaded replay at six workers.
Across 31,686 ticks at four workers, 496 exceeded 25 ms, down from
655. The other five recording p95s were 5.19–13.84 ms. On ticks
4700–4770 mean contact fell from 10.24 to 6.45 ms at four workers.
CG still took 39.28 ms by itself at six workers. The independent
242-tick trace counted zero Python entries on the native tick thread.
The build receipt found zero Python symbols in the physics objects.

**Display and storage.** A native cavity clip tracks the cells still
represented by FIELD 6. When its box grows, only those cells and the
incoming edit need to populate the zero-initialized CPU field and
half-float texture. Origin, dimensions, sampling, clipping and upload
ordering stay unchanged. The dense path is retained for fields that
lack a complete cell list. The wall and cortical patch share the
bounding box scan with the sphere calculation. An identical buffer
can keep its queued upload ranges. Retired rigid bodies release their
cached rest centres. Disposed meshes release their picking bindings
even when the acceleration structure declined the build.

A separate seven-edit clip test grew the box on both sides, changed
and deleted samples and compared all CPU values, half-float words and
upload descriptions. The original took 149.94–171.06 ms in three runs,
the new path 18.13–20.15 ms. Hashing ran outside the timer. This
measures clip construction only. The 89 focused viewer checks and
12 session checks passed, as did type checking and the desktop build.
The S14 receipts are local under `testcases/outputs/sandbox-20261214/s14/`.
See `table.log`, `compare.log`, `trace.json`, `scan-test.log`,
`clip.log`, `focus.log` and `desktop-build.log`.

**Integrated results.** Acceptance **FAIL**. The same prepared start,
seed 20261203, `--sandbox --session --stepping r3-40 --duration 600 --mixed-session`
and hardware as S13 were used, sequentially. These are different live
trajectories. In particular, the impact phase at the smaller size was
much more expensive. Use the identical recording comparisons above
for attribution. The independent window audit swept 272,587 and
265,947 boundaries over active time.

| S14 gate | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Elapsed seconds | 605.79 | 605.26 |
| Active ticks / all episode ticks | 23,781 / 23,906 | 23,509 / 23,622 |
| Session ticks/s | 40.00 | 39.53 |
| Rolling active 10 s range, ticks/s | FAIL 36.2–43.8 | FAIL 11.8–55.0 |
| Active tick median / p95 / max, ms | PASS 2.90 / 19.44 / 87.98 | PASS 3.98 / 18.32 / 207.33 |
| Completed fps, session / minimum rolling 10 s | FAIL 47.20 / 20.1 | FAIL 43.98 / 28.0 |
| Visible physics timed / inputs | 328 / 462 | 381 / 506 |
| Visible physics p50 / p95 / max, ms | FAIL 71.2 / 1025.2 / 8984.9 | FAIL 78.1 / 1140.7 / 5129.1 |
| Field meter lost / unexplained | FAIL 0 / 32 | FAIL 0 / 13 |
| Max episode debt / last debt, ticks | 37 / 0 | 285 / 0 |
| Backlog trend, ticks/min | PASS +0.13 | NOT MEASURED −0.35 |
| Stale / metered frames | FAIL 1634 / 28348 (5.76%) | FAIL 1826 / 26438 (6.91%) |
| Python entries in native ticks | PASS 0 | PASS 0 |
| Peak sampled physical footprint, MiB | PASS 4713.2 | PASS 4539.1 |
| Renderer / GPU / main / sidecar physical growth, MiB/min | FAIL +38.55 / +1.12 / −1.09 / +2.34 | FAIL +40.15 / +1.21 / +0.58 / +6.39 |
| Renderer / GPU / main / sidecar working-set growth, MiB/min | FAIL +81.76 / −2.45 / +21.06 / +2.10 | FAIL +96.76 / −1.43 / +26.20 / +5.40 |
| Pause and Resume | PASS 4 | PASS 4 |
| Mixed Resets settled, maximum ms | PASS 3/3, 861.9 | 2/3, 788.3 |
| Persistent removal, hold, liquid | PASS | PASS |
| Further cutting on return, paired views | NOT MEASURED | NOT MEASURED |

The harness reported only two of the three requested mixed Resets
at 1050. The episode debts ended at zero and the fitted backlog
trend did not grow there, but the programme and backlog gates
remained unqualified. The larger run logged two further cuts of
1,600 and 4,229 samples on return. The harness takes its after-cut
view in cycle zero only. Neither run supplied a qualifying pair of
views. Irrigation and suction both registered together. Rotary
removal was 4,222 and 856 samples. The measured stop did not qualify
as a force limit on the probed bone at either size. The two
impact and drill coverage checks **failed**. Neither session
registered a positive blood increment. Active bleeding under
integrated load remains **NOT MEASURED**.

In the larger run 557 ticks exceeded 25 ms, including 322 in cutting.
In the smaller run there were 547 misses. Of those, 171 were in
hard impact and all 17 drilling ticks missed. Soft mechanics took
9.72 s on the over-budget impact ticks and 2.11 s on the drill
ticks. Those phases reached p95 117.45 and 182.10 ms respectively.
During cuts, the prior-credit wait, worker, install and physical
effect to GPU completion were 64.6 / 67.7 / 46.7 / 221.8 ms p95
at 1440 and 82.1 / 78.1 / 47.2 / 249.7 ms at 1050. The times overlap.
Both runs still had inputs with a hidden mesh or off-screen tip,
and inputs fenced without the requested change. One cancellation
lacked an effect row. Both logs contain a research-sidecar ping
error after saving the live result, during shutdown.

See `flowrun1440`, `flowrun1050`, `flow-audit.log`, `flow-pose.log`,
`flow-phase.log` and `flow-visible.log` in the S14 receipt directory.

**Synchronization.** No wall differed from its native source at the
displayed pose across 28,170 and 26,222 comparable GPU completions.
Another 178 and 216 lacked comparable wall data. Field comparisons
were unsettled on 1,663 and 1,862 frames. Ten lagging field numbers
at each size spanned only unchanged fields. One final 1050 frame
had pose 12670 and field 12671. The publisher sends the final flush
at the next message number after the last tick (12670). Tool
positions, removal and wall 12307 stayed unchanged on this frame.
The all-frame mismatch gate remains **NOT MEASURED**. See `ahead.log`
and `_Publication` in `src/resectionlab/physics_episode.py`.

The visible-response clock includes travel before the tip is on
screen. One placement at 1440 had 109 completed frames with the tip
outside the view before its first visible frame at 2,087 ms. The
working-site query itself took 34.2 and 35.0 ms p95. A fast solver
alone cannot remove the physical approach or the time a tool is
hidden. All such inputs remain in the accounting.

**Repeated Reset.** Both dedicated runs **passed**. One warm-up was
followed by ten cut/Reset cycles per size. Baseline identity, native
digest, removal and holds were restored each time. At 1440 and 1050
the maximum warmed settle times were 733.9 and 811.8 ms. The first
non-stale GPU completion with matched pose, field and wall occurred
within 761.1 and 819.7 ms. Total sampled footprint changed from
4,575.3 to 3,927.1 MiB and 4,260.3 to 4,049.2 MiB respectively.
In both mixed runs a second consecutive Reset replaced the first
before a comparable GPU completion. The other mixed fences arrived
within 930 ms. See `flowwarm1440`, `flowwarm1050` and `flow-fence.log`.

**Arterial diagnostic.** Starting at S13's wet checkpoint, the 26
ticks averaged 63.03 ms and matched the S13 state digest and fluid
counter fingerprint. The same four-worker run still misses the tick
target. See `press.log`. This separate test cannot establish the
behaviour of the renderer during bleeding.

**Motion and regression checks.** The recorded Electron diagnostics
showed the instruments moving and the opening changing. The first
1050 run missed exposed bone. A repeat with the same controls removed
3,640 samples with the drill. In both the 1440 run and the 1050 repeat,
black gaps appeared around the opening during drilling, as seen in
S13. The cause remains unresolved. Visual fidelity is unqualified.
See `motion1440`, `motion1050` and `motioncheck1050`. The videos
and sampled frames were excluded from the performance measurements.

The focused Python run passed 212 checks. Its two opt-in contact tests
also passed when enabled separately. On the prepared start, indenting,
resting and sliding measured 14.80, 8.77 and 3.19 ms tick p95. The
79-tick deep insertion took 115.81 ms p95. A separate comparison
matched every tick digest, contact count, round iteration history and
initial and final residual for four and six workers with both scans.
At six workers with reversed tasks, the new path took 99.25 ms p95,
including 75.79 ms CG p95. No solve missed its convergence tolerance
or dropped its element budget. See `regression.log`, `contact-perf.log`
and `deep.log`.

All 20 rows covered by `tests/test_physics_reference.py` matched
the fixed scan in every non-timing field, including the recorded
failures and evidence limits. The slow qualification cases outside
that selection were not rerun. The prepared start's 12 actions
replayed from source with all 12 recorded state ids equal. The full
desktop run passed 465 Electron, 1,097 renderer and 843 viewer tests.
See `numbers.log`, `segment.json` and `desktop.log`. The native replay
reports and session traces were compressed after verifying each
round trip, with the original hashes in `compressed.sha256`.

### Drawn physical effect (A11, December 20)

**Two latency clocks.** The owner's definition of December 20 replaces a
single input-to-visible figure. Each clock must have p95 below 100 ms at
1440 × 900 and 1050 × 720. Clock 1, the tool response, runs from every
input to the first completed GPU fence that presents the engine's
response: pose, grip or activation (the A8 meter). Clock 2, the physical
effect, runs from the tick in which the engine first produces a physical
change to the first completed fence that shows it. For an input made with
the tool already in contact, the change comes in the tick that applied the
input, and clock 2 starts at the input. Physical changes are removal,
liquid, bone, contact deformation and a hold forming or ending. The
approach before first contact counts against neither clock but stays in
the table as its own stage. No input leaves the accounting. Unexplained
and lost inputs stay at gate zero. A4, the card meter A7 and the tool
motion meter remain reported separately.

`scripts/native_session_budget.py --stages RUN_DIR` adds the stage table
by input class and both clocks to the ordinary roll-up. It reads the
summarizer's A4 delivery rows, which now carry the A4 effect kind. No
meter changed. The command and the engine's first result row at the
applying tick choose the class, never the latency. Bone means the drill,
grip means grasp, release, hold or extract, fluid means irrigation or
suction. Activation toggle means the remaining `apply` inputs. A cut or
move is in contact when that first row removed material or reported
contact. Tool motion that first had the tip off screen is
*entering the view*.

**Baseline.** Pinned export of `b7a1894e` (sources equal to `c19ce1a3`),
native binary SHA-256 `153063a3…`, hidden, recording off, PTNT_9458
prepared start, `--sandbox --session --stepping r3-40 --duration 240
--mixed-session --seed 20261203`, six paced solve workers. Both runs were
quiet by the harness rule: load 2.94 → 3.76 and 3.38 → 3.91, swap
927 MiB throughout. Times are ms, p50 / p95 / p99, over A4 winners of
applied inputs. Stages overlap where noted. *Credit wait* is part of
*unit sent*. Worker and install are part of *apply to frame start*.
IPC includes a few ms of clock skew between Python and Electron.

1440 × 900:

| Stage | Cut, in contact (16) | Cut, approaching (8) | Motion in view (73) | Motion entering view (14) | Activation (8) | Grip (4) | Fluid (25) | Bone (9) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Input to tick start | 25 / 112 / 112 | 11 / 97 / 97 | 17 / 31 / 53 | 21 / 29 / 29 | 44 / 98 / 98 | 5.8 / 31 / 31 | 15 / 29 / 31 | 15 / 30 / 30 |
| Applying tick | 14 / 20 / 20 | 3.5 / 13 / 13 | 3.1 / 7.0 / 14 | 1.4 / 4.0 / 4.0 | 20 / 45 / 45 | 5.7 / 8.3 / 8.3 | 3.4 / 11 / 13 | 0.4 / 2.7 / 2.7 |
| Approach to the effect tick | 0 / 0 / 0 | 82 / 830 / 830 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 880 | 0 / 2737 / 2737 |
| Effect tick end to unit sent | 13 / 43 / 43 | 1.4 / 5.9 / 5.9 | 1.3 / 11 / 24 | 0.8 / 1.8 / 1.8 | 15 / 75 / 75 | 1.0 / 1.3 / 1.3 | 1.2 / 4.2 / 24 | 1.6 / 12 / 12 |
| Credit wait | 11 / 40 / 40 | 0 / 4.3 / 4.3 | 0 / 9.1 / 24 | 0 / 0 / 0 | 12 / 73 / 73 | 0 / 0 / 0 | 0 / 2.7 / 22 | 0 / 12 / 12 |
| Later unit drawn | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 51 / 77 | 271 / 1679 / 1679 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 127 / 326 | 0 / 1206 / 1206 |
| Decode | 1.7 / 2.4 / 2.4 | 1.5 / 6.1 / 6.1 | 9.2 / 18 / 21 | 6.4 / 20 / 20 | 1.7 / 2.2 / 2.2 | 5.4 / 7.1 / 7.1 | 12 / 20 / 59 | 5.4 / 14 / 14 |
| Worker | 7.0 / 21 / 21 | 27 / 66 / 66 | – | – | 29 / 56 / 56 | 36 | 44 | 270 |
| Install | 17 / 25 / 25 | 11 / 20 / 20 | – | – | 29 / 43 / 43 | 8.4 | 16 / 17 / 17 | 44 |
| Apply to frame start | 27 / 47 / 47 | 38 / 86 / 86 | 1.1 / 9.1 / 11 | 0.9 / 6.7 / 6.7 | 48 / 67 / 67 | 0.4 / 46 / 46 | 0.5 / 19 / 63 | 4.8 / 533 / 533 |
| Frame CPU to submit | 2.8 / 3.6 / 3.6 | 2.4 / 3.1 / 3.1 | 2.3 / 3.1 / 12 | 1.7 / 2.9 / 2.9 | 41 / 77 / 77 | 1.9 / 2.3 / 2.3 | 2.1 / 12 / 12 | 2.1 / 39 / 39 |
| GPU fence | 16 / 42 / 42 | 15 / 24 / 24 | 13 / 23 / 30 | 12 / 25 / 25 | 21 / 42 / 42 | 13 / 18 / 18 | 18 / 30 / 38 | 13 / 17 / 17 |
| Engine effect to fence | 76 / 101 / 101 | 69 / 106 / 106 | 28 / 78 / 116 | 299 / 1705 / 1705 | 133 / 232 / 232 | 20 / 66 / 66 | 43 / 170 / 367 | 41 / 1229 / 1229 |
| A4 total | 113 / 205 / 205 | 272 / 890 / 890 | 50 / 99 / 139 | 324 / 1726 / 1726 | 213 / 355 / 355 | 37 / 79 / 79 | 68 / 374 / 999 | 72 / 3331 / 3331 |

1050 × 720:

| Stage | Cut, in contact (16) | Cut, approaching (9) | Motion in view (72) | Motion entering view (10) | Activation (8) | Grip (4) | Fluid (27) | Bone (9) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Input to tick start | 26 / 105 / 105 | 15 / 106 / 106 | 15 / 26 / 32 | 18 / 33 / 33 | 65 / 104 / 104 | 2.9 / 28 / 28 | 18 / 31 / 33 | 11 / 28 / 28 |
| Applying tick | 16 / 23 / 23 | 3.7 / 12 / 12 | 2.5 / 5.3 / 6.7 | 1.4 / 4.1 / 4.1 | 22 / 28 / 28 | 7.0 / 9.9 / 9.9 | 3.3 / 13 / 13 | 0.3 / 3.2 / 3.2 |
| Approach to the effect tick | 0 / 0 / 0 | 72 / 1901 / 1901 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 836 | 0 / 2738 / 2738 |
| Effect tick end to unit sent | 1.4 / 60 / 60 | 1.7 / 8.0 / 8.0 | 1.0 / 2.1 / 14 | 0.7 / 1.9 / 1.9 | 42 / 60 / 60 | 1.1 / 16 / 16 | 1.1 / 2.0 / 4.8 | 1.6 / 2.3 / 2.3 |
| Credit wait | 0 / 58 / 58 | 0 / 6.1 / 6.1 | 0 / 0.4 / 13 | 0 / 0 / 0 | 38 / 57 / 57 | 0 / 16 / 16 | 0 / 1.3 / 2.8 | 0 / 0 / 0 |
| Later unit drawn | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 50 / 80 | 522 / 1602 / 1602 | 0 / 0 / 0 | 0 / 12 / 12 | 0 / 106 / 329 | 0 / 29 / 29 |
| Decode | 1.6 / 2.1 / 2.1 | 1.5 / 2.3 / 2.3 | 8.9 / 15 / 17 | 6.5 / 11 / 11 | 1.7 / 2.2 / 2.2 | 6.5 / 62 / 62 | 10 / 14 / 14 | 1.7 / 15 / 15 |
| Worker | 5.7 / 54 / 54 | 5.2 / 59 / 59 | – | – | 28 / 73 / 73 | 12 | 25 / 46 / 46 | 277 |
| Install | 16 / 27 / 27 | 12 / 21 / 21 | – | – | 19 / 40 / 40 | 7.0 | 15 / 22 / 22 | 50 |
| Apply to frame start | 29 / 83 / 83 | 26 / 76 / 76 | 1.7 / 9.9 / 12 | 0.1 / 0.8 / 0.8 | 48 / 89 / 89 | 0.5 / 21 / 21 | 1.4 / 46 / 64 | 2.9 / 541 / 541 |
| Frame CPU to submit | 2.8 / 30 / 30 | 2.5 / 3.4 / 3.4 | 2.3 / 3.3 / 11 | 1.5 / 2.7 / 2.7 | 4.5 / 71 / 71 | 1.8 / 2.5 / 2.5 | 2.2 / 12 / 23 | 2.1 / 41 / 41 |
| GPU fence | 15 / 64 / 64 | 17 / 27 / 27 | 13 / 23 / 28 | 11 / 18 / 18 | 16 / 56 / 56 | 14 / 16 / 16 | 18 / 26 / 29 | 12 / 27 / 27 |
| Engine effect to fence | 79 / 169 / 169 | 64 / 96 / 96 | 29 / 76 / 127 | 550 / 1624 / 1624 | 145 / 200 / 200 | 48 / 80 / 80 | 45 / 140 / 364 | 30 / 599 / 599 |
| A4 total | 158 / 216 / 216 | 277 / 1975 / 1975 | 47 / 101 / 134 | 572 / 1648 / 1648 | 255 / 327 / 327 | 59 / 90 / 90 | 66 / 382 / 931 | 50 / 3348 / 3348 |

| Clock or meter, p50 / p95 / p99 (n) | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Clock 1, tool response (A8) | 54 / 213 / 616 (156) | 54 / 216 / 327 (155) |
| Clock 2, physical effect | 106 / 312 / 593 (40) | 105 / 285 / 599 (43) |
| of which first contact, from the effect tick | 81 / 593 / 593 (10) | 69 / 599 / 599 (11) |
| of which in contact, from the input | 125 / 312 / 355 (30) | 132 / 285 / 327 (32) |
| A4, all applied inputs | 68 / 1176 / 1726 (157) | 63 / 668 / 1975 (154) |
| Tool motion drawn | 69 / 754 / 1901 (147) | 63 / 893 / 1975 (149) |
| Field or card (A7) | 57 / 616 / 1726 (157) | 56 / 382 / 1975 (155) |

Ownership. The physics stages, owned by the other implementer, are the
applying tick and the approach. Everything else is display delivery: the
queue before the tick, publication and credit, IPC, decode, worker,
install, frame and fence. In the A4 tail above one second, the tool
either travelled from outside the view (70 to 86 completed frames with
the tip off screen before the first visible frame) or approached tissue
(0.5–2.7 s of physical travel). The drill's first bone contact paid a
270 ms worker build and a 533 ms wait to its frame. Three causes dominate
clock 2 for cuts in contact. A move that cut matched a later command of
its gesture 78–95 ms after the input. A cut waited for the previous
unit's credit (40 and 58 ms p95). Worker and install added about 25 ms
and 45 ms p95. An activation toggle waited 57–73 ms for credit. It then
installed its unit (19–43 ms) inside a frame whose CPU took 32–77 ms. One
such frame compiled five WebGL programs. During hard impact the drawn
program count rose by one on every logged frame (about 13 ms each):
the replaced bone wall's material was disposed before its identical
successor was drawn.

Baseline gates at 1440 / 1050: completed fps 49.8 / 49.4, worst active
10 s 33.3 / 33.1 (PASS); tick p95 20.0 / 18.1 ms; worst 10 s tick rate
31.2 / 39.3 Hz; stale frames 666 of 11,809 / 803 of 11,716; A4 unexplained
2 / 2 (a hidden-mesh release and a cancellation without an effect row,
then a fenced pose without the requested change), lost 0; renderer,
GPU, main and sidecar slopes +173 / −9 / +34 / −38 and +116 / −1 / +34 /
+12 MiB/min over 210 s; peak sampled RSS 4,271 / 4,772 MiB. Receipts:
`testcases/outputs/sandbox-20261220/a11/base{1440,1050}` and
`base*-budget.json`.

**The cut's delivery (item 2).** A 160 s profiled run used the same pin at
1440 × 900 (CDP sampling every 4 ms, load 3.41 → 4.10, swap 927 MiB,
indicative because of the profiler). Values are main-thread ms per second
of the cut and hold-cut phases (44.4 s). The main thread was busy 72 %
of that time, against 31 % at idle.

| Inclusive main-thread cost during cuts | ms/s |
|---|---:|
| View install (`setSurgical`) | 325 |
| — source scene refresh, of which material band update | 185, 153 |
| — band re-pose for the new deformation (`poseMaterialBand`) | 141 |
| —— sliver protection over every drawn tile (`protect`) | 40 |
| —— shared pia from the native sheet | 30 |
| —— centre stencils, displacement atlas, tiles | 13, 14, 8 |
| — accepted surface motion (rest sampling and apply) | 93 |
| Frame render | 227 |
| — three.js per-draw VAO attribute check (`needsUpdate`) | 104 |
| Unit decode and view assembly before React | 30 |
| Worker result applied (`drawMaterialBand`, including its re-pose) | 72 |

The band is re-posed once per unit whose deformation changed. A second
call for the same pose returns early, so the two call sites are not
duplicated work. Deformation changes on every tick while a tool presses
tissue. Protection, stencils and sheet rows therefore follow the
deforming region and the drawn wall rather than the removed cells. None
of these was disproportionate work that could be skipped without
changing the image.

*Queueing decision: unchanged.* The main thread is the serialization
point. A unit sent earlier, whether credited at worker handoff or at
install start, is decoded only after the current install's task ends.
That saves the IPC hop, a few ms. A cut unit of the in-contact class
needs 16–17 ms p50 of install on top of its worker. Even a small delta
therefore cannot be built and installed inside one 20 ms frame. Building
the next cut while the previous one installs would need a second
uncredited unit. Its gain is bounded by one install, at most 25 ms p95.
A10's two- and three-credit runs had longer waits and more stale frames.
The protocol, credit count and ordering are as before. The ordering
proof of A4 and A6 therefore still applies unchanged: decode in order,
pose installed only over geometry at its `geometryRevision`, credit
after install. Engine change to GPU completion for in-contact cuts stays
**FAIL** at 76 / 101 and 79 / 169 ms p50 / p95 (target 50 ms p95).

The largest single stage of clock 2 for cuts in contact is not delivery.
Pressing Space queries the native world for the stroke ahead before
powering the tool. That pre-stroke query, plus the move goal that
follows, took 78–96 ms from the key to the powered command in every
in-contact move. Options for the owner and the physics side:

- Answer the stroke query concurrently with an already powered goal and
  refuse after the fact. This is a control change.
- Shorten the query itself. The working-site query was 34–35 ms p95 in
  S14.
- Drive surface motion from a resident GPU field. This would remove most
  of the 141 + 93 ms/s of per-unit CPU re-posing, which is what limits
  the credit wait.
- Batch draws to cut the 104 ms/s of VAO checks. Batching vessel draws
  needs a depth-order comparison.

**Frames through cuts (item 3).** In the 240 s baselines every active
10 s window passed: 33.3 / 33.1 fps worst at 1440 / 1050. The collapse
appears when a session reaches the powered drill, after hard impact. In
those windows the renderer main thread was saturated by unit installs.
View install took 410 ms/s, the material band update (`cavity-update`)
242 ms/s, and single frames ran 92–127 ms of install inside `render()`.
Per-thread `ps` samples every 2 s are averages, so they only indicate.
The renderer main thread averaged 57–78 % over drill and cuts, with
peaks of 86–99.6 %. Renderer threads run at priority 47 (main) and 37
(workers). Every sidecar thread, the tick thread and the paced solve
pool, runs at 31. The OS therefore already prefers the renderer. The same
pinned build and programme ran with six workers (default) and with four
(`RESECTIONLAB_REFERENCE_PATHS=runner-four-workers`). All four runs had
launch load 3.4–3.9 and swap 919–927 MiB, quiet by the harness rule.
Values are completed fps / ticks per second by phase.

| Run | Worst 10 s fps | Worst 10 s ticks/s | Cut | Hard impact | Drill | Sidecar / renderer CPU %, drill and impact |
|---|---:|---:|---|---|---|---|
| 1440, six | 19.2 | 29.9 | 40 / 40 | 37 / 32 | 9 / 36 (3 s) | 280 / 106 |
| 1440, four | 30.8 | 17.1 | 39 / 40 | 48 / 25 | 17 / 22 (2 s) | 206 / 154 |
| 1050, six | 30.5 | 31.3 | 40 / 40 | 50 / 31 | not reached | 213 / 76 |
| 1050, four | 36.3 | 20.4 | 43 / 40 | 45 / 31 | 36 / 7 (2 s) | 115 / 114 |

Four workers give the renderer more of the cores in drilling and impact
and raise the frame rate there. In the same phases the physics falls
behind: 22 and 7 ticks/s in the drill, 25 against 32 in impact. That
violates the tick-rate gate and would slow simulated time. Neither count
passes both gates. A lower QoS for the pool would not help, because the
renderer already outranks it. Recommendation to the lead for the physics
side: keep six workers. Revisit the count only after the renderer's drill
install is shorter. No line in `src/resectionlab/physics/*` was changed.

Two renderer changes remove work that did not follow the change. First,
a replaced bone wall or drilled-hole wall disposed its material before
the identical successor was drawn. three.js then released the shared
program and compiled it again on the next frame. Retired materials are
now disposed after the next submitted frame. During bone approach and
hard impact the logged slow frames with a new program fell from 24
(339 ms in total) to 2 (54 ms) in the profiled run, and to 1 in the
six-worker 1440 run. Second, a head delta that re-cut an opening restored
the sheet's original index, copied the whole triangle index and uploaded
it again on every drill unit. The opening now updates the working index
in place and uploads only the changed triangles. Its index equals a fresh
install in the head band test. The frame gate in drilling stays **FAIL**
until the confirmation runs measure these changes. The image comparison
is under item 6.

**Stale frames and unexplained inputs (item 4).** The existing stale meter is
unchanged. `--stages` now adds `staleClasses`. For every metered stale frame it
compares the drawn wall with the publisher's wall at the drawn pose. That is a
content revision of the wall family, not the message number.

| Stale frame class | base 1440 | base 1050 | mem 1440 (480 s, item 4 fixes) |
|---|---:|---:|---:|
| Coherent older pair: pose, field and wall agree; a newer decoded unit was still building | 634 | 766 | 1239 |
| Drawn wall older than the wall at the drawn pose | 0 | 0 | 0 |
| No wall evidence | 32 | 37 | 27 |
| All metered stale frames | 666 of 11,809 | 803 of 11,716 | 1,266 of 21,949 |

No frame drew a wall older than its pose. A coherent older pair is latency,
which the two clocks measure. It is not geometry disagreement. Two causes left
frames without evidence:

- At baseline, a unit sent on a credit between ticks wrote a fresh timing row
  without the wall it carried. `_Publication` now records it.
- In the 480 s run, all 27 remaining frames were one held pose in hard impact
  with no drawn wall at all. The drill's first bone edit switched the band to
  its head form. The viewer then dropped every drawn wall and tile and restored
  the pia over the cut until a whole rebuild finished (about 0.3–0.8 s).
  The black gaps around the opening that S13 and S14 saw are a separate
  defect. They still appear in the recording under item 6. The old band now
  stays drawn until the new band's first result,
  and is retired in the same task. The head band test asserts no drop and a
  result equal to a fresh scene. The live effect is measured under item 6.

Unexplained inputs by cause:

| Cause | Before | Fix |
|---|---|---|
| A release of a placed retractor that the engine withdrew. The hand mesh is hidden once withdrawn | 1 per baseline run | Count the drawn tool leaving the field as its change. This is the evidence a withdrawal already used. 0 in the 480 s run |
| A move or suction apply with 0.4–700 nm of travel, with or without an engine reason | 1–2 in the worker runs | The publisher gives travel under 1 µm the no-travel reason of an unmoved hand. The meter counts motion only above the 1 µm it can draw, so a stated reason now classifies as no effect by law |
| A `cancelGoal` dispatched 1 ms before Reset, with no effect row | 1 per run | Open. The trace does not record whether its mailbox receipt arrived, so the stream cannot yet distinguish a refusal from a discard by Reset |
| A move or steer whose tool tip was off screen the whole time | 0–3 | Not reclassified. Outside-view counting applies only to placement, withdrawal and exchange by design. A card or depth change answers it in A7 |
| A withdrawal of a tool that was already hidden, with sub-micrometre travel | 1 (480 s) | Open. Nothing visible could change |
| A powered apply without removal, travel or engine reason | 1 (480 s) | Open. The engine states no reason. The physics side should name one (for example dry cutting) |

The 480 s run had 6 unexplained inputs and 0 lost, against 2 at baseline over
240 s. Its programme reached more phases. The causes changed: the retractor and
sub-micrometre classes disappeared, and the open classes remain.

**Renderer growth (item 5).** Two hidden diagnostics were added to
`verify-live-practice.cjs` for sessions. `--heap-sampling-from S` runs V8's
sampling heap profiler from S seconds into the session to its end and keeps
only allocations still live at the end, by call stack. `--memory-dumps-at
S1,S2` records Chromium memory-infra and requests detailed dumps of every
process at those seconds. It also reads every worker isolate's heap. Neither
forces collection. The runs used the same pinned build, 480 s, mixed, hidden
and recording off. They are mem1440 (quiet, load 3.82 → 4.13), mem1050
(indicative, launch load 5.5) and dump1440 (load 3.9). All had swap 919 MiB.
Slopes are least squares over all samples after a 120 s warm-up, about
6 minutes.

| Series, MiB/min | mem1440 | mem1050 | dump1440 |
|---|---:|---:|---:|
| Renderer working set (the gate series) | +124 | +142 | +133 |
| Renderer physical footprint (macOS) | +46 | +72 | +59 |
| Page V8 used / committed | +7 / +14 | +13 / +29 | +8 / +15 |
| ArrayBuffer backing | +2 | +12 | +6 |
| Known geometry, textures, targets | −1 / 0 / 0 | −1 / 0 / 0 | 0 / 0 / 0 |
| GPU / main / sidecar physical | 0 / +2 / −6 | +9 / +2 / +14 | +1 / +5 / +7 |

JS still live at the end, of allocations made after 120 s, was 39.7 MiB in
mem1440, about 6.6 MiB/min. The largest allocators were V8 API objects
(12.9 MiB), current vessel lumen materials (4.0 MiB), the retained Reset
reply (3.6 MiB, replaced at each Reset), the modelled volume (2.6 MiB) and
view fields (1.2 MiB). None of them is a retained unit or a growing store.
Chromium's dumps at 125 s and 470 s of dump1440 attribute the renderer's
private footprint, 2,056 → 2,125 MiB (+12 MiB/min):

| Renderer allocator | 125 s → 470 s, MiB |
|---|---|
| V8 page heap, committed | 504 → 571 (used 187 → 297, garbage included) |
| V8 worker heaps (material band worker total 21 → 93, used 20 → 23) | 49 → 102 |
| Blink objects / Blink GC heap | 9 → 51 / 226 → 184 |
| malloc | 110 → 135 |
| PartitionAlloc | 1,160 → 1,177 |
| WebGL, cc tiles | unchanged (244, 131) |

The GPU process stayed at 1,107 → 1,115 MiB. The owner of the growth is the
capacity of the V8 heaps in the page and the material band worker. It is not
live data: worker used size rose 3 MiB while its heap grew 71 MiB. A smaller
share is Blink-managed objects and malloc. No texture, buffer, render target
or retained unit grows. Per unit, the cut pipeline allocates garbage in the
deformation records, per-row view arrays and fresh worker result arrays. The
heaps grow to hold that garbage between collections. A fix at the owner would
reuse those allocations. The working-set gate stays **FAIL** at +124 to
+142 MiB/min. Within one run the physical samples swing ±300 MiB between
collections, so a 480 s fit cannot yet show 10 MiB/min. Forcing collection
was not used.

*Second queueing attempt (item 2).* This used two unit credits
(`RESECTIONLAB_NATIVE_UNIT_WINDOW=2`) and a viewer change. A queued cut
unit's band edits went to the worker while the previous unit was still
building, and its result was held until that unit installed. A10's two-credit
runs had queued successors without building them. One 240 s run at 1440 used
the same pin (indicative, launch load 6.27, swap 919 MiB). Credit wait fell
to 0 / 2 ms and the in-contact worker to 5 / 15 ms p50 / p95. The cut's first
drawn field then came from a much later unit: 260 / 3,658 ms. Clock 2 rose
to 299 / 2,568 / 3,780 ms p50 / p95 / p99. Stale frames rose to 1,317 of
11,876. The change was reverted and the protocol keeps one credit. The item 2
gate stays **FAIL** after two attempts.

*Late-session frames (item 3).* The first 600 s confirmation at 1440 had a
worst window of 12.1 fps at 581–592 s. It was indicative: launch load
4.19 → 4.72, swap 919 MiB, and the programme had 2 of 3 Resets. The window
was a cut late in the session, with physics at 40 ticks/s. Every frame
carried a 58–65 ms unit install inside `render()`. In those 12 s the
material band update took 23 ms per unit, wall films 14 ms, bleeding and
lining 9 ms, and sliver protection and accepted surfaces 7 ms each. The
cost grew with the drawn wall, not with the cut. On every unit whose key
changed, `updateNativeBleeding` refilmed the rim and all wall tiles. The key
holds every site and every tile mesh, so replacing one tile refilmed the
whole wall. Each piece now keeps the films of its last positions, sites and
gravity. Only replaced pieces, or every piece after the sites change, run
`bleedingFilms` again: the same function on the same inputs. A test
compares a partial refilm with a full one after a tile replacement and
after a change of sites. The final confirmations below include this.

**Confirmation (item 6).** Two 600 s hidden mixed sessions ran on the build
I ended with: the pin of `b7a1894e` with all A11 viewer and `_Publication`
hunks, native binary `153063a3…`, six workers, recording off and seed
20261203. The roll-up is `native_session_budget.py --stages`. The worst
windows follow its sweep. The harness's own table sweeps differently and
reads 17.8 and 27.8 fps.

| Gate | 1440 × 900 | 1050 × 720 |
|---|---|---|
| Machine (1 min load, swap MiB) | 6.73 → 5.53, 919: **indicative** (concurrent shared-checkout jobs) | 2.77 → 2.83, 919: qualifying environment |
| Programme | PASS, 3/3 Resets | PASS, 3/3 Resets |
| Tick p95 / session rate / worst 10 s | FAIL 26.0 ms / 39.5 / 10.6 ticks/s | FAIL 122.0 ms / 26.8 / 7.6 ticks/s |
| Backlog | PASS, +0.05 ticks/min | FAIL, +221 ticks/min, rise 1,788 ticks |
| Completed fps, session / worst 10 s | FAIL 41.1 / 14.9 | FAIL 45.8 / 26.9 |
| Clock 1, tool response, p50 / p95 / p99 | FAIL 76 / 301 / 618 ms | FAIL 62 / 338 / 3,710 ms |
| Clock 2, physical effect | FAIL 123 / 347 / 607 ms | FAIL 94 / 423 / 614 ms |
| — first contact, from the effect tick | 89 / 164 / 607 ms | 56 / 180 / 614 ms |
| — in contact, from the input | 156 / 347 / 486 ms | 111 / 423 / 518 ms |
| A4 all applied / field or card (A7) / tool motion, p95 | 1,327 / 400 / 1,044 ms | 1,911 / 889 / 976 ms |
| A4 accounting | FAIL: 474 inputs, unexplained 6, lost 0 | FAIL: 305 inputs, unexplained 5, lost 0 |
| Stale frames, metered | FAIL 1,621 of 24,772 | FAIL 2,611 of 27,415 |
| — coherent older pair / drawn wall older / no wall evidence | 1,593 / 0 / 28 | 2,583 / 0 / 28 |
| Working-set slopes renderer / GPU / main / sidecar | FAIL +78 / −8 / +22 / −10 MiB/min | FAIL +66 / −2 / +21 / −6 MiB/min |
| Peak sampled RSS | PASS 5,112 MiB | PASS 5,276 MiB |

The 1050 session's physics fell behind: cut 24 ticks/s, fluid 17, hold 32.
The ticks inside the applying stage reached 125–140 ms p95. Neither the
native binary nor its physics sources changed. The renderer kept 43–48 fps
in those phases, so the cause is physics cost on this trajectory. It is
handed to the physics side. At 1440 the worst frame windows were cuts late
in the session. Each frame carried 44–48 ms of unit install: the material
band re-pose of about 21 ms per unit, accepted surfaces and sliver
protection. Wall films no longer appear among the largest stages. The 28
frames without wall evidence at each size are the whole-band rebuild when
the drill first meets bone. The retiring band stays drawn meanwhile, but the
wall status does not yet report its revision. Receipts are in
`testcases/outputs/sandbox-20261220/a11/final{1440,1050}` and `*-budget.json`.
The bulky traces are on the owner's drive under
`qc/sandbox-20261220/a11/`, with `archive.sha256`.

A defect in the new diagnostic affected every session from the memory-dump
run onward, including both confirmations. With `--memory-dumps-at` absent,
the harness still recorded memory-infra tracing and took one detailed dump
at session start. No periodic dump ran, but those runs carried that extra
work. It is fixed (`.filter(Boolean)` before parsing). Two frozen recordings
replayed on the pin reproduce their recorded digests exactly: `94347450`
with 937 ticks and `02d3d177` with 4,546. The physics sources and binary
are unchanged.

The before/after stills used the D2 intact-start edits and fixed microscope
aims (`testcases/outputs/sandbox-20261214/d2/views.json`). The views are a
soft-tissue cavity in profile, two bores and a kerf, irrigant pooled in a
bore, a bleeding vessel, an island and the scalp flap. Stills from the
untouched desktop of `c19ce1a3` were compared with the final build at both
sizes. Pool, pool profile, vessel, island and overview differ by at most
8 levels outside the clock. The flap differs on 1.1–1.25 % of pixels, all
on the folded scalp. Those captures fall one simulated second apart, and the
flap is still settling under gravity. The 240 s recorded run (excluded from
timing) shows the tools moving and the opening growing. It still has black
polygon gaps at the edges of the skin opening during drilling and later
cuts. The same recorded programme on the untouched desktop of `c19ce1a3`
shows the same gaps in the same phases, so they predate A11. Their cause is
still unknown.
