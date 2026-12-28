# Rehearsal performance · Native renderer tasks and first response (A8, December 16)

Part of [Rehearsal performance](../rehearsal-performance.md).

##### Native renderer tasks and first response (A8, December 16)

Hidden PTNT_9458, seed 20261203. Load is the one-minute average at
start and end. Swap is used MiB. A load above 3 makes a run indicative.
Both 120 s baseline runs used 1440 × 900, recording off, the renderer
long-task observer and the DevTools CPU profiler. C ran a,b,e,f,g
(load 2.78 → 3.76, swap 1224), H ran a,b,c,x,h,i,j (2.96 → 2.63,
1216). Join samples by profile end and renderer stop time, sorting
the signed cumulative sample deltas before assigning time. Resolve
bundle positions with the matching production source map. Offsets
start at the programme, including the pause, excluding launch.

| Run, offset s | Task ms | Trigger | Dominant renderer stack |
| --- | ---: | --- | --- |
| H 52.52 | 3391 | Paused return from Anatomy | render → commitModelStage → setSurgical → refreshSourceScene → updateVesselLumens → outside → evaluate |
| C 114.05 | 787 | Return cut g | enter → inspectCutMicroscope → blocked → hits |
| C 73.64 | 662 | Exchange during fluid e | Same inspection search |
| C 63.66 | 605 | Cut b | Same inspection search |
| H 51.20 | 548 | Return to Sandbox | React effect → installAcceptedSurgicalState → buildSourceScene → OperativeSourceScene |
| H 51.98 | 538 | Second admission on return | Same source construction |
| H 76.94 | 475 | Exchange during hold c | Same inspection search |
| H 95.53 | 396 | Grasp x | Same inspection search |
| C 50.27 | 372 | Return cut g | Same inspection search |
| H 42.11 | 335 | Exchange during bipolar h | Same inspection search |

The seven searches are the automatic inspection after the selected
tip leaves the cavity. The timer waits for a settled display. In C at
114.05 s the ray tests alone occupied about 676 ms. The harness took
no stills. All ten stacks led into application work. Native inspection
now snapshots the exact displayed attributes for a dedicated worker,
including displacement, tile indices and transforms. The same camera
search still tests the floor against the wall, patch and pia. A later
gesture or episode invalidates a pending flight. Python continues to
compute the result synchronously. The focused inspection tests include
a clone with a moved, tiled floor and posed normals.

**Vessel updates during cutting.** For a fixed registered owner grid,
`vesselWallOwner` returns null for every non-vessel cell. With the same
vessel regions, lumen declaration and exterior mode, a native cut or
restoration changing only those cells cannot change any wall owner.
Check the difference in both directions before building a plan or
turning every centreline, radius and support list into JSON again.
The source-surface tests check the separate stock exterior owner,
restoration of a station and replacement of the grid or region set.

| 120 s CPU profile | Load / swap MiB | Tasks / max ms | Cut / exchange / fluid | Vessel updates >1 ms during cutting / total, max ms | Worst 10 s FPS |
| --- | --- | --- | --- | --- | ---: |
| C before | 2.78 → 3.76 / 1224 | 24 / 787 | 22 / 2 / 2 | 75 / 1600, 8.7 | 30.1 |
| C after worker and vessel check | 2.53 → 3.42 / 1200 | 2 / 53 | 2 / 0 / 0 | 0 / 1652, 0.1 | 31.7 |

Phase ranges overlap. Idle and probe had zero in both. Both remaining
tasks (50 and 53 ms) ran `commitModelStage → setSurgical` on step f,
including the changing wall, exposure and wet floor. The 50 ms goal
still fails. The 120 s filters cannot qualify the programme.

**Return from Anatomy.** While the original anatomy is visible the viewer
detaches the native source group. A return to the same episode, source
asset and mapping can reattach it at commit. A different episode or grid
cannot claim it. Cancellation of one prospective commit leaves the
detached group available for the next. Episode end or renderer disposal
releases it. The existing surgical renderer suite exercises these rules.

| 120 s CPU profile | Load / swap MiB | Active tasks / max ms | Idle / cut / exchange / hold / bipolar | Pause max ms | Reset max ms | Worst 10 s FPS |
| --- | --- | --- | --- | ---: | ---: | ---: |
| H before | 2.96 → 2.63 / 1216 | 5 / 475 | 1 / 0 / 2 / 2 / 2 | 3391 | 146 | 37.30 |
| H after worker, vessel check and reuse | 2.72 → 2.30 / 1200 | 1 / 75 | 0 / 0 / 0 / 0 / 1 | 0 | 146 | 43.53 |

Probe had zero in both. The one active task left was bipolar shader
first use (`getProgramInfoLog`). Reset still had a 146 ms IPC handler
and a 68 ms model commit. Both sessions left and returned. These are
filtered programmes with different episode lengths. The paused return
no longer ran the two scene constructors or the multi-second vessel
rebuild in a long task.

**Slowest inputs in the lead's clean sessions.** The union of the
slowest 5% of matched inputs under each of A4 and A7, rounding the
count up within each session. Times since programme start identify
episodes even when sequence numbers restart. The fourth column names
the field change, or the eventual insertion change on the card when
the field never showed it. A dash is a miss. The last column is the
first evidence in the retained record, in ms from input to fence.
Widths 1440 and 1050 stand for 1440 × 900 (load 2.48 → 3.49,
indicative, swap 1385 MiB) and 1050 × 720 (2.81 → 2.82, swap
1385 → 1337 MiB). Both were recording off, 420 s, in
`lead/clean3/runs/full{1440,1050}`.

