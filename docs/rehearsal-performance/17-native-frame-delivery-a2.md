# Rehearsal performance · Native frame delivery, A2 (December 14)

Part of [Rehearsal performance](../rehearsal-performance.md).

##### Native frame delivery, A2 (December 14)

With `RESSECTIONLAB_EPISODE_LATENCY=1`, the [stream record](../episode-stream-contract.md#preparation-and-reader-backpressure)
now separates record encoding, queue wait, binary writes, Electron relay, renderer receipt and fence.
Add `--cpu-profile` to a hidden Sandbox session to save `profile-session.cpuprofile` at a 4 ms sampling interval.
The renderer time at profile start is in `live.json` under `profile.startedRenderer`. Garbage collection
estimates below use sampled time. Long tasks and stage spans overlap.

In S5's first 1440 × 900 Reset the renderer did not consume a FIELD. Electron's delivery timeout is
5,000 ms. The renderer's detach cleared a pending FIELD before its scheduled flush, and the flush then
returned without releasing it. This prevented sending the terminal FIELD and END while the renderer
waited for the episode result. The regression test delivers a FIELD, detaches before that task, then
delivers another. Only the second was released before the repair. A native owner discarding its display
now also releases queued and in-flight deliveries in main. END, JSON outcomes and the stop result
still drain. The historic trace lacks the discarded sequence and cannot apportion the remaining
4.1 s of that Reset.

**Before the display changes**

The hidden 1440 × 900 baseline exercised a–g and x (120 s requested, 129.5 active, no Reset).
Indicative after three retries, load 5.61, swap 3,839 MiB. The engine was native. The fluid and
return steps failed. Of 110 inputs, 30 matched, 50 were unexplained and none lost. Slow intervals
are the union of the slowest 5% of matches, two removals at 311 and 324 ms. The first two columns
are the lowest FPS and most stale ten seconds. Times below are p95 ms unless marked otherwise.

| Stage | Hold 30–40 s | Hold 20–30 s | Slow inputs |
| --- | ---: | ---: | ---: |
| Fenced fps / stale frames | 25.7 / 89 | 32.7 / 279 | — |
| Tick / publisher ingest / FIELD encode | 113.6 / 10.5 / 6.9 | 97.8 / 5.6 / 4.9 | 68.4 / 3.4 / 11.3 |
| Deformation / wall / pia encode | 2.83 / 5.87 / 0.13 | 2.44 / 2.58 / 0.08 | 3.90 / 6.81 / 0.23 |
| Deformation / wall / pia bytes | 519816 / 40368 / 33456 | 490752 / 16328 / 36784 | 303488 / 15176 / 41888 |
| Writer depth / wait / write | 3 / 136 / 3.98 | 0 / 2.09 / 2.00 | 0 / 0.32 / 1.36 |
| Relay wait / synchronous send | 0.01 / 0.23 | 9.68 / 0.22 | 22.64 / 0.25 |
| FIELD flush / deformation overlay / wall merge | 6.2 / 2.9 / 1.2 | 6.5 / 3.4 / 0.7 | 5.2 / 2.6 / 1.7 |
| Install / accepted surfaces (field build) | 70.1 / 31.4 (15.2) | 56.1 / 25.4 (13.5) | 62.9 / 18.4 (9.6) |
| Native deformation / sheets / cavity | 7.0 / 17.7 / 3.9 | 5.1 / 15.3 / 6.2 | 3.2 / 14.8 / 9.0 |
| Band worker / wall / weld / pia | 69.7 / 48 / 0 / 0 | 37.9 / 24.5 / 1.1 / 6.7 | 35.9 / 14.2 / 1.1 / 6.8 |
| Frame CPU / submit to fence | 8.6 / 109.4 | 6.8 / 60.5 | 71.9 / 59.1 |
| Long tasks (overlap install) / sampled GC ms total | 32 (18) / 174 | 24 (23) / 236 | 2 (2) / 5 |

Across the run 54 ticks skipped publication, 2,509 FIELD ticks coalesced, 1,311 FIELDs were
relayed and 232 band and 834 pose builds applied, none rejected as stale. No head cut rebuild
was observed. Body transport, films and liquid surface/floor took 0.3, 0.8 and 0.1 ms p95.
Record decode was 0.1 ms p95. The writer peaked at depth 19 and a 1,272 ms write.
For the two slow inputs, mailbox to tick took 58–100 ms, tick 30–68, effect to FIELD 6–143,
FIELD to apply 2–8, ready to frame start 74–77, frame CPU 5 and fence 10–12.
The last two rows of the table cover all frames/tasks during those waits, including unrelated work.

**Native displacement application**

In that baseline 983 head poses moved between one and 489 vertices per pose but scanned every sheet,
including both bone surfaces. The head pass took 13.44 s and the independent registered-surface
pass 11.23 s of 33.08 s installing views. The [native viewer](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#native-world-liquid-wounds-bodies-and-deforming-sheets-unit-d2)
now shares the numeric displacement keys between these passes, restores disappearing support and
visits head bins with a full normal stencil. Registered surfaces evaluate residuals on demand.
The native sheet test checks every float32 position and normal against a full pass across seams,
changes of support, inherited geometry and reset. The registered-surface test compares all displayed
attributes and bounds with the ordinary path through a changing rigid guard and removal ledger.

**Native publisher and pipe**

The baseline had a 19-frame writer queue during a 1.27 s binary write. A separate delivery
queue per native episode now supersedes only unsent snapshots, with one POSE and one cumulative
FIELD waiting at most. END drains both. A blocked writer test offers 101 poses and 100 fields,
then verifies both latest samples in publication order and the exact counts superseded.
Stable keyed columns now pass unchanged through ingest and encoding. A 60-revision test with
replacements, sparse updates, signed zeros, additions and erasures compares every record byte
with the full key join and checks that retained snapshots never change.

**Input accounting**

The original S5 archives have the first effect but no individual fenced hands. Every one
of the 47 / 59 unexplained inputs at 1440 / 1050 falls in these groups. The counts do not
retroactively credit any of them.

| S5 first evidence | 1440 | 1050 | What the original rule could miss |
| --- | ---: | ---: | --- |
| Accepted place | 15 | 18 | Placement had motion but no tool-state flag |
| Exchange | 14 | 14 | Withdrawn hand first visible after the next goal |
| Activate / deactivate | 4 | 2 | Accepted latch without an explicit tool-state flag |
| Apply, liquid changed | 2 | 2 | No liquid test |
| Apply, motion without removal or liquid | 2 | 4 | No motion test on apply |
| Hold / grasp with removal | 0 | 3 | Removal checked only on cutting goals |
| Grasp with motion, release | 0 | 2 | No visible motion or release established |
| Move with motion | 8 | 8 | No eligible fenced change established |
| Move or withdraw at zero reported displacement | 0 | 5 | Insertion or rotation unknown |
| Force-limited withdraw at zero displacement | 0 | 1 | No stationary cap test |
| Move and cancel without an effect at harvest | 2 | 0 | Key-up was read before final outcomes drained |

A2's first trace has the fences. All 50 unexplained inputs had an effect row. In their windows,
38 had only invisible hands (25 moves, five placements, four withdrawals, two exchanges, one
release, one liquid apply) and one move had no fence. The other 11 are meter candidates. Three
placements were visible, four exchanges first appeared after placement, one move was first
drawn after completion, one hold removed material and one hold and one apply moved without
removal. The baseline cannot distinguish a parked mesh from an off-screen tip or certify a
pending instrument's mesh. Some of these are real display misses even with perfect accounting.

The [native effect record](../episode-stream-contract.md#input-effect-evidence) now lets the meter
verify a pose retained through cancellation. A later move cannot supply the earlier input's effect.
Native placement and activation still require a changed, visible hand. A withdrawn exchange waits
for a matching visible mesh and expires at the next exchange. Any removal needs its own settled
wall and liquid needs a changed drawing. The end harvest waits for the terminal events. A cap
with motion, a hidden hand or a missing fence stays unexplained without evidence of another effect.

**Synchronous depth probes**

In the baseline 9.46 s of CPU profile samples had `firstSurfaceHit` on the stack.
Ten of the 32 long tasks in the slowest window overlapped no install or flush and were
dominated by depth probes. Most sampled intersections came through ordinary Three meshes.
The native-only [picking path](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#native-world-liquid-wounds-bodies-and-deforming-sheets-unit-d2)
now rejects runs of faces outside the ray and records the entire call as `native-surface-ray`.
The picking test compares the complete ordered hits, including coincident objects, after a
position change, an index change, a layer change and a custom raycast.

**Preparing the next wall during a fence**

In the 1440 baseline 221 of 232 worker builds had been queued. In 217 the previous install
had already returned on receipt. Queue wait for these 221 was 14.2 / 44.2 ms median / p95.
An experiment started the next native band during that interval and recorded
`queued-band-prefetch`. Newer demand counted as stale immediately. In the second short
run 142 of 157 such builds were superseded, taking 1,425 worker ms. Fourteen installed
builds could overlap at most 94 ms of queue time in total. One request has no separate
completion in the trace. The experiment was removed before confirmation. The newest
complete successor waits until admission as before. Superseded builds remain instrumented.

**Session teardown**

In the first follow-up the native run ended cleanly but the Sandbox restarted its idle
episode during the terminal harvest. The hidden session now clears the run intent when
stopping the last native episode and waits for the renderer to finish processing its endpoint
before teardown. This sends no pause command and changes no measured window or Reset.

**Registered surface follow-up**

In the first follow-up the CPU profile attributed 13.0 s to registered surfaces, including 6.1 s
in the rest sampler and its cell lookup. Caching all eight corners plus six weights per touched
vertex was a poor trade. On a 12,800-vertex sheet with 35,200 rows the raw pass went from 0.95
to 1.28 ms and the moving pass from 6.88 to 5.74 ms (median over 50 iterations). That cache was
discarded. The retained native path checks the per-view cache first, avoids enumerating two
large deformation dictionaries to establish that they differ and skips unused work on raw vertices.

**Late prefetch replies**

A delayed worker test reproduced a held slot left occupied after a newer result arrived
following admission. The successor inherits all pending native edits, and the superseded build
is now logged and its slot freed. The test compares the tile attributes, indices, visibility and
clip with a fresh installation before checking that another prefetch can start.

**Liquid in the second follow-up**

The second short run retained 31.5 mm³ of liquid after the return, where the first retained none.
In its lowest-FPS window (100–110 s, 21.1 FPS) all 54 long tasks overlapped installation. The
liquid and floor stage alone took 57.2 ms p95. The CPU profile attributed 6.1 s to the film
builder and its two probe helpers. Native tiled floors now probe the same cells before copying
triangle records for the coat. The complete wall still counts against the pre-existing limit,
the supported film still receives the whole floor and no filtered result is cached across ledgers.

**Indexed film corners**

The first full 1440 × 900 confirmation still spent 33.7 sampled CPU seconds in the wet coat,
9.8 in its decimal position key. The native reader now shares indexed corners within a tile
and computes that key once per vertex. A synthetic wet 8,450-triangle floor went from
43.4 ms to 19.8 ms (ten warm samples, upper median). The test compares the resulting colours,
normals, positions and attached cells with the ordinary full-floor reader.

**Repeat measurements**

All runs were hidden on the prepared Sandbox start at 40 Hz, seed 20261203, with the
episode latency trace and a renderer CPU profile. The Reset-only run omitted the CPU
profile. Commands use the [N2 protocol](15-native-real-time-defects-s4.md#the-session-programme-on-the-native-world-n2-december-14) with
`RESECTIONLAB_SANDBOX_WORLD=native`. The three short runs requested 120 s and
`--steps a,b,c,d,e,f,g,x`. Full runs requested 300 s without a step filter. No native
confirmation used the stale-source override. The harness's “unrecorded” label concerns
the separate `--record` option. The native recorder wrote the scene, baseline, commands and
final state for each full-programme episode. Replays used the exact extension from their respective
sessions. No digest was rebaselined.

All measurements are **indicative**. Load or swap remained above the quiet limits after
three retries. Compare individual costs with care. The shared solver changed between
iterations and the real controls reached different holds, liquid states and camera views.
Each programme followed the states the engine reached.

| 1440 × 900 short session | Baseline | First follow-up | Second follow-up |
| --- | ---: | ---: | ---: |
| Initial load / swap MiB | 5.61 / 3839 | 4.50 / 4752 | 3.21 / 4637 |
| Ingest / FIELD encode p95 ms | 3.83 / 4.11 | 1.34 / 2.07 | 0.97 / 1.67 |
| Deformation / wall encode p95 ms | 1.79 / 3.52 | 0.36 / 1.99 | 0.59 / 1.28 |
| Native deformation / sheets p95 ms | 4.2 / 15.2 | 0.2 / 0.7 | 0.2 / 1.0 |
| Registered surfaces / field build p95 ms | 22.7 / 11.1 | 14.1 / 2.4 | 11.3 / 2.0 |
| Total install / fence p95 ms | 51.3 / 52.3 | 21.5 / 27.1 | 66.0 / 32.2 |
| Depth probe sampled seconds | 9.46 | 12.73 | 1.08 |
| Completed FPS / lowest window | 35.33 / 25.7 | 45.61 / 26.4 | 38.77 / 21.1 |
| Matched p50 / p95 ms | 77 / 311 | 72 / 384 | 73 / 413 |
| Unexplained / inputs (none lost) | 50 / 110 | 32 / 95 | 6 / 99 |
| Stale / completed | 1035 / 4647 | 1640 / 5536 | 847 / 4981 |

The first follow-up replaced 26 POSEs and 14 FIELDs before writing. More work reached
the renderer, with 271 field deliveries and 114 installs in the 20–30 s window versus
201 and 86 before. Stale frames rose there from 279 to 382. The second run used the
faster probe, the registered-surface follow-up and the speculative build experiment.
It failed to form a hold but reached liquid. Only one long task was attributed to a probe.

**Full programmes before sharing film corners**

Both sizes missed the return to site A. Neither lost an input. The 1440 and 1050 runs
included four and five native episodes. All 11,945 and 11,509 ticks respectively were
joined to replay by episode and revision. All nine digests matched exactly.

| Measure | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Initial load / swap MiB | 6.52 / 3263 | 4.79 / 3760 |
| Replay initial load / swap MiB | 4.05 / 3752 | 4.36 / 3736 |
| Live tick p50 / p95 ms | 5.37 / 28.71 | 10.48 / 33.83 |
| Replay tick p50 / p95 ms | 4.79 / 25.53 | 9.62 / 30.15 |
| Simulation rate / worst window | 1.00 / 0.85 | 1.00 / 0.78 |
| FPS / worst window | 45.87 / 30.6 | 43.02 / 22.9 |
| Input p50 / p95 ms | 177.9 / 2033.2 | 75.9 / 835.8 |
| Unexplained / inputs | 88 / 251 | 17 / 213 |
| Stale / completed | 3009 / 13762 | 2948 / 12412 |
| Reset to visible ms | 855, 721 | 912, 699, 1062 |
| Renderer working set slope MiB/min | +160.98 | +84.30 |
| Liquid and floor p95 ms, session / worst FPS window | 28.2 / 58.3 | 28.6 / 48.6 |

Of the unexplained inputs, 60 / 8 had an off-screen tip, 24 / 5 a hidden mesh,
two / one no matching pose change, one / two a fence without the requested change,
one / zero no eligible fence and zero / one a mismatch between installed and accepted
hands. The 1440 low-FPS window had replay p95 21.37 ms and install p95 90.3 ms.
Its low-rate window had replay p95 42.88 ms, including soft mechanics p95 36.21 ms.
At 1050 the worst FPS window had replay p95 28.31 ms and install p95 67.4 ms.

**Ten warmed Resets**

At 1440 × 900, load 4.90 and swap 3760 MiB, `--reset-cycles 10` ran one warm-up and
ten identical cut and Reset cycles. The eleven checks each showed 600 initially empty
cells, zero removed sub-samples, no holds and the same baseline digest. Warm-up took
898 ms. Subsequent visible times in ms were 752, 780, 827, 819, 803, 741, 754, 781,
855 and 791. The median was 786 ms, maximum 855 ms. All twelve episodes were native.
The fixed cycles finished after 144 s. The separate full-session duration check reported
incomplete against the 300 s budget and the harness exited nonzero. These measurements
use the completed cycle rows only.

Total physical footprint grew from 4140.3 to 4173.2 MiB after warm-up (+32.9 MiB),
including renderer 2214 to 2236 MiB. Relative to cycle one, growth was 104.9 MiB.
The warm-up comparison is inside the 100 MiB target but that alternative starting
point is outside it. Renderer working-set slope was −86.78 MiB/min over 113.18 s,
shorter than the 120 s required for the memory gate.

**Final native confirmations**

The two hidden 300 s programmes used the same binary. The figures below use the
summariser's actual windows including probes. “NOT MEASURED” remains the recorded
status where a qualifying run was absent. The input counts follow the order applied,
superseded, cancelled, refused, no effect by law, unexplained and lost. The linearly interpolated raw tick
percentiles pool every tick across the recorded episodes. The rate report instead
aggregates one-second summaries. The replay columns cover the same revisions unpaced.

| Measure | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Initial load / swap MiB | 8.17 / 3696 | 9.29 / 3680 |
| Replay initial load / swap MiB | 6.43 / 3656 | 5.73 / 3616 |
| Episodes / replayed ticks | 5 / 11903 | 4 / 12559 |
| Programme | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ / resets 3/3 / hold brain_retractor · FAIL | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ / resets 2/3 / hold brain_retractor · FAIL |
| Session ticks/s / rate / minimum rate | 40.06 / 1 / 0.73 · FAIL | 40.05 / 1 / 0.8 · FAIL |
| Live p50 / p95 ms, raw ticks | 11.63 / 37.21 | 4.93 / 33.56 |
| Live p95 ms, rate summaries | 53.58 | 54.03 |
| Replay p50 / p95 ms | 11.34 / 33.8 | 4.52 / 30.07 |
| Owed ticks p95 / max / slope per min | 128 / 153 / 5.49 · FAIL | 48 / 192 / 5.25 · FAIL |
| Completed FPS / worst | 41.26 / 23.2 · FAIL | 40.57 / 28.7 · FAIL |
| Input p50 / p95 / max ms | 77.8 / 1271.3 / 3432.7 · FAIL | 89.8 / 753 / 3406.8 · FAIL |
| Input counts | 145 / 4 / 39 / 2 / 4 / 15 / 0 · FAIL | 181 / 3 / 44 / 1 / 3 / 17 / 0 · FAIL |
| Stale / completed | 3297 / 12321 · FAIL | 2577 / 12796 · FAIL |
| MiB/min renderer / GPU / main / sidecar | 74.68 / 0.57 / 9.44 / 11.67 · FAIL | -2.17 / -35.67 / -9.39 / -8.92 · NOT MEASURED |
| Removal / hold / liquid / further cut | PASS / PASS / PASS / NOT MEASURED | PASS / PASS / PASS / NOT MEASURED |
| Reset baseline and visible times in ms | 817, 766, 1099 · PASS | 869, 790 · PASS |

**Reading the misses**

Each final episode reached a clean stop. Both runs used the native writer and matched the
recorded digest exactly for each episode. A health ping after teardown logged “Local research
engine is not running” after saving the results. No extra idle episode started. The 1440 run
missed site A by 3.6 and 8.2 mm on its two returns. At 1050 those distances were 3.6 and 6.0 mm.
The second size reached two of the three scheduled Resets. A return cut was not assessed at
either size. The three completed Resets at 1440 and two at 1050 each passed the baseline check.

Every one of the 15 / 17 unexplained inputs had an engine effect. None were lost or silently
credited as superseded. The counts below are by the last unmet condition in the frame matcher.

| Missing visible evidence | 1440 | 1050 |
| --- | ---: | ---: |
| Placement with tip off screen | 6 | 8 |
| Mesh hidden on move | 2 | 2 |
| Mesh hidden on activation, deactivation or release | 3 | 3 |
| Mesh hidden on withdrawal | 1 | 0 |
| Mounted instrument did not agree with the accepted placement | 1 | 1 |
| Apply with `NOT_YET_NATIVE` and motion below 0.001 mm | 1 | 1 |
| Accepted move with zero reported displacement and no qualifying pose change | 1 | 2 |

The first five rows are display misses under the visibility rule. The last two have no
demonstrable visible response. A motion flag without a visible change and a zero displacement
without an explicit disposition both stay unexplained.

At 1440 the slowest eight matches comprised four exchanges, three moves and a withdrawal.
For all seven exchanges and moves, every earlier eligible frame had a hidden mesh or an
off-screen tip. Before the 3,433 ms withdrawal there were 134 visible frames following an
initial force limit. First POSE publication took at most 1.1 ms after the effect, yet reaching
the pose that was visibly drawn took up to 3,363 ms. At 1050 the slowest ten matches were
two withdrawals, two exchanges and six removals. The 3,407 ms withdrawal began at a force
limit, with 196 intervening visible frames. The exchanges waited for visibility. For the
removals, the longest consumption-to-effect interval was 1,864 ms and the longest
effect-to-FIELD interval 846 ms. FIELD to apply took at most 4.1 ms in that group.

The publisher coalesced 5,329 / 6,315 FIELD ticks and skipped one publication per size.
The writer superseded 37 / 95 unsent POSEs and 6 / 15 FIELDs. No completed band was
superseded in either final session. The native head sheet, body and wet-film stages run on
the renderer thread. Head, pia, wall and weld entries in the band row refer to worker
phases. A missing phase cannot be timed. The final wet stage reached 20.8 / 19.3 ms p95
after the earlier 28.2 / 28.6 ms. Changing workloads preclude attributing that entire
difference to corner sharing.

In the 1440 hold window at 110–120 s both sides missed their budgets. Replay p95
was 40.06 ms, with soft mechanics at 23.13 ms. Viewer installation took 52 ms,
including the wet stage at 30.5 ms, and submission to fence took 70.1 ms. At 280–290 s,
the most stale window, 266 FIELD deliveries led to 120 viewer installs. Worker p95
was 36 ms and replay p95 39.55 ms. Neither the newest complete field nor its fence
could routinely finish within a 25 ms interval.

At 1050 the lowest-FPS window (210–220 s) was display limited. Replay p95 was
19.10 ms but the band worker took 82.8 ms, the view waited 138.5 ms and submission
to fence took 36.8 ms. At 60–70 s, the most stale window, 290 FIELD deliveries and
76 viewer installs coincided with a 50.4 ms fence p95. Replay p95 was 27.37 ms.
The slowest simulation window (250–260 s) was engine limited, with replay p95
63.07 ms and contact p95 42.26 ms. Further work on visible response needs to
distinguish hand visibility and contact-limited motion from waiting for the
complete wall and film. Faster binary writes alone cannot address those delays.

**Per-stage record**

The first window is the lowest FPS and the second has the most stale frames. Slow inputs
combine the intervals of the slowest 5% of matched inputs, counting a shared interval
once. Durations are p95 ms at each stage, including the main-to-renderer wait, and
are not additive. The stage tables use nearest-rank percentiles. For each named field the five values are encode ms, wire bytes,
decode ms, merge ms and overlay ms. A dash means no sample. Rounded zero denotes
work below the tracing resolution. Counts use each stage's own clock, so receipt or
installation can cross a window boundary. Viewer installs include pose-only reapplications.
The synchronous send includes Electron's clone cost. Long-task attribution uses the
largest overlapping measured stage, then the sampled stack. GC is sampled total ms.

**Baseline including per-field wire costs**

| Stage | Session | hold 30–40 s | hold 20–30 s | Slow inputs |
| --- | ---: | ---: | ---: | ---: |
| Publisher samples / skipped / waiting for ack | 5271 / 54 / 2509 | 187 / 0 / 76 | 206 / 0 / 0 | 23 / 0 / 12 |
| FIELD built / relayed / received / viewer installs | 1436 / 1311 / 1307 / 1010 | 111 / 87 / 86 / 64 | 206 / 200 / 201 / 86 | 11 / 12 / 12 / 6 |
| Tick / publisher ingest / FIELD encode | 52.75 / 3.83 / 4.11 | 113.6 / 10.49 / 6.88 | 97.79 / 5.57 / 4.86 | 68.39 / 3.42 / 11.33 |
| FIELD bytes / pending / mailbox depth | 532224 / 2 / 0 | 564392 / 7 / 0 | 519504 / 2 / 0 | 361040 / 1 / 0 |
| Writer depth / wait / write | 0 / 0.65 / 0.53 | 3 / 136.08 / 3.98 | 0 / 2.09 / 2.0 | 0 / 0.32 / 1.35 |
| Relay wait / send / main receipt to renderer | 0.01 / 0.15 / 46.17 | 0.01 / 0.23 / 47.8 | 9.68 / 0.22 / 43.63 | 22.64 / 0.25 / 109.88 |
| FIELD flush / view queue | 5.4 / 65.1 | 6.2 / 44.8 | 6.5 / 43.4 | 5.2 / 23.3 |
| Install / accepted surfaces / field build | 51.3 / 22.7 / 11.1 | 70.1 / 31.4 / 15.2 | 56.1 / 25.4 / 13.5 | 62.9 / 18.4 / 9.6 |
| Native deformation / sheets / cavity | 4.2 / 15.2 / 4.7 | 7 / 17.7 / 3.9 | 5.1 / 15.3 / 6.2 | 3.2 / 14.8 / 9 |
| Body pose / films / liquid record / floor | 0.3 / 0.8 / 0.1 / 0.1 | 0.5 / 1.1 / 0.1 / 0.2 | 0.5 / 0.5 / 0.1 / 0.1 | 0.3 / 0.2 / 0.1 / 0.1 |
| Shared pia / wall rows / depth probe | 1.6 / 2.2 / — | 1.4 / 3.2 / — | 1.4 / 3.2 / — | 1.5 / 1.3 / — |
| Band / superseded / reposed / speculative (counts) | 232 / 0 / 834 / 0 | 32 / 0 / 32 / 0 | 86 / 0 / 10 / 0 | 6 / 0 / 2 / 0 |
| Band / wall / weld / head / pia / tissue | 86.1 / 44.2 / 4.8 / — / 22.9 / 11.8 | 69.7 / 48 / 0 / — / 0 / 9.0 | 37.9 / 24.5 / 1.1 / — / 6.7 / 7.3 | 35.9 / 14.2 / 1.1 / — / 6.8 / 7.2 |
| Frame CPU / submit to fence | 5.9 / 52.3 | 8.6 / 109.4 | 6.8 / 60.5 | 71.9 / 59.1 |
| Long tasks / install / probe / sampled GC ms | 221 / 73 / 46 / 1010 | 32 / 18 / 10 / 174 | 24 / 23 / 0 / 236 | 2 / 2 / 0 / 5 |
| sourcePialBoundaryV1 | 0.09 / 52880 / 0.1 / 0.1 / 0 | 0.13 / 33456 / 0.1 / 0 / 0 | 0.08 / 36784 / 0.1 / 0.1 / 0 | 0.23 / 41888 / 0.1 / 0.1 / 0 |
| removed | 0.32 / 56 / 0.1 / 0.1 / 0 | — | 0.07 / 56 / 0 / 0 / 0 | 0.08 / 56 / 0 / 0 / 0 |
| moved | — | — | — | — |
| deformation | 1.79 / 519816 / 0.1 / 0.1 / 2.3 | 2.83 / 519816 / 0.1 / 0.2 / 2.9 | 2.44 / 490752 / 0.1 / 0.1 / 3.4 | 3.89 / 303488 / 0.3 / 0.2 / 2.6 |
| fluid | 0.01 / 48 / 0 / 0 / 0 | — | — | — |
| materialBoundaryV1 | 3.52 / 28136 / 0.1 / 0.8 / 0 | 5.87 / 40368 / 0.1 / 1.2 / 0 | 2.57 / 16328 / 0.1 / 0.7 / 0 | 6.81 / 15176 / 0.1 / 1.7 / 0 |
| fluidSpeciesV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| woundsV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| coagulationV1 | 0.02 / 48 / 0 / 0.1 / 0.1 | — | — | — |
| rigidBodies | 0.08 / 264 / 0.1 / 0.1 / 0 | — | 0.05 / 264 / 0 / 0 / 0 | — |
| detachedCells | 1.13 / 112 / 0 / 0 / 0 | — | 1.13 / 96 / 0 / 0 / 0 | — |
| temperatureV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |


**1440 × 900**

| Stage | Session | hold 110–120 s | hold 280–290 s | Slow inputs |
| --- | ---: | ---: | ---: | ---: |
| Publisher samples / skipped / waiting for ack | 11912 / 1 / 5329 | 290 / 0 / 34 | 300 / 0 / 35 | 465 / 0 / 260 |
| FIELD built / relayed / received / viewer installs | 4960 / 4827 / 4823 / 3269 | 256 / 232 / 232 / 56 | 265 / 265 / 266 / 120 | 205 / 205 / 207 / 217 |
| Tick / publisher ingest / FIELD encode | 37.22 / 1.22 / 1.79 | 47.07 / 1.89 / 2.25 | 48.74 / 1.41 / 2.51 | 19.49 / 0.85 / 0.32 |
| FIELD bytes / pending / mailbox depth | 594784 / 1 / 0 | 591088 / 2 / 0 | 599784 / 1 / 0 | 362304 / 1 / 0 |
| Writer depth / wait / write | 0 / 0.13 / 0.29 | 0 / 0.17 / 0.46 | 0 / 0.24 / 0.49 | 0 / 0.11 / 0.21 |
| Relay wait / send / main receipt to renderer | 0.01 / 0.17 / 22.92 | 14.06 / 0.21 / 70.55 | 0.01 / 0.22 / 21.31 | 0.0 / 0.13 / 4.74 |
| FIELD flush / view queue | 5.5 / 45.9 | 9.3 / 35.4 | 4.5 / 35.4 | 3.9 / 27.6 |
| Install / accepted surfaces / field build | 39.1 / 12.2 / 2.5 | 52 / 12.3 / 2.6 | 21.4 / 12.9 / 2.6 | 14.5 / 8.6 / 1.4 |
| Native deformation / sheets / cavity | 0.3 / 0.9 / 4.6 | 0.3 / 0.5 / 35.2 | 0.3 / 0.3 / 3.6 | 0.2 / 0.6 / 0.7 |
| Body pose / films / liquid record / floor | 0.1 / 0.5 / 2.9 / 20.8 | 0.2 / 0.5 / 3.2 / 30.5 | 0.1 / 0.6 / 0.1 / 0.1 | 0.1 / — / 2.6 / 0.2 |
| Shared pia / wall rows / depth probe | 1.3 / 0.7 / 17.2 | 1.4 / 3.6 / — | 1.1 / 0.3 / — | 1.1 / 0 / — |
| Band / superseded / reposed / speculative (counts) | 834 / 0 / 2605 / 0 | 48 / 0 / 8 / 0 | 110 / 0 / 11 / 0 | 0 / 0 / 209 / 0 |
| Band / wall / weld / head / pia / tissue | 42.3 / 24.0 / 2.4 / — / 12.7 / 7.4 | 40.3 / 29.6 / 0 / — / 0 / 8.5 | 36 / 25.6 / 0 / — / 0 / 6.2 | — / — / — / — / — / — |
| Frame CPU / submit to fence | 4.5 / 32.5 | 25.8 / 70.1 | 4.4 / 34.5 | 3.8 / 27.4 |
| Long tasks / install / probe / sampled GC ms | 64 / 27 / 8 / 3776 | 18 / 18 / 0 / 246 | 1 / 1 / 0 / 220 | 0 / 0 / 0 / 107 |
| sourcePialBoundaryV1 | 0.08 / 47280 / 0.1 / 0.1 / 0 | 0.04 / 40960 / 0 / 0 / 0 | 0.05 / 36992 / 0 / 0 / 0 | 0.06 / 32672 / 0 / 0 / 0 |
| removed | 0.09 / 2448 / 0 / 0.1 / 0.1 | — | — | — |
| moved | — | — | — | — |
| deformation | 0.43 / 575336 / 0.1 / 0.1 / 1.9 | 0.23 / 573128 / 0.2 / 0.2 / 2.1 | 0.22 / 575336 / 0.1 / 0.1 / 2.7 | 0.13 / 328768 / 0.1 / 0.1 / 1.2 |
| fluid | 0.09 / 1056 / 0 / 0 / 0.1 | 0.15 / 1080 / 0 / 0.1 / 0.1 | — | 0.03 / 928 / 0 / 0 / 0.1 |
| materialBoundaryV1 | 1.6 / 13584 / 0.1 / 0.7 / 0 | 1.68 / 14888 / 0.1 / 0.7 / 0 | 2.24 / 13736 / 0.1 / 0.8 / 0 | — |
| fluidSpeciesV1 | 0.06 / 2400 / 0 / 0 / 0 | 0.11 / 2456 / 0 / 0 / 0 | — | 0.02 / 2096 / 0 / 0 / 0 |
| woundsV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| coagulationV1 | 0.13 / 4080 / 0.1 / 0.1 / 0 | — | — | — |
| rigidBodies | 0.05 / 1024 / 0 / 0 / 0 | — | — | — |
| detachedCells | 0.05 / 224 / 0 / 0.1 / 0.1 | — | — | — |
| temperatureV1 | 0.09 / 9456 / 0 / 0 / 0 | — | — | — |


**1050 × 720**

| Stage | Session | bipolar 210–220 s | hold-cut 60–70 s | Slow inputs |
| --- | ---: | ---: | ---: | ---: |
| Publisher samples / skipped / waiting for ack | 12568 / 1 / 6315 | 402 / 0 / 267 | 401 / 0 / 71 | 517 / 0 / 286 |
| FIELD built / relayed / received / viewer installs | 4731 / 4501 / 4498 / 3441 | 135 / 131 / 132 / 108 | 330 / 290 / 290 / 76 | 231 / 220 / 220 / 185 |
| Tick / publisher ingest / FIELD encode | 33.57 / 1.18 / 1.84 | 22.21 / 0.98 / 1.45 | 29.18 / 2.37 / 2.02 | 35.68 / 1.25 / 1.97 |
| FIELD bytes / pending / mailbox depth | 548792 / 1 / 0 | 291368 / 2 / 0 | 512184 / 3 / 0 | 404832 / 1 / 0 |
| Writer depth / wait / write | 0 / 0.14 / 0.26 | 1 / 0.21 / 0.19 | 0 / 0.14 / 0.3 | 0 / 0.11 / 0.26 |
| Relay wait / send / main receipt to renderer | 0.01 / 0.14 / 35.27 | 0.01 / 0.11 / 33.26 | 0.01 / 0.19 / 71.55 | 0.01 / 0.13 / 43.95 |
| FIELD flush / view queue | 5.9 / 53.5 | 4.8 / 138.5 | 3.7 / 53.7 | 6.8 / 75.3 |
| Install / accepted surfaces / field build | 33.3 / 10.6 / 2.2 | 27.4 / 8.1 / 1.1 | 37.1 / 12.3 / 2.1 | 32.1 / 9.5 / 1.5 |
| Native deformation / sheets / cavity | 0.2 / 1 / 10.8 | 0.2 / 0.7 / 13.6 | 0.2 / 0.6 / 6.3 | 0.2 / 1 / 17.4 |
| Body pose / films / liquid record / floor | 0.1 / 0.6 / 4.1 / 19.3 | 0.1 / 0.2 / 1.5 / 12.7 | 0.2 / 0.2 / 0.1 / 0.1 | 0.1 / 0.4 / 4.2 / 14 |
| Shared pia / wall rows / depth probe | 1.3 / 1.4 / 17.4 | 1.3 / 1.9 / 14.1 | 1.2 / 1.4 / 13.8 | 1.3 / 2.4 / 16.2 |
| Band / superseded / reposed / speculative (counts) | 527 / 0 / 2805 / 0 | 8 / 0 / 100 / 0 | 54 / 0 / 25 / 0 | 18 / 0 / 178 / 0 |
| Band / wall / weld / head / pia / tissue | 60.4 / 27.9 / 6.4 / 14.7 / 25.9 / 7.0 | 82.8 / 35.0 / 5.7 / — / 26.2 / 8.2 | 26.5 / 18.9 / 0.9 / — / 3 / 5.9 | 68.3 / 25.8 / 9.3 / — / 34.5 / 9.8 |
| Frame CPU / submit to fence | 21.8 / 33.9 | 23.2 / 36.8 | 36.8 / 50.4 | 22.6 / 34.7 |
| Long tasks / install / probe / sampled GC ms | 66 / 35 / 2 / 4037 | 0 / 0 / 0 / 160 | 1 / 1 / 0 / 124 | 5 / 5 / 0 / 111 |
| sourcePialBoundaryV1 | 0.07 / 41888 / 0.1 / 0.1 / 0 | 0.05 / 40784 / 0.1 / 0.1 / 0 | 0.06 / 41568 / 0.1 / 0.1 / 0 | 0.07 / 40160 / 0.1 / 0.1 / 0 |
| removed | 0.09 / 56 / 0 / 0.1 / 0.1 | — | 0.09 / 56 / 0 / 0.1 / 0 | 0.07 / 56 / 0.1 / 0 / 0 |
| moved | — | — | — | — |
| deformation | 0.53 / 508840 / 0.1 / 0.1 / 1.7 | 0.14 / 235840 / 0.1 / 0.1 / 0.9 | 0.89 / 480056 / 0.1 / 0.1 / 1.7 | 0.23 / 348144 / 0.1 / 0.1 / 1.4 |
| fluid | 0.12 / 2016 / 0.1 / 0.1 / 0.1 | 0.09 / 1992 / 0.1 / 0.1 / 0.1 | — | 0.11 / 2152 / 0 / 0.1 / 0.1 |
| materialBoundaryV1 | 1.56 / 14448 / 0 / 0.7 / 0 | 1.57 / 14160 / 0 / 0.6 / 0 | 1.13 / 13448 / 0 / 0.6 / 0 | 2.06 / 13448 / 0 / 0.7 / 0 |
| fluidSpeciesV1 | 0.09 / 4640 / 0 / 0.1 / 0.1 | 0.08 / 4584 / 0 / 0.1 / 0.1 | — | 0.09 / 4952 / 0 / 0.1 / 0.1 |
| woundsV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| coagulationV1 | 0.16 / 3768 / 0.2 / 0.1 / 0.1 | — | — | — |
| rigidBodies | 0.05 / 264 / 0 / 0.1 / 0 | — | 0.04 / 264 / 0 / 0 / 0 | — |
| detachedCells | 0.53 / 688 / 0.1 / 0 / 0.1 | — | 0.03 / 64 / 0 / 0 / 0 | — |
| temperatureV1 | 0.13 / 8728 / 0 / 0 / 0 | — | — | — |

**Reproduction and scope**

The hidden session summaries, retry logs, individual input classifications and live-to-replay
joins are in `testcases/outputs/sandbox-20261214/a2/`. The run names are `baseline`,
`local`, `ray`, `final1440` and `final1050` (before corner sharing), `resets`, then `coat1440`
and `coat1050` (final). The corresponding trace and profile in `runs/`, engine recordings in
`recordings/`, per-tick reports in `replays/` and build snapshots in `ext/` are under
`qc/sandbox-20261214/a2/` on the owner's data drive. Reproduction on the matching native
build uses `scripts/native_tick_trace.py RECORDING --out R.json --replay` for each episode.
Load, swap and process working sets are properties of the measurement machine. The renderer
slope includes profiling and retained evidence. It does not by itself identify a leak.

The Python-engine episode keeps its FIFO and normal acknowledgement. Native display paths
require the native view or record, and the meter's new matches require the native engine.
The shared unchanged-key branch is covered by byte comparisons with a fresh join. The
viewer checks compare geometry, shading attributes, clip, picks and film attachments.
The full desktop checks passed 457 main-process, 1,059 renderer and 788 viewer tests.
The native episode, world and stream checks passed 62 tests. TypeScript and Vite built
successfully. These are software checks on a research prototype.

##### Native FIELD delivery and visible response, A3 (December 15)

Hidden PTNT_9458, 1440 × 900, seed 20261203, 120 s requested, steps a–g and x.
All runs here are indicative. Use the one-minute load and swap in each row for all
measurements with that run name. The programme missed removal at B in all three runs.
The return failed in first. None qualifies.

| Run | Load start → end | Swap MiB start → end | Matched / inputs | p50 / p95 ms | Stale / fenced | Older wall at POSE / compared | Worst 10 s FPS |
| --- | --- | --- | --- | --- | --- | --- | --- |
| before | 2.32 → 3.87 | 1965 → 1965 | 94 / 128 | 79.5 / 900.6 | 801 / 4952 | 569 / 4951 | 23.3 |
| first | 6.18 → 3.21 | 1957 → 1957 | 89 / 126 | 75.4 / 557.5 | 402 / 5497 | 438 / 5496 | 32.8 |
| second | 2.96 → 3.31 | 1941 → 1941 | 93 / 126 | 90.2 / 557.6 | 396 / 5063 | 675 / 5062 | 28.4 |

With an uninterrupted stream of superseding cuts the accepted wall could reach a
fence but already owe another edit. The first covering publication took 2.5 ms p95
for cuts before, the gap to the settled sample 1090.5 ms. With [one outstanding
sample](../episode-stream-contract.md#preparation-and-reader-backpressure), the same
spans were 71.1 and 0 ms. First-run exchanges still waited for insertion and
projection into view. The longest exchange mounted the right mesh at 96 ms, inserted
at 181 ms and entered view at 1220 ms. The camera, placements, goal speeds,
physics, liquid and visibility criteria are unchanged. The new wall check compares
the native wall revision at the drawn POSE even before FIELD receipt. It detected
9 older walls without a stale marker before, 286 in first and 503 in second.
Both checks fail. Backpressure alone shifts some waiting upstream.

Second keeps the wet coat program and shares interpolation work within each
native FIELD. Wall pose across all traced updates took 6.5/7.8 ms vs 13.5/15.2
before. Profile samples in getProgramInfoLog fell from 5938 to 223 ms total.
Of the five slowest visible responses, four were exchanges. For the slowest,
six candidate frames had a hidden mesh and 27 an offscreen tip. Match p95
still fails. There were four unexplained inputs and none lost. The worst
window ran at 30.29 ticks/s. A further experiment could build surfaces in
parallel with tick publication, keyed to the corresponding POSE, and test
a visible approach with the operators. Neither hiding a wall mismatch nor
counting an unseen tip would answer these gates.

The session summarizer reads the adjacent latency trace. Values below are nearest-rank
p50/p95 ms per winning input, including waits for later POSE or FIELD. Class n is
the number of responses. Encode is within publication, worker and install overlap
other spans, and missing timings have no value. Small negative cross-clock spans
are alignment error. Each row uses the machine readings above.

| Run, class, n | Intent | IPC | Mailbox | Tick | Effect | First publish | Later FIELD | Later POSE | Encode | Pipe | Relay | Apply or admit | Worker | Install | Ready to frame | Submit | Fence | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| before move 53 | 3.1/138.6 | -1.4/0.1 | 10.4/25.4 | 5.5/21.8 | 0/0 | -0.7/0.1 | — | 0/399.2 | 0.1/0.1 | 1.9/2.8 | 0.3/5.9 | 0.1/0.2 | — | — | 6.5/20.5 | 3.4/22 | 21.9/47.4 | 62.8/459.3 |
| before cut 13 | 16.4/91.4 | -0.8/-0.1 | 11.3/84.2 | 30.9/68.7 | 0/0 | 1.3/2.5 | 107.0/1090.5 | — | 0.9/1.4 | 1.4/2.6 | 0.3/89.3 | 2.2/4.6 | 10.9/59.4 | 49.8/53.5 | 81.1/177.2 | 21.9/55.1 | 20.9/27.2 | 375.2/1371.9 |
| before exchange 6 | 0/0 | -1.4/-0.4 | 13.9/21.2 | 3/4.2 | 0/0 | -0.9/0.5 | — | 528.3/1174.2 | 0.0/0.1 | 1.6/2.7 | 0.1/1.7 | 0.1/0.2 | — | — | 8.4/21.4 | 11.1/12.1 | 21.5/36.6 | 584.7/1239.8 |
| before place 9 | 0/0 | -1.1/-0.2 | 18.6/25.9 | 3/6.0 | 0/0 | -0.7/0.5 | — | 0/29.4 | 0.0/0.1 | 1.6/3.0 | 1.1/5.3 | 0.1/0.2 | — | — | 8/22.1 | 4.5/12.1 | 21.5/24.1 | 68/80.9 |
| before withdraw 11 | 0/0 | -1.3/-0.3 | 30.3/102.4 | 14/99.4 | 0/0 | -0.4/0.2 | — | 0/45.8 | 0.1/0.1 | 1.8/3.0 | 0.8/17.8 | 0.1/0.2 | — | — | 2.9/51.5 | 3.4/22.9 | 22/64.2 | 149.8/296.2 |
| before hold 1 | 0.4/0.4 | -0.8/-0.8 | 36.4/36.4 | 17.7/17.7 | 20.9/20.9 | 1.9/1.9 | 254.7/254.7 | — | 0.5/0.5 | 1.1/1.1 | 0.2/0.2 | 0.7/0.7 | — | 24.2/24.2 | 97.2/97.2 | 3.5/3.5 | 20.9/20.9 | 454.8/454.8 |
| before irrigate 1 | 0.3/0.3 | -1.1/-1.1 | 25.6/25.6 | 9.2/9.2 | 0/0 | 31.9/31.9 | 0/0 | — | 0.4/0.4 | 1.5/1.5 | 1.4/1.4 | 4.9/4.9 | — | 46.3/46.3 | 50.5/50.5 | 25.9/25.9 | 21.9/21.9 | 172/172 |
| before all 94 | 0.4/65.7 | -1.3/0.0 | 12.8/84.2 | 6.0/68.7 | 0/0 | -0.6/2.0 | 107.0/1090.5 | 0/551.8 | 0.1/0.9 | 1.7/2.9 | 0.3/7.1 | 0.1/3.6 | 10.9/59.4 | 46.3/53.5 | 8.4/140.4 | 3.6/45.4 | 21.5/43.2 | 79.5/900.6 |
| first move 55 | 6.5/43.7 | -1.4/-0.0 | 7.3/27.1 | 3.9/22.0 | 0/0 | -0.8/0.1 | — | 0/405.5 | 0.1/0.1 | 1.9/3.0 | 0.2/6.3 | 0.1/0.2 | — | — | 10.1/21.6 | 3.3/6 | 20.9/31.7 | 68.5/460.5 |
| first cut 8 | 0.9/94.5 | -0.9/-0.0 | 19.3/69.0 | 23.3/46.8 | 0/0 | 35.4/71.1 | 0/0 | — | 1.5/1.9 | 0.8/2.5 | 0.7/4.7 | 1.7/3.6 | 21.9/87.2 | 30.1/47 | 61.7/126.3 | 4.5/52.2 | 20.3/21.6 | 213.1/307.9 |
| first exchange 6 | 0/0 | -1.4/-0.4 | 14.8/26.7 | 2.9/4.5 | 0/0 | -0.8/0.6 | — | 501.9/1175.9 | 0.1/0.1 | 1.6/8.4 | 0.1/8.7 | 0.1/0.1 | — | — | 11.9/19.4 | 4.2/12.6 | 20.9/22.5 | 557.5/1243 |
| first place 8 | 0/0 | -1.2/-0.3 | 20.6/28.3 | 2.9/5.5 | 0/0 | -0.7/0.4 | — | 0/25.0 | 0.0/0.1 | 1.5/2.9 | 0.2/16.8 | 0.1/0.2 | — | — | 6/19.4 | 3.6/12.6 | 20.7/27.5 | 61.5/86.4 |
| first withdraw 10 | 0/0 | -1.3/-0.4 | 15.6/99.7 | 6.7/98.6 | 0/0 | -0.5/0.1 | — | 0/29.7 | 0.1/0.1 | 1.6/2.9 | 0.1/12.7 | 0/0.1 | — | — | 7/24.1 | 3.2/3.7 | 21.5/45.8 | 75.4/237.8 |
| first hold 1 | 0.4/0.4 | -0.8/-0.8 | 8.5/8.5 | 39.1/39.1 | 0/0 | 1.9/1.9 | 0/0 | — | 1.2/1.2 | 1.2/1.2 | 0.6/0.6 | 1.4/1.4 | 38.2/38.2 | 26.1/26.1 | 66.8/66.8 | 4.3/4.3 | 21.3/21.3 | 144.6/144.6 |
| first irrigate 1 | 1.1/1.1 | -1.1/-1.1 | 1.9/1.9 | 4.9/4.9 | 0/0 | 34.5/34.5 | 0/0 | — | 0.2/0.2 | 2.2/2.2 | 3.5/3.5 | 3.7/3.7 | — | 48.9/48.9 | 53.8/53.8 | 26.4/26.4 | 21.9/21.9 | 152.7/152.7 |
| first all 89 | 0.3/42.3 | -1.2/-0.0 | 12.1/48.1 | 4.9/38.6 | 0/0 | -0.6/35.4 | 0/0 | 0/505.6 | 0.1/1.5 | 1.7/3.0 | 0.2/7.7 | 0.1/2.1 | 28.7/87.2 | 30.1/48.9 | 10.6/66.8 | 3.4/12.6 | 20.9/34.6 | 75.4/557.5 |
| second move 54 | 3.5/60.4 | 1.0/1.4 | 10.2/26.6 | 6.2/42.5 | 0/0 | 1.1/1.8 | — | 0/398.2 | 0.1/0.1 | -0.5/0.1 | 0.2/14.8 | 0.1/0.2 | — | — | 7.3/41.6 | 3.3/4.5 | 21.7/49.5 | 81.4/467.3 |
| second cut 13 | 1.1/80 | 0.7/1.3 | 29.6/72.1 | 28.9/83.9 | 0/0 | 86.1/245.3 | 0/0 | — | 1.5/2.4 | -0.2/0.1 | 0.4/3.7 | 2/11.5 | 43.3/72.4 | 41.3/63 | 76.4/121.5 | 39.7/69.6 | 20.9/25.1 | 308.6/503.7 |
| second exchange 6 | 0/0 | 0.8/1.4 | 11.6/20.4 | 3.5/4.4 | 0/0 | 0.9/1.6 | — | 502.0/1145.2 | 0.0/0.1 | -0.6/0.1 | 1.6/19.3 | 0.1/0.2 | — | — | 2.6/19.7 | 4.1/12.7 | 21.4/45.9 | 557.6/1232.5 |
| second place 8 | 0/0 | 0.7/1.4 | 16.0/32.1 | 1.6/6.2 | 0/0 | 0.8/1.3 | — | 0/20.8 | 0.0/0.1 | -0.5/0.1 | 1.2/15.7 | 0.1/0.2 | — | — | 5.6/18.7 | 3.3/12.7 | 21/41.9 | 63.2/77.4 |
| second withdraw 10 | 0/0 | 0.8/1.4 | 4.3/28.4 | 8.0/35.8 | 0/0 | 1.2/1.5 | — | 0/35.3 | 0.0/0.1 | -0.4/-0.1 | 0.1/5.8 | 0/0.2 | — | — | 8.7/20.4 | 3.1/4.4 | 20.6/52.6 | 56.2/133.1 |
| second hold 1 | 0.4/0.4 | 0.6/0.6 | 0.8/0.8 | 11.6/11.6 | 16.8/16.8 | 36.0/36.0 | 0/0 | — | 1.2/1.2 | -0.2/-0.2 | 0.2/0.2 | 1.4/1.4 | 19.9/19.9 | 21.6/21.6 | 43.8/43.8 | 3.7/3.7 | 15.3/15.3 | 130.3/130.3 |
| second irrigate 1 | 1.2/1.2 | 0.8/0.8 | 8.9/8.9 | 10.2/10.2 | 0/0 | 77.6/77.6 | 0/0 | — | 0.2/0.2 | -0.4/-0.4 | 0.3/0.3 | 2.9/2.9 | — | 45.6/45.6 | 53.2/53.2 | 24.4/24.4 | 22.1/22.1 | 201.1/201.1 |
| second all 93 | 0.3/59 | 0.9/1.4 | 12.0/41.5 | 6.5/45.7 | 0/0 | 1.2/116.9 | 0/0 | 0/506.6 | 0.1/1.9 | -0.5/0.1 | 0.3/15.0 | 0.1/4.2 | 35.1/72.4 | 41.3/63 | 12.9/81.4 | 3.4/46.1 | 21.5/45.9 | 90.2/557.6 |

**Deep contact.** The earlier V5 commands and load readings were unavailable.
In a new hidden 1440 × 900 comparison the same steering script advanced at
1.5 mm/s into the last of three cuts for a 12 s window and continued for
a separate instrumented sample. The baseline Vite build read the two viewer
modules from d1fee395. Both builds used the same native binary and FIELD rule.
No pass, surface, material detail or sample was removed. Frame rate counts GPU
completions. The stale column separately counts flags at submission. All deep
submissions had contact. Times in this table are p50/p95 ms. The first run is
indicative. This path does not reproduce the much slower V5 baseline.

| Sample | 1 min load | Swap MiB | Submitted, flagged | Worst 10 s FPS | Frame interval | Render CPU | Wall pose | Viewer install |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| depthBase | 2.23 → 3.09 | 1941 | 526, 115 | 42.3 | 13.9/59.2 | 2.2/3.2 | 8.9/18.2 | 31.4/50.5 |
| depth1 | 2.28 → 2.77 | 1941 | 582, 124 | 47.0 | 14.2/50.4 | 2.2/3.1 | 4.4/7.4 | 23.3/40.3 |

Both runs ended with an unmatched opening (one wall loop, none welded).
They establish throughput under this load, not successful closure of the rim.

**Memory.** The hidden session was retaining the action verifier's separate
practicePerformance scene history alongside the session meter. No session
gate reads that history. Native sessions stop the duplicate recorder after
startup. The episode meter still receives every frame, GPU fence and input.
To reproduce the separate diagnostic use `--duration 240 --reset-cycles 3
--heap-snapshots`. This snapshots the renderer after the warm-up and final
cycle, forces collection and marks the result indicative. Read the physical
footprints from the run without snapshots. A fixed cycle count can finish
before the requested duration and fail the full-programme check.

At load 2.66 → 2.63, swap 1941 MiB (heap), retained snapshot self-size rose
860.24 → 867.41 MiB. There were 2048 additional copies each of the verifier
frame, camera, resource, draw and allocation records. ArrayBuffer backing
bytes stayed exactly 719544116. Field-stage and input traces are intentional
session evidence and also grow. At each settled Reset there were 811 WebGL
geometries, 39 textures and two decoded bases, 1017 KiB. Worker tissue
columns peaked at 844428 bytes and returned to zero. The publisher's shared
columns peaked at 4074816 bytes and finished at 1040924. Main process heap
ranged from 7.3 to 29.9 MiB. This comparison cannot attribute all changes
in process working sets to live JS objects.

The local native row deletion test also found a stored projection surviving
a dropped pia-only row on the older ray path. Deletion now retires the
projection and dependent tiles. An empty rebuilt rim releases its tissue
columns. The test checks the worker's front, rim and tissue counts after all
rows retire. This was separate from the live gap-row path.

**Final contact and withdrawn stills.** Hidden native PTNT_9458, same
prepared field and world clock, three CUSA tracks to 10 mm from the start
along the tool axis. The first two join. The last advances under a 0.55 mm/s
steering request. Each size has a separate 12 s contact window and a 3 s
draw diagnostic. There was no reduction in anatomy, pass count or resolution.
An earlier axial camera looked into the shaft and a lateral view hit the skull.
The results below use the visible approach at 24° and azimuth 75°.
The load and swap in the column heading apply to every entry, times in ms
p50/p95. The smaller size is indicative.

| Contact measure | 1440 × 900, load 2.87 → 2.97, swap 1941 MiB | 1050 × 720, load 3.24 → 3.68, swap 1941 MiB |
| --- | --- | --- |
| Contact / submitted, stale flag | 627 / 627, 106 | 633 / 633, 107 |
| Worst 10 s completed FPS | 46.9 | 47.5 |
| Frame interval | 15.1/41.3 | 14.9/41.0 |
| Viewer install, wall pose | 23.5/27.5, 6.5/8.0 | 23.7/28.5, 6.5/8.5 |
| Render CPU, whole-frame GPU | 2.4/3.3, 7.19/10.22 | 2.4/3.3, 7.01/9.81 |
| Wall draws CPU, GPU | 0.2/0.3, 8.81/13.17 | 0.2/0.4, 6.97/9.14 |
| Rim | 0/0.1, 4.14/6.08 | 0/0, 3.32/4.75 |
| Pial patch | 0/0.1, 1.04/1.35 | 0/0.1, 0.69/0.94 |
| Pial source | 0/0, 3.64/6.17 | 0/0, 2.91/4.05 |
| Shadow | 0.1/0.2, 0.55/0.80 | 0.1/0.2, 0.52/0.96 |
| Transmission | No transmitting draws | No transmitting draws |
| Orthographic post to screen | 0/0.1, 4.77/7.14 | 0/0.1, 3.53/6.38 |
| Other draws | 1/1.2, 8.92/10.81 | 1/1.3, 6.31/8.75 |
| Deep vertices, inverted faces | 24913, 0 | 24913, 0 |
| Missing rim samples, welded loops | 0/275, 2/2 | 0/275, 2/2 |

Draw CPU covers renderBufferDirect. GPU elapsed queries rotate one category
per sampled frame over consecutive draw groups. Timers perturb GPU scheduling
and can include overlapping work. Even one group can exceed the uninterrupted
whole-frame measurement. Do not sum them. CPU zeros are below timer precision.
The throughput result includes stale frames. Frame freshness still fails.

The saved stills are under `testcases/outputs/sandbox-20261214/a3/{1440x900,1050x720}/`.
Both withdrawn states have inserted and contact false. In both sizes, compared
with the corresponding V4 stills, `inspect.png` still reads as red-pink floor
inside tan edges, smoother and lighter here, with a scalloped left edge.
In `profile.png` the shaded wall descends to a red floor as before, with visible
terracing on the left. In `deep.png` the grey shaft enters the right opening
and hides its own tip. It is difficult to judge depth from that image alone.

The original V5 trajectory was unavailable. These captures cannot verify the
exact historical failures. A synthetic displacement kink inverted a weld with
altitude 6% of its longest edge. The normal test now protects it and the 12%
case while leaving a correctly oriented 15% case unchanged. The incomplete-row
test keeps the original distance misses visible and tests nearby signed support
for shading. It does not manufacture signed distances.

**Ten warmed Resets and the repeat diagnostic.** An engine check before
the first accepted pose was too early. The second snapshot run (load
3.62 → 5.92, swap 1941 MiB) still added 2104 copies of the scene metrics.
The first ten-Reset run (4.34 → 3.80, swap 1941 MiB) confirmed the unwanted
trace was still recording. Its last sample had over 7500 frames. Moving
the check to the first accepted pose held that count at 50 in the repeat
diagnostic (3.93 → 3.86, swap 1941 MiB). Snapshot self-size rose from
859.04 to 862.85 MiB, about half the previous growth. Backing stores
stayed at 719548912 bytes. These profiles are indicative.

The final `--reset-cycles 10` check used normal collection and no snapshots.
1440 × 900, load 2.62 → 3.84, swap 1941 MiB throughout, indicative.
All twelve episodes were native. Each return showed the baseline digest,
600 initially empty cells, zero removed sub-samples and no holds. The
action verifier stayed at 49 startup frames. None of the session inputs
was unexplained or lost. Total includes main and utility. Delta is against
the warm-up, all memory in MiB.

| Cycle | Visible ms | Renderer | GPU | Sidecar | Total | Delta |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 833 | 2352 | 1243 | 1150 | 4870.2 | 0.0 |
| 1 | 794 | 1959 | 1255 | 1047 | 4363.2 | -507.0 |
| 2 | 706 | 1926 | 1245 | 834 | 4105.2 | -765.0 |
| 3 | 726 | 2225 | 1240 | 844 | 4409.1 | -461.1 |
| 4 | 728 | 1992 | 1241 | 849 | 4185.1 | -685.1 |
| 5 | 773 | 1913 | 1255 | 731 | 4001.1 | -869.1 |
| 6 | 766 | 2105 | 1244 | 734 | 4184.1 | -686.1 |
| 7 | 746 | 2015 | 1240 | 735 | 4092.1 | -778.1 |
| 8 | 723 | 1879 | 1251 | 737 | 3973.1 | -897.1 |
| 9 | 732 | 1748 | 1253 | 745 | 3853.1 | -1017.1 |
| 10 | 759 | 2048 | 1243 | 751 | 4147.1 | -723.1 |

The largest Reset after warm-up was 794 ms. Total fell by 723.1 MiB
from warm-up and 216.1 MiB from cycle one. The job ended after its fixed
cycles at 143.3 s. The generic 300 s completion check failed. Its working-set
slope window was only 112.58 s, with renderer +51.6, GPU +2.08, main +10.13
and engine −69.07 MiB/min. This is distinct from the retained footprint
check. The worker released all its tissue columns (peak 907348 bytes),
publisher field columns fell from a peak of 4091912 bytes to 1040924,
and decoded fields finished at two bases and 1017 KiB. The main process
heap ranged from 7.2 to 40.2 MiB.

**Five-minute confirmations.** Both hidden sessions completed a–j and x,
including leave and return. Each recorded five native episodes. The summary's
video recording flag was off. The one-minute load exceeded 3 at least once
in each pair of readings. Both sessions are indicative, and neither is the
owner's quiet ten-minute qualification. Use the load and swap in the headings
for every measurement in the column.

| Gate or diagnostic | 1440 × 900, load 2.82 → 3.53, swap 1941 MiB | 1050 × 720, load 4.11 → 4.00, swap 1941 MiB |
| --- | --- | --- |
| Programme, seconds | PASS 307.1 | PASS 306.0 |
| Tick/s, session and worst 10 s | FAIL 40.00 / 38.52 | FAIL 40.06 / 31.66 |
| Backlog slope, ticks/min | PASS +0.08 | PASS −0.23 |
| Fenced FPS, session and worst 10 s | PASS 42.82 / 31.5 | PASS 44.44 / 34.3 |
| Matched / total, visible p50/p95 ms | FAIL 187/254, 67.7/554.1 | FAIL 193/267, 73.5/724.1 |
| Lost / unexplained | FAIL 0 / 8 | FAIL 0 / 8 |
| Stale / fenced | FAIL 890/12688 | FAIL 934/13138 |
| Wall older than POSE / compared, of which unflagged | 1438/12685, 1017 | 1565/13110, 1124 |
| Peak physical MiB | PASS 4545.1 | PASS 4717.2 |
| Renderer, GPU, main, sidecar slopes MiB/min | PASS −40.47, −23.87, +2.65, −59.45 | PASS −38.03, −21.76, +0.28, −106.75 |
| Removal, hold and liquid on return | PASS all | PASS all |
| Further removal at A, sub-samples | FAIL 8058 → 8058 | PASS 5163 → 6365 |
| Baseline Resets, slowest ms | PASS 3/3, 949 | PASS 3/3, 888 |

For exchange the later POSE p95 was 849.6 and 1396.3 ms respectively.
The longest hold delays were already present at effect, 1084.3 and
1553.4 ms. Cut p95 was 334.2 and 579 ms, with no wait for a later FIELD.
Inspect hold acquisition and the revisit contact in the recorded worlds.
The smaller run also has about 19 ms of offset between clocks, visible as
negative pipe times. Use the renderer's end-to-end time for the gate.

The native sources changed between the two builds in the shared checkout
(Cutting v7). These are independent confirmations. They do not isolate
the effect of window size. Native extension SHA-256, in column order,
`749f19486b54a20c0fae47b4c001cf32cdf8a1c8a8af0eb7a71bf89c7327bbf6`
and `58b22d63113c8c01dd356dd1ba7428a232f73ee4aedf453d39142dc1c7748f3d`.
The drive's `qc/sandbox-20261214/a3/` contains the corresponding
`ext/full1440.tgz` and `ext/full1050.tgz`, recording folders, raw traces,
replays and methods. Rebuilds and the TypeScript and Vite builds preceded
the captures. Desktop checks passed (457 main, 1067 renderer, 809 viewer).
The episode, world and grid suites passed 68 tests including the Python
endpoint comparison after the concurrent grid archive fix in `43815539`.

**Replays.** Each episode replayed against the native build used to
record it. The recorded, expected and replayed digests matched exactly.
No rebaseline. Rows follow the app's episode order. The one-minute loads
are from before replay and at digest collection. Loads above 3 are
indicative. Swap is in MiB.

| Width | Episode | Ticks | Load | Swap | Digest |
| --- | --- | --- | --- | --- | --- |
| 1440 | 1 | 5955 | 3.59 → 3.63 | 1941 | `sha256:97f3ce796495a050e8af6d7b1f963938252af8194d63a7bb8e3fe1f4dbac3dd0` |
| 1440 | 2 | 1 | 3.42 → 3.42 | 1941 | `sha256:1833b130274cfd562f5000f16d6bbea1034f296d290f409990e15cc80c3824aa` |
| 1440 | 3 | 8 | 3.42 → 3.42 | 1941 | `sha256:b077d38411a02f677ff457d3d34f981e3918c121405013784c851565516d641d` |
| 1440 | 4 | 4434 | 3.42 → 3.49 | 1941 | `sha256:14e0fcc75799db576def173a41bb2d6ac2305d67b41e83a6aeb68b451029b399` |
| 1440 | 5 | 1411 | 3.29 → 3.53 | 1941 | `sha256:62c1193cd3af17a50e82b547a008929d115e7e83691d94130028d376f1d0be7c` |
| 1050 | 1 | 5006 | 3.71 → 4.33 | 1941 | `sha256:c2abe101b18bcf3f82d6cae94d812c843d65c95555950077b5692e56261cac8e` |
| 1050 | 2 | 3958 | 3.99 → 3.92 | 1941 | `sha256:c49e073293191c110cfd5e45e6fb73286bf4dc4e1f08cdc7719b4e783c38c3af` |
| 1050 | 3 | 5 | 3.69 → 3.69 | 1941 | `sha256:00771c246cbc05576c5a4e85b435a052f89e42acb000e1fbb208fe3b41431f9d` |
| 1050 | 4 | 905 | 3.69 → 3.69 | 1941 | `sha256:95d835eb89263125063a9478cc3f9d54af7a198c2c4625a59d34d354b538deb1` |
| 1050 | 5 | 1901 | 3.69 → 3.29 | 1941 | `sha256:bff3af28b6ebad34a4758695296219eec9265d70fce17899051daf2ca7ab72b8` |
