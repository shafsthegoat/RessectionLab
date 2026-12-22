# Rehearsal performance · The first cut and the install credit

Part of [Rehearsal performance](../rehearsal-performance.md).

###### The first cut and the install credit

The original `readyToFrame` starts at FIELD **decoder apply** and includes
worker preparation and installation. The new `installedToFrame` starts
at the end of the matched unit's install span, counting zero intervening
wait when installation finishes within its own frame. On A6 the latter
p95 was 1.5 ms (1440, load 3.43 → 3.66, swap 1893 MiB) and 1.2 ms
(1050, load 3.36 → 2.70, swap 1893 MiB), both indicative. There was
little to win by changing the frame scheduler.

For the native worker the pial clip of a source face depends on its
lattice neighbourhood. An unchanged rim lattice now carries one map of
face clips forward, invalidated by the bounding box of all changed
signed samples with a further halo for crease interpolation. Crossing,
weld and tile order stay the same. A fresh build is the test oracle.

Publication has two intervals with the default single credit. A6 p95
time from first removal tick to the preceding install credit was 37.2
and 83.6 ms, then 26.8 and 27.4 ms from credit or tick end (whichever
was later) to first covering unit. Same indicative environments as above.
The publisher was sleeping until the next tick or mailbox poll even with
a complete waiting unit. It now checks for credit while blocked and can
release the last complete sample before another tick. No part of a
newer sample can enter that unit. The control query is unchanged.

A hidden 120 s a,b,c,d,e,f,g,x check at 1440 with N4 (load 3.72 → 3.95,
swap 88 MiB, indicative) gave 4.0 ms p95 for the post-credit interval.
But a cut waited 374.8 ms for credit. Gaps between sends began 5, 30361,
60387 and 90382 ms into the session and lasted 365–420 ms. The harness
started physical footprint sampling at 0, 30364, 60371 and 90377 ms
relative to its initial sample. It ran macOS footprint synchronously in
Electron main, blocking the state relay. Acquisition is now asynchronous
and serialized. The processes, sampling period, Reset waits and final
sample remain in place. Step g in the original run failed with “a vessel
blocks the cutter before it can reach tissue it can fragment”. No
programme, control or drawing choice changed.

The repeat with asynchronous sampling (same filter at 1440, load 3.41 →
5.17, swap 1503 → 1852 MiB, indicative) took six physical samples,
including the final sample, with no gap between active sends over
250 ms. Cut p95 was still 1064.4 ms with 912.1 ms from consumption to
first removal. Publication p95 was 55.1 ms (53.5 awaiting credit,
4.5 after), worker 71.5, install 32.9, installed to frame 2.1, submit
37.9, fence 27.2, removal to fence 145.8. Percentiles overlap and do not
add. Worst window 28.6 FPS. Step f timed out waiting for native stroke
answer, g reported the same vessel. Neither the interaction nor cut
latency gate passed. A next experiment would partition changing rim
loops before surface extraction. Shorter physical travel to the first
cut is a controls question and would change the experiment.

###### Motion during contact with N4

The same 120 s recorded cut check (1440, load 3.72 → 3.95, swap 88
MiB, indicative) yielded only four A4 moves with contact rows for the
moving hand both at the effect tick and one tick earlier. Join by
episode and revision to the exact replay. Their p95 was 72.6 ms,
including 2.0 to intent, 0.6 IPC, 28.4 mailbox, 6.6 tick and 35.0
effect to fence (13.6 decode to pose admission, 3.2 submission and
15.7 fence). The sample is small. It gives no basis for changing the
control law. Replay reproduced all 4908 ticks, digest
`eb1e195c9964c323a80a9c24428f0b6843ad24f24606afaf92ee44da6ea5930b`
(replay launch load 3.77, sampled 9.29, swap 88 → 185 MiB, indicative).

###### Field or card and the two renderer sizes