| Width | Offset s / sequence | Goal | Change | A4 ms | A7 ms | Earliest candidate ms |
| --- | --- | --- | --- | ---: | ---: | --- |
| 1440 | 79.52 / 2847 | exchange | instrument | 1987.9 | 48.5 | tool 48.5 |
| 1440 | 138.04 / 638 | exchange | instrument | 1661.8 | 63.7 | tool 63.7 |
| 1440 | 322.34 / 4050 | exchange | instrument | 1661.1 | 68.8 | tool 68.8 |
| 1440 | 79.92 / 2865 | place | instrument | 1592.6 | 45.6 | state 45.6 |
| 1440 | 79.98 / 2867 | move | move | 1534.3 | 168.2 | depth 168.2 |
| 1440 | 259.14 / 1930 | place | instrument | 1473.8 | 63.5 | state 63.5 |
| 1440 | 138.24 / 645 | place | instrument | 1462.7 | 122.6 | state 122.6 |
| 1440 | 259.18 / 1933 | move | move | 1428.5 | 74.7 | depth 74.7 |
| 1440 | 138.31 / 648 | move | move | 1395.7 | 111.1 | depth 111.1 |
| 1440 | 343.24 / 4855 | steer | removal | 1246.3 | 1246.3 | motion 40.9 |
| 1440 | 198.34 / 2614 | apply | removal | 1212.7 | 1212.7 | removal 1212.7 |
| 1440 | 322.81 / 4071 | place | instrument | 1192.4 | 67.7 | state 67.7 |
| 1440 | 322.87 / 4074 | move | move | 1126.0 | 91.0 | depth 91.0 |
| 1440 | 171.74 / 1799 | steer | removal | 1108.8 | 1108.8 | motion 72.8 |
| 1440 | 197.81 / 2610 | steer | removal | 1093.3 | 1093.3 | removal 1093.3 |
| 1440 | 49.17 / 1883 | steer | removal | 1023.6 | 1023.6 | depth 104.5 |
| 1440 | 226.80 / 818 | steer | removal | 907.1 | 907.1 | motion 25.1 |
| 1440 | 261.38 / 2022 | steer | removal | 830.6 | 830.6 | motion 65.4 |
| 1440 | 162.12 / 1465 | steer | removal | 811.3 | 811.3 | motion 101.8 |
| 1440 | 62.37 / 2396 | move | removal | 767.6 | 767.6 | motion 148.1 |
| 1440 | 168.44 / 1664 | exchange | instrument | 760.8 | 760.8 | tool 76.5 |
| 1440 | 5.50 / 300 | steer | removal | 752.7 | 752.7 | motion 53.4 |
| 1440 | 412.01 / 7273 | move | removal | 699.9 | 699.9 | motion 178.5 |
| 1440 | 71.83 / 2669 | move | removal | 689.4 | 689.4 | motion 197.0 |
| 1440 | 296.09 / 3295 | exchange | instrument | 588.7 | 588.7 | tool 52.8 |
| 1050 | 305.35 / 2996 | place | instrument | 3824.4 | 37.4 | state 37.4 |
| 1050 | 355.68 / 5034 | exchange | instrument | 3061.8 | 43.7 | tool 43.7 |
| 1050 | 325.92 / 3831 | exchange | instrument | 2990.2 | 22.0 | tool 22.0 |
| 1050 | 326.27 / 3846 | place | instrument | 2638.0 | 74.6 | state 74.6 |
| 1050 | 299.46 / 2763 | exchange | instrument | 2331.4 | 56.3 | tool 56.3 |
| 1050 | 299.88 / 2773 | place | instrument | 1912.0 | 36.2 | state 36.2 |
| 1050 | 170.26 / 1591 | place | instrument | 1908.7 | 75.6 | state 75.6 |
| 1050 | 299.92 / 2777 | move | move | 1871.6 | 626.7 | depth 626.7 |
| 1050 | 170.31 / 1594 | move | move | 1853.3 | 103.6 | depth 103.6 |
| 1050 | 404.45 / 672 | exchange | instrument | 1539.0 | 44.5 | tool 44.5 |
| 1050 | 246.49 / 700 | exchange | instrument | 1513.9 | 38.3 | tool 38.3 |
| 1050 | 289.03 / 2343 | withdraw | instrument | — | 3392.7 | depth 273.4 |
| 1050 | 270.25 / 1585 | withdraw | instrument | — | 3392.1 | depth 188.2 |
| 1050 | 295.33 / 2598 | withdraw | instrument | — | 3389.7 | depth 270.7 |
| 1050 | 275.73 / 1807 | withdraw | instrument | — | 3387.1 | depth 183.6 |
| 1050 | 352.29 / 4897 | withdraw | instrument | — | 3386.6 | depth 32.6 |
| 1050 | 343.71 / 4550 | withdraw | instrument | — | 3383.6 | depth 335.4 |
| 1050 | 337.31 / 4293 | withdraw | instrument | — | 3378.1 | depth 196.5 |
| 1050 | 71.75 / 2602 | steer | removal | 1425.7 | 1425.7 | motion 436.4 |
| 1050 | 185.61 / 2144 | steer | removal | 1226.8 | 1226.8 | motion 86.7 |
| 1050 | 154.92 / 1108 | withdraw | instrument | 1119.1 | 1119.1 | instrument 1119.1 |
| 1050 | 407.43 / 796 | steer | removal | 911.8 | 911.8 | motion 30.4 |
| 1050 | 218.47 / 3169 | move | removal | 873.8 | 873.8 | removal 873.8 |
| 1050 | 21.66 / 831 | steer | removal | 867.7 | 867.7 | motion 78.2 |

A candidate is a changed, stamped engine label, insertion state or
depth, or an on-screen pose matching the command's first accepted
hand. The old trace kept only first and last effects per command.
An intermediate depth or position therefore cannot always be proved
against that tick's effect. These candidates explain where to look.
Only the new runs with all effects contribute A8 measurements.

* Exchange and placement often landed promptly. A7 used a card only
  for a parked or completely off-screen tool. For example the label
  at 168.44 s changed after 76.5 ms, while the field took 760.8 ms.
  At 1050 the seven long withdrawals changed depth before the
  insertion state changed at about 3.4 s. A8 checks the committed
  tool and insertion text regardless of prior visibility and also
  checks the depth sampled on the moving hand.
* Powered translations (`steer` and directed `move`) can advance
  before they remove. A8 takes the earlier of visible movement or
  depth and the drawn removal or liquid change. An applied sequence,
  hand, accepted tick and matching presentation are required. A
  stationary apply waits for the effect. The 198.34 s example does
  not establish any earlier travel. Keep A4 cut latency as input to
  removal, including physical approach time.
* Hold and grasp did not make either tail. At 1440 the three matched
  holds took 52, 116 and 128 ms to show travel, while the A3 median
  was 530 ms. One grasp was refused. The stationary placed hold at
  sequence 5899 had no proved visible change. A8 can measure approach
  and keeps the existing visible hand evidence. There is no
  independently stamped jaw closure here. Acquisition and mere
  receipt of the command cannot establish a displayed change.
* Ordinary motion, activation, deactivation and release keep the
  visible field and verified card evidence. Refusals, cancellations,
  superseded goals and missing responses retain separate accounting.
  There is no credit for a predicted change. In the clean runs the
  overall p95 was 1066 / 1709 ms for A3, 1093 / 1514 for A4 and
  575 / 868 for A7. Every quantity still has its own gate row.

A hold with incidental removal stays in the hold class even if A8
finds its approach earlier. At 1440 × 900 the 120 s hold check with
the revised meter (load 2.84 → 2.91, swap 1192 MiB) had two such
holds, 54.4 / 150.1 ms median / p95, and 16 cuts, 102.2 / 284.0 ms
to first response and 186.8 / 1137.2 ms to removal.

**Delivery.** The first worker change replaces maps of tiny typed
arrays with scratch for one 16³ native tile. Every crossing is at
least two nodes from the edge. Keep the two rounds to Float32 and
the original order of all 27 additions. The direct comparison against
the general calculation checks the complete normal arrays on cuts
and restoration. No wall triangle, weld or material sample changes.

For the 29 matched cuts in C after inspection and vessel reuse
(1440, load 2.53 → 3.42, swap 1200 MiB, indicative), decoder apply
to frame start took 54.4 / 73.8 ms median / p95. Time to worker send
was 0.4 / 0.7, worker 29.7 / 51.9, dispatch and transfer remainder
0.7 / 12.2, receipt to frame 19.4 / 29.2. The remainder subtracts
worker, held time and main apply from send to completion. It includes
waiting for the main thread to service the message. The part of
viewer install before frame start took 19.1 / 28.6, the part inside
submission 0 / 40.2. Installed to frame was 0.3 / 1.4. The prior
credit wait (20.4 / 100.3) occurs before publication. These percentiles
overlap and cannot be summed. The publisher still waits for install.

The depth ray took 14.7 / 17.6 ms during C after inspection and vessel
reuse (same environment above). The profile showed
`clipNativeSurface → SourcePickingBvh.install`'s fallback calling
the full Three triangle test. This fallback and triangle-aligned
subranges now use the native run bounds. The clip still receives all
intersections. A test includes a nearer rejected hit, a position
change, a pending BVH and the original finite draw range.

With both changes, a 120 s 1440 check with h added to C, CPU
profiling, listener and DOM counters (load 2.67 → 3.61, swap 1192 MiB,
indicative) gave 9.1 / 10.6 ms for the ray. Zero long tasks,
worst 10 s 34.7 FPS. The filter omitted pause and Reset. On 22 cuts
worker 19.4 / 56.3, install 20.8 / 28.5, decoder apply to frame
48.3 / 86.1, prior credit 6.9 / 60.0 and publication 10.2 / 63.8 ms.
The workload changed and the worker tail still exceeds a frame.

**Reset transport.** In H the complete result used to cross both the
generic operation event and the request promise. Returning the view
as one JSON string on the promise still left 147 ms in a renderer IPC
handler (load 2.84 → 2.91, swap 1192 MiB). It began before the
promise reply, at the generic event. Routing only the terminal identity
to the progress listener for this native request removed that task.
In the repeat H profile (load 2.97 → 2.91, swap 1192 MiB), Reset
passed. Its longest task was 75 ms in the model commit and first use
of a shader. Worst 10 s 39.5 FPS, no pause tasks. The only active
task was 73 ms in bipolar, still waiting for a shader.

**Cards on restart.** In the two H checks just above, the first
post-Reset unit took 789 and 788 ms to install. Before linking the card
to the running native episode the first exchange waited 756 ms for
a mesh and had no eligible prior card. With the running subscription
35 early card frames fenced in the second check. The exchange
still took 738 ms. The card displayed it, but the first unit held
the credit needed for a pose showing the exchanged instrument.
A pending wall cannot be mistaken for a field response. The card tests
include a previous episode and a card-only fence. Keep one native
shortcut listener per running episode and refresh its handler after
each React commit.

**Instrument programs.** During the 120 s C plus h check above,
38 shader sources were submitted. An instrument exchange disposed
the last owner of a program. Holding variant materials on the native
microscope pass and calling Three’s asynchronous compile once reduced
this to 16 with none after 3.1 s (repeat load 2.62 → 2.83, swap
1192 MiB). No long tasks in either. In the full H filter with a
Reset (load 2.52 → 3.20, swap 1192 → 1176, indicative), a different
draw still issued five pairs in bipolar at 100.28 s. That task
took 77 ms, including 64 in first-use getProgramInfoLog. Reset
took 71 ms at worst. The 50 ms objective remains open for these
variants. No synchronous warm-up draw or readback was added.

**Reset and first credit.** The initial baseline wall rebuilt its
registered pia index on every native Reset. While that request was
outstanding the first new native unit could not submit its wall.
Reuse the idle worker only for a verified Reset in the same cortical
scene, removing the displayed wall and forgetting row bases. Compare
a full baseline and its subsequent native carve with a fresh scene
in the surface tests. In H with both this and the program change
(load 2.52 → 3.20, swap 1192 → 1176 MiB, indicative), the first
post-Reset install fell to 62 ms. The first exchange took 50 ms
and placement 24 ms, both on the accepted card.

**Memory attribution.** The clean sessions' main-process working set
rose without a corresponding increase in live JS. Slopes after 30 s
in MiB/min from the 5 s samples, with recording off.

| Width | Load / swap MiB | RSS | V8 used | V8 capacity | External | ArrayBuffers |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1440 | 2.48 → 3.49 / 1385 | +21.58 | −0.01 | +0.35 | −0.16 | 0 |
| 1050 | 2.81 → 2.82 / 1385 → 1337 | +28.63 | +0.09 | +0.76 | +2.30 | 0 |

An additional instrumented 180 s at 1050 (load 2.65 → 2.85,
swap 1200 MiB) enumerated listeners, handles, trace records and DOM
counters. It also ran asynchronous vmmap on main and renderer every
10 s. Both processes paused during map acquisition, with long tasks
on those boundaries. The hold failed and these timings cannot qualify
a gate. After warm-up the main IPC emitter had one listener, the window
had 25, and active handles ranged from five to nine. The relay held
1–67 timing rows between writes. Only five rehearsal IPC records
survived to the end. No retained error log. UNIT payloads go directly
to the owner. The session trace splices its timing rows and closes
each file synchronously. Main used heap fell 0.73 MiB/min, external
fell 7.27, heap capacity grew 11.04. Across 16 paired maps the
resident slopes in main were +20.66 for memory tag 253 and +16.87
for tag 255, with dirty slopes −8.37 and +10.60 respectively. No
increase in swap for either. The same tags in the renderer grew
+6.40 and +70.34 resident. The tags establish which mappings stay
resident. They cannot identify an allocating object. No evidence
of an accumulating main-process stream queue, listener set or page
handle. The unassigned residency remains a risk.

A disposable hidden harness counted EventTarget registrations, DOM
attribute mutations, property setters and DevTools DOM counters. The
main timing gates use the ordinary harness. Each diagnostic ran for
120 s at 1440, with CPU profiling, leaving less than the required
120 s after warm-up. A listener count that falls after normal collection
is evidence of churn. It does not establish a leak.

| Filter | Load / swap MiB | Keydown adds / removes | Tray click setter writes | Peak JS listeners | Last listeners / nodes |
| --- | --- | ---: | ---: | ---: | ---: |
| C plus h | 2.67 → 3.61 / 1192 | 6391 / 6391 | — | 186787 | 140415 / 3424 |
| Same, stable native key listener | 2.62 → 2.83 / 1192 | 1 / 1 | — | 181370 | 51092 / 2537 |
| H, grouped by panel | 2.52 → 3.20 / 1192 → 1176 | 7 / 7 | 160565 | 187396 | 7382 / 2095 |
| H, reuse native tray buttons | 2.89 → 3.53 / 1168 | 7 / 7 | 1138 | 193660 | 13497 / 2210 |

The tray depends on the selected hand, catalogue, instrument, block
state and reason. A click calls the latest committed command. Changing
controllers without changing those buttons is covered by the panel test.
Both interventions removed repeated writes but neither bounded the
listener count. In the first H check the general anatomy panel also
rewrote the same input type 304785 times. The next experiment would
isolate that panel from pose-only app renders, then compare native
allocation stacks in the renderer and main against the map slopes.
No forced collection or teardown. Keep the memory gate open.

**A8 recording-off confirmation.** Full default native programmes,
480 s requested, four hidden episodes each at revision `840d88c2`,
seed 20261203, rebuilt extension, no stale-source override. The two
columns below and all follow-up tables use the same runs and conditions.
Both are indicative. The load check before launching Electron was
below 4, but the smaller run was already above 4 at programme start.
The larger run ended under much greater memory pressure. No quiet
qualification is inferred from these runs.

| Gate | 1440 × 900, load 2.28 → 6.17, swap 1168 → 3777 MiB | 1050 × 720, load 4.14 → 3.04, swap 3364 → 3951 MiB |
| --- | --- | --- |
| Programme, every step at least once | PASS 480.1 s, left and returned | PASS 485 s, left and returned |
| Simulation, overall / worst 10 s ticks/s | FAIL 40 / 31.17 | FAIL 40.01 / 39.41 |
| Backlog, owed p95 / max / slope per min | PASS 2 / 93 / +0.83 | PASS 0 / 65 / +0.17 |
| Fenced FPS, overall / worst 10 s | FAIL 38.15 / 25.8 | FAIL 39.27 / 25 |
| A8 first response, median / p95 / max ms | FAIL 77.7 / 313.7 / 529.5 | FAIL 78.6 / 240.1 / 537.3 |
| A7 field or card | FAIL 87 / 594.7 / 1054.1 | FAIL 81.7 / 374.4 / 1191.6 |
| A4 field | FAIL 103.2 / 726.3 / 1054.1 | FAIL 100.9 / 984.6 / 1531.6 |
| A3 tip in view | FAIL 111.2 / 918 / 1402.5 | FAIL 100.3 / 994.1 / 1624.1 |
| A8 applied / cancelled / refused / no effect by law / unexplained / lost | FAIL 238 / 55 / 2 / 1 / 5 / 0 of 301 | FAIL 306 / 68 / 4 / 1 / 6 / 0 of 385 |
| A7 and A4 accounting | FAIL 240 applied, 3 unexplained each | FAIL 309 applied, 3 unexplained each |
| A3 accounting | FAIL 231 applied, 9 outside, 3 unexplained | FAIL 299 applied, 10 outside, 3 unexplained |
| Original stale geometry | FAIL 1374 / 18190 | FAIL 1600 / 18907 |
| Wall older than drawn pose | 0 / 18078 compared | 0 / 18718 compared |
| Memory MiB/min, renderer / GPU / main / sidecar | PASS by slope only −250.38 / −28.22 / −32.90 / −123.11 | FAIL +11.67 / −1.69 / −6.29 / +4.91 |
| Removal, retained hold, liquid ledger, further cut at A | All four PASS | All four PASS |
| Reset, seconds to running | PASS 3/3, 0.9 / 0.5 / 1.2 | PASS 3/3, 1 / 0.5 / 0.8 |