The additional A7 row uses [committed hand and depth evidence](../episode-stream-contract.md#presented-hand-and-depth-evidence-a7).
For motion outside the field it can count changed depth, for a parked
exchange a changed mounted tool, and for insertion, withdrawal or power
a changed hand state. These are the only visible responses available
before the instrument enters the field. In-view commands (even with only
the shaft in view), removal, liquid and hold keep A4. A3 and A4 remain
separate gates. In particular an exchange requested while the previous
tool is still visible keeps A4 even if the exchange later finishes at
the tray. The card subscribes to native accepted poses. A new sequence
outside the view also samples depth without waiting for the periodic
ray. The meter requires changed committed text, matching episode, pose
revision and applied sequence, an engine effect and the frame fence.

The A6 recordings have process samples and resource counts, without
allocation stacks. Their renderer working-set slopes at 1440 and 1050
were +187.36 and +31.10 MiB/min. Corresponding known targets occupied
84–85 and 57 MiB and geometry 251–287 MiB in both (load 3.43 → 3.66
and 3.36 → 2.70, swap 1893 MiB, indicative). Re-profile the same
a,b,c,d,e,i filter for 110 s at each size with CPU and allocation
sampling, including reclaimed objects. The table counts cumulative
MiB, with self allocations in the two wet loops. Targets include
known render attachments. The session takes no regular image readbacks.

| Profile | Load / swap MiB | Units / frames sampled | Target changes | Total MiB | Floor | Coat |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| mem1440 | 3.91 → 4.08 / 2635 → 2619 | 3538 / 4588 | 2 | 38726 | 3921 | 3403 |
| mem1050 | 2.91 → 4.17 / 1766 → 2299 | 3419 / 4608 | 1 | 39420 | 4466 | 2239 |
| wet1440 after reuse | 2.06 → 2.77 / 2323 → 2315 | 3615 / 4677 | 2 | 34138 | 2548 | 2723 |

A second pair at 1440 without profilers used normal instrumentation
and then disabled the latency batches, field observer and expensive
frame detail. The latter is diagnostic only. Both kept the same
programme, process sampling, drawn content and fences. These short
windows and all four elevated-load runs are indicative.

| Run | Launch load / swap MiB | Session load / swap MiB | Trace MiB | Fit s | Renderer MiB/min | Physical renderer MiB/min over all samples |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| normal | 3.93 / 2115 | 4.88 → 4.95 / 2107 → 2651 | 40.44 | 99.9 | −5.52 | +135.19 |
| reduced | 3.97 / 2531 | 4.29 → 5.85 / 2515 → 2483 | 0.42 | 88.8 | +225.53 | +98.60 |

Detailed recording does consume memory. Positive slopes persist without
it. Neither recording nor render-target size explains the difference
between sessions. Physical and resident trends can even disagree under
swap. No forced collection or adjustment to the memory gate was used.


The app now borrows corner and triangle storage for one synchronous
native coat update and reuses the winning ledger cell instead of
probing twice. On the same filter, cumulative allocation under
refreshCoat fell from 10589 MiB (mem1440) to 7342 MiB (wet1440),
with the environments in the table. The latter short working-set
slope was −49.74 MiB/min. Counts and load differed, so use the full
sessions for the gate. The full-floor test compares position, normal
and colour arrays on successive ledgers including a dry cavity.

###### Confirmation of frames and visible response (A7)

Hidden sessions at 1440 × 900 requested 120 s each with the normal meters.
The guard admitted Electron only below load four. The harness measures its
own start after loading the case. Load is the one-minute average throughout,
swap is used MiB. Any reading above three makes a run indicative. The
filtered steps do not qualify the programme gate. Times are ms, p95.

| Steps | Launch load / swap | Session load / swap | Wall s | Worst FPS / ticks per s | A3 / A4 / A7 | Stale / checked | Older wall / checked | Held / presented | Held p95 |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- | ---: |
| m | 2.74 / 2315 | 3.00 → 3.14 / 2315 → 2291 | 120.4 | 42.8 / 39.97 | 67.8 / 67.8 / 67.8 | 0/5741 | 0/5741 | 1/5766 | 8.2 |
| a–g,x | 3.81 / 2043 | 5.16 → 5.92 / 2933 → 3285 | 121.5 | 28.9 / 39.87 | 1006.3 / 996.3 / 785.8 | 553/4934 | 0/4884 | 553/4962 | 38.3 |
| a–e | 3.57 / 3241 | 3.89 → 4.55 / 3241 → 3246 | 124.2 | 32.3 / 39.26 | 742.7 / 593.8 / 568.5 | 502/5403 | 0/5362 | 503/5427 | 35.1 |

In a–g,x steady contact had zero holds over 63 completed frames. Step f
reported “Timed out waiting for native stroke answer”. In a–e, cut
p95 was 1294.1, including a 1138.5 p95 interval from command tick to
first removal. From removal to fence it was 174.6. Environments as in
the table. The earlier a,b filter ran out of programme after four cycles
and 56.6 s (launch 3.42 / 3269, session 3.22 → 4.55 / 3269 → 3261,
indicative). Its 743.9 ms cut p95 is excluded from the 120 s results.
No change was made to the programme.

Both main programmes requested 420 s on the same rebuilt native extension
(`daf884579915`), using N4 controls and the ordinary single credit.
`RESECTIONLAB_NATIVE_RECORD_DIR` recorded every episode. The harness
header's “unrecorded” refers to its separate optional session recording.
The original IDs, ticks and digests are checked against the native logs
below. These live results are indicative. Each column gives session
load and swap MiB, also for the following breakdowns unless labelled A6.

| Gate or check | 1440 × 900, 2.99 → 4.58 / 3261 → 3249 | 1050 × 720, 5.71 → 3.86 / 3238 → 4158 |
| --- | --- | --- |
| Load and swap at Electron launch | 3.09 / 3261 | 3.75 / 3238 |
| Programme, wall s and Resets | PASS 422.9, 3/3 | PASS 430.1, 3/3 |
| Session / worst 10 s ticks per second | PASS 40.01 / 39.78 | FAIL 40.02 / 37.24 |
| Tick p50/p95 ms | 4.16/40 | 2.85/40.73 |
| Backlog slope per min, owed at every end | PASS −0.02, zero | PASS −0.02, zero |
| Units/s, ticks per unit, full credit decisions | 31.74, 1.261, 53.8% | 33.02, 1.211, 46.1% |
| Session / worst 10 s fenced FPS | FAIL 43.11 / 24.96 | FAIL 43.19 / 26.2 |
| A3 / A4 / A7 p95 ms | FAIL 919.2 / 1058.7 / 649 | FAIL 1222.5 / 1319.3 / 636.6 |
| Inputs, lost in any meter, unexplained A3 / A4 / A7 | FAIL 349, 0, 8 / 6 / 6 | FAIL 271, 0, 9 / 6 / 5 |
| Original stale | FAIL 1714/17539 | FAIL 1106/17919 |
| Older wall at drawn pose | PASS 0/17353 | PASS 0/17772 |
| All holds, wait p50/p95/max ms | 1936/17811, 14.5/41.8/1055.4 | 1244/18163, 16.5/41.8/801.7 |
| Steady contact holds, wait p95 ms | FAIL 7/115 (6.1%), 28.5 | PASS 0/57, 21.5 |
| Peak sampled physical MiB | PASS 4664.2 | PASS 5013.2 |
| MiB/min renderer, GPU, main, sidecar | FAIL +37.72, −3.05, +0.82, +0.92 | FAIL +190.21, +2.93, +10.48, +28.54 |
| Slowest settled Reset ms | 1892.8 | 1027 |
| Removal, hold, liquid, further cutting, Reset persistence | all PASS | all PASS |

The programme requires a successful instance of each step. At 1050 one
of three c attempts failed with the exchange timeout for the brain
retractor followed by suction gripping nothing. Two d attempts failed,
once for no retained hold and once for the left retractor blocking the
stroke. All f attempts passed in both full sessions. Of A7's unresolved
inputs at 1440, three were releases and three applied tools without a
verified visible change. At 1050 two were releases, two motion commands
and one apply. None was counted as a response.

Both worst windows now cover the return cut. At 1440 the window at
210 s had 8.69 active seconds before Reset, 101 installs (p50/p95
34.5/57.7 ms), 53 band builds (30.7/58.7) and a 981 ms long task.
At 1050 the window at 390 s included f and g, 168 installs (26.9/42.3),
56 builds (7.9/56.4) and a 533 ms long task. Only 1/216 and 2/261
successive fence intervals contained two installs. CPU p95 for cavity
update was 33.8/32.5 ms and for a surface ray 20.9/17 ms. No evidence
for solving this with a larger queue. The original short Resume stall
improved, while the whole-session FPS gate still fails.

| Input p95 ms | 1440 A3 | A4 | A7 | 1050 A3 | A4 | A7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Move or steer | 475.8 | 377.2 | 147.3 | 995.5 | 830.4 | 141.4 |
| Cut | 945.1 | 945.1 | 945.1 | 1131.3 | 1131.3 | 1131.3 |
| Exchange | 2272.5 | 1930.4 | 649 | 2462.3 | 3603 | 764.3 |
| Place | 116.2 | 1697.9 | 448.1 | 113 | 1656.1 | 656.9 |
| Withdraw | 117.3 | 117.3 | 117.3 | 518.3 | 321.6 | 321.6 |
| Activate | — | — | — | 51.5 | 51.5 | 51.5 |
| Deactivate | — | — | — | 47.1 | 47.1 | 47.1 |
| Hold | 1235.5 | 919.2 | 919.2 | 2063.3 | 73.8 | 73.8 |
| Grasp | 121 | 121 | 121 | 101.7 | 101.7 | 101.7 |
| Irrigate | 159.2 | 159.2 | 159.2 | 145.8 | 145.8 | 145.8 |
| Apply | 173.7 | 173.7 | 173.7 | 132.6 | 132.6 | 132.6 |
| All matched n | 268 | 278 | 278 | 201 | 212 | 213 |

Use A7 for the operator response, with the per-class eligibility above.
A4 remains 409.7/682.7 ms worse at p95. At input, 32 parked and 5 other
out-of-frame hands accounted for 37/148 A4 responses of at least 100 ms
at 1440, and 23 plus 4 for 27/123 at 1050. Under A6's distinct test
of visibility *between effect and response*, parked-only / off-screen-only /
both account for 21/14/3 and 12/14/5. Excluding those A6 subsets still
gives 557.6 and 518.3 ms p95. No such exclusion is used in a gate.

| Cut p95 ms | A6 1440, 3.43 → 3.66 / 1893 | A7 1440 | A6 1050, 3.36 → 2.70 / 1893 | A7 1050 |
| --- | ---: | ---: | ---: | ---: |
| Matched inputs | 31 | 66 | 30 | 56 |
| Intent / mailbox / tick | 61.4/43.5/60.4 | 106.4/24.6/38.8 | 40.1/55.8/60.2 | 126.1/36.2/62.3 |
| Consumption to removal | 0 | 837.5 | 0 | 935.9 |
| Publication | 59.1 | 76.4 | 101.4 | 107 |
| Of which waiting for prior credit / time after | 37.2/26.8 | 73.4/4.5 | 83.6/27.4 | 103.5/5.4 |
| Decode / worker / install | 4.1/62.3/42.1 | 4.3/85.4/56.2 | 4.1/58.1/47.3 | 5.4/74/48.2 |
| Decoder apply to frame / installed to frame | 105.4/1.5 | 120/2.9 | 82.5/1.2 | 101/1.8 |
| Submission / fence | 47.1/40.9 | 61.5/38 | 53.1/44.3 | 56.5/48.8 |
| Removal to fence | — | 235.9 | — | 255.9 |
| Input to first visible cut | 291.2 | 945.1 | 290 | 1131.3 |

These spans overlap. A6 preceded N4's held velocity. An input can now
start well before its first removal. This is a different distribution
of actions, so the increase cannot be attributed solely to the viewer.
Even measuring from the first physical removal leaves the target unmet.

The smaller window now has the larger renderer slope. Used V8 heap,
heap capacity and backing-store slopes were +24.63/+28.77/+9.07 and
+15.52/+35.07/+15.01 MiB/min. Renderer physical footprint slopes
over all samples were +74.86 and +110.83 MiB/min. The process growth
remains unresolved. A next measurement would separate mapped and
compressed pages, worker heaps and native allocation capacity while
replaying the same stream at both sizes. The next latency tests would
partition the changing wall and rim in the worker, and build a
refittable spatial index for surface rays using the displayed positions.

At 1440, six A4 moves had contact rows for their own hand in the
effect tick and five also in the preceding tick. The actual p95
steady sample took 132.2 ms. It spent 4.1 ms to intent, 1.3 in IPC,
10.8 waiting for the tick and 6.7 in that tick. Delivery from the
tick's end took 109.2 ms including 29.4 from receipt to admission,
3.0 submission and 33.5 to the fence. Delivery alone missed the gate.
The 1050 recording had **no qualifying move** at the effect tick.
The input can begin before contact under N4. Neither the preceding
short run nor an arbitrary move with the other hand holding tissue
can substitute for the missing measurement. A6 steady p95 was
155.2/155.5 ms (same A6 environments as the cut table).

Every episode replayed to its exact recorded digest, without a
rebaseline, stale build, worker change or model override. Replay
load is launch → sampled at completion, swap MiB at launch.
The archive under `qc/sandbox-20261214/a7` on the owner's drive
holds the recordings, frozen native builds, runs and replays. Local
summaries and SHA-256 lists are under `testcases/outputs/sandbox-20261214/a7`.

| Width | Ticks | Replay load / swap MiB | Recorded and reproduced SHA-256 |
| --- | ---: | --- | --- |
| 1440 | 4438 | 3.66 → 4.5 / 4150 | `9b49ac9514a5de47350f7204f2898df5803364a1e42ec53f2d5a5a7551228969` |
| 1440 | 4013 | 3.95 → 3.89 / 4142 | `892e08afe3b0fc46463ea6a58a84505f4cb32db211eafb7cbf65559cc8cea949` |
| 1440 | 6 | 3.66 → 3.66 / 4142 | `dbadc434be5b74d0c6f8ff40fcfa5b56a04627764e780f1a614fc6a99d826e05` |
| 1440 | 5481 | 3.66 → 5.28 / 4142 | `d89af575ae01f8b1b507452404d1850efbec2d7a392a08fcdafebdfab4564425` |
| 1440 | 2380 | 3.89 → 4.39 / 4142 | `18bf6365ad134211a2fdd2ce752e66f53d932c0763ecbf21d516e7937db315ff` |
| 1050 | 7960 | 2.98 → 3.34 / 4134 | `9e538f1320745ffbc1fe4496178863d1229af7f4e03e6b6ae6b99f02b15b3b7e` |
| 1050 | 1 | 3.24 → 3.24 / 4118 | `2ef321bbd3f0915053c9ba3da678fb48d1f3a5e525ffc27908aaa7faf872a803` |
| 1050 | 16 | 3.24 → 3.24 / 4118 | `a79b717a2fccb0690f7aade182cb878fe8c714b1c3c862328eb9eb377b5a3924` |
| 1050 | 7764 | 3.24 → 3.91 / 4118 | `e79dc823485b1a72504b62c5606c372cafd6262c8e2f5e3619da201e42f22cb4` |
| 1050 | 943 | 3.60 → 3.6 / 4110 | `65359daa6e9e625f3cdd908159a3af6a5da663d188e7da73642561193104a52b` |

**Checks.** The Python engine still used separate pose and field delivery.
The archived Python capture was double the current login's capture scale,
so Vite read the changed renderer modules from `370e3b16` in memory
for a same-scale reference, then rebuilt the current renderer. Both
runs reported the Python engine paused at ticks 520 and 640, revisions
521 and 641. Both 712 × 778 RGB field pairs have zero differing pixels,
maximum channel difference zero, inspected side by side at 1440 × 900.
The reference ran at load 3.13 → 2.87, swap 4006 → 3990 MiB (indicative),
and A7 at load 2.43 → 2.45, swap 4102 MiB. Local pairs are
`a7/stills/python520-1440x900.png` and `a7/stills/python640-1440x900.png`.

After updating the panel hook fixture for card state, all tests passed.
Launch load / swap MiB was 3.52 / 4070 for 458 Electron tests,
3.48 / 4070 for 1080 renderer tests, 3.95 / 4038 for 815 viewer tests
and 3.94 / 4014 for TypeScript and the production build. The 76 tests
in `test_physics_episode.py`, `test_physics_world.py` and
`test_physics_grid.py` passed at load 2.74 → 3.78, swap 4006 MiB.
All test environments are indicative.

##### Native session memory (M1, December 15)

**Sidecar writer.** The normal native pipe accumulated one Python dictionary per
frame until END. Only a traced native episode uses that history. Send 16,800
64-byte UNITs through `StreamWriter.native_delivery` to the null device,
flushing every 400. Count the list, dictionaries and numeric payloads with
`sys.getsizeof`, excluding shared keys, kind, depth and length. Load 6.66
before and 6.13 → 6.04 after, swap 4640 MiB throughout, indicative.

| Writer history | Start bytes | End bytes | MiB/min at 40 Hz | Scales with |
| --- | ---: | ---: | ---: | --- |
| Untraced, before | 56 | 4,034,232 | 0.55 | Units |
| Untraced, after | 56 | 56 | 0 | Constant |
| Latency trace, both | 56 | 6,386,232 | 0.87 | Units |

The writer now skips unused native samples. The latency trace still gets all
16,800 rows and ordinary live-loop timing reports remain available. This
small allocation cannot explain the lead's sidecar RSS slope. App runs with
`RESSECTIONLAB_EPISODE_LATENCY=1` include its full cost even with native
recording off. See `tests/test_physics_episode.py -k writer`.

###### What grew in the hidden app

Hidden native 1440 × 900 sessions on the prepared start, recording off,
240 s requested. C repeated a and b (idle, then cut), I placed a retractor
with a and c and then waited, D repeated a and b without detailed renderer
records, P repeated a and b with the new disk-backed recorder. C alone
took heap snapshots. They stop the renderer, collect garbage and allocate
temporary memory. C ran 251 s and its RSS and timings cannot qualify. The
others used ordinary collection. All are indicative. The load and swap
columns here apply to the corresponding measurements below.

| Run | Load / swap MiB | Fit seconds | Renderer RSS MiB | Renderer / GPU / main / sidecar MiB/min | Peak total footprint MiB |
| --- | --- | ---: | --- | --- | ---: |
| C, snapshot diagnostic | 3.61 → 5.95 / 3593 → 5216 | 219 | 1430 → 2826 | +169.19 / −11.89 / −22.67 / −19.19 | 6806 |
| I, idle with hold | 4.11 → 7.81 / 4752 → 4688 | 210 | 1184 → 454 | −35.46 / +0.19 / −3.75 / −11.52 | 4069 |
| D, records disabled | 3.76 → 4.97 / 4664 → 4592 | 210 | 1278 → 1276 | +8.84 / +2.75 / −9.67 / −5.06 | 4281 |
| P, paged records | 5.10 → 4.54 / 4609 → 3948 | 211 | 1280 → 1313 | +16.33 / +3.42 / +2.78 / +3.72 | 4262 |

Sample every 10 s from session start. Each cell below gives first → last
MiB and the least-squares slope in MiB/min over those samples. The gate
above uses the ordinary five-second process samples after 30 s. V8's
debugger reports used heap and backing storage in the page and each
attached worker. The sandboxed renderer and workers have no Node
`process.memoryUsage`. The page's `performance.memory` reading does not
separate external storage. The main process additionally reports Node
memory. Owner rows count visible and hidden scene attributes and reachable
data textures once by object, including indices and shared interleaved
storage. They overlap V8 storage. Do not sum them or interpret a CPU
attribute as a measurement of physical GPU pages.

| Component | C | I | P | What it followed |
| --- | --- | --- | --- | --- |
| Renderer V8 used | 194 → 235, +55.7 | 225 → 272, −36.0 | 259 → 359, +18.6 | Collection and trace volume |
| Renderer backing | 705 → 735, +12.6 | 706 → 699, −11.8 | 706 → 810, +9.7 | Raster and geometry updates |
| Material worker heap | 20 → 32, −0.6 | 20 → 18, −0.9 | 20 → 43, −1.0 | Temporary mesh work |
| Material worker backing | 296 → 304, +1.9 | 296 → 297, −0.8 | 296 → 307, +2.5 | Cut extent |
| Picking worker heap / backing | 48 → 0.6, −2.7 / 41 → 0.2, −2.4 | 48 → 0.6, −5.1 / 41 → 0.2, −4.4 | 48 → 0.6, −5.1 / 41 → 0.2, −4.4 | Startup |
| Incremental surface worker heap / backing | 0.7 → 0.7, 0 / 93 → 27, −7.1 | 1.3 → 0.7, −0.1 / 93 → 27, −7.1 | 0.7 → 0.7, 0 / 93 → 27, −7.1 | Startup |
| Wall / rim | 0 → 3.55, +0.59 / 0.01 → 0.08, +0.01 | 0 → 0.27, +0.03 / 0.01 → 0.03, 0 | 0 → 5.38, +1.19 / 0.01 → 0.13, +0.03 | Drawn surface |
| Pial sheet / bodies | 18.58 / 2.18, flat | same | same | Fixed |
| Displacement texture | 9.27, flat | 9.27, flat | 9.27 → 18.53, +2.69 | Capacity doubled once |
| Liquid / coat | 0 / 0 | 0 / 0 | 0 / 0 | No wet step in these filters |
| Remaining scene | 254 → 264, +0.54 | 254 → 264, +0.52 | 254 → 264, +0.53 | First edit |
| Stream decoder / publisher | 0.99 → 2.64, +0.15 / 0.99 → 2.59, +0.14 | both 0.99 → 1.07, +0.01 | 0.99 → 2.82, +0.12 / 0.99 → 1.62, +0.03 | Current rows |
| Main heap / external | 8 → 7, 0 / 3 → 3, −1.4 | 9 → 13, +1.6 / 96 → 3, −5.4 | 8 → 7, −0.2 / 96 → 19, −6.2 | Transfer and startup |

The decoder had two bases, at most one installing unit and zero early
units. Peak decoder rows C/I/P were 24,270 / 14,106 / 25,606. Three.js
geometry / texture / program counts went from 794 / 40 / 69 to
924 / 42 / 72, 822 / 41 / 74 and 942 / 42 / 72 respectively. P ended with
1,484 wall attributes, 14 rim, five pia, 73 body and 3,515 other attributes,
one displacement and ten other data textures. The last persistence views
of C, D and P reported 15,032, 16,594 and 16,693 removed sub-samples.
The hold control recorded 112 removed on entry and then no further
removal. It still produced 229,404 field-stage entries in memory.

**Retaining paths.** C snapshots at 0, 127 and 237 s totalled 822.28,
946.67 and 975.56 MiB. ArrayBuffer backing was 666.78, 731.71 and
730.40 MiB. It reached a plateau. Object elements were 46.85, 57.68
and 61.52 MiB, plain objects 5.27, 14.14 and 20.34, heap numbers
19.10, 27.15 and 32.21. Compare reachability from the root with and
without named property edges, ignoring weak edges. The verifier's
`__episodeHarness.fieldStages` retained 0.26 → 22.97 → 41.37 MiB
(+10.41 MiB/min). The run's log and meter retained 0.17 → 11.05 →
19.60 MiB (+4.92). Across the measured verifier paths that was 0.44
→ 34.62 → 62.16 MiB (+15.62), the largest continuing growth identified.
Only three large wall buffers were reachable through lazy getters at
the end. Offline snapshot analysis ran at load 6.61 → 5.06, swap 5096 MiB.

**Changed ownership.** Every two seconds the native verifier saves
append-only histories under the run output. It keeps in-flight submissions
until their fences, active command objects and the stream bases in place.
After sampling ends, the original meter reconstructs each episode in
order through its latest harvest. Late rate rows at Reset, first-visible
matches, wall timing, per-input evidence, stale, held and completed frames
survive. The relay saves timing and byte counts, never the binary frames.
The Python-engine verifier keeps its existing path. P sampled a maximum
of 2,845 stage rows, 105 frames, 72 poses and 44 stale times in the page
(C finished at 271,860, 8,280, 6,816 and 606). P's final trace includes
304,207 stages, 9,825 fences, 7,593 poses and 792 stale times. All 9,776
native ticks are accounted for. See the split-fence and Reset tests in
`desktop/tests/surgical-episode.test.mjs`.

**Unattributed bytes.** D stopped the renderer's per-tick and per-frame
meter and trace arrays after launch. Control events, removal counters,
process samples and main relay timings remained. The bounded production
command list can roll over during an idle step, so D's goal-count and
response gates are invalid. D and P are separate observations. P's
WebGL probe counted 121,048 new buffers and 119,406 deletes, 561 MiB
allocated and 15.9 MiB still live among those uploads. It observed
13.6 GiB of sub-data updates, no reallocation of an existing buffer by
`bufferData`, 599 texture creates, 597 deletes and no pixel readbacks.
Those counts do not establish driver residency. P's fit interval
had used heap −0.69, backing −2.44 and committed V8 heap +23.73 MiB/min.
Process residency varies independently. For example, in P between minutes
one and four, vmmap tag 255 went from 745 to 885 MiB dirty resident and
465 to 355 MiB swapped. In the lead's recorded 1440 run (load 3.95 → 3.86,
swap 3814 → 501 MiB), main RSS rose 167 → 413 MiB while physical footprint
fell 115 → 85 MiB. These measurements cannot assign the original
+418 MiB/min renderer RSS slope to live objects. Neither swap nor
instrumentation is subtracted from a gate.