No superseded inputs or losses in any accounting. At 1440 the unmatched
inputs were three stationary applications, one hidden release and
one hidden steer. At 1050 they were four applications and two hidden
releases.
The applications reported no liquid at the mouth or no electrode
heat on the first tick. Older meters credited some incidental movement.
Retain the misses. The overall programme rule can pass despite a failed
attempt in a later cycle. At 1440 left release 2929 completed at
the first site, exchange 2949 succeeded, then G requested another
release (3072 at 84.08 s) which returned `NOT_HOLDING`. The failed
transition blocked withdrawal in the next cycle, losing the hold and
its cut until Reset. Compare the card's retained tissue and the hand's
current grip when choosing the G command. Preserve the refusal.
At 1050 a later hold and its cut failed, contact stopped a return to
the working point and a vessel blocked a later stroke. These runs
do not cover the separate ten-minute mixed-operation target.

**Response by class.** Count, median / p95 ms. Same conditions as
the table above. A dash means no match. The A4 value for each cut row
is also the separate time to removal.

| Width | Class | A3 tip | A4 field | A7 field or card | A8 first response |
| --- | --- | --- | --- | --- | --- |
| 1440 | move | 99, 77.6/319.5 | 99, 77.6/247.2 | 99, 72.1/154.1 | 99, 72.1/154.1 |
| 1440 | cut | 64, 247.2/980.3 | 64, 247.2/980.3 | 64, 247.2/980.3 | 64, 151/365.6 |
| 1440 | exchange | 19, 549.5/1172.2 | 19, 548.7/929.2 | 19, 67/929.2 | 19, 57.6/107.6 |
| 1440 | place | 18, 56.8/111.8 | 27, 72.4/399.9 | 27, 56.4/186.8 | 27, 56.4/186.8 |
| 1440 | withdraw | 23, 66.9/396.2 | 23, 66.9/396.2 | 23, 66.9/396.2 | 23, 66.9/396.2 |
| 1440 | hold | 2, 1188.1/1402.5 | 2, 66.3/89.9 | 2, 66.3/89.9 | 2, 66.3/89.9 |
| 1440 | irrigate | 2, 94.2/111.2 | 2, 94.2/111.2 | 2, 94.2/111.2 | 2, 94.2/111.2 |
| 1440 | apply | 2, 138.1/598.1 | 2, 138.1/598.1 | 2, 138.1/598.1 | — |
| 1440 | grasp | 2, 70/111.2 | 2, 70/111.2 | 2, 70/111.2 | 2, 70/111.2 |
| 1440 | all | 231, 111.2/918 | 240, 103.2/726.3 | 240, 87/594.7 | 238, 77.7/313.7 |
| 1050 | move | 132, 73.1/659.5 | 132, 72.5/535.4 | 132, 70.1/139.5 | 132, 70.1/139.5 |
| 1050 | cut | 70, 216/994.1 | 70, 216/994.1 | 70, 216/994.1 | 70, 174.3/374.4 |
| 1050 | exchange | 28, 561/1587.6 | 28, 560.6/1514.1 | 28, 62.1/89.8 | 28, 62.1/89.8 |
| 1050 | place | 24, 55.6/92.4 | 34, 65.1/1249.2 | 34, 60.2/153.3 | 34, 60.2/143.5 |
| 1050 | withdraw | 31, 83.2/137.1 | 31, 83.2/137.1 | 31, 83.2/137.1 | 31, 83.2/136.3 |
| 1050 | hold | 3, 1370/1437.4 | 3, 34.3/105.8 | 3, 34.3/105.8 | 3, 34.3/105.8 |
| 1050 | irrigate | 4, 88.7/122.7 | 4, 88.7/122.7 | 4, 88.7/122.7 | 4, 88.7/122.7 |
| 1050 | apply | 3, 108.2/152.3 | 3, 108.2/152.3 | 3, 108.2/152.3 | — |
| 1050 | activate | 1, 116.7/116.7 | 1, 116.7/116.7 | 1, 116.7/116.7 | 1, 116.7/116.7 |
| 1050 | deactivate | 1, 131.1/131.1 | 1, 131.1/131.1 | 1, 131.1/131.1 | 1, 131.1/131.1 |
| 1050 | grasp | 2, 46.8/72.9 | 2, 46.8/72.9 | 2, 46.8/72.9 | 2, 46.8/72.9 |
| 1050 | all | 299, 100.3/994.1 | 309, 100.9/984.6 | 309, 81.7/374.4 | 306, 78.6/240.1 |

**Long tasks by phase.** Count / maximum ms by task start in the
programme, including Pause and Reset outside the active timer.
Same load and swap as the confirmation table. The earlier clean runs used load 2.48 → 3.49, swap 1385 MiB
and load 2.81 → 2.82, swap 1385 → 1337 MiB.

| Phase | 1440 | 1050 |
| --- | ---: | ---: |
| Idle, exchange, fluid, probe, pause | 0 each | 0 each |
| Cut | 2 / 67 | 35 / 68 |
| Hold | 0 | 1 / 63 |
| Hold-cut | 3 / 103 | 11 / 61 |
| Bipolar | 1 / 75 | 1 / 82 |
| Reset | 3 / 115 | 2 / 82 |
| Between phases | 0 | 1 / 54 |
| Active total | 6 / 103 | 49 / 82 |
| Programme total | 9 / 115 | 51 / 82 |

The clean runs had 48 / 982 and 33 / 955 during cuts. The time
limit of 50 ms in cuts still fails at both sizes. The 100 ms
programme limit fails at 1440. The harness also spends time after
the programme collecting and serializing results. Those tasks are
outside both totals.

Neither worst 10 s FPS window contained a long task. The 1440
window at 240 s ran 39.9 ticks/s and completed 258 frames. At 1050
the window at 190 s ran 40.1 ticks/s and completed 250. Median /
p95 frame start spacing was 37.7 / 58.9 and 37.2 / 62.0 ms.
Submission took 4.0 / 5.5 and 4.2 / 5.2 ms. Fence observation took
another 32.1 / 50.3 and 33.0 / 58.4 ms, including the wait for
polling. These are not GPU timings. Viewer installs occupied 5527
and 5665 ms by start in these windows. Nested cavity updates used
2190 and 2042 ms, wet floor and liquid 1143 and 1852 ms, accepted
surfaces 1581 and 1166 ms. The next targets are incremental cavity
and liquid updates for unchanged spatial regions. Removing the
second-long stalls by itself did not meet the worst-window gate.

**Delivery to the first drawn removal.** All matched cuts, median /
p95 ms. Old rows are the 420 s clean runs. Use only within-clock spans
for attribution. Clock offset makes raw IPC and pipe legs unreliable
in isolation. The worker, installation and fence spans overlap.

| Width and load / swap MiB | Cuts | Physical effect | Publication (prior credit) | Worker | Install | Decoder apply to frame | Installed to frame | Input to removal |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- |
| 1440 old 2.48 → 3.49 / 1385 | 66 | 0/837.7 | 16.6/79.8 (14/76.7) | 28.3/89.1 | 23.1/48.6 | 55.1/111.5 | 0.3/1.7 | 231.4/1093.3 |
| 1440 A8 2.28 → 6.17 / 1168 → 3777 | 64 | 0/883.9 | 11.6/59.1 (4.9/57.4) | 18.6/62.1 | 19.8/37.6 | 48.1/90.5 | 0.4/6.3 | 247.2/980.3 |
| 1050 old 2.81 → 2.82 / 1385 → 1337 | 45 | 0/834.3 | 21.2/133.7 (17.8/128.8) | 32.9/58.9 | 22.5/45.4 | 59/93 | 0.3/1.1 | 241.2/911.8 |
| 1050 A8 4.14 → 3.04 / 3364 → 3951 | 70 | 0/860.8 | 16.5/90.7 (14.1/87.6) | 22.5/67.7 | 23.8/46.2 | 50.3/95.7 | 0.3/1.7 | 216/994.1 |

Joining to applied wall records by episode and field revision yielded
63 and 69 cuts. Time before send was 0.6/1 and 0.5/1.4 ms. The
residual between send and receipt after worker compute was 1/18.1
and 1.5/23.4 ms, including queueing and transfer. From receipt
to frame start was 21.1/33.6 and 22.3/38.7 ms. Publication after
credit was 3.1/13.2 and 2.8/5.4 ms over all cuts. Keep one credit
on install. The smaller session still has a worse worker tail, and
the comparison cannot isolate the changes from machine pressure.

The 1440 memory PASS depends on the late fall in resident pages
as swap grew. For seconds 30–240 of that same run, renderer slope
was +56.63 and main +29.45 MiB/min. Main used heap grew 0.01 and
external fell 2.91. At 1050 the full main used heap slope was +0.19,
external −0.01, ArrayBuffers zero at both sizes. These results do
not clear the earlier memory failure.

**Regression checks.** The three desktop test commands passed 459
main, 1093 renderer and 825 viewer tests, no skips. Load 2.26 → 9.74,
swap 1168 MiB. Used the package's Node commands directly because pnpm
was absent from PATH. TypeScript and the production Vite build passed
(load 9.74 → 9.74, same swap). The physics episode and world suites
passed all 54 (load 9.74 → 5.40, same swap). These are correctness
checks under load, with no timing claim.

The same hidden 1440 × 900 Python-engine Sandbox at accepted revision
641, paused in Operate, showed zero RGB differences across 712 × 778
field pixels, maximum channel difference zero. Both original field
PNGs have SHA-256
`a721e2f2eef01aca5582c30bb8a87c0befc4a0a2200be2ba47d1acdb82fd4f79`.
Before load 1.68 → 3.27, swap 1216 MiB, after 2.53 → 2.43, swap
1168 MiB. The harness paused at a requested tick and waited for
the committed view before capture. Other offsets also matched pixels
but differed by one or more accepted revisions.

**Native replay.** A separate hidden 1440 × 900 run with a,b,e,f,g,
75 s requested, ran 87.1 s and stopped cleanly at 3581 ticks.
Load 3.67 → 7.57, swap 5282 → 6176 MiB. The return was 5.8 mm
from A and step g failed. No timings from this run qualify. The
summary's recording flag describes the harness recorder, which was
off. The engine wrote its own native recording under
`RESECTIONLAB_NATIVE_RECORD_DIR`. Replaying it through
`scripts/native_tick_trace.py --replay` with the captured extension
(load 3.99 → 4.50, swap 5840 → 5824 MiB) matched the original
digest exactly, without rebaseline or differing or extra sections.

`sha256:af5ac44427deb3d8df9c795d10431c80d974407d64e22028ef34e236d25dbf3e`

Local summaries, run scripts and SHA-256 manifests are in
`testcases/outputs/sandbox-20261214/a8/`. The owner's drive holds
the verified runs, profiles, renderer source maps, original recording,
captured extension and replay in `qc/sandbox-20261214/a8/` relative
to the marked data root. Each manifest uses paths relative to that
folder.

The archive check covered 157 files in 24 manifests, including
a restore sample from each. After checking the copies again and
removing the local duplicates, the A8 evidence directories grew
by 916.75 MiB on the drive and 2.14 MiB locally (allocated space,
excluding Git and shared build products). Verification environment
load 3.54 → 9.64, swap 1065 → 1057 MiB.

##### Changed native blocks and pose updates (A9, December 18)

The hidden 120 s diagnostics use a,b,e,f,g to cut, irrigate and revisit
without the loaded retractor. Recording off, seed 20261203. Each triple
gives the worst fixed ten-second window, second worst and first 120 s
combined. At 1440 before the change the second window tied with the
one at 100 s. Times are indicative. Load is the one-minute average,
swap is used MiB, both at programme start → end. Before and after use
the same isolated native tree from 6539d35e, with only A9 grid packing
added after. Both builds passed the binary and source receipt checks.
This excludes concurrent solver edits. No stale override. The initial
launch that selected Python was discarded.

The [worker and viewer](../../desktop/src/viewer/README.md)
keep the existing draws and retain crossings, clip decisions, mask
texels and film probes inside them. Count **rebuilt / changed** at
the worker output, including rows it could reuse internally but still
sent. The final four rows give the raw counts for vertices and
triangles. Transfer sizes are decimal kB per applied band.