The short recorded session at 1440 (launch load 3.93 → 5.05, swap
4584 → 4609 MiB) included a pause check that failed. Only the replay
is used here. Every digest matched the recording with its captured build.

| Ticks | Replay load / swap MiB | SHA-256 |
| ---: | --- | --- |
| 571 | 3.79 → 3.88 / 3924 | `37771ca035f1bdca3406bf2201945d2fc51aad826d1ae87f94670c5c8ce60755` |
| 558 | 3.88 → 3.97 / 3924 → 3908 | `efe857a80dee345901c2a330879206a8e4d3cb62afa6f3a1eeb987df169f47d1` |
| 572 | 3.97 → 3.89 / 3908 | `9237eac7ed5239eceaec0010e3b4d9425b546904b0bb80f602f965cd710f42ab` |

###### Programme after paging the verifier

Full programme, 420 s requested, no step filters, engine native throughout.
The lead pair had recording enabled. M1 disabled it. Each cell gives first
and last RSS in MiB and fitted MiB/min after 30 s. The one-minute load
and used swap in each row also apply to its measurements below.

| Run | Load / swap MiB | Fit s | Renderer | GPU | Main | Sidecar |
| --- | --- | ---: | --- | --- | --- | --- |
| Lead 1440 | 3.95 → 3.86 / 3814 → 501 | 394 | 1170 → 3408, +418.23 | 279 → 326, +11.81 | 167 → 413, +45.43 | 144 → 474, +70.65 |
| Lead 1050 | 2.53 → 5.34 / 501 → 493 | 390 | 2319 → 3563, +176.19 | 421 → 376, −11.44 | 242 → 371, +18.75 | 783 → 927, +29.53 |
| M1 1440 | 4.91 → 5.46 / 3900 → 5046 | 394 | 1119 → 1741, **+85.55** | 275 → 259, −0.90 | 187 → 144, +4.41 | 148 → 180, +3.59 |
| M1 1050 | 3.32 → 3.76 / 5022 → 4910 | 392 | 1573 → 1388, −11.31 | 294 → 192, −19.44 | 231 → 153, −11.87 | 352 → 130, −1.10 |