| Diagnostic | 1440 before | 1440 after | 1050 before | 1050 after |
| --- | ---: | ---: | ---: | ---: |
| Load / swap | 2.52 → 6.66 / 1129 → 1121 | 3.71 → 3.57 / 969 → 969 | 3.82 → 2.96 / 1097 → 1097 | 3.91 → 3.17 / 969 → 969 |
| Window start s | 110, 50, all | 110, 100, all | 110, 100, all | 110, 100, all |
| Fenced fps | 27.5, 34.9, 44.77 | 31.8, 32.2, 44.94 | 33.1, 34.5, 47.67 | 33.4, 35.2, 47.2 |
| Draws, median | 277, 223, 227 | 266, 256, 229 | 267, 259, 211 | 244, 227, 204 |
| Script ms/frame | 33.06, 24.93, 16.87 | 28.48, 27.64, 16.39 | 26.91, 25.4, 15.81 | 26.92, 24.87, 15.34 |
| Of which React stacks | 11.44, 10.9, 7.6 | 10.56, 12.03, 5.86 | 11.03, 11.34, 7.26 | 6.88, 8.93, 4.68 |
| Three needsUpdate, self | 2.70, 2.29, 2.20 | 2.79, 2.68, 2.23 | 2.43, 2.32, 1.79 | 2.71, 2.65, 1.98 |
| Wet floor cell, self | 1.55, 0.70, 0.47 | 0.88, 0.97, 0.34 | 1.15, 1.13, 0.49 | 1.02, 1.00, 0.38 |
| sampleRest, self | 1.44, 0.91, 0.55 | 0.95, 0.82, 0.54 | 0.96, 1.04, 0.55 | 0.88, 0.77, 0.52 |
| React commits/s | 42.3, 47.5, 80.98 | 46.2, 45.4, 59.37 | 43.4, 44.8, 84.17 | 34.4, 43.5, 56.15 |
| App renders/s | 28.5, 30.6, 66.06 | 33.4, 29.1, 32.35 | 32.8, 28.3, 68.69 | 20.3, 26.2, 23.11 |
| Anatomy renders/s | 26.8, 29.4, 44.53 | 0.1, 0.0, 0.02 | 32.5, 27.7, 46.43 | 0.0, 0.0, 0.01 |
| Controls renders/s | 31.0, 31.7, 48.54 | 36.9, 32.1, 30.48 | 33.9, 30.7, 50.04 | 22.3, 28.1, 24.1 |
| Viewer install p95 ms | 36.7, 30.2, 25.6 | 30.2, 31.4, 24.6 | 30.3, 30.7, 23.4 | 33, 29.9, 24 |
| Surface ray p95 ms | 13.6, 10.2, 12.1 | 12.7, 12.7, 12 | 12.7, 12.1, 11.7 | 12.8, 12.1, 12 |
| Liquid derivation p95 ms | 2.6, 2.6, 2.7 | 0.5, 0.6, 0.5 | 1.7, 1.7, 2.5 | 0.4, 0.5, 0.4 |
| Surface and floor p95 ms | 8.2, 4.8, 7.7 | 7.2, 8.4, 7 | 8, 7.7, 7.3 | 8.1, 8.4, 7.6 |
| Matched liquid revisions | 101, 117, 1138 | 240, 230, 1975 | 223, 232, 1854 | 148, 183, 1372 |
| Derivation on these p95 ms | 2.6, 2.7, 2.8 | 0.5, 0.6, 0.5 | 1.7, 1.7, 2.6 | 0.4, 1.3, 0.5 |
| Surface and floor on these p95 ms | 8.3, 5.2, 8 | 7.2, 8.4, 7.5 | 8, 7.7, 7.5 | 8.7, 8.6, 8.1 |
| Paired total p95 ms | 10.8, 6.0, 10.5 | 7.5, 8.9, 8.0 | 9.8, 9.8, 9.2 | 9.2, 9.2, 8.6 |
| GPU shadow median ms | 1.69, 1.47, 0.98 | 1.65, 1.62, 1.02 | 1.69, 1.67, 0.98 | 1.73, 1.62, 1.0 |
| GPU interior median ms | 11.0, 9.44, 9.39 | 11.23, 11.02, 9.42 | 11.54, 10.85, 7.13 | 9.04, 8.24, 7.0 |
| GPU rim median ms | 4.83, 4.24, 4.22 | 4.89, 4.74, 4.14 | 5.09, 4.73, 3.12 | 4.2, 3.47, 3.05 |
| GPU patch median ms | 2.89, 2.83, 2.62 | 2.86, 2.97, 2.64 | 2.51, 2.47, 1.9 | 2.01, 1.99, 1.81 |
| GPU pia median ms | 4.78, 4.91, 4.7 | 4.77, 4.99, 4.71 | 4.05, 4.29, 3.12 | 3.1, 3.1, 3.03 |
| GPU post median ms | 7.5, 6.24, 6.37 | 7.7, 10.87, 6.35 | 6.89, 10.38, 5.47 | 6.31, 7.98, 4.56 |
| GPU other median ms | 22.1, 19.45, 13.84 | 22.4, 22.04, 14.94 | 19.46, 19.37, 12.85 | 18.75, 17.87, 11.64 |
| Applied bands | 99, 84, 483 | 94, 71, 494 | 84, 59, 498 | 64, 63, 499 |
| Transfer p95 kB | 1104.0, 1095.1, 1356.9 | 1147.2, 1727.2, 1419.4 | 1255.7, 1392.5, 1326.4 | 1343.8, 1418.9, 1334.3 |
| Worker total p95 ms | 20.5, 40.8, 41.3 | 29.6, 37.1, 34.7 | 37.1, 54.4, 42.2 | 43.1, 42.2, 36.4 |
| Worker wall p95 ms | 8.8, 9.5, 14 | 6.2, 10.9, 10.8 | 9.2, 21.8, 16.8 | 10.9, 12.0, 13.0 |
| Worker pia p95 ms | 0, 11.9, 7.8 | 4.1, 7.1, 6.8 | 5.4, 13.9, 10.5 | 14.9, 6.8, 9 |
| Worker weld p95 ms | 0, 3.8, 3.8 | 2.8, 5.3, 3.8 | 4.2, 5.7, 3.9 | 5.5, 5.1, 3.6 |
| Worker tissue p95 ms | 6.6, 5.2, 7.1 | 2.2, 4.0, 3.3 | 7.4, 8.1, 7.4 | 3.0, 3.4, 3.3 |
| Interior vertices | 2.06×, 2.26×, 2.05× | 2.4×, 1.94×, 2.07× | 2.59×, 1.71×, 2.08× | 2.09×, 1.87×, 2.0× |
| Interior triangles | 1.95×, 2.13×, 1.96× | 2.22×, 1.85×, 1.97× | 2.42×, 1.65×, 1.98× | 1.96×, 1.8×, 1.9× |
| Rim vertices | 54.13×, 8.84×, 6.67× | 12.93×, 9.27×, 7.01× | 18.48×, 8.24×, 7.4× | 16.15×, 9.02×, 7.1× |
| Rim triangles | 33.75×, 7.65×, 5.73× | 11.72×, 7.83×, 6.04× | 15.82×, 7.3×, 6.37× | 15.52×, 8.42×, 6.07× |
| 120 s interior V | 1457542/711699 | 1472415/710632 | 1465553/702940 | 1562765/782574 |
| 120 s interior T | 2553471/1305298 | 2576044/1308140 | 2571537/1300301 | 2740346/1445953 |
| 120 s rim V | 500511/75080 | 551711/78704 | 610315/82469 | 586093/82493 |
| 120 s rim T | 557113/97204 | 610428/101033 | 687126/107895 | 619318/102040 |

A vertex changes when its rest position and normal pair was absent
from the previous piece. A triangle changes when its ordered triple
of those pairs was absent. A deleted primitive has no new buffer row.
Counts include the weld and exclude the separate indexed sheet.
Comparing output rows adds work outside the worker timer. Script time
is sampled CPU per fenced frame excluding idle and program samples.
React stacks include calls into the viewer. Self times are exclusive.
As in A3, rotate an asynchronous elapsed query over draw groups on
alternate frames. GPU timings overlap and include scheduling. Do
not add them. The ordinary runs omit all three diagnostics.

**Residual work.** Neither attempt got output near 1×. Fewer edge
and tissue samples helped the build, but a changed tile still sends
its packed rows. When openings join, stitching still walks complete
ordered loops. Changing attribute length allocates new buffers. The
next option is to assign stable slots to lattice edges and separate
loop spans with bounded index edits across a shared border. Test
growth and shrinkage against the same recorded inputs. Extra draw
calls alone are expensive given the measured per-frame program checks.

The first liquid pass retained cell slabs, mask domains and wet probes.
It reduced level derivation to 0.4 ms p95 at both widths but surface
and floor rose to 9.6 and 8 ms (load 3.80 → 4.26 and 3.37 → 2.48,
swap 969 MiB). A second pass cached repeated cell reads by exact id.
The table shows the mixed result across all displayed field updates.
The matched rows isolate revisions with a changed fluid or species
record and both timers, paired by episode and revision. The paired
total sums just those two costs within each revision. A moved wall
can invalidate probes without changing any fluid cells.
Shared seam colours and gravity extrema still span blocks. A change of
mask extent rebuilds the domain. Next measure a reverse map from cells
to wet faces with separate seam dependencies.

The mounted renderer can accept an ordered motion update directly
when the displayed controls are unchanged. Counts include other
subscribers, changed controls, queued units, topology, fluid and
clock updates. Anatomy almost disappeared from the profile. The
whole run used less scripting per frame at both widths, but App and
controls still rendered often in the slowest cuts. The motion path
uses the same display ticket and installation credit. Image settings
and passes are unchanged.

**Crossing and seam check.** The new native walker retains edge
intersections within the existing 8³ fine-cube draws. In a changed
opening, re-clip only source triangles whose interpolation stencil
can reach a changed sample. The full ordered loop still participates
in stitching, and changing a connected region’s bounds discards its
local edge table. The [border test](../../desktop/src/viewer/nativeRim.test.mjs)
compares the bits on both sides, matching by source edge independently
of the measured positions, during growth and shrinkage.

The three-cavity capture supplied 223 native worker inputs. At each
state, install tombstones and replacements, order by tile id with the
rim first, hash the typed arrays including the source patch, tissue,
depth, ownership and interpolation weights, then hash the 223 hex
digests in order. Original incremental, original fresh rebuild from
the complete row ledger, and the first A9 variant agreed at every state,
combined SHA-256
`0ee1866467e93fbbf2b1aef2ef739259ff0525b49a5beff762f212bcb9f0b8c4`.
This offline Node check excludes initialisation and hashing from
timing. Original p50/p95 9.34/22.09 ms (load 2.28 → 2.28, swap
1065 MiB), fresh 52.36/87.36 (2.49 → 2.26, 1065), first edge cache
9.54/21.36 (2.28 → 2.26, 1065). The second pass combined adjacent
dirty runs and loaded all five tissue classes from one block per
probe corner. It matched the same digest at 8.09/18.45 ms (load
2.39 → 2.39, swap 985 MiB). These isolated numbers do not measure the
app's worker or any delivery gate.