**FAIL** at 1440 × 900. All steps ran but only two of three Resets
fit. Peak physical footprint was 4615.1 MiB. At 1050 × 720 peak was
4192.3 MiB and the numeric slopes were within bounds. The verifier
reports NOT MEASURED on the loaded machine. The retractor exchange
timed out in both cycles, so c and d failed. Both builds passed live
source checks with no stale override. The native extension changed
between launches (`be49c2c2` → `9c556704`, SHA-256 prefixes).
These workloads and swap histories differ. They cannot measure the
benefit of disabling recording in isolation.

The two M1 fits gave page V8 used +5.80 / −8.65, backing +8.30 /
+1.37, embedded heap +4.11 / +5.61 and main process external −1.54 /
−0.93 MiB/min. At 1440 the largest sampled removal reached 12,132
sub-samples, at 1050 it reached 9,951. The smaller window had more
poses (15,066 vs 12,785) and more fenced frames (20,270 vs 17,091).
Simple counts of received units or completed frames do not explain
the difference in process growth.

**Ten warmed Resets.** Native, 1440 × 900, recording off, load
3.61 → 5.68 and swap 4694 → 4779 MiB. Same short cut each time,
2.5 s settling delay. Physical totals include utility. Cycle zero is
warm-up. The end-to-warm change was +96.0 MiB, within 100 MiB, with
an excursion to +107.0 at cycle nine. Every reply returned the
baseline state id, the same native baseline digest, zero removed
sub-samples and no hold. The live digest includes any ticks since Reset.

| Cycle | Visible ms | Renderer | GPU | Main | Sidecar | Total MiB | From warm-up |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 812.5 | 2241 | 1150 | 134 | 629 | 4161.3 | +0.0 |
| 1 | 837.5 | 2115 | 1152 | 130 | 627 | 4031.3 | -130.0 |
| 2 | 836.9 | 2232 | 1159 | 108 | 669 | 4175.3 | +14.0 |
| 3 | 834.8 | 2247 | 1154 | 107 | 714 | 4229.2 | +67.9 |
| 4 | 1021.6 | 2253 | 1151 | 104 | 730 | 4245.2 | +83.9 |
| 5 | 760.8 | 2074 | 1155 | 101 | 635 | 3972.2 | -189.1 |
| 6 | 808.2 | 2134 | 1159 | 106 | 754 | 4160.2 | -1.1 |
| 7 | 880.1 | 2169 | 1159 | 96 | 783 | 4214.2 | +52.9 |
| 8 | 890.8 | 2184 | 1165 | 116 | 757 | 4229.3 | +68.0 |
| 9 | 750.5 | 2247 | 1165 | 100 | 749 | 4268.3 | +107.0 |
| 10 | 929.4 | 2275 | 1160 | 103 | 712 | 4257.3 | +96.0 |