**Native publication.** The grid packs each 64-byte sample row
directly on little-endian machines. The publisher merges monotone
upserts once, recording changed row indices against weak references
to both predecessor arrays. An encoder with a different base
compares full snapshots. No wire or credit change. See [sparse wall
records](../episode-stream-contract.md#1-material-wall-field-record) and the
[direct and skipped-base test](../../tests/test_surgical_state_stream.py).

Re-encode the 223 captured inputs after sheet projection, including
the initial FULL. One-minute load 1.72 → 1.72, swap 969 → 969 MiB.
Across the following 222 edits, p95 merge and comparison fell from
0.331 to 0.126 ms and wall encode from 0.938 to 0.018 ms. Paired
total fell from 1.251 to 0.143 ms. In an offline check withholding
every third send to exercise older bases, total p95 was 1.229 → 1.008 ms.
Both checks reproduced the original sequence of wire bytes and
equality decisions. This isolates the wall portion of publication.
Waiting for earlier units to install is measured separately below.

**Still comparisons.** I opened the RGB field images under
`testcases/outputs/sandbox-20261214/a9/runs/<run>/stills/<name>-field-<size>.png`.
At width W, compare `refcWa` with `postcW` for the three CUSA strokes
and `prehW` with `posthW` for the intact-head setup (the head cuts
fixture with D2 irrigant). Compare `prepy` with `postpy` for the
Python Sandbox. Size is `1440x900` or `1050x720`. Each cell gives
accepted revision before → after, differing field pixels and maximum
absolute channel difference (0–255), then one-minute load before →
after. Swap before was 1089 MiB except the 1440 head setup at 1097.
Swap after was 969 MiB throughout. No image alignment or masking.

| Name | 1440 × 900 (553,936 pixels) | 1050 × 720 (286,442 pixels) |
| --- | --- | --- |
| deep, CUSA in place | 804 → 806, 5274 / 172, 3.46 → 3.83 | 806 → 803, 760 / 173, 3.51 → 3.80 |
| inspect, withdrawn above | 1252 → 1263, 10 / 1, 3.85 → 3.61 | 1251 → 1248, 47 / 28, 3.41 → 3.58 |
| profile, withdrawn at 24° | 1403 → 1405, 43 / 1, 3.54 → 3.40 | 1399 → 1395, 47 / 11, 3.22 → 3.29 |
| burr | 300 → 302, 2 / 4, 3.67 → 2.99 | 301 → 301, 0 / 0, 2.84 → 2.98 |
| kerf | 443 → 444, 0 / 0, 3.67 → 2.75 | 440 → 440, 0 / 0, 2.85 → 2.98 |
| pool | 576 → 577, 0 / 0, 3.45 → 2.69 | 569 → 569, 0 / 0, 2.85 → 2.82 |
| python640 | 641 → 641, 0 / 0, 2.19 → 2.79 | — |

The two adjoining excavations and separate round cut, dark rim,
exposed floor, kerf edge and pool reflection looked continuous.
The oblique angle keeps the skull out of the line of sight. The
live trajectories did **not** produce identical screenshots. Both
in-place peaks land on the clock. The central 80% in each dimension
still differed at 834 and 503 pixels, respectively, with maxima
75 and 61. There were small differences along the cut with the
instrument withdrawn too. Separate live goals reached different
ticks. Use the identical-input differential above for mesh equality.

**Cut delivery.** First physical cuts matched to frames, the same A8
stage definitions. The probes include diagnostic overhead. Cut and
programme rows use ordinary hidden runs. Each statistic is a separate
quantile. The worker here includes the handoff. The build in the
first table times just the worker function across applied bands.

| Cuts, p95 ms | n | Load / swap | Publication | Prior credit | After credit | Encode | Decode | Worker | Install | Decoder to frame | Install to frame | Submit | Fence |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 probe before | 29 | 2.52 → 6.66 / 1129 → 1121 | 55.2 | 51.9 | 3.9 | 2.7 | 4.5 | 48.3 | 41.7 | 90.9 | 1.4 | 45.9 | 55.4 |
| 1440 probe after | 30 | 3.71 → 3.57 / 969 → 969 | 104.9 | 102.7 | 4 | 2.1 | 2.2 | 43.3 | 44.1 | 86.8 | 5.5 | 49.2 | 43.5 |
| 1050 probe before | 29 | 3.82 → 2.96 / 1097 → 1097 | 82.1 | 79.1 | 4.1 | 2.1 | 4.3 | 58.4 | 37.1 | 97 | 1.2 | 41.5 | 41.4 |
| 1050 probe after | 29 | 3.91 → 3.17 / 969 → 969 | 67.5 | 63 | 4.4 | 2 | 2.2 | 43.2 | 40.7 | 88.8 | 1 | 40.3 | 39.3 |
| 1440 cut | 29 | 3.57 → 3.16 / 969 → 969 | 57.5 | 54.4 | 4.5 | 2 | 3.6 | 48 | 41.8 | 74.6 | 1.7 | 46.1 | 55.7 |
| 1050 cut | 29 | 3.83 → 3.11 / 969 → 969 | 92.3 | 89 | 4.2 | 2.3 | 2.1 | 67.9 | 39.4 | 87.8 | 1.8 | 44.8 | 38.3 |
| 1440 programme | 66 | 2.81 → 2.94 / 969 → 961 | 69.2 | 65.7 | 4.8 | 2.3 | 2.4 | 52.4 | 43.4 | 83 | 1.4 | 53.6 | 43.2 |
| 1050 programme | 71 | 3.35 → 2.71 / 961 → 961 | 67 | 62.6 | 4.4 | 2.1 | 2.4 | 52.7 | 36.2 | 79.3 | 1.4 | 39.9 | 42.1 |

**FAIL** for worker under 20 ms and decoder to frame under 33 ms.
Encode medians for the instrumented cuts dropped from 1.2 to 0.3 ms
at both sizes, but full publication did not consistently shorten.
The tail is predominantly the wait for prior install credit. A8's
programme values for publication / worker / decoder to frame were
59.1 / 62.1 / 90.5 ms at 1440 (load 2.28 → 6.17, swap 1168 → 3777)
and 90.7 / 67.7 / 95.7 ms at 1050 (4.14 → 3.04, 3364 → 3951).
These are different trajectories and machine conditions. Avoid
interpreting cross-process clock offsets as transit times. For
example, the 1050 programme reported median IPC −30.6 ms and pipe
31.1 ms. The next place to reduce the credit wait is installation,
including the repeated surface ray and film work on moving geometry.
Keep ordered installation and the exact credit boundary.

**Recording-off gates.** In order, two 120 s cutting subsets and two
480 s complete programmes. Every episode ran native with hidden
windows, no recording, seed 20261203. The launcher waited for load
below four and serialised work through the developer job lock. The
harness called all four quiet. Treat the comparisons as indicative.
Only the programmes cover a complete cycle. NM is NOT MEASURED.
Accounting is total / applied / cancelled / refused / no effect by law /
outside / unexplained / lost. Superseded was zero. Memory is the
harness slope after excluding 30 s. Keep short-run failures but the
measured spans there are too short to qualify. Long tasks give
count / maximum ms. Active uses the harness intervals, wall includes
the entire elapsed session and phases can overlap. All four Electron
logs include a late `research:ping` after sidecar shutdown, also
seen before A9. No load assertion or programme error was reported.

| Gate | cut1440 | cut1050 | full1440 | full1050 |
| --- | --- | --- | --- | --- |
| Load / swap | 3.57 → 3.16 / 969 → 969 | 3.83 → 3.11 / 969 → 969 | 2.81 → 2.94 / 969 → 961 | 3.35 → 2.71 / 961 → 961 |
| Programme, seconds | NM 120.1 | NM 120.1 | PASS 482.3 | PASS 481.9 |
| Simulation ticks/s, all / worst | FAIL 39.99 / 39.46 | FAIL 39.99 / 38.8 | FAIL 40 / 38.37 | FAIL 40 / 39.41 |
| Owed p95 / max / slope per min | NM 13 / 77 / -1.14 | NM 3 / 37 / -0.47 | PASS 0 / 14 / 0.01 | PASS 0 / 26 / -0.01 |
| Fenced fps, all / worst | FAIL 42.58 / 29.5 | FAIL 40.35 / 27.5 | FAIL 43.09 / 26.4 | FAIL 42.46 / 27.1 |
| Worst start s, phase, long tasks | 110, cut, 0 | 110, cut, 3 | 410, cut, 2 | 170, cut, 7 |
| A3 tip, p50 / p95 / max ms | FAIL 91.4 / 527.2 / 1190.2 | FAIL 105.1 / 756.2 / 1245.6 | FAIL 89.9 / 905.9 / 1815.7 | FAIL 95.1 / 928.3 / 3565.9 |
| A4 field, p50 / p95 / max ms | FAIL 90.9 / 527.2 / 1190.2 | FAIL 108.5 / 753.8 / 1245.6 | FAIL 87.5 / 703.8 / 1762.3 | FAIL 95.7 / 898.2 / 2128.2 |
| A7 field or card, p50 / p95 / max ms | FAIL 76.5 / 501.1 / 1190.2 | FAIL 86.6 / 753.8 / 1245.6 | FAIL 81.4 / 585.4 / 1605.1 | FAIL 82.7 / 598.7 / 1641.5 |
| A8 engine response, p50 / p95 / max ms | FAIL 71.1 / 262.5 / 326.2 | FAIL 82.1 / 248.6 / 321.6 | FAIL 76 / 242.7 / 395.7 | FAIL 77.4 / 253 / 1641.5 |
| A8 accounting | FAIL 110 / 89 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 112 / 90 / 21 / 0 / 0 / 0 / 1 / 0 | FAIL 393 / 313 / 68 / 2 / 3 / 0 / 7 / 0 | FAIL 372 / 293 / 65 / 3 / 3 / 0 / 8 / 0 |
| A4 accounting | NM 110 / 90 / 20 / 0 / 0 / 0 / 0 / 0 | FAIL 112 / 90 / 21 / 0 / 0 / 0 / 1 / 0 | FAIL 393 / 317 / 68 / 2 / 3 / 0 / 3 / 0 | FAIL 372 / 297 / 65 / 3 / 3 / 0 / 4 / 0 |
| A7 accounting | NM 110 / 90 / 20 / 0 / 0 / 0 / 0 / 0 | FAIL 112 / 90 / 21 / 0 / 0 / 0 / 1 / 0 | FAIL 393 / 317 / 68 / 2 / 3 / 0 / 3 / 0 | FAIL 372 / 297 / 65 / 3 / 3 / 0 / 4 / 0 |
| A3 accounting | NM 110 / 90 / 20 / 0 / 0 / 0 / 0 / 0 | FAIL 112 / 87 / 21 / 0 / 0 / 3 / 1 / 0 | FAIL 393 / 303 / 68 / 2 / 3 / 11 / 6 / 0 | FAIL 372 / 285 / 65 / 3 / 3 / 10 / 6 / 0 |
| Original stale | FAIL 430 / 5245 | FAIL 381 / 4972 | FAIL 1737 / 20572 | FAIL 1573 / 20268 |
| Wall older / compared | 0 / 5204 | 0 / 4935 | 0 / 20437 | 0 / 20010 |
| Memory span s | 90.05 | 90.09 | 452.22 | 451.95 |
| Renderer / GPU / main / sidecar MiB/min | FAIL 254.03 / 6.4 / 54.93 / -149.32 | FAIL 261.5 / 7.34 / 58.64 / 31.56 | FAIL 127.67 / 0.07 / 26.46 / -18.77 | FAIL 88.25 / 0.82 / 16.23 / 2.04 |
| Removal / hold / liquid / further cut | PASS / NM / PASS / PASS | PASS / NM / PASS / PASS | PASS / PASS / PASS / PASS | PASS / PASS / PASS / PASS |
| Reset | NM | NM | PASS | PASS |
| Long tasks, active | 2/57 | 5/52 | 19/80 | 13/76 |
| Long tasks, idle | 0 | 0 | 0 | 0 |
| Long tasks, cut | 2/57 | 5/52 | 18/69 | 12/67 |
| Long tasks, exchange | 0 | 0 | 0 | 0 |
| Long tasks, fluid | 0 | 0 | 0 | 0 |
| Long tasks, probe | 0 | 0 | 0 | 0 |
| Long tasks, wall | 2/57 | 5/52 | 21/80 | 15/76 |
| Long tasks, hold | — | — | 0 | 0 |
| Long tasks, hold-cut | — | — | 0 | 0 |
| Long tasks, bipolar | — | — | 1/80 | 1/76 |
| Long tasks, pause | — | — | 0 | 0 |
| Long tasks, reset | — | — | 0 | 0 |

The minimum in each short run was a cut with no view probe. Those
windows had 40.03 and 40.12 ticks/s and 0 and 154 ms of long tasks.
The programme minima both included view probes, with 40.09 and
39.94 ticks/s and 123 and 376 ms of long tasks. The adjacent windows
without probes at 400 and 160 s still fell to 27.9 and 29.2 fps.
Neither bursts nor a slow physics clock explain the entire shortfall.
The profiles show repeated picking, wet surfaces, worker traffic
and draw submission even when most of the wall is unchanged.
The original stale measure still fails. The independent wall
comparison found no older wall on a comparable frame. The renderer
and main process exceeded the memory slope limit in both programmes.
Separate retained caches from successive reset allocations before
attributing the growth.

All steps succeeded at least once. Both programmes left and returned,
retained the hold and passed all three resets. Seconds to running
were 0.8 / 0.6 / 0.8 and 0.9 / 0.6 / 0.8. Two attempts at D per size
were blocked by the left retractor, and one F stroke at 1440 timed
out. At 1050 the engine accepted left release 6298 at 180.86 s
(hidden mesh, no credited response), then exchange 6317. After
placement and motion without another grip, release 6463 at 186.05 s
was refused with `NOT_HOLDING`. No such refusal at 1440. Both runs
also refused a grasp and extraction. Three hidden releases at each
size plus four and five applications account for the A8 unexplained
inputs. No change to hold logic. Neither programme covers the
ten-minute mixed-operation gate.

**Checks and replay.** The desktop suites passed 459 Electron, 1094
renderer and 829 viewer tests, plus typecheck and production build
(load 2.79 → 8.64, swap 969 MiB). The Python episode, world, grid
and state stream suites passed 101 tests (8.71 → 3.76, 969 MiB).
A separate 1440 run with a,b,e and native recording enabled ran
60.1 s (2.85 → 2.62, 961 → 953). The session summary's unrecorded
flag refers to the desktop recorder. The sidecar's native recording
matched the episode id and all 2506 ticks. Unpaced replay with
`scripts/native_tick_trace.py --replay` matched every section and
the original digest (2.57 → 2.89, 953 MiB)
`sha256:4ef8b314e141bffb516037eb78a0f86efed8909b9d2e0524d41e9c55a3b9e1fb`.

The local evidence directory `testcases/outputs/sandbox-20261214/a9/`
grew by 43.13 MiB, including summaries, stills, manifests and restore
instructions. On the marked owner volume, `qc/sandbox-20261214/a9/`
grew by 842.75 MiB. Verified all 32 archive entries by SHA-256 and
compared a restored file from each before removing local duplicates.
Net evidence growth 885.88 MiB in allocated space. No recording,
binary, trace or still in Git.