Visible median 837.2 ms, maximum 1021.6 ms. Change from cycle one +226.0 MiB.

**Python Sandbox control.** Paused the hidden 1440 × 900 view at
tick 520, field revision 521, before and after the writer and verifier
changes. Every RGB channel of the 712 × 778 field crop matched (load
3.82 → 3.80 / 3.78 → 3.96, swap 2076 → 3604 / 4739 → 4723 MiB).
Other target ticks were not equal and are excluded. Rehearse shares
no native verifier path.

Desktop suites passed 458 main, 1082 renderer and 815 viewer tests (load
3.81 → 11.79, swap 4715 → 4683 MiB). Desktop build passed at 11.79,
4683 MiB. Python episode and world tests passed 54/54 (11.79 → 6.74,
4683 MiB).

###### Wet-floor allocations

The full programme also visits Anatomy. Run W sampled the page allocation
stack every 512 KiB including objects collected by ordinary minor and
major collections, through 400 s. Recording was off. W used the paged
verifier and the pre-change wet floor. At 1440 × 900, load 5.18 → 3.88
and swap 4870 → 4710 MiB, page backing rose from 764 MiB at 110 s to
1190 MiB at 140 s, then dropped to 744 MiB at 160 s. The material worker
was replaced. The probes saw only one at a time. The worker's heap plus
backing was 320 → 349 → 340 MiB at those samples. The GL buffer tally
grew from 16 to 157 MiB during re-entry and reached 159 MiB at the end,
including the second scene's initial uploads. The probe starts after
the first scene loads and cannot count resources freed by context
destruction. The coat itself reached 2.55 MiB. The RSS fit was −19.94
MiB/min with peak total footprint 4416 MiB. W missed the required
distance at B. Neither profiled run qualifies the gate.

The largest allocation path was the native wet floor. Out of 109,182 MiB
of sampled cumulative allocations in W, 28,429 were under `refreshCoat`
including 22,220 under `fluidFloorGeometry`. The cortical fold guard
accounted for 10,039 and accepted surface motion for 12,303 MiB. These
are allocation estimates, not retained sizes.

For each immutable native tile, keep the two offsets along the mean
owner normal in a weak map under its geometry (six doubles per triangle).
Form the same float32 display sums once per vertex in a reusable buffer
sized to the largest tile, doubling capacity when needed. On every
read, take the current three displayed points and both ledger samples.
The earlier probe still wins a tie. No camera, resolution, light,
triangle, update or anatomy change.

A synthetic control repeatedly sampled 96 tiles of 392 faces each,
moving a third of the tiles and testing the same sparse wet region.
After 50 warm-ups, 300 updates returned 3,450,300 triangles in both
versions. Sampling every 8 KiB in Node gave 3387.3 → 114.3 MiB of
cumulative allocations, 7.60 → 3.59 ms/update (one run each, load
3.84 → 3.77 / 4.48 → 4.48, swap 4723 / 4659 MiB). Concatenated live
position, normal and colour arrays for the first twelve states had the
same SHA-256 `dd73d1a44d79e27b2f8858065a1caf8cf54df68dcb4ccf6f6821b13ee5b4c48d`.
See the wet probe and full-floor comparisons in
`desktop/src/viewer/materialBoundarySurface.test.mjs`.

The follow-up allocation profile W2 ran at load 4.40 → 3.48, swap
5709 → 5501 MiB. Its renderer fit was +18.44 MiB/min and peak physical
total 4503 MiB. W2 completed each step but only two Resets.
W and W2 saw 12,248 / 11,717 poses, 17,106 / 16,949 fences and
15,183 / 15,202 removed sub-samples at the largest sampled cavity.
The workloads differed, so use the synthetic control to isolate cost.

| Measured path | W | W2 | Basis |
| --- | ---: | ---: | --- |
| All page allocations | 109,182 | 87,784 | MiB sampled through 400 s, cumulative |
| Coat refresh including floor | 28,429 | 15,487 | same |
| Wet floor | 22,220 | 5,182 | same, including 4455 in W2 for current motion offsets |
| Motion of accepted surfaces | 12,303 | 12,023 | same |
| Fold guard | 10,039 | 5,392 | same |
| Page used | 275 → 368, +5.39 | 214 → 324, +4.74 | MiB and MiB/min, 10 s samples |
| Page backing | 706 → 901, +3.99 | 706 → 868, +4.77 | same |
| Material worker backing | 296 → 317, −0.19 | 296 → 317, +2.75 | same |
| Visible and hidden wall buffers | 0 → 4.66, +0.30 | 0 → 4.81, +0.31 | same |
| Wet coat | 0 → 2.55, +0.31 | 0 → 2.68, +0.34 | same |
| Stream decoder | 0.99 → 1.55, +0.04 | 0.99 → 1.58, +0.03 | same |
| Publisher columns | 0.99 → 1.53, +0.09 | 0.99 → 1.56, +0.01 | same, latest observed rate |

GL measured zero reissues and readbacks in both profiles. W2 created
161,572 buffers and explicitly deleted 159,276, allocated 852 MiB of
which 160 MiB remained in the tally, updated 18.8 GiB in place, and
created / deleted 6933 / 6928 textures. As in W, those totals include
initial uploads after the visit to Anatomy. The main heap fit in W2
was −0.09 and external −0.36 MiB/min.

###### Final M1 memory gate

Hidden native Sandbox. Both sessions requested 420 s of the complete
programme, no step filters, native recording disabled, the same checked
extension (`9c556704` SHA-256 prefix), no stale override. Cell format is
first → last RSS in MiB, slope in MiB/min after 30 s. Peak is the sampled
total physical footprint with utility. The load and swap in these rows
apply to each run below.

| Size | Load / swap MiB | Fit s | Renderer | GPU | Main | Sidecar | Peak MiB |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| 1440 × 900 | 4.29 → 6.60 / 5018 → 5717 | 394.92 | 1317 → 1453, **+24.78** | 288 → 192, −13.54 | 195 → 165, −1.34 | 210 → 152, −4.60 | 4656.1 |
| 1050 × 720 | 3.55 → 3.88 / 5461 → 5403 | 396.96 | 1354 → 1068, −52.96 | 277 → 248, −7.13 | 191 → 165, −10.29 | 184 → 123, −4.04 | 4574.2 |

**FAIL** at 1440, all steps and a placed retractor, two of three scheduled
Resets. At 1050 all slopes were within target but the verifier reports
**NOT MEASURED** under load. The left-hand retractor exchange timed out
as in the lead run, so c and d failed. All three Resets ran. Lost inputs
were zero at both sizes, unexplained six and one. Maximum sampled removal
was 14,562 and 9,675 sub-samples. The 1050 session saw more poses
(15,158 vs 12,933) and completed frames (20,295 vs 17,660).

| Component | 1440 × 900 | 1050 × 720 | What is measured |
| --- | --- | --- | --- |
| V8 used | 252 → 520, +6.50 | 489 → 467, −1.84 | Current heap, including temporary objects |
| V8 total | 537 → 727, +22.13 | 601 → 537, +0.06 | Allocator capacity |
| V8 backing | 788 → 1036, +5.92 | 773 → 781, +1.20 | Includes transient buffers |
| Main heap | 8.36 → 8.09, −0.22 | 7.86 → 8.77, 0 | Commands and timing rows |
| Main external | 22.66 → 16.48, +0.24 | 4.61 → 10.76, −0.46 | Transfer and startup |

The V8 capacity fit is now close to the 1440 RSS fit, with much less
growth in used heap. These counters overlap, and RSS also includes
workers and mapped pages. A similar fit does not establish causality.
After paging histories and reusing the wet probes the gate still fails.
Next isolate committed and resident V8 pages and Chromium's native
allocator by region across identical input and collection cycles.
Profile remaining accepted-surface motion, guarded offsets and coat
seam maps against the same recorded wall revisions. Distinguish
repeated allocation from live retention before changing those paths.

In the recorded lead pair (load 3.95 → 3.86 / 2.53 → 5.34, swap
3814 → 501 / 501 → 493 MiB), main heap fits were +3.21 / +4.97 and external +1.23 /
+0.30 MiB/min. Sidecar physical footprint at the first post-start
sample and the last was 752 → 728 / 720 → 864 MiB. The native runner
logs applied commands even when no recording is exported. Enabling
recording also retains the scene inputs for export. All four / five
serialized command and settings files together were 98,633 / 77,230
bytes. They cannot explain tens of MiB per minute. In P, sidecar
large malloc regions had 33 / 430 MiB dirty resident / swapped at one
minute and 36 / 430 at four minutes. The publisher holds current bases. The verifier pages relay timings.
The writer keeps its per-unit timings only when measurement needs them. Neither the main nor sidecar gate failed in either
final session.

**Final ten warmed Resets, FAIL.** Same 1440 × 900 short-cut protocol
with recording off and extension checked. Load 3.78 → 5.04, swap
5403 → 5364 MiB. Cycle zero is warm-up. All starting state ids and
baseline digests matched, with zero removed sub-samples and no holds
after each Reset. Total physical footprint includes utility.

| Cycle | Visible ms | Renderer | GPU | Main | Sidecar | Total MiB | From warm-up |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 851.1 | 2158 | 1151 | 126 | 671 | 4113.3 | +0.0 |
| 1 | 1051.2 | 2111 | 1153 | 125 | 673 | 4069.3 | -44.0 |
| 2 | 865.5 | 2204 | 1155 | 123 | 672 | 4161.3 | +48.0 |
| 3 | 908.1 | 2243 | 1154 | 120 | 714 | 4238.2 | +124.9 |
| 4 | 1057.7 | 2244 | 1154 | 118 | 676 | 4199.2 | +85.9 |
| 5 | 802.4 | 2083 | 1159 | 119 | 682 | 4050.2 | -63.1 |
| 6 | 832.1 | 2182 | 1163 | 115 | 755 | 4222.2 | +108.9 |
| 7 | 844.5 | 2228 | 1156 | 116 | 757 | 4264.2 | +150.9 |
| 8 | 763.1 | 2259 | 1164 | 118 | 738 | 4286.2 | +172.9 |
| 9 | 703.7 | 2315 | 1156 | 123 | 733 | 4334.2 | +220.9 |
| 10 | 786.7 | 2345 | 1158 | 122 | 756 | 4388.2 | +274.9 |

Visible median 838.3 ms, maximum 1057.7 ms. Change from cycle one +318.9 MiB.

Renderer +187, sidecar +85, GPU +7 and main −4 MiB. Every sampled
Reset returned exactly 297,098,687 bytes of scene geometry and 1,041,340
bytes of decoder columns. Between warm-up and the last sample, page
used heap rose 292 → 449 MiB, committed heap 401 → 590 and backing
853 → 1044. Backing fell 1033 → 926 MiB between cycles four and five
then rose again. The fixed run ended before a 120 s post-start fit.
Use it only for the Reset gate. No forced collection was requested.

**Same Reset check repeated.** Load 3.75 → 3.15, swap 5024 → 5156 MiB.
Same start, size, recording off, no changes. Baselines matched and
removal and hold results were identical. Footprint dropped at cycle
four and ended 70.1 MiB below warm-up. The failed run above stands.

| Cycle | Visible ms | Renderer | GPU | Main | Sidecar | Total MiB | From warm-up |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 826.1 | 2258 | 1162 | 103 | 690 | 4220.3 | +0.0 |
| 1 | 820.4 | 2138 | 1171 | 94 | 732 | 4142.3 | -78.0 |
| 2 | 824.3 | 2226 | 1175 | 98 | 698 | 4204.3 | -16.0 |
| 3 | 851.7 | 2268 | 1168 | 98 | 684 | 4225.2 | +4.9 |
| 4 | 826.3 | 1889 | 1164 | 90 | 702 | 3852.2 | -368.1 |
| 5 | 849.1 | 1944 | 1166 | 86 | 691 | 3894.2 | -326.1 |
| 6 | 792.4 | 1968 | 1169 | 86 | 646 | 3876.3 | -344.0 |
| 7 | 955.1 | 2002 | 1161 | 87 | 736 | 3993.2 | -227.1 |
| 8 | 811 | 2108 | 1170 | 88 | 692 | 4065.2 | -155.1 |
| 9 | 725.5 | 2107 | 1180 | 93 | 742 | 4129.2 | -91.1 |
| 10 | 714.4 | 2153 | 1178 | 119 | 693 | 4150.2 | -70.1 |

Visible median 822.3 ms, maximum 955.1 ms. Change from cycle one +7.9 MiB.

**Final Python-engine check.** At 1440 × 900 the field at tick 520
and revision 521 still matched the original, 0 / 553,936 pixels
different, maximum channel difference zero. Load 3.82 → 3.80 before
and 3.98 → 6.28 after, swap 2076 → 3604 and 5052 → 5048 MiB. Both
captures remained hidden. Tick 400 and revision 401 also matched.

**Recorded replay.** One hidden 1440 × 900 native episode with a, b
and e, 91.4 s, load 5.47 → 4.10, swap 6833 → 3310 MiB. Native replay
recording uses `RESECTIONLAB_NATIVE_RECORD_DIR`. The harness's separate
`--record` option was off throughout. All 3754 ticks replayed to the
original digest with the captured build, load 10.50 → 8.78, swap
3054 → 3038 MiB. No rebaseline or law override.
`sha256:ad042ae59d7c17c3aa3340756fb432197fd995c54aa7678b6327d1921bf60890`.

**Evidence accounting.** In the two final programme runs under the
conditions in the final gate table, relay headers serialized to 1.79 /
2.09 MiB for 1427 / 1518 MiB passed through. The lead's recorded runs
(3.95 → 3.86 / 2.53 → 5.34, swap 3814 → 501 / 501 → 493 MiB) had
1.69 / 2.07 MiB for 1841 / 1531 MiB. The relay kept timing rows, no
binary payloads. The publisher's largest reported array sets were 3.34 /
2.86 MiB after, 6.85 / 2.84 MiB before, at most two sent bases. The
final traces include 523,621 / 516,719 field stages and 16,398 / 16,610
ticks, matching the terminal counts of the harvested runs. A separate
one-tick start at 1050 ended without publishing a pose or reaching a
harvest. It is visible in the terminal summaries.

**Checks.** Desktop main 458, renderer 1082 and viewer 816 passed (load
8.78 → 11.62, swap 3038 MiB). Build passed at 11.62 → 11.57, 3038 MiB.
One Python run passed 53 and failed the paced-idle test (initial load
11.57, swap 3038 MiB). The frame and subsequent stats read reported
120 and 121 ticks with no overruns.
The unchanged episode and world suites then passed 54/54 at load
2.90 → 3.89, swap 2902 → 2894 MiB.

**Evidence location.** Under `testcases/outputs/sandbox-20261214/m1/`,
`coat1440` and `coat1050` are the final sessions, `coatReset` and
`repeatReset` the warmed checks, `wet` and `wetAfter` the profiles.
`RESTORE.txt` points to the [HDD archive](../local-storage-ledger.md).
All 427 files passed SHA-256 verification and one file per set was
restored and compared. Local results occupy 10.85 MiB after offload,
archive 2.75 GiB allocated (2,840,857,702 payload bytes).
